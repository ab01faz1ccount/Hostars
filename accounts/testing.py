"""Small helpers shared by test modules."""
from django.contrib.auth.models import Group, User

PASSWORD = "pass12345"


def make_user(username, role=None, **extra):
    """Create a user (or return the existing one) and optionally give it a role."""
    user = User.objects.filter(username=username).first()
    if user is None:
        user = User.objects.create_user(username=username, password=PASSWORD, **extra)
    if role:
        user.groups.add(Group.objects.get(name=role))
    return user
