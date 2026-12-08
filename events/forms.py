from django import forms
from django.db.models import Q
from django.utils import timezone

from accounts.roles import ADMIN, user_has_role

from .models import Event, Venue
from .services import find_conflicts

DATETIME_FORMAT = "%Y-%m-%dT%H:%M"


def _datetime_input():
    return forms.DateTimeInput(attrs={"type": "datetime-local"}, format=DATETIME_FORMAT)


class VenueForm(forms.ModelForm):
    class Meta:
        model = Venue
        fields = ["name", "venue_type", "capacity", "description", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}


class EventForm(forms.ModelForm):
    start_datetime = forms.DateTimeField(widget=_datetime_input(), input_formats=[DATETIME_FORMAT], label="Starts")
    end_datetime = forms.DateTimeField(widget=_datetime_input(), input_formats=[DATETIME_FORMAT], label="Ends")

    class Meta:
        model = Event
        fields = [
            "title", "venue", "start_datetime", "end_datetime", "expected_attendees",
            "organizer_name", "organizer_email", "organizer_phone", "notes",
        ]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

        # Inactive venues cannot receive new events, but an existing event keeps its venue.
        selectable = Q(is_active=True)
        if self.instance.pk:
            selectable |= Q(pk=self.instance.venue_id)
        self.fields["venue"].queryset = Venue.objects.filter(selectable)
        self.fields["venue"].label_from_instance = lambda venue: f"{venue.name} · up to {venue.capacity} people"

    def clean(self):
        cleaned = super().clean()
        venue = cleaned.get("venue")
        start = cleaned.get("start_datetime")
        end = cleaned.get("end_datetime")
        if not (start and end and end > start):
            return cleaned  # the model's clean() reports the time-order error

        start_changed = self.instance.pk is None or self.instance.start_datetime != start
        if start < timezone.now() and start_changed and not user_has_role(self.user, ADMIN):
            self.add_error("start_datetime", "The event cannot start in the past. Ask an admin to back-date it.")

        if venue:
            conflict = find_conflicts(venue, start, end, exclude_pk=self.instance.pk).first()
            if conflict:
                self.add_error(
                    "venue",
                    f"{venue.name} is already booked for \"{conflict.title}\" "
                    f"({timezone.localtime(conflict.start_datetime):%d %b %H:%M} to "
                    f"{timezone.localtime(conflict.end_datetime):%d %b %H:%M}).",
                )
        return cleaned


class EventFilterForm(forms.Form):
    WHEN_CHOICES = [("upcoming", "Upcoming"), ("past", "Past"), ("all", "All")]

    q = forms.CharField(required=False, label="Search")
    status = forms.ChoiceField(required=False, choices=[("", "All statuses")] + Event.Status.choices)
    venue = forms.ModelChoiceField(required=False, queryset=Venue.objects.all(), empty_label="All venues")
    when = forms.ChoiceField(required=False, choices=WHEN_CHOICES, initial="upcoming")
