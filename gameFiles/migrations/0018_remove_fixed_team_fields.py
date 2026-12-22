from django.db import migrations


class Migration(migrations.Migration):
    """Drop the fixed team1..team4 fields; the teams live in QuizTeam since 0017."""

    dependencies = [
        ("gameFiles", "0017_move_teams_to_quizteam"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="quizgameresult",
            name="team1_points",
        ),
        migrations.RemoveField(
            model_name="quizgameresult",
            name="team1_users",
        ),
        migrations.RemoveField(
            model_name="quizgameresult",
            name="team2_points",
        ),
        migrations.RemoveField(
            model_name="quizgameresult",
            name="team2_users",
        ),
        migrations.RemoveField(
            model_name="quizgameresult",
            name="team3_points",
        ),
        migrations.RemoveField(
            model_name="quizgameresult",
            name="team3_users",
        ),
        migrations.RemoveField(
            model_name="quizgameresult",
            name="team4_points",
        ),
        migrations.RemoveField(
            model_name="quizgameresult",
            name="team4_users",
        ),
    ]
