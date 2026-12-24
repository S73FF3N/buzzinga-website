from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from organizations.models import Membership, Organization


class OrgSwitcherTests(TestCase):
    """The navbar offers the organisation switcher only to people in more than one."""

    @classmethod
    def setUpTestData(cls):
        noxt = Organization.objects.get(slug="noxt")
        family = Organization.objects.create(name="Familie", slug="familie")
        cls.both = User.objects.create_user("steffen", password="pw")
        cls.one = User.objects.create_user("ben", password="pw")
        Membership.objects.create(user=cls.both, organization=noxt)
        Membership.objects.create(user=cls.both, organization=family)
        Membership.objects.create(user=cls.one, organization=family)

    def test_switcher(self):
        self.client.force_login(self.both)
        response = self.client.get(reverse("home"))
        self.assertContains(response, 'id="org-switcher"')
        self.assertContains(response, "Familie")
        self.client.force_login(self.one)
        self.assertNotContains(self.client.get(reverse("home")), 'id="org-switcher"')
