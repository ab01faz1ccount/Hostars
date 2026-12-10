"""
Reservation business rules.

Views and forms stay thin; everything that decides whether a booking or a
status transition is allowed lives here so it can be tested on its own.
"""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from housekeeping.services import set_room_status
from accounts.persian import jalali_format
from rooms.models import Room

from .models import Reservation

Status = Reservation.Status


def find_conflicts(room, check_in, check_out, exclude_pk=None):
    """
    Blocking reservations that overlap the requested stay.

    Stays are half-open: a guest leaving on the 10th does not conflict with a
    guest arriving on the 10th. Cancelled and checked-out reservations never block.
    """
    conflicts = Reservation.objects.filter(
        room=room,
        status__in=Reservation.BLOCKING_STATUSES,
        check_in__lt=check_out,
        check_out__gt=check_in,
    ).select_related("guest")
    if exclude_pk:
        conflicts = conflicts.exclude(pk=exclude_pk)
    return conflicts


def calculate_total(room, check_in, check_out):
    return room.price_per_night * (check_out - check_in).days


@transaction.atomic
def save_reservation(reservation, user=None):
    """
    Create or update a reservation after the final availability check.

    The form already reports conflicts to the user; this check runs again inside
    the transaction (with the room row locked where the database supports it) so
    two simultaneous requests cannot both book the same dates.
    """
    Room.objects.select_for_update().get(pk=reservation.room_id)

    conflict = find_conflicts(
        reservation.room, reservation.check_in, reservation.check_out, exclude_pk=reservation.pk
    ).first()
    if conflict:
        raise ValidationError(
            f"اتاق {reservation.room.number} از {jalali_format(conflict.check_in, 'j F')} "
            f"تا {jalali_format(conflict.check_out, 'j F')} رزرو شده است."
        )
    # The total is always calculated on the server; any submitted value is ignored.
    reservation.total_price = calculate_total(reservation.room, reservation.check_in, reservation.check_out)
    if reservation.pk is None and user is not None:
        reservation.created_by = user
    reservation.save()
    return reservation


def _require_status(reservation, allowed):
    if reservation.status not in allowed:
        names = " یا ".join(f"«{Status(status).label}»" for status in allowed)
        raise ValidationError(f"این عملیات فقط برای رزروهای {names} ممکن است.")


@transaction.atomic
def confirm_reservation(reservation, user=None):
    _require_status(reservation, [Status.PENDING])
    reservation.status = Status.CONFIRMED
    reservation.save(update_fields=["status", "updated_at"])
    return reservation


@transaction.atomic
def check_in_reservation(reservation, user=None):
    _require_status(reservation, [Status.CONFIRMED])
    today = timezone.localdate()
    if not reservation.check_in <= today < reservation.check_out:
        raise ValidationError("ثبت ورود فقط از روز ورود تا یک روز قبل از خروج ممکن است.")

    room = reservation.room
    if room.status != Room.Status.READY:
        raise ValidationError(f"اتاق {room.number} آماده نیست ({room.get_status_display()}).")
    if Reservation.objects.filter(room=room, status=Status.CHECKED_IN).exclude(pk=reservation.pk).exists():
        raise ValidationError(f"مهمان دیگری هنوز در اتاق {room.number} مقیم است.")

    reservation.status = Status.CHECKED_IN
    reservation.checked_in_at = timezone.now()
    reservation.save(update_fields=["status", "checked_in_at", "updated_at"])
    return reservation


@transaction.atomic
def check_out_reservation(reservation, user=None):
    _require_status(reservation, [Status.CHECKED_IN])
    reservation.status = Status.CHECKED_OUT
    reservation.checked_out_at = timezone.now()
    reservation.save(update_fields=["status", "checked_out_at", "updated_at"])
    # Saved first: set_room_status refuses to touch a room that still has a checked-in guest.
    set_room_status(reservation.room, Room.Status.CLEANING, user, f"خروج {reservation.guest}")
    return reservation


@transaction.atomic
def cancel_reservation(reservation, user=None):
    _require_status(reservation, [Status.PENDING, Status.CONFIRMED])
    reservation.status = Status.CANCELLED
    reservation.save(update_fields=["status", "updated_at"])
    return reservation
