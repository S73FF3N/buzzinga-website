"""Links that limit a person, and the organisations they found, to one app."""

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from accounts.app_limit import limit_of
from accounts.models import AppLimit, AppLink
from accounts.test_signup import CODE_PAGE, PASSWORD, code
from organizations.access import enabled_apps
from organizations.models import BUZZINGA, KICKER, Membership, Organization


class AppLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.kicker = AppLink.objects.create(app=KICKER)
        self.buzzinga = AppLink.objects.create(app=BUZZINGA)

    def open(self, link):
        return self.client.get(link.get_absolute_url())

    def found(self, name="Kegelclub"):
        self.client.post(reverse("organization-new"), {"name": name, "apps": [BUZZINGA, KICKER]})
        return Organization.objects.get(name=name)

    def test_sign_up_through_a_link(self):
        self.assertRedirects(self.open(self.kicker), "/")
        self.assertNotContains(self.client.get("/"), "Buzzinga")
        self.client.post(reverse("account_signup"), {
            "email": "neu@web.example", "username": "neu", "password1": PASSWORD, "password2": PASSWORD})
        user = User.objects.get(username="neu")
        self.assertEqual(limit_of(user), KICKER)  # even if the code is entered in another browser
        self.client.post(reverse(CODE_PAGE), {"code": code()})
        self.assertNotContains(self.client.get("/"), "Buzzinga")
        self.assertRedirects(self.client.get("/buzzinga/spiele/"), "/")
        self.assertEqual(enabled_apps(self.found()), {KICKER})
        self.client.logout()
        self.client.force_login(user)  # the limit stays without the link
        self.assertEqual(enabled_apps(self.found("Zweiter")), {KICKER})

    def test_buzzinga_only(self):
        self.open(self.buzzinga)
        self.client.force_login(User.objects.create_user("anna"))
        self.assertContains(self.client.get("/"), 'id="app-buzzinga"')
        self.assertEqual(self.client.get("/buzzinga/").status_code, 200)
        self.assertRedirects(self.client.get("/kicker/"), "/")
        self.assertEqual(enabled_apps(self.found()), {BUZZINGA})

    def test_first_link_counts(self):
        anna = User.objects.create_user("anna")
        self.client.force_login(anna)
        self.open(self.buzzinga)
        self.open(self.kicker)
        self.assertEqual(limit_of(anna), BUZZINGA)

    def test_members_and_site_admins_are_not_limited(self):
        member = User.objects.create_user("ben")
        Membership.objects.create(user=member, organization=Organization.objects.get(slug="noxt"))
        for user in (member, User.objects.create_superuser("chef")):
            self.client.force_login(user)
            self.open(self.kicker)
            self.assertContains(self.client.get("/"), 'id="app-buzzinga"')
        self.assertFalse(AppLimit.objects.exists())

    def test_wrong_or_inactive_link(self):
        AppLink.objects.filter(pk=self.kicker.pk).update(active=False)
        self.assertEqual(self.open(self.kicker).status_code, 404)
        self.assertEqual(self.client.get(reverse("app-link", args=["kicker"])).status_code, 404)
        self.assertContains(self.client.get("/"), 'id="app-buzzinga"')

    def test_admin(self):
        self.client.force_login(User.objects.create_superuser("chef"))
        self.client.post(reverse("admin:accounts_applink_add"), {"app": KICKER, "note": "Verein", "active": "on"})
        link = AppLink.objects.get(note="Verein")
        for url in (reverse("admin:accounts_applink_changelist"),
                    reverse("admin:accounts_applink_change", args=[link.pk])):
            self.assertContains(self.client.get(url), f"http://testserver/s/{link.code}/")
        self.assertEqual(self.client.get(reverse("admin:accounts_applink_add")).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin:accounts_applimit_add")).status_code, 200)
        self.client.force_login(User.objects.create_user("staff", is_staff=True))
        self.assertEqual(self.client.get(reverse("admin:accounts_applink_changelist")).status_code, 403)
