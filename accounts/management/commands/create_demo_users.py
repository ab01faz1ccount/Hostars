from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand

from accounts.roles import ADMIN, HOUSEKEEPING, RECEPTION

DEMO_USERS = [
    ("admin_demo", ADMIN, True),
    ("reception_demo", RECEPTION, False),
    ("housekeeping_demo", HOUSEKEEPING, False),
]
DEMO_PASSWORD = "stayflow-demo-123"


class Command(BaseCommand):
    help = "Create one demo user per role. For local development only."

    def handle(self, *args, **options):
        for username, role, is_staff in DEMO_USERS:
            user, created = User.objects.get_or_create(username=username, defaults={"is_staff": is_staff})
            if created:
                user.set_password(DEMO_PASSWORD)
                user.save()
            user.groups.add(Group.objects.get(name=role))
            state = "created" if created else "already exists"
            self.stdout.write(f"{username} ({role}): {state}")
        self.stdout.write(self.style.WARNING(f"Demo password: {DEMO_PASSWORD} - never use this in production."))
