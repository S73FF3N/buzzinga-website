"""Buzzinga competitions (phase 3): participants, rankings and seasons per competition."""

import datetime
import json

from django.contrib.auth.models import User
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from gameFiles.models import QuizGameResult
from gameFiles.tests.helpers import QuizFixtures
from organizations.access import set_participants
from organizations.models import BUZZINGA, Competition
from quizliga.models import QuizSeason
from quizliga.services.recompute import recompute_all


@override_settings(QUIZ_RATING_START="2026-01-01")
class CompetitionTests(QuizFixtures, TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.lunch = Competition.objects.create(organization=cls.org, app=BUZZINGA, name="Mittagsquiz")
        set_participants(cls.lunch, [cls.users[n] for n in ("anna", "ben", "quizmaster")])

    def post_result(self, competition, teams, quizmaster="quizmaster"):
        data = {
            "game_type": self.game_type.pk, "category_ref": self.category.pk, "competition": competition.pk,
            "quiz_date": "2026-01-05", "quizmaster": self.users[quizmaster].pk,
            "teams-TOTAL_FORMS": str(len(teams)), "teams-INITIAL_FORMS": "0", "teams-MIN_NUM_FORMS": "0",
            "teams-MAX_NUM_FORMS": "8",
        }
        for i, (points, names) in enumerate(teams):
            data[f"teams-{i}-points"] = str(points)
            data[f"teams-{i}-members"] = [self.users[n].pk for n in names]
        return self.client.post(reverse("quizliga:result-create"), data)

    def test_only_participants_can_play(self):
        self.client.force_login(self.users["anna"])
        response = self.post_result(self.lunch, [(5, ["anna"]), (3, ["carla"])])
        self.assertContains(response, "nimmt nicht an „Mittagsquiz“ teil")
        self.assertFalse(QuizGameResult.objects.exists())
        self.post_result(self.lunch, [(5, ["anna"]), (3, ["ben"])])
        self.assertEqual(QuizGameResult.objects.get().competition, self.lunch)

    def test_quizmaster_must_take_part(self):
        self.client.force_login(self.users["anna"])
        response = self.post_result(self.lunch, [(5, ["anna"]), (3, ["ben"])], quizmaster="dirk")
        self.assertIn("quizmaster", response.context["form"].errors)

    def test_choices_follow_participation(self):
        self.client.force_login(self.users["carla"])  # only in the main competition
        form = self.client.get(reverse("quizliga:result-create")).context["form"]
        self.assertEqual(list(form.fields["competition"].queryset), [self.group])
        self.client.force_login(self.admin)  # organisation admin: all of them
        form = self.client.get(reverse("quizliga:result-create")).context["form"]
        self.assertEqual(set(form.fields["competition"].queryset), {self.group, self.lunch})

    def test_archived_takes_no_results(self):
        Competition.objects.filter(pk=self.lunch.pk).update(archived=True)
        self.client.force_login(self.users["anna"])
        response = self.post_result(self.lunch, [(5, ["anna"]), (3, ["ben"])])
        self.assertIn("competition", response.context["form"].errors)

    def test_autocomplete_offers_participants(self):
        self.client.force_login(self.users["anna"])
        url = reverse("gameFiles:user-autocomplete") + "?forward=" + json.dumps({"competition": str(self.lunch.pk)})
        names = {row["text"] for row in self.client.get(url).json()["results"]}
        self.assertEqual(names, {"anna", "ben", "quizmaster"})

    def test_ranking_per_competition(self):
        self.quiz([(9, ["anna"]), (4, ["carla"])], day=1)  # main competition
        recompute_all()
        self.client.force_login(self.users["anna"])
        response = self.client.get(reverse("quizliga:leaderboard") + f"?tab=rating&competition={self.lunch.pk}")
        self.assertEqual([e["user"].username for e in response.context["rating_entries"]], ["anna"])
        # the competition chosen last is the default; "" shows all competitions
        response = self.client.get(reverse("quizliga:leaderboard") + "?tab=rating")
        self.assertEqual(response.context["filterset"].form.cleaned_data["competition"], self.lunch)
        response = self.client.get(reverse("quizliga:leaderboard") + "?tab=rating&competition=")
        self.assertEqual({e["user"].username for e in response.context["rating_entries"]}, {"anna", "carla"})

    def test_competition_pills_on_rangliste_and_ergebnisse(self):
        self.quiz([(9, ["anna"]), (4, ["carla"])], day=1)  # noxt!
        lunch_result = self.quiz([(7, ["anna"]), (3, ["ben"])], day=2)
        QuizGameResult.objects.filter(pk=lunch_result.pk).update(competition=self.lunch)
        self.client.force_login(self.users["anna"])
        for name in ("quizliga:leaderboard", "quizliga:results"):
            url = reverse(name)
            page = self.client.get(url + f"?competition={self.lunch.pk}")
            self.assertContains(page, 'id="competition-pick"')
            self.assertContains(page, ">Alle</a>")
            self.assertContains(page, f'?competition={self.group.pk}"')
            self.assertNotContains(page, 'name="competition" class="form-select')  # not a filter any more
            self.assertEqual(page.context["pick"]["competition"], self.lunch)
            # remembered: the next visit without a choice shows the same competition
            self.assertEqual(self.client.get(url).context["pick"]["competition"], self.lunch)
            self.assertIsNone(self.client.get(url + "?competition=").context["pick"]["competition"])
        page = self.client.get(reverse("quizliga:results") + f"?competition={self.lunch.pk}")
        self.assertEqual([r["result"].pk for r in page.context["rows"]], [lunch_result.pk])
        page = self.client.get(reverse("quizliga:results") + "?competition=")
        self.assertEqual(len(page.context["rows"]), 2)

    def test_season_admin(self):
        self.client.force_login(self.users["anna"])
        self.assertEqual(self.client.get(reverse("quizliga:season-admin")).status_code, 404)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("organizations:manage")), reverse("quizliga:season-admin"))
        response = self.client.post(reverse("quizliga:season-new"), {
            "name": "Winter", "competition": self.lunch.pk, "start": "2026-01-01", "end": "2026-01-31",
            "min_quizzes": 3})
        self.assertRedirects(response, reverse("quizliga:season-admin"))
        season = QuizSeason.objects.get()
        self.assertEqual((season.organization, season.competition), (self.org, self.lunch))
        response = self.client.post(reverse("quizliga:season-new"), {  # all competitions: overlaps
            "name": "Alle", "competition": "", "start": "2026-01-10", "end": "2026-02-10", "min_quizzes": 3})
        self.assertContains(response, "Überschneidet sich")
        self.client.post(reverse("quizliga:season-edit", args=[season.pk]), {"delete": "1"})
        self.assertFalse(QuizSeason.objects.exists())

    def test_seasons_page_lets_admins_create_seasons(self):
        seasons_url, new_url = reverse("quizliga:seasons"), reverse("quizliga:season-new")
        self.client.force_login(self.users["anna"])  # member: no way to create one
        page = self.client.get(seasons_url)
        self.assertNotContains(page, 'id="season-new"')
        self.assertNotContains(page, new_url)
        self.assertNotContains(page, "Django-Admin")
        self.assertNotContains(self.client.get(reverse("quizliga:overview")), 'id="overview-season-new"')

        self.client.force_login(self.admin)
        self.assertContains(self.client.get(seasons_url), 'id="season-new"')
        self.assertContains(self.client.get(reverse("quizliga:overview")), 'id="overview-season-new"')
        self.assertContains(self.client.get(reverse("quizliga:season-admin")), f'href="{seasons_url}"')
        self.client.post(new_url, {"name": "Frühling", "competition": "", "start": "2026-03-01",
                                   "end": "2026-05-31", "min_quizzes": 3})
        season = QuizSeason.objects.get(name="Frühling")
        self.assertEqual((season.organization, season.competition), (self.org, None))
        self.assertContains(self.client.get(seasons_url), reverse("quizliga:season-edit", args=[season.pk]))

    def test_management_link_only_for_admins(self):
        self.client.force_login(self.users["anna"])
        self.assertNotContains(self.client.get(reverse("home")), 'id="org-manage"')
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("home")), 'id="org-manage"')


class GroupsToCompetitionsMigrationTests(TransactionTestCase):
    def migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(target)
        return executor.loader.project_state(target).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        self.migrate(executor.loader.graph.leaf_nodes())

    def test_groups_become_competitions(self):
        apps = self.migrate([("gameFiles", "0021_competitions"), ("quizliga", "0011_competitions")])
        UserM = apps.get_model("auth", "User")
        Group = apps.get_model("auth", "Group")
        Organization = apps.get_model("organizations", "Organization")
        Link = apps.get_model("gameFiles", "QuizGroupOrganization")
        GameType = apps.get_model("gameFiles", "GameType")
        Result = apps.get_model("gameFiles", "QuizGameResult")
        Team = apps.get_model("gameFiles", "QuizTeam")
        Season = apps.get_model("quizliga", "QuizSeason")

        noxt, _ = Organization.objects.get_or_create(slug="noxt", defaults={"name": "noxt!"})
        anna, ben, member = (UserM.objects.create(username=n) for n in ("anna", "ben", "member"))
        group = Group.objects.create(name="Büro")
        group.user_set.add(member)
        Link.objects.create(group=group, organization=noxt)
        result = Result.objects.create(game_type=GameType.objects.create(name_de="X"), category="x",
                                       quiz_date=datetime.date(2026, 1, 1), quiz_group=group, quizmaster=anna,
                                       status="confirmed")
        Team.objects.create(result=result, slot=1, points=3).members.set([ben])
        Season.objects.create(name="Winter", organization=noxt, quiz_group=group, start=datetime.date(2026, 1, 1),
                              end=datetime.date(2026, 1, 31))

        apps = self.migrate([("gameFiles", "0023_remove_quiz_groups"), ("quizliga", "0012_remove_quiz_groups")])
        competition = apps.get_model("organizations", "Competition").objects.get()
        self.assertEqual((competition.name, competition.app, competition.organization_id), ("Büro", BUZZINGA, noxt.pk))
        members = set(apps.get_model("organizations", "CompetitionMember").objects.values_list("user__username",
                                                                                              flat=True))
        self.assertEqual(members, {"anna", "ben", "member"})
        self.assertEqual(apps.get_model("gameFiles", "QuizGameResult").objects.get().competition_id, competition.pk)
        self.assertEqual(apps.get_model("quizliga", "QuizSeason").objects.get().competition_id, competition.pk)


class SingleCompetitionTests(QuizFixtures, TestCase):
    def test_only_competition_is_named_not_offered(self):
        self.quiz([(9, ["anna"]), (4, ["carla"])], day=1)
        self.client.force_login(self.users["anna"])
        for name in ("quizliga:leaderboard", "quizliga:results"):
            page = self.client.get(reverse(name))
            self.assertNotContains(page, 'id="competition-pick"')
            self.assertContains(page, 'id="competition-single"')
            self.assertContains(page, "Wettbewerb: noxt!")
        self.assertContains(self.client.get(reverse("quizliga:results")), "<h1>Ergebnisse</h1>")
