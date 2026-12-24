import datetime

from django.contrib.auth.models import Group, User

from gameFiles.models import Category, GameType, QuizGameResult, QuizGroupOrganization, QuizTeam
from organizations.models import Membership, Organization


class QuizFixtures:
    """Users, a group in noxt! and a game type; ``quiz()`` creates a result with teams.

    Everyone is a member of noxt!; ``admin`` is its organisation admin.
    """

    @classmethod
    def setUpTestData(cls):
        cls.org = Organization.objects.get(slug="noxt")  # from the data migration, with both apps
        cls.group = Group.objects.create(name="noxt!")
        QuizGroupOrganization.objects.create(group=cls.group, organization=cls.org)
        cls.game_type = GameType.objects.create(pk=1, name_de="Bilder")  # pages map game types by id
        cls.admin = User.objects.create_user("admin", password="pw", is_staff=True)
        Membership.objects.create(user=cls.admin, organization=cls.org, role=Membership.ADMIN)
        cls.category = Category.objects.create(name_de="Flaggen", game_type=cls.game_type, description_de="-",
                                               private=False, created_by=cls.admin)
        cls.users = {}
        for name in ["anna", "ben", "carla", "dirk", "emil", "fritz", "quizmaster"]:
            user = User.objects.create_user(name, password="pw")
            user.groups.add(cls.group)
            Membership.objects.create(user=user, organization=cls.org)
            cls.users[name] = user
        cls.qm = cls.users["quizmaster"]

    def quiz(self, teams, day=1, quizmaster=None, status=QuizGameResult.CONFIRMED, created_by=None):
        """``teams``: list of ``(points, [usernames])``."""
        result = QuizGameResult.objects.create(
            game_type=self.game_type, category_ref=self.category, category=self.category.name_de,
            quiz_date=datetime.date(2026, 1, day), quiz_group=self.group,
            quizmaster=quizmaster or self.qm, status=status, created_by=created_by,
        )
        for slot, (points, names) in enumerate(teams, start=1):
            team = QuizTeam.objects.create(result=result, slot=slot, points=points)
            team.members.set([self.users[n] for n in names])
        return result
