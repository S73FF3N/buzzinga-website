from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class LogoutTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("anna", password="geheim")
        self.client.force_login(self.user)

    def test_navbar_logs_out_with_a_form(self):
        page = self.client.get(reverse("start")).content.decode()
        self.assertIn(f'<form method="post" action="{reverse("accounts:logout")}"', page)
        self.assertNotIn(f'href="{reverse("accounts:logout")}"', page)

    def test_logout_returns_home(self):
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("start"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)
