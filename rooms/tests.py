from datetime import date, timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from accounts.roles import ADMIN, HOUSEKEEPING, RECEPTION
from accounts.testing import PASSWORD, make_user
from guests.models import Guest
from housekeeping.models import HousekeepingLog
from housekeeping.services import set_room_status
from reservations.models import Reservation

from .models import Room, RoomType
from .services import decorate_rooms, rooms_queryset


class RoomTestCase(TestCase):
    def setUp(self):
        self.double = RoomType.objects.create(name="Double", base_price="90.00", capacity=2)
        self.suite = RoomType.objects.create(name="Suite", base_price="200.00", capacity=4)
        self.room_101 = Room.objects.create(number="101", floor=1, room_type=self.double)
        self.room_102 = Room.objects.create(number="102", floor=1, room_type=self.double)
        self.room_201 = Room.objects.create(number="201", floor=2, room_type=self.suite)
        self.guest = Guest.objects.create(first_name="Mina", last_name="Rahimi")

    def login(self, role):
        make_user(role.lower(), role)
        self.client.login(username=role.lower(), password=PASSWORD)

    def check_in_guest(self, room):
        today = date.today()
        return Reservation.objects.create(
            guest=self.guest, room=room, check_in=today, check_out=today + timedelta(days=2),
            status=Reservation.Status.CHECKED_IN,
        )

    def display_status(self, room):
        found = next(r for r in decorate_rooms(rooms_queryset()) if r.pk == room.pk)
        return found.display_status


class DisplayStatusTests(RoomTestCase):
    def test_ready_room_without_guest_is_available(self):
        self.assertEqual(self.display_status(self.room_101), "available")

    def test_checked_in_guest_makes_room_occupied(self):
        self.check_in_guest(self.room_101)
        self.assertEqual(self.display_status(self.room_101), "occupied")

    def test_cancelled_or_pending_reservation_does_not_occupy(self):
        today = date.today()
        Reservation.objects.create(guest=self.guest, room=self.room_101, check_in=today,
                                   check_out=today + timedelta(days=1), status=Reservation.Status.CONFIRMED)
        self.assertEqual(self.display_status(self.room_101), "available")

    def test_cleaning_and_maintenance_statuses(self):
        Room.objects.filter(pk=self.room_101.pk).update(status=Room.Status.CLEANING)
        Room.objects.filter(pk=self.room_102.pk).update(status=Room.Status.MAINTENANCE)
        self.assertEqual(self.display_status(self.room_101), "cleaning")
        self.assertEqual(self.display_status(self.room_102), "maintenance")


class RoomAccessTests(RoomTestCase):
    def test_anonymous_user_is_redirected_to_login(self):
        response = self.client.get(reverse("rooms:overview"))
        self.assertEqual(response.status_code, 302)

    def test_housekeeping_cannot_open_room_pages(self):
        self.login(HOUSEKEEPING)
        self.assertEqual(self.client.get(reverse("rooms:overview")).status_code, 403)

    def test_reception_can_view_but_not_manage(self):
        self.login(RECEPTION)
        self.assertEqual(self.client.get(reverse("rooms:overview")).status_code, 200)
        self.assertEqual(self.client.get(reverse("rooms:detail", args=[self.room_101.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("rooms:create")).status_code, 403)
        self.assertEqual(self.client.post(reverse("rooms:delete", args=[self.room_101.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("rooms:type_list")).status_code, 403)
        self.assertTrue(Room.objects.filter(pk=self.room_101.pk).exists())

    def test_reception_cannot_change_status(self):
        self.login(RECEPTION)
        response = self.client.post(reverse("rooms:set_status", args=[self.room_101.pk]), {"status": "maintenance"})
        self.assertEqual(response.status_code, 403)


class RoomOverviewFilterTests(RoomTestCase):
    def rooms_in_context(self, response):
        return [room for group in response.context["floors"] for room in group["rooms"]]

    def test_overview_groups_rooms_by_floor(self):
        self.login(ADMIN)
        response = self.client.get(reverse("rooms:overview"))
        self.assertEqual([g["floor"] for g in response.context["floors"]], [1, 2])

    def test_filter_by_floor(self):
        self.login(ADMIN)
        response = self.client.get(reverse("rooms:overview"), {"floor": "2"})
        self.assertEqual([r.number for r in self.rooms_in_context(response)], ["201"])

    def test_filter_by_derived_status(self):
        self.check_in_guest(self.room_102)
        self.login(ADMIN)
        response = self.client.get(reverse("rooms:overview"), {"status": "occupied"})
        self.assertEqual([r.number for r in self.rooms_in_context(response)], ["102"])

    def test_invalid_filters_are_ignored(self):
        self.login(ADMIN)
        response = self.client.get(reverse("rooms:overview"), {"status": "bogus", "floor": "abc"})
        self.assertEqual(len(self.rooms_in_context(response)), 3)

    def test_table_view_renders(self):
        self.login(ADMIN)
        response = self.client.get(reverse("rooms:overview"), {"view": "table"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["page_obj"]), 3)

    def test_overview_query_count_does_not_grow_with_rooms(self):
        self.login(ADMIN)
        with self.assertNumQueries(5):
            self.client.get(reverse("rooms:overview"))
        for number in range(300, 320):
            Room.objects.create(number=str(number), floor=3, room_type=self.double)
        with self.assertNumQueries(5):
            self.client.get(reverse("rooms:overview"))


class RoomManagementTests(RoomTestCase):
    def test_admin_can_create_room(self):
        self.login(ADMIN)
        response = self.client.post(reverse("rooms:create"), {
            "number": "301", "floor": 3, "room_type": self.double.pk, "price_override": "", "notes": "",
        })
        room = Room.objects.get(number="301")
        self.assertRedirects(response, reverse("rooms:detail", args=[room.pk]))
        self.assertEqual(room.status, Room.Status.READY)

    def test_duplicate_room_number_is_rejected(self):
        self.login(ADMIN)
        response = self.client.post(reverse("rooms:create"), {
            "number": "101", "floor": 1, "room_type": self.double.pk,
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn("number", response.context["form"].errors)

    def test_room_with_reservations_cannot_be_deleted(self):
        self.check_in_guest(self.room_101)
        self.login(ADMIN)
        self.client.post(reverse("rooms:delete", args=[self.room_101.pk]))
        self.assertTrue(Room.objects.filter(pk=self.room_101.pk).exists())

    def test_room_without_reservations_can_be_deleted(self):
        self.login(ADMIN)
        self.client.post(reverse("rooms:delete", args=[self.room_201.pk]))
        self.assertFalse(Room.objects.filter(pk=self.room_201.pk).exists())

    def test_room_type_in_use_cannot_be_deleted(self):
        self.login(ADMIN)
        self.client.post(reverse("rooms:type_delete", args=[self.double.pk]))
        self.assertTrue(RoomType.objects.filter(pk=self.double.pk).exists())

    def test_price_falls_back_to_room_type(self):
        self.assertEqual(self.room_101.price_per_night, self.double.base_price)
        self.room_101.price_override = "120.00"
        self.assertEqual(str(self.room_101.price_per_night), "120.00")


class SetRoomStatusTests(RoomTestCase):
    def test_status_change_is_logged(self):
        user = make_user("hk", HOUSEKEEPING)
        set_room_status(self.room_101, Room.Status.MAINTENANCE, user, "Broken AC")
        self.room_101.refresh_from_db()
        self.assertEqual(self.room_101.status, Room.Status.MAINTENANCE)
        log = HousekeepingLog.objects.get()
        self.assertEqual((log.old_status, log.new_status, log.changed_by, log.note),
                         ("ready", "maintenance", user, "Broken AC"))

    def test_same_status_creates_no_log(self):
        set_room_status(self.room_101, Room.Status.READY)
        self.assertEqual(HousekeepingLog.objects.count(), 0)

    def test_status_cannot_change_while_guest_is_checked_in(self):
        self.check_in_guest(self.room_101)
        with self.assertRaises(ValidationError):
            set_room_status(self.room_101, Room.Status.CLEANING)
        self.room_101.refresh_from_db()
        self.assertEqual(self.room_101.status, Room.Status.READY)
        self.assertEqual(HousekeepingLog.objects.count(), 0)

    def test_admin_can_change_status_from_detail_page(self):
        self.login(ADMIN)
        response = self.client.post(reverse("rooms:set_status", args=[self.room_101.pk]),
                                    {"status": "cleaning", "note": ""})
        self.assertRedirects(response, reverse("rooms:detail", args=[self.room_101.pk]))
        self.room_101.refresh_from_db()
        self.assertEqual(self.room_101.status, Room.Status.CLEANING)
