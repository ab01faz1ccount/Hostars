from django import forms
from django.db.models import Q
from django.utils import timezone

from accounts.roles import ADMIN, user_has_role
from guests.models import Guest
from rooms.models import Room

from .models import Reservation
from .services import find_conflicts


def _date_input():
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class ReservationForm(forms.ModelForm):
    class Meta:
        model = Reservation
        fields = ["guest", "room", "check_in", "check_out", "guests_count", "notes"]
        widgets = {
            "check_in": _date_input(),
            "check_out": _date_input(),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

        # Rooms under maintenance or out of service cannot be booked. When editing,
        # the reservation's current room stays selectable even if its status changed.
        bookable = Q(status__in=[Room.Status.READY, Room.Status.CLEANING])
        if self.instance.pk:
            bookable |= Q(pk=self.instance.room_id)
        rooms = Room.objects.select_related("room_type").filter(bookable).order_by("floor", "number")
        self.fields["room"].queryset = rooms
        self.fields["room"].label_from_instance = lambda room: (
            f"{room.number} · {room.room_type.name} · up to {room.capacity} · {room.price_per_night}/night"
        )
        self.fields["guest"].queryset = Guest.objects.all()

    def clean(self):
        cleaned = super().clean()
        room = cleaned.get("room")
        check_in = cleaned.get("check_in")
        check_out = cleaned.get("check_out")
        if not (check_in and check_out and check_out > check_in):
            return cleaned  # the model's clean() reports the date-order error

        date_changed = self.instance.pk is None or self.instance.check_in != check_in
        if check_in < timezone.localdate() and date_changed and not user_has_role(self.user, ADMIN):
            self.add_error("check_in", "Check-in cannot be in the past. Ask an admin to back-date a reservation.")

        if room:
            conflict = find_conflicts(room, check_in, check_out, exclude_pk=self.instance.pk).first()
            if conflict:
                self.add_error(
                    "room",
                    f"Room {room.number} is already booked from {conflict.check_in:%d %b} to {conflict.check_out:%d %b}.",
                )
        return cleaned


class ReservationFilterForm(forms.Form):
    q = forms.CharField(required=False, label="Search")
    status = forms.ChoiceField(
        required=False,
        choices=[("", "All statuses")] + Reservation.Status.choices,
    )
    date_from = forms.DateField(required=False, widget=_date_input(), label="Stay from")
    date_to = forms.DateField(required=False, widget=_date_input(), label="Stay until")
