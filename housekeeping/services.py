from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from reservations.models import Reservation
from rooms.models import Room

from .models import HousekeepingLog


@transaction.atomic
def set_room_status(room, new_status, user=None, note=""):
    """
    Change a room's operational status and record the change in the log.

    The status update and the log entry succeed or fail together.
    """
    if new_status not in Room.Status.values:
        raise ValidationError("Unknown room status.")
    if new_status == room.status:
        return room
    if room.reservations.filter(status=Reservation.Status.CHECKED_IN).exists():
        raise ValidationError("A guest is currently checked in. Check them out before changing the room status.")

    HousekeepingLog.objects.create(
        room=room,
        old_status=room.status,
        new_status=new_status,
        changed_by=user,
        note=note,
    )
    room.status = new_status
    room.status_updated_at = timezone.now()
    room.save(update_fields=["status", "status_updated_at"])
    return room
