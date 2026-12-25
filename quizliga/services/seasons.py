"""Seasons: their own ranking from 1000, a podium, prizes and titles.

- A season counts the confirmed quizzes of its competition (or of all competitions) between its
  first and last day, and only from the rating start on (nothing retroactive).
- The season ranking replays these quizzes with the rating formula from scratch. Players below the
  season's ``min_quizzes`` are listed but not placed.
- After the last day the season is closed: the next recompute awards the prizes (see
  ``services/progress.py``); :func:`ensure_closed` triggers it once.
"""

from django.db.models import Q
from django.utils import timezone

from .rating import MU, SIGMA, display_rating, rate_quiz, rating_start


def seasons_for(org, competition=None):
    """Seasons of a competition of ``org`` (and the org's ones for all competitions); all seasons of
    the org without a competition."""
    from ..models import QuizSeason

    qs = QuizSeason.objects.filter(organization=org).select_related("competition")
    if competition is not None:
        qs = qs.filter(Q(competition=competition) | Q(competition__isnull=True))
    return list(qs)


def running(org, competition=None):
    today = timezone.localdate()
    return next((s for s in seasons_for(org, competition) if s.start <= today <= s.end), None)


def results_of(season):
    from gameFiles.models import QuizGameResult

    qs = (QuizGameResult.objects.confirmed().of_org(season.organization)
          .filter(quiz_date__gte=max(season.start, rating_start()), quiz_date__lte=season.end)
          .prefetch_related("teams__members").select_related("quizmaster"))
    if season.competition_id:
        qs = qs.filter(competition=season.competition_id)
    return qs.order_by("quiz_date", "created_at", "id")


def standings(season, results=None):
    """Season ranking: dicts like ``rating.standings`` (user, rating, quizzes, provisional, place)."""
    ratings, quizzes, users = {}, {}, {}
    for result in results if results is not None else results_of(season):
        teams = sorted(result.teams.all(), key=lambda t: t.slot)
        entry_teams = []
        for team in teams:
            ids = []
            for user in team.members.all():
                users[user.pk] = user
                ids.append(user.pk)
            entry_teams.append((team.points, ids))
        if rate_quiz(ratings, entry_teams) is None:
            continue
        for _, ids in entry_teams:
            for uid in ids:
                quizzes[uid] = quizzes.get(uid, 0) + 1
    entries = [{"user": users[uid], "rating": display_rating(*ratings.get(uid, (MU, SIGMA))),
                "quizzes": count, "provisional": count < season.min_quizzes, "trend": None}
               for uid, count in quizzes.items()]
    entries.sort(key=lambda e: (e["provisional"], -e["rating"], e["user"].username.lower()))
    place = 0
    for entry in entries:
        entry["place"] = None if entry["provisional"] else (place := place + 1)
    return entries


def podium(season, entries=None):
    entries = standings(season) if entries is None else entries
    return [e for e in entries if e["place"] and e["place"] <= 3]


def awards(season, results=None):
    """Season awards: most wins, longest win streak, most loyal player, best quizmaster."""
    from gameFiles.services.leaderboard import compute_leaderboard

    from .reviews import quizmaster_standings

    results = list(results_of(season)) if results is None else list(results)
    board, summary = compute_leaderboard(results)
    out = []

    def top(key, label, unit):
        best = max((e[key] for e in board), default=0)
        if best:
            winners = [e["user"] for e in board if e[key] == best]
            out.append({"label": label, "users": winners, "value": f"{best} {unit}"})

    top("wins", "Meiste Siege", "Siege")
    top("max_streak", "Längste Siegesserie", "in Folge")
    top("max_participation_streak", "Treueste Teilnahme", "Quizze in Folge")
    hosts = quizmaster_standings([r.pk for r in results])
    if hosts:
        best = hosts[0]
        out.append({"label": "Beliebtester Quizmaster", "users": [best["user"]],
                    "value": f"Ø {best['average']:.1f} Sterne".replace(".", ",")})
    return out


def titles_of(user, org):
    """Finished seasons of ``org`` the user won: ``["Quizmeister Herbst 2027", …]``."""
    from ..models import XPEntry

    seasons = (XPEntry.objects.filter(user=user, organization=org, kind=XPEntry.SEASON, badges__icontains="season_champion")
               .select_related("season").order_by("-season__end"))
    return [f"Quizmeister {e.season.name}" for e in seasons if e.season]


def ensure_closed():
    """Recompute once after a season ended, so its prizes and titles are awarded. Cheap otherwise."""
    from ..models import QuizSeason
    from .recompute import recompute_all

    due = QuizSeason.objects.filter(closed=False, end__lt=timezone.localdate())
    if due.exists():
        ids = list(due.values_list("pk", flat=True))
        recompute_all()
        QuizSeason.objects.filter(pk__in=ids).update(closed=True)

