"""Extensions (plan section 6, 1-7) as they show in Buzzinga."""

from allauth.account.models import EmailAddress
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from gameFiles.models import QuizGameResult
from gameFiles.tests.helpers import QuizFixtures
from accounts.test_signup import code
from organizations import access, invitations, joining
from organizations.models import AuditEntry, Membership, Organization
from quizliga.models import QuizSeason


@override_settings(QUIZ_RATING_START="2026-01-01")
class LeadTests(QuizFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        joining.set_leads(cls.group, [cls.users["anna"]])

    def test_lead_is_referee(self):
        result = self.quiz([(5, ["ben"]), (3, ["carla"])], status=QuizGameResult.PENDING)
        self.client.force_login(self.users["anna"])
        self.client.post(reverse("gameFiles:quiz-result-confirm", args=[result.pk]))
        result.refresh_from_db()
        self.assertEqual(result.status, QuizGameResult.CONFIRMED)
        self.assertTrue(AuditEntry.objects.filter(action="result.confirmed", actor=self.users["anna"]).exists())

    def test_lead_manages_seasons_of_the_competition(self):
        self.client.force_login(self.users["ben"])
        self.assertEqual(self.client.get(reverse("quizliga:season-admin")).status_code, 404)
        self.client.force_login(self.users["anna"])
        form = self.client.get(reverse("quizliga:season-new")).context["form"]
        self.assertTrue(form.fields["competition"].required)  # no season for all competitions
        self.client.post(reverse("quizliga:season-new"), {"name": "Winter", "competition": self.group.pk,
                                                          "start": "2026-01-01", "end": "2026-01-31",
                                                          "min_quizzes": 3})
        self.assertEqual(QuizSeason.objects.get().competition, self.group)
        self.assertTrue(AuditEntry.objects.filter(action="season.saved").exists())


class BrandingTests(QuizFixtures, TestCase):
    def test_header_and_shirt(self):
        Organization.objects.filter(pk=self.org.pk).update(short_name="noxt!", primary_color="#1d4ed8")
        self.client.force_login(self.users["anna"])
        page = self.client.get(reverse("home"))
        self.assertContains(page, 'class="org-brand"')
        self.assertContains(page, "--org-color: #1d4ed8")
        from avatars import services

        services.save_look(self.users["anna"], {"top": "noxt_shirt"}, "buzzinga")
        from quizliga.avatar import portraits

        org = Organization.objects.get(pk=self.org.pk)
        self.assertIn("#1d4ed8", portraits([self.users["anna"]], full=True, org=org)[self.users["anna"].pk]["svg"])

    def test_member_link(self):
        self.client.force_login(self.users["anna"])
        page = self.client.get(reverse("home"))
        self.assertContains(page, 'id="org-home"')
        self.assertNotContains(page, 'id="org-manage"')


class JoiningTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.noxt = Organization.objects.get(slug="noxt")
        cls.boss = User.objects.create_user("steffen", password="pw")
        Membership.objects.create(user=cls.boss, organization=cls.noxt, role=Membership.ADMIN)

    def test_sign_up_through_a_share_link(self):
        link = invitations.create_link(self.noxt, self.boss, max_uses=5)
        page = reverse("organizations:join-link", args=[link.token])
        self.client.get(page)
        self.assertContains(self.client.get(reverse("account_signup")), 'name="password1"')
        self.client.post(reverse("account_signup") + f"?next={page}", {
            "email": "neu@example.org", "username": "neu", "password1": "ein-sicheres-Passwort-42",
            "password2": "ein-sicheres-Passwort-42", "next": page})
        self.client.post(reverse("account_email_verification_sent"), {"code": code()})
        self.client.post(page)
        self.assertTrue(access.is_member(User.objects.get(username="neu"), self.noxt))

    def test_domain_join_with_a_confirmed_address(self):
        Organization.objects.filter(pk=self.noxt.pk).update(join_domains="noxt.de",
                                                            domain_join=Organization.DOMAIN_AUTO)
        lena = User.objects.create_user("lena", email="lena@noxt.de", password="geheim-123")
        EmailAddress.objects.create(user=lena, email="lena@noxt.de", verified=False, primary=True)
        self.client.post(reverse("account_login"), {"login": "lena", "password": "geheim-123"})
        self.assertFalse(access.is_member(lena, self.noxt))  # unconfirmed: no
        EmailAddress.objects.filter(user=lena).update(verified=True)  # e.g. Google
        self.client.logout()
        self.client.post(reverse("account_login"), {"login": "lena", "password": "geheim-123"})
        self.assertTrue(access.is_member(lena, self.noxt))
