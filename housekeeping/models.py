from django.conf import settings
from django.db import models

from rooms.models import Room


class HousekeepingLog(models.Model):
    """History of operational status changes for a room."""

    room = models.ForeignKey(
        "rooms.Room",
        on_delete=models.CASCADE,
        related_name="status_logs",
        verbose_name="اتاق",
    )
    old_status = models.CharField("وضعیت قبلی", max_length=20, choices=Room.Status.choices)
    new_status = models.CharField("وضعیت جدید", max_length=20, choices=Room.Status.choices)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="housekeeping_logs",
        verbose_name="تغییردهنده",
    )
    changed_at = models.DateTimeField("زمان تغییر", auto_now_add=True)
    note = models.CharField("توضیح", max_length=200, blank=True)

    class Meta:
        ordering = ["-changed_at"]
        verbose_name = "گزارش تغییر وضعیت"
        verbose_name_plural = "گزارش‌های تغییر وضعیت"

    def __str__(self):
        return f"{self.room}: {self.old_status} -> {self.new_status}"
