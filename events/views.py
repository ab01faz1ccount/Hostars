from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, ProtectedError, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.roles import ADMIN, RECEPTION

from . import services
from .forms import EventFilterForm, EventForm, VenueForm
from .models import Event, Venue

ROLES = (ADMIN, RECEPTION)

ACTIONS = {
    "confirm": (services.confirm_event, "رویداد تأیید شد."),
    "complete": (services.complete_event, "رویداد برگزارشده ثبت شد."),
    "cancel": (services.cancel_event, "رویداد لغو شد."),
}


# ---------------------------------------------------------------- events

@role_required(*ROLES)
def event_list(request):
    filter_form = EventFilterForm(request.GET or None)
    events = Event.objects.select_related("venue")
    when = "upcoming"

    if filter_form.is_valid():
        data = filter_form.cleaned_data
        when = data["when"] or "upcoming"
        for term in data["q"].split():
            events = events.filter(
                Q(title__icontains=term) | Q(organizer_name__icontains=term) | Q(organizer_email__icontains=term)
            )
        if data["status"]:
            events = events.filter(status=data["status"])
        if data["venue"]:
            events = events.filter(venue=data["venue"])

    now = timezone.now()
    if when == "upcoming":
        events = events.filter(end_datetime__gte=now).order_by("start_datetime")
    elif when == "past":
        events = events.filter(end_datetime__lt=now).order_by("-start_datetime")
    else:
        events = events.order_by("-start_datetime")

    page_obj = Paginator(events, 15).get_page(request.GET.get("page"))
    return render(request, "events/event_list.html", {"page_obj": page_obj, "filter_form": filter_form, "when": when})


@role_required(*ROLES)
def event_detail(request, pk):
    event = get_object_or_404(Event.objects.select_related("venue", "created_by"), pk=pk)
    return render(request, "events/event_detail.html", {"event": event})


@role_required(*ROLES)
def event_create(request):
    initial = {key: request.GET[key] for key in ("venue",) if key in request.GET}
    form = EventForm(request.POST or None, user=request.user, initial=initial)
    if request.method == "POST" and form.is_valid():
        event = form.save(commit=False)
        try:
            services.save_event(event, request.user)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, "رویداد ثبت شد.")
            return redirect("events:detail", pk=event.pk)
    return render(request, "form_page.html", {
        "form": form, "title": "رویداد جدید", "submit_label": "ثبت رویداد", "cancel_href": reverse("events:list"),
    })


@role_required(*ROLES)
def event_edit(request, pk):
    event = get_object_or_404(Event.objects.select_related("venue"), pk=pk)
    if not event.is_editable:
        messages.error(request, "فقط رویدادهای برنامه‌ریزی‌شده یا تأییدشده قابل ویرایش هستند.")
        return redirect("events:detail", pk=event.pk)

    form = EventForm(request.POST or None, instance=event, user=request.user)
    if request.method == "POST" and form.is_valid():
        event = form.save(commit=False)
        try:
            services.save_event(event, request.user)
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, "رویداد به‌روز شد.")
            return redirect("events:detail", pk=event.pk)
    return render(request, "form_page.html", {
        "form": form, "title": "ویرایش رویداد", "submit_label": "ذخیره تغییرات",
        "cancel_href": reverse("events:detail", args=[pk]),
    })


@role_required(*ROLES)
@require_POST
def event_action(request, pk, action):
    if action not in ACTIONS:
        raise Http404
    handler, success_message = ACTIONS[action]
    event = get_object_or_404(Event.objects.select_related("venue"), pk=pk)
    try:
        handler(event, request.user)
    except ValidationError as error:
        messages.error(request, error.messages[0])
    else:
        messages.success(request, success_message)
    return redirect("events:detail", pk=event.pk)


@role_required(ADMIN)
def event_delete(request, pk):
    event = get_object_or_404(Event, pk=pk)
    if event.status not in (Event.Status.PLANNED, Event.Status.CANCELLED):
        messages.error(request, "فقط رویدادهای برنامه‌ریزی‌شده یا لغوشده قابل حذف هستند.")
        return redirect("events:detail", pk=event.pk)
    if request.method == "POST":
        event.delete()
        messages.success(request, "رویداد حذف شد.")
        return redirect("events:list")
    return render(request, "confirm_delete.html", {
        "title": f"حذف «{event.title}»؟", "message": "این کار قابل بازگشت نیست.",
        "cancel_href": reverse("events:detail", args=[pk]),
    })


# ---------------------------------------------------------------- venues

@role_required(*ROLES)
def venue_list(request):
    now = timezone.now()
    venues = Venue.objects.annotate(
        upcoming_count=Count(
            "events",
            filter=Q(events__end_datetime__gte=now, events__status__in=Event.BLOCKING_STATUSES),
        )
    )
    return render(request, "events/venue_list.html", {"venues": venues})


@role_required(*ROLES)
def venue_detail(request, pk):
    venue = get_object_or_404(Venue, pk=pk)
    upcoming = venue.events.filter(
        end_datetime__gte=timezone.now(), status__in=Event.BLOCKING_STATUSES
    ).order_by("start_datetime")[:10]
    return render(request, "events/venue_detail.html", {"venue": venue, "upcoming_events": upcoming})


@role_required(ADMIN)
def venue_create(request):
    form = VenueForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        venue = form.save()
        messages.success(request, f"سالن «{venue.name}» ساخته شد.")
        return redirect("events:venue_detail", pk=venue.pk)
    return render(request, "form_page.html", {
        "form": form, "title": "سالن جدید", "submit_label": "ساخت سالن", "cancel_href": reverse("events:venue_list"),
    })


@role_required(ADMIN)
def venue_edit(request, pk):
    venue = get_object_or_404(Venue, pk=pk)
    form = VenueForm(request.POST or None, instance=venue)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"سالن «{venue.name}» به‌روز شد.")
        return redirect("events:venue_detail", pk=venue.pk)
    return render(request, "form_page.html", {
        "form": form, "title": f"ویرایش «{venue.name}»", "submit_label": "ذخیره تغییرات",
        "cancel_href": reverse("events:venue_detail", args=[pk]),
    })


@role_required(ADMIN)
def venue_delete(request, pk):
    venue = get_object_or_404(Venue, pk=pk)
    if request.method == "POST":
        try:
            venue.delete()
        except ProtectedError:
            messages.error(request, f"«{venue.name}» رویداد دارد و قابل حذف نیست. به‌جای حذف آن را غیرفعال کنید.")
            return redirect("events:venue_detail", pk=venue.pk)
        messages.success(request, f"سالن «{venue.name}» حذف شد.")
        return redirect("events:venue_list")
    return render(request, "confirm_delete.html", {
        "title": f"حذف «{venue.name}»؟", "message": "سالنی که رویداد دارد حذف نمی‌شود.",
        "cancel_href": reverse("events:venue_detail", args=[pk]),
    })
