from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse


class PrivacyPageTests(TestCase):
    url = reverse("privacy")

    @override_settings(SITE_OPERATOR={"name": "Erika Muster", "address": "Musterweg 1\n12345 Musterstadt",
                                      "email": "kontakt@example.org"})
    def test_operator_from_settings(self):
        page = self.client.get(self.url)
        self.assertContains(page, "Datenschutzerklärung")
        self.assertContains(page, "Erika Muster<br>")
        self.assertContains(page, "12345 Musterstadt<br>")
        self.assertContains(page, "mailto:kontakt@example.org")
        self.assertContains(page, "Anmeldung mit Google")

    def test_missing_operator_hint_only_for_staff(self):
        self.assertNotContains(self.client.get(self.url), "SITE_OPERATOR")
        self.client.force_login(User.objects.create_user("admin", is_staff=True))
        self.assertContains(self.client.get(self.url), "SITE_OPERATOR")

    def test_linked_from_footer_and_login(self):
        self.assertContains(self.client.get(reverse("home")), f'href="{self.url}"')
        self.assertContains(self.client.get(reverse("account_login")), f'href="{self.url}"')

    def test_videos_use_the_privacy_enhanced_mode(self):
        page = self.client.get(reverse("home")).content.decode()
        self.assertNotIn("www.youtube.com/embed", page)
