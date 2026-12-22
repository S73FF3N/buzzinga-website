"""Quiz rating with OpenSkill (Weng-Lin, Plackett-Luce).

Every confirmed quiz from :func:`rating_start` on is a contest of 2–8 teams, ranked by points
(level teams share a rank). Plackett-Luce adds up the strength of a team's players, so a team of
three is expected to beat a team of two, and winning as the smaller team brings more.

Displayed rating: ``1000 + 40·(μ − 3σ)``, like the Kickerliga. A new player starts at 1000.

Points gap: the change in μ is scaled by how clear the quiz was, from ×0.75 (all teams almost
level) to ×1.25 (last team without points): ``0.75 + 0.5·(best − worst) / best``.

Not rated: quizzes before the start date (no retroactive rating), unconfirmed results, quizzes in
which all teams are level, and the quizmaster (who does not play).

Ratings are derived: :func:`recompute_ratings` replays the whole history. With a few hundred
quizzes a year that takes milliseconds and keeps corrections consistent.
"""

import datetime

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from openskill.models import PlackettLuce

MU = 25.0
SIGMA = MU / 3
BASE = 1000
SCALE = 40
TAU = 0.3  # keeps established ratings moving (see kicker/services/rating.py)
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


def rated_results():
    from gameFiles.models import QuizGameResult

    return (QuizGameResult.objects.confirmed()
            .filter(quiz_date__gte=rating_start())
            .prefetch_related("teams__members")
            .order_by("quiz_date", "created_at", "id"))


def rate_quiz(ratings, teams):
    """Rate one quiz. ``teams``: list of ``(points, [user ids])``; ``ratings``: user id -> (mu, sigma).

    Updates ``ratings`` in place and returns ``(win_chances, factor)`` with the pre-quiz chance of
    every team, or ``None`` if the quiz is not rated (all teams level).
    """
    points = [p for p, _ in teams]
    if len(teams) < 2 or len(set(points)) == 1:
        return None
    before = [[_model.rating(*ratings.get(uid, (MU, SIGMA))) for uid in members] for _, members in teams]
    chances = _model.predict_win(before)
    after = _model.rate(before, ranks=ranks(points))
    factor = margin_factor(points)
    for (_, members), old_team, new_team in zip(teams, before, after):
        for uid, old, new in zip(members, old_team, new_team):
            ratings[uid] = (old.mu + (new.mu - old.mu) * factor, new.sigma)
    return chances, factor


@transaction.atomic
def recompute_ratings():
    """Rebuild all rating snapshots from the confirmed results. Returns the number of snapshots."""
    from ..models import RatingSnapshot

    RatingSnapshot.objects.all().delete()
    ratings = {}
    snapshots = []
    seq = 0
    for result in rated_results():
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
                    user_id=uid, result=result, team=team, seq=seq, played_on=result.quiz_date,
                    mu=mu, sigma=sigma, rating_before=before[uid], rating=rating,
                    delta=rating - before[uid], win_chance=chance, margin_factor=factor,
                ))
    RatingSnapshot.objects.bulk_create(snapshots)
    return len(snapshots)


def _recompute_after_commit():
    recompute_ratings()


def schedule_recompute():
    """Recompute once when the current transaction commits (right away outside a transaction).

    Saving a result with its teams fires many signals; this collapses them into one recompute.
    """
    connection = transaction.get_connection()
    if any(entry[1] is _recompute_after_commit for entry in connection.run_on_commit):
        return
    transaction.on_commit(_recompute_after_commit)


def standings(user_ids=None):
    """Current rating per player: list of dicts sorted by rating, provisional players last.

    ``user_ids`` limits the list (e.g. to players of one competition).
    """
    from ..models import RatingSnapshot

    qs = RatingSnapshot.objects.select_related("user").order_by("seq", "id")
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


def current_rating(user):
    from ..models import RatingSnapshot

    snap = RatingSnapshot.objects.filter(user=user).order_by("-seq").first()
    return snap.rating if snap else DEFAULT_RATING
