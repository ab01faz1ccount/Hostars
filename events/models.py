from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q


class Venue(models.Model):
    class VenueType(models.TextChoices):
        CONFERENCE = "conference", "Conference Room"
        MEETING = "meeting", "Meeting Room"
        EVENT_HALL = "event_hall", "Event Hall"
        WEDDING_HALL = "wedding_hall", "Wedding Hall"

    name = models.CharField(max_length=100, unique=True)
    venue_type = models.CharField(max_length=20, choices=VenueType.choices)
    capacity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Event(models.Model):
    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        CONFIRMED = "confirmed", "Confirmed"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    # Cancelled events do not block a venue.
    BLOCKING_STATUSES = (Status.PLANNED, Status.CONFIRMED, Status.COMPLETED)

    # Events can be edited until they are completed or cancelled.
    EDITABLE_STATUSES = (Status.PLANNED, Status.CONFIRMED)

    title = models.CharField(max_length=150)
    venue = models.ForeignKey(
        Venue,
        on_delete=models.PROTECT,
        related_name="events",
    )
    start_datetime = models.DateTimeField()
    end_datetime = models.DateTimeField()
    organizer_name = models.CharField(max_length=100)
    organizer_email = models.EmailField(blank=True)
    organizer_phone = models.CharField(max_length=30, blank=True)
    expected_attendees = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PLANNED,
    )
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_events",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["start_datetime"]
        constraints = [
            models.CheckConstraint(
                condition=Q(end_datetime__gt=F("start_datetime")),
                name="event_end_after_start",
            ),
        ]
        indexes = [models.Index(fields=["venue", "start_datetime", "end_datetime"])]

    def __str__(self):
        return f"{self.title} @ {self.venue}"

    @property
    def is_editable(self):
        return self.status in self.EDITABLE_STATUSES

    def clean(self):
        """Overlap detection lives in events/services.py."""
        errors = {}
        if self.start_datetime and self.end_datetime and self.end_datetime <= self.start_datetime:
            errors["end_datetime"] = "The event must end after it starts."
        if self.venue_id and self.expected_attendees and self.expected_attendees > self.venue.capacity:
            errors["expected_attendees"] = (
                f"This venue holds at most {self.venue.capacity} people."
            )
        if errors:
            raise ValidationError(errors)
