from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.roles import ADMIN, HOUSEKEEPING, RECEPTION
from accounts.testing import PASSWORD, make_user

from . import services
from .forms import EventForm
from .models import Event, Venue

Status = Event.Status
FORMAT = "%Y-%m-%dT%H:%M"


class EventTestCase(TestCase):
    def setUp(self):
        self.hall = Venue.objects.create(name="Grand Hall", venue_type=Venue.VenueType.EVENT_HALL, capacity=100)
        self.room = Venue.objects.create(name="Room A", venue_type=Venue.VenueType.MEETING, capacity=10)

    def at(self, days=0, hour=10):
        # Local (Tehran) clock time, because that is how forms interpret the times people type.
        base = timezone.localtime(timezone.now()).replace(minute=0, second=0, microsecond=0)
        return base.replace(hour=hour) + timedelta(days=days)

    def make(self, start_days=2, start_hour=10, hours=3, venue=None, status=Status.PLANNED, title="Meetup", **extra):
        start = self.at(start_days, start_hour)
        return Event.objects.create(
            title=title, venue=venue or self.hall, start_datetime=start, end_datetime=start + timedelta(hours=hours),
            organizer_name="Org", expected_attendees=5, status=status, **extra,
        )

    def form_data(self, **overrides):
        start = self.at(3, 9)
        data = {
            "title": "Workshop", "venue": self.hall.pk, "start_datetime": start.strftime(FORMAT),
            "end_datetime": (start + timedelta(hours=4)).strftime(FORMAT), "expected_attendees": 20,
            "organizer_name": "Skillbridge", "organizer_email": "", "organizer_phone": "", "notes": "",
        }
        data.update(overrides)
        return data

    def form(self, user=None, **overrides):
        return EventForm(self.form_data(**overrides), user=user or make_user("rec", RECEPTION))

    def login(self, role):
        make_user(role.lower(), role)
        self.client.login(username=role.lower(), password=PASSWORD)


class VenueConflictTests(EventTestCase):
    def window(self, start_hour, end_hour, days=3):
        return {
            "start_datetime": self.at(days, start_hour).strftime(FORMAT),
            "end_datetime": self.at(days, end_hour).strftime(FORMAT),
        }

    def test_overlapping_event_in_same_venue_is_rejected(self):
        self.make(start_days=3, start_hour=10, hours=4)  # 10:00 to 14:00
        form = self.form(**self.window(12, 16))
        self.assertFalse(form.is_valid())
        self.assertIn("venue", form.errors)

    def test_contained_and_enclosing_events_are_rejected(self):
        self.make(start_days=3, start_hour=10, hours=4)
        self.assertFalse(self.form(**self.window(11, 12)).is_valid())
        self.assertFalse(self.form(**self.window(8, 18)).is_valid())

    def test_back_to_back_events_are_allowed(self):
        self.make(start_days=3, start_hour=10, hours=4)  # ends 14:00
        self.assertTrue(self.form(**self.window(14, 17)).is_valid())
        self.assertTrue(self.form(**self.window(7, 10)).is_valid())

    def test_same_time_in_another_venue_is_allowed(self):
        self.make(start_days=3, start_hour=10, hours=4)
        self.assertTrue(self.form(venue=self.room.pk, expected_attendees=5, **self.window(10, 14)).is_valid())

    def test_cancelled_events_do_not_block_the_venue(self):
        self.make(start_days=3, start_hour=10, hours=4, status=Status.CANCELLED)
        self.assertTrue(self.form(**self.window(10, 14)).is_valid())

    def test_confirmed_events_block_the_venue(self):
        self.make(start_days=3, start_hour=10, hours=4, status=Status.CONFIRMED)
        self.assertFalse(self.form(**self.window(10, 14)).is_valid())

    def test_editing_an_event_ignores_itself(self):
        event = self.make(start_days=3, start_hour=9, hours=4)
        form = EventForm(self.form_data(expected_attendees=30), instance=event, user=make_user("rec", RECEPTION))
        self.assertTrue(form.is_valid(), form.errors)

    def test_service_rechecks_conflicts_before_saving(self):
        self.make(start_days=3, start_hour=10, hours=4)
        clash = Event(title="Clash", venue=self.hall, start_datetime=self.at(3, 11), end_datetime=self.at(3, 13),
                      organizer_name="X", expected_attendees=5)
        with self.assertRaises(ValidationError):
            services.save_event(clash)
        self.assertEqual(Event.objects.count(), 1)


class EventValidationTests(EventTestCase):
    def test_end_must_be_after_start(self):
        for end_hour in (9, 5):
            form = self.form(end_datetime=self.at(3, end_hour).strftime(FORMAT))
            self.assertFalse(form.is_valid())
            self.assertIn("end_datetime", form.errors)

    def test_attendees_cannot_exceed_venue_capacity(self):
        form = self.form(venue=self.room.pk, expected_attendees=11)
        self.assertFalse(form.is_valid())
        self.assertIn("expected_attendees", form.errors)
        self.assertTrue(self.form(venue=self.room.pk, expected_attendees=10).is_valid())

    def test_inactive_venue_cannot_be_booked(self):
        Venue.objects.filter(pk=self.room.pk).update(is_active=False)
        form = self.form(venue=self.room.pk, expected_attendees=5)
        self.assertFalse(form.is_valid())
        self.assertIn("venue", form.errors)

    def test_existing_event_keeps_an_inactive_venue(self):
        event = self.make(start_days=3, start_hour=9, hours=4, venue=self.room)
        Venue.objects.filter(pk=self.room.pk).update(is_active=False)
        event.refresh_from_db()
        form = EventForm(self.form_data(venue=self.room.pk, expected_attendees=5), instance=event, user=make_user("rec", RECEPTION))
        self.assertTrue(form.is_valid(), form.errors)

    def test_reception_cannot_create_past_events_but_admin_can(self):
        past = {"start_datetime": self.at(-3, 9).strftime(FORMAT), "end_datetime": self.at(-3, 12).strftime(FORMAT)}
        form = self.form(**past)
        self.assertFalse(form.is_valid())
        self.assertIn("start_datetime", form.errors)
        self.assertTrue(self.form(user=make_user("boss", ADMIN), **past).is_valid())

    def test_database_rejects_inverted_times(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Event.objects.create(title="Bad", venue=self.hall, start_datetime=self.at(3, 12), end_datetime=self.at(3, 10),
                                 organizer_name="X")


class LifecycleTests(EventTestCase):
    def test_confirm_planned_event(self):
        event = self.make()
        services.confirm_event(event)
        event.refresh_from_db()
        self.assertEqual(event.status, Status.CONFIRMED)

    def test_cancelled_event_cannot_be_confirmed(self):
        with self.assertRaises(ValidationError):
            services.confirm_event(self.make(status=Status.CANCELLED))

    def test_event_cannot_be_completed_before_it_starts(self):
        with self.assertRaises(ValidationError):
            services.complete_event(self.make(start_days=2, status=Status.CONFIRMED))

    def test_started_confirmed_event_can_be_completed(self):
        event = self.make(start_days=-1, status=Status.CONFIRMED)
        services.complete_event(event)
        event.refresh_from_db()
        self.assertEqual(event.status, Status.COMPLETED)

    def test_planned_event_cannot_be_completed(self):
        with self.assertRaises(ValidationError):
            services.complete_event(self.make(start_days=-1, status=Status.PLANNED))

    def test_cancel_frees_the_venue(self):
        event = self.make(start_days=3, start_hour=9, hours=4)
        self.assertFalse(self.form().is_valid())
        services.cancel_event(event)
        self.assertTrue(self.form().is_valid())

    def test_completed_event_cannot_be_cancelled(self):
        with self.assertRaises(ValidationError):
            services.cancel_event(self.make(start_days=-2, status=Status.COMPLETED))


class EventViewTests(EventTestCase):
    def test_housekeeping_and_anonymous_have_no_access(self):
        self.assertEqual(self.client.get(reverse("events:list")).status_code, 302)
        self.login(HOUSEKEEPING)
        for name in ("events:list", "events:create", "events:venue_list"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)

    def test_reception_can_create_event_through_the_view(self):
        self.login(RECEPTION)
        response = self.client.post(reverse("events:create"), self.form_data())
        event = Event.objects.get()
        self.assertRedirects(response, reverse("events:detail", args=[event.pk]))
        self.assertEqual((event.status, event.created_by.username), (Status.PLANNED, "reception"))

    def test_conflicting_post_creates_nothing(self):
        self.make(start_days=3, start_hour=9, hours=4)
        self.login(RECEPTION)
        response = self.client.post(reverse("events:create"), self.form_data())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Event.objects.count(), 1)

    def test_actions_require_post_and_unknown_actions_404(self):
        self.login(RECEPTION)
        event = self.make()
        self.assertEqual(self.client.get(reverse("events:action", args=[event.pk, "confirm"])).status_code, 405)
        self.assertEqual(self.client.post(reverse("events:action", args=[event.pk, "explode"])).status_code, 404)

    def test_action_endpoint_runs_the_service(self):
        self.login(RECEPTION)
        event = self.make()
        self.client.post(reverse("events:action", args=[event.pk, "confirm"]))
        event.refresh_from_db()
        self.assertEqual(event.status, Status.CONFIRMED)

    def test_completed_events_cannot_be_edited(self):
        self.login(RECEPTION)
        event = self.make(start_days=-2, status=Status.COMPLETED)
        response = self.client.get(reverse("events:edit", args=[event.pk]))
        self.assertRedirects(response, reverse("events:detail", args=[event.pk]))

    def test_delete_rules(self):
        confirmed = self.make(status=Status.CONFIRMED, title="Keep")
        planned = self.make(start_days=9, title="Remove")
        self.login(RECEPTION)
        self.assertEqual(self.client.post(reverse("events:delete", args=[planned.pk])).status_code, 403)
        self.client.logout()
        self.login(ADMIN)
        self.client.post(reverse("events:delete", args=[confirmed.pk]))
        self.assertTrue(Event.objects.filter(pk=confirmed.pk).exists())
        self.client.post(reverse("events:delete", args=[planned.pk]))
        self.assertFalse(Event.objects.filter(pk=planned.pk).exists())


class EventListTests(EventTestCase):
    def setUp(self):
        super().setUp()
        self.upcoming = self.make(start_days=5, title="Wedding Fair", venue=self.hall, status=Status.CONFIRMED)
        self.past = self.make(start_days=-5, title="Old Conference", venue=self.room, status=Status.COMPLETED)
        self.login(RECEPTION)

    def results(self, **params):
        return list(self.client.get(reverse("events:list"), params).context["page_obj"])

    def test_default_shows_upcoming_events_only(self):
        self.assertEqual(self.results(), [self.upcoming])

    def test_past_and_all(self):
        self.assertEqual(self.results(when="past"), [self.past])
        self.assertEqual(set(self.results(when="all")), {self.upcoming, self.past})

    def test_filters(self):
        self.assertEqual(self.results(when="all", venue=self.room.pk), [self.past])
        self.assertEqual(self.results(when="all", status="confirmed"), [self.upcoming])
        self.assertEqual(self.results(when="all", q="wedding"), [self.upcoming])

    def test_list_query_count_is_constant(self):
        with self.assertNumQueries(6):
            self.client.get(reverse("events:list"))
        for offset in range(10, 20):
            self.make(start_days=offset, title=f"E{offset}")
        with self.assertNumQueries(6):
            self.client.get(reverse("events:list"))


class VenueTests(EventTestCase):
    def test_reception_can_view_but_not_manage_venues(self):
        self.login(RECEPTION)
        self.assertEqual(self.client.get(reverse("events:venue_list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("events:venue_detail", args=[self.hall.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("events:venue_create")).status_code, 403)
        self.assertEqual(self.client.post(reverse("events:venue_delete", args=[self.hall.pk])).status_code, 403)

    def test_admin_can_create_venue(self):
        self.login(ADMIN)
        self.client.post(reverse("events:venue_create"), {
            "name": "Rooftop", "venue_type": "event_hall", "capacity": 50, "description": "", "is_active": "on",
        })
        self.assertTrue(Venue.objects.filter(name="Rooftop", is_active=True).exists())

    def test_venue_with_events_cannot_be_deleted(self):
        self.make(venue=self.hall)
        self.login(ADMIN)
        self.client.post(reverse("events:venue_delete", args=[self.hall.pk]))
        self.assertTrue(Venue.objects.filter(pk=self.hall.pk).exists())
        with self.assertRaises(ProtectedError):
            self.hall.delete()

    def test_venue_without_events_can_be_deleted(self):
        self.login(ADMIN)
        self.client.post(reverse("events:venue_delete", args=[self.room.pk]))
        self.assertFalse(Venue.objects.filter(pk=self.room.pk).exists())

    def test_upcoming_count_ignores_cancelled_and_past_events(self):
        self.make(start_days=4, venue=self.hall)
        self.make(start_days=6, venue=self.hall, status=Status.CANCELLED)
        self.make(start_days=-6, venue=self.hall, status=Status.COMPLETED)
        self.login(RECEPTION)
        venues = {v.pk: v for v in self.client.get(reverse("events:venue_list")).context["venues"]}
        self.assertEqual(venues[self.hall.pk].upcoming_count, 1)
