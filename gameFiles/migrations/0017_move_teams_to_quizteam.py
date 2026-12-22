"""Move the fixed team1..team4 fields into QuizTeam rows and mark old results as confirmed.

Teams without players are dropped: they never played, and as a phantom team with 0 points they
skewed the normalized quiz points of the real teams. Old results count as confirmed (they were
already on the leaderboard). The category text is linked to a website category when exactly one
category of the same game type has that name.
"""

from django.db import migrations

OLD_TEAMS = range(1, 5)


def forwards(apps, schema_editor):
    QuizGameResult = apps.get_model("gameFiles", "QuizGameResult")
    QuizTeam = apps.get_model("gameFiles", "QuizTeam")
    Category = apps.get_model("gameFiles", "Category")

    for result in QuizGameResult.objects.all():
        slot = 0
        for i in OLD_TEAMS:
            users = list(getattr(result, f"team{i}_users").all())
            if not users:
                continue
            slot += 1
            team = QuizTeam.objects.create(result=result, slot=slot, points=getattr(result, f"team{i}_points"))
            team.members.set(users)

        matches = list(Category.objects.filter(game_type_id=result.game_type_id,
                                               name_de__iexact=(result.category or "").strip())[:2])
        result.category_ref = matches[0] if len(matches) == 1 else None
        result.status = "confirmed"
        result.save(update_fields=["category_ref", "status"])


def backwards(apps, schema_editor):
    QuizGameResult = apps.get_model("gameFiles", "QuizGameResult")
    for result in QuizGameResult.objects.all():
        teams = list(result.teams.order_by("slot"))
        for i in OLD_TEAMS:
            team = teams[i - 1] if i <= len(teams) else None
            setattr(result, f"team{i}_points", team.points if team else 0)
            getattr(result, f"team{i}_users").set(team.members.all() if team else [])
        if not result.category:
            result.category = result.category_ref.name_de if result.category_ref_id else "?"
        result.save()


class Migration(migrations.Migration):

    dependencies = [
        ("gameFiles", "0016_quiz_teams_and_confirmation"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
