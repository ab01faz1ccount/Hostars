"""Right-to-left (Persian) support: direction, language switching and the translated app shell."""
import re
from pathlib import Path

from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import translation

from accounts.roles import ADMIN, HOUSEKEEPING, RECEPTION
from accounts.testing import PASSWORD, make_user


class DirectionTests(TestCase):
    def setUp(self):
        make_user("front", RECEPTION)
        self.client.login(username="front", password=PASSWORD)

    def use_persian(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "fa"

    def test_default_is_left_to_right_english(self):
        html = self.client.get(reverse("dashboard:home")).content.decode()
        self.assertIn('lang="en" dir="ltr"', html)
        self.assertNotIn("Vazirmatn", html)
        self.assertIn("Reservations", html)

    def test_persian_switches_to_rtl_with_translated_navigation(self):
        self.use_persian()
        html = self.client.get(reverse("dashboard:home")).content.decode()
        self.assertIn('lang="fa" dir="rtl"', html)
        self.assertIn("Vazirmatn", html)
        for word in ("داشبورد", "رزروها", "مهمانان", "خانه‌داری"):
            self.assertIn(word, html)

    def test_browser_language_preference_is_respected(self):
        response = self.client.get(reverse("dashboard:home"), headers={"accept-language": "fa"})
        self.assertIn('dir="rtl"', response.content.decode())

    def test_login_page_is_translated_and_rtl(self):
        self.client.logout()
        self.use_persian()
        html = self.client.get(reverse("accounts:login")).content.decode()
        self.assertIn('dir="rtl"', html)
        for word in ("خوش آمدید", "نام کاربری", "رمز عبور"):
            self.assertIn(word, html)

    def test_both_languages_are_offered_in_the_switcher(self):
        html = self.client.get(reverse("dashboard:home")).content.decode()
        self.assertIn('name="language" value="en"', html)
        self.assertIn('name="language" value="fa"', html)


class LanguageSwitchTests(TestCase):
    def test_switching_sets_the_cookie_and_returns_to_the_page(self):
        response = self.client.post(reverse("set_language"), {"language": "fa", "next": reverse("accounts:login")})
        self.assertRedirects(response, reverse("accounts:login"), fetch_redirect_response=False)
        self.assertEqual(self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value, "fa")
        self.assertIn('dir="rtl"', self.client.get(reverse("accounts:login")).content.decode())

    def test_switching_back_to_english_restores_ltr(self):
        self.client.post(reverse("set_language"), {"language": "fa", "next": "/"})
        self.client.post(reverse("set_language"), {"language": "en", "next": "/"})
        self.assertIn('dir="ltr"', self.client.get(reverse("accounts:login")).content.decode())

    def test_external_redirect_targets_are_ignored(self):
        response = self.client.post(reverse("set_language"), {"language": "fa", "next": "https://evil.example/"})
        self.assertEqual(response.url, "/")

    def test_unsupported_language_is_ignored(self):
        self.client.post(reverse("set_language"), {"language": "xx", "next": "/"})
        self.assertIn('dir="ltr"', self.client.get(reverse("accounts:login")).content.decode())


class AccessUnderPersianTests(TestCase):
    """Switching language must never change who may see what."""

    def setUp(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "fa"

    def test_anonymous_user_is_still_redirected_to_login(self):
        self.assertEqual(self.client.get(reverse("dashboard:home")).status_code, 302)

    def test_housekeeping_still_gets_403_with_translated_message(self):
        make_user("clean", HOUSEKEEPING)
        self.client.login(username="clean", password=PASSWORD)
        response = self.client.get(reverse("rooms:overview"))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "دسترسی ممنوع", status_code=403)

    def test_admin_pages_work_in_persian(self):
        make_user("boss", ADMIN)
        self.client.login(username="boss", password=PASSWORD)
        for name in ("dashboard:home", "rooms:overview", "reservations:list", "guests:list", "events:list", "housekeeping:board"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_404_page_is_translated(self):
        response = self.client.get("/no-such-page/")
        self.assertContains(response, "صفحه پیدا نشد", status_code=404)


class TranslationCatalogTests(TestCase):
    def test_every_translatable_template_string_has_a_persian_translation(self):
        """Guards against adding a {% trans %} tag without updating the catalog."""
        templates = Path(settings.BASE_DIR, "templates")
        found = set()
        for path in templates.rglob("*.html"):
            found.update(re.findall(r'{%\s*trans\s+"([^"]+)"\s*%}', path.read_text(encoding="utf-8")))
        self.assertGreater(len(found), 20)
        with translation.override("fa"):
            missing = sorted(text for text in found if translation.gettext(text) == text)
        self.assertEqual(missing, [])

    def test_python_strings_are_translated(self):
        with translation.override("fa"):
            self.assertEqual(translation.gettext("You have been signed out."), "از حساب کاربری خود خارج شدید.")
