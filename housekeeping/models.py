from django.conf import settings
from django.db import models

from rooms.models import Room


class HousekeepingLog(models.Model):
    """History of operational status changes for a room."""

    room = models.ForeignKey(
        "rooms.Room",
        on_delete=models.CASCADE,
        related_name="status_logs",
    )
    old_status = models.CharField(max_length=20, choices=Room.Status.choices)
    new_status = models.CharField(max_length=20, choices=Room.Status.choices)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="housekeeping_logs",
    )
    changed_at = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-changed_at"]

    def __str__(self):
        return f"{self.room}: {self.old_status} -> {self.new_status}"
