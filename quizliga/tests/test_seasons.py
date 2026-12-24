import datetime

from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from gameFiles.models import QuizGroupOrganization
from gameFiles.tests.helpers import QuizFixtures
from organizations.models import Organization
from quizliga import gamification as g
from quizliga.models import PlayerBadge, QuizSeason, XPEntry
from quizliga.services import seasons, wallet
from quizliga.services.recompute import recompute_all

JAN = datetime.date(2026, 1, 1)


def season(name="Winter", start=JAN, end=datetime.date(2026, 1, 31), group=None, min_quizzes=2, org=None):
    """A season in ``org`` (noxt! by default); a group not assigned yet joins that organisation."""
    org = org or Organization.objects.get(slug="noxt")
    if group is not None:
        QuizGroupOrganization.objects.get_or_create(group=group, defaults={"organization": org})
    s = QuizSeason(name=name, organization=org, start=start, end=end, quiz_group=group, min_quizzes=min_quizzes)
    s.full_clean()
    s.save()
    return s


class SeasonModelTests(QuizFixtures, TestCase):
    def test_overlaps(self):
        other = Group.objects.create(name="Familie")
        season("A", group=self.group)
        season("B", group=other)  # another competition: fine
        with self.assertRaises(ValidationError):
            season("C", start=datetime.date(2026, 1, 20), end=datetime.date(2026, 2, 10), group=self.group)
        with self.assertRaises(ValidationError):
            season("D")  # for all competitions: clashes with both
        with self.assertRaises(ValidationError):
            season("E", start=datetime.date(2026, 3, 2), end=datetime.date(2026, 3, 1))
        season("F", start=datetime.date(2026, 2, 1), end=datetime.date(2026, 2, 28))


@override_settings(QUIZ_RATING_START="2026-01-01")
class SeasonRankingTests(QuizFixtures, TestCase):
    def test_standings_start_at_1000_and_place_from_min_quizzes(self):
        s = season(min_quizzes=2)
        self.quiz([(9, ["anna"]), (5, ["ben"])], day=1)
        self.quiz([(9, ["anna"]), (5, ["carla"])], day=2)
        self.quiz([(9, ["dirk"]), (5, ["ben"])], day=2)
        outside = self.quiz([(9, ["carla"]), (5, ["anna"])], day=3)
        outside.quiz_date = datetime.date(2026, 2, 5)
        outside.save()
        entries = seasons.standings(s)
        by_name = {e["user"].username: e for e in entries}
        self.assertEqual(by_name["anna"]["quizzes"], 2)
        self.assertEqual(by_name["anna"]["place"], 1)
        self.assertIsNone(by_name["carla"]["place"])  # one quiz in the season
        self.assertEqual([e["place"] for e in entries][:2], [1, 2])

    def test_group_season_ignores_other_competitions(self):
        other = Group.objects.create(name="Familie")
        s = season(group=other)
        self.quiz([(9, ["anna"]), (5, ["ben"])], day=1)
        self.assertEqual(seasons.standings(s), [])

    @override_settings(QUIZ_RATING_START="2026-01-15")
    def test_nothing_before_the_rating_start(self):
        s = season()
        self.quiz([(9, ["anna"]), (5, ["ben"])], day=1)
        self.assertEqual(seasons.standings(s), [])


@override_settings(QUIZ_RATING_START="2026-01-01")
class SeasonEndTests(QuizFixtures, TestCase):
    def setUp(self):
        self.season = season(min_quizzes=2)
        for day in (1, 2, 3):
            self.quiz([(9, ["anna"]), (5, ["ben"]), (2, ["carla"])], day=day)
        self.quiz([(9, ["dirk"]), (5, ["emil"])], day=4)  # dirk: only one quiz

    def test_prizes_badges_and_title(self):
        recompute_all()
        badges = {(b.user.username, b.key) for b in PlayerBadge.objects.filter(key__startswith="season_")}
        self.assertIn(("anna", "season_champion"), badges)
        self.assertIn(("ben", "season_podium"), badges)
        self.assertIn(("carla", "season_regular"), badges)
        self.assertNotIn(("dirk", "season_regular"), badges)
        prize = [p for e in XPEntry.objects.filter(user=self.users["anna"], kind="season") for p in e.coin_breakdown
                 if p["label"].startswith("Platz 1")]
        self.assertEqual(prize[0]["coins"], g.SEASON_PRIZES[1])
        self.assertEqual(seasons.titles_of(self.users["anna"], self.org), ["Quizmeister Winter"])
        self.assertIn("acc_hand:golden_buzzer", wallet.earned(self.users["anna"]))
        self.assertNotIn("acc_hand:golden_buzzer", wallet.earned(self.users["ben"]))

    def test_running_season_awards_nothing_yet(self):
        self.season.end = timezone.localdate() + datetime.timedelta(days=5)
        self.season.save()
        recompute_all()
        self.assertFalse(XPEntry.objects.filter(kind="season").exists())

    def test_ensure_closed_recomputes_once(self):
        seasons.ensure_closed()
        self.season.refresh_from_db()
        self.assertTrue(self.season.closed)
        self.assertTrue(XPEntry.objects.filter(kind="season").exists())

    def test_pages(self):
        self.client.force_login(self.users["anna"])
        response = self.client.get(reverse("quizliga:seasons"))
        self.assertContains(response, "Winter")
        self.assertContains(response, "Meiste Siege")
        self.assertContains(response, 'class="step p1"')
        self.assertContains(self.client.get(reverse("quizliga:profile", args=[self.users["anna"].pk])),
                            "Quizmeister Winter")


@override_settings(QUIZ_RATING_START="2026-01-01")
class LeaderboardSeasonTests(QuizFixtures, TestCase):
    def test_running_season_is_the_default(self):
        today = timezone.localdate()
        s = season("Jetzt", start=today - datetime.timedelta(days=3), end=today + datetime.timedelta(days=3))
        result = self.quiz([(9, ["anna"]), (5, ["ben"])])
        result.quiz_date = today
        result.save()
        recompute_all()
        self.client.force_login(self.users["carla"])
        response = self.client.get(reverse("gameFiles:leaderboard") + "?tab=rating")
        self.assertEqual(response.context["season"], s)
        self.assertContains(response, "noch nicht platziert")
        response = self.client.get(reverse("gameFiles:leaderboard") + "?tab=rating&saison=ewig")
        self.assertIsNone(response.context["season"])
        self.assertContains(response, "Ewige Tabelle")
