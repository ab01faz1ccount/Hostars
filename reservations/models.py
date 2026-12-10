from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class Reservation(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "در انتظار تأیید"
        CONFIRMED = "confirmed", "تأییدشده"
        CHECKED_IN = "checked_in", "مقیم"
        CHECKED_OUT = "checked_out", "خروج‌شده"
        CANCELLED = "cancelled", "لغوشده"

    # Only these statuses block a room for other reservations.
    BLOCKING_STATUSES = (Status.PENDING, Status.CONFIRMED, Status.CHECKED_IN)

    # Reservations can only be edited before the guest arrives.
    EDITABLE_STATUSES = (Status.PENDING, Status.CONFIRMED)

    guest = models.ForeignKey(
        "guests.Guest",
        on_delete=models.PROTECT,
        related_name="reservations",
        verbose_name="مهمان",
    )
    room = models.ForeignKey(
        "rooms.Room",
        on_delete=models.PROTECT,
        related_name="reservations",
        verbose_name="اتاق",
    )
    check_in = models.DateField("تاریخ ورود")
    check_out = models.DateField("تاریخ خروج")
    guests_count = models.PositiveSmallIntegerField(
        "تعداد مهمان",
        default=1,
        validators=[MinValueValidator(1)],
    )
    status = models.CharField(
        "وضعیت",
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    total_price = models.DecimalField("مبلغ کل (تومان)", max_digits=14, decimal_places=0, default=0)
    notes = models.TextField("یادداشت", blank=True)
    # Real moments of arrival and departure. The booked dates above are the plan;
    # these are what actually happened, and statistics use them.
    checked_in_at = models.DateTimeField("زمان واقعی ورود", null=True, blank=True)
    checked_out_at = models.DateTimeField("زمان واقعی خروج", null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_reservations",
        verbose_name="ثبت‌کننده",
    )
    created_at = models.DateTimeField("تاریخ ثبت", auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-check_in", "-id"]
        verbose_name = "رزرو"
        verbose_name_plural = "رزروها"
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
        return f"{self.guest} - {self.room} ({self.check_in} تا {self.check_out})"

    @property
    def nights(self):
        return (self.check_out - self.check_in).days

    @property
    def departure_date(self):
        """The day the guest really left, or the booked check-out date while they have not."""
        if self.status == self.Status.CHECKED_OUT and self.checked_out_at:
            return timezone.localtime(self.checked_out_at).date()
        return self.check_out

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
            errors["check_out"] = "تاریخ خروج باید بعد از تاریخ ورود باشد."
        if self.room_id and self.guests_count and self.guests_count > self.room.capacity:
            errors["guests_count"] = (
                f"ظرفیت این اتاق حداکثر {self.room.capacity} نفر است."
            )
        if errors:
            raise ValidationError(errors)
