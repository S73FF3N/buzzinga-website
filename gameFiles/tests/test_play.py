"""Playing a quiz online, alone (Bereich Spielen): rounds, the four kinds, answer checking, ownership."""

import datetime
import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from gameFiles.models import (Category, GameType, Hints, Image, PlayRound, Question, Sort, SortElement, Sound,
                              WhoKnowsMore, WhoKnowsMoreElement)
from gameFiles.services import play


class MatchTests(TestCase):
    answers = ["Paris", "Den Haag", "Rom (Italien)", "Reykjavík", "Bern", "Luxemburg"]

    def found(self, guess, found=()):
        index, already = play.match(guess, self.answers, found)
        return (None if index is None else self.answers[index]), already

    def test_case_accents_articles_brackets(self):
        self.assertEqual(self.found("paris"), ("Paris", False))
        self.assertEqual(self.found("reykjavik"), ("Reykjavík", False))
        self.assertEqual(self.found("haag"), ("Den Haag", False))
        self.assertEqual(self.found("Rom"), ("Rom (Italien)", False))
        self.assertEqual(self.found("rom italien"), ("Rom (Italien)", False))

    def test_typos_by_length(self):
        self.assertEqual(self.found("Pariss"), ("Paris", False))
        self.assertEqual(self.found("Luxenburk"), ("Luxemburg", False))  # two typos in a long word
        self.assertEqual(self.found("Bonn"), (None, False))  # one typo is too much for a short word? Bern≠Bonn
        self.assertEqual(self.found("Berm"), ("Bern", False))
        self.assertEqual(self.found(""), (None, False))
        self.assertEqual(self.found("Madrid"), (None, False))

    def test_already_found(self):
        self.assertEqual(self.found("Paris", found=[0]), ("Paris", True))

    def test_format_value(self):
        self.assertEqual(play.format_value(83000000, "Einwohner"), "83.000.000 Einwohner")
        self.assertEqual(play.format_value(3.5, "m"), "3,5 m")
        self.assertEqual(play.format_value(1234.25), "1.234,25")


class PlayFixtures:
    @classmethod
    def setUpTestData(cls):
        cls.author = User.objects.create_user("autorin", password="pw")
        cls.player = User.objects.create_user("spieler", password="pw")
        cls.mc = GameType.objects.create(pk=4, name_de="Multiple Choice")
        cls.images = GameType.objects.create(pk=1, name_de="Bilderquiz")
        cls.lists = GameType.objects.create(pk=5, name_de="Wer weiß mehr?")
        cls.hints = GameType.objects.create(pk=3, name_de="10 Hinweise")
        cls.sounds = GameType.objects.create(pk=2, name_de="Audioquiz")
        cls.sort = GameType.objects.get(pk=6)

        def quiz(name, game_type, private=False):
            return Category.objects.create(name_de=name, game_type=game_type, description_de="-", private=private,
                                           created_by=cls.author)

        cls.capitals = quiz("Hauptstädte", cls.mc)
        for country, city in [("Frankreich", "Paris"), ("Italien", "Rom"), ("Spanien", "Madrid")]:
            Question.objects.create(category=cls.capitals, solution=city, difficulty=3, private_new=False,
                                    quiz_question=f"Hauptstadt von {country}?", option1="Lyon", option2="Bonn",
                                    option3="Genf", created_by=cls.author)
        Question.objects.create(category=cls.capitals, solution="Geheim", difficulty=3, private_new=True,
                                quiz_question="Privat?", option1="a", option2="b", option3="c", created_by=cls.author)
        Question.objects.create(category=cls.capitals, solution="Explizit", difficulty=3, private_new=False, explicit=True,
                                quiz_question="Für Erwachsene?", option1="a", option2="b", option3="c",
                                created_by=cls.author)

        cls.eyes = quiz("Promi-Augen", cls.images)
        for name in ["Ada", "Bea", "Cem"]:
            Image.objects.create(category=cls.eyes, solution=name, difficulty=2, private_new=False,
                                 image_file=f"images/augen/{name}.png", author="Foto", license="CC0",
                                 created_by=cls.author)

        cls.list_quiz = quiz("Listen", cls.lists)
        cls.wkm = WhoKnowsMore.objects.create(category=cls.list_quiz, solution="Länder mit D", difficulty=3,
                                              private_new=False, created_by=cls.author)
        for answer in ["Dänemark", "Deutschland", "Dominica", "Dschibuti"]:
            WhoKnowsMoreElement.objects.create(category_element=cls.wkm, answer=answer)

        cls.sort_quiz = quiz("Einwohner", cls.sort)
        cls.round_sort = Sort.objects.create(category=cls.sort_quiz, solution="Einwohner", difficulty=3,
                                             private_new=False, created_by=cls.author, unit="Mio.",
                                             reference_name="Deutschland", reference_value=83)
        for name, value in [("Frankreich", 68), ("Luxemburg", 0.6), ("USA", 335)]:
            SortElement.objects.create(category_element=cls.round_sort, name=name, value=value)

        cls.hint_quiz = quiz("Fußballer", cls.hints)
        for name in ["Messi", "Ronaldo", "Müller"]:
            Hints.objects.create(category=cls.hint_quiz, solution=name, difficulty=3, private_new=False,
                                 created_by=cls.author, **{f"hint{i}": f"{name} {i}" for i in range(1, 11)})
        cls.sound_quiz = quiz("Geräusche", cls.sounds)
        Sound.objects.create(category=cls.sound_quiz, solution="Hund", difficulty=3, private_new=False,
                             sound_file="sounds/hund.mp3", created_by=cls.author)
        cls.draft = quiz("Entwurf", cls.mc, private=True)
        Question.objects.create(category=cls.draft, solution="A", difficulty=3, private_new=True,
                                quiz_question="?", option1="B", option2="C", option3="D", created_by=cls.author)

    def start(self, category, length=0):
        response = self.client.post(reverse("play:start", args=[category.pk]), {"length": length})
        self.assertEqual(response.status_code, 302, response)
        return PlayRound.objects.get(token=response["Location"].rstrip("/").split("/")[-1])

    def question(self, round_):
        return self.client.get(reverse("play:question", args=[round_.token])).json()

    def answer(self, round_, payload, status=200):
        response = self.client.post(reverse("play:answer", args=[round_.token]), json.dumps(payload),
                                    content_type="application/json")
        self.assertEqual(response.status_code, status, response.content)
        return response.json()


class RoundTests(PlayFixtures, TestCase):
    def test_guest_plays_multiple_choice(self):
        round_ = self.start(self.capitals)
        self.assertIsNone(round_.user)
        self.assertEqual(round_.count, 3)  # no private, no explicit question for guests
        page = self.client.get(reverse("play:round", args=[round_.token]))
        self.assertContains(page, 'id="play"')
        for index in range(3):
            q = self.question(round_)
            self.assertEqual((q["kind"], q["index"], q["count"]), ("choice", index + 1, 3))
            self.assertNotIn("solution", q)
            question = Question.objects.get(pk=q["element"])
            right = q["options"].index(question.solution)
            choice = right if index < 2 else (right + 1) % len(q["options"])
            result = self.answer(round_, {"element": q["element"], "choice": choice})
            self.assertEqual(result["correct"], index < 2)
            self.assertEqual(result["solution"], right)
        self.assertTrue(result["done"])
        round_.refresh_from_db()
        self.assertEqual((round_.score, round_.max_score, round_.percent), (20, 30, 67))
        self.assertEqual(round_.answers.count(), 3)
        self.assertTrue(self.question(round_)["done"])
        page = self.client.get(reverse("play:round", args=[round_.token]))
        self.assertContains(page, "67 %")
        self.assertContains(page, 'id="save-hint"')
        self.answer(round_, {"choice": 0}, status=409)  # over

    def test_signed_in_players_get_explicit_questions_and_a_best(self):
        self.client.force_login(self.player)
        round_ = self.start(self.capitals, length=0)
        self.assertEqual((round_.user, round_.count), (self.player, 4))
        while not (q := self.question(round_))["done"]:
            self.answer(round_, {"choice": q["options"].index(Question.objects.get(pk=q["element"]).solution)})
        page = self.client.get(reverse("play:round", args=[round_.token]))
        self.assertContains(page, 'id="new-best"')
        self.assertContains(self.client.get(reverse("play:quiz", args=[self.capitals.pk])), "Deine Bestleistung: 100 %")

    def test_length(self):
        self.assertEqual(self.start(self.capitals, length=10).count, 3)
        self.assertEqual(self.start(self.list_quiz, length=1).count, 1)
        self.assertEqual(self.start(self.capitals, length=7).length, 0)  # not offered: all

    def test_too_late(self):
        round_ = self.start(self.capitals)
        q = self.question(round_)
        round_.refresh_from_db()
        round_.state["started"] = (timezone.now() - datetime.timedelta(seconds=play.CHOICE_SECONDS + 10)).isoformat()
        round_.save()
        right = q["options"].index(Question.objects.get(pk=q["element"]).solution)
        result = self.answer(round_, {"choice": right})
        self.assertEqual((result["correct"], result["late"], result["points"]), (False, True, 0))

    def test_stale_or_invalid_answers(self):
        round_ = self.start(self.capitals)
        self.answer(round_, {"choice": 0}, status=409)  # question not shown yet
        q = self.question(round_)
        self.answer(round_, {"element": q["element"] + 999, "choice": 0}, status=409)
        self.answer(round_, {"choice": 17}, status=409)
        response = self.client.post(reverse("play:answer", args=[round_.token]), "nonsense",
                                    content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.question(round_)["index"], 1)  # still the same question

    def test_rounds_belong_to_their_browser(self):
        round_ = self.start(self.capitals)
        other = self.client_class()
        self.assertEqual(other.get(reverse("play:round", args=[round_.token])).status_code, 404)
        self.assertEqual(other.get(reverse("play:question", args=[round_.token])).status_code, 404)
        other.force_login(self.player)
        self.assertEqual(other.get(reverse("play:round", args=[round_.token])).status_code, 404)

    def test_signing_in_keeps_the_guest_round(self):
        round_ = self.start(self.capitals)
        self.client.force_login(self.player)
        self.assertEqual(self.client.get(reverse("play:round", args=[round_.token])).status_code, 200)
        round_.refresh_from_db()
        self.assertEqual(round_.user, self.player)

    def test_old_guest_rounds_are_removed(self):
        old = self.start(self.capitals)
        PlayRound.objects.filter(pk=old.pk).update(started_at=timezone.now() - datetime.timedelta(days=31))
        self.start(self.capitals)
        self.assertFalse(PlayRound.objects.filter(pk=old.pk).exists())

    def test_drafts_only_for_their_author(self):
        response = self.client.post(reverse("play:start", args=[self.draft.pk]))
        self.assertEqual(response.status_code, 404)
        self.client.force_login(self.author)
        self.assertEqual(self.start(self.draft).count, 1)  # its unpublished questions included

    def test_kinds_without_online_play(self):
        page = self.client.get(reverse("play:quiz", args=[self.sound_quiz.pk]))
        self.assertContains(page, 'id="play-unavailable"')
        self.assertNotContains(page, 'id="play-start"')
        self.assertNotContains(page, 'id="leaderboard"')
        response = self.client.post(reverse("play:start", args=[self.sound_quiz.pk]))
        self.assertRedirects(response, reverse("play:quiz", args=[self.sound_quiz.pk]))
        self.assertFalse(PlayRound.objects.exists())

    def test_quiz_page_offers_lengths(self):
        page = self.client.get(reverse("play:quiz", args=[self.capitals.pk]))
        self.assertContains(page, 'id="play-start"')
        self.assertContains(page, "Alle 3 Fragen")
        self.assertNotContains(page, "10 Fragen")  # only 3 there

    def test_start_page_and_catalog(self):
        page = self.client.get(reverse("home"))
        self.assertContains(page, 'id="play-featured"')
        catalog = self.client.get(reverse("play:catalog"), {"online": "1"})
        self.assertContains(catalog, "Hauptstädte")
        self.assertContains(catalog, "Fußballer")
        self.assertNotContains(catalog, "Geräusche")


class KindTests(PlayFixtures, TestCase):
    def test_image_options_come_from_the_quiz(self):
        round_ = self.start(self.eyes)
        q = self.question(round_)
        self.assertEqual(q["kind"], "image")
        self.assertEqual(sorted(q["options"]), ["Ada", "Bea", "Cem"])
        self.assertTrue(q["image"].startswith("/uploads/images/augen/"))
        self.assertEqual(q["credit"], "Foto · CC0")
        image = Image.objects.get(pk=q["element"])
        self.assertTrue(self.answer(round_, {"choice": q["options"].index(image.solution)})["correct"])

    def test_one_picture_is_not_enough(self):
        Image.objects.filter(category=self.eyes).exclude(solution="Ada").delete()
        self.assertIsNone(play.playable(self.eyes, self.player))

    def test_who_knows_more(self):
        round_ = self.start(self.list_quiz)
        q = self.question(round_)
        self.assertEqual((q["kind"], q["total"], q["found"]), ("list", 4, []))
        self.assertNotIn("Dänemark", json.dumps(q))
        self.assertEqual(self.answer(round_, {"guess": "danemark"})["match"], "Dänemark")
        self.assertTrue(self.answer(round_, {"guess": "Dänemark"})["already"])
        self.assertIsNone(self.answer(round_, {"guess": "Dublin"})["match"])
        self.assertEqual(self.answer(round_, {"guess": "Deutschlnd"})["found"], ["Dänemark", "Deutschland"])
        self.assertEqual(self.question(round_)["found"], ["Dänemark", "Deutschland"])  # survives a reload
        result = self.answer(round_, {"finish": True})
        self.assertEqual((result["points"], result["missed"]), (5, ["Dominica", "Dschibuti"]))
        self.assertTrue(result["done"])

    def test_who_knows_more_after_the_time(self):
        round_ = self.start(self.list_quiz)
        self.question(round_)
        round_.refresh_from_db()
        round_.state["started"] = (timezone.now() - datetime.timedelta(minutes=10)).isoformat()
        round_.save()
        self.assertTrue(self.answer(round_, {"guess": "Dänemark"})["late"])
        self.assertEqual(self.answer(round_, {"finish": True})["points"], 0)

    def test_sort(self):
        round_ = self.start(self.sort_quiz)
        q = self.question(round_)
        self.assertEqual((q["kind"], q["top_label"], q["bottom_label"]), ("sort", "mehr", "weniger"))
        reference = [i for i in q["items"] if i["reference"]]
        self.assertEqual(reference[0]["value"], "83 Mio.")
        self.assertTrue(all("value" not in i for i in q["items"] if not i["reference"]))
        keys = {i["name"]: i["key"] for i in q["items"]}
        right = [keys[n] for n in ["USA", "Deutschland", "Frankreich", "Luxemburg"]]
        result = self.answer(round_, {"order": right})
        self.assertEqual((result["points"], result["right"], result["pairs"]), (10, 6, 6))
        self.assertEqual([i["name"] for i in result["solution"]], ["USA", "Deutschland", "Frankreich", "Luxemburg"])
        self.assertEqual(result["solution"][3]["value"], "0,6 Mio.")

    def test_sort_scores_pairs(self):
        round_ = self.start(self.sort_quiz)
        keys = {i["name"]: i["key"] for i in self.question(round_)["items"]}
        self.answer(round_, {"order": [keys["USA"]]}, status=409)  # not all elements
        swapped = [keys[n] for n in ["Deutschland", "USA", "Frankreich", "Luxemburg"]]
        result = self.answer(round_, {"order": swapped})
        self.assertEqual((result["right"], result["points"]), (5, 8))
        self.assertEqual(result["placed"], [False, False, True, True])


class HintTests(PlayFixtures, TestCase):
    def solution_index(self, q):
        return q["options"].index(Hints.objects.get(pk=q["element"]).solution)

    def test_the_first_hint_is_worth_everything(self):
        round_ = self.start(self.hint_quiz, length=0)
        q = self.question(round_)
        self.assertEqual((q["kind"], q["total_hints"], q["points_now"]), ("hint", 10, 10))
        self.assertEqual(len(q["hints"]), 1)
        self.assertEqual(sorted(q["options"]), ["Messi", "Müller", "Ronaldo"])
        result = self.answer(round_, {"choice": self.solution_index(q)})
        self.assertEqual((result["correct"], result["points"], result["shown"]), (True, 10, 1))
        self.assertEqual(len(result["hints"]), 10)  # all of them afterwards

    def test_every_hint_costs_a_point(self):
        round_ = self.start(self.hint_quiz)
        q = self.question(round_)
        for shown in range(2, 5):
            more = self.answer(round_, {"more": True})
            self.assertEqual((len(more["hints"]), more["points_now"]), (shown, 11 - shown))
        self.assertEqual(len(self.question(round_)["hints"]), 4)  # survives a reload
        result = self.answer(round_, {"choice": self.solution_index(q)})
        self.assertEqual(result["points"], 7)

    def test_all_hints_still_one_point_and_wrong_is_none(self):
        round_ = self.start(self.hint_quiz)
        q = self.question(round_)
        for _ in range(12):
            more = self.answer(round_, {"more": True})
        self.assertEqual((len(more["hints"]), more["points_now"]), (10, 1))
        wrong = (self.solution_index(q) + 1) % 3
        self.assertEqual(self.answer(round_, {"choice": wrong})["points"], 0)

    def test_page_shows_description_and_rules(self):
        Category.objects.filter(pk=self.hint_quiz.pk).update(description_de="Berühmte Fußballer")
        page = self.client.get(reverse("play:round", args=[self.start(self.hint_quiz).token]))
        self.assertContains(page, 'id="quiz-description"')
        self.assertContains(page, "Berühmte Fußballer")
        self.assertContains(page, 'id="play-rules"')
        self.assertContains(page, 'id="play-stage"', count=1)
        other = self.client.get(reverse("play:round", args=[self.start(self.capitals).token]))
        self.assertNotContains(other, 'id="play-rules"')
        self.assertContains(other, 'id="play-stage"', count=1)

    def test_only_the_hints_shown_reach_the_browser(self):
        round_ = self.start(self.hint_quiz)
        q = self.question(round_)
        solution = Hints.objects.get(pk=q["element"]).solution
        self.assertNotIn(f"{solution} 2", json.dumps(q))


class LeaderboardTests(PlayFixtures, TestCase):
    def finished(self, user, score, count=3, seconds=60, category=None, days_ago=0):
        end = timezone.now() - datetime.timedelta(days=days_ago)
        round_ = PlayRound.objects.create(category=category or self.capitals, user=user, kind="choice",
                                          element_ids=list(range(count)), position=count, score=score,
                                          max_score=10 * count, finished_at=end)
        PlayRound.objects.filter(pk=round_.pk).update(started_at=end - datetime.timedelta(seconds=seconds))
        round_.refresh_from_db()
        return round_

    def test_order_and_best_per_person(self):
        carla = User.objects.create_user("carla", password="pw")
        self.finished(self.player, 20)
        best = self.finished(self.player, 30, seconds=90)
        self.finished(self.author, 30, seconds=40)
        self.finished(carla, 20, seconds=10)
        top, everyone = play.leaderboard(self.capitals)
        self.assertEqual([(e["name"], e["percent"]) for e in top],
                         [("autorin", 100), ("spieler", 100), ("carla", 67)])
        self.assertEqual(top[1]["round"], best)
        self.assertEqual(len(everyone), 3)

    def test_short_rounds_do_not_count(self):
        self.assertEqual(play.ranked_length(self.capitals), 3)  # fewer questions than 10
        self.finished(self.player, 10, count=1)
        self.assertEqual(play.leaderboard(self.capitals)[0], [])

    def test_display_name_and_own_entry_outside_the_top(self):
        from quizliga.models import QuizCosmetics

        QuizCosmetics.objects.create(user=self.author, display_name="Quizqueen")
        self.finished(self.author, 30)
        self.finished(self.player, 10)
        top, own = play.standing(self.capitals, self.player, limit=1)
        self.assertEqual(top[0]["name"], "Quizqueen")
        self.assertEqual((own["place"], own["name"]), (2, "spieler"))

    def test_pages(self):
        round_ = self.finished(self.player, 30)
        self.client.force_login(self.player)
        page = self.client.get(reverse("play:quiz", args=[self.capitals.pk]))
        self.assertContains(page, 'id="leaderboard"')
        self.assertContains(page, "100 %")
        session = self.client.session
        result = self.client.get(reverse("play:round", args=[round_.token]))
        self.assertContains(result, 'id="place"')
        self.assertContains(result, "Platz 1")
        self.assertContains(result, 'id="share"')
        self.assertContains(result, f"http://testserver{reverse('play:quiz', args=[self.capitals.pk])}")

    def test_catalog_by_popularity(self):
        for _ in range(2):
            self.finished(self.player, 10, category=self.eyes)
        page = self.client.get(reverse("play:catalog"), {"sortierung": "beliebt"}).content.decode()
        self.assertLess(page.index("Promi-Augen"), page.index("Hauptstädte"))
        self.assertIn("2-mal gespielt", page)
        page = self.client.get(reverse("play:catalog"), {"sortierung": "name"}).content.decode()
        self.assertLess(page.index("Einwohner"), page.index("Promi-Augen"))


class QuizOfTheDayTests(PlayFixtures, TestCase):
    def test_same_all_day_and_changing(self):
        day = datetime.date(2027, 1, 1)
        chosen = play.quiz_of_the_day(day)
        self.assertEqual(chosen, play.quiz_of_the_day(day))
        self.assertIsNotNone(play.playable(chosen, self.client.get("/").wsgi_request.user))
        week = {play.quiz_of_the_day(day + datetime.timedelta(days=n)) for n in range(14)}
        self.assertGreater(len(week), 1)
        self.assertNotIn(self.sound_quiz, week)
        self.assertNotIn(self.draft, week)

    def test_start_page(self):
        page = self.client.get(reverse("home"))
        self.assertContains(page, 'id="quiz-of-the-day"')
        self.assertContains(page, 'id="play-featured"')
