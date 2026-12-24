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


class OrganizationMigrationTests(TransactionTestCase):
    """gameFiles 0020 and quizliga 0009: quiz groups and the Quizliga's own data get an organisation."""

    migrate = RemoveWishesMigrationTests.migrate
    tearDown = RemoveWishesMigrationTests.tearDown

    def test_groups_go_where_their_people_are(self):
        import datetime

        apps = self.migrate([("gameFiles", "0019_organizations"), ("quizliga", "0008_organizations")])
        User = apps.get_model("auth", "User")
        Group = apps.get_model("auth", "Group")
        Organization = apps.get_model("organizations", "Organization")
        Membership = apps.get_model("organizations", "Membership")
        GameType = apps.get_model("gameFiles", "GameType")
        QuizGameResult = apps.get_model("gameFiles", "QuizGameResult")
        QuizTeam = apps.get_model("gameFiles", "QuizTeam")
        QuizSeason = apps.get_model("quizliga", "QuizSeason")
        SparkTransaction = apps.get_model("quizliga", "SparkTransaction")
        XPEntry = apps.get_model("quizliga", "XPEntry")

        noxt, _ = Organization.objects.get_or_create(slug="noxt", defaults={"name": "noxt!"})
        family = Organization.objects.create(name="Familie", slug="familie")
        users = {name: User.objects.create(username=name) for name in ["anna", "ben", "ilka", "gregor", "steffen"]}
        for name in ["anna", "ben", "steffen"]:
            Membership.objects.create(user=users[name], organization=noxt)
        for name in ["ilka", "gregor", "steffen"]:
            Membership.objects.create(user=users[name], organization=family)
        game_type = GameType.objects.create(name_de="Bilder")
        office, home, empty = (Group.objects.create(name=n) for n in ("Büro", "Zuhause", "Leer"))

        def quiz(group, master, *teams):
            result = QuizGameResult.objects.create(game_type=game_type, category="x", quiz_date=datetime.date(2026, 1, 1),
                                                   quiz_group=group, quizmaster=users[master], status="confirmed")
            for slot, names in enumerate(teams, start=1):
                team = QuizTeam.objects.create(result=result, slot=slot, points=slot)
                team.members.set([users[n] for n in names])

        quiz(office, "anna", ["ben"], ["steffen"])
        quiz(home, "steffen", ["ilka"], ["gregor"])  # steffen is in both: he does not vote
        QuizSeason.objects.create(name="Winter", quiz_group=home, start=datetime.date(2026, 1, 1),
                                  end=datetime.date(2026, 1, 31))
        QuizSeason.objects.create(name="Alle", start=datetime.date(2026, 2, 1), end=datetime.date(2026, 2, 28))
        SparkTransaction.objects.create(user=users["ilka"], amount=5, kind="correction", reason="x")
        SparkTransaction.objects.create(user=users["steffen"], amount=5, kind="correction", reason="x")
        XPEntry.objects.create(user=users["anna"], kind="quiz", seq=1, earned_on=datetime.date(2026, 1, 1), xp=10)

        apps = self.migrate([("gameFiles", "0020_assign_quiz_groups"), ("quizliga", "0010_organizations_required")])
        links = dict(apps.get_model("gameFiles", "QuizGroupOrganization").objects.values_list("group__name",
                                                                                              "organization__slug"))
        self.assertEqual(links, {"Büro": "noxt", "Zuhause": "familie"})  # unused groups stay unassigned
        seasons = dict(apps.get_model("quizliga", "QuizSeason").objects.values_list("name", "organization__slug"))
        self.assertEqual(seasons, {"Winter": "familie", "Alle": "noxt"})
        bookings = dict(apps.get_model("quizliga", "SparkTransaction").objects.values_list("user__username",
                                                                                           "organization__slug"))
        self.assertEqual(bookings, {"ilka": "familie", "steffen": "noxt"})
        self.assertFalse(apps.get_model("quizliga", "XPEntry").objects.exists())  # derived: rebuilt later
