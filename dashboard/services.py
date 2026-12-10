"""
Dashboard statistics.

Every number is calculated from database records on each request. Definitions
(also shown in the README) are kept here so they are easy to find and defend:

- Occupancy % = occupied rooms / rooms that can be sold (rooms under maintenance
  or out of service are excluded from the denominator).
- Active reservations = pending, confirmed or checked-in stays that have not ended.
- Revenue = total price of confirmed, checked-in and checked-out reservations,
  attributed to the Jalali month of arrival. Payments and accounting are out of scope.
"""
from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone

from accounts.persian import MONTH_NAMES, jalali_format, jalali_month_start, shift_jalali_month, to_jalali
from events.models import Event
from reservations.models import Reservation
from rooms.services import decorate_rooms, rooms_queryset

Status = Reservation.Status

# Reservations that count towards revenue and towards occupied nights.
REVENUE_STATUSES = (Status.CONFIRMED, Status.CHECKED_IN, Status.CHECKED_OUT)
OCCUPANCY_DAYS_BACK = 7
OCCUPANCY_DAYS_AHEAD = 6
REVENUE_MONTHS = 6


# Every reservation that was not cancelled counts as an arrival on its check-in day,
# including guests who have already come and gone again.
ARRIVAL_STATUSES = (Status.PENDING, Status.CONFIRMED, Status.CHECKED_IN, Status.CHECKED_OUT)


def _stay_end(check_out, status, checked_out_at):
    """Last day of a stay: the real departure for guests who have left, otherwise the booked date."""
    if status == Status.CHECKED_OUT and checked_out_at:
        return timezone.localtime(checked_out_at).date()
    return check_out


def _percent(part, whole):
    return round(part / whole * 100) if whole else 0


def _room_stats():
    rooms = decorate_rooms(rooms_queryset())
    counts = Counter(room.display_status for room in rooms)
    out_of_use = counts["maintenance"] + counts["out_of_service"]
    sellable = len(rooms) - out_of_use
    return {
        "rooms": rooms,
        "total_rooms": len(rooms),
        "available": counts["available"],
        "occupied": counts["occupied"],
        "cleaning": counts["cleaning"],
        "out_of_use": out_of_use,
        "occupancy_percent": _percent(counts["occupied"], sellable),
    }


def _today_stats(today):
    arrivals = Reservation.objects.filter(check_in=today, status__in=ARRIVAL_STATUSES).aggregate(
        total=Count("id"),
        done=Count("id", filter=Q(status__in=[Status.CHECKED_IN, Status.CHECKED_OUT])),
    )
    # Departures: guests who already left today (real time) plus guests still due to leave today.
    # Older rows without a recorded time fall back to the booked check-out date.
    left_today = Q(status=Status.CHECKED_OUT) & (
        Q(checked_out_at__date=today) | Q(checked_out_at__isnull=True, check_out=today)
    )
    still_due = Q(status=Status.CHECKED_IN, check_out=today)
    departures = Reservation.objects.filter(left_today | still_due).aggregate(
        total=Count("id"), done=Count("id", filter=left_today)
    )
    return {
        "active_reservations": Reservation.objects.filter(
            status__in=Reservation.BLOCKING_STATUSES, check_out__gte=today
        ).count(),
        "arrivals_today": arrivals["total"],
        "arrivals_done": arrivals["done"],
        "departures_today": departures["total"],
        "departures_done": departures["done"],
    }


def _occupancy_series(today, sellable_rooms):
    """
    Occupancy for each night from a week ago to a week ahead; future nights are a forecast.
    Uses the same denominator as the occupancy KPI (rooms that can currently be sold).
    """
    days = [today + timedelta(days=offset) for offset in range(-OCCUPANCY_DAYS_BACK, OCCUPANCY_DAYS_AHEAD + 1)]
    stays = Reservation.objects.filter(
        status__in=REVENUE_STATUSES, check_in__lte=days[-1], check_out__gt=days[0]
    ).values_list("check_in", "check_out", "status", "checked_out_at")
    stays = [(check_in, _stay_end(check_out, status, left_at)) for check_in, check_out, status, left_at in stays]
    values = []
    for day in days:
        occupied = sum(1 for check_in, end in stays if check_in <= day < end)
        values.append(min(_percent(occupied, sellable_rooms), 100))
    return {
        "labels": [jalali_format(day, "j F") for day in days],
        "values": values,
        "today_index": OCCUPANCY_DAYS_BACK,
    }


def _flow_series(today):
    """Arrivals and departures for the next seven days (today includes guests who already came or left)."""
    days = [today + timedelta(days=offset) for offset in range(7)]
    window_end = days[-1]
    stays = Reservation.objects.filter(status__in=ARRIVAL_STATUSES).filter(
        Q(check_in__range=(today, window_end)) | Q(check_out__range=(today, window_end))
    ).values_list("check_in", "check_out", "status", "checked_out_at")
    arrivals, departures = Counter(), Counter()
    for check_in, check_out, status, left_at in stays:
        arrivals[check_in] += 1
        departures[_stay_end(check_out, status, left_at)] += 1
    return {
        "labels": [jalali_format(day, "D j") for day in days],
        "arrivals": [arrivals[day] for day in days],
        "departures": [departures[day] for day in days],
    }


def _revenue_stats(today):
    """Revenue of the last six Jalali months, grouped by the month of arrival."""
    current = to_jalali(today)
    months = [shift_jalali_month(current.year, current.month, -back) for back in range(REVENUE_MONTHS - 1, -1, -1)]
    rows = (
        Reservation.objects.filter(status__in=REVENUE_STATUSES, check_in__gte=jalali_month_start(*months[0]))
        .values("check_in")
        .annotate(total=Sum("total_price"))
    )
    totals = defaultdict(Decimal)
    for row in rows:
        arrival = to_jalali(row["check_in"])
        totals[(arrival.year, arrival.month)] += row["total"]

    values = [totals.get(month, Decimal("0")) for month in months]
    this_month, last_month = values[-1], values[-2]
    change = round((this_month - last_month) / last_month * 100) if last_month else None
    return {
        "labels": [MONTH_NAMES[month - 1] for _, month in months],
        "values": [float(value) for value in values],
        "this_month": this_month,
        "change_percent": change,
    }


def build_dashboard(include_revenue=False):
    today = timezone.localdate()
    stats = _room_stats()
    stats.update(_today_stats(today))
    stats["today"] = today
    stats["revenue"] = _revenue_stats(today) if include_revenue else None

    stats["recent_reservations"] = list(
        Reservation.objects.select_related("guest", "room").order_by("-created_at", "-id")[:6]
    )
    stats["next_events"] = list(
        Event.objects.select_related("venue")
        .filter(end_datetime__gte=timezone.now(), status__in=Event.EDITABLE_STATUSES)
        .order_by("start_datetime")[:4]
    )

    stats["charts"] = {
        "occupancy": _occupancy_series(today, stats["total_rooms"] - stats["out_of_use"]),
        "flow": _flow_series(today),
        "revenue": stats["revenue"] and {
            "labels": stats["revenue"]["labels"],
            "values": stats["revenue"]["values"],
        },
    }
    return stats
