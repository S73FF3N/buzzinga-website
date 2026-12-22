from django.test import TestCase
from django.urls import reverse

from gameFiles.tests.helpers import QuizFixtures
from quizliga import names
from quizliga.avatar import portraits


class DisplayNameTests(QuizFixtures, TestCase):
    def setUp(self):
        self.anna = self.users["anna"]

    def test_set_and_remove(self):
        self.assertEqual(names.set_display_name(self.anna, "  Quiz   Queen "), "Quiz Queen")
        self.assertEqual(names.name_of(self.anna), "Quiz Queen")
        self.assertEqual(names.names_for([self.anna, self.users["ben"]]),
                         {self.anna.pk: "Quiz Queen", self.users["ben"].pk: "ben"})
        self.assertEqual(names.set_display_name(self.anna, ""), "anna")
        self.assertEqual(names.name_of(self.anna), "anna")

    def test_rules(self):
        for bad in ("x", "y" * 31, "!!!"):
            with self.assertRaises(names.DisplayNameError):
                names.set_display_name(self.anna, bad)
        with self.assertRaisesMessage(names.DisplayNameError, "gibt es schon"):
            names.set_display_name(self.anna, "BEN")  # someone else's username
        names.set_display_name(self.users["ben"], "Brain")
        with self.assertRaisesMessage(names.DisplayNameError, "gibt es schon"):
            names.set_display_name(self.anna, "brain")
        self.assertEqual(names.set_display_name(self.anna, "anna"), "anna")  # own username is fine

    def test_shown_on_pages_with_username_as_hint(self):
        names.set_display_name(self.anna, "Quiz Queen")
        result = self.quiz([(9, ["anna"]), (5, ["ben"])])
        self.client.force_login(self.users["ben"])
        response = self.client.get(reverse("gameFiles:quiz-result-detail", args=[result.pk]))
        self.assertContains(response, 'title="@anna">Quiz Queen</span>')
        self.assertEqual(portraits([self.anna])[self.anna.pk]["name"], "Quiz Queen")
        profile = self.client.get(reverse("quizliga:profile", args=[self.anna.pk]))
        self.assertContains(profile, "@anna")
        self.assertNotContains(profile, "Name ändern")  # not on someone else's profile

    def test_change_on_own_profile(self):
        self.client.force_login(self.anna)
        self.assertContains(self.client.get(reverse("quizliga:me"), follow=True), "Name ändern")
        self.client.post(reverse("quizliga:name"), {"name": "Ratefuchs Anna"})
        self.assertEqual(names.name_of(self.anna), "Ratefuchs Anna")
        response = self.client.post(reverse("quizliga:name"), {"name": "ben"}, follow=True)
        self.assertContains(response, "gibt es schon")

    def test_player_search_finds_display_names(self):
        names.set_display_name(self.anna, "Quiz Queen")
        self.client.force_login(self.users["ben"])
        data = self.client.get(reverse("gameFiles:user-autocomplete"), {"q": "queen"}).json()
        self.assertEqual([r["text"] for r in data["results"]], ["Quiz Queen (anna)"])
