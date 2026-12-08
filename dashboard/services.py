"""
Dashboard statistics.

Every number is calculated from database records on each request. Definitions
(also shown in the README) are kept here so they are easy to find and defend:

- Occupancy % = occupied rooms / rooms that can be sold (rooms under maintenance
  or out of service are excluded from the denominator).
- Active reservations = pending, confirmed or checked-in stays that have not ended.
- Revenue = total price of confirmed, checked-in and checked-out reservations,
  attributed to the month of arrival. Payments and accounting are out of scope.
"""
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

from events.models import Event
from reservations.models import Reservation
from rooms.services import decorate_rooms, rooms_queryset

Status = Reservation.Status

# Reservations that count towards revenue and towards occupied nights.
REVENUE_STATUSES = (Status.CONFIRMED, Status.CHECKED_IN, Status.CHECKED_OUT)
OCCUPANCY_DAYS_BACK = 7
OCCUPANCY_DAYS_AHEAD = 6
REVENUE_MONTHS = 6


def _percent(part, whole):
    return round(part / whole * 100) if whole else 0


def _add_months(day, months):
    index = day.year * 12 + day.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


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
    arrivals = Reservation.objects.filter(check_in=today, status__in=Reservation.BLOCKING_STATUSES).aggregate(
        total=Count("id"), done=Count("id", filter=Q(status=Status.CHECKED_IN))
    )
    departures = Reservation.objects.filter(
        check_out=today, status__in=[Status.CHECKED_IN, Status.CHECKED_OUT]
    ).aggregate(total=Count("id"), done=Count("id", filter=Q(status=Status.CHECKED_OUT)))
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
    ).values_list("check_in", "check_out")
    stays = list(stays)
    values = []
    for day in days:
        occupied = sum(1 for check_in, check_out in stays if check_in <= day < check_out)
        values.append(min(_percent(occupied, sellable_rooms), 100))
    return {
        "labels": [f"{day:%d %b}" for day in days],
        "values": values,
        "today_index": OCCUPANCY_DAYS_BACK,
    }


def _flow_series(today):
    """Arrivals and departures for the next seven days."""
    days = [today + timedelta(days=offset) for offset in range(7)]
    window_end = days[-1]
    stays = Reservation.objects.filter(status__in=Reservation.BLOCKING_STATUSES).filter(
        Q(check_in__range=(today, window_end)) | Q(check_out__range=(today, window_end))
    ).values_list("check_in", "check_out")
    arrivals, departures = Counter(), Counter()
    for check_in, check_out in stays:
        arrivals[check_in] += 1
        departures[check_out] += 1
    return {
        "labels": [f"{day:%a %d}" for day in days],
        "arrivals": [arrivals[day] for day in days],
        "departures": [departures[day] for day in days],
    }


def _revenue_stats(today):
    first_month = _add_months(today, -(REVENUE_MONTHS - 1))
    totals = {
        row["month"]: row["total"]
        for row in Reservation.objects.filter(status__in=REVENUE_STATUSES, check_in__gte=first_month)
        .annotate(month=TruncMonth("check_in"))
        .values("month")
        .annotate(total=Sum("total_price"))
    }
    months = [_add_months(first_month, index) for index in range(REVENUE_MONTHS)]
    values = [totals.get(month, Decimal("0")) for month in months]
    this_month, last_month = values[-1], values[-2]
    change = round((this_month - last_month) / last_month * 100) if last_month else None
    return {
        "labels": [f"{month:%b}" for month in months],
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
