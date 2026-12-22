from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class RemoveWishesMigrationTests(TransactionTestCase):
    def migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(target)
        return executor.loader.project_state(target).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        self.migrate(executor.loader.graph.leaf_nodes())

    def test_open_wishes_are_refunded(self):
        apps = self.migrate([("quizliga", "0005_stakes")])
        User = apps.get_model("auth", "User")
        GameType = apps.get_model("gameFiles", "GameType")
        Category = apps.get_model("gameFiles", "Category")
        Wish = apps.get_model("quizliga", "CategoryWish")
        anna = User.objects.create(username="anna")
        category = Category.objects.create(name_de="Flaggen", game_type=GameType.objects.create(name_de="X"),
                                           description_de="-", created_by=anna)
        Wish.objects.create(user=anna, category=category, amount=40, status="open")
        Wish.objects.create(user=anna, category=category, amount=10, status="fulfilled")
        apps = self.migrate([("quizliga", "0006_remove_category_wishes")])
        refunds = apps.get_model("quizliga", "SparkTransaction").objects.filter(user_id=anna.pk)
        self.assertEqual([(t.amount, t.kind) for t in refunds], [(40, "wish")])
