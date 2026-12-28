"""Bereich Erstellen: who may change what, the quiz editor, handing in and publishing, Probespiel."""

import json

from django.contrib.auth.models import Permission, User
from django.test import TestCase
from django.urls import reverse

from gameFiles.models import Category, GameType, PlayRound, Question
from gameFiles.services import editor, play


def question(category, solution, user, private=True, options=("Lyon", "Bonn", "Genf")):
    return Question.objects.create(category=category, solution=solution, difficulty=3, private_new=private,
                                   quiz_question=f"Was ist {solution}?", option1=options[0], option2=options[1],
                                   option3=options[2], created_by=user)


class EditorFixtures:
    @classmethod
    def setUpTestData(cls):
        cls.mc = GameType.objects.create(pk=4, name_de="Multiple Choice")
        cls.author = User.objects.create_user("autorin", password="pw")
        cls.other = User.objects.create_user("andere", password="pw")
        cls.redaktion = User.objects.create_user("redaktion", password="pw")
        cls.redaktion.user_permissions.add(Permission.objects.get(codename="can_change_private"))
        cls.draft = Category.objects.create(name_de="Hauptstädte", game_type=cls.mc, created_by=cls.author,
                                            description_de="Hauptstädte Europas", private=True)
        cls.cities = ["Paris", "Rom", "Madrid", "Oslo", "Wien"]
        for city in cls.cities[:4]:
            question(cls.draft, city, cls.author)
        cls.public = Category.objects.create(name_de="Flüsse", game_type=cls.mc, created_by=cls.author,
                                             description_de="Flüsse der Welt", private=False)
        cls.rhine = question(cls.public, "Rhein", cls.author, private=False)

    def question_data(self, category, solution="Bern"):
        return {"category": category.pk, "solution": solution, "quiz_question": "Hauptstadt der Schweiz?",
                "option1": "Zürich", "option2": "Basel", "option3": "Genf", "difficulty": 3}


class PermissionTests(EditorFixtures, TestCase):
    def test_others_cannot_change_or_delete(self):
        self.client.force_login(self.other)
        paris = Question.objects.get(solution="Paris")
        for url in [reverse("gamefiles:category-edit", args=[self.draft.pk]),
                    reverse("gamefiles:question-edit", args=[paris.pk]),
                    reverse("create:editor", args=[self.draft.pk])]:
            self.assertEqual(self.client.get(url).status_code, 404, url)
        response = self.client.post(reverse("gamefiles:question-edit", args=[paris.pk]),
                                    {**self.question_data(self.draft, "Gehackt")})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client.post(reverse("gamefiles:question-delete", args=[paris.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("gamefiles:category-delete", args=[self.draft.pk])).status_code, 404)
        self.assertTrue(Question.objects.filter(solution="Paris").exists())
        self.assertTrue(Category.objects.filter(pk=self.draft.pk).exists())

    def test_only_the_author_changes_the_redaktion_reviews(self):
        paris = Question.objects.get(solution="Paris")
        self.client.force_login(self.redaktion)
        self.assertEqual(self.client.get(reverse("gamefiles:question-edit", args=[paris.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("gamefiles:category-edit", args=[self.draft.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("gamefiles:question-delete", args=[paris.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("gamefiles:category-delete", args=[self.draft.pk])).status_code, 404)
        page = self.client.get(reverse("create:editor", args=[self.draft.pk]))  # to check and publish
        self.assertContains(page, 'id="review-only"')
        self.assertNotContains(page, 'id="quiz-settings"')
        self.assertNotContains(page, 'id="quiz-delete"')
        self.assertNotContains(page, 'id="question-add"')
        self.assertNotContains(page, reverse("gamefiles:question-edit", args=[paris.pk]))
        self.assertNotContains(self.client.get(reverse("play:quiz", args=[self.draft.pk])), 'id="quiz-edit"')

        self.client.force_login(self.author)
        self.assertEqual(self.client.get(reverse("gamefiles:question-edit", args=[paris.pk])).status_code, 200)
        page = self.client.get(reverse("create:editor", args=[self.draft.pk]))
        self.assertContains(page, 'id="quiz-settings"')
        self.assertNotContains(page, 'id="review-only"')
        self.assertContains(self.client.get(reverse("play:quiz", args=[self.draft.pk])), 'id="quiz-edit"')
        response = self.client.post(reverse("gamefiles:question-delete", args=[paris.pk]))
        self.assertRedirects(response, reverse("create:editor", args=[self.draft.pk]), fetch_redirect_response=False)
        self.assertFalse(Question.objects.filter(pk=paris.pk).exists())

    def test_no_questions_into_someone_elses_draft(self):
        self.client.force_login(self.other)
        response = self.client.post(reverse("gamefiles:question-create"), self.question_data(self.draft))
        self.assertEqual(response.status_code, 200)  # form error, nothing saved
        self.assertFalse(Question.objects.filter(solution="Bern").exists())

    def test_contributions_to_a_published_quiz_wait_for_the_redaktion(self):
        self.client.force_login(self.other)
        response = self.client.post(reverse("gamefiles:question-create"), self.question_data(self.public))
        self.assertRedirects(response, reverse("create:my-quizzes"), fetch_redirect_response=False)
        bern = Question.objects.get(solution="Bern")
        self.assertTrue(bern.private_new)
        self.public.refresh_from_db()
        self.assertIsNotNone(self.public.review_requested_at)
        # the contributor may change their own question, not the author's
        self.assertEqual(self.client.get(reverse("gamefiles:question-edit", args=[bern.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("gamefiles:question-edit", args=[self.rhine.pk])).status_code, 404)

    def test_changing_a_published_question_hands_it_in_again(self):
        self.client.force_login(self.author)
        data = {**self.question_data(self.public, "Rhein"), "quiz_question": "Längster Fluss Deutschlands?"}
        response = self.client.post(reverse("gamefiles:question-edit", args=[self.rhine.pk]), data)
        self.assertRedirects(response, reverse("create:editor", args=[self.public.pk]), fetch_redirect_response=False)
        self.rhine.refresh_from_db()
        self.public.refresh_from_db()
        self.assertTrue(self.rhine.private_new)
        self.assertEqual(editor.status(self.public), "published_review")

    def test_the_redaktion_changes_its_own_quizzes_without_review(self):
        own = Category.objects.create(name_de="Seen", game_type=self.mc, created_by=self.redaktion,
                                      description_de="Seen der Welt", private=False)
        lake = question(own, "Bodensee", self.redaktion, private=False)
        self.client.force_login(self.redaktion)
        data = self.question_data(own, "Bodensee")
        self.client.post(reverse("gamefiles:question-edit", args=[lake.pk]), data)
        lake.refresh_from_db()
        self.assertFalse(lake.private_new)
        own.refresh_from_db()
        self.assertIsNone(own.review_requested_at)

    def test_new_quiz_opens_the_editor(self):
        self.client.force_login(self.author)
        response = self.client.post(reverse("gamefiles:category-create"),
                                    {"name_de": "Neu", "game_type": self.mc.pk, "description_de": "Etwas Neues"})
        new = Category.objects.get(name_de="Neu")
        self.assertRedirects(response, reverse("create:editor", args=[new.pk]), fetch_redirect_response=False)
        self.assertTrue(new.private)

    def test_settings_have_no_private_field_but_as_of_and_source(self):
        """Publishing happens only through the action "Veröffentlichen"; Stand and Quelle are optional."""
        for user in (self.author, self.redaktion):
            self.client.force_login(user)
            form = self.client.get(reverse("gamefiles:category-create")).context["form"]
            self.assertNotIn("private", form.fields)
            self.assertFalse(form.fields["as_of"].required)
            self.assertFalse(form.fields["source"].required)
        self.client.force_login(self.author)
        data = {"name_de": "Flüsse", "game_type": self.mc.pk, "description_de": "Flüsse der Welt",
                "private": "", "as_of": "2026-12-01T18:30", "source": "https://de.wikipedia.org/wiki/Fluss"}
        response = self.client.post(reverse("gamefiles:category-edit", args=[self.public.pk]), data)
        self.assertEqual(response.status_code, 302)
        self.public.refresh_from_db()
        self.assertFalse(self.public.private)  # a stray "private" in the request changes nothing
        self.assertEqual(self.public.source, "https://de.wikipedia.org/wiki/Fluss")
        self.assertEqual((self.public.as_of.year, self.public.as_of.month, self.public.as_of.day), (2026, 12, 1))
        page = self.client.get(reverse("play:quiz", args=[self.public.pk]))
        self.assertContains(page, 'id="quiz-meta"')
        self.assertContains(page, "01.12.2026")
        self.assertContains(page, 'href="https://de.wikipedia.org/wiki/Fluss"')
        self.assertNotContains(page, "Beispiele")

    def test_detail_page_without_as_of_and_source(self):
        page = self.client.get(reverse("play:quiz", args=[self.public.pk]))
        self.assertNotContains(page, 'id="quiz-meta"')
        self.assertNotContains(page, "Beispiele")


class PublishTests(EditorFixtures, TestCase):
    def post(self, action, category=None, **extra):
        return self.client.post(reverse("create:editor", args=[(category or self.draft).pk]), {"action": action, **extra})

    def test_checks(self):
        items = editor.checks(self.draft)
        self.assertFalse(editor.ready(self.draft))
        self.assertIn("Mindestens 5 Fragen (jetzt 4)", [i["text"] for i in items if not i["ok"]])
        question(self.draft, "Wien", self.author)
        self.assertTrue(editor.ready(self.draft))
        question(self.draft, "Lyon", self.author, options=("lyon", "Bonn", "Genf"))
        self.assertFalse(editor.ready(self.draft))  # two answers the same

    def test_hand_in_and_publish(self):
        self.client.force_login(self.author)
        page = self.client.get(reverse("create:editor", args=[self.draft.pk]))
        self.assertContains(page, 'id="action-submit"')
        self.assertContains(page, "disabled")
        self.post("submit")
        self.draft.refresh_from_db()
        self.assertIsNone(self.draft.review_requested_at)  # not ready
        question(self.draft, "Wien", self.author)
        self.post("submit")
        self.draft.refresh_from_db()
        self.assertEqual(editor.status(self.draft), "review")
        self.post("publish")  # not the author's to decide
        self.draft.refresh_from_db()
        self.assertTrue(self.draft.private)

        self.client.force_login(self.redaktion)
        self.assertContains(self.client.get(reverse("create:review")), "Hauptstädte")
        self.post("publish")
        self.draft.refresh_from_db()
        self.assertEqual(editor.status(self.draft), "published")
        self.assertFalse(Question.objects.filter(category=self.draft, private_new=True).exists())
        self.assertNotContains(self.client.get(reverse("create:review")), "Hauptstädte")

    def test_withdraw_and_unpublish(self):
        question(self.draft, "Wien", self.author)
        self.client.force_login(self.author)
        self.post("submit")
        self.post("withdraw")
        self.draft.refresh_from_db()
        self.assertEqual(editor.status(self.draft), "draft")
        self.client.force_login(self.redaktion)
        self.post("unpublish", self.public)
        self.public.refresh_from_db()
        self.assertTrue(self.public.private)

    def test_redaktion_shows_and_hides_questions(self):
        self.client.force_login(self.redaktion)
        self.post("hide", self.public, element=self.rhine.pk)
        self.rhine.refresh_from_db()
        self.assertTrue(self.rhine.private_new)
        self.post("show", self.public, element=self.rhine.pk)
        self.rhine.refresh_from_db()
        self.assertFalse(self.rhine.private_new)
        self.client.force_login(self.author)
        self.post("hide", self.public, element=self.rhine.pk)
        self.rhine.refresh_from_db()
        self.assertFalse(self.rhine.private_new)  # only the Redaktion

    def test_review_list_only_for_the_redaktion(self):
        self.client.force_login(self.author)
        self.assertEqual(self.client.get(reverse("create:review")).status_code, 404)

    def test_my_quizzes_shows_status_and_editor(self):
        self.client.force_login(self.author)
        page = self.client.get(reverse("create:my-quizzes"))
        self.assertContains(page, "Entwurf")
        self.assertContains(page, "Veröffentlicht")
        self.assertContains(page, reverse("create:editor", args=[self.draft.pk]))


class ProbespielTests(EditorFixtures, TestCase):
    def test_probespiel_with_waiting_questions_does_not_count(self):
        waiting = question(self.public, "Donau", self.author)
        self.client.force_login(self.author)
        response = self.client.post(reverse("play:start", args=[self.public.pk]), {"probe": "1"})
        round_ = PlayRound.objects.get()
        self.assertTrue(round_.preview)
        self.assertIn(waiting.pk, round_.element_ids)
        while not (q := self.client.get(reverse("play:question", args=[round_.token])).json())["done"]:
            solution = Question.objects.get(pk=q["element"]).solution
            self.client.post(reverse("play:answer", args=[round_.token]),
                             json.dumps({"choice": q["options"].index(solution)}), content_type="application/json")
        page = self.client.get(reverse("play:round", args=[round_.token]))
        self.assertContains(page, 'id="preview-note"')
        self.assertEqual(play.plays_of(self.public), 0)
        self.assertEqual(play.leaderboard(self.public)[0], [])
        self.assertIsNone(play.best_of(self.public, self.author))

    def test_only_editors_may_probe(self):
        self.client.force_login(self.other)
        response = self.client.post(reverse("play:start", args=[self.public.pk]), {"probe": "1"})
        self.assertRedirects(response, reverse("play:quiz", args=[self.public.pk]))
        self.assertFalse(PlayRound.objects.exists())

    def test_editor_offers_it(self):
        self.client.force_login(self.author)
        self.assertContains(self.client.get(reverse("create:editor", args=[self.draft.pk])), 'id="probe"')
