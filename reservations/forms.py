from django import forms
from django.db.models import Q
from django.utils import timezone

from accounts.fields import JalaliDateField
from accounts.persian import format_toman, jalali_format
from accounts.roles import ADMIN, user_has_role
from guests.models import Guest
from rooms.models import Room

from .models import Reservation
from .services import find_conflicts


class ReservationForm(forms.ModelForm):
    check_in = JalaliDateField(label="تاریخ ورود")
    check_out = JalaliDateField(label="تاریخ خروج")

    class Meta:
        model = Reservation
        fields = ["guest", "room", "check_in", "check_out", "guests_count", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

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
            f"{room.number} · {room.room_type.name} · حداکثر {room.capacity} نفر · {format_toman(room.price_per_night)} هر شب"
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
            self.add_error("check_in", "تاریخ ورود نمی‌تواند در گذشته باشد. برای رزرو با تاریخ گذشته از مدیر کمک بگیرید.")

        if room:
            conflict = find_conflicts(room, check_in, check_out, exclude_pk=self.instance.pk).first()
            if conflict:
                self.add_error(
                    "room",
                    f"اتاق {room.number} از {jalali_format(conflict.check_in, 'j F')} "
                    f"تا {jalali_format(conflict.check_out, 'j F')} رزرو شده است.",
                )
        return cleaned


class ReservationFilterForm(forms.Form):
    q = forms.CharField(required=False, label="جستجو")
    status = forms.ChoiceField(
        required=False,
        label="وضعیت",
        choices=[("", "همه وضعیت‌ها")] + Reservation.Status.choices,
    )
    date_from = JalaliDateField(required=False, label="اقامت از")
    date_to = JalaliDateField(required=False, label="اقامت تا")
