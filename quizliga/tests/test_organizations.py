"""Two organisations side by side: nothing of one may show up in the other.

noxt! (from the fixtures: anna, ben, carla, dirk, emil, fritz, quizmaster, admin) and a family with
ilka, gregor and steffen; steffen also belongs to noxt!.
"""

import datetime
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from gameFiles.models import QuizGameResult, QuizTeam
from gameFiles.tests.helpers import QuizFixtures
from organizations.current import SESSION_KEY
from organizations.access import set_participants
from organizations.models import BUZZINGA, Competition, Membership, Organization, OrgApp
from quizliga.models import PlayerBadge, RatingSnapshot, SparkTransaction, XPEntry
from quizliga.services import profile, rating, wallet
from quizliga.services.recompute import recompute_all


class OrgFixtures(QuizFixtures):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.family = Organization.objects.create(name="Familie", slug="familie")
        OrgApp.objects.create(organization=cls.family, app=BUZZINGA)
        cls.family_group = Competition.objects.create(organization=cls.family, app=BUZZINGA, name="Familienquiz")
        for name in ["ilka", "gregor", "steffen"]:
            user = User.objects.create_user(name, password="pw")
            Membership.objects.create(user=user, organization=cls.family)
            cls.users[name] = user
        Membership.objects.create(user=cls.users["steffen"], organization=cls.org)
        set_participants(cls.family_group, [cls.users[n] for n in ["ilka", "gregor", "steffen"]])

    def family_quiz(self, teams, day=1, quizmaster="gregor"):
        result = QuizGameResult.objects.create(
            game_type=self.game_type, category_ref=self.category, category=self.category.name_de,
            quiz_date=datetime.date(2026, 1, day), competition=self.family_group,
            quizmaster=self.users[quizmaster], status=QuizGameResult.CONFIRMED,
        )
        for slot, (points, names) in enumerate(teams, start=1):
            team = QuizTeam.objects.create(result=result, slot=slot, points=points)
            team.members.set([self.users[n] for n in names])
        return result

    def login(self, name, org=None):
        self.client.force_login(self.users[name])
        if org is not None:
            session = self.client.session
            session[SESSION_KEY] = org.slug
            session.save()


@override_settings(QUIZ_RATING_START="2026-01-01")
class DerivedDataTests(OrgFixtures, TestCase):
    def setUp(self):
        self.noxt_result = self.quiz([(9, ["anna", "steffen"]), (4, ["ben"])], day=1)
        self.family_result = self.family_quiz([(9, ["ilka"]), (4, ["steffen"])], day=2)
        recompute_all()

    def test_ratings_per_organisation(self):
        noxt = {e["user"].username for e in rating.standings(self.org)}
        family = {e["user"].username for e in rating.standings(self.family)}
        self.assertEqual(noxt, {"anna", "ben", "steffen"})
        self.assertEqual(family, {"ilka", "steffen"})
        # Steffen starts at 1000 in the family although he already played in noxt!.
        snap = RatingSnapshot.objects.get(user=self.users["steffen"], organization=self.family)
        self.assertEqual(snap.rating_before, rating.DEFAULT_RATING)
        self.assertLess(rating.current_rating(self.users["steffen"], self.family), rating.DEFAULT_RATING + 1)
        self.assertGreater(rating.current_rating(self.users["steffen"], self.org), rating.DEFAULT_RATING)

    def test_xp_badges_and_coins_per_organisation(self):
        steffen = self.users["steffen"]
        self.assertTrue(PlayerBadge.objects.filter(user=steffen, organization=self.org, key="wins_1").exists())
        self.assertFalse(PlayerBadge.objects.filter(user=steffen, organization=self.family, key="wins_1").exists())
        self.assertTrue(PlayerBadge.objects.filter(user=steffen, organization=self.family, key="quizzes_1").exists())
        self.assertFalse(XPEntry.objects.filter(user=self.users["ilka"], organization=self.org).exists())
        self.assertNotEqual(wallet.balance(steffen, self.org), wallet.balance(steffen, self.family))
        SparkTransaction.objects.create(user=steffen, organization=self.family, amount=-5, kind="correction",
                                        reason="Test")
        before = wallet.balance(steffen, self.org)
        recompute_all()
        self.assertEqual(wallet.balance(steffen, self.org), before)

    def test_kicker_badges_only_with_kicker(self):
        from django.apps import apps

        with mock.patch.object(apps, "is_installed", lambda name: True):  # as on the server
            self.assertIn("double_agent", profile.catalog(self.org))  # noxt! has the Kickerliga
            self.assertNotIn("double_agent", profile.catalog(self.family))


@override_settings(QUIZ_RATING_START="2026-01-01")
class PageTests(OrgFixtures, TestCase):
    def setUp(self):
        self.noxt_result = self.quiz([(9, ["anna"]), (4, ["ben"])], day=1)
        self.family_result = self.family_quiz([(9, ["ilka"]), (4, ["steffen"])], day=2)
        recompute_all()

    def test_foreign_objects_are_404(self):
        self.login("ilka")
        self.assertEqual(self.client.get(reverse("quizliga:result", args=[self.noxt_result.pk]))
                         .status_code, 404)
        self.assertEqual(self.client.get(reverse("quizliga:profile", args=[self.users["anna"].pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("quizliga:result", args=[self.family_result.pk]))
                         .status_code, 200)

    def test_lists_show_only_the_own_organisation(self):
        self.login("ilka")
        for url in [reverse("quizliga:leaderboard") + "?tab=klassisch", reverse("quizliga:leaderboard"),
                    reverse("quizliga:results")]:
            content = self.client.get(url).content.decode()
            self.assertIn("ilka", content, url)
            self.assertNotIn("anna", content, url)
        data = self.client.get(reverse("gameFiles:quiz_results_api")).json()["results"]
        self.assertEqual([r["id"] for r in data], [self.family_result.pk])

    def test_switching_organisation(self):
        self.login("steffen", self.family)
        self.assertContains(self.client.get(reverse("quizliga:leaderboard") + "?tab=klassisch"), "ilka")
        self.login("steffen", self.org)
        response = self.client.get(reverse("quizliga:leaderboard") + "?tab=klassisch")
        self.assertContains(response, "anna")
        self.assertNotContains(response, "ilka")

    def test_user_autocomplete(self):
        self.login("ilka")
        response = self.client.get(reverse("gameFiles:user-autocomplete"))
        names = {row["text"] for row in response.json()["results"]}
        self.assertEqual(names, {"gregor", "ilka", "steffen"})

    def test_result_form_offers_only_the_own_organisation(self):
        self.login("ilka")
        response = self.client.get(reverse("quizliga:result-create"))
        form = response.context["form"]
        self.assertEqual(list(form.fields["competition"].queryset), [self.family_group])
        response = self.client.post(reverse("quizliga:result-create"), {
            "game_type": self.game_type.pk, "category_ref": self.category.pk, "competition": self.group.pk,
            "quiz_date": "2026-01-05", "quizmaster": self.users["anna"].pk,
            "teams-TOTAL_FORMS": "2", "teams-INITIAL_FORMS": "0", "teams-MIN_NUM_FORMS": "0",
            "teams-MAX_NUM_FORMS": "8",
            "teams-0-members": [self.users["ben"].pk], "teams-0-points": "5",
            "teams-1-members": [self.users["ilka"].pk], "teams-1-points": "3",
        })
        self.assertEqual(response.status_code, 200)  # form shown again with errors
        self.assertTrue(response.context["form"].errors)
        self.assertEqual(QuizGameResult.objects.count(), 2)

    def test_no_organisation_or_no_app(self):
        loner = User.objects.create_user("loner", password="pw")
        self.client.force_login(loner)
        response = self.client.get(reverse("quizliga:leaderboard"))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "zu keiner", status_code=403)
        OrgApp.objects.filter(organization=self.family).update(enabled=False)
        self.login("ilka")
        self.assertEqual(self.client.get(reverse("quizliga:results")).status_code, 403)

    def test_anonymous(self):
        response = self.client.get(reverse("quizliga:leaderboard"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get(reverse("gameFiles:quiz_results_api")).status_code, 401)

    def test_menu_entry_only_with_buzzinga(self):
        """The area Quizliga is always in the menu; the own profile and entering results only with Buzzinga."""
        self.login("ilka")
        page = self.client.get(reverse("home"))
        self.assertContains(page, 'id="nav-quizliga"')
        self.assertContains(page, reverse("quizliga:me"))
        self.assertContains(page, reverse("quizliga:result-create"))
        self.assertContains(self.client.get(reverse("quizliga:overview")), 'id="result-create"')
        OrgApp.objects.filter(organization=self.family).update(enabled=False)
        page = self.client.get(reverse("home"))
        self.assertContains(page, 'id="nav-quizliga"')
        self.assertNotContains(page, reverse("quizliga:me"))
        self.assertNotContains(page, reverse("quizliga:result-create"))
        overview = self.client.get(reverse("quizliga:overview"))
        self.assertContains(overview, 'id="quizliga-intro"')
        self.assertContains(overview, "nicht freigeschaltet")

    def test_org_admin_is_referee_only_in_own_organisation(self):
        pending = self.family_quiz([(9, ["ilka"]), (4, ["steffen"])], day=3)
        pending.status = QuizGameResult.PENDING
        pending.save()
        self.client.force_login(self.admin)  # admin of noxt!, not a family member
        self.assertEqual(self.client.post(reverse("quizliga:result-confirm", args=[pending.pk])).status_code,
                         404)  # not even visible
        pending.refresh_from_db()
        self.assertEqual(pending.status, QuizGameResult.PENDING)
        Membership.objects.filter(user=self.users["gregor"], organization=self.family).update(role=Membership.ADMIN)
        pending.quizmaster = self.users["steffen"]
        pending.save()
        self.login("gregor")
        self.client.post(reverse("quizliga:result-confirm", args=[pending.pk]))
        pending.refresh_from_db()
        self.assertEqual(pending.status, QuizGameResult.CONFIRMED)


@override_settings(QUIZ_RATING_START="2026-01-01")
class NoxtPassTests(OrgFixtures, TestCase):
    """The noxt!-Pass reads the Kickerliga of the quiz's own organisation only (needs the kicker app)."""

    def test_kicker_data_of_the_same_organisation(self):
        from django.apps import apps

        if not apps.is_installed("kicker"):
            self.skipTest("Kickerliga not installed")
        from kicker.models import Player
        from kicker.services import matches as kicker_matches
        from kicker.tenancy import org_scope
        from django.utils import timezone

        from quizliga.services import noxt_pass

        OrgApp.objects.create(organization=self.family, app="kicker")
        with org_scope(self.family):
            family_players = [Player.objects.create(name=n) for n in ("Ilka", "Gregor", "Steffen", "Opa")]
        family_players[2].user = self.users["steffen"]
        family_players[2].save()
        a, b, c, d = family_players
        kicker_matches.create_manual_match(blue=[a, b], red=[c, d], score_blue=10, score_red=3,
                                           played_at=timezone.now(), user=self.users["steffen"])
        steffen = {self.users["steffen"].pk}
        self.assertTrue(noxt_pass.kicker_weeks(steffen, self.family))
        self.assertFalse(noxt_pass.kicker_weeks(steffen, self.org))
        self.assertIsNone(noxt_pass.kicker_profile(self.users["steffen"], self.org))
        self.assertIsNotNone(noxt_pass.kicker_profile(self.users["steffen"], self.family))
