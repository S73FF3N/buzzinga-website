"""Quiz rating with OpenSkill (Weng-Lin, Plackett-Luce).

Every confirmed quiz from :func:`rating_start` on is a contest of 2–8 teams, ranked by points
(level teams share a rank).

Team strength is the **average** of its players (not the sum, as plain Plackett-Luce would do):
an extra player hardly helps in a quiz, so only how good the players are counts, not how many.
Each team is rated as one player with the mean μ and the mean variance σ² of its members; the
change is then shared out like OpenSkill does inside a team: players whose rating is less certain
(new players) move more. The team's mean moves by the team's change.

Displayed rating: ``1000 + 40·(μ − 3σ)``, like the Kickerliga. A new player starts at 1000.

Points gap: the change in μ is scaled by how clear the quiz was, from ×0.75 (all teams almost
level) to ×1.25 (last team without points): ``0.75 + 0.5·(best − worst) / best``.

Not rated: quizzes before the start date (no retroactive rating), unconfirmed results, quizzes in
which all teams are level, and the quizmaster (who does not play).

Ratings are derived: :func:`recompute_ratings` replays the whole history. With a few hundred
quizzes a year that takes milliseconds and keeps corrections consistent.

Every organisation has its own ratings: only its quizzes count, everyone starts there at 1000.
"""

import datetime
import math

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from openskill.models import PlackettLuce

MU = 25.0
SIGMA = MU / 3
BASE = 1000
SCALE = 40
TAU = 0.3  # keeps established ratings moving (see kicker/services/rating.py)
KAPPA = 0.0001  # lower bound for the uncertainty factor, as in OpenSkill
PROVISIONAL_QUIZZES = 5
TREND_DAYS = 30
DEFAULT_START = datetime.date(2027, 1, 1)

_model = PlackettLuce(mu=MU, sigma=SIGMA, tau=TAU)


def rating_start():
    """First quiz date that counts. Set ``QUIZ_RATING_START`` (date or "YYYY-MM-DD") to change it."""
    value = getattr(settings, "QUIZ_RATING_START", DEFAULT_START)
    if isinstance(value, str):
        value = datetime.date.fromisoformat(value)
    return value


def display_rating(mu, sigma):
    return round(BASE + SCALE * (mu - 3 * sigma))


DEFAULT_RATING = display_rating(MU, SIGMA)


def margin_factor(points):
    best, worst = max(points), min(points)
    if best <= 0 or best == worst:
        spread = 0.0 if best == worst else 1.0
    else:
        spread = min(1.0, (best - worst) / best)
    return 0.75 + 0.5 * spread


def ranks(points):
    """Rank per team, level teams share a rank: [5, 8, 5] -> [2, 1, 2]."""
    return [1 + sum(1 for other in points if other > p) for p in points]


def quiz_organizations():
    """Organisations with Buzzinga competitions: the ones whose ratings, XP and badges are computed."""
    from organizations.models import BUZZINGA, Organization

    return Organization.objects.filter(competitions__app=BUZZINGA).distinct().order_by("pk")


def rated_results(org):
    from gameFiles.models import QuizGameResult

    return (QuizGameResult.objects.confirmed().of_org(org)
            .filter(quiz_date__gte=rating_start())
            .prefetch_related("teams__members")
            .order_by("quiz_date", "created_at", "id"))


def team_rating(member_ratings):
    """``(mu, sigma)`` of a team: mean μ and mean σ² of its players."""
    n = len(member_ratings)
    mu = sum(m for m, _ in member_ratings) / n
    variance = sum(sg * sg for _, sg in member_ratings) / n
    return mu, math.sqrt(variance)


def team_chances(team_ratings):
    """Pre-quiz win chance per team from ``[(mu, sigma), …]`` (one per team)."""
    return _model.predict_win([[_model.rating(mu=mu, sigma=sigma)] for mu, sigma in team_ratings])


def rate_quiz(ratings, teams):
    """Rate one quiz. ``teams``: list of ``(points, [user ids])``; ``ratings``: user id -> (mu, sigma).

    Updates ``ratings`` in place and returns ``(win_chances, factor)`` with the pre-quiz chance of
    every team, or ``None`` if the quiz is not rated (all teams level).
    """
    points = [p for p, _ in teams]
    if len(teams) < 2 or len(set(points)) == 1:
        return None
    members = [[ratings.get(uid, (MU, SIGMA)) for uid in ids] for _, ids in teams]
    team_before = [team_rating(m) for m in members]
    chances = team_chances(team_before)
    after = _model.rate([[_model.rating(mu=mu, sigma=sigma)] for mu, sigma in team_before], ranks=ranks(points))
    factor = margin_factor(points)
    for (_, ids), member_ratings, (team_mu, team_sigma), (new_team,) in zip(teams, members, team_before, after):
        team_var = team_sigma ** 2 + TAU ** 2              # OpenSkill adds τ² before the update
        delta_mu = (new_team.mu - team_mu) * factor
        shrink = 1 - new_team.sigma ** 2 / team_var         # how much the team's uncertainty went down
        for uid, (mu, sigma) in zip(ids, member_ratings):
            var = sigma ** 2 + TAU ** 2
            share = var / team_var
            ratings[uid] = (mu + delta_mu * share, math.sqrt(var * max(1 - share * shrink, KAPPA)))
    return chances, factor


@transaction.atomic
def recompute_ratings():
    """Rebuild all rating snapshots from the confirmed results. Returns the number of snapshots."""
    from ..models import RatingSnapshot

    RatingSnapshot.objects.all().delete()
    snapshots = []
    for org in quiz_organizations():
        snapshots += _replay_ratings(org)
    RatingSnapshot.objects.bulk_create(snapshots)
    return len(snapshots)


def _replay_ratings(org):
    from ..models import RatingSnapshot

    ratings = {}
    snapshots = []
    seq = 0
    for result in rated_results(org):
        teams = sorted(result.teams.all(), key=lambda t: t.slot)
        members = [[u.pk for u in team.members.all()] for team in teams]
        before = {uid: display_rating(*ratings.get(uid, (MU, SIGMA))) for ids in members for uid in ids}
        rated = rate_quiz(ratings, [(team.points, ids) for team, ids in zip(teams, members)])
        if rated is None:
            continue
        chances, factor = rated
        seq += 1
        for team, ids, chance in zip(teams, members, chances):
            for uid in ids:
                mu, sigma = ratings[uid]
                rating = display_rating(mu, sigma)
                snapshots.append(RatingSnapshot(
                    user_id=uid, organization=org, result=result, team=team, seq=seq, played_on=result.quiz_date,
                    mu=mu, sigma=sigma, rating_before=before[uid], rating=rating,
                    delta=rating - before[uid], win_chance=chance, margin_factor=factor,
                ))
    return snapshots


def standings(org, user_ids=None):
    """Current rating per player in ``org``: list of dicts sorted by rating, provisional players last.

    ``user_ids`` limits the list (e.g. to players of one competition).
    """
    from ..models import RatingSnapshot

    qs = RatingSnapshot.objects.filter(organization=org).select_related("user").order_by("seq", "id")
    if user_ids is not None:
        qs = qs.filter(user_id__in=user_ids)
    trend_since = timezone.localdate() - datetime.timedelta(days=TREND_DAYS)
    rows = {}
    for snap in qs:
        row = rows.setdefault(snap.user_id, {"user": snap.user, "quizzes": 0, "trend": 0})
        row["quizzes"] += 1
        row["rating"] = snap.rating
        row["last_played"] = snap.played_on
        if snap.played_on >= trend_since:
            row["trend"] += snap.delta
    entries = list(rows.values())
    for entry in entries:
        entry["provisional"] = entry["quizzes"] < PROVISIONAL_QUIZZES
    entries.sort(key=lambda e: (e["provisional"], -e["rating"], e["user"].username.lower()))
    return entries


def current_rating(user, org):
    from ..models import RatingSnapshot

    snap = RatingSnapshot.objects.filter(user=user, organization=org).order_by("-seq").first()
    return snap.rating if snap else DEFAULT_RATING
