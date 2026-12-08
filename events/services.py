"""Event and venue booking rules (kept deliberately smaller than the reservation rules)."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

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
            f"{event.venue.name} is already booked for \"{conflict.title}\" "
            f"({timezone.localtime(conflict.start_datetime):%d %b %H:%M} to "
            f"{timezone.localtime(conflict.end_datetime):%d %b %H:%M})."
        )
    if event.pk is None and user is not None:
        event.created_by = user
    event.save()
    return event


def _require_status(event, allowed, verb):
    if event.status not in allowed:
        names = " or ".join(Status(s).label for s in allowed)
        raise ValidationError(f"Only {names} events can be {verb}.")


@transaction.atomic
def confirm_event(event, user=None):
    _require_status(event, [Status.PLANNED], "confirmed")
    event.status = Status.CONFIRMED
    event.save(update_fields=["status"])
    return event


@transaction.atomic
def complete_event(event, user=None):
    _require_status(event, [Status.CONFIRMED], "completed")
    if event.start_datetime > timezone.now():
        raise ValidationError("An event cannot be completed before it has started.")
    event.status = Status.COMPLETED
    event.save(update_fields=["status"])
    return event


@transaction.atomic
def cancel_event(event, user=None):
    _require_status(event, [Status.PLANNED, Status.CONFIRMED], "cancelled")
    event.status = Status.CANCELLED
    event.save(update_fields=["status"])
    return event
