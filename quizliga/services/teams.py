"""Fair teams and win chances from the current ratings.

The fair split keeps the team sizes as even as possible (they differ by at most one) and then swaps
players between teams until the pre-quiz win chances are as close to equal as they get (1/k for k
teams). A few random starts keep the result from being the same every time for the same people.
"""

import random

from .rating import MU, SIGMA, team_chances, team_rating

RESTARTS = 4


def current_ratings(org, user_ids):
    """``user id -> (mu, sigma)`` in ``org`` after the latest rated quiz; new players get the defaults."""
    from ..models import RatingSnapshot

    ratings = {uid: (MU, SIGMA) for uid in user_ids}
    for uid, mu, sigma in (RatingSnapshot.objects.filter(organization=org, user_id__in=user_ids).order_by("seq")
                           .values_list("user_id", "mu", "sigma")):
        ratings[uid] = (mu, sigma)
    return ratings


def win_chances(teams, ratings):
    """Pre-quiz win chance per team (``teams``: lists of user ids)."""
    if len(teams) < 2 or not all(teams):
        return [1 / max(len(teams), 1)] * len(teams)
    return team_chances([team_rating([ratings[uid] for uid in team]) for team in teams])


def _cost(teams, ratings):
    chances = win_chances(teams, ratings)
    target = 1 / len(teams)
    return sum((c - target) ** 2 for c in chances)


def _improve(teams, ratings):
    """Swap pairs of players between teams while that brings the chances closer together."""
    best = _cost(teams, ratings)
    improved = True
    while improved:
        improved = False
        for i in range(len(teams)):
            for j in range(i + 1, len(teams)):
                for a in range(len(teams[i])):
                    for b in range(len(teams[j])):
                        teams[i][a], teams[j][b] = teams[j][b], teams[i][a]
                        cost = _cost(teams, ratings)
                        if cost < best - 1e-12:
                            best, improved = cost, True
                        else:
                            teams[i][a], teams[j][b] = teams[j][b], teams[i][a]
    return best


def _deal(order, count):
    """Snake draft: 1-2-3-3-2-1 …, so sizes differ by at most one."""
    teams = [[] for _ in range(count)]
    for index, uid in enumerate(order):
        rnd, pos = divmod(index, count)
        teams[pos if rnd % 2 == 0 else count - 1 - pos].append(uid)
    return teams


def fair_split(org, user_ids, count, rng=None):
    """Split ``user_ids`` into ``count`` teams with chances as equal as possible (ratings in ``org``)."""
    rng = rng or random.Random()
    ratings = current_ratings(org, user_ids)
    count = max(2, min(count, len(user_ids)))
    by_strength = sorted(user_ids, key=lambda uid: -ratings[uid][0])
    best_teams, best_cost = None, None
    for attempt in range(RESTARTS):
        order = list(by_strength) if attempt == 0 else rng.sample(list(user_ids), len(user_ids))
        teams = _deal(order, count)
        cost = _improve(teams, ratings)
        if best_cost is None or cost < best_cost - 1e-12 or (abs(cost - best_cost) < 1e-12 and rng.random() < 0.5):
            best_teams, best_cost = [list(t) for t in teams], cost
    return best_teams, win_chances(best_teams, ratings)
