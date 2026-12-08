from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q


class Reservation(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        CONFIRMED = "confirmed", "Confirmed"
        CHECKED_IN = "checked_in", "Checked In"
        CHECKED_OUT = "checked_out", "Checked Out"
        CANCELLED = "cancelled", "Cancelled"

    # Only these statuses block a room for other reservations.
    BLOCKING_STATUSES = (Status.PENDING, Status.CONFIRMED, Status.CHECKED_IN)

    # Reservations can only be edited before the guest arrives.
    EDITABLE_STATUSES = (Status.PENDING, Status.CONFIRMED)

    guest = models.ForeignKey(
        "guests.Guest",
        on_delete=models.PROTECT,
        related_name="reservations",
    )
    room = models.ForeignKey(
        "rooms.Room",
        on_delete=models.PROTECT,
        related_name="reservations",
    )
    check_in = models.DateField()
    check_out = models.DateField()
    guests_count = models.PositiveSmallIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    total_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_reservations",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-check_in", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(check_out__gt=F("check_in")),
                name="reservation_checkout_after_checkin",
            ),
        ]
        indexes = [
            models.Index(fields=["room", "check_in", "check_out"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self):
        return f"{self.guest} - {self.room} ({self.check_in} to {self.check_out})"

    @property
    def nights(self):
        return (self.check_out - self.check_in).days

    @property
    def is_editable(self):
        return self.status in self.EDITABLE_STATUSES

    @property
    def is_blocking(self):
        return self.status in self.BLOCKING_STATUSES

    def clean(self):
        """
        Field-level business rules that do not need a database query.
        Overlap detection lives in reservations/services.py.
        """
        errors = {}
        if self.check_in and self.check_out and self.check_out <= self.check_in:
            errors["check_out"] = "Check-out must be later than check-in."
        if self.room_id and self.guests_count and self.guests_count > self.room.capacity:
            errors["guests_count"] = (
                f"This room holds at most {self.room.capacity} guest(s)."
            )
        if errors:
            raise ValidationError(errors)
