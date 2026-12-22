import datetime
from unittest import mock

from django.apps import apps
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from gameFiles.models import QuizGameResult
from gameFiles.tests.helpers import QuizFixtures
from quizliga import gamification as g
from quizliga.models import CategoryWish, PlayerBadge, QuizBet, QuizBounty, QuizPlan, SparkTransaction, XPEntry
from quizliga.services import stakes, teams, wallet
from quizliga.services.recompute import recompute_all


class FairSplitTests(TestCase):
    def test_sizes_and_balance(self):
        ratings = {i: (25 + i, 3.0) for i in range(8)}
        with mock.patch.object(teams, "current_ratings", lambda ids: {i: ratings[i] for i in ids}):
            split, chances = teams.fair_split(list(range(8)), 2)
        self.assertEqual(sorted(len(t) for t in split), [4, 4])
        self.assertEqual(sorted(sum(t) for t in split), [14, 14])  # 0..7 split into equal sums
        self.assertAlmostEqual(chances[0], 0.5, places=2)

    def test_payout(self):
        self.assertEqual(stakes.payout_for(10, 0.5), 18)
        self.assertEqual(stakes.payout_for(10, 0.95), 11)   # at least stake + 1
        self.assertEqual(stakes.payout_for(10, 0.05), 50)   # at most five times


class Base(QuizFixtures, TestCase):
    def credit(self, name, amount=200):
        SparkTransaction.objects.create(user=self.users[name], amount=amount, kind="correction", reason="Test")

    def plan(self, teams_=(["anna"], ["ben"]), fair=True, chances=(0.6, 0.4)):
        return QuizPlan.objects.create(created_by=self.users["anna"], fair=fair, teams=[
            {"name": f"T{i}", "members": [self.users[n].pk for n in names], "chance": c}
            for i, (names, c) in enumerate(zip(teams_, chances))])


@override_settings(QUIZ_RATING_START="2026-01-01")
class PlanTests(Base):
    def test_generator_session_becomes_a_plan(self):
        self.client.force_login(self.users["anna"])
        self.client.post(reverse("gameFiles:leaderboard"), {
            "assign_teams": "1", "users": [self.users[n].pk for n in ("anna", "ben", "carla", "dirk")],
            "team_count": "2", "mode": "fair"})
        response = self.client.post(reverse("quizliga:plan-create"))
        plan = QuizPlan.objects.get()
        self.assertRedirects(response, reverse("quizliga:plan", args=[plan.pk]))
        self.assertTrue(plan.fair)
        self.assertEqual(sorted(len(t["members"]) for t in plan.teams), [2, 2])
        self.assertEqual(self.client.post(reverse("quizliga:plan-create")).status_code, 302)  # session used up
        self.assertEqual(QuizPlan.objects.count(), 1)

    def test_result_from_plan_is_linked_and_pays_the_fair_bonus(self):
        plan = self.plan()
        self.client.force_login(self.qm)
        url = reverse("gameFiles:quiz-result-create") + f"?plan={plan.pk}"
        self.assertContains(self.client.get(url), "Teams aus dem festgelegten Plan")
        data = {"game_type": self.game_type.pk, "category_ref": self.category.pk, "category": "",
                "quiz_group": self.group.pk, "quiz_date": "2026-03-01", "quizmaster": self.qm.pk,
                "teams-TOTAL_FORMS": "2", "teams-INITIAL_FORMS": "0", "teams-MIN_NUM_FORMS": "0", "teams-MAX_NUM_FORMS": "8",
                "teams-0-points": "9", "teams-0-name": "T0", "teams-0-members": [self.users["anna"].pk],
                "teams-1-points": "5", "teams-1-name": "T1", "teams-1-members": [self.users["ben"].pk]}
        self.client.post(url, data)
        plan.refresh_from_db()
        self.assertIsNotNone(plan.result)
        recompute_all()
        labels = [p["label"] for e in XPEntry.objects.filter(user=self.users["ben"]) for p in e.coin_breakdown]
        self.assertIn("Faire Teams", labels)

    def test_different_teams_are_not_linked(self):
        plan = self.plan()
        result = self.quiz([(9, ["anna", "carla"]), (5, ["ben"])])
        self.assertFalse(stakes.link_result(plan, result))


@override_settings(QUIZ_RATING_START="2026-01-01")
class BetTests(Base):
    def setUp(self):
        self.plan_ = self.plan(chances=(0.6, 0.2))
        for name in ("carla", "dirk"):
            self.credit(name)

    def test_bets_and_settling(self):
        stakes.place_bet(self.users["carla"], self.plan_, 0, 10)
        stakes.place_bet(self.users["dirk"], self.plan_, 1, 20)
        self.assertEqual(wallet.balance(self.users["carla"]), 190)
        with self.assertRaisesMessage(wallet.ShopError, "schon getippt"):
            stakes.place_bet(self.users["carla"], self.plan_, 1, 10)
        self.credit("anna")
        with self.assertRaisesMessage(wallet.ShopError, "nur auf das eigene Team"):
            stakes.place_bet(self.users["anna"], self.plan_, 1, 10)
        stakes.place_bet(self.users["anna"], self.plan_, 0, 10)
        with self.assertRaisesMessage(wallet.ShopError, "Erlaubt sind"):
            stakes.place_bet(self.users["emil"], self.plan_, 1, 500)
        result = self.quiz([(9, ["anna"]), (5, ["ben"])], status=QuizGameResult.PENDING)
        stakes.link_result(self.plan_, result)
        self.assertFalse(stakes.settle())  # not confirmed yet
        with self.assertRaises(wallet.ShopError):
            stakes.place_bet(self.users["emil"], self.plan_, 0, 10)  # result entered: closed
        result.status = QuizGameResult.CONFIRMED
        result.save()
        self.assertTrue(stakes.settle())
        self.assertEqual(wallet.balance(self.users["carla"]), 190 + stakes.payout_for(10, 0.6))
        self.assertEqual(wallet.balance(self.users["dirk"]), 180)
        recompute_all()
        self.assertTrue(PlayerBadge.objects.filter(user=self.users["carla"], key="tip_first").exists())

    def test_underdog_badge(self):
        stakes.place_bet(self.users["dirk"], self.plan_, 1, 10)
        result = self.quiz([(2, ["anna"]), (9, ["ben"])])
        stakes.link_result(self.plan_, result)
        recompute_all()  # settles first
        self.assertTrue(PlayerBadge.objects.filter(user=self.users["dirk"], key="tip_underdog").exists())

    def test_cancel_and_expiry_refund(self):
        stakes.place_bet(self.users["carla"], self.plan_, 0, 10)
        with self.assertRaises(wallet.ShopError):
            stakes.cancel_plan(self.plan_, self.users["carla"])  # not the creator
        stakes.cancel_plan(self.plan_, self.users["anna"])
        self.assertEqual(wallet.balance(self.users["carla"]), 200)
        other = self.plan()
        stakes.place_bet(self.users["dirk"], other, 0, 10)
        QuizPlan.objects.filter(pk=other.pk).update(created_at=timezone.now() - datetime.timedelta(hours=49))
        stakes.settle()
        self.assertEqual(wallet.balance(self.users["dirk"]), 200)
        self.assertEqual(QuizBet.objects.get(user=self.users["dirk"]).status, QuizBet.REFUNDED)

    def test_plan_page(self):
        self.client.force_login(self.users["carla"])
        url = reverse("quizliga:plan", args=[self.plan_.pk])
        self.assertContains(self.client.get(url), "Tippen")
        self.client.post(url, {"team": "1", "stake": "10"})
        self.assertEqual(QuizBet.objects.get().stake, 10)
        self.assertContains(self.client.get(url), "Dein Tipp")


@override_settings(QUIZ_RATING_START="2026-01-01")
class BountyWishTests(Base):
    def setUp(self):
        self.credit("emil")

    def quiz_now(self, teams_, quizmaster=None):
        result = self.quiz(teams_, quizmaster=quizmaster)
        result.quiz_date = timezone.localdate()
        result.save()
        return result

    def test_bounty_survived_then_claimed(self):
        bounty = stakes.place_bounty(self.users["emil"], self.users["anna"], 30)
        with self.assertRaises(wallet.ShopError):
            stakes.place_bounty(self.users["emil"], self.users["emil"], 30)
        self.quiz_now([(9, ["anna"]), (5, ["ben"])])
        stakes.settle()
        bounty.refresh_from_db()
        self.assertEqual(bounty.status, QuizBounty.OPEN)
        self.quiz_now([(3, ["anna"]), (9, ["ben", "carla"])])
        stakes.settle()
        bounty.refresh_from_db()
        self.assertEqual(bounty.status, QuizBounty.CLAIMED)
        self.assertEqual(wallet.balance(self.users["ben"]), 15)
        recompute_all()
        self.assertTrue(PlayerBadge.objects.filter(user=self.users["carla"], key="bounty_hunter").exists())

    def test_bounty_expires(self):
        bounty = stakes.place_bounty(self.users["emil"], self.users["anna"], 30)
        QuizBounty.objects.filter(pk=bounty.pk).update(created_at=timezone.now() - datetime.timedelta(days=31))
        stakes.settle()
        self.assertEqual(wallet.balance(self.users["emil"]), 200)

    def test_wish_fulfilled_by_another_quizmaster(self):
        wish = stakes.place_wish(self.users["emil"], self.category, 40)
        self.quiz_now([(9, ["anna"]), (5, ["ben"])], quizmaster=self.users["emil"])  # own wish: no
        stakes.settle()
        wish.refresh_from_db()
        self.assertEqual(wish.status, CategoryWish.OPEN)
        self.quiz_now([(9, ["anna"]), (5, ["ben"])])
        stakes.settle()
        wish.refresh_from_db()
        self.assertEqual(wish.status, CategoryWish.FULFILLED)
        self.assertEqual(wallet.balance(self.qm), 20)
        recompute_all()
        self.assertTrue(PlayerBadge.objects.filter(user=self.qm, key="wish_granted").exists())

    def test_stakes_page(self):
        self.client.force_login(self.users["emil"])
        url = reverse("quizliga:stakes")
        self.client.post(url, {"action": "bounty", "target": self.users["anna"].pk, "amount": "20"})
        self.client.post(url, {"action": "wish", "category": self.category.pk, "amount": "10"})
        response = self.client.get(url)
        self.assertContains(response, "20 ⚡ von emil")
        self.assertContains(response, "Flaggen")
        self.assertIn(self.users["anna"].pk, self.client.get(reverse("gameFiles:leaderboard")).context["bounty_targets"])


@override_settings(QUIZ_RATING_START="2026-01-01")
class PrognosisAndPassTests(Base):
    def test_prognosis_check(self):
        for day in (1, 2, 3):
            self.quiz([(9, ["ben"]), (5, ["anna"])], day=day)
        result = self.quiz([(9, ["anna"]), (5, ["ben"])], day=4)
        recompute_all()
        self.client.force_login(self.users["anna"])
        response = self.client.get(reverse("gameFiles:quiz-result-detail", args=[result.pk]))
        self.assertContains(response, "Überraschung!")

    def test_noxt_pass_badges_only_with_the_kickerliga(self):
        original = apps.is_installed
        with mock.patch.object(apps, "is_installed", lambda name: name != "kicker" and original(name)):
            self.assertNotIn("double_agent", {b.key for b in g.all_badges([])})
        with mock.patch.object(apps, "is_installed", lambda name: name == "kicker" or original(name)), \
                mock.patch("quizliga.services.noxt_pass.kicker_weeks",
                           lambda ids: {(self.users["anna"].pk, 2026, 1)}), \
                mock.patch("quizliga.services.noxt_pass.kicker_levels", lambda ids: {self.users["anna"].pk: 12}):
            self.quiz([(9, ["anna"]), (5, ["ben"])], day=2)  # 2.1.2026: ISO week 1
            recompute_all()
            self.assertTrue(PlayerBadge.objects.filter(user=self.users["anna"], key="double_agent").exists())
            self.assertFalse(PlayerBadge.objects.filter(user=self.users["ben"], key="double_agent").exists())
