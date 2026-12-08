from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class RoomType(models.Model):
    """Shared attributes of a kind of room (Single, Double, Suite...)."""

    name = models.CharField(max_length=50, unique=True)
    description = models.TextField(blank=True)
    base_price = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text="Default price per night for rooms of this type.",
    )
    capacity = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1)],
        help_text="Maximum number of guests.",
    )
    image = models.ImageField(upload_to="room_types/", blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Room(models.Model):
    """
    A physical room.

    `status` is the *operational* status only. Whether a room is occupied is
    derived from reservations (a Checked In reservation), never stored here.
    """

    class Status(models.TextChoices):
        READY = "ready", "Ready"
        CLEANING = "cleaning", "Cleaning"
        MAINTENANCE = "maintenance", "Maintenance"
        OUT_OF_SERVICE = "out_of_service", "Out of Service"

    number = models.CharField(max_length=10, unique=True)
    floor = models.PositiveSmallIntegerField()
    room_type = models.ForeignKey(
        RoomType,
        on_delete=models.PROTECT,
        related_name="rooms",
    )
    price_override = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text="Leave empty to use the room type's base price.",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.READY,
    )
    status_updated_at = models.DateTimeField(default=timezone.now)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["floor", "number"]
        indexes = [models.Index(fields=["floor", "status"])]

    def __str__(self):
        return f"Room {self.number}"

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
