from django.db.models import Prefetch

from reservations.models import Reservation

from .models import Room

# Statuses shown to staff. "available" and "occupied" are derived, the rest map to Room.status.
STATUS_LABELS = {
    "available": "خالی",
    "occupied": "اشغال",
    "cleaning": "در حال نظافت",
    "maintenance": "تعمیرات",
    "out_of_service": "خارج از سرویس",
}


def rooms_queryset():
    """Rooms with their room type and the checked-in reservation (if any) loaded in two queries."""
    checked_in = Reservation.objects.filter(status=Reservation.Status.CHECKED_IN).select_related("guest")
    return Room.objects.select_related("room_type").prefetch_related(
        Prefetch("reservations", queryset=checked_in, to_attr="current_reservations")
    )


def _display_status(room):
    # Maintenance and out-of-service come first because they are decided by staff
    # and make the room unusable, even if a guest is still registered in it.
    if room.status in (Room.Status.MAINTENANCE, Room.Status.OUT_OF_SERVICE):
        return room.status
    if room.current_reservation:
        return "occupied"
    if room.status == Room.Status.CLEANING:
        return "cleaning"
    return "available"


def decorate_rooms(rooms):
    """Attach `current_reservation`, `display_status` and `display_label` to each room."""
    rooms = list(rooms)
    for room in rooms:
        room.current_reservation = room.current_reservations[0] if room.current_reservations else None
        room.display_status = _display_status(room)
        room.display_label = STATUS_LABELS[room.display_status]
    return rooms
