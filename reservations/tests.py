from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.roles import ADMIN, HOUSEKEEPING, RECEPTION
from accounts.testing import PASSWORD, make_user
from guests.models import Guest
from housekeeping.models import HousekeepingLog
from rooms.models import Room, RoomType

from . import services
from .forms import ReservationForm
from .models import Reservation

Status = Reservation.Status


class ReservationTestCase(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.double = RoomType.objects.create(name="Double", base_price=Decimal("100.00"), capacity=2)
        self.room = Room.objects.create(number="101", floor=1, room_type=self.double)
        self.other_room = Room.objects.create(number="102", floor=1, room_type=self.double)
        self.guest = Guest.objects.create(first_name="Mina", last_name="Rahimi", phone="0912")
        self.other_guest = Guest.objects.create(first_name="Daniel", last_name="Okafor")

    def day(self, offset):
        return self.today + timedelta(days=offset)

    def make(self, start=1, nights=2, room=None, guest=None, status=Status.CONFIRMED, **extra):
        room = room or self.room
        return Reservation.objects.create(
            guest=guest or self.guest, room=room, check_in=self.day(start), check_out=self.day(start + nights),
            status=status, total_price=room.price_per_night * nights, **extra,
        )

    def form_data(self, **overrides):
        data = {"guest": self.guest.pk, "room": self.room.pk, "check_in": self.day(1), "check_out": self.day(3),
                "guests_count": 2, "notes": ""}
        data.update(overrides)
        return data

    def form(self, user=None, **overrides):
        return ReservationForm(self.form_data(**overrides), user=user or make_user("rec", RECEPTION))

    def login(self, role):
        make_user(role.lower(), role)
        self.client.login(username=role.lower(), password=PASSWORD)


class AvailabilityTests(ReservationTestCase):
    def test_overlapping_stay_is_rejected(self):
        self.make(start=1, nights=3)
        form = self.form(check_in=self.day(2), check_out=self.day(5))
        self.assertFalse(form.is_valid())
        self.assertIn("room", form.errors)

    def test_contained_and_enclosing_stays_are_rejected(self):
        self.make(start=2, nights=4)
        self.assertFalse(self.form(check_in=self.day(3), check_out=self.day(4)).is_valid())
        self.assertFalse(self.form(check_in=self.day(1), check_out=self.day(8)).is_valid())

    def test_back_to_back_stays_are_allowed(self):
        self.make(start=1, nights=2)  # leaves on day 3
        self.assertTrue(self.form(check_in=self.day(3), check_out=self.day(5)).is_valid())
        self.assertTrue(self.form(check_in=self.day(-1), check_out=self.day(1), user=make_user("boss", ADMIN)).is_valid())

    def test_same_dates_in_another_room_are_allowed(self):
        self.make(start=1, nights=2)
        self.assertTrue(self.form(room=self.other_room.pk).is_valid())

    def test_cancelled_and_checked_out_reservations_do_not_block(self):
        self.make(start=1, nights=2, status=Status.CANCELLED)
        self.make(start=1, nights=2, status=Status.CHECKED_OUT)
        self.assertTrue(self.form().is_valid())

    def test_pending_reservations_block_the_room(self):
        self.make(start=1, nights=2, status=Status.PENDING)
        self.assertFalse(self.form().is_valid())

    def test_editing_a_reservation_ignores_itself(self):
        existing = self.make(start=1, nights=2)
        form = ReservationForm(self.form_data(check_out=self.day(4)), instance=existing, user=make_user("rec", RECEPTION))
        self.assertTrue(form.is_valid(), form.errors)

    def test_service_rechecks_conflicts_before_saving(self):
        self.make(start=1, nights=3)
        late = Reservation(guest=self.other_guest, room=self.room, check_in=self.day(2), check_out=self.day(4), guests_count=1)
        with self.assertRaises(ValidationError):
            services.save_reservation(late)
        self.assertEqual(Reservation.objects.count(), 1)


class ValidationTests(ReservationTestCase):
    def test_checkout_must_be_after_checkin(self):
        for check_out in (self.day(1), self.day(0)):
            form = self.form(check_out=check_out)
            self.assertFalse(form.is_valid())
            self.assertIn("check_out", form.errors)

    def test_guest_count_cannot_exceed_room_capacity(self):
        form = self.form(guests_count=3)
        self.assertFalse(form.is_valid())
        self.assertIn("guests_count", form.errors)
        self.assertTrue(self.form(guests_count=2).is_valid())

    def test_maintenance_room_cannot_be_booked(self):
        Room.objects.filter(pk=self.room.pk).update(status=Room.Status.MAINTENANCE)
        form = self.form()
        self.assertFalse(form.is_valid())
        self.assertIn("room", form.errors)

    def test_cleaning_room_can_be_booked_for_the_future(self):
        Room.objects.filter(pk=self.room.pk).update(status=Room.Status.CLEANING)
        self.assertTrue(self.form().is_valid())

    def test_reception_cannot_book_in_the_past_but_admin_can(self):
        past = {"check_in": self.day(-3), "check_out": self.day(-1)}
        form = self.form(**past)
        self.assertFalse(form.is_valid())
        self.assertIn("check_in", form.errors)
        self.assertTrue(self.form(user=make_user("boss", ADMIN), **past).is_valid())

    def test_database_rejects_inverted_dates(self):
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError), transaction.atomic():
            Reservation.objects.create(guest=self.guest, room=self.room, check_in=self.day(2), check_out=self.day(2))


class PricingTests(ReservationTestCase):
    def test_total_is_calculated_from_nights_and_room_price(self):
        reservation = Reservation(guest=self.guest, room=self.room, check_in=self.day(1), check_out=self.day(4), guests_count=1)
        services.save_reservation(reservation)
        self.assertEqual(reservation.total_price, Decimal("300.00"))

    def test_price_override_is_used(self):
        Room.objects.filter(pk=self.room.pk).update(price_override="150.00")
        self.room.refresh_from_db()
        self.assertEqual(services.calculate_total(self.room, self.day(1), self.day(3)), Decimal("300.00"))

    def test_submitted_total_is_ignored(self):
        self.login(RECEPTION)
        self.client.post(reverse("reservations:create"), {**self.form_data(), "total_price": "1.00"})
        self.assertEqual(Reservation.objects.get().total_price, Decimal("200.00"))

    def test_created_by_is_recorded(self):
        self.login(RECEPTION)
        self.client.post(reverse("reservations:create"), self.form_data())
        self.assertEqual(Reservation.objects.get().created_by.username, "reception")


class LifecycleTests(ReservationTestCase):
    def test_confirm_pending_reservation(self):
        reservation = self.make(status=Status.PENDING)
        services.confirm_reservation(reservation)
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Status.CONFIRMED)

    def test_check_in_marks_guest_in_house(self):
        reservation = self.make(start=0, nights=2)
        services.check_in_reservation(reservation)
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Status.CHECKED_IN)

    def test_check_in_requires_confirmed_status(self):
        with self.assertRaises(ValidationError):
            services.check_in_reservation(self.make(start=0, status=Status.PENDING))

    def test_check_in_not_allowed_before_arrival_date(self):
        with self.assertRaises(ValidationError):
            services.check_in_reservation(self.make(start=2))

    def test_check_in_requires_ready_room(self):
        Room.objects.filter(pk=self.room.pk).update(status=Room.Status.CLEANING)
        reservation = self.make(start=0)
        with self.assertRaises(ValidationError):
            services.check_in_reservation(Reservation.objects.select_related("room").get(pk=reservation.pk))

    def test_check_out_sends_room_to_cleaning_and_logs_it(self):
        reservation = self.make(start=-1, nights=2, status=Status.CHECKED_IN)
        user = make_user("rec", RECEPTION)
        services.check_out_reservation(Reservation.objects.select_related("room", "guest").get(pk=reservation.pk), user)
        reservation.refresh_from_db()
        self.room.refresh_from_db()
        self.assertEqual(reservation.status, Status.CHECKED_OUT)
        self.assertEqual(self.room.status, Room.Status.CLEANING)
        log = HousekeepingLog.objects.get()
        self.assertEqual((log.old_status, log.new_status, log.changed_by), ("ready", "cleaning", user))

    def test_cancel_frees_the_room_for_the_same_dates(self):
        reservation = self.make(start=1, nights=2)
        self.assertFalse(self.form().is_valid())
        services.cancel_reservation(reservation)
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Status.CANCELLED)
        self.assertTrue(self.form().is_valid())

    def test_checked_in_reservation_cannot_be_cancelled(self):
        with self.assertRaises(ValidationError):
            services.cancel_reservation(self.make(start=-1, status=Status.CHECKED_IN))

    def test_cancelled_reservation_cannot_be_confirmed_again(self):
        with self.assertRaises(ValidationError):
            services.confirm_reservation(self.make(status=Status.CANCELLED))


class ReservationViewTests(ReservationTestCase):
    def test_housekeeping_has_no_access(self):
        self.login(HOUSEKEEPING)
        self.assertEqual(self.client.get(reverse("reservations:list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("reservations:create")).status_code, 403)

    def test_anonymous_user_is_redirected(self):
        self.assertEqual(self.client.get(reverse("reservations:list")).status_code, 302)

    def test_create_flow_through_the_view(self):
        self.login(RECEPTION)
        response = self.client.post(reverse("reservations:create"), self.form_data())
        reservation = Reservation.objects.get()
        self.assertRedirects(response, reverse("reservations:detail", args=[reservation.pk]))
        self.assertEqual(reservation.status, Status.PENDING)

    def test_create_page_prefills_room_from_query_string(self):
        self.login(RECEPTION)
        response = self.client.get(reverse("reservations:create"), {"room": self.other_room.pk})
        self.assertEqual(response.context["form"].initial["room"], str(self.other_room.pk))

    def test_conflicting_post_shows_error_and_creates_nothing(self):
        self.make(start=1, nights=3)
        self.login(RECEPTION)
        response = self.client.post(reverse("reservations:create"), self.form_data())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Reservation.objects.count(), 1)

    def test_actions_require_post(self):
        self.login(RECEPTION)
        reservation = self.make(status=Status.PENDING)
        self.assertEqual(self.client.get(reverse("reservations:action", args=[reservation.pk, "confirm"])).status_code, 405)

    def test_action_endpoint_runs_the_service(self):
        self.login(RECEPTION)
        reservation = self.make(status=Status.PENDING)
        self.client.post(reverse("reservations:action", args=[reservation.pk, "confirm"]))
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Status.CONFIRMED)

    def test_unknown_action_is_404(self):
        self.login(RECEPTION)
        reservation = self.make()
        self.assertEqual(self.client.post(reverse("reservations:action", args=[reservation.pk, "explode"])).status_code, 404)

    def test_only_unstarted_reservations_can_be_edited(self):
        self.login(RECEPTION)
        started = self.make(start=-1, status=Status.CHECKED_IN)
        response = self.client.get(reverse("reservations:edit", args=[started.pk]))
        self.assertRedirects(response, reverse("reservations:detail", args=[started.pk]))

    def test_edit_updates_dates_and_recalculates_total(self):
        self.login(RECEPTION)
        reservation = self.make(start=1, nights=2)
        self.client.post(reverse("reservations:edit", args=[reservation.pk]), self.form_data(check_out=self.day(5)))
        reservation.refresh_from_db()
        self.assertEqual(reservation.total_price, Decimal("400.00"))

    def test_delete_rules(self):
        confirmed = self.make(start=10)
        cancelled = self.make(start=20, status=Status.CANCELLED)
        self.login(RECEPTION)
        self.assertEqual(self.client.post(reverse("reservations:delete", args=[cancelled.pk])).status_code, 403)
        self.client.logout()
        self.login(ADMIN)
        self.client.post(reverse("reservations:delete", args=[confirmed.pk]))
        self.assertTrue(Reservation.objects.filter(pk=confirmed.pk).exists())
        self.client.post(reverse("reservations:delete", args=[cancelled.pk]))
        self.assertFalse(Reservation.objects.filter(pk=cancelled.pk).exists())

    def test_guest_with_reservations_cannot_be_deleted(self):
        from django.db.models import ProtectedError
        self.make()
        with self.assertRaises(ProtectedError):
            self.guest.delete()


class ReservationListTests(ReservationTestCase):
    def setUp(self):
        super().setUp()
        self.mina = self.make(start=1, nights=2, room=self.room, guest=self.guest)
        self.daniel = self.make(start=10, nights=2, room=self.other_room, guest=self.other_guest, status=Status.PENDING)
        self.login(RECEPTION)

    def results(self, **params):
        response = self.client.get(reverse("reservations:list"), params)
        return list(response.context["page_obj"])

    def test_lists_everything_by_default(self):
        self.assertEqual(len(self.results()), 2)

    def test_search_by_guest_name_phone_and_room(self):
        self.assertEqual(self.results(q="mina"), [self.mina])
        self.assertEqual(self.results(q="Okafor Daniel"), [self.daniel])
        self.assertEqual(self.results(q="0912"), [self.mina])
        self.assertEqual(self.results(q="102"), [self.daniel])

    def test_filter_by_status(self):
        self.assertEqual(self.results(status="pending"), [self.daniel])

    def test_filter_by_date_range_uses_overlap(self):
        self.assertEqual(self.results(date_from=self.day(9), date_to=self.day(20)), [self.daniel])
        self.assertEqual(self.results(date_to=self.day(2)), [self.mina])

    def test_list_query_count_is_constant(self):
        with self.assertNumQueries(5):
            self.client.get(reverse("reservations:list"))
        for offset in range(20, 30):
            self.make(start=offset, nights=1)
        with self.assertNumQueries(5):
            self.client.get(reverse("reservations:list"))
