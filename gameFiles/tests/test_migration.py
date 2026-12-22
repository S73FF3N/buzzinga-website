import datetime

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

BEFORE = [("gameFiles", "0015_upload_storage_callable_and_labels")]
AFTER = [("gameFiles", "0018_remove_fixed_team_fields")]


class MoveTeamsMigrationTests(TransactionTestCase):
    """0016–0018 move team1..team4 into QuizTeam rows."""

    def migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(target)
        return executor.loader.project_state(target).apps

    def tearDown(self):
        self.migrate(executor_leaf_nodes())

    def test_old_results_become_confirmed_teams(self):
        apps = self.migrate(BEFORE)
        User = apps.get_model("auth", "User")
        Group = apps.get_model("auth", "Group")
        GameType = apps.get_model("gameFiles", "GameType")
        Category = apps.get_model("gameFiles", "Category")
        Result = apps.get_model("gameFiles", "QuizGameResult")

        anna, ben, carla, qm = (User.objects.create(username=n) for n in ["anna", "ben", "carla", "qm"])
        group = Group.objects.create(name="noxt!")
        images = GameType.objects.create(name_de="Bilder")
        flags = Category.objects.create(name_de="Flaggen", game_type=images, description_de="-", created_by=qm)
        result = Result.objects.create(game_type=images, category="flaggen ", quiz_date=datetime.date(2025, 5, 1),
                                       quiz_group=group, quizmaster=qm, team1_points=9, team2_points=0,
                                       team3_points=4, team4_points=0)
        result.team1_users.set([anna, ben])
        result.team3_users.set([carla])  # team 2 and 4 stayed empty
        other = Result.objects.create(game_type=images, category="Unbekannt", quiz_date=datetime.date(2025, 5, 2),
                                      quiz_group=group, quizmaster=qm, team1_points=1, team2_points=2,
                                      team3_points=0, team4_points=0)
        other.team1_users.set([anna])
        other.team2_users.set([ben])

        apps = self.migrate(AFTER)
        Result = apps.get_model("gameFiles", "QuizGameResult")
        result = Result.objects.get(pk=result.pk)
        self.assertEqual(result.status, "confirmed")
        self.assertEqual(result.category_ref_id, flags.pk)
        teams = list(result.teams.order_by("slot"))
        self.assertEqual([(t.slot, t.points) for t in teams], [(1, 9), (2, 4)])
        self.assertEqual(set(teams[0].members.values_list("username", flat=True)), {"anna", "ben"})
        self.assertEqual(set(teams[1].members.values_list("username", flat=True)), {"carla"})

        other = Result.objects.get(pk=other.pk)
        self.assertIsNone(other.category_ref_id)
        self.assertEqual(other.category, "Unbekannt")
        self.assertEqual(other.teams.count(), 2)


def executor_leaf_nodes():
    executor = MigrationExecutor(connection)
    return executor.loader.graph.leaf_nodes()
