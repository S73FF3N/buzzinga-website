"""The start page at "/" (app selection) and Buzzinga under /buzzinga/ with redirects from the old addresses."""

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from organizations.models import BUZZINGA, Membership, Organization, OrgApp


class StartPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.noxt = Organization.objects.get(slug="noxt")
        cls.family = Organization.objects.create(name="Familie", slug="familie")
        OrgApp.objects.create(organization=cls.family, app=BUZZINGA)
        cls.boss = User.objects.create_user("steffen", password="pw")
        cls.ilka = User.objects.create_user("ilka", password="pw")
        Membership.objects.create(user=cls.boss, organization=cls.noxt, role=Membership.ADMIN)
        Membership.objects.create(user=cls.ilka, organization=cls.family)

    def test_anonymous(self):
        page = self.client.get("/")
        self.assertContains(page, 'id="app-buzzinga"')
        self.assertContains(page, reverse("home"))
        self.assertContains(page, reverse("accounts:login"))
        self.assertNotContains(page, 'id="app-manage"')

    def test_member_and_admin(self):
        self.client.force_login(self.ilka)
        page = self.client.get("/")
        self.assertContains(page, "Willkommen bei Familie")
        self.assertContains(page, "Quizliga deiner Organisation")
        self.assertContains(page, 'id="app-competitions"')
        self.assertNotContains(page, 'id="app-manage"')
        self.client.force_login(self.boss)
        page = self.client.get("/")
        self.assertContains(page, 'id="app-manage"')
        self.assertContains(page, reverse("organizations:manage"))

    def test_buzzinga_lives_under_buzzinga(self):
        self.assertEqual(reverse("home"), "/buzzinga/")
        self.assertEqual(reverse("play:catalog"), "/buzzinga/spielen/")
        self.assertEqual(reverse("quizliga:overview"), "/buzzinga/quizliga/")
        self.assertEqual(reverse("quizliga:leaderboard"), "/buzzinga/quizliga/rangliste/")
        self.assertEqual(reverse("create:my-quizzes"), "/buzzinga/erstellen/")
        self.assertEqual(reverse("offline:home"), "/buzzinga/offline/")
        # The Windows game knows these addresses: they stay.
        self.assertEqual(reverse("gameFiles:quiz_results_api"), "/buzzinga/spiele/api/quiz-results/")
        page = self.client.get(reverse("home"))
        self.assertContains(page, 'id="all-apps"')  # back to the app selection

    def test_old_addresses_redirect(self):
        response = self.client.get("/gameFiles/leaderboard/?tab=rating")
        self.assertEqual(response.status_code, 308)
        self.assertEqual(response["Location"], "/buzzinga/spiele/leaderboard/?tab=rating")
        response = self.client.get(response["Location"])  # and on into the Quizliga
        self.assertEqual(response.status_code, 308)
        self.assertEqual(response["Location"], "/buzzinga/quizliga/rangliste/?tab=rating")
        self.assertEqual(self.client.get("/gameFiles/")["Location"], "/buzzinga/spiele/")
        self.assertEqual(self.client.get("/quizliga/quizze/")["Location"], "/buzzinga/quizliga/quizze/")
        self.assertEqual(self.client.get("/buzzinga/quizliga/quizze/")["Location"], "/buzzinga/quizliga/ergebnisse/")
        self.assertEqual(self.client.post("/gameFiles/api/quiz-results/").status_code, 308)

    def test_login_leads_to_the_start_page(self):
        response = self.client.post(reverse("account_login"), {"login": "ilka", "password": "pw"})
        self.assertRedirects(response, "/", fetch_redirect_response=False)

    def test_neutral_layout_without_buzzinga(self):
        """Start page and organisation pages use the neutral layout, not Buzzinga's navigation."""
        self.client.force_login(self.boss)
        for url in ["/", reverse("organizations:home"), reverse("organizations:manage"),
                    reverse("organizations:invite"), reverse("organizations:audit")]:
            page = self.client.get(url).content.decode()
            self.assertIn('class="org-header"', page, url)
            self.assertNotIn("buzzing-logo.png", page, url)
            self.assertNotIn('id="area-nav"', page, url)
            self.assertIn(reverse("account_logout"), page, url)  # sign-out found without a setting
            self.assertIn(reverse("privacy"), page, url)
        page = self.client.get(reverse("home")).content.decode()
        self.assertIn("buzzing-logo.png", page)  # Buzzinga keeps its own layout
