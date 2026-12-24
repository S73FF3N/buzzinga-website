import datetime

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from gameFiles.models import QuizGameResult
from gameFiles.tests.helpers import QuizFixtures
from quizliga.models import QuizReview
from quizliga.services import reviews


class ReviewTests(QuizFixtures, TestCase):
    def setUp(self):
        self.result = self.quiz([(9, ["anna", "ben"]), (4, ["carla"])])
        self.result.confirmed_at = timezone.now()
        self.result.save()
        self.url = reverse("quizliga:review", args=[self.result.pk])

    def review(self, name, stars, comment=""):
        self.client.force_login(self.users[name])
        return self.client.post(self.url, {"stars": stars, "comment": comment})

    def test_player_reviews_and_changes(self):
        self.review("anna", 4, "Tolle Bilder")
        self.review("anna", 5)
        review = QuizReview.objects.get()
        self.assertEqual((review.user.username, review.stars, review.comment), ("anna", 5, ""))

    def test_zero_stars_is_a_review(self):
        self.review("carla", 0)
        self.assertEqual(reviews.summary(self.result), {"average": 0, "count": 1})

    def test_invalid_stars_are_refused(self):
        self.review("anna", 6)
        self.assertFalse(QuizReview.objects.exists())

    def test_withdraw(self):
        self.review("anna", 3)
        self.client.post(self.url, {"withdraw": "1"})
        self.assertFalse(QuizReview.objects.exists())

    def test_quizmaster_and_outsiders_cannot_review(self):
        self.assertEqual(self.review("quizmaster", 5).status_code, 403)
        self.assertEqual(self.review("emil", 5).status_code, 403)

    def test_unconfirmed_quiz_cannot_be_reviewed(self):
        self.result.status = QuizGameResult.PENDING
        self.result.save()
        self.assertEqual(self.review("anna", 5).status_code, 403)

    def test_window_closes(self):
        self.result.confirmed_at = timezone.now() - datetime.timedelta(days=reviews.REVIEW_DAYS + 1)
        self.result.save()
        self.assertEqual(self.review("anna", 5).status_code, 403)

    def test_migrated_results_use_the_quiz_date(self):
        self.result.confirmed_at = None
        self.result.save()  # quiz date in January 2026: long closed
        self.assertFalse(reviews.is_open(self.result))

    def test_only_quizmaster_sees_single_reviews(self):
        self.review("anna", 2, "Zu schwer")
        detail = reverse("gameFiles:quiz-result-detail", args=[self.result.pk])
        self.client.force_login(self.users["ben"])
        response = self.client.get(detail)
        self.assertContains(response, "aus 1 Bewertung")
        self.assertNotContains(response, "Zu schwer")
        self.client.force_login(self.qm)
        self.assertContains(self.client.get(detail), "Zu schwer")

    def test_reminder_for_unreviewed_quizzes(self):
        self.client.force_login(self.users["anna"])
        response = self.client.get(reverse("gameFiles:leaderboard"))
        self.assertEqual(response.context["unreviewed"], [self.result])
        self.review("anna", 4)
        response = self.client.get(reverse("gameFiles:leaderboard"))
        self.assertEqual(response.context["unreviewed"], [])

    def test_category_page_shows_stars(self):
        self.review("anna", 4)
        self.review("carla", 2)
        response = self.client.get(reverse("gameFiles:category_detail", args=[self.game_type.pk, self.category.pk]))
        self.assertContains(response, "2 Bewertungen aus 1 Quiz")


class QuizmasterStandingsTests(QuizFixtures, TestCase):
    def rated_quiz(self, master, stars, day):
        result = self.quiz([(9, ["anna"]), (4, ["ben"])], quizmaster=self.users[master], day=day)
        for name, value in zip(["anna", "ben"], stars):
            QuizReview.objects.create(result=result, user=self.users[name], stars=value)

    def test_needs_three_reviewed_quizzes_and_smooths(self):
        self.rated_quiz("carla", [5, 5], 1)  # only one quiz: not ranked
        for day in (2, 3, 4):
            self.rated_quiz("dirk", [4, 4], day)
        for day in (5, 6, 7):
            self.rated_quiz("emil", [5, 3], day)
        entries = reviews.quizmaster_standings(QuizGameResult.objects.confirmed())
        self.assertEqual([e["user"].username for e in entries], ["dirk", "emil"])
        self.assertEqual(entries[0]["quizzes"], 3)
        self.assertEqual(entries[0]["average"], 4)

    def test_leaderboard_tab(self):
        for day in (1, 2, 3):
            self.rated_quiz("dirk", [4, 5], day)
        self.client.force_login(self.users["anna"])
        response = self.client.get(reverse("gameFiles:leaderboard") + "?tab=quizmaster")
        self.assertEqual([e["user"].username for e in response.context["quizmaster_entries"]], ["dirk"])
        self.assertContains(response, "4,5")
