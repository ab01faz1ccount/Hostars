from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q


class Venue(models.Model):
    class VenueType(models.TextChoices):
        CONFERENCE = "conference", "سالن کنفرانس"
        MEETING = "meeting", "اتاق جلسه"
        EVENT_HALL = "event_hall", "سالن همایش"
        WEDDING_HALL = "wedding_hall", "تالار عروسی"

    name = models.CharField("نام سالن", max_length=100, unique=True)
    venue_type = models.CharField("نوع سالن", max_length=20, choices=VenueType.choices)
    capacity = models.PositiveIntegerField("ظرفیت (نفر)", validators=[MinValueValidator(1)])
    description = models.TextField("توضیحات", blank=True)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "سالن"
        verbose_name_plural = "سالن‌ها"

    def __str__(self):
        return self.name


class Event(models.Model):
    class Status(models.TextChoices):
        PLANNED = "planned", "برنامه‌ریزی‌شده"
        CONFIRMED = "confirmed", "تأییدشده"
        COMPLETED = "completed", "برگزارشده"
        CANCELLED = "cancelled", "لغوشده"

    # Cancelled events do not block a venue.
    BLOCKING_STATUSES = (Status.PLANNED, Status.CONFIRMED, Status.COMPLETED)

    # Events can be edited until they are completed or cancelled.
    EDITABLE_STATUSES = (Status.PLANNED, Status.CONFIRMED)

    title = models.CharField("عنوان", max_length=150)
    venue = models.ForeignKey(
        Venue,
        on_delete=models.PROTECT,
        related_name="events",
        verbose_name="سالن",
    )
    start_datetime = models.DateTimeField("شروع")
    end_datetime = models.DateTimeField("پایان")
    organizer_name = models.CharField("نام برگزارکننده", max_length=100)
    organizer_email = models.EmailField("ایمیل برگزارکننده", blank=True)
    organizer_phone = models.CharField("تلفن برگزارکننده", max_length=30, blank=True)
    expected_attendees = models.PositiveIntegerField(
        "تعداد شرکت‌کنندگان",
        default=1,
        validators=[MinValueValidator(1)],
    )
    status = models.CharField(
        "وضعیت",
        max_length=20,
        choices=Status.choices,
        default=Status.PLANNED,
    )
    notes = models.TextField("یادداشت", blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_events",
        verbose_name="ثبت‌کننده",
    )
    created_at = models.DateTimeField("تاریخ ثبت", auto_now_add=True)

    class Meta:
        ordering = ["start_datetime"]
        verbose_name = "رویداد"
        verbose_name_plural = "رویدادها"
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
            errors["end_datetime"] = "پایان رویداد باید بعد از شروع آن باشد."
        if self.venue_id and self.expected_attendees and self.expected_attendees > self.venue.capacity:
            errors["expected_attendees"] = (
                f"ظرفیت این سالن حداکثر {self.venue.capacity} نفر است."
            )
        if errors:
            raise ValidationError(errors)
