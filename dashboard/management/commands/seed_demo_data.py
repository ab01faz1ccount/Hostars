import random
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from guests.models import Guest
from reservations.models import Reservation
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

        guests = [Guest.objects.get_or_create(first_name=f, last_name=l,
                                              defaults={"email": f"{f.lower()}.{l.lower()}@example.com"})[0]
                  for f, l in GUESTS]

        if not Reservation.objects.filter(status=Reservation.Status.CHECKED_IN).exists():
            today = timezone.localdate()
            # Read statuses from the database: the objects in `rooms` were not refreshed after the update above.
            candidates = list(Room.objects.filter(status=Room.Status.READY).order_by("floor", "number"))
            for guest, room in zip(guests, rng.sample(candidates, len(guests))):
                nights = rng.randint(2, 5)
                check_in = today - timedelta(days=rng.randint(0, 1))
                Reservation.objects.create(
                    guest=guest, room=room, check_in=check_in, check_out=check_in + timedelta(days=nights),
                    guests_count=1, status=Reservation.Status.CHECKED_IN,
                    total_price=room.price_per_night * nights,
                )
        self.stdout.write(self.style.SUCCESS("Demo data ready."))
