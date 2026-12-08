from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.roles import ADMIN, HOUSEKEEPING, RECEPTION
from accounts.testing import PASSWORD, make_user
from guests.models import Guest
from reservations import services as reservation_services
from reservations.models import Reservation
from rooms.models import Room, RoomType

from .models import HousekeepingLog


class HousekeepingTestCase(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        room_type = RoomType.objects.create(name="Double", base_price=Decimal("100.00"), capacity=2)
        self.r101 = Room.objects.create(number="101", floor=1, room_type=room_type)
        self.r102 = Room.objects.create(number="102", floor=1, room_type=room_type)
        self.r103 = Room.objects.create(number="103", floor=1, room_type=room_type)
        self.guest = Guest.objects.create(first_name="Mina", last_name="Rahimi", phone="1")

    def login(self, role):
        make_user(role.lower(), role)
        self.client.login(username=role.lower(), password=PASSWORD)

    def set_status(self, room, status):
        Room.objects.filter(pk=room.pk).update(status=status, status_updated_at=timezone.now())
        room.refresh_from_db()

    def board(self):
        return self.client.get(reverse("housekeeping:board"))


class BoardAccessTests(HousekeepingTestCase):
    def test_anonymous_user_is_redirected(self):
        self.assertEqual(self.board().status_code, 302)

    def test_every_staff_role_can_open_the_board(self):
        for role in (ADMIN, RECEPTION, HOUSEKEEPING):
            self.client.logout()
            self.login(role)
            self.assertEqual(self.board().status_code, 200, role)

    def test_user_without_role_is_denied(self):
        make_user("norole")
        self.client.login(username="norole", password=PASSWORD)
        self.assertEqual(self.board().status_code, 403)

    def test_housekeeping_only_user_lands_on_the_board(self):
        self.login(HOUSEKEEPING)
        self.assertRedirects(self.client.get(reverse("dashboard:home")), reverse("housekeeping:board"))

    def test_reception_still_sees_the_dashboard(self):
        self.login(RECEPTION)
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 200)

    def test_actions_require_post(self):
        self.login(HOUSEKEEPING)
        self.assertEqual(self.client.get(reverse("housekeeping:mark_cleaned", args=[self.r101.pk])).status_code, 405)
        self.assertEqual(self.client.get(reverse("housekeeping:change_status", args=[self.r101.pk])).status_code, 405)


class BoardContentTests(HousekeepingTestCase):
    def test_counts_and_lists(self):
        self.set_status(self.r101, Room.Status.CLEANING)
        self.set_status(self.r102, Room.Status.MAINTENANCE)
        self.login(HOUSEKEEPING)
        response = self.board()
        self.assertEqual(response.context["counts"], {"cleaning": 1, "blocked": 1, "available": 1, "occupied": 0})
        self.assertEqual([r.number for r in response.context["needs_cleaning"]], ["101"])
        self.assertEqual([r.number for r in response.context["blocked"]], ["102"])

    def test_rooms_with_arrivals_today_come_first_then_longest_waiting(self):
        now = timezone.now()
        Room.objects.filter(pk=self.r101.pk).update(status=Room.Status.CLEANING, status_updated_at=now - timedelta(hours=5))
        Room.objects.filter(pk=self.r102.pk).update(status=Room.Status.CLEANING, status_updated_at=now - timedelta(hours=1))
        Room.objects.filter(pk=self.r103.pk).update(status=Room.Status.CLEANING, status_updated_at=now - timedelta(hours=3))
        Reservation.objects.create(
            guest=self.guest, room=self.r102, check_in=self.today, check_out=self.today + timedelta(days=1),
            status=Reservation.Status.CONFIRMED, total_price=Decimal("100.00"),
        )
        self.login(HOUSEKEEPING)
        needs = self.board().context["needs_cleaning"]
        self.assertEqual([r.number for r in needs], ["102", "101", "103"])
        self.assertTrue(needs[0].arrives_today)
        self.assertFalse(needs[1].arrives_today)

    def test_recent_activity_lists_logged_changes(self):
        user = make_user("hk", HOUSEKEEPING)
        HousekeepingLog.objects.create(room=self.r101, old_status="ready", new_status="cleaning", changed_by=user)
        self.login(HOUSEKEEPING)
        self.assertEqual(len(self.board().context["recent_logs"]), 1)

    def test_board_query_count_is_constant(self):
        self.login(HOUSEKEEPING)
        with self.assertNumQueries(7):
            self.board()
        room_type = RoomType.objects.first()
        for number in range(200, 210):
            Room.objects.create(number=str(number), floor=2, room_type=room_type, status=Room.Status.CLEANING)
        with self.assertNumQueries(7):
            self.board()


class MarkCleanedTests(HousekeepingTestCase):
    def test_mark_cleaned_makes_room_ready_and_logs_it(self):
        self.set_status(self.r101, Room.Status.CLEANING)
        self.login(HOUSEKEEPING)
        response = self.client.post(reverse("housekeeping:mark_cleaned", args=[self.r101.pk]))
        self.assertRedirects(response, reverse("housekeeping:board"))
        self.r101.refresh_from_db()
        self.assertEqual(self.r101.status, Room.Status.READY)
        log = HousekeepingLog.objects.get()
        self.assertEqual((log.old_status, log.new_status, log.changed_by.username), ("cleaning", "ready", "housekeeping"))

    def test_room_that_is_not_waiting_for_cleaning_is_rejected(self):
        self.set_status(self.r101, Room.Status.MAINTENANCE)
        self.login(HOUSEKEEPING)
        self.client.post(reverse("housekeeping:mark_cleaned", args=[self.r101.pk]))
        self.r101.refresh_from_db()
        self.assertEqual(self.r101.status, Room.Status.MAINTENANCE)
        self.assertEqual(HousekeepingLog.objects.count(), 0)

    def test_unknown_room_is_404(self):
        self.login(HOUSEKEEPING)
        self.assertEqual(self.client.post(reverse("housekeeping:mark_cleaned", args=[9999])).status_code, 404)


class ChangeStatusTests(HousekeepingTestCase):
    def test_flag_room_for_maintenance_with_note(self):
        self.login(HOUSEKEEPING)
        self.client.post(reverse("housekeeping:change_status", args=[self.r101.pk]),
                         {"status": "maintenance", "note": "Leaking tap"})
        self.r101.refresh_from_db()
        self.assertEqual(self.r101.status, Room.Status.MAINTENANCE)
        self.assertEqual(HousekeepingLog.objects.get().note, "Leaking tap")

    def test_return_to_service(self):
        self.set_status(self.r101, Room.Status.OUT_OF_SERVICE)
        self.login(RECEPTION)
        self.client.post(reverse("housekeeping:change_status", args=[self.r101.pk]), {"status": "ready"})
        self.r101.refresh_from_db()
        self.assertEqual(self.r101.status, Room.Status.READY)

    def test_invalid_status_is_rejected(self):
        self.login(HOUSEKEEPING)
        self.client.post(reverse("housekeeping:change_status", args=[self.r101.pk]), {"status": "haunted"})
        self.r101.refresh_from_db()
        self.assertEqual(self.r101.status, Room.Status.READY)
        self.assertEqual(HousekeepingLog.objects.count(), 0)

    def test_room_with_checked_in_guest_cannot_change_status(self):
        Reservation.objects.create(
            guest=self.guest, room=self.r101, check_in=self.today, check_out=self.today + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN, total_price=Decimal("200.00"),
        )
        self.login(HOUSEKEEPING)
        self.client.post(reverse("housekeeping:change_status", args=[self.r101.pk]), {"status": "maintenance"})
        self.r101.refresh_from_db()
        self.assertEqual(self.r101.status, Room.Status.READY)


class CleaningWorkflowTests(HousekeepingTestCase):
    def test_checkout_to_cleaned_to_next_check_in(self):
        stay = Reservation.objects.create(
            guest=self.guest, room=self.r101, check_in=self.today - timedelta(days=1), check_out=self.today + timedelta(days=1),
            status=Reservation.Status.CHECKED_IN, total_price=Decimal("200.00"),
        )
        arrival = Reservation.objects.create(
            guest=self.guest, room=self.r101, check_in=self.today + timedelta(days=1), check_out=self.today + timedelta(days=3),
            status=Reservation.Status.CONFIRMED, total_price=Decimal("200.00"),
        )
        reception = make_user("front", RECEPTION)
        reservation_services.check_out_reservation(Reservation.objects.select_related("room", "guest").get(pk=stay.pk), reception)

        self.login(HOUSEKEEPING)
        self.assertEqual([r.number for r in self.board().context["needs_cleaning"]], ["101"])
        self.client.post(reverse("housekeeping:mark_cleaned", args=[self.r101.pk]))
        self.assertEqual(self.board().context["needs_cleaning"], [])

        # The room is ready again, so the next guest can be checked in once their day arrives.
        Reservation.objects.filter(pk=arrival.pk).update(check_in=self.today)
        arrival = Reservation.objects.select_related("room").get(pk=arrival.pk)
        reservation_services.check_in_reservation(arrival)
        self.assertEqual(Reservation.objects.get(pk=arrival.pk).status, Reservation.Status.CHECKED_IN)
        self.assertEqual(HousekeepingLog.objects.count(), 2)
