"""
Every change must show up everywhere it matters, whichever role made it.

Each test performs an action as one role and then reads the affected pages as other
roles, so a statistic that fails to follow a change is caught here.
"""
from datetime import timedelta
from decimal import Decimal

from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.roles import ADMIN, HOUSEKEEPING, RECEPTION
from accounts.testing import PASSWORD, make_user
from events.models import Event, Venue
from guests.models import Guest
from reservations.models import Reservation
from rooms.models import Room, RoomType

Status = Reservation.Status


class ConsistencyTestCase(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        room_type = RoomType.objects.create(name="Double", base_price=Decimal("100.00"), capacity=2)
        self.rooms = [Room.objects.create(number=str(100 + i), floor=1, room_type=room_type) for i in range(1, 5)]
        self.guest = Guest.objects.create(first_name="Mina", last_name="Rahimi", phone="1")
        # One browser session per role, as in a real hotel where several people work at the same time.
        self.admin, self.front, self.clean = Client(), Client(), Client()
        for client, role in ((self.admin, ADMIN), (self.front, RECEPTION), (self.clean, HOUSEKEEPING)):
            make_user(role.lower(), role)
            client.login(username=role.lower(), password=PASSWORD)

    # -- helpers -------------------------------------------------------------
    def stay(self, room, start=0, nights=3, status=Status.CONFIRMED, **extra):
        return Reservation.objects.create(
            guest=self.guest, room=room, check_in=self.today + timedelta(days=start),
            check_out=self.today + timedelta(days=start + nights), status=status,
            total_price=Decimal("100.00") * nights, **extra,
        )

    def act(self, client, reservation, action):
        return client.post(reverse("reservations:action", args=[reservation.pk, action]))

    def dashboard(self, client=None):
        return (client or self.front).get(reverse("dashboard:home")).context["d"]

    def numbers(self, client=None):
        d = self.dashboard(client)
        return {key: d[key] for key in (
            "occupied", "available", "cleaning", "out_of_use", "active_reservations",
            "arrivals_today", "arrivals_done", "departures_today", "departures_done", "occupancy_percent",
        )}

    def overview_counts(self):
        chips = self.front.get(reverse("rooms:overview")).context["status_chips"]
        return {chip["key"]: chip["count"] for chip in chips}

    def board(self):
        return self.clean.get(reverse("housekeeping:board")).context


class CheckInTests(ConsistencyTestCase):
    def test_check_in_updates_every_page_for_every_role(self):
        stay = self.stay(self.rooms[0], start=0)
        before = self.numbers()
        self.act(self.front, stay, "check-in")

        after = self.numbers(self.admin)
        self.assertEqual(after["occupied"], before["occupied"] + 1)
        self.assertEqual(after["available"], before["available"] - 1)
        self.assertEqual(after["arrivals_done"], before["arrivals_done"] + 1)
        self.assertEqual(after["arrivals_today"], before["arrivals_today"])  # still one arrival today
        self.assertEqual(self.overview_counts()["occupied"], 1)
        self.assertEqual(self.board()["counts"]["occupied"], 1)
        room_page = self.front.get(reverse("rooms:detail", args=[self.rooms[0].pk]))
        self.assertEqual(room_page.context["room"].current_reservation, Reservation.objects.get(pk=stay.pk))
        self.assertIsNotNone(Reservation.objects.get(pk=stay.pk).checked_in_at)


class CheckOutTests(ConsistencyTestCase):
    """The scenario that was reported: check a guest out, then look at the statistics."""

    def checked_in_stay(self, start=0, nights=5):
        stay = self.stay(self.rooms[0], start=start, nights=nights)
        self.act(self.front, stay, "check-in")
        return Reservation.objects.get(pk=stay.pk)

    def test_early_check_out_is_reflected_in_every_statistic(self):
        stay = self.checked_in_stay(start=0, nights=5)  # booked until day 5, leaves today
        before = self.numbers()
        self.assertEqual((before["occupied"], before["departures_today"], before["departures_done"]), (1, 0, 0))

        self.act(self.front, stay, "check-out")

        after = self.numbers(self.admin)
        self.assertEqual(after["occupied"], 0)
        self.assertEqual(after["available"], before["available"])  # room is cleaning, not available yet
        self.assertEqual(after["cleaning"], 1)
        self.assertEqual(after["active_reservations"], 0)
        self.assertEqual((after["departures_today"], after["departures_done"]), (1, 1))
        # The guest arrived today and still counts as an arrival even though they already left.
        self.assertEqual((after["arrivals_today"], after["arrivals_done"]), (1, 1))

    def test_other_pages_follow_the_check_out(self):
        stay = self.checked_in_stay(start=0, nights=5)
        self.act(self.front, stay, "check-out")

        self.assertEqual(self.overview_counts()["cleaning"], 1)
        self.assertEqual(self.overview_counts()["occupied"], 0)
        board = self.board()
        self.assertEqual([r.number for r in board["needs_cleaning"]], [self.rooms[0].number])
        self.assertEqual(board["counts"]["occupied"], 0)
        room_page = self.admin.get(reverse("rooms:detail", args=[self.rooms[0].pk])).context
        self.assertIsNone(room_page["room"].current_reservation)
        self.assertEqual(room_page["status_logs"][0].new_status, "cleaning")
        detail = self.front.get(reverse("reservations:detail", args=[stay.pk])).context["reservation"]
        self.assertEqual(detail.status, Status.CHECKED_OUT)
        self.assertIsNotNone(detail.checked_out_at)

    def test_occupancy_chart_stops_counting_the_room_after_an_early_check_out(self):
        stay = self.checked_in_stay(start=0, nights=5)
        today_index = self.dashboard()["charts"]["occupancy"]["today_index"]
        before = self.dashboard()["charts"]["occupancy"]["values"]
        self.assertEqual(before[today_index + 1:today_index + 4], [25, 25, 25])  # 1 of 4 rooms

        self.act(self.front, stay, "check-out")

        after = self.dashboard()["charts"]["occupancy"]["values"]
        self.assertEqual(after[today_index + 1:today_index + 4], [0, 0, 0])

    def test_arrivals_and_departures_chart_follow_the_real_departure(self):
        stay = self.checked_in_stay(start=0, nights=5)
        self.act(self.front, stay, "check-out")
        flow = self.dashboard()["charts"]["flow"]
        self.assertEqual((flow["arrivals"][0], flow["departures"][0]), (1, 1))
        self.assertEqual(flow["departures"][5:], [0, 0])  # nothing is left to depart on the booked date

    def test_guest_history_and_revenue_stay_consistent(self):
        stay = self.checked_in_stay(start=-1, nights=2)  # leaves today as booked
        self.act(self.front, stay, "check-out")
        guest = self.front.get(reverse("guests:detail", args=[self.guest.pk])).context
        self.assertEqual((guest["stay_count"], guest["night_count"], guest["total_booked"]), (1, 2, Decimal("200.00")))
        self.assertEqual(self.dashboard(self.admin)["revenue"]["this_month"], Decimal("200.00"))
        self.assertEqual(self.numbers()["departures_done"], 1)

    def test_room_can_be_booked_again_after_check_out(self):
        stay = self.checked_in_stay(start=0, nights=5)
        self.act(self.front, stay, "check-out")
        response = self.front.post(reverse("reservations:create"), {
            "guest": self.guest.pk, "room": self.rooms[0].pk, "check_in": self.today + timedelta(days=1),
            "check_out": self.today + timedelta(days=3), "guests_count": 1, "notes": "",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Reservation.objects.filter(room=self.rooms[0], status=Status.PENDING).count(), 1)


class CleaningTests(ConsistencyTestCase):
    def test_housekeeping_marking_a_room_clean_updates_reception_and_admin_views(self):
        stay = self.stay(self.rooms[0], start=0, nights=2)
        self.act(self.front, stay, "check-in")
        self.act(self.front, stay, "check-out")
        before = self.numbers()
        self.assertEqual(before["cleaning"], 1)

        self.clean.post(reverse("housekeeping:mark_cleaned", args=[self.rooms[0].pk]))

        for client in (self.front, self.admin):
            after = self.numbers(client)
            self.assertEqual((after["cleaning"], after["available"]), (0, before["available"] + 1))
        self.assertEqual(self.overview_counts()["available"], 4)
        self.assertEqual(self.board()["needs_cleaning"], [])
        # The cleaned room accepts the next arrival.
        arrival = self.stay(self.rooms[0], start=0, nights=1)
        self.act(self.front, arrival, "check-in")
        self.assertEqual(Reservation.objects.get(pk=arrival.pk).status, Status.CHECKED_IN)


class RoomStatusTests(ConsistencyTestCase):
    def test_admin_maintenance_flag_updates_other_roles_and_the_denominator(self):
        occupied = self.stay(self.rooms[0], start=0)
        self.act(self.front, occupied, "check-in")
        before = self.numbers()
        self.assertEqual((before["occupied"], before["occupancy_percent"]), (1, 25))

        self.admin.post(reverse("rooms:set_status", args=[self.rooms[1].pk]), {"status": "maintenance", "note": "AC"})

        after = self.numbers(self.front)
        self.assertEqual((after["out_of_use"], after["available"]), (1, before["available"] - 1))
        self.assertEqual(after["occupancy_percent"], 33)  # 1 of 3 rooms that can be sold
        self.assertEqual([r.number for r in self.board()["blocked"]], [self.rooms[1].number])
        self.assertEqual(self.overview_counts()["maintenance"], 1)
        form_rooms = self.front.get(reverse("reservations:create")).context["form"].fields["room"].queryset
        self.assertNotIn(self.rooms[1], form_rooms)

    def test_housekeeping_returning_a_room_to_service_updates_everything(self):
        Room.objects.filter(pk=self.rooms[1].pk).update(status=Room.Status.OUT_OF_SERVICE)
        self.assertEqual(self.numbers()["out_of_use"], 1)
        self.clean.post(reverse("housekeeping:change_status", args=[self.rooms[1].pk]), {"status": "ready"})
        self.assertEqual(self.numbers(self.admin)["out_of_use"], 0)
        self.assertEqual(self.overview_counts()["out_of_service"], 0)
        form_rooms = self.front.get(reverse("reservations:create")).context["form"].fields["room"].queryset
        self.assertIn(self.rooms[1], form_rooms)


class ReservationChangeTests(ConsistencyTestCase):
    def test_creating_and_cancelling_a_reservation_moves_every_number(self):
        before = self.numbers()
        self.front.post(reverse("reservations:create"), {
            "guest": self.guest.pk, "room": self.rooms[2].pk, "check_in": self.today,
            "check_out": self.today + timedelta(days=2), "guests_count": 1, "notes": "",
        })
        reservation = Reservation.objects.get()
        created = self.numbers(self.admin)
        self.assertEqual(created["active_reservations"], before["active_reservations"] + 1)
        self.assertEqual(created["arrivals_today"], before["arrivals_today"] + 1)
        self.assertEqual(self.front.get(reverse("guests:detail", args=[self.guest.pk])).context["stay_count"], 1)
        room_page = self.front.get(reverse("rooms:detail", args=[self.rooms[2].pk])).context
        self.assertEqual(list(room_page["upcoming_reservations"]), [reservation])
        self.assertEqual(self.dashboard()["recent_reservations"], [reservation])

        self.act(self.front, reservation, "cancel")

        cancelled = self.numbers(self.admin)
        self.assertEqual(cancelled["active_reservations"], before["active_reservations"])
        self.assertEqual(cancelled["arrivals_today"], before["arrivals_today"])
        self.assertEqual(self.front.get(reverse("guests:detail", args=[self.guest.pk])).context["stay_count"], 0)
        self.assertEqual(list(self.front.get(reverse("rooms:detail", args=[self.rooms[2].pk])).context["upcoming_reservations"]), [])
        self.assertIsNone(self.dashboard(self.admin)["revenue"]["change_percent"])
        self.assertEqual(self.dashboard(self.admin)["revenue"]["this_month"], Decimal("0"))

    def test_confirming_a_reservation_adds_it_to_revenue_and_the_forecast(self):
        stay = self.stay(self.rooms[0], start=1, nights=2, status=Status.PENDING)
        self.assertEqual(self.dashboard(self.admin)["revenue"]["this_month"], Decimal("0"))
        self.act(self.front, stay, "confirm")
        self.assertEqual(self.dashboard(self.admin)["revenue"]["this_month"], Decimal("200.00"))
        today_index = self.dashboard()["charts"]["occupancy"]["today_index"]
        self.assertEqual(self.dashboard()["charts"]["occupancy"]["values"][today_index + 1], 25)

    def test_editing_dates_moves_the_forecast_and_the_total(self):
        stay = self.stay(self.rooms[0], start=1, nights=1)
        self.front.post(reverse("reservations:edit", args=[stay.pk]), {
            "guest": self.guest.pk, "room": self.rooms[0].pk, "check_in": self.today + timedelta(days=4),
            "check_out": self.today + timedelta(days=6), "guests_count": 1, "notes": "",
        })
        values = self.dashboard()["charts"]["occupancy"]["values"]
        index = self.dashboard()["charts"]["occupancy"]["today_index"]
        self.assertEqual((values[index + 1], values[index + 4], values[index + 5]), (0, 25, 25))
        self.assertEqual(Reservation.objects.get(pk=stay.pk).total_price, Decimal("200.00"))

    def test_renaming_a_guest_changes_every_page_that_shows_the_name(self):
        stay = self.stay(self.rooms[0], start=0)
        self.act(self.front, stay, "check-in")
        self.front.post(reverse("guests:edit", args=[self.guest.pk]),
                        {"first_name": "Mina", "last_name": "Karimi", "phone": "1"})
        pages = [
            reverse("dashboard:home"), reverse("reservations:list"), reverse("reservations:detail", args=[stay.pk]),
            reverse("rooms:detail", args=[self.rooms[0].pk]), reverse("guests:list"), reverse("rooms:overview"),
        ]
        for page in pages:
            html = self.front.get(page).content.decode()
            self.assertIn("Karimi", html, page)
            self.assertNotIn("Rahimi", html, page)


class EventChangeTests(ConsistencyTestCase):
    def test_event_changes_reach_the_dashboard_and_venue_list(self):
        venue = Venue.objects.create(name="Hall", venue_type=Venue.VenueType.EVENT_HALL, capacity=50)
        start = timezone.now() + timedelta(days=2)
        self.front.post(reverse("events:create"), {
            "title": "Gala", "venue": venue.pk, "start_datetime": start.strftime("%Y-%m-%dT%H:%M"),
            "end_datetime": (start + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M"), "expected_attendees": 20,
            "organizer_name": "Org", "organizer_email": "", "organizer_phone": "", "notes": "",
        })
        event = Event.objects.get()
        self.assertEqual([e.title for e in self.dashboard(self.admin)["next_events"]], ["Gala"])
        upcoming = lambda: {v.pk: v.upcoming_count for v in self.admin.get(reverse("events:venue_list")).context["venues"]}
        self.assertEqual(upcoming()[venue.pk], 1)

        self.front.post(reverse("events:action", args=[event.pk, "cancel"]))

        self.assertEqual(self.dashboard(self.admin)["next_events"], [])
        self.assertEqual(upcoming()[venue.pk], 0)


class CachingTests(ConsistencyTestCase):
    def test_logged_in_pages_are_never_cached_by_the_browser(self):
        pages = [reverse("dashboard:home"), reverse("rooms:overview"), reverse("reservations:list"),
                 reverse("guests:list"), reverse("housekeeping:board"), reverse("events:list")]
        for page in pages:
            control = self.admin.get(page).headers.get("Cache-Control", "")
            self.assertIn("no-store", control, page)
            self.assertIn("no-cache", control, page)
