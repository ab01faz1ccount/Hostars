from django.contrib.auth.models import Group, User
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.test import RequestFactory, TestCase
from django.urls import reverse

from .decorators import role_required
from .roles import ADMIN, HOUSEKEEPING, RECEPTION


def make_user(username, role=None, **extra):
    user = User.objects.create_user(username=username, password="pass12345", **extra)
    if role:
        user.groups.add(Group.objects.get(name=role))
    return user


class RoleRequiredDecoratorTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

        @role_required(ADMIN)
        def admin_only(request):
            return HttpResponse("ok")

        self.view = admin_only

    def _request(self, user):
        request = self.factory.get("/restricted/")
        request.user = user
        return request

    def test_anonymous_user_is_redirected_to_login(self):
        from django.contrib.auth.models import AnonymousUser

        response = self.view(self._request(AnonymousUser()))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

    def test_user_without_role_gets_403(self):
        with self.assertRaises(PermissionDenied):
            self.view(self._request(make_user("rec", RECEPTION)))

    def test_user_with_role_passes(self):
        response = self.view(self._request(make_user("boss", ADMIN)))
        self.assertEqual(response.status_code, 200)

    def test_superuser_is_treated_as_admin(self):
        superuser = User.objects.create_superuser("root", password="pass12345")
        self.assertEqual(self.view(self._request(superuser)).status_code, 200)


class LoginFlowTests(TestCase):
    def test_dashboard_requires_login(self):
        response = self.client.get(reverse("dashboard:home"))
        self.assertRedirects(response, f"{reverse('accounts:login')}?next=/")

    def test_user_with_any_role_can_log_in_and_see_dashboard(self):
        make_user("hk", HOUSEKEEPING)
        response = self.client.post(reverse("accounts:login"), {"username": "hk", "password": "pass12345"})
        self.assertRedirects(response, reverse("dashboard:home"))

    def test_user_without_role_cannot_open_dashboard(self):
        make_user("norole")
        self.client.login(username="norole", password="pass12345")
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 403)

    def test_wrong_password_shows_error(self):
        make_user("rec", RECEPTION)
        response = self.client.post(reverse("accounts:login"), {"username": "rec", "password": "wrong"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].non_field_errors())

    def test_external_next_url_is_ignored(self):
        make_user("rec", RECEPTION)
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "rec", "password": "pass12345", "next": "https://evil.example/"},
        )
        self.assertRedirects(response, reverse("dashboard:home"))

    def test_logout_requires_post(self):
        make_user("rec", RECEPTION)
        self.client.login(username="rec", password="pass12345")
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("accounts:login"))

    def test_role_groups_exist_after_migration(self):
        self.assertEqual(Group.objects.filter(name__in=[ADMIN, RECEPTION, HOUSEKEEPING]).count(), 3)
