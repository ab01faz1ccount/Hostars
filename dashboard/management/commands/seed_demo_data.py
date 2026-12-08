import random
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from guests.models import Guest
from reservations.models import Reservation
from reservations.services import calculate_total, find_conflicts
from rooms.models import Room, RoomType

ROOM_TYPES = [
    ("Single", "Compact room for one traveller.", "70.00", 1),
    ("Double", "Queen bed, desk and city view.", "110.00", 2),
    ("Twin", "Two single beds.", "105.00", 2),
    ("Family", "Two connected sleeping areas.", "170.00", 4),
    ("Suite", "Separate lounge and king bed.", "260.00", 3),
]
GUESTS = [
    ("Mina", "Rahimi"), ("Daniel", "Okafor"), ("Sofia", "Lindgren"), ("Arjun", "Mehta"),
    ("Clara", "Weiss"), ("Yusuf", "Demir"), ("Hana", "Sato"), ("Lucas", "Moreau"),
]


class Command(BaseCommand):
    help = "Create sample hotel data for local demos. Safe to run more than once."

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

        layout = {1: ["Single", "Single", "Double", "Double", "Twin", "Twin", "Family", "Double"],
                  2: ["Double", "Double", "Twin", "Twin", "Family", "Family", "Suite", "Double"],
                  3: ["Suite", "Suite", "Double", "Twin", "Family", "Suite"]}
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

        guests = [
            Guest.objects.get_or_create(
                first_name=f, last_name=l,
                defaults={"email": f"{f.lower()}.{l.lower()}@example.com", "phone": f"+1 555 01{index:02d}"},
            )[0]
            for index, (f, l) in enumerate(GUESTS)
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
                Reservation.objects.create(
                    guest=guest, room=room, check_in=check_in, check_out=check_out, guests_count=count,
                    status=booking_status, total_price=calculate_total(room, check_in, check_out),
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
        self.stdout.write(self.style.SUCCESS("Demo data ready."))
