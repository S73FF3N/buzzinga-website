"""Every quiz group of an organisation becomes a Buzzinga competition of it.

Participants: the group's members, and everyone who played or hosted one of its quizzes. Results
and seasons of the group move to the competition; seasons for all groups stay without one (they
count for all competitions of their organisation).
"""

from django.db import migrations


def unique_name(Competition, org_id, name):
    candidate, number = name, 2
    while Competition.objects.filter(organization_id=org_id, app="buzzinga", name=candidate).exists():
        candidate, number = f"{name} ({number})", number + 1
    return candidate


def forwards(apps, schema_editor):
    QuizGroupOrganization = apps.get_model("gameFiles", "QuizGroupOrganization")
    QuizGameResult = apps.get_model("gameFiles", "QuizGameResult")
    QuizSeason = apps.get_model("quizliga", "QuizSeason")
    Competition = apps.get_model("organizations", "Competition")
    CompetitionMember = apps.get_model("organizations", "CompetitionMember")

    for link in QuizGroupOrganization.objects.select_related("group"):
        group = link.group
        competition = Competition.objects.create(
            organization_id=link.organization_id, app="buzzinga",
            name=unique_name(Competition, link.organization_id, group.name[:80]))
        people = set(group.user_set.values_list("pk", flat=True))
        for result in QuizGameResult.objects.filter(quiz_group=group):
            people.add(result.quizmaster_id)
            people.update(uid for uid in result.teams.values_list("members", flat=True) if uid)
        CompetitionMember.objects.bulk_create(
            [CompetitionMember(competition=competition, user_id=uid) for uid in sorted(people)])
        QuizGameResult.objects.filter(quiz_group=group).update(competition=competition)
        QuizSeason.objects.filter(quiz_group=group).update(competition=competition)


class Migration(migrations.Migration):
    dependencies = [
        ("gameFiles", "0021_competitions"),
        ("quizliga", "0011_competitions"),
        ("organizations", "0003_competitions"),
    ]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
