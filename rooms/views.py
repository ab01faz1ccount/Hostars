from collections import Counter
from itertools import groupby
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.roles import ADMIN, RECEPTION
from housekeeping.services import set_room_status
from reservations.models import Reservation

from .forms import RoomForm, RoomStatusForm, RoomTypeForm
from .models import Room, RoomType
from .services import STATUS_LABELS, decorate_rooms, rooms_queryset

VIEW_ROLES = (ADMIN, RECEPTION)


def _query_url(request, **changes):
    """Current query string with some parameters replaced; empty values are dropped."""
    params = request.GET.copy()
    params.pop("page", None)
    for key, value in changes.items():
        if value in (None, ""):
            params.pop(key, None)
        else:
            params[key] = value
    return f"?{params.urlencode()}" if params else "?"


# ---------------------------------------------------------------- rooms

@role_required(*VIEW_ROLES)
def room_overview(request):
    all_rooms = decorate_rooms(rooms_queryset())
    counts = Counter(room.display_status for room in all_rooms)

    status_filter = request.GET.get("status", "")
    if status_filter not in STATUS_LABELS:
        status_filter = ""
    floor_param = request.GET.get("floor", "")
    floor_filter = int(floor_param) if floor_param.isdigit() else None

    # The room count is small, so filtering the derived status in Python keeps the code simple.
    rooms = [
        room
        for room in all_rooms
        if (not status_filter or room.display_status == status_filter)
        and (floor_filter is None or room.floor == floor_filter)
    ]

    view_mode = "table" if request.GET.get("view") == "table" else "floors"
    context = {
        "view_mode": view_mode,
        "status_filter": status_filter,
        "floor_filter": floor_filter,
        "floor_choices": sorted({room.floor for room in all_rooms}),
        "total_rooms": len(all_rooms),
        "status_chips": [
            {
                "key": key,
                "label": label,
                "count": counts.get(key, 0),
                "active": key == status_filter,
                "url": _query_url(request, status=None if key == status_filter else key),
            }
            for key, label in STATUS_LABELS.items()
        ],
        "all_url": _query_url(request, status=None),
        "floors_url": _query_url(request, view=None),
        "table_url": _query_url(request, view="table"),
    }

    if view_mode == "table":
        context["page_obj"] = Paginator(rooms, 20).get_page(request.GET.get("page"))
    else:
        context["floors"] = [
            {"floor": floor, "rooms": list(group)}
            for floor, group in groupby(rooms, key=lambda room: room.floor)
        ]
    return render(request, "rooms/overview.html", context)


@role_required(*VIEW_ROLES)
def room_detail(request, pk):
    room = get_object_or_404(rooms_queryset(), pk=pk)
    decorate_rooms([room])
    today = timezone.localdate()
    upcoming = (
        room.reservations.filter(
            status__in=[Reservation.Status.PENDING, Reservation.Status.CONFIRMED],
            check_out__gte=today,
        )
        .select_related("guest")
        .order_by("check_in")[:5]
    )
    return render(
        request,
        "rooms/detail.html",
        {
            "room": room,
            "upcoming_reservations": upcoming,
            "status_logs": room.status_logs.select_related("changed_by")[:5],
            "status_form": RoomStatusForm(initial={"status": room.status}),
        },
    )


@role_required(ADMIN)
def room_create(request):
    form = RoomForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        room = form.save()
        messages.success(request, f"Room {room.number} created.")
        return redirect("rooms:detail", pk=room.pk)
    return render(request, "form_page.html", {
        "form": form, "title": "New room", "cancel_href": reverse("rooms:overview"), "submit_label": "Create room",
    })


@role_required(ADMIN)
def room_edit(request, pk):
    room = get_object_or_404(Room, pk=pk)
    form = RoomForm(request.POST or None, instance=room)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Room {room.number} updated.")
        return redirect("rooms:detail", pk=room.pk)
    return render(request, "form_page.html", {
        "form": form, "title": f"Edit room {room.number}", "cancel_href": reverse("rooms:detail", args=[room.pk]), "submit_label": "Save changes",
    })


@role_required(ADMIN)
def room_delete(request, pk):
    room = get_object_or_404(Room, pk=pk)
    if request.method == "POST":
        try:
            room.delete()
        except ProtectedError:
            messages.error(
                request,
                f"Room {room.number} has reservations and cannot be deleted. Set it to Out of Service instead.",
            )
            return redirect("rooms:detail", pk=room.pk)
        messages.success(request, f"Room {room.number} deleted.")
        return redirect("rooms:overview")
    return render(request, "confirm_delete.html", {
        "title": f"Delete room {room.number}?",
        "message": "This cannot be undone. Rooms with reservations cannot be deleted.",
        "cancel_href": reverse("rooms:detail", args=[room.pk]),
    })


@role_required(ADMIN)
@require_POST
def room_set_status(request, pk):
    room = get_object_or_404(Room, pk=pk)
    form = RoomStatusForm(request.POST)
    if form.is_valid():
        try:
            set_room_status(room, form.cleaned_data["status"], request.user, form.cleaned_data["note"])
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, f"Room {room.number} is now {room.get_status_display()}.")
    else:
        messages.error(request, "Choose a valid status.")
    return redirect("rooms:detail", pk=room.pk)


# ---------------------------------------------------------------- room types

@role_required(ADMIN)
def roomtype_list(request):
    room_types = RoomType.objects.annotate(room_count=Count("rooms"))
    return render(request, "rooms/roomtype_list.html", {"room_types": room_types})


@role_required(ADMIN)
def roomtype_create(request):
    form = RoomTypeForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        room_type = form.save()
        messages.success(request, f"Room type {room_type.name} created.")
        return redirect("rooms:type_list")
    return render(request, "form_page.html", {
        "form": form, "title": "New room type", "cancel_href": reverse("rooms:type_list"), "submit_label": "Create room type",
    })


@role_required(ADMIN)
def roomtype_edit(request, pk):
    room_type = get_object_or_404(RoomType, pk=pk)
    form = RoomTypeForm(request.POST or None, request.FILES or None, instance=room_type)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"Room type {room_type.name} updated.")
        return redirect("rooms:type_list")
    return render(request, "form_page.html", {
        "form": form, "title": f"Edit {room_type.name}", "cancel_href": reverse("rooms:type_list"), "submit_label": "Save changes",
    })


@role_required(ADMIN)
def roomtype_delete(request, pk):
    room_type = get_object_or_404(RoomType, pk=pk)
    if request.method == "POST":
        try:
            room_type.delete()
        except ProtectedError:
            messages.error(request, f"{room_type.name} is used by existing rooms and cannot be deleted.")
        else:
            messages.success(request, f"Room type {room_type.name} deleted.")
        return redirect("rooms:type_list")
    return render(request, "confirm_delete.html", {
        "title": f"Delete {room_type.name}?",
        "message": "Room types that are used by rooms cannot be deleted.",
        "cancel_href": reverse("rooms:type_list"),
    })
