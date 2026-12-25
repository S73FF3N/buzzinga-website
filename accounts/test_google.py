"""Google sign-in (allauth), without talking to Google: the tests start where Google returns."""

from io import StringIO

from allauth.account.models import EmailAddress
from allauth.core import context
from allauth.socialaccount.adapter import get_adapter as get_social_adapter
from allauth.socialaccount.helpers import complete_social_login
from allauth.socialaccount.models import SocialAccount, SocialLogin
from django.contrib.auth.models import AnonymousUser, User
from django.contrib.messages import get_messages
from django.contrib.messages.middleware import MessageMiddleware
from django.contrib.sessions.middleware import SessionMiddleware
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import RequestFactory, TestCase
from django.urls import reverse

from accounts import login_emails
from buzzinga_website.auth_settings import configure, google_apps


def google(email, uid="g-1", verified=True, process="login", user=None, next_url="/quizliga/"):
    """Run allauth's social login as if Google had returned ``email``. Returns (response, request)."""
    request = RequestFactory().get("/accounts/google/login/callback/")
    SessionMiddleware(lambda r: None).process_request(request)
    request.session.save()
    MessageMiddleware(lambda r: None).process_request(request)
    request.user = user or AnonymousUser()
    account = SocialAccount(provider="google", uid=uid,
                            extra_data={"email": email, "email_verified": verified, "name": "Neu Ling"})
    with context.request_context(request):
        provider = get_social_adapter().get_provider(request, "google")
        login = SocialLogin(user=User(email=email, first_name="Neu"), account=account, provider=provider,
                            email_addresses=[EmailAddress(email=email, verified=verified, primary=True)])
        login.state = {"process": process, "next": next_url}
        response = complete_social_login(request, login)
    return response, request


def signed_in(request):
    return request.session.get("_auth_user_id")


class GoogleSignInTests(TestCase):
    def setUp(self):
        self.anna = User.objects.create_user("anna", email="anna@firma.de", password="geheim")

    def test_new_person_gets_an_account(self):
        response, request = google("neu@gmail.com")
        user = User.objects.get(email="neu@gmail.com")
        self.assertEqual(signed_in(request), str(user.pk))
        self.assertEqual(response.url, "/quizliga/")
        self.assertTrue(SocialAccount.objects.filter(user=user, provider="google").exists())
        self.assertTrue(EmailAddress.objects.get(user=user).verified)

    def test_stored_google_address_opens_the_existing_account(self):
        login_emails.add(self.anna, "Anna.Privat@gmail.com")
        response, request = google("anna.privat@gmail.com")
        self.assertEqual(signed_in(request), str(self.anna.pk))
        self.assertEqual(User.objects.count(), 1)
        self.assertTrue(SocialAccount.objects.filter(user=self.anna).exists())  # linked from now on
        self.anna.refresh_from_db()
        self.assertTrue(self.anna.check_password("geheim"))  # password kept
        # second time via the link, even after the address was removed
        EmailAddress.objects.filter(email="anna.privat@gmail.com").delete()
        _, request = google("anna.privat@gmail.com")
        self.assertEqual(signed_in(request), str(self.anna.pk))

    def test_address_only_in_the_user_field_is_refused(self):
        response, request = google("anna@firma.de")
        self.assertIsNone(signed_in(request))
        self.assertEqual(response.url, reverse("account_login"))
        self.assertIn("noch nicht als Anmelde-Adresse hinterlegt", str(list(get_messages(request))[0]))
        self.assertEqual(User.objects.count(), 1)  # no second account
        self.anna.refresh_from_db()
        self.assertTrue(self.anna.check_password("geheim"))  # allauth did not wipe it

    def test_shared_address_is_refused(self):
        ben = User.objects.create_user("ben", email="team@gmail.com")
        EmailAddress.objects.create(user=self.anna, email="team@gmail.com", verified=True)
        _, request = google("team@gmail.com")
        self.assertIsNone(signed_in(request))
        self.assertEqual(User.objects.count(), 2)
        self.assertIsNone(login_emails.trusted_owner("team@gmail.com"))
        self.assertTrue(ben.pk)

    def test_connect_in_the_profile(self):
        _, request = google("anna.neu@gmail.com", process="connect", user=self.anna)
        self.assertTrue(SocialAccount.objects.filter(user=self.anna, provider="google").exists())
        ben = User.objects.create_user("ben")
        login_emails.add(ben, "ben@gmail.com")
        _, request = google("ben@gmail.com", uid="g-2", process="connect", user=self.anna)
        self.assertFalse(SocialAccount.objects.filter(uid="g-2").exists())  # someone else's address


class AddressTests(TestCase):
    def setUp(self):
        self.anna = User.objects.create_user("anna", email="anna@firma.de")
        self.ben = User.objects.create_user("ben", email="ben@firma.de")

    def test_add_checks_other_accounts(self):
        login_emails.add(self.anna, "anna@gmail.com")
        self.assertEqual(login_emails.trusted_owner("ANNA@gmail.com"), self.anna.pk)
        with self.assertRaises(ValidationError):
            login_emails.add(self.ben, "anna@gmail.com")
        with self.assertRaises(ValidationError):
            login_emails.add(self.ben, "anna@firma.de")  # anna's user email
        login_emails.add(self.anna, "anna@gmail.com")  # idempotent
        self.assertEqual(EmailAddress.objects.filter(user=self.anna).count(), 1)

    def test_command(self):
        User.objects.create_user("carla")
        User.objects.create_user("dora", email="ben@firma.de")
        out = StringIO()
        call_command("login_emails", stdout=out)
        self.assertIn("Konten ohne E-Mail: 1", out.getvalue())
        self.assertIn("ben@firma.de: ben, dora", out.getvalue())
        call_command("login_emails", "--add", "carla", "carla@gmail.com", stdout=StringIO())
        self.assertEqual(login_emails.trusted_owner("carla@gmail.com"), User.objects.get(username="carla").pk)
        out = StringIO()
        call_command("login_emails", "--sync-user-emails", stdout=out)
        self.assertEqual(login_emails.trusted_owner("anna@firma.de"), self.anna.pk)
        self.assertIsNone(login_emails.trusted_owner("ben@firma.de"))
        self.assertIn("übersprungen", out.getvalue())

    def test_admin_inline(self):
        admin = User.objects.create_superuser("admin", "admin@firma.de", "pw")
        self.client.force_login(admin)
        url = reverse("admin:auth_user_change", args=[self.anna.pk])
        self.assertContains(self.client.get(url), "Anmelde-Adressen")


class PageTests(TestCase):
    def test_login_page(self):
        page = self.client.get(reverse("account_login") + "?next=/kicker/")
        self.assertContains(page, "Mit Google anmelden")
        self.assertContains(page, "/accounts/google/login/?process=login&amp;next=%2Fkicker%2F")
        self.assertEqual(reverse("accounts:login"), reverse("account_login"))

    def test_password_login_and_old_urls(self):
        User.objects.create_user("anna", email="anna@firma.de", password="geheim")
        response = self.client.post(reverse("account_login"), {"login": "anna", "password": "geheim"})
        self.assertRedirects(response, reverse("start"), fetch_redirect_response=False)
        self.client.logout()
        response = self.client.post(reverse("account_login"), {"login": "anna@firma.de", "password": "geheim"})
        self.assertEqual(response.status_code, 302)
        response = self.client.get(reverse("accounts:password_reset"))
        self.assertRedirects(response, reverse("account_reset_password"), fetch_redirect_response=False)

    def test_no_signup_form(self):
        self.assertContains(self.client.get(reverse("account_signup")), "", status_code=200)
        self.assertNotContains(self.client.get(reverse("account_signup")), 'name="password1"')

    def test_profile_shows_sign_in_section(self):
        user = User.objects.create_user("anna", password="geheim")
        self.client.force_login(user)
        page = self.client.get(reverse("accounts:profile", args=["10"]))
        self.assertContains(page, "Google verknüpfen")
        self.assertContains(page, reverse("account_change_password"))

    def test_no_duplicate_paths(self):
        from django.urls import URLResolver, get_resolver

        def routes(patterns, prefix=""):
            for p in patterns:
                if isinstance(p, URLResolver):
                    yield from routes(p.url_patterns, prefix + str(p.pattern))
                else:
                    yield prefix + str(p.pattern)

        seen = {}
        for route in routes(get_resolver().url_patterns):
            seen[route] = seen.get(route, 0) + 1
        twice = {r for r, n in seen.items() if n > 1}
        self.assertEqual(twice, {"accounts/login/", "accounts/logout/"})  # same allauth views, two names


class SettingsTests(TestCase):
    def test_configure_is_additive(self):
        settings = {"INSTALLED_APPS": ["django.contrib.sites", "accounts"], "MIDDLEWARE": ["x"]}
        configure(settings, environ={})
        self.assertEqual(settings["INSTALLED_APPS"].count("django.contrib.sites"), 1)
        settings = {"INSTALLED_APPS": ["allauth", "allauth.account", "accounts"], "MIDDLEWARE": []}
        configure(settings, environ={})
        apps = settings["INSTALLED_APPS"]
        self.assertLess(apps.index("accounts"), apps.index("allauth.account"))  # our templates win
        self.assertEqual(settings["SOCIALACCOUNT_PROVIDERS"]["google"]["APPS"], [])
        self.assertEqual(settings["MIDDLEWARE"][-1], "allauth.account.middleware.AccountMiddleware")
        self.assertEqual(google_apps({"GOOGLE_CLIENT_ID": "a", "GOOGLE_CLIENT_SECRET": "b"})[0]["client_id"], "a")
