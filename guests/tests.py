from datetime import timedelta
from decimal import Decimal

from django.db.models import ProtectedError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.roles import ADMIN, HOUSEKEEPING, RECEPTION
from accounts.testing import PASSWORD, make_user
from reservations.models import Reservation
from rooms.models import Room, RoomType

from .forms import GuestForm
from .models import Guest


class GuestTestCase(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.mina = Guest.objects.create(first_name="Mina", last_name="Rahimi", email="mina@example.com", phone="0912111")
        self.daniel = Guest.objects.create(first_name="Daniel", last_name="Okafor", phone="0700222", national_id="P123456")
        room_type = RoomType.objects.create(name="Double", base_price=Decimal("100.00"), capacity=2)
        self.room = Room.objects.create(number="101", floor=1, room_type=room_type)

    def login(self, role):
        make_user(role.lower(), role)
        self.client.login(username=role.lower(), password=PASSWORD)

    def book(self, guest, start, nights, status=Reservation.Status.CONFIRMED):
        return Reservation.objects.create(
            guest=guest, room=self.room, check_in=self.today + timedelta(days=start),
            check_out=self.today + timedelta(days=start + nights), status=status, total_price=Decimal("100.00") * nights,
        )


class GuestFormTests(GuestTestCase):
    def test_requires_email_or_phone(self):
        form = GuestForm({"first_name": "No", "last_name": "Contact"})
        self.assertFalse(form.is_valid())
        self.assertTrue(form.non_field_errors())

    def test_email_alone_or_phone_alone_is_enough(self):
        self.assertTrue(GuestForm({"first_name": "A", "last_name": "B", "email": "a@example.com"}).is_valid())
        self.assertTrue(GuestForm({"first_name": "A", "last_name": "B", "phone": "123"}).is_valid())

    def test_invalid_email_is_rejected(self):
        form = GuestForm({"first_name": "A", "last_name": "B", "email": "not-an-email", "phone": "1"})
        self.assertIn("email", form.errors)


class GuestAccessTests(GuestTestCase):
    def test_anonymous_user_is_redirected(self):
        self.assertEqual(self.client.get(reverse("guests:list")).status_code, 302)

    def test_housekeeping_has_no_access(self):
        self.login(HOUSEKEEPING)
        self.assertEqual(self.client.get(reverse("guests:list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("guests:detail", args=[self.mina.pk])).status_code, 403)

    def test_reception_can_manage_guests_but_not_delete(self):
        self.login(RECEPTION)
        self.assertEqual(self.client.get(reverse("guests:create")).status_code, 200)
        self.assertEqual(self.client.get(reverse("guests:edit", args=[self.mina.pk])).status_code, 200)
        self.assertEqual(self.client.post(reverse("guests:delete", args=[self.mina.pk])).status_code, 403)
        self.assertTrue(Guest.objects.filter(pk=self.mina.pk).exists())


class GuestListTests(GuestTestCase):
    def setUp(self):
        super().setUp()
        self.login(RECEPTION)

    def results(self, **params):
        return list(self.client.get(reverse("guests:list"), params).context["page_obj"])

    def test_search_by_name_email_phone_and_id(self):
        self.assertEqual(self.results(q="mina"), [self.mina])
        self.assertEqual(self.results(q="Okafor Daniel"), [self.daniel])
        self.assertEqual(self.results(q="example.com"), [self.mina])
        self.assertEqual(self.results(q="0700"), [self.daniel])
        self.assertEqual(self.results(q="P1234"), [self.daniel])

    def test_search_without_match_is_empty(self):
        self.assertEqual(self.results(q="nobody"), [])

    def test_list_shows_stay_counts_without_cancelled_reservations(self):
        self.book(self.mina, 1, 2)
        self.book(self.mina, 10, 2, status=Reservation.Status.CANCELLED)
        mina = next(g for g in self.results() if g.pk == self.mina.pk)
        self.assertEqual(mina.stay_count, 1)

    def test_list_query_count_is_constant(self):
        with self.assertNumQueries(5):
            self.client.get(reverse("guests:list"))
        for index in range(10):
            Guest.objects.create(first_name=f"G{index}", last_name="Test", phone="1")
        with self.assertNumQueries(5):
            self.client.get(reverse("guests:list"))


class GuestDetailTests(GuestTestCase):
    def test_history_stats_and_order(self):
        older = self.book(self.mina, -10, 2, status=Reservation.Status.CHECKED_OUT)
        newer = self.book(self.mina, 5, 3)
        cancelled = self.book(self.mina, 20, 1, status=Reservation.Status.CANCELLED)
        self.book(self.daniel, 30, 1)
        self.login(RECEPTION)
        response = self.client.get(reverse("guests:detail", args=[self.mina.pk]))
        # Newest first, and cancelled stays are listed but not counted in the stats.
        self.assertEqual([r.pk for r in response.context["history"]], [cancelled.pk, newer.pk, older.pk])
        self.assertEqual(response.context["stay_count"], 2)
        self.assertEqual(response.context["night_count"], 5)
        self.assertEqual(response.context["total_booked"], Decimal("500.00"))

    def test_other_guests_reservations_are_not_shown(self):
        self.book(self.daniel, 1, 1)
        self.login(RECEPTION)
        response = self.client.get(reverse("guests:detail", args=[self.mina.pk]))
        self.assertEqual(response.context["history"], [])


class GuestManagementTests(GuestTestCase):
    def test_create_guest(self):
        self.login(RECEPTION)
        response = self.client.post(reverse("guests:create"), {"first_name": "Sofia", "last_name": "Lindgren", "phone": "555"})
        guest = Guest.objects.get(first_name="Sofia")
        self.assertRedirects(response, reverse("guests:detail", args=[guest.pk]))

    def test_create_returns_to_reservation_form_with_new_guest_selected(self):
        self.login(RECEPTION)
        next_url = f"{reverse('reservations:create')}?room={self.room.pk}"
        response = self.client.post(
            f"{reverse('guests:create')}?next={next_url}",
            {"first_name": "Sofia", "last_name": "Lindgren", "phone": "555"},
        )
        guest = Guest.objects.get(first_name="Sofia")
        self.assertRedirects(response, f"{next_url}&guest={guest.pk}")
        page = self.client.get(f"{next_url}&guest={guest.pk}")
        self.assertEqual(page.context["form"].initial["guest"], str(guest.pk))

    def test_external_next_url_is_ignored(self):
        self.login(RECEPTION)
        response = self.client.post(
            f"{reverse('guests:create')}?next=https://evil.example/",
            {"first_name": "Sofia", "last_name": "Lindgren", "phone": "555"},
        )
        guest = Guest.objects.get(first_name="Sofia")
        self.assertRedirects(response, reverse("guests:detail", args=[guest.pk]))

    def test_edit_guest(self):
        self.login(RECEPTION)
        self.client.post(reverse("guests:edit", args=[self.mina.pk]),
                         {"first_name": "Mina", "last_name": "Rahimi-Khan", "phone": "0912111"})
        self.mina.refresh_from_db()
        self.assertEqual(self.mina.last_name, "Rahimi-Khan")

    def test_guest_with_reservations_cannot_be_deleted(self):
        self.book(self.mina, 1, 1)
        self.login(ADMIN)
        self.client.post(reverse("guests:delete", args=[self.mina.pk]))
        self.assertTrue(Guest.objects.filter(pk=self.mina.pk).exists())
        with self.assertRaises(ProtectedError):
            self.mina.delete()

    def test_admin_can_delete_guest_without_reservations(self):
        self.login(ADMIN)
        self.client.post(reverse("guests:delete", args=[self.daniel.pk]))
        self.assertFalse(Guest.objects.filter(pk=self.daniel.pk).exists())
