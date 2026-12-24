"""Assign every quiz group in use to an organisation.

Each group goes to the organisation most of its people belong to: players and quizmasters of its
results and the group's own members. Only people in exactly one organisation vote (someone in two
says nothing about the group). Without votes, or on a tie that includes it, the group goes to noxt!.
So the memberships (``manage.py org_members``, phase 1) must be complete before this runs.

Groups can be moved later in the admin ("Quizgruppen der Organisationen").
"""

from collections import Counter, defaultdict

from django.db import migrations


def assign(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Organization = apps.get_model("organizations", "Organization")
    Membership = apps.get_model("organizations", "Membership")
    QuizGameResult = apps.get_model("gameFiles", "QuizGameResult")
    QuizGroupOrganization = apps.get_model("gameFiles", "QuizGroupOrganization")
    QuizSeason = apps.get_model("quizliga", "QuizSeason") if "quizliga" in apps.app_configs else None

    noxt, _ = Organization.objects.get_or_create(slug="noxt", defaults={"name": "noxt!"})
    orgs_of = defaultdict(set)
    for user_id, org_id in Membership.objects.filter(left_at__isnull=True, organization__active=True).values_list(
            "user_id", "organization_id"):
        orgs_of[user_id].add(org_id)

    groups = set(QuizGameResult.objects.values_list("quiz_group_id", flat=True))
    if QuizSeason is not None:
        groups |= set(QuizSeason.objects.exclude(quiz_group=None).values_list("quiz_group_id", flat=True))
    for group in Group.objects.filter(pk__in=groups).exclude(pk__in=QuizGroupOrganization.objects.values("group")):
        people = set(group.user_set.values_list("pk", flat=True))
        for result in QuizGameResult.objects.filter(quiz_group=group):
            people.add(result.quizmaster_id)
            people.update(result.teams.values_list("members", flat=True))
        people.discard(None)
        votes = Counter(next(iter(orgs_of[uid])) for uid in people if len(orgs_of.get(uid, ())) == 1)
        org_id = noxt.pk
        if votes:
            top = max(votes.values())
            leaders = sorted(org for org, count in votes.items() if count == top)
            org_id = noxt.pk if noxt.pk in leaders else leaders[0]
        QuizGroupOrganization.objects.create(group=group, organization_id=org_id)


class Migration(migrations.Migration):
    dependencies = [
        ("gameFiles", "0019_organizations"),
        ("organizations", "0002_noxt"),
        ("quizliga", "0007_display_name"),
    ]

    operations = [migrations.RunPython(assign, migrations.RunPython.noop)]
