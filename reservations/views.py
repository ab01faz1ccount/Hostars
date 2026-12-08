from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.roles import ADMIN, RECEPTION

from . import services
from .forms import ReservationFilterForm, ReservationForm
from .models import Reservation

ROLES = (ADMIN, RECEPTION)

# URL action name -> (service function, past-tense text for the success message)
ACTIONS = {
    "confirm": (services.confirm_reservation, "confirmed"),
    "check-in": (services.check_in_reservation, "checked in"),
    "check-out": (services.check_out_reservation, "checked out"),
    "cancel": (services.cancel_reservation, "cancelled"),
}


def _reservation_queryset():
    return Reservation.objects.select_related("guest", "room", "room__room_type")


def _room_data(form):
    """Price and capacity per room, used by the form's live price estimate."""
    return {
        str(room.pk): {"price": str(room.price_per_night), "capacity": room.capacity}
        for room in form.fields["room"].queryset
    }


@role_required(*ROLES)
def reservation_list(request):
    filter_form = ReservationFilterForm(request.GET or None)
    reservations = _reservation_queryset()

    if filter_form.is_valid():
        data = filter_form.cleaned_data
        for term in data["q"].split():
            reservations = reservations.filter(
                Q(guest__first_name__icontains=term)
                | Q(guest__last_name__icontains=term)
                | Q(guest__email__icontains=term)
                | Q(guest__phone__icontains=term)
                | Q(room__number__icontains=term)
            )
        if data["status"]:
            reservations = reservations.filter(status=data["status"])
        # Date filters select stays that overlap the chosen range.
        if data["date_from"]:
            reservations = reservations.filter(check_out__gte=data["date_from"])
        if data["date_to"]:
            reservations = reservations.filter(check_in__lte=data["date_to"])

    page_obj = Paginator(reservations, 15).get_page(request.GET.get("page"))
    return render(request, "reservations/list.html", {"page_obj": page_obj, "filter_form": filter_form})


@role_required(*ROLES)
def reservation_detail(request, pk):
    reservation = get_object_or_404(_reservation_queryset(), pk=pk)
    return render(request, "reservations/detail.html", {"reservation": reservation})


@role_required(*ROLES)
def reservation_create(request):
    initial = {key: request.GET[key] for key in ("guest", "room", "check_in", "check_out") if key in request.GET}
    form = ReservationForm(request.POST or None, user=request.user, initial=initial)
    if request.method == "POST" and form.is_valid():
        reservation = form.save(commit=False)
        try:
            services.save_reservation(reservation, request.user)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, "Reservation created.")
            return redirect("reservations:detail", pk=reservation.pk)
    return render(request, "reservations/form.html", {
        "form": form, "title": "New reservation", "cancel_href": reverse("reservations:list"),
        "submit_label": "Create reservation", "room_data": _room_data(form),
    })


@role_required(*ROLES)
def reservation_edit(request, pk):
    reservation = get_object_or_404(_reservation_queryset(), pk=pk)
    if not reservation.is_editable:
        messages.error(request, "Only pending or confirmed reservations can be edited.")
        return redirect("reservations:detail", pk=reservation.pk)

    form = ReservationForm(request.POST or None, instance=reservation, user=request.user)
    if request.method == "POST" and form.is_valid():
        reservation = form.save(commit=False)
        try:
            services.save_reservation(reservation, request.user)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, "Reservation updated.")
            return redirect("reservations:detail", pk=reservation.pk)
    return render(request, "reservations/form.html", {
        "form": form, "title": "Edit reservation", "cancel_href": reverse("reservations:detail", args=[pk]),
        "submit_label": "Save changes", "room_data": _room_data(form),
    })


@role_required(*ROLES)
@require_POST
def reservation_action(request, pk, action):
    if action not in ACTIONS:
        raise Http404
    handler, past_tense = ACTIONS[action]
    reservation = get_object_or_404(_reservation_queryset(), pk=pk)
    try:
        handler(reservation, request.user)
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        messages.success(request, f"Reservation {past_tense}.")
    return redirect("reservations:detail", pk=reservation.pk)


@role_required(ADMIN)
def reservation_delete(request, pk):
    reservation = get_object_or_404(_reservation_queryset(), pk=pk)
    # Reservations that were part of a real stay are kept as history.
    deletable = reservation.status in (Reservation.Status.PENDING, Reservation.Status.CANCELLED)
    if not deletable:
        messages.error(request, "Only pending or cancelled reservations can be deleted.")
        return redirect("reservations:detail", pk=reservation.pk)
    if request.method == "POST":
        reservation.delete()
        messages.success(request, "Reservation deleted.")
        return redirect("reservations:list")
    return render(request, "confirm_delete.html", {
        "title": "Delete this reservation?",
        "message": f"{reservation.guest} · room {reservation.room.number} · {reservation.check_in:%d %b %Y}. This cannot be undone.",
        "cancel_href": reverse("reservations:detail", args=[pk]),
    })
