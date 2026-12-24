import datetime

from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from gameFiles.models import GameType, Question
from gameFiles.tests.helpers import QuizFixtures
from quizliga import gamification as g
from quizliga.models import Crown, PlayerBadge, QuizReview, XPEntry
from quizliga.services.progress import xp_totals
from quizliga.services.recompute import recompute_all


class LevelTests(SimpleTestCase):
    def test_levels(self):
        self.assertEqual(g.level_for_xp(0), 1)
        self.assertEqual(g.level_for_xp(g.xp_for_level(5)), 5)
        self.assertEqual(g.level_for_xp(g.xp_for_level(5) - 1), 4)
        self.assertEqual(g.title_for_level(1), "Ratefuchs")
        self.assertEqual(g.title_for_level(50), "Quizgott")
        info = g.level_info(g.xp_for_level(3) + 10)
        self.assertEqual((info["level"], info["into_level"]), (3, 10))

    def test_skill_tiers(self):
        self.assertEqual(g.skill_info(9)["tier_name"], "–")
        self.assertEqual(g.skill_info(40)["tier_name"], "Silber")
        self.assertEqual(g.skill_info(250)["progress"], 100)

    def test_catalog_keys_are_unique(self):
        badges = g.all_badges([GameType(pk=1, name_de="Bilder")])
        self.assertEqual(len({b.key for b in badges}), len(badges))


@override_settings(QUIZ_RATING_START="2026-01-01")
class ProgressTests(QuizFixtures, TestCase):
    def badges(self, name):
        user = self.admin if name == "admin" else self.users[name]
        return {b.key: b.count for b in PlayerBadge.objects.filter(user=user)}

    def labels(self, name, result):
        return [part["label"] for e in XPEntry.objects.filter(user=self.users[name], result=result)
                for part in e.breakdown]

    def test_xp_for_playing_and_placing(self):
        result = self.quiz([(9, ["anna", "ben"]), (5, ["carla"]), (1, ["dirk"])])
        recompute_all()
        self.assertEqual([l for l in self.labels("anna", result) if not l.startswith("Badge")], ["Quiz gespielt", "Sieg"])
        self.assertEqual([l for l in self.labels("carla", result) if not l.startswith("Badge")], ["Quiz gespielt", "Platz 2"])
        self.assertIn("quizzes_1", self.badges("dirk"))
        self.assertIn("wins_1", self.badges("anna"))
        self.assertIn("new_partner", self.badges("anna"))
        self.assertNotIn("new_partner", self.badges("carla"))
        expected = g.XP_QUIZ + g.XP_WIN + sum(g.RARITY_XP[b.rarity] for b in g.STATIC_BADGES
                                              if b.key in self.badges("anna"))
        self.assertEqual(xp_totals(self.org)[self.users["anna"].pk], expected)

    def test_nothing_before_the_start(self):
        result = self.quiz([(9, ["anna"]), (5, ["ben"])])
        result.quiz_date = datetime.date(2025, 12, 31)
        result.save()
        recompute_all()
        self.assertFalse(XPEntry.objects.filter(result__isnull=False).exists())
        self.assertEqual(self.badges("anna"), {})

    def test_hosting_needs_someone_to_vouch(self):
        unvouched = self.quiz([(9, ["anna"]), (5, ["ben"])], created_by=self.qm, day=1)
        entered_by_player = self.quiz([(9, ["anna"]), (5, ["ben"])], created_by=self.users["anna"], day=2)
        reviewed = self.quiz([(9, ["anna"]), (5, ["ben"])], created_by=self.qm, day=3)
        QuizReview.objects.create(result=reviewed, user=self.users["ben"], stars=4)
        recompute_all()
        hosted = set(XPEntry.objects.filter(user=self.qm, kind="host").values_list("result_id", flat=True))
        self.assertEqual(hosted, {entered_by_player.pk, reviewed.pk})
        self.assertNotIn(unvouched.pk, hosted)
        self.assertIn("host_1", self.badges("quizmaster"))

    def test_repeatable_badge_counts_but_pays_once(self):
        for day in (1, 2):
            self.quiz([(9, ["anna"]), (0, ["ben"])], day=day)
        recompute_all()
        self.assertEqual(self.badges("ben")["red_lantern"], 2)
        badge_xp = [p for e in XPEntry.objects.filter(user=self.users["ben"]) for p in e.breakdown
                    if p["label"] == "Badge: Rote Laterne"]
        self.assertEqual(len(badge_xp), 1)

    def test_counter_badges_and_streaks(self):
        GameType.objects.exclude(pk=self.game_type.pk).update(available=False)
        for day in range(1, 6):
            self.quiz([(9, ["anna"]), (5, ["ben"])], day=day)
        recompute_all()
        anna = self.badges("anna")
        self.assertEqual(anna["hattrick"], 1)
        self.assertIn("win_streak_5", anna)
        self.assertIn("regulars_5", anna)
        self.assertIn("regulars_5", self.badges("quizmaster"))  # hosting counts as being there
        self.assertIn(g.game_type_badge_key(self.game_type.pk), anna)  # 5 wins in the game type
        self.assertIn("allrounder", anna)  # the only available game type

    def test_lone_wolf_and_giant_killer(self):
        for day in (1, 2, 3):  # anna loses three times: the underdog afterwards
            self.quiz([(9, ["ben", "carla", "dirk"]), (5, ["anna"])], day=day)
        result = self.quiz([(11, ["anna"]), (5, ["ben", "carla", "dirk"])], day=4)
        recompute_all()
        self.assertIn("lone_wolf", self.badges("anna"))
        self.assertIn("giant_killer", self.badges("anna"))
        self.assertIn("landslide", self.badges("anna"))
        self.assertNotIn("rating_1300", self.badges("anna"))  # rating badges only from the 5th rated quiz
        self.assertEqual(result.rating_snapshots.count(), 4)
        self.assertLess(result.rating_snapshots.get(user=self.users["anna"]).win_chance, 0.25)

    def test_crown_moves_to_whoever_has_more_wins(self):
        for day in (1, 2, 3):
            self.quiz([(9, ["anna"]), (5, ["ben"])], day=day)
        recompute_all()
        self.assertEqual(Crown.objects.get().user, self.users["anna"])
        for day in (4, 5, 6, 7):
            self.quiz([(9, ["ben"]), (5, ["anna"])], day=day)
        recompute_all()
        crown = Crown.objects.get()
        self.assertEqual((crown.user, crown.wins, crown.since), (self.users["ben"], 4, datetime.date(2026, 1, 7)))
        self.assertEqual(self.badges("anna")["crown"], 1)
        self.assertEqual(self.badges("ben")["crown"], 1)

    def test_star_badges_for_the_quizmaster(self):
        players = ["anna", "ben", "carla", "dirk"]
        for day in range(1, 6):
            result = self.quiz([(9, players[:2]), (5, players[2:])], day=day)
            for name in players:
                QuizReview.objects.create(result=result, user=self.users[name], stars=5)
        recompute_all()
        master = self.badges("quizmaster")
        self.assertEqual(master["star_shower"], 5)
        self.assertIn("crowd_favourite", master)
        self.assertEqual(QuizReview.objects.filter(user=self.users["anna"]).count(), 5)  # critic_10 needs 10

    def test_contributions(self):
        for i in range(25):
            Question.objects.create(category=self.category, solution=f"L{i}", difficulty=3, quiz_question="?",
                                    option1="a", option2="b", option3="c", created_by=self.users["emil"],
                                    private_new=False)
        Question.objects.create(category=self.category, solution="privat", difficulty=3, quiz_question="?",
                                option1="a", option2="b", option3="c", created_by=self.users["fritz"])
        recompute_all()
        self.assertIn("collector_25", self.badges("emil"))
        self.assertIn("founder", self.badges("admin"))  # the fixture category is public
        self.assertEqual(self.badges("fritz"), {})

    def test_category_played_five_times(self):
        for day in range(1, 6):
            self.quiz([(9, ["anna"]), (5, ["ben"])], day=day)
        recompute_all()
        self.assertIn("played_5", self.badges("admin"))

    def test_review_signal_recomputes(self):
        result = self.quiz([(9, ["anna"]), (5, ["ben"])])
        connection.run_on_commit.clear()  # tests never commit; a real commit clears executed callbacks
        with self.captureOnCommitCallbacks(execute=True):
            QuizReview.objects.create(result=result, user=self.users["anna"], stars=4)
        self.assertTrue(XPEntry.objects.filter(user=self.users["anna"], kind="review").exists())


@override_settings(QUIZ_RATING_START="2026-01-01")
class PageTests(QuizFixtures, TestCase):
    def setUp(self):
        self.result = self.quiz([(9, ["anna"]), (0, ["ben"])], created_by=self.users["anna"])
        recompute_all()

    def test_profile(self):
        self.client.force_login(self.users["anna"])
        response = self.client.get(reverse("quizliga:profile", args=[self.users["anna"].pk]))
        self.assertContains(response, "Level")
        self.assertContains(response, "Erster Sieg")
        self.assertContains(response, "Bilder")
        self.assertRedirects(self.client.get(reverse("quizliga:me")),
                             reverse("quizliga:profile", args=[self.users["anna"].pk]))

    def test_private_badge_only_for_its_owner(self):
        url = reverse("quizliga:profile", args=[self.users["ben"].pk])
        self.client.force_login(self.users["ben"])
        self.assertContains(self.client.get(url), "Rote Laterne")
        self.client.force_login(self.users["anna"])
        self.assertNotContains(self.client.get(url), "Rote Laterne")
        detail = reverse("gameFiles:quiz-result-detail", args=[self.result.pk])
        self.assertNotContains(self.client.get(detail), "Rote Laterne")

    def test_badge_page_hides_secret_conditions(self):
        self.client.force_login(self.users["anna"])
        response = self.client.get(reverse("quizliga:badges"))
        self.assertContains(response, "Erster Sieg")
        self.assertNotContains(response, "Zwei Quizze an einem Tag moderiert")
        self.assertContains(response, "???")

    def test_result_page_shows_gains_and_celebrates_recent_quizzes(self):
        self.client.force_login(self.users["anna"])
        detail = reverse("gameFiles:quiz-result-detail", args=[self.result.pk])
        response = self.client.get(detail)
        self.assertContains(response, "XP &amp; Badges")
        self.assertFalse(response.context["celebrate"])  # January quiz: too old for confetti
        self.result.quiz_date = datetime.date.today()
        self.result.save()
        recompute_all()
        response = self.client.get(detail)
        self.assertTrue(response.context["celebrate"])
        title = response.content.decode().split("<title>")[1].split("</title>")[0]
        self.assertNotIn("confetti", title)

    def test_leaderboard_shows_levels(self):
        self.client.force_login(self.users["anna"])
        response = self.client.get(reverse("gameFiles:leaderboard") + "?tab=klassisch")
        self.assertContains(response, "Lv ")
