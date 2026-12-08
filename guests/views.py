from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Max, ProtectedError, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from accounts.decorators import role_required
from accounts.roles import ADMIN, RECEPTION
from reservations.models import Reservation

from .forms import GuestForm
from .models import Guest

ROLES = (ADMIN, RECEPTION)


def _redirect_after_create(request, guest):
    """
    Return to the page that sent the user here (for example the reservation form),
    passing the new guest along so it can be pre-selected. Only local URLs are followed.
    """
    target = request.GET.get("next")
    if target and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        separator = "&" if "?" in target else "?"
        return redirect(f"{target}{separator}guest={guest.pk}")
    return redirect("guests:detail", pk=guest.pk)


@role_required(*ROLES)
def guest_list(request):
    query = request.GET.get("q", "").strip()
    guests = Guest.objects.annotate(
        stay_count=Count("reservations", filter=~Q(reservations__status=Reservation.Status.CANCELLED)),
        last_stay=Max("reservations__check_in", filter=~Q(reservations__status=Reservation.Status.CANCELLED)),
    )
    for term in query.split():
        guests = guests.filter(
            Q(first_name__icontains=term)
            | Q(last_name__icontains=term)
            | Q(email__icontains=term)
            | Q(phone__icontains=term)
            | Q(national_id__icontains=term)
        )
    page_obj = Paginator(guests, 15).get_page(request.GET.get("page"))
    return render(request, "guests/list.html", {"page_obj": page_obj, "query": query})


@role_required(*ROLES)
def guest_detail(request, pk):
    guest = get_object_or_404(Guest, pk=pk)
    history = list(guest.reservations.select_related("room", "room__room_type").order_by("-check_in"))
    counted = [r for r in history if r.status != Reservation.Status.CANCELLED]
    return render(request, "guests/detail.html", {
        "guest": guest,
        "history": history,
        "stay_count": len(counted),
        "night_count": sum(r.nights for r in counted),
        "total_booked": sum(r.total_price for r in counted),
    })


@role_required(*ROLES)
def guest_create(request):
    form = GuestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        guest = form.save()
        messages.success(request, f"Guest {guest.full_name} added.")
        return _redirect_after_create(request, guest)
    return render(request, "form_page.html", {
        "form": form, "title": "New guest", "submit_label": "Add guest", "cancel_href": reverse("guests:list"),
    })


@role_required(*ROLES)
def guest_edit(request, pk):
    guest = get_object_or_404(Guest, pk=pk)
    form = GuestForm(request.POST or None, instance=guest)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Guest details updated.")
        return redirect("guests:detail", pk=guest.pk)
    return render(request, "form_page.html", {
        "form": form, "title": f"Edit {guest.full_name}", "submit_label": "Save changes",
        "cancel_href": reverse("guests:detail", args=[guest.pk]),
    })


@role_required(ADMIN)
def guest_delete(request, pk):
    guest = get_object_or_404(Guest, pk=pk)
    if request.method == "POST":
        try:
            guest.delete()
        except ProtectedError:
            messages.error(request, f"{guest.full_name} has reservations and cannot be deleted.")
            return redirect("guests:detail", pk=guest.pk)
        messages.success(request, f"Guest {guest.full_name} deleted.")
        return redirect("guests:list")
    return render(request, "confirm_delete.html", {
        "title": f"Delete {guest.full_name}?",
        "message": "Guests with reservations cannot be deleted, so their history stays intact.",
        "cancel_href": reverse("guests:detail", args=[guest.pk]),
    })
