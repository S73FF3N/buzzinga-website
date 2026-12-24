import datetime
from unittest import mock

from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from gameFiles.models import QuizGameResult
from gameFiles.tests.helpers import QuizFixtures
from quizliga.models import RatingSnapshot
from quizliga.services import rating


class FormulaTests(SimpleTestCase):
    def test_ranks_share_places(self):
        self.assertEqual(rating.ranks([5, 8, 5]), [2, 1, 2])

    def test_margin_factor(self):
        self.assertAlmostEqual(rating.margin_factor([10, 9]), 0.8)
        self.assertAlmostEqual(rating.margin_factor([10, 5]), 1.0)
        self.assertAlmostEqual(rating.margin_factor([10, 0]), 1.25)
        self.assertAlmostEqual(rating.margin_factor([0, -3]), 1.25)

    def test_new_player_is_1000(self):
        self.assertEqual(rating.DEFAULT_RATING, 1000)

    def test_level_quiz_is_not_rated(self):
        ratings = {}
        self.assertIsNone(rating.rate_quiz(ratings, [(5, [1]), (5, [2])]))
        self.assertEqual(ratings, {})

    def test_team_size_does_not_matter(self):
        ratings = {}
        chances, _ = rating.rate_quiz(ratings, [(9, [1]), (5, [2, 3, 4])])
        self.assertAlmostEqual(chances[0], 0.5)
        self.assertEqual(rating.team_rating([(20, 3), (30, 5)]), (25, (17 ** 0.5)))

    def test_underdog_gains_more(self):
        history = {}
        for _ in range(3):
            rating.rate_quiz(history, [(9, [2]), (5, [1])])  # player 2 is stronger
        upset, expected = dict(history), dict(history)
        rating.rate_quiz(upset, [(9, [1]), (5, [2])])
        rating.rate_quiz(expected, [(5, [1]), (9, [2])])
        gain_upset = rating.display_rating(*upset[1]) - rating.display_rating(*history[1])
        gain_expected = rating.display_rating(*expected[2]) - rating.display_rating(*history[2])
        self.assertGreater(gain_upset, gain_expected)

    def test_team_mean_moves_by_the_team_change(self):
        ratings = {1: (30.0, 2.0), 2: (20.0, 2.0)}
        rating.rate_quiz(ratings, [(9, [1, 2]), (5, [3])])
        self.assertAlmostEqual(ratings[1][0] - 30.0, ratings[2][0] - 20.0)  # same certainty, same change


@override_settings(QUIZ_RATING_START="2026-01-01")
class RecomputeTests(QuizFixtures, TestCase):
    def snaps(self):
        return {s.user.username: s for s in RatingSnapshot.objects.select_related("user")}

    def test_winners_up_losers_down(self):
        result = self.quiz([(9, ["anna", "ben"]), (4, ["carla", "dirk"])])
        rating.recompute_ratings()
        snaps = self.snaps()
        self.assertEqual(set(snaps), {"anna", "ben", "carla", "dirk"})
        self.assertEqual(snaps["anna"].rating_before, 1000)
        self.assertGreater(snaps["anna"].delta, 0)
        self.assertLess(snaps["carla"].rating, snaps["anna"].rating)
        self.assertAlmostEqual(snaps["anna"].win_chance + snaps["carla"].win_chance, 1.0)
        self.assertEqual(snaps["anna"].result, result)
        self.assertNotIn("quizmaster", snaps)

    def test_skips_unconfirmed_level_and_early_quizzes(self):
        self.quiz([(9, ["anna"]), (4, ["ben"])], status=QuizGameResult.PENDING)
        self.quiz([(5, ["anna"]), (5, ["ben"])], day=2)
        early = self.quiz([(9, ["anna"]), (4, ["ben"])], day=3)
        early.quiz_date = datetime.date(2025, 12, 31)
        early.save()
        self.assertEqual(rating.recompute_ratings(), 0)

    @override_settings(QUIZ_RATING_START=datetime.date(2026, 1, 2))
    def test_start_date_setting(self):
        self.quiz([(9, ["anna"]), (4, ["ben"])], day=1)
        self.quiz([(9, ["anna"]), (4, ["ben"])], day=2)
        self.assertEqual(rating.recompute_ratings(), 2)
        self.assertEqual(RatingSnapshot.objects.get(user__username="anna").played_on, datetime.date(2026, 1, 2))

    def test_history_builds_on_itself(self):
        self.quiz([(9, ["anna"]), (4, ["ben"])], day=1)
        self.quiz([(9, ["anna"]), (4, ["ben"])], day=2)
        rating.recompute_ratings()
        first, second = RatingSnapshot.objects.filter(user__username="anna").order_by("seq")
        self.assertEqual(second.rating_before, first.rating)

    def test_saving_a_result_recomputes_once_after_commit(self):
        with mock.patch("quizliga.services.rating.recompute_ratings") as recompute:
            with self.captureOnCommitCallbacks(execute=True):
                self.quiz([(9, ["anna", "ben"]), (4, ["carla"])])
        recompute.assert_called_once()

    def test_confirming_counts_the_result(self):
        with self.captureOnCommitCallbacks(execute=True):
            result = self.quiz([(9, ["anna"]), (4, ["ben"])], status=QuizGameResult.PENDING,
                               created_by=self.users["anna"])
        self.assertFalse(RatingSnapshot.objects.exists())
        # Tests never commit, so executed callbacks stay listed; a real commit clears them.
        connection.run_on_commit.clear()
        self.client.force_login(self.qm)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("gameFiles:quiz-result-confirm", args=[result.pk]))
        self.assertEqual(RatingSnapshot.objects.filter(result=result).count(), 2)

    def test_standings_put_provisional_players_last(self):
        for day in range(1, rating.PROVISIONAL_QUIZZES + 1):
            self.quiz([(9, ["anna"]), (4, ["ben"])], day=day)
        self.quiz([(9, ["carla"]), (4, ["dirk"])], day=10)
        rating.recompute_ratings()
        entries = rating.standings(self.org)
        self.assertEqual([e["user"].username for e in entries][:2], ["anna", "ben"])
        self.assertTrue(entries[-1]["provisional"])
        self.assertFalse(entries[0]["provisional"])

    def test_leaderboard_rating_tab(self):
        self.quiz([(9, ["anna"]), (4, ["ben"])])
        rating.recompute_ratings()
        self.client.force_login(self.users["carla"])
        response = self.client.get(reverse("gameFiles:leaderboard"))
        self.assertEqual(response.context["tab"], "rating")
        self.assertContains(response, "vorläufig")
        response = self.client.get(reverse("gameFiles:leaderboard") + "?tab=klassisch")
        self.assertEqual(response.context["tab"], "klassisch")

    def test_detail_page_shows_rating_change(self):
        result = self.quiz([(9, ["anna"]), (4, ["ben"])])
        rating.recompute_ratings()
        self.client.force_login(self.users["anna"])
        response = self.client.get(reverse("gameFiles:quiz-result-detail", args=[result.pk]))
        self.assertContains(response, "Siegchance")
        self.assertContains(response, "So funktioniert das Rating")

    def test_help_page(self):
        response = self.client.get(reverse("quizliga:rating-help"))
        self.assertContains(response, "01.01.2026")


class NoRatingBeforeStartTests(QuizFixtures, TestCase):
    def test_default_start_excludes_old_quizzes(self):
        result = self.quiz([(9, ["anna"]), (4, ["ben"])])  # 2026, before the default start
        self.assertEqual(rating.recompute_ratings(), 0)
        self.client.force_login(self.users["anna"])
        response = self.client.get(reverse("gameFiles:quiz-result-detail", args=[result.pk]))
        self.assertContains(response, "zählt nicht fürs Rating")
        self.assertEqual(self.client.get(reverse("gameFiles:leaderboard")).context["tab"], "klassisch")
