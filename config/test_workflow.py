"""
End-to-end check of the main hotel workflow, driven only through HTTP requests,
to make sure the modules work together (not just in isolation).
"""
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.roles import ADMIN, HOUSEKEEPING, RECEPTION
from accounts.testing import PASSWORD, make_user
from guests.models import Guest
from housekeeping.models import HousekeepingLog
from reservations.models import Reservation
from rooms.models import Room, RoomType


class GuestStayWorkflowTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        room_type = RoomType.objects.create(name="Double", base_price=Decimal("120.00"), capacity=2)
        self.room = Room.objects.create(number="101", floor=1, room_type=room_type)
        make_user("front", RECEPTION)
        make_user("clean", HOUSEKEEPING)
        make_user("boss", ADMIN)

    def as_user(self, username):
        self.client.logout()
        self.client.login(username=username, password=PASSWORD)

    def test_full_stay_from_booking_to_cleaning(self):
        self.as_user("front")

        # Reception registers a guest and books a room starting today.
        self.client.post(reverse("guests:create"), {"first_name": "Mina", "last_name": "Rahimi", "phone": "0912"})
        guest = Guest.objects.get()
        self.client.post(reverse("reservations:create"), {
            "guest": guest.pk, "room": self.room.pk, "check_in": self.today,
            "check_out": self.today + timedelta(days=2), "guests_count": 2, "notes": "",
        })
        reservation = Reservation.objects.get()
        self.assertEqual((reservation.status, reservation.total_price), (Reservation.Status.PENDING, Decimal("240.00")))

        # The same room and dates are now taken.
        self.client.post(reverse("reservations:create"), {
            "guest": guest.pk, "room": self.room.pk, "check_in": self.today,
            "check_out": self.today + timedelta(days=1), "guests_count": 1, "notes": "",
        })
        self.assertEqual(Reservation.objects.count(), 1)

        # Confirm and check in: the room shows as occupied on the dashboard.
        self.client.post(reverse("reservations:action", args=[reservation.pk, "confirm"]))
        self.client.post(reverse("reservations:action", args=[reservation.pk, "check-in"]))
        dashboard = self.client.get(reverse("dashboard:home")).context["d"]
        self.assertEqual((dashboard["occupied"], dashboard["available"], dashboard["arrivals_done"]), (1, 0, 1))

        # Check out: the room goes to housekeeping and is logged.
        self.client.post(reverse("reservations:action", args=[reservation.pk, "check-out"]))
        self.room.refresh_from_db()
        self.assertEqual(self.room.status, Room.Status.CLEANING)
        self.assertEqual(self.client.get(reverse("dashboard:home")).context["d"]["cleaning"], 1)

        # Housekeeping cleans it and the room can be sold again.
        self.as_user("clean")
        board = self.client.get(reverse("housekeeping:board"))
        self.assertEqual([r.number for r in board.context["needs_cleaning"]], ["101"])
        self.client.post(reverse("housekeeping:mark_cleaned", args=[self.room.pk]))
        self.room.refresh_from_db()
        self.assertEqual(self.room.status, Room.Status.READY)
        self.assertEqual(
            list(HousekeepingLog.objects.order_by("id").values_list("old_status", "new_status", "changed_by__username")),
            [("ready", "cleaning", "front"), ("cleaning", "ready", "clean")],
        )

        # The guest's history shows the finished stay; admin sees revenue for it.
        self.as_user("front")
        history = self.client.get(reverse("guests:detail", args=[guest.pk])).context
        self.assertEqual((history["stay_count"], history["night_count"], history["total_booked"]), (1, 2, Decimal("240.00")))
        self.as_user("boss")
        self.assertEqual(self.client.get(reverse("dashboard:home")).context["d"]["revenue"]["this_month"], Decimal("240.00"))
        self.as_user("front")
        self.assertIsNone(self.client.get(reverse("dashboard:home")).context["d"]["revenue"])

    def test_cancelled_booking_frees_the_room_for_someone_else(self):
        self.as_user("front")
        guest = Guest.objects.create(first_name="A", last_name="B", phone="1")
        data = {"guest": guest.pk, "room": self.room.pk, "check_in": self.today + timedelta(days=3),
                "check_out": self.today + timedelta(days=5), "guests_count": 1, "notes": ""}
        self.client.post(reverse("reservations:create"), data)
        first = Reservation.objects.get()
        self.client.post(reverse("reservations:create"), data)
        self.assertEqual(Reservation.objects.count(), 1)
        self.client.post(reverse("reservations:action", args=[first.pk, "cancel"]))
        self.client.post(reverse("reservations:create"), data)
        self.assertEqual(Reservation.objects.count(), 2)
