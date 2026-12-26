"""Sign-up with any email address: a code by mail confirms it before the first sign-in."""

import re

from allauth.account.models import EmailAddress
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from accounts.test_google import google, signed_in

PASSWORD = "ein-sicheres-Passwort-42"
CODE_PAGE = "account_email_verification_sent"


def code():
    """The code in the last mail (on a line of its own)."""
    return re.search(r"^\s*([A-Z0-9-]{6,9})\s*$", mail.outbox[-1].body, re.M).group(1)


class SignupTests(TestCase):
    def setUp(self):
        cache.clear()  # rate limits

    def sign_up(self, email="neu@web.example", username="neu", **extra):
        return self.client.post(reverse("account_signup"), {
            "email": email, "username": username, "password1": PASSWORD, "password2": PASSWORD, **extra})

    def signed_in(self):
        return self.client.session.get("_auth_user_id")

    def test_any_address_with_code(self):
        self.assertContains(self.client.get(reverse("account_login")), reverse("account_signup"))
        response = self.sign_up(next="/buzzinga/")
        self.assertRedirects(response, reverse(CODE_PAGE))
        self.assertIsNone(self.signed_in())
        self.assertEqual(mail.outbox[-1].to, ["neu@web.example"])
        self.client.post(reverse(CODE_PAGE), {"code": "FALSCH"})
        self.assertIsNone(self.signed_in())
        response = self.client.post(reverse(CODE_PAGE), {"code": code()})
        self.assertRedirects(response, "/buzzinga/", fetch_redirect_response=False)
        user = User.objects.get(username="neu")
        self.assertEqual(self.signed_in(), str(user.pk))
        self.assertTrue(EmailAddress.objects.get(user=user).verified)

    def test_unconfirmed_account_gets_a_new_code_at_sign_in(self):
        self.sign_up()
        self.client.logout()
        cache.clear()
        response = self.client.post(reverse("account_login"), {"login": "neu", "password": PASSWORD})
        self.assertRedirects(response, reverse(CODE_PAGE))
        self.assertIsNone(self.signed_in())
        self.assertEqual(len(mail.outbox), 2)
        self.client.post(reverse(CODE_PAGE), {"code": code()})
        self.assertIsNotNone(self.signed_in())

    def test_new_code_and_mistyped_address(self):
        self.sign_up(email="neu@web.exmaple")
        page = self.client.get(reverse(CODE_PAGE))
        self.assertContains(page, "Neuen Code schicken")
        self.assertContains(page, "Andere E-Mail-Adresse")
        cache.clear()
        self.client.post(reverse(CODE_PAGE), {"action": "resend"})
        self.assertEqual(len(mail.outbox), 2)
        cache.clear()
        self.client.post(reverse(CODE_PAGE), {"action": "change", "email": "neu@web.example"})
        self.assertEqual(mail.outbox[-1].to, ["neu@web.example"])
        self.client.post(reverse(CODE_PAGE), {"code": code()})
        user = User.objects.get(username="neu")
        self.assertEqual(self.signed_in(), str(user.pk))
        self.assertEqual(user.email, "neu@web.example")

    def test_other_sign_in_forms_refuse_unconfirmed_accounts(self):
        self.sign_up()
        self.assertIsNone(authenticate(None, username="neu", password=PASSWORD))
        EmailAddress.objects.update(verified=True)
        self.assertIsNotNone(authenticate(None, username="neu", password=PASSWORD))

    def test_older_accounts_are_not_asked(self):
        User.objects.create_user("anna", email="anna@firma.de", password=PASSWORD)  # by the admin
        User.objects.create_user("ohne", password=PASSWORD)  # no address at all
        ben = User.objects.create_user("ben", email="ben@firma.de", password=PASSWORD)  # by invitation
        EmailAddress.objects.create(user=ben, email="ben@firma.de", primary=True, verified=False)
        self.client.force_login(ben)
        self.client.logout()
        for login in ("anna", "anna@firma.de", "ohne", "ben", "ben@firma.de"):
            with self.subTest(login=login):
                self.client.post(reverse("account_login"), {"login": login, "password": PASSWORD})
                self.assertIsNotNone(self.signed_in())
                self.client.logout()
        self.assertEqual(mail.outbox, [])

    def test_taken_address_gets_a_mail_but_no_second_account(self):
        User.objects.create_user("anna", email="anna@firma.de")
        response = self.sign_up(email="Anna@firma.de")
        self.assertRedirects(response, reverse(CODE_PAGE))  # does not tell that the account exists
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(mail.outbox[-1].to, ["anna@firma.de"])
        self.assertIn(reverse("account_reset_password"), mail.outbox[-1].body)

    def test_google_takes_over_an_unconfirmed_sign_up(self):
        self.sign_up(email="opfer@gmail.com", username="fremd")
        _, request = google("opfer@gmail.com")
        user = User.objects.get(email="opfer@gmail.com")
        self.assertEqual(signed_in(request), str(user.pk))
        self.assertFalse(user.check_password(PASSWORD))  # whoever signed up is locked out
        self.assertTrue(EmailAddress.objects.get(user=user).verified)

    def test_bots_and_rate_limit(self):
        self.sign_up(homepage_url="http://spam.example")
        self.assertEqual((User.objects.count(), len(mail.outbox)), (0, 0))
        for n in range(4):
            self.sign_up(email=f"n{n}@web.example", username=f"n{n}")
        self.assertEqual(self.sign_up(email="x@web.example", username="x").status_code, 429)
