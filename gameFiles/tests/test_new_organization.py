"""Anyone signed in may found an organisation and becomes its admin."""

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from organizations.access import can_manage, enabled_apps
from organizations.current import SESSION_KEY
from organizations.models import BUZZINGA, AuditEntry, Membership, Organization

NEW = "organization-new"


class NewOrganizationTests(TestCase):
    def setUp(self):
        self.anna = User.objects.create_user("anna", password="pw")
        self.client.force_login(self.anna)

    def create(self, name="Käse & Söhne", **data):
        return self.client.post(reverse(NEW), {"name": name, **data})

    def test_creator_becomes_admin(self):
        for page in ("start", "organizations:home", "quizliga:me"):
            self.assertContains(self.client.get(reverse(page)), reverse(NEW),
                                status_code=200 if page == "start" else 403)
        self.assertNotContains(self.client.get(reverse(NEW)), 'name="apps"')
        self.assertRedirects(self.create(apps=[BUZZINGA]), reverse("organizations:manage"))
        org = Organization.objects.get(name="Käse & Söhne")
        self.assertEqual(org.slug, "kaese-soehne")
        self.assertEqual(Membership.objects.get(user=self.anna, organization=org).role, Membership.ADMIN)
        self.assertEqual(enabled_apps(org), set())  # only the site admin switches apps on
        self.assertTrue(AuditEntry.objects.filter(organization=org, actor=self.anna).exists())
        self.assertContains(self.client.get(reverse("start")), reverse(NEW))  # a further one

    def test_member_elsewhere_is_admin_only_of_the_new_one(self):
        noxt = Organization.objects.get(slug="noxt")
        Membership.objects.create(user=self.anna, organization=noxt)
        self.create("Kegelclub")
        club = Organization.objects.get(name="Kegelclub")
        self.assertEqual(self.client.session[SESSION_KEY], club.slug)  # works in it right away
        self.assertTrue(can_manage(self.anna, club))
        self.assertFalse(can_manage(self.anna, noxt))

    def test_checks(self):
        self.create("Kegelclub")
        self.assertContains(self.create(" kegelclub "), "gibt es schon")
        self.create("Kegel-Club!")
        self.create("Kegel Club")
        self.create("🎲🎲")
        self.assertEqual(set(Organization.objects.exclude(slug="noxt").values_list("slug", flat=True)),
                         {"kegelclub", "kegel-club", "kegel-club-2", "organisation"})

    @override_settings(ORGANIZATIONS_PER_PERSON=1)
    def test_limit(self):
        self.create("Eins")
        self.assertEqual(self.create("Zwei").status_code, 403)
        self.assertNotContains(self.client.get(reverse("start")), reverse(NEW))
        self.assertFalse(Organization.objects.filter(name="Zwei").exists())

    def test_site_admin_chooses_apps_and_sees_who_waits(self):
        self.create("Wartet")
        self.assertNotContains(self.client.get(reverse("start")), 'id="without-apps"')
        self.client.force_login(User.objects.create_superuser("chef"))
        self.assertContains(self.client.get(reverse(NEW)), 'name="apps"')
        self.create("Fertig", apps=[BUZZINGA])
        self.assertEqual(enabled_apps(Organization.objects.get(name="Fertig")), {BUZZINGA})
        page = self.client.get(reverse("start"))
        self.assertEqual([o.name for o in page.context["without_apps"]], ["Wartet"])

    def test_sign_in_required(self):
        self.client.logout()
        self.assertEqual(self.create().status_code, 302)
        self.assertFalse(Organization.objects.exclude(slug="noxt").exists())
        self.assertNotContains(self.client.get(reverse("start")), reverse(NEW))
