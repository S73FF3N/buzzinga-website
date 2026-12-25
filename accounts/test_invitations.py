"""Sign-up through an invitation into an organisation (noxt-orgs, phase 4)."""

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from organizations import access, invitations
from organizations.models import BUZZINGA, Competition, Membership, Organization


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class InvitationSignupTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.noxt = Organization.objects.get(slug="noxt")
        cls.boss = User.objects.create_user("steffen", email="steffen@noxt.de", password="pw")
        Membership.objects.create(user=cls.boss, organization=cls.noxt, role=Membership.ADMIN)
        cls.quiz = Competition.objects.create(organization=cls.noxt, app=BUZZINGA, name="Mittagsquiz")

    def test_signup_only_with_an_invitation(self):
        self.assertNotContains(self.client.get(reverse("account_signup")), 'name="password1"')
        invitation, token = invitations.invite(self.noxt, "neu@example.org", self.boss, [self.quiz])
        page = reverse("organizations:invitation", args=[token])
        self.assertContains(self.client.get(page), reverse("account_signup"))
        self.assertContains(self.client.get(reverse("account_signup")), 'name="password1"')

        response = self.client.post(reverse("account_signup") + f"?next={page}", {
            "email": "neu@example.org", "username": "neu", "password1": "ein-sicheres-Passwort-42",
            "password2": "ein-sicheres-Passwort-42", "next": page})
        self.assertRedirects(response, page, fetch_redirect_response=False)
        user = User.objects.get(username="neu")
        self.assertFalse(access.is_member(user, self.noxt))  # accepting is a separate, explicit step

        self.client.post(page, {"action": "accept"})
        self.assertTrue(access.is_member(user, self.noxt))
        self.assertTrue(access.is_participant(user, self.quiz))
        self.client.logout()
        self.assertNotContains(self.client.get(reverse("account_signup")), 'name="password1"')  # closed again

    def test_admin_invites_from_the_website(self):
        self.client.force_login(self.boss)
        self.assertContains(self.client.get(reverse("organizations:manage")), reverse("organizations:invite"))
        response = self.client.post(reverse("organizations:invite"), {"emails": "neu@example.org"})
        self.assertContains(response, "Mail verschickt")
        self.assertEqual(mail.outbox[0].to, ["neu@example.org"])
        self.assertIn("/organisation/einladung/", mail.outbox[0].body)
