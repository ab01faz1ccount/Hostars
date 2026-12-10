from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class RoomType(models.Model):
    """Shared attributes of a kind of room (single, double, suite...)."""

    name = models.CharField("نام", max_length=50, unique=True)
    description = models.TextField("توضیحات", blank=True)
    base_price = models.DecimalField(
        "قیمت پایه هر شب (تومان)",
        max_digits=12,
        decimal_places=0,
        validators=[MinValueValidator(Decimal("1"))],
        help_text="قیمت پیش‌فرض هر شب برای اتاق‌های این نوع.",
    )
    capacity = models.PositiveSmallIntegerField(
        "ظرفیت (نفر)",
        validators=[MinValueValidator(1)],
        help_text="حداکثر تعداد مهمان.",
    )
    image = models.ImageField("تصویر", upload_to="room_types/", blank=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "نوع اتاق"
        verbose_name_plural = "انواع اتاق"

    def __str__(self):
        return self.name


class Room(models.Model):
    """
    A physical room.

    `status` is the *operational* status only. Whether a room is occupied is
    derived from reservations (a checked-in reservation), never stored here.
    """

    class Status(models.TextChoices):
        READY = "ready", "آماده"
        CLEANING = "cleaning", "در حال نظافت"
        MAINTENANCE = "maintenance", "تعمیرات"
        OUT_OF_SERVICE = "out_of_service", "خارج از سرویس"

    number = models.CharField("شماره اتاق", max_length=10, unique=True)
    floor = models.PositiveSmallIntegerField("طبقه")
    room_type = models.ForeignKey(
        RoomType,
        on_delete=models.PROTECT,
        related_name="rooms",
        verbose_name="نوع اتاق",
    )
    price_override = models.DecimalField(
        "قیمت اختصاصی هر شب (تومان)",
        max_digits=12,
        decimal_places=0,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("1"))],
        help_text="برای استفاده از قیمت پایه نوع اتاق، خالی بگذارید.",
    )
    status = models.CharField("وضعیت", max_length=20, choices=Status.choices, default=Status.READY)
    status_updated_at = models.DateTimeField("آخرین تغییر وضعیت", default=timezone.now)
    notes = models.TextField("یادداشت", blank=True)

    class Meta:
        ordering = ["floor", "number"]
        indexes = [models.Index(fields=["floor", "status"])]
        verbose_name = "اتاق"
        verbose_name_plural = "اتاق‌ها"

    def __str__(self):
        return f"اتاق {self.number}"

    @property
    def price_per_night(self):
        if self.price_override is not None:
            return self.price_override
        return self.room_type.base_price

    @property
    def capacity(self):
        return self.room_type.capacity

    @property
    def is_bookable(self):
        """Rooms under maintenance or out of service cannot receive new reservations."""
        return self.status in (self.Status.READY, self.Status.CLEANING)
