"""Put the Quizliga's own data into organisations.

- Seasons: the organisation of their quiz group; seasons for all groups go to noxt!.
- Plans: the organisation most of their players belong to (people in exactly one organisation
  vote), else that of the one who made them, else noxt!.
- Bounties: the organisation of the target, else of the one who placed it, else noxt!.
- Geistesblitze bookings: the organisation of the person if they are in exactly one, else noxt!.
- Ratings, XP, badges and crowns are derived: they are deleted here and rebuilt per organisation
  by ``manage.py quizliga_recompute`` (or the next result that changes).
"""

from collections import Counter, defaultdict

from django.db import migrations


def fill(apps, schema_editor):
    Organization = apps.get_model("organizations", "Organization")
    Membership = apps.get_model("organizations", "Membership")
    QuizGroupOrganization = apps.get_model("gameFiles", "QuizGroupOrganization")
    names = ["RatingSnapshot", "XPEntry", "PlayerBadge", "Crown"]
    for name in names:
        apps.get_model("quizliga", name).objects.all().delete()

    QuizSeason, QuizPlan, QuizBounty, SparkTransaction = (
        apps.get_model("quizliga", name) for name in ("QuizSeason", "QuizPlan", "QuizBounty", "SparkTransaction"))
    if not (QuizSeason.objects.exists() or QuizPlan.objects.exists() or QuizBounty.objects.exists()
            or SparkTransaction.objects.exists()):
        return
    noxt, _ = Organization.objects.get_or_create(slug="noxt", defaults={"name": "noxt!"})
    orgs_of = defaultdict(set)
    for user_id, org_id in Membership.objects.filter(left_at__isnull=True, organization__active=True).values_list(
            "user_id", "organization_id"):
        orgs_of[user_id].add(org_id)

    def only_org(user_id):
        orgs = orgs_of.get(user_id, ())
        return next(iter(orgs)) if len(orgs) == 1 else None

    group_org = dict(QuizGroupOrganization.objects.values_list("group_id", "organization_id"))
    for season in QuizSeason.objects.all():
        season.organization_id = group_org.get(season.quiz_group_id, noxt.pk)
        season.save(update_fields=["organization"])
    for plan in QuizPlan.objects.all():
        votes = Counter(org for team in plan.teams for uid in team.get("members", []) if (org := only_org(uid)))
        plan.organization_id = (votes.most_common(1)[0][0] if votes
                                else only_org(plan.created_by_id) or noxt.pk)
        plan.save(update_fields=["organization"])
    for bounty in QuizBounty.objects.all():
        bounty.organization_id = only_org(bounty.target_id) or only_org(bounty.placed_by_id) or noxt.pk
        bounty.save(update_fields=["organization"])
    for user_id in set(SparkTransaction.objects.values_list("user_id", flat=True)):
        SparkTransaction.objects.filter(user_id=user_id).update(organization_id=only_org(user_id) or noxt.pk)


class Migration(migrations.Migration):
    dependencies = [
        ("quizliga", "0008_organizations"),
        ("gameFiles", "0020_assign_quiz_groups"),
    ]

    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
