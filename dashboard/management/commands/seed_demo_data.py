import random
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from guests.models import Guest
from events.models import Event, Venue
from events.services import find_conflicts as find_event_conflicts
from reservations.models import Reservation
from reservations.services import calculate_total, find_conflicts
from rooms.models import Room, RoomType

# Prices are in Toman per night.
ROOM_TYPES = [
    ("تک‌نفره", "اتاق جمع‌وجور برای یک مسافر.", "1200000", 1),
    ("دو نفره", "تخت دونفره، میز کار و منظره شهر.", "1900000", 2),
    ("توئین", "دو تخت جداگانه.", "1800000", 2),
    ("خانوادگی", "دو بخش خواب به‌هم‌پیوسته.", "2900000", 4),
    ("سوئیت", "نشیمن جداگانه و تخت کینگ.", "4500000", 3),
]
VENUES = [
    ("تالار بزرگ ارغوان", Venue.VenueType.WEDDING_HALL, 300),
    ("سالن همایش دریا", Venue.VenueType.EVENT_HALL, 120),
    ("سالن کنفرانس البرز", Venue.VenueType.CONFERENCE, 60),
    ("اتاق جلسه الف", Venue.VenueType.MEETING, 12),
    ("اتاق جلسه ب", Venue.VenueType.MEETING, 12),
]
EVENT_TITLES = [
    ("جشن عروسی رحیمی", "مینا رحیمی", 180), ("جلسه بررسی فروش فصلی", "شرکت آرین‌تجارت", 40),
    ("رونمایی محصول جدید", "آزمایشگاه نوین", 90), ("جلسه هیئت مدیره", "گروه صنعتی مهر", 10),
    ("شب خیریه مهرگان", "بنیاد نیکوکاری امید", 110), ("همایش تیم فروش", "راهکار پویا", 25),
    ("کارگاه آموزشی مدیریت", "آکادمی دانش‌پژوهان", 30), ("نشست خبری گردشگری", "اداره کل میراث فرهنگی", 45),
]
GUESTS = [
    ("مینا", "رحیمی"), ("دانیال", "کریمی"), ("سارا", "لطفی"), ("امیرحسین", "مرادی"),
    ("نگار", "ملکی"), ("یوسف", "رضایی"), ("هانیه", "صالحی"), ("بهرام", "محمدی"),
]


class Command(BaseCommand):
    help = "Create Persian sample hotel data for local demos. Safe to run more than once."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Demo data can only be created when DEBUG is True.")
        rng = random.Random(7)  # fixed seed keeps the demo layout stable

        types = {}
        for name, description, price, capacity in ROOM_TYPES:
            types[name], _ = RoomType.objects.get_or_create(
                name=name, defaults={"description": description, "base_price": Decimal(price), "capacity": capacity}
            )

        layout = {1: ["تک‌نفره", "تک‌نفره", "دو نفره", "دو نفره", "توئین", "توئین", "خانوادگی", "دو نفره"],
                  2: ["دو نفره", "دو نفره", "توئین", "توئین", "خانوادگی", "خانوادگی", "سوئیت", "دو نفره"],
                  3: ["سوئیت", "سوئیت", "دو نفره", "توئین", "خانوادگی", "سوئیت"]}
        rooms = []
        for floor, type_names in layout.items():
            for index, type_name in enumerate(type_names, start=1):
                room, _ = Room.objects.get_or_create(
                    number=f"{floor}{index:02d}", defaults={"floor": floor, "room_type": types[type_name]}
                )
                rooms.append(room)

        # A few rooms in non-default operational states.
        for number, status in [("105", Room.Status.CLEANING), ("207", Room.Status.CLEANING),
                               ("303", Room.Status.MAINTENANCE), ("306", Room.Status.OUT_OF_SERVICE)]:
            Room.objects.filter(number=number).update(status=status, status_updated_at=timezone.now())

        emails = ["mina.rahimi", "danial.karimi", "sara.lotfi", "amirhossein.moradi",
                  "negar.maleki", "yousef.rezaei", "haniyeh.salehi", "bahram.mohammadi"]
        guests = [
            Guest.objects.get_or_create(
                first_name=first, last_name=last,
                defaults={"email": f"{emails[index]}@example.com", "phone": f"0912 {1000000 + index * 111111}"},
            )[0]
            for index, (first, last) in enumerate(GUESTS)
        ]

        if not Reservation.objects.exists():
            today = timezone.localdate()
            status = Reservation.Status

            def book(guest, room, start_offset, nights, booking_status, count=1):
                check_in = today + timedelta(days=start_offset)
                check_out = check_in + timedelta(days=nights)
                # Cancelled stays never block a room, so they skip the overlap check.
                if booking_status != status.CANCELLED and find_conflicts(room, check_in, check_out).exists():
                    return
                # Guests who are in the house or already left get realistic real arrival/departure times.
                arrived = departed = None
                if booking_status in (status.CHECKED_IN, status.CHECKED_OUT):
                    arrived = timezone.make_aware(datetime.combine(check_in, time(14, 0)))
                if booking_status == status.CHECKED_OUT:
                    departed = timezone.make_aware(datetime.combine(check_out, time(11, 0)))
                Reservation.objects.create(
                    guest=guest, room=room, check_in=check_in, check_out=check_out, guests_count=count,
                    status=booking_status, total_price=calculate_total(room, check_in, check_out),
                    checked_in_at=arrived, checked_out_at=departed,
                )

            # Read statuses from the database: the objects in `rooms` were not refreshed after the update above.
            ready = list(Room.objects.filter(status=Room.Status.READY).order_by("floor", "number"))
            in_house = rng.sample(ready, len(guests))
            for guest, room in zip(guests, in_house):
                book(guest, room, -rng.randint(0, 1), rng.randint(2, 5), status.CHECKED_IN)

            for _ in range(10):  # upcoming stays
                book(rng.choice(guests), rng.choice(ready), rng.randint(1, 12), rng.randint(1, 5),
                     rng.choice([status.CONFIRMED, status.CONFIRMED, status.PENDING]))
            for _ in range(8):  # history
                book(rng.choice(guests), rng.choice(ready), -rng.randint(7, 40), rng.randint(1, 5), status.CHECKED_OUT)
            for _ in range(3):
                book(rng.choice(guests), rng.choice(ready), rng.randint(2, 15), rng.randint(1, 4), status.CANCELLED)
        venues = [
            Venue.objects.get_or_create(name=name, defaults={"venue_type": kind, "capacity": capacity})[0]
            for name, kind, capacity in VENUES
        ]
        if not Event.objects.exists():
            now = timezone.now().replace(minute=0, second=0, microsecond=0)
            for index, (title, organizer, attendees) in enumerate(EVENT_TITLES):
                venue = venues[index % len(venues)]
                # Spread events over the past three weeks and the next four; skip any that would overlap.
                start = (now + timedelta(days=rng.randint(-20, 28))).replace(hour=rng.randint(9, 18))
                end = start + timedelta(hours=rng.randint(2, 6))
                if find_event_conflicts(venue, start, end).exists():
                    continue
                if end < now:
                    event_status = Event.Status.COMPLETED
                else:
                    event_status = rng.choice([Event.Status.CONFIRMED, Event.Status.CONFIRMED, Event.Status.PLANNED])
                Event.objects.create(
                    title=title, venue=venue, start_datetime=start, end_datetime=end,
                    organizer_name=organizer, organizer_email=f"info{index + 1}@example.com", organizer_phone=f"021 {2000000 + index * 12345}",
                    expected_attendees=min(attendees, venue.capacity), status=event_status,
                )
        self.stdout.write(self.style.SUCCESS("Demo data ready."))
