from django.test import TestCase
from django.urls import reverse

from avatars import services as shared
from avatars.models import AvatarProfile, AvatarStyle
from gameFiles.tests.helpers import QuizFixtures
from quizliga.avatar import CONTEXT

LOOK = {"hair": "afro", "hair_color": "pink", "skin": "s3", "build": "belly", "headwear": "none",
        "glasses": "none", "eye_color": "green", "species": "human"}


class AvatarEditorTests(QuizFixtures, TestCase):
    url = reverse("quizliga:avatar-edit")

    def setUp(self):
        self.anna = self.users["anna"]
        self.client.force_login(self.anna)

    def test_editor_renders(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Aussehen")
        self.assertContains(response, "<svg")
        self.assertNotContains(response, "Smoking")  # not in the wardrobe: not offered

    def test_save_stores_shared_look_and_quiz_outfit(self):
        response = self.client.post(self.url, {**LOOK, "top": "noxt_shirt", "number": "7", "share_look": "1"})
        self.assertRedirects(response, reverse("quizliga:me"), target_status_code=302)
        self.assertEqual(AvatarProfile.objects.get(user=self.anna).look["hair"], "afro")
        style = AvatarStyle.objects.get(user=self.anna)
        self.assertEqual((style.context, style.outfit["number"], style.look), (CONTEXT, 7, None))

    def test_own_look_leaves_the_kickerliga_alone(self):
        shared.save_look(self.anna, {"hair": "mohawk"})
        self.assertContains(self.client.get(self.url), 'id="shareLook" checked')
        self.client.post(self.url, {**LOOK, "top": "noxt_shirt"})  # switch off
        self.assertEqual(shared.config_for(self.anna, CONTEXT)["hair"], "afro")
        self.assertEqual(shared.look_of(self.anna, "kicker")["hair"], "mohawk")
        self.assertNotContains(self.client.get(self.url), 'id="shareLook" checked')
        shared.save_look(self.anna, {"hair": "bun"}, "kicker")  # changed in the Kickerliga
        self.assertEqual(shared.config_for(self.anna, CONTEXT)["hair"], "afro")
        self.client.post(self.url, {**LOOK, "hair": "bald", "share_look": "1"})  # share again
        self.assertEqual(shared.look_of(self.anna, "kicker")["hair"], "bald")

    def test_pieces_need_the_wardrobe(self):
        self.client.post(self.url, {**LOOK, "top": "tux"})
        self.assertEqual(shared.config_for(self.anna, CONTEXT)["top"], "noxt_shirt")  # ignored: not owned
        shared.add_to_wardrobe(self.anna, "top:tux", "kicker_shop")
        self.assertContains(self.client.get(self.url), "Smoking")
        self.client.post(self.url, {**LOOK, "top": "tux"})
        self.assertEqual(shared.config_for(self.anna, CONTEXT)["top"], "tux")

    def test_animals_need_the_wardrobe(self):
        self.client.post(self.url, {**LOOK, "species": "panda"})
        self.assertEqual(shared.config_for(self.anna, CONTEXT)["species"], "human")
        shared.add_to_wardrobe(self.anna, "species:panda", "kicker_shop")
        self.client.post(self.url, {**LOOK, "species": "panda"})
        self.assertEqual(shared.config_for(self.anna, CONTEXT)["species"], "panda")

    def test_preview_falls_back_for_pieces_not_owned(self):
        preview = reverse("quizliga:avatar-preview")
        tux = self.client.get(preview, {"top": "tux", "view": "full"}).content
        plain = self.client.get(preview, {"view": "full"}).content
        self.assertEqual(tux, plain)
        self.assertEqual(self.client.get(preview)["Content-Type"], "image/svg+xml")

    def test_look_from_the_kickerliga_is_used(self):
        shared.save_look(self.anna, {"hair": "mohawk"})
        shared.save_outfit(self.anna, "kicker", {"top": "jersey"})
        config = shared.config_for(self.anna, CONTEXT)
        self.assertEqual(config["hair"], "mohawk")
        self.assertEqual(config["top"], "noxt_shirt")  # the Kickerliga outfit stays there

    def test_remove_only_in_the_quiz(self):
        shared.save_look(self.anna, LOOK)
        self.client.post(self.url, {"remove": "1"})
        self.assertIsNone(shared.config_for(self.anna, CONTEXT))
        self.assertEqual(shared.look_of(self.anna, "kicker")["hair"], "afro")


class AvatarDisplayTests(QuizFixtures, TestCase):
    def test_avatars_and_initials_on_pages(self):
        shared.save_look(self.users["anna"], {"hair": "afro"})
        result = self.quiz([(9, ["anna"]), (5, ["ben"])])
        self.client.force_login(self.users["ben"])
        response = self.client.get(reverse("gameFiles:quiz-result-detail", args=[result.pk]))
        self.assertContains(response, 'class="ql-avatar ql-avatar-sm" aria-hidden="true"><svg')
        self.assertContains(response, 'aria-hidden="true">B</span>')  # ben: initials
        response = self.client.get(reverse("gameFiles:leaderboard") + "?tab=klassisch")
        self.assertIn(self.users["anna"].pk, response.context["portraits"])

    def test_profile_shows_figure_and_edit_link(self):
        shared.save_look(self.users["anna"], {"hair": "afro"})
        self.client.force_login(self.users["anna"])
        response = self.client.get(reverse("quizliga:profile", args=[self.users["anna"].pk]))
        self.assertContains(response, "Avatar ändern")
        self.assertContains(response, 'class="ql-figure"><svg')
        self.client.force_login(self.users["ben"])
        response = self.client.get(reverse("quizliga:profile", args=[self.users["ben"].pk]))
        self.assertContains(response, "Avatar bauen")
