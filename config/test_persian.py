"""Persian interface: Jalali dates, Toman prices, translated pages and live form helpers."""
import re
from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

from django.conf import settings
from django.core.management import call_command
from django.template import Context, Template
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.fields import JalaliDateField, JalaliDateInput, JalaliDateTimeField
from accounts.persian import (
    format_toman, jalali_format, jalali_input_string, jalali_month_start, parse_date, shift_jalali_month,
)
from accounts.roles import ADMIN, HOUSEKEEPING, RECEPTION
from accounts.testing import PASSWORD, make_user
from events.models import Event, Venue
from guests.models import Guest
from reservations.models import Reservation
from rooms.models import Room, RoomType


class JalaliHelperTests(TestCase):
    def test_known_dates_convert_correctly(self):
        self.assertEqual(jalali_format(date(2026, 12, 9), "l، j F Y"), "چهارشنبه، 18 آذر 1405")
        self.assertEqual(jalali_format(date(2025, 3, 21), "Y/m/d"), "1404/01/01")  # Nowruz 1404
        self.assertEqual(jalali_input_string(date(2026, 12, 9)), "1405/09/18")

    def test_every_month_and_weekday_name_is_used(self):
        names = {jalali_format(date(2026, 3, 21) + timedelta(days=day), "F") for day in range(0, 366, 15)}
        self.assertGreaterEqual(len(names), 12)
        self.assertEqual(jalali_format(date(2026, 12, 12), "l"), "شنبه")

    def test_datetimes_are_converted_to_tehran_time(self):
        moment = datetime(2026, 12, 9, 20, 45, tzinfo=dt_timezone.utc)  # 00:15 the next day in Tehran
        self.assertEqual(jalali_format(moment, "j F، H:i"), "19 آذر، 00:15")

    def test_parsing_accepts_persian_digits_and_separators(self):
        expected = date(2026, 12, 9)
        for text in ("1405/09/18", "۱۴۰۵/۰۹/۱۸", "1405-9-18", "۱۴۰۵.۹.۱۸", " 1405/09/18 ", "2026-12-09"):
            self.assertEqual(parse_date(text), expected, text)

    def test_parsing_rejects_impossible_dates(self):
        for text in ("", "abc", "1405/13/01", "1405/07/31", "1404/12/30", "1405/00/10"):
            with self.assertRaises(ValueError, msg=text):
                parse_date(text)
        self.assertEqual(parse_date("1403/12/30"), date(2025, 3, 20))  # 1403 is a leap year

    def test_jalali_months_start_on_the_right_gregorian_day(self):
        self.assertEqual(jalali_month_start(1405, 1), date(2026, 3, 21))
        self.assertEqual(shift_jalali_month(1405, 1, -1), (1404, 12))

    def test_toman_formatting(self):
        self.assertEqual(format_toman(Decimal("1500000")), "1٬500٬000 تومان")
        self.assertEqual(format_toman(0), "0 تومان")
        self.assertEqual(format_toman(None), "")

    def test_template_filters(self):
        html = Template('{% load persian %}{{ d|jdate:"j F Y" }}|{{ price|toman }}').render(
            Context({"d": date(2026, 12, 9), "price": 2900000})
        )
        self.assertEqual(html, "18 آذر 1405|2٬900٬000 تومان")


class JalaliFieldTests(TestCase):
    def test_date_field_reads_jalali_and_reports_persian_errors(self):
        field = JalaliDateField()
        self.assertEqual(field.clean("۱۴۰۵/۰۹/۱۸"), date(2026, 12, 9))
        with self.assertRaises(Exception) as caught:
            field.clean("31/31/31")
        self.assertIn("تاریخ معتبر نیست", str(caught.exception))

    def test_widget_shows_dates_in_jalali_even_for_iso_prefill(self):
        widget = JalaliDateInput()
        self.assertEqual(widget.format_value(date(2026, 12, 9)), "1405/09/18")
        self.assertEqual(widget.format_value("2026-12-09"), "1405/09/18")
        self.assertEqual(widget.format_value("1405/09/18"), "1405/09/18")
        self.assertIn("data-jdp", widget.render("d", date(2026, 12, 9)))

    def test_datetime_field_builds_a_tehran_time(self):
        value = JalaliDateTimeField().clean(["1405/09/18", "10:00"])
        self.assertEqual(value.astimezone(dt_timezone.utc), datetime(2026, 12, 9, 6, 30, tzinfo=dt_timezone.utc))

    def test_datetime_widget_accepts_split_and_combined_values(self):
        widget = JalaliDateTimeField().widget
        self.assertEqual(widget.value_from_datadict({"t_0": "1405/09/18", "t_1": "10:00"}, {}, "t"), ["1405/09/18", "10:00"])
        self.assertEqual(widget.value_from_datadict({"t": "2026-12-09T10:00"}, {}, "t"), ["2026-12-09", "10:00"])
        self.assertEqual(widget.decompress(datetime(2026, 12, 9, 6, 30, tzinfo=dt_timezone.utc)), [date(2026, 12, 9), "10:00"])

    def test_project_runs_on_tehran_time(self):
        self.assertEqual(settings.TIME_ZONE, "Asia/Tehran")
        self.assertEqual(settings.LANGUAGE_CODE, "fa")


class PersianFlowTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        room_type = RoomType.objects.create(name="دو نفره", base_price=Decimal("1900000"), capacity=2)
        self.room = Room.objects.create(number="104", floor=1, room_type=room_type)
        self.guest = Guest.objects.create(first_name="مینا", last_name="رحیمی", phone="09121234567")
        for role in (ADMIN, RECEPTION, HOUSEKEEPING):
            make_user(role.lower(), role)
        self.client.login(username="reception", password=PASSWORD)

    def test_reservation_can_be_created_with_jalali_dates(self):
        start = jalali_input_string(self.today + timedelta(days=10))
        end = jalali_input_string(self.today + timedelta(days=13))
        response = self.client.post(reverse("reservations:create"), {
            "guest": self.guest.pk, "room": self.room.pk, "check_in": start, "check_out": end, "guests_count": 2, "notes": "",
        })
        reservation = Reservation.objects.get()
        self.assertRedirects(response, reverse("reservations:detail", args=[reservation.pk]))
        self.assertEqual(reservation.check_in, self.today + timedelta(days=10))
        self.assertEqual(reservation.total_price, Decimal("5700000"))
        page = self.client.get(reverse("reservations:detail", args=[reservation.pk])).content.decode()
        self.assertIn(jalali_format(reservation.check_in, "l، j F Y"), page)
        self.assertIn("5٬700٬000 تومان", page)

    def test_invalid_jalali_date_shows_a_persian_error(self):
        response = self.client.post(reverse("reservations:create"), {
            "guest": self.guest.pk, "room": self.room.pk, "check_in": "1405/13/40", "check_out": "1405/13/41", "guests_count": 1,
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "تاریخ معتبر نیست")
        self.assertEqual(Reservation.objects.count(), 0)

    def test_reservation_list_filters_by_jalali_dates(self):
        near = Reservation.objects.create(guest=self.guest, room=self.room, check_in=self.today + timedelta(days=2),
                                          check_out=self.today + timedelta(days=4), total_price=1)
        far = Reservation.objects.create(guest=self.guest, room=self.room, check_in=self.today + timedelta(days=30),
                                         check_out=self.today + timedelta(days=32), total_price=1)
        response = self.client.get(reverse("reservations:list"), {"date_from": jalali_input_string(self.today + timedelta(days=20))})
        self.assertEqual(list(response.context["page_obj"]), [far])
        response = self.client.get(reverse("reservations:list"), {"date_to": jalali_input_string(self.today + timedelta(days=5))})
        self.assertEqual(list(response.context["page_obj"]), [near])

    def test_event_form_uses_tehran_clock_time(self):
        venue = Venue.objects.create(name="سالن الف", venue_type=Venue.VenueType.MEETING, capacity=20)
        day = jalali_input_string(self.today + timedelta(days=3))
        self.client.post(reverse("events:create"), {
            "title": "جلسه", "venue": venue.pk, "start_datetime_0": day, "start_datetime_1": "10:00",
            "end_datetime_0": day, "end_datetime_1": "12:00", "expected_attendees": 5, "organizer_name": "الف",
        })
        event = Event.objects.get()
        self.assertEqual(timezone.localtime(event.start_datetime).strftime("%H:%M"), "10:00")
        self.assertEqual(event.start_datetime.astimezone(dt_timezone.utc).strftime("%H:%M"), "06:30")
        page = self.client.get(reverse("events:detail", args=[event.pk])).content.decode()
        self.assertIn(jalali_format(event.start_datetime, "j F Y"), page)

    def test_event_form_shows_date_and_time_inputs(self):
        html = self.client.get(reverse("events:create")).content.decode()
        self.assertIn('class="datetime-pair"', html)
        self.assertIn('type="time"', html)


class QuoteEndpointTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        room_type = RoomType.objects.create(name="دو نفره", base_price=Decimal("1900000"), capacity=2)
        self.room = Room.objects.create(number="104", floor=1, room_type=room_type)
        self.guest = Guest.objects.create(first_name="مینا", last_name="رحیمی", phone="1")
        make_user("reception", RECEPTION)
        self.client.login(username="reception", password=PASSWORD)
        self.url = reverse("reservations:quote")

    def ask(self, start=5, end=8, **extra):
        params = {"room": self.room.pk, "check_in": jalali_input_string(self.today + timedelta(days=start)),
                  "check_out": jalali_input_string(self.today + timedelta(days=end)), "guests": 1, **extra}
        return self.client.get(self.url, params).json()

    def test_price_and_nights_are_calculated_on_the_server(self):
        data = self.ask()
        self.assertEqual((data["ready"], data["nights"], data["total"]), (True, 3, "5٬700٬000 تومان"))
        self.assertEqual(data["warnings"], [])

    def test_incomplete_input_is_not_an_error(self):
        self.assertEqual(self.client.get(self.url, {"room": self.room.pk, "check_in": "", "check_out": ""}).json(), {"ready": False})
        self.assertEqual(self.client.get(self.url).json(), {"ready": False})

    def test_wrong_date_order_is_reported(self):
        self.assertIn("بعد از تاریخ ورود", self.ask(start=8, end=5)["error"])

    def test_availability_conflict_and_capacity_are_reported_live(self):
        booking = Reservation.objects.create(guest=self.guest, room=self.room, check_in=self.today + timedelta(days=6),
                                             check_out=self.today + timedelta(days=9), status="confirmed", total_price=1)
        warnings = self.ask(guests=4)["warnings"]
        self.assertEqual(len(warnings), 2)
        self.assertTrue(any("رزرو شده است" in text for text in warnings))
        self.assertTrue(any("ظرفیت" in text for text in warnings))
        # Editing that same reservation must not collide with itself.
        self.assertEqual(self.ask(exclude=booking.pk)["warnings"], [])

    def test_only_front_desk_roles_can_ask(self):
        make_user("clean", HOUSEKEEPING)
        self.client.logout()
        self.client.login(username="clean", password=PASSWORD)
        self.assertEqual(self.client.get(self.url).status_code, 403)


class PersianInterfaceTests(TestCase):
    """The whole interface must be Persian and must not depend on any outside server."""

    def setUp(self):
        self.today = timezone.localdate()
        room_type = RoomType.objects.create(name="دو نفره", base_price=Decimal("1900000"), capacity=2)
        self.room = Room.objects.create(number="104", floor=1, room_type=room_type)
        self.guest = Guest.objects.create(first_name="مینا", last_name="رحیمی", phone="09121234567")
        self.reservation = Reservation.objects.create(
            guest=self.guest, room=self.room, check_in=self.today, check_out=self.today + timedelta(days=2),
            status="confirmed", total_price=Decimal("3800000"))
        self.venue = Venue.objects.create(name="سالن الف", venue_type=Venue.VenueType.MEETING, capacity=20)
        self.event = Event.objects.create(
            title="جلسه", venue=self.venue, start_datetime=timezone.now() + timedelta(days=1),
            end_datetime=timezone.now() + timedelta(days=1, hours=2), organizer_name="الف", status="planned")
        make_user("boss", ADMIN)
        self.client.login(username="boss", password=PASSWORD)

    def pages(self):
        return [
            reverse("dashboard:home"), reverse("rooms:overview"), reverse("rooms:overview") + "?view=table",
            reverse("rooms:detail", args=[self.room.pk]), reverse("rooms:create"), reverse("rooms:edit", args=[self.room.pk]),
            reverse("rooms:type_list"), reverse("rooms:type_create"), reverse("reservations:list"), reverse("reservations:create"),
            reverse("reservations:detail", args=[self.reservation.pk]), reverse("reservations:edit", args=[self.reservation.pk]),
            reverse("guests:list"), reverse("guests:detail", args=[self.guest.pk]), reverse("guests:create"),
            reverse("housekeeping:board"), reverse("events:list") + "?when=all", reverse("events:detail", args=[self.event.pk]),
            reverse("events:create"), reverse("events:venue_list"), reverse("events:venue_detail", args=[self.venue.pk]),
            reverse("rooms:delete", args=[self.room.pk]), "/missing-page/",
        ]

    def visible_text(self, html):
        html = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S)
        return re.sub(r"<[^>]+>", " ", html)

    def test_pages_are_right_to_left_persian_with_no_english_words(self):
        allowed = {"HosTars", "boss"}  # the brand and the signed-in username
        for page in self.pages():
            response = self.client.get(page)
            html = response.content.decode()
            self.assertIn('lang="fa" dir="rtl"', html, page)
            leftovers = set(re.findall(r"[A-Za-z]{3,}", self.visible_text(html))) - allowed
            self.assertEqual(leftovers, set(), page)

    def test_login_page_is_persian(self):
        self.client.logout()
        html = self.client.get(reverse("accounts:login")).content.decode()
        for word in ("خوش آمدید", "نام کاربری", "رمز عبور", "ورود"):
            self.assertIn(word, html)

    def test_pages_do_not_load_anything_from_outside(self):
        for page in (reverse("dashboard:home"), reverse("reservations:create"), reverse("accounts:login")):
            html = self.client.get(page).content.decode()
            self.assertEqual(re.findall(r'(?:src|href)="https?://[^"]+"', html), [], page)
            self.assertNotIn("googleapis", html)

    def test_bundled_assets_exist(self):
        from django.contrib.staticfiles import finders
        for asset in ("vendor/chart.umd.js", "vendor/lucide.min.js", "vendor/jalalidatepicker.min.js",
                      "vendor/jalalidatepicker.min.css", "vendor/fonts/Vazirmatn-FD-Regular.woff2",
                      "vendor/fonts/Vazirmatn-FD-Bold.woff2"):
            self.assertIsNotNone(finders.find(asset), asset)

    def test_choice_labels_and_validation_messages_are_persian(self):
        self.assertEqual(Reservation.Status.CHECKED_IN.label, "مقیم")
        self.assertEqual(Room.Status.OUT_OF_SERVICE.label, "خارج از سرویس")
        response = self.client.post(reverse("guests:create"), {"first_name": "الف", "last_name": "ب"})
        self.assertContains(response, "حداقل یک ایمیل یا شماره تلفن")
        self.client.logout()
        response = self.client.post(reverse("accounts:login"), {"username": "boss", "password": "wrong"})
        self.assertContains(response, "نام کاربری")
        self.assertNotContains(response, "Please enter")
        self.assertTrue(response.context["form"].non_field_errors())

    def test_action_messages_are_persian(self):
        self.client.post(reverse("reservations:action", args=[self.reservation.pk, "check-in"]))
        response = self.client.get(reverse("reservations:detail", args=[self.reservation.pk]))
        self.assertContains(response, "ورود مهمان ثبت شد.")


@override_settings(DEBUG=True)
class PersianDemoDataTests(TestCase):
    def test_seed_creates_persian_names_and_toman_prices(self):
        call_command("seed_demo_data", verbosity=0)
        self.assertEqual(Room.objects.count(), 22)
        self.assertTrue(RoomType.objects.filter(name="سوئیت", base_price=Decimal("4500000")).exists())
        self.assertFalse(RoomType.objects.filter(name="Suite").exists())
        self.assertTrue(Guest.objects.filter(last_name="رحیمی").exists())
        self.assertTrue(Venue.objects.filter(name="تالار بزرگ ارغوان").exists())
        self.assertTrue(Event.objects.filter(title__contains="جشن").exists())
        # Every Persian-looking demo name contains no Latin letters.
        for name in list(Guest.objects.values_list("last_name", flat=True)) + list(Venue.objects.values_list("name", flat=True)):
            self.assertIsNone(re.search(r"[A-Za-z]", name), name)

    def test_seed_is_safe_to_run_twice(self):
        call_command("seed_demo_data", verbosity=0)
        counts = (Room.objects.count(), Guest.objects.count(), Reservation.objects.count(), Event.objects.count())
        call_command("seed_demo_data", verbosity=0)
        self.assertEqual(counts, (Room.objects.count(), Guest.objects.count(), Reservation.objects.count(), Event.objects.count()))

    def test_seeded_checked_in_guests_have_real_arrival_times(self):
        call_command("seed_demo_data", verbosity=0)
        stays = Reservation.objects.filter(status="checked_in")
        self.assertTrue(stays.exists())
        self.assertFalse(stays.filter(checked_in_at__isnull=True).exists())
