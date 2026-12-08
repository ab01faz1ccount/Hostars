"""Small helpers shared by test modules."""
from django.contrib.auth.models import Group, User

PASSWORD = "pass12345"


def make_user(username, role=None, **extra):
    user = User.objects.create_user(username=username, password=PASSWORD, **extra)
    if role:
        user.groups.add(Group.objects.get(name=role))
    return user
