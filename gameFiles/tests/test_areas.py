"""The four areas of Buzzinga (Spielen, Quizliga, Erstellen, Offline) and the redirects from the old addresses."""

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from gameFiles.models import Category, GameType, Question


def question(category, solution, private=False, user=None):
    return Question.objects.create(category=category, solution=solution, difficulty=3, private_new=private,
                                   quiz_question=f"Was ist {solution}?", option1="a", option2="b", option3="c",
                                   created_by=user or category.created_by)


class AreaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.mc = GameType.objects.create(pk=4, name_de="Multiple Choice", logo="list")
        cls.author = User.objects.create_user("autorin", password="pw")
        cls.other = User.objects.create_user("andere", password="pw")
        cls.public = Category.objects.create(name_de="Hauptstädte", game_type=cls.mc, description_de="Europa",
                                             private=False, created_by=cls.author)
        question(cls.public, "Paris")
        question(cls.public, "Geheim", private=True)
        cls.draft = Category.objects.create(name_de="Entwurf Flüsse", game_type=cls.mc, description_de="-",
                                            private=True, created_by=cls.author)
        question(cls.draft, "Rhein")
        cls.empty = Category.objects.create(name_de="Leer", game_type=cls.mc, description_de="-", private=False,
                                            created_by=cls.other)

    # --- Navigation ---------------------------------------------------------------------------------

    def test_four_areas_in_the_menu_in_order(self):
        page = self.client.get(reverse("home")).content.decode()
        positions = [page.index(f'id="nav-{key}"') for key in ("play", "quizliga", "create", "offline")]
        self.assertEqual(positions, sorted(positions))
        for key in ("play", "quizliga", "create", "offline"):
            self.assertIn(f'id="area-{key}"', page)
        self.assertNotIn('id="buzzinga-repo"', page)  # moved into the area Offline

    def test_active_area(self):
        def active(url):
            page = self.client.get(url).content.decode()
            return [key for key in ("play", "quizliga", "create", "offline")
                    if f'nav-link active" aria-current="page" id="nav-{key}"' in page]

        self.assertEqual(active(reverse("play:catalog")), ["play"])
        self.assertEqual(active(reverse("play:quiz", args=[self.public.pk])), ["play"])
        self.assertEqual(active(reverse("offline:instructions")), ["offline"])
        self.assertEqual(active(reverse("offline:solutions")), ["offline"])
        self.assertEqual(active(reverse("quizliga:overview")), ["quizliga"])
        self.assertEqual(active(reverse("create:my-quizzes")), ["create"])
        self.client.force_login(self.author)
        self.assertEqual(active(reverse("gamefiles:category-create")), ["create"])
        self.assertEqual(active(reverse("gamefiles:question-create")), ["create"])
        self.assertEqual(active(reverse("home")), [])

    def test_account_menu(self):
        self.client.force_login(self.author)
        page = self.client.get(reverse("home"))
        self.assertContains(page, 'id="account-menu"')
        self.assertContains(page, 'id="my-quizzes"')
        self.assertContains(page, reverse("accounts:profile", args=["10"]))
        self.assertNotContains(page, 'id="quizliga-me"')  # no organisation with the Quizliga

    # --- Spielen ------------------------------------------------------------------------------------

    def test_catalog_shows_published_quizzes_with_questions(self):
        page = self.client.get(reverse("play:catalog"))
        self.assertContains(page, "Hauptstädte")
        self.assertContains(page, "1 Frage")  # the hidden question does not count
        self.assertNotContains(page, "Entwurf Flüsse")
        self.assertNotContains(page, ">Leer<")

    def test_catalog_filter_and_search(self):
        sort = GameType.objects.get(pk=6)  # Sortieren, from a data migration
        self.assertContains(self.client.get(reverse("play:catalog"), {"spielart": self.mc.pk}), "Hauptstädte")
        self.assertNotContains(self.client.get(reverse("play:catalog"), {"spielart": sort.pk}), "Hauptstädte")
        self.assertContains(self.client.get(reverse("play:catalog"), {"q": "haupt"}), "Hauptstädte")
        self.assertNotContains(self.client.get(reverse("play:catalog"), {"q": "xyz"}), "Hauptstädte")
        self.assertEqual(self.client.get(reverse("play:catalog"), {"spielart": "x"}).status_code, 200)

    def test_quiz_page(self):
        page = self.client.get(reverse("play:quiz", args=[self.public.pk]))
        self.assertContains(page, 'id="quiz-download"')
        self.assertContains(page, reverse("gamefiles:question-download", args=[self.public.pk]))

    def test_drafts_only_for_their_author(self):
        url = reverse("play:quiz", args=[self.draft.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.author)
        self.assertContains(self.client.get(url), "Entwurf")

    # --- Erstellen ----------------------------------------------------------------------------------

    def test_create_area_for_guests(self):
        page = self.client.get(reverse("create:my-quizzes"))
        self.assertContains(page, 'id="create-intro"')
        self.assertContains(page, reverse("account_signup"))

    def test_my_quizzes(self):
        self.client.force_login(self.author)
        page = self.client.get(reverse("create:my-quizzes"))
        self.assertContains(page, "Hauptstädte")
        self.assertContains(page, "Entwurf Flüsse")
        self.assertNotContains(page, ">Leer<")  # someone else's
        self.assertContains(page, "2 Fragen (1 öffentlich)")
        self.assertContains(page, f'{reverse("gamefiles:question-create")}?category={self.public.pk}')

    def test_add_question_preselects_own_quiz_only(self):
        self.client.force_login(self.author)
        form = self.client.get(reverse("gamefiles:question-create"), {"category": self.public.pk}).context["form"]
        self.assertEqual(form.initial.get("category"), self.public.pk)
        self.client.force_login(self.other)
        form = self.client.get(reverse("gamefiles:question-create"), {"category": self.public.pk}).context["form"]
        self.assertNotIn("category", form.initial)

    # --- Offline ------------------------------------------------------------------------------------

    def test_offline_area(self):
        page = self.client.get(reverse("offline:home"))
        self.assertContains(page, 'id="buzzinga-repo"')
        self.assertContains(page, 'href="https://github.com/S73FF3N/buzzinga"')
        self.assertNotContains(page, "buzzinga_game_installer.exe")
        for name in ("offline:instructions", "offline:solutions", "play:catalog", "quizliga:overview"):
            self.assertContains(page, reverse(name))

    # --- Quizliga -----------------------------------------------------------------------------------

    def test_quizliga_for_guests_and_people_without_organisation(self):
        page = self.client.get(reverse("quizliga:overview"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'id="quizliga-intro"')
        self.client.force_login(self.other)
        self.assertContains(self.client.get(reverse("quizliga:overview")), 'id="organization-new"')

    # --- Old addresses ------------------------------------------------------------------------------

    def test_old_addresses_redirect(self):
        pk = self.public.pk
        cases = {
            "/buzzinga/spiele/": "/buzzinga/spielen/",
            "/buzzinga/spiele/categories/4/": "/buzzinga/spielen/?spielart=4",
            f"/buzzinga/spiele/4/{pk}/": f"/buzzinga/spielen/{pk}/",
            "/buzzinga/spiele/instructions/": "/buzzinga/offline/anleitung/",
            "/buzzinga/spiele/solution-form/": "/buzzinga/offline/loesungen/",
            "/buzzinga/spiele/solution/3/7/": "/buzzinga/offline/loesungen/3/7/",
            "/buzzinga/spiele/leaderboard/?tab=rating": "/buzzinga/quizliga/rangliste/?tab=rating",
            "/buzzinga/spiele/quiz/new/": "/buzzinga/quizliga/ergebnisse/neu/",
            "/buzzinga/spiele/quiz/5/": "/buzzinga/quizliga/ergebnisse/5/",
            "/buzzinga/spiele/quiz/5/edit/": "/buzzinga/quizliga/ergebnisse/5/bearbeiten/",
            "/buzzinga/quizliga/quiz/5/bewerten/": "/buzzinga/quizliga/ergebnisse/5/bewerten/",
            "/buzzinga/quizliga/quizabende/": "/buzzinga/quizliga/ergebnisse/",
            "/buzzinga/quizliga/quizabende/?seite=2": "/buzzinga/quizliga/ergebnisse/?seite=2",
            "/buzzinga/quizliga/quizabende/5/bearbeiten/": "/buzzinga/quizliga/ergebnisse/5/bearbeiten/",
        }
        for old, new in cases.items():
            response = self.client.get(old)
            self.assertEqual((response.status_code, response["Location"]), (308, new), old)
        # 308 keeps the method: forms posted to the old address still arrive
        response = self.client.post("/buzzinga/spiele/quiz/5/confirm/")
        self.assertEqual((response.status_code, response["Location"]), (308, "/buzzinga/quizliga/ergebnisse/5/bestaetigen/"))


class QuizligaNavTests(TestCase):
    def test_sub_navigation_grouped_by_task(self):
        from quizliga.templatetags.quizliga_tags import NAV

        self.assertEqual([label for _, label, _ in NAV],
                         ["Übersicht", "Ergebnisse", "Rangliste", "Saisons", "Teams & Tipps", "Ich"])
