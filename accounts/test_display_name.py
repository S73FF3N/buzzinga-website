"""Everyone signed in can choose the name shown in Bestenlisten and the Quizliga (account page)."""

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from quizliga import names


class DisplayNameTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.anna = User.objects.create_user("anna", password="pw")  # no organisation, no Quizliga
        cls.ben = User.objects.create_user("ben", password="pw")

    def test_set_on_the_account_page(self):
        self.client.force_login(self.anna)
        page = self.client.get(reverse("accounts:profile", args=["10"]))
        self.assertContains(page, 'id="display-name-form"')
        response = self.client.post(reverse("accounts:display-name"), {"name": "Ratefuchs"})
        self.assertRedirects(response, reverse("accounts:profile", args=["10"]), fetch_redirect_response=False)
        self.assertEqual(names.name_of(self.anna), "Ratefuchs")
        self.assertContains(self.client.get(reverse("accounts:profile", args=["10"])), 'value="Ratefuchs"')

    def test_rules_of_the_quizliga_apply(self):
        self.client.force_login(self.anna)
        page = self.client.post(reverse("accounts:display-name"), {"name": "BEN"}, follow=True)
        self.assertContains(page, "gibt es schon")
        self.assertEqual(names.name_of(self.anna), "anna")
        self.client.post(reverse("accounts:display-name"), {"name": "Ratefuchs"})
        self.client.post(reverse("accounts:display-name"), {"name": ""})
        self.assertEqual(names.name_of(self.anna), "anna")  # empty: the username again

    def test_back_to_a_safe_page_only(self):
        self.client.force_login(self.anna)
        response = self.client.post(reverse("accounts:display-name"), {"name": "Ratefuchs", "next": "/buzzinga/spielen/"})
        self.assertEqual(response["Location"], "/buzzinga/spielen/")
        response = self.client.post(reverse("accounts:display-name"), {"name": "Ratefuchs", "next": "https://example.com/"})
        self.assertEqual(response["Location"], reverse("accounts:profile", args=["10"]))

    def test_only_when_signed_in(self):
        response = self.client.post(reverse("accounts:display-name"), {"name": "Gast"})
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])
