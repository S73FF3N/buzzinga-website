import datetime

from django.test import TestCase, override_settings
from django.urls import reverse

from avatars import services as shared
from gameFiles.models import Question
from gameFiles.tests.helpers import QuizFixtures
from quizliga import gamification as g
from quizliga.avatar import CONTEXT, portraits
from quizliga.models import Crown, PlayerBadge, QuizReview, SparkTransaction, XPEntry
from quizliga.services import wallet
from quizliga.services.recompute import recompute_all


@override_settings(QUIZ_RATING_START="2026-01-01")
class EarningTests(QuizFixtures, TestCase):
    def coins(self, name, **filters):
        return sum(XPEntry.objects.filter(user=self.users[name], **filters).values_list("coins", flat=True))

    def labels(self, name, result):
        return [p["label"] for e in XPEntry.objects.filter(user=self.users[name], result=result)
                for p in e.coin_breakdown]

    def test_playing_winning_and_placing(self):
        result = self.quiz([(9, ["anna"]), (5, ["ben"]), (1, ["carla"])])
        recompute_all()
        anna = self.labels("anna", result)
        self.assertIn("Quiz gespielt", anna)
        self.assertIn("Sieg", anna)
        self.assertIn("Badge: Erstes Quiz", anna)
        self.assertIn("Platz 2", self.labels("ben", result))
        self.assertNotIn("Sieg", self.labels("carla", result))
        self.assertEqual(wallet.balance(self.users["anna"], self.org), self.coins("anna"))

    def test_level_up_brings_coins(self):
        for day in range(1, 8):
            self.quiz([(9, ["anna"]), (5, ["ben"])], day=day)
        recompute_all()
        level_parts = [p for e in XPEntry.objects.filter(user=self.users["anna"]) for p in e.coin_breakdown
                       if p["label"].startswith("Level ")]
        self.assertTrue(level_parts)
        self.assertEqual(level_parts[0], {"label": "Level 2", "coins": 20})

    def test_repeat_badges_pay_less(self):
        for day in (1, 2):
            self.quiz([(9, ["anna"]), (0, ["ben"])], day=day)
        recompute_all()
        parts = [p for e in XPEntry.objects.filter(user=self.users["ben"]) for p in e.coin_breakdown
                 if "Rote Laterne" in p["label"]]
        self.assertEqual([p["coins"] for p in parts], [g.COINS_BADGE["common"], g.COINS_BADGE_REPEAT["common"]])

    def test_hosting_and_a_well_reviewed_quiz(self):
        result = self.quiz([(9, ["anna", "ben"]), (5, ["carla"])], created_by=self.users["anna"])
        for name in ("anna", "ben", "carla"):
            QuizReview.objects.create(result=result, user=self.users[name], stars=5)
        recompute_all()
        labels = [p["label"] for e in XPEntry.objects.filter(user=self.qm) for p in e.coin_breakdown]
        self.assertIn("Quiz moderiert", labels)
        self.assertEqual(labels.count("Dein Quiz kam gut an"), 1)
        self.assertEqual(self.coins("anna", kind="review"), g.COINS_REVIEW)

    def test_elements_are_capped_per_week(self):
        for i in range(g.COINS_ELEMENTS_PER_WEEK + 5):
            Question.objects.create(category=self.category, solution=f"L{i}", difficulty=3, quiz_question="?",
                                    option1="a", option2="b", option3="c", created_by=self.users["emil"],
                                    private_new=False)
        recompute_all()
        element_coins = [p["coins"] for e in XPEntry.objects.filter(user=self.users["emil"]) for p in e.coin_breakdown
                         if p["label"] == "Element beigesteuert"]
        self.assertEqual(sum(element_coins), g.COINS_ELEMENTS_PER_WEEK)

    def test_category_creator_earns_when_played(self):
        self.quiz([(9, ["anna"]), (5, ["ben"])])
        recompute_all()
        self.assertIn("Deine Kategorie wurde gespielt",
                      [p["label"] for e in XPEntry.objects.filter(user=self.admin) for p in e.coin_breakdown])


class ShopTests(QuizFixtures, TestCase):
    def setUp(self):
        self.anna = self.users["anna"]
        SparkTransaction.objects.create(user=self.anna, organization=self.org, amount=500, kind="correction", reason="Startguthaben (Test)")
        shared.save_look(self.anna, {"hair": "afro"})

    def test_buy_outfit_goes_to_wardrobe_and_is_worn(self):
        wallet.buy(self.anna, self.org, "acc_pet", "owl")
        self.assertEqual(wallet.balance(self.anna, self.org), 250)
        self.assertIn("acc_pet:owl", shared.wardrobe(self.anna))
        self.assertEqual(shared.config_for(self.anna, CONTEXT)["acc_pet"], "owl")
        with self.assertRaisesMessage(wallet.ShopError, "Den hast du schon."):
            wallet.buy(self.anna, self.org, "acc_pet", "owl")

    def test_not_enough_coins(self):
        with self.assertRaisesMessage(wallet.ShopError, "fehlen dir"):
            wallet.buy(self.anna, self.org, "top", "quiz_jacket")
            wallet.buy(self.anna, self.org, "acc_pet", "parrot")
        self.assertEqual(wallet.balance(self.anna, self.org), 200)

    def test_pieces_bought_in_the_kickerliga_count_as_owned(self):
        shared.add_to_wardrobe(self.anna, "top:tux", "kicker_shop")
        with self.assertRaisesMessage(wallet.ShopError, "Den hast du schon."):
            wallet.buy(self.anna, self.org, "top", "tux")
        wallet.wear(self.anna, "top", "tux")
        self.assertEqual(shared.config_for(self.anna, CONTEXT)["top"], "tux")

    def test_wear_needs_owning(self):
        with self.assertRaises(wallet.ShopError):
            wallet.wear(self.anna, "top", "robe")
        with self.assertRaises(wallet.ShopError):
            wallet.wear(self.anna, "frame", "gold")

    def test_frames_and_backgrounds(self):
        wallet.buy(self.anna, self.org, "frame", "gold")
        wallet.buy(self.anna, self.org, "background", "studio")
        entry = portraits([self.anna])[self.anna.pk]
        self.assertIn("ql-frame-gold", entry["classes"])
        self.assertIn("ql-bg-studio", entry["classes"])
        wallet.wear(self.anna, "frame", "")
        self.assertNotIn("ql-frame", portraits([self.anna])[self.anna.pk]["classes"])

    def test_motto_and_name_colour_prices(self):
        wallet.set_motto(self.anna, self.org, "Wer fragt, gewinnt.")
        wallet.set_motto(self.anna, self.org, "Wissen ist Macht.")
        wallet.set_motto(self.anna, self.org, "")
        wallet.set_name_color(self.anna, self.org, "gold")
        wallet.set_name_color(self.anna, self.org, "blue")
        self.assertEqual(wallet.balance(self.anna, self.org), 500 - 50 - 20 - 150)
        self.assertEqual(portraits([self.anna])[self.anna.pk]["name_class"], "ql-nc ql-nc-blue")

    def test_earned_pieces(self):
        self.assertFalse(wallet.earned(self.anna))
        PlayerBadge.objects.create(user=self.anna, organization=self.org, key="host_20", unlocked_on=datetime.date(2027, 1, 1),
                                   last_earned_on=datetime.date(2027, 1, 1))
        Crown.objects.create(game_type=self.game_type, organization=self.org, user=self.anna, wins=3, since=datetime.date(2027, 1, 1))
        self.assertEqual(wallet.earned(self.anna), {"acc_hand:golden_mic", "acc_neck:crown_pin"})
        wallet.wear(self.anna, "acc_neck", "crown_pin")
        self.assertIn("<svg", portraits([self.anna])[self.anna.pk]["svg"])
        with_pin = portraits([self.anna])[self.anna.pk]["svg"]
        Crown.objects.all().delete()
        self.assertNotEqual(portraits([self.anna])[self.anna.pk]["svg"], with_pin)  # the pin comes off

    def test_negative_balance_blocks_buying(self):
        SparkTransaction.objects.create(user=self.anna, organization=self.org, amount=-600, kind="correction", reason="Korrektur")
        with self.assertRaises(wallet.ShopError):
            wallet.buy(self.anna, self.org, "acc_hand", "cards")


class ShopPageTests(QuizFixtures, TestCase):
    def setUp(self):
        self.anna = self.users["anna"]
        self.client.force_login(self.anna)
        SparkTransaction.objects.create(user=self.anna, organization=self.org, amount=300, kind="correction", reason="Start")

    def test_shop_page_and_buying(self):
        url = reverse("quizliga:shop")
        response = self.client.get(url)
        self.assertContains(response, "Quizmaster-Sakko")
        self.assertContains(response, "⚡ 300")
        self.assertContains(response, "Bau dir zuerst einen")
        self.client.post(url, {"action": "buy", "item": "acc_hand:buzzer", "anchor": "x"})
        self.assertEqual(wallet.balance(self.anna, self.org), 200)
        response = self.client.post(url, {"action": "buy", "item": "top:quiz_jacket"}, follow=True)
        self.assertContains(response, "fehlen dir")

    def test_account_page(self):
        response = self.client.get(reverse("quizliga:account"))
        self.assertContains(response, "So verdienst du Geistesblitze")
        self.assertContains(response, "+300 ⚡")

    def test_profile_shows_balance_only_to_the_owner(self):
        self.assertContains(self.client.get(reverse("quizliga:profile", args=[self.anna.pk])), "⚡ 300")
        self.client.force_login(self.users["ben"])
        self.assertNotContains(self.client.get(reverse("quizliga:profile", args=[self.anna.pk])), "⚡ 300")
