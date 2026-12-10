from django import forms
from django.db.models import Q
from django.utils import timezone

from accounts.fields import JalaliDateTimeField
from accounts.persian import jalali_format
from accounts.roles import ADMIN, user_has_role

from .models import Event, Venue
from .services import find_conflicts


class VenueForm(forms.ModelForm):
    class Meta:
        model = Venue
        fields = ["name", "venue_type", "capacity", "description", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}


class EventForm(forms.ModelForm):
    start_datetime = JalaliDateTimeField(label="شروع")
    end_datetime = JalaliDateTimeField(label="پایان")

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
        self.fields["venue"].label_from_instance = lambda venue: f"{venue.name} · حداکثر {venue.capacity} نفر"

    def clean(self):
        cleaned = super().clean()
        venue = cleaned.get("venue")
        start = cleaned.get("start_datetime")
        end = cleaned.get("end_datetime")
        if not (start and end and end > start):
            return cleaned  # the model's clean() reports the time-order error

        start_changed = self.instance.pk is None or self.instance.start_datetime != start
        if start < timezone.now() and start_changed and not user_has_role(self.user, ADMIN):
            self.add_error("start_datetime", "زمان شروع نمی‌تواند در گذشته باشد. برای ثبت رویداد گذشته از مدیر کمک بگیرید.")

        if venue:
            conflict = find_conflicts(venue, start, end, exclude_pk=self.instance.pk).first()
            if conflict:
                self.add_error(
                    "venue",
                    f"سالن {venue.name} برای «{conflict.title}» "
                    f"({jalali_format(conflict.start_datetime, 'j F H:i')} تا {jalali_format(conflict.end_datetime, 'j F H:i')}) "
                    "رزرو شده است.",
                )
        return cleaned


class EventFilterForm(forms.Form):
    WHEN_CHOICES = [("upcoming", "پیش‌رو"), ("past", "گذشته"), ("all", "همه")]

    q = forms.CharField(required=False, label="جستجو")
    status = forms.ChoiceField(required=False, label="وضعیت", choices=[("", "همه وضعیت‌ها")] + Event.Status.choices)
    venue = forms.ModelChoiceField(required=False, label="سالن", queryset=Venue.objects.all(), empty_label="همه سالن‌ها")
    when = forms.ChoiceField(required=False, label="نمایش", choices=WHEN_CHOICES, initial="upcoming")
