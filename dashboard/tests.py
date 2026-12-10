from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.roles import ADMIN, HOUSEKEEPING, RECEPTION
from accounts.testing import PASSWORD, make_user
from guests.models import Guest
from reservations.models import Reservation
from rooms.models import Room, RoomType

from accounts.persian import jalali_format, jalali_month_start, shift_jalali_month, to_jalali

from .services import build_dashboard

Status = Reservation.Status


class DashboardTestCase(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.room_type = RoomType.objects.create(name="Double", base_price=Decimal("100.00"), capacity=2)
        self.guest = Guest.objects.create(first_name="Mina", last_name="Rahimi", phone="1")
        self._number = 100

    def room(self, status=Room.Status.READY):
        self._number += 1
        return Room.objects.create(number=str(self._number), floor=1, room_type=self.room_type, status=status)

    def stay(self, room, start=0, nights=2, status=Status.CONFIRMED, price="200.00"):
        return Reservation.objects.create(
            guest=self.guest, room=room, check_in=self.today + timedelta(days=start),
            check_out=self.today + timedelta(days=start + nights), status=status, total_price=Decimal(price),
        )

    def login(self, role):
        make_user(role.lower(), role)
        self.client.login(username=role.lower(), password=PASSWORD)


class DashboardAccessTests(DashboardTestCase):
    def test_anonymous_user_is_redirected_to_login(self):
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 302)

    def test_admin_and_reception_see_the_dashboard(self):
        for role in (ADMIN, RECEPTION):
            self.client.logout()
            self.login(role)
            self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 200, role)

    def test_housekeeping_is_redirected_to_its_board(self):
        self.login(HOUSEKEEPING)
        self.assertRedirects(self.client.get(reverse("dashboard:home")), reverse("housekeeping:board"))

    def test_user_without_role_is_denied(self):
        make_user("norole")
        self.client.login(username="norole", password=PASSWORD)
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 403)

    def test_dashboard_renders_with_an_empty_database(self):
        self.login(ADMIN)
        response = self.client.get(reverse("dashboard:home"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["d"]["occupancy_percent"], 0)


class RoomStatsTests(DashboardTestCase):
    def setUp(self):
        super().setUp()
        self.occupied = self.room()
        self.stay(self.occupied, start=-1, status=Status.CHECKED_IN)
        self.room(Room.Status.CLEANING)
        self.room(Room.Status.MAINTENANCE)
        self.room(Room.Status.OUT_OF_SERVICE)
        self.room()  # ready and free

    def test_room_counts(self):
        stats = build_dashboard()
        self.assertEqual(
            (stats["total_rooms"], stats["available"], stats["occupied"], stats["cleaning"], stats["out_of_use"]),
            (5, 1, 1, 1, 2),
        )

    def test_occupancy_ignores_rooms_that_cannot_be_sold(self):
        # 1 occupied room out of 3 sellable rooms (5 total, 2 out of use).
        self.assertEqual(build_dashboard()["occupancy_percent"], 33)

    def test_numbers_follow_the_database(self):
        self.assertEqual(build_dashboard()["total_rooms"], 5)
        self.room()
        self.assertEqual(build_dashboard()["total_rooms"], 6)


class ReservationStatsTests(DashboardTestCase):
    def test_active_reservations_exclude_cancelled_finished_and_past(self):
        for status in (Status.PENDING, Status.CONFIRMED, Status.CHECKED_IN):
            self.stay(self.room(), start=0, status=status)
        self.stay(self.room(), status=Status.CANCELLED)
        self.stay(self.room(), start=-5, nights=2, status=Status.CHECKED_OUT)
        self.assertEqual(build_dashboard()["active_reservations"], 3)

    def test_arrivals_and_departures_today(self):
        self.stay(self.room(), start=0, status=Status.CONFIRMED)           # arriving, not yet here
        self.stay(self.room(), start=0, status=Status.CHECKED_IN)          # arrived
        self.stay(self.room(), start=0, status=Status.CANCELLED)           # ignored
        self.stay(self.room(), start=-2, nights=2, status=Status.CHECKED_IN)   # leaves today
        self.stay(self.room(), start=-3, nights=3, status=Status.CHECKED_OUT)  # left today
        stats = build_dashboard()
        self.assertEqual((stats["arrivals_today"], stats["arrivals_done"]), (2, 1))
        self.assertEqual((stats["departures_today"], stats["departures_done"]), (2, 1))

    def test_recent_reservations_are_newest_first_and_limited(self):
        reservations = [self.stay(self.room(), start=index + 1, nights=1) for index in range(8)]
        recent = build_dashboard()["recent_reservations"]
        self.assertEqual(len(recent), 6)
        self.assertEqual(recent[0], reservations[-1])


class ChartDataTests(DashboardTestCase):
    def test_occupancy_series_covers_two_weeks_with_today_marked(self):
        series = build_dashboard()["charts"]["occupancy"]
        self.assertEqual(len(series["labels"]), 14)
        self.assertEqual(len(series["values"]), 14)
        self.assertEqual(series["labels"][series["today_index"]], jalali_format(self.today, "j F"))

    def test_occupancy_values_use_nights_not_checkout_days(self):
        for _ in range(2):
            self.stay(self.room(), start=0, nights=2, status=Status.CONFIRMED)
        self.room()
        self.room()  # 4 rooms, 2 stays covering today and tomorrow
        series = build_dashboard()["charts"]["occupancy"]
        today, tomorrow, day_after = series["values"][7:10]
        self.assertEqual((today, tomorrow, day_after), (50, 50, 0))

    def test_occupancy_chart_uses_the_same_denominator_as_the_kpi(self):
        occupied = self.room()
        self.stay(occupied, start=-1, status=Status.CHECKED_IN)
        self.room(Room.Status.OUT_OF_SERVICE)  # cannot be sold, so it is not counted
        stats = build_dashboard()
        self.assertEqual(stats["occupancy_percent"], 100)
        self.assertEqual(stats["charts"]["occupancy"]["values"][7], 100)

    def test_occupancy_excludes_cancelled_and_pending_stays(self):
        self.stay(self.room(), status=Status.CANCELLED)
        self.stay(self.room(), status=Status.PENDING)
        self.assertEqual(build_dashboard()["charts"]["occupancy"]["values"][7], 0)

    def test_flow_series_counts_arrivals_and_departures_per_day(self):
        self.stay(self.room(), start=1, nights=2)   # arrives tomorrow, leaves day 3
        self.stay(self.room(), start=1, nights=1)   # arrives tomorrow, leaves day 2
        flow = build_dashboard()["charts"]["flow"]
        self.assertEqual(len(flow["labels"]), 7)
        self.assertEqual(flow["arrivals"][:4], [0, 2, 0, 0])
        self.assertEqual(flow["departures"][:4], [0, 0, 1, 1])


class RevenueTests(DashboardTestCase):
    def test_revenue_counts_only_confirmed_checked_in_and_checked_out(self):
        self.stay(self.room(), start=0, status=Status.CONFIRMED, price="100.00")
        self.stay(self.room(), start=0, status=Status.CHECKED_IN, price="200.00")
        self.stay(self.room(), start=0, status=Status.PENDING, price="999.00")
        self.stay(self.room(), start=0, status=Status.CANCELLED, price="999.00")
        revenue = build_dashboard(include_revenue=True)["revenue"]
        self.assertEqual(revenue["this_month"], Decimal("300.00"))
        self.assertEqual(len(revenue["labels"]), 6)
        self.assertEqual(revenue["values"][-1], 300.0)

    def test_revenue_is_bucketed_by_arrival_month_with_change_percent(self):
        current = to_jalali(self.today)
        month_start = jalali_month_start(current.year, current.month)
        last_month = jalali_month_start(*shift_jalali_month(current.year, current.month, -1))
        Reservation.objects.create(guest=self.guest, room=self.room(), check_in=last_month, check_out=last_month + timedelta(days=2),
                                   status=Status.CHECKED_OUT, total_price=Decimal("400.00"))
        Reservation.objects.create(guest=self.guest, room=self.room(), check_in=month_start, check_out=month_start + timedelta(days=2),
                                   status=Status.CHECKED_OUT, total_price=Decimal("500.00"))
        revenue = build_dashboard(include_revenue=True)["revenue"]
        self.assertEqual(revenue["values"][-2:], [400.0, 500.0])
        self.assertEqual(revenue["change_percent"], 25)

    def test_no_change_percent_without_a_previous_month(self):
        self.stay(self.room(), start=0)
        self.assertIsNone(build_dashboard(include_revenue=True)["revenue"]["change_percent"])

    def test_revenue_is_only_calculated_for_admins(self):
        self.stay(self.room(), start=0)
        self.assertIsNone(build_dashboard()["revenue"])
        self.assertIsNone(build_dashboard()["charts"]["revenue"])

    def test_reception_does_not_see_revenue_but_admin_does(self):
        self.stay(self.room(), start=0)
        self.login(RECEPTION)
        self.assertNotContains(self.client.get(reverse("dashboard:home")), "درآمد این ماه")
        self.client.logout()
        self.login(ADMIN)
        self.assertContains(self.client.get(reverse("dashboard:home")), "درآمد این ماه")

    def test_jalali_months_roll_over_year_boundaries(self):
        self.assertEqual(shift_jalali_month(1405, 1, -1), (1404, 12))
        self.assertEqual(shift_jalali_month(1405, 12, 1), (1406, 1))
        self.assertEqual(shift_jalali_month(1405, 9, -5), (1405, 4))

    def test_revenue_chart_uses_jalali_month_names(self):
        labels = build_dashboard(include_revenue=True)["revenue"]["labels"]
        self.assertEqual(len(labels), 6)
        self.assertEqual(labels[-1], jalali_format(self.today, "F"))


class DashboardQueryTests(DashboardTestCase):
    def test_query_count_does_not_grow_with_data(self):
        self.login(ADMIN)
        for _ in range(3):  # a non-empty baseline: with no rooms the prefetch query is skipped
            self.stay(self.room(), start=1, nights=1)
        with self.assertNumQueries(13):
            self.client.get(reverse("dashboard:home"))
        for _ in range(15):
            self.stay(self.room(), start=1, nights=1)
        with self.assertNumQueries(13):
            self.client.get(reverse("dashboard:home"))


class ErrorPageTests(DashboardTestCase):
    def test_unknown_url_renders_the_custom_404_page(self):
        self.login(ADMIN)
        response = self.client.get("/definitely-not-a-page/")
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "404.html")

    def test_404_page_also_works_for_anonymous_visitors(self):
        self.assertEqual(self.client.get("/definitely-not-a-page/").status_code, 404)

    def test_navigation_marks_the_current_section(self):
        self.login(ADMIN)
        html = self.client.get(reverse("rooms:overview")).content.decode()
        self.assertEqual(html.count('aria-current="page"'), 1)
        self.assertIn("پرش به محتوا", html)
