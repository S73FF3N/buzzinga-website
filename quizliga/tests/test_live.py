import json

from django.test import TestCase
from django.urls import reverse

from gameFiles.models import (Category, GameType, QuizGameResult, Sort, SortElement, WhoKnowsMore,
                              WhoKnowsMoreElement)
from gameFiles.tests.helpers import QuizFixtures
from quizliga.models import LiveGame, QuizPlan
from quizliga.services import live


class LiveFixtures(QuizFixtures):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.lists = GameType.objects.create(pk=5, name_de="Wer weiß mehr?")
        cls.sort = GameType.objects.get(pk=6)
        author = cls.admin

        cls.list_quiz = Category.objects.create(name_de="Listen", game_type=cls.lists, description_de="-",
                                                private=False, created_by=author)
        for title, answers in [("Länder mit D", ["Dänemark", "Deutschland", "Dominica"]),
                               ("Farben", ["Rot", "Grün", "Blau", "Gelb"])]:
            element = WhoKnowsMore.objects.create(category=cls.list_quiz, solution=title, difficulty=3,
                                                  private_new=False, created_by=author)
            for answer in answers:
                WhoKnowsMoreElement.objects.create(category_element=element, answer=answer)

        cls.sort_quiz = Category.objects.create(name_de="Einwohner", game_type=cls.sort, description_de="-",
                                                private=False, created_by=author)
        element = Sort.objects.create(category=cls.sort_quiz, solution="Einwohner", difficulty=3, private_new=False,
                                      created_by=author, unit="Mio.", reference_name="Deutschland",
                                      reference_value=83)
        for name, value in [("Frankreich", 68), ("Luxemburg", 0.6), ("USA", 335)]:
            SortElement.objects.create(category_element=element, name=name, value=value)

        cls.own_draft = Category.objects.create(name_de="Mein Entwurf", game_type=cls.lists, description_de="-",
                                                private=True, created_by=cls.qm)
        element = WhoKnowsMore.objects.create(category=cls.own_draft, solution="Planeten", difficulty=3,
                                              created_by=cls.qm)
        WhoKnowsMoreElement.objects.create(category_element=element, answer="Mars")
        cls.other_draft = Category.objects.create(name_de="Fremder Entwurf", game_type=cls.lists, description_de="-",
                                                  private=True, created_by=cls.users["anna"])
        element = WhoKnowsMore.objects.create(category=cls.other_draft, solution="Monde", difficulty=3,
                                              created_by=cls.users["anna"])
        WhoKnowsMoreElement.objects.create(category_element=element, answer="Io")

    def start(self, category=None, teams=(["anna"], ["ben"], ["carla"]), target=10, plan=None):
        return live.start(organization=self.org, competition=self.group, quizmaster=self.qm,
                          category=category or self.list_quiz, target_score=target, plan=plan,
                          teams=[{"name": f"T{i}", "members": [self.users[n].pk for n in names]}
                                 for i, names in enumerate(teams, start=1)])

    def answer_number(self, game, text):
        return next(a["n"] for a in game.state["board"]["answers"] if a["text"] == text)

    def element_number(self, game, name):
        return next(e["n"] for e in game.state["board"]["elements"] if e["name"] == name)


class WhoKnowsMoreTests(LiveFixtures, TestCase):
    def play_round(self, game, title):
        """Start rounds until the one with ``title`` is on (the order is random)."""
        game = live.act(game, "next")
        while game.state["board"]["title"] != title:
            game.state["phase"] = live.BETWEEN  # skip it
            game.position += 1
            game.save()
            game = live.act(game, "next")
        return live.act(game, "go")

    def test_turns_go_round_and_the_last_team_left_gets_the_point(self):
        game = self.play_round(self.start(), "Länder mit D")
        self.assertEqual((game.state["phase"], game.state["turn"]), (live.TURN, 0))

        game = live.act(game, "found", {"answer": self.answer_number(game, "Deutschland")})
        self.assertEqual(game.state["turn"], 1)
        self.assertEqual(game.state["message"], "Richtig!")
        game = live.act(game, "wrong")
        self.assertEqual(game.state["active"], [True, False, True])
        self.assertEqual(game.state["turn"], 2)
        game = live.act(game, "wrong")

        self.assertEqual(game.state["phase"], live.ROUND_OVER)
        self.assertEqual(game.scores, [1, 0, 0])
        self.assertEqual(game.state["round_winners"], [0])

    def test_all_found_gives_every_team_still_in_a_point(self):
        game = self.play_round(self.start(), "Länder mit D")
        game = live.act(game, "wrong")  # T1 out
        for text in ["Dänemark", "Deutschland", "Dominica"]:
            game = live.act(game, "found", {"answer": self.answer_number(game, text)})
        self.assertEqual(game.state["phase"], live.ROUND_OVER)
        self.assertEqual(game.scores, [0, 1, 1])
        self.assertEqual(game.state["message"], "Alles gelöst!")

    def test_an_answer_counts_once(self):
        game = self.play_round(self.start(), "Länder mit D")
        n = self.answer_number(game, "Dänemark")
        game = live.act(game, "found", {"answer": n})
        with self.assertRaisesMessage(live.LiveError, "Schon gelöst!"):
            live.act(game, "found", {"answer": n})
        with self.assertRaises(live.LiveError):
            live.act(game, "found", {"answer": 99})

    def test_actions_must_fit_the_phase(self):
        game = live.act(self.start(), "next")
        self.assertEqual(game.state["phase"], live.READY)
        with self.assertRaises(live.LiveError):
            live.act(game, "wrong")  # the clock has not started

    def test_the_game_ends_at_the_points_to_win_and_saves_the_result(self):
        game = self.play_round(self.start(target=1), "Länder mit D")
        game = live.act(game, "wrong")
        game = live.act(game, "wrong")
        game = live.act(game, "next")

        self.assertEqual(game.status, LiveGame.FINISHED)
        self.assertEqual(game.state["phase"], live.GAME_OVER)
        result = game.result
        self.assertEqual(result.status, QuizGameResult.CONFIRMED)  # entered by the quizmaster
        self.assertEqual((result.quizmaster, result.created_by, result.category_ref), (self.qm, self.qm, self.list_quiz))
        self.assertEqual(result.game_type_id, 5)
        teams = result.team_list()
        self.assertEqual([(t.name, t.points) for t in teams], [("T1", 0), ("T2", 0), ("T3", 1)])
        self.assertEqual(list(teams[2].members.all()), [self.users["carla"]])
        with self.assertRaises(live.LiveError):
            live.act(game, "undo")

    def test_the_game_ends_after_the_last_round(self):
        game = self.start(teams=(["anna"], ["ben"]))
        for _ in range(2):
            game = live.act(game, "next")
            game = live.act(game, "go")
            game = live.act(game, "wrong")
        game = live.act(game, "next")
        self.assertEqual(game.status, LiveGame.FINISHED)
        self.assertEqual(game.position, 2)
        self.assertEqual(sum(game.scores), 2)

    def test_undo(self):
        game = self.play_round(self.start(), "Länder mit D")
        game = live.act(game, "wrong")
        game = live.act(game, "undo")
        self.assertEqual(game.state["active"], [True, True, True])
        self.assertEqual(game.state["turn"], 0)
        game = live.act(game, "wrong")
        game = live.act(game, "wrong")
        game = live.act(game, "undo")
        game = live.act(game, "undo")
        self.assertEqual(game.scores, [0, 0, 0])
        self.assertEqual(game.state["phase"], live.TURN)

    def test_end_early_and_abort(self):
        game = live.act(self.start(), "next")
        with self.assertRaises(live.LiveError):
            live.act(game, "end")  # only between rounds
        game = live.act(game, "go")
        game = live.act(game, "wrong")
        game = live.act(game, "wrong")
        game = live.act(game, "end")
        self.assertEqual(game.status, LiveGame.FINISHED)
        self.assertIsNotNone(game.result_id)

        other = live.act(self.start(), "abort")
        self.assertEqual(other.status, LiveGame.ABORTED)
        self.assertIsNone(other.result_id)

    def test_the_screen_shows_only_found_answers(self):
        game = self.play_round(self.start(), "Länder mit D")
        game = live.act(game, "found", {"answer": self.answer_number(game, "Dominica")})
        screen = live.snapshot(game)
        self.assertEqual([a["text"] for a in screen["board"]["answers"] if a["text"]], ["Dominica"])
        self.assertEqual(screen["board"]["total"], 3)
        self.assertEqual([t["members"] for t in screen["teams"]], [["anna"], ["ben"], ["carla"]])
        master = live.snapshot(game, master=True)
        self.assertEqual(len([a for a in master["board"]["answers"] if a["text"]]), 3)
        game = live.act(game, "wrong")
        game = live.act(game, "wrong")
        self.assertEqual(len([a for a in live.snapshot(game)["board"]["answers"] if a["text"]]), 3)  # revealed


class SortTests(LiveFixtures, TestCase):
    def test_placing(self):
        game = live.act(self.start(self.sort_quiz), "next")
        self.assertEqual((game.state["phase"], game.state["turn"]), (live.TURN, 0))
        france = self.element_number(game, "Frankreich")
        game = live.act(game, "place", {"element": france, "slot": 2})  # below Deutschland
        self.assertEqual(game.state["turn"], 1)
        self.assertEqual(game.state["board"]["sorted"], [0, france])

        usa = self.element_number(game, "USA")
        game = live.act(game, "place", {"element": usa, "slot": 3})  # wrong: USA is on top
        self.assertEqual(game.state["active"], [True, False, True])
        self.assertIn(usa, game.state["board"]["pool"])
        self.assertEqual(game.state["message"], "Falsch: USA")
        self.assertEqual(game.state["turn"], 2)

        game = live.act(game, "place", {"element": usa, "slot": 1})
        lux = self.element_number(game, "Luxemburg")
        game = live.act(game, "place", {"element": lux, "slot": 4})
        self.assertEqual(game.state["phase"], live.ROUND_OVER)
        self.assertEqual(game.scores, [1, 0, 1])
        screen = live.snapshot(game)
        self.assertEqual([i["name"] for i in screen["board"]["solution"]],
                         ["USA", "Deutschland", "Frankreich", "Luxemburg"])
        self.assertEqual(screen["board"]["solution"][0]["value"], "335 Mio.")

    def test_no_answer_and_last_team_left(self):
        game = live.act(self.start(self.sort_quiz, teams=(["anna"], ["ben"])), "next")
        game = live.act(game, "wrong")
        self.assertEqual(game.state["phase"], live.ROUND_OVER)
        self.assertEqual(game.scores, [0, 1])

    def test_values_stay_hidden_until_the_end_of_the_round(self):
        game = live.act(self.start(self.sort_quiz), "next")
        game = live.act(game, "place", {"element": self.element_number(game, "Frankreich"), "slot": 2})
        for view in (live.snapshot(game), live.snapshot(game, master=True)):
            self.assertNotIn("solution", view["board"])
            self.assertTrue(all("value" not in i for i in view["board"]["sorted"] + view["board"]["pool"]))

    def test_invalid_input(self):
        game = live.act(self.start(self.sort_quiz), "next")
        with self.assertRaises(live.LiveError):
            live.act(game, "place", {"element": 9, "slot": 1})
        with self.assertRaises(live.LiveError):
            live.act(game, "place", {"element": 1, "slot": 5})
        with self.assertRaises(live.LiveError):
            live.act(game, "found", {"answer": 1})

    def test_valid_placement(self):
        self.assertTrue(live.is_valid_placement([10, 5], 7, 2))
        self.assertTrue(live.is_valid_placement([10, 5], 5, 3))  # equal neighbours count as right
        self.assertFalse(live.is_valid_placement([10, 5], 7, 1))
        self.assertTrue(live.is_valid_placement([1, 5], 3, 2, descending=False))


class MemberNameTests(LiveFixtures, TestCase):
    def test_players_are_shown_below_the_team_name_with_their_display_names(self):
        from quizliga.names import set_display_name

        set_display_name(self.users["ben"], "Benni")
        game = self.start(teams=(["carla", "anna"], ["ben", "dirk"]))
        teams = live.snapshot(game)["teams"]
        self.assertEqual([t["members"] for t in teams], [["anna", "carla"], ["Benni", "dirk"]])


class LivePageTests(LiveFixtures, TestCase):
    def setup_data(self, category, teams=(["anna", "ben"], ["carla", "dirk"]), **extra):
        data = {"competition": self.group.pk, "category": category.pk, "target_score": 3,
                "teams-TOTAL_FORMS": str(len(teams)), "teams-INITIAL_FORMS": "0",
                "teams-MIN_NUM_FORMS": "0", "teams-MAX_NUM_FORMS": "8"}
        for i, names in enumerate(teams):
            data[f"teams-{i}-name"] = f"Team {names[0]}"
            data[f"teams-{i}-members"] = [self.users[n].pk for n in names]
        data.update(extra)
        return data

    def test_quizmaster_starts_a_game(self):
        self.client.force_login(self.qm)
        page = self.client.get(reverse("quizliga:live-new"))
        self.assertContains(page, "Live-Quiz starten")
        self.assertContains(page, "Mein Entwurf (Entwurf)")
        self.assertNotContains(page, "Fremder Entwurf")
        self.assertNotContains(page, "Flaggen")  # not playable live

        response = self.client.post(reverse("quizliga:live-new"), self.setup_data(self.sort_quiz))
        game = LiveGame.objects.get()
        self.assertRedirects(response, reverse("quizliga:live", args=[game.token]))
        self.assertEqual((game.quizmaster, game.competition, game.target_score), (self.qm, self.group, 3))
        self.assertEqual([t["name"] for t in game.teams], ["Team anna", "Team carla"])
        page = self.client.get(reverse("quizliga:live", args=[game.token]))
        self.assertContains(page, 'data-master="1"')
        self.assertContains(page, "js/live.js")

    def test_own_draft_yes_foreign_draft_no(self):
        self.client.force_login(self.qm)
        self.client.post(reverse("quizliga:live-new"), self.setup_data(self.own_draft))
        self.assertEqual(LiveGame.objects.get().category, self.own_draft)
        response = self.client.post(reverse("quizliga:live-new"), self.setup_data(self.other_draft))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(LiveGame.objects.count(), 1)

    def test_team_rules(self):
        self.client.force_login(self.qm)
        for teams, error in [((["anna", "quizmaster"], ["ben"]), "ist Quizmaster"),
                             ((["anna"], ["anna"]), "steht in zwei Teams"),
                             ((["anna"],), "mindestens 2 Teams")]:
            response = self.client.post(reverse("quizliga:live-new"), self.setup_data(self.list_quiz, teams))
            self.assertContains(response, error)
        self.assertFalse(LiveGame.objects.exists())

    def test_others_see_the_screen_and_cannot_act(self):
        game = self.start()
        live.act(game, "next")
        self.client.force_login(self.users["emil"])
        self.assertRedirects(self.client.get(reverse("quizliga:live", args=[game.token])),
                             reverse("quizliga:live-screen", args=[game.token]))
        page = self.client.get(reverse("quizliga:live-screen", args=[game.token]))
        self.assertContains(page, 'data-master="0"')
        # the screen fills the window without scrolling: no navigation, boxes that live.js fits
        self.assertNotContains(page, "bz-tabbar")
        self.assertContains(page, "overflow: hidden")
        self.assertContains(page, 'id="live-board-box"')
        self.assertContains(page, 'id="live-side-box"')
        state = self.client.get(reverse("quizliga:live-state", args=[game.token])).json()
        self.assertEqual(state["phase"], live.READY)
        self.assertTrue(all(a["text"] is None for a in state["board"]["answers"]))
        self.assertNotIn("can_undo", state)
        response = self.client.post(reverse("quizliga:live-action", args=[game.token]),
                                    json.dumps({"action": "go"}), content_type="application/json")
        self.assertEqual(response.status_code, 404)

    def test_actions_over_http(self):
        game = self.start()
        self.client.force_login(self.qm)
        url = reverse("quizliga:live-action", args=[game.token])
        post = lambda payload: self.client.post(url, json.dumps(payload), content_type="application/json")  # noqa: E731
        self.assertEqual(post({"action": "next"}).json()["phase"], live.READY)
        state = post({"action": "go"}).json()
        self.assertEqual(state["turn"], 0)
        self.assertEqual(state["turn_left"], 30)
        self.assertTrue(all(a["text"] for a in state["board"]["answers"]))  # the quizmaster sees all
        response = post({"action": "found", "answer": 99})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"], "Diese Antwort gibt es nicht.")
        self.assertEqual(post({"action": "nonsense"}).status_code, 409)
        # the quizmaster's own screen tab gets the screen view
        screen = self.client.get(reverse("quizliga:live-state", args=[game.token]) + "?screen=1").json()
        self.assertTrue(all(a["text"] is None for a in screen["board"]["answers"]))

    def test_other_organisations_do_not_see_it(self):
        from django.contrib.auth.models import User
        from organizations.models import BUZZINGA, Membership, OrgApp, Organization

        other = Organization.objects.create(name="Andere", slug="andere")
        OrgApp.objects.create(organization=other, app=BUZZINGA)
        stranger = User.objects.create_user("fremd", password="pw")
        Membership.objects.create(user=stranger, organization=other)
        game = self.start()
        self.client.force_login(stranger)
        self.assertEqual(self.client.get(reverse("quizliga:live-screen", args=[game.token])).status_code, 404)
        self.assertEqual(self.client.get(reverse("quizliga:live-state", args=[game.token])).status_code, 404)

    def test_from_a_plan_the_result_is_linked(self):
        plan = QuizPlan.objects.create(created_by=self.users["anna"], organization=self.org, fair=False, teams=[
            {"name": "A", "members": [self.users["anna"].pk], "chance": 0.5},
            {"name": "B", "members": [self.users["ben"].pk], "chance": 0.5}])
        self.client.force_login(self.qm)
        page = self.client.get(reverse("quizliga:live-new") + f"?plan={plan.pk}")
        self.assertContains(page, "Teams aus den festgelegten Teams")
        response = self.client.post(reverse("quizliga:live-new"), self.setup_data(
            self.sort_quiz, (["anna"], ["ben"]), plan=str(plan.pk), target_score=1))
        game = LiveGame.objects.get()
        self.assertEqual(game.plan, plan)
        self.assertEqual(response.status_code, 302)
        game = live.act(game, "next")
        game = live.act(game, "wrong")
        game = live.act(game, "next")
        plan.refresh_from_db()
        self.assertEqual(plan.result, game.result)

    def test_overview_lists_running_games(self):
        game = self.start()
        self.client.force_login(self.users["emil"])
        page = self.client.get(reverse("quizliga:overview"))
        self.assertContains(page, "Läuft gerade")
        self.assertContains(page, reverse("quizliga:live-screen", args=[game.token]))
        self.assertNotContains(page, reverse("quizliga:live", args=[game.token]) + '"')
        live.act(game, "abort")
        self.assertNotContains(self.client.get(reverse("quizliga:overview")), "Läuft gerade")
