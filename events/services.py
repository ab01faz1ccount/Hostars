"""Event and venue booking rules (kept deliberately smaller than the reservation rules)."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from accounts.persian import jalali_format

from .models import Event, Venue

Status = Event.Status


def find_conflicts(venue, start, end, exclude_pk=None):
    """
    Blocking events at the same venue that overlap the requested time range.

    Ranges are half-open, so an event ending at 14:00 does not conflict with one
    starting at 14:00. Cancelled events never block a venue.
    """
    conflicts = Event.objects.filter(
        venue=venue,
        status__in=Event.BLOCKING_STATUSES,
        start_datetime__lt=end,
        end_datetime__gt=start,
    )
    if exclude_pk:
        conflicts = conflicts.exclude(pk=exclude_pk)
    return conflicts


@transaction.atomic
def save_event(event, user=None):
    """Create or update an event after a final conflict check inside the transaction."""
    Venue.objects.select_for_update().get(pk=event.venue_id)

    conflict = find_conflicts(event.venue, event.start_datetime, event.end_datetime, exclude_pk=event.pk).first()
    if conflict:
        raise ValidationError(
            f"سالن {event.venue.name} برای «{conflict.title}» "
            f"({jalali_format(conflict.start_datetime, 'j F H:i')} تا {jalali_format(conflict.end_datetime, 'j F H:i')}) "
            "رزرو شده است."
        )
    if event.pk is None and user is not None:
        event.created_by = user
    event.save()
    return event


def _require_status(event, allowed):
    if event.status not in allowed:
        names = " یا ".join(f"«{Status(status).label}»" for status in allowed)
        raise ValidationError(f"این عملیات فقط برای رویدادهای {names} ممکن است.")


@transaction.atomic
def confirm_event(event, user=None):
    _require_status(event, [Status.PLANNED])
    event.status = Status.CONFIRMED
    event.save(update_fields=["status"])
    return event


@transaction.atomic
def complete_event(event, user=None):
    _require_status(event, [Status.CONFIRMED])
    if event.start_datetime > timezone.now():
        raise ValidationError("رویدادی که هنوز شروع نشده را نمی‌توان «برگزارشده» ثبت کرد.")
    event.status = Status.COMPLETED
    event.save(update_fields=["status"])
    return event


@transaction.atomic
def cancel_event(event, user=None):
    _require_status(event, [Status.PLANNED, Status.CONFIRMED])
    event.status = Status.CANCELLED
    event.save(update_fields=["status"])
    return event
