from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.persian import format_toman, jalali_format, parse_date
from accounts.roles import ADMIN, RECEPTION

from . import services
from .services import calculate_total, find_conflicts
from rooms.models import Room

from .forms import ReservationFilterForm, ReservationForm
from .models import Reservation

ROLES = (ADMIN, RECEPTION)

# URL action name -> (service function, success message)
ACTIONS = {
    "confirm": (services.confirm_reservation, "رزرو تأیید شد."),
    "check-in": (services.check_in_reservation, "ورود مهمان ثبت شد."),
    "check-out": (services.check_out_reservation, "خروج مهمان ثبت شد."),
    "cancel": (services.cancel_reservation, "رزرو لغو شد."),
}


def _reservation_queryset():
    return Reservation.objects.select_related("guest", "room", "room__room_type")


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
            messages.success(request, "رزرو ثبت شد.")
            return redirect("reservations:detail", pk=reservation.pk)
    return render(request, "reservations/form.html", {
        "form": form, "title": "رزرو جدید", "cancel_href": reverse("reservations:list"),
        "submit_label": "ثبت رزرو",
    })


@role_required(*ROLES)
def reservation_edit(request, pk):
    reservation = get_object_or_404(_reservation_queryset(), pk=pk)
    if not reservation.is_editable:
        messages.error(request, "فقط رزروهای در انتظار تأیید یا تأییدشده قابل ویرایش هستند.")
        return redirect("reservations:detail", pk=reservation.pk)

    form = ReservationForm(request.POST or None, instance=reservation, user=request.user)
    if request.method == "POST" and form.is_valid():
        reservation = form.save(commit=False)
        try:
            services.save_reservation(reservation, request.user)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, "رزرو به‌روز شد.")
            return redirect("reservations:detail", pk=reservation.pk)
    return render(request, "reservations/form.html", {
        "form": form, "title": "ویرایش رزرو", "cancel_href": reverse("reservations:detail", args=[pk]),
        "submit_label": "ذخیره تغییرات",
    })


@role_required(*ROLES)
@require_POST
def reservation_action(request, pk, action):
    if action not in ACTIONS:
        raise Http404
    handler, success_message = ACTIONS[action]
    reservation = get_object_or_404(_reservation_queryset(), pk=pk)
    try:
        handler(reservation, request.user)
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        messages.success(request, success_message)
    return redirect("reservations:detail", pk=reservation.pk)


@role_required(ADMIN)
def reservation_delete(request, pk):
    reservation = get_object_or_404(_reservation_queryset(), pk=pk)
    # Reservations that were part of a real stay are kept as history.
    deletable = reservation.status in (Reservation.Status.PENDING, Reservation.Status.CANCELLED)
    if not deletable:
        messages.error(request, "فقط رزروهای در انتظار تأیید یا لغوشده قابل حذف هستند.")
        return redirect("reservations:detail", pk=reservation.pk)
    if request.method == "POST":
        reservation.delete()
        messages.success(request, "رزرو حذف شد.")
        return redirect("reservations:list")
    return render(request, "confirm_delete.html", {
        "title": "حذف این رزرو؟",
        "message": f"{reservation.guest} · اتاق {reservation.room.number} · {jalali_format(reservation.check_in)}. این کار قابل بازگشت نیست.",
        "cancel_href": reverse("reservations:detail", args=[pk]),
    })


@role_required(*ROLES)
def reservation_quote(request):
    """
    Live price and availability for the reservation form.

    The form asks this endpoint while the person types, so the preview always follows the
    same server rules (Jalali parsing, availability, price) as the final save.
    """
    try:
        room = Room.objects.select_related("room_type").get(pk=request.GET.get("room"))
        check_in = parse_date(request.GET.get("check_in", ""))
        check_out = parse_date(request.GET.get("check_out", ""))
    except (Room.DoesNotExist, ValueError, TypeError):
        return JsonResponse({"ready": False})
    if check_out <= check_in:
        return JsonResponse({"ready": True, "error": "تاریخ خروج باید بعد از تاریخ ورود باشد."})

    exclude = request.GET.get("exclude")
    conflict = find_conflicts(room, check_in, check_out, exclude_pk=int(exclude) if exclude and exclude.isdigit() else None).first()
    guests = request.GET.get("guests", "")
    warnings = []
    if conflict:
        warnings.append(
            f"اتاق {room.number} از {jalali_format(conflict.check_in, 'j F')} تا {jalali_format(conflict.check_out, 'j F')} رزرو شده است."
        )
    if guests.isdigit() and int(guests) > room.capacity:
        warnings.append(f"ظرفیت این اتاق حداکثر {room.capacity} نفر است.")
    nights = (check_out - check_in).days
    return JsonResponse({
        "ready": True,
        "nights": nights,
        "price_per_night": format_toman(room.price_per_night),
        "total": format_toman(calculate_total(room, check_in, check_out)),
        "warnings": warnings,
    })
