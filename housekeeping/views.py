from collections import Counter

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.roles import ALL_ROLES
from reservations.models import Reservation
from rooms.forms import RoomStatusForm
from rooms.models import Room
from rooms.services import decorate_rooms, rooms_queryset

from .models import HousekeepingLog
from .services import set_room_status

# Front desk, housekeeping and admins all work from this page; every change is logged.
ROLES = ALL_ROLES


@role_required(*ROLES)
def board(request):
    rooms = decorate_rooms(rooms_queryset())
    counts = Counter(room.display_status for room in rooms)

    # Rooms with a guest arriving today are cleaned first, then the longest-waiting rooms.
    arriving_today = set(
        Reservation.objects.filter(status=Reservation.Status.CONFIRMED, check_in=timezone.localdate())
        .values_list("room_id", flat=True)
    )
    needs_cleaning = sorted(
        (room for room in rooms if room.display_status == "cleaning"),
        key=lambda room: (room.pk not in arriving_today, room.status_updated_at),
    )
    for room in needs_cleaning:
        room.arrives_today = room.pk in arriving_today

    blocked = [room for room in rooms if room.display_status in ("maintenance", "out_of_service")]

    return render(request, "housekeeping/board.html", {
        "counts": {
            "cleaning": counts["cleaning"],
            "blocked": counts["maintenance"] + counts["out_of_service"],
            "available": counts["available"],
            "occupied": counts["occupied"],
        },
        "needs_cleaning": needs_cleaning,
        "blocked": blocked,
        "recent_logs": HousekeepingLog.objects.select_related("room", "changed_by")[:10],
        "page_obj": Paginator(rooms, 15).get_page(request.GET.get("page")),
        "status_choices": Room.Status.choices,
    })


@role_required(*ROLES)
@require_POST
def mark_cleaned(request, pk):
    room = get_object_or_404(Room, pk=pk)
    if room.status != Room.Status.CLEANING:
        messages.error(request, f"اتاق {room.number} در انتظار نظافت نیست.")
    else:
        try:
            set_room_status(room, Room.Status.READY, request.user, "Cleaned")
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, f"اتاق {room.number} تمیز و آماده شد.")
    return redirect("housekeeping:board")


@role_required(*ROLES)
@require_POST
def change_status(request, pk):
    room = get_object_or_404(Room, pk=pk)
    form = RoomStatusForm(request.POST)
    if not form.is_valid():
        messages.error(request, "یک وضعیت معتبر انتخاب کنید.")
    else:
        try:
            set_room_status(room, form.cleaned_data["status"], request.user, form.cleaned_data["note"])
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, f"وضعیت اتاق {room.number} به «{room.get_status_display()}» تغییر کرد.")
    return redirect("housekeeping:board")
