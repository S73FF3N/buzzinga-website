"""Leaderboard of confirmed quiz results.

This is the logic that used to live in ``leaderboard_view``, moved here so it can be tested and
reused. It works on any number of teams per quiz (``QuizTeam``) instead of the fixed four.

Quiz points: per quiz the team scores are shifted so the last team has 0 and scaled so all teams
together have 10. Every player gets their team's value; the leaderboard shows the average.
"""

from collections import defaultdict


def quiz_points(teams):
    """Normalized quiz points per team (dict team -> 0..10), or ``None`` if all teams are level.

    ``teams`` is a list of objects with ``points``.
    """
    if not teams:
        return None
    lowest = min(team.points for team in teams)
    shifted = {team: team.points - lowest for team in teams}
    total = sum(shifted.values())
    if total == 0:
        return None
    return {team: value / total * 10 for team, value in shifted.items()}


def ranked_teams(teams):
    """``[(place, team), ...]`` sorted by points; level teams share a place (1, 1, 3)."""
    ordered = sorted(teams, key=lambda team: (-team.points, team.slot))
    ranked = []
    for index, team in enumerate(ordered):
        if index and team.points == ordered[index - 1].points:
            place = ranked[-1][0]
        else:
            place = index + 1
        ranked.append((place, team))
    return ranked


def _new_stats():
    return {
        'points': 0.0,
        'games': 0,
        'wins': 0,
        'hosts': 0,
        'streak': 0,                    # current win streak (only quizzes played in a team)
        'max_streak': 0,
        'participation_streak': 0,      # current streak of quizzes attended (team or quizmaster)
        'max_participation_streak': 0,
    }


def compute_leaderboard(results):
    """Build the leaderboard from ``results`` (chronological, teams and members prefetched).

    Returns ``(entries, summary)``: entries sorted by average quiz points, then wins; summary has
    the values the awards refer to.
    """
    user_stats = defaultdict(_new_stats)

    for result in results:
        teams = list(result.teams.all())
        members = {team: list(team.members.all()) for team in teams}
        quizmaster = result.quizmaster

        if quizmaster is not None:
            user_stats[quizmaster]['hosts'] += 1

        winners = set()
        if teams:
            best = max(team.points for team in teams)
            for team in teams:
                if team.points == best:
                    for user in members[team]:
                        user_stats[user]['wins'] += 1
                        winners.add(user)

        players = {user for team in teams for user in members[team]}
        present = set(players)
        if quizmaster is not None:
            present.add(quizmaster)

        # Win streak: grows for winners, ends for players who lost and for everyone who missed
        # the quiz. Hosting neither grows nor ends it.
        for user in winners:
            stats = user_stats[user]
            stats['streak'] += 1
            stats['max_streak'] = max(stats['max_streak'], stats['streak'])
        for user in players - winners:
            user_stats[user]['streak'] = 0
        for user in list(user_stats):
            if user not in present:
                user_stats[user]['streak'] = 0

        # Participation streak: playing or hosting counts as being there.
        for user, stats in user_stats.items():
            if user in present:
                stats['participation_streak'] += 1
                stats['max_participation_streak'] = max(stats['max_participation_streak'],
                                                        stats['participation_streak'])
            else:
                stats['participation_streak'] = 0

        normalized = quiz_points(teams)
        if normalized is None:
            continue  # all teams level: the quiz does not count for points and games
        for team, value in normalized.items():
            for user in members[team]:
                user_stats[user]['points'] += value
                user_stats[user]['games'] += 1

    entries = [
        {
            'user': user,
            'avg_points': stats['points'] / stats['games'] if stats['games'] else 0,
            'games': stats['games'],
            'wins': stats['wins'],
            'hosts': stats['hosts'],
            'max_streak': stats['max_streak'],
            'max_participation_streak': stats['max_participation_streak'],
        }
        for user, stats in user_stats.items()
        if stats['games'] > 0 or stats['hosts'] > 0
    ]

    summary = {'max_wins': 0, 'max_win_percentage': 0.0, 'longest_streak': 0, 'longest_participation_streak': 0}
    if entries:
        max_wins = max(e['wins'] for e in entries)
        min_games_for_max_wins = min(e['games'] for e in entries if e['wins'] == max_wins)
        max_hosts = max(e['hosts'] for e in entries)
        max_streak = max(e['max_streak'] for e in entries)
        max_participation = max(e['max_participation_streak'] for e in entries)

        for e in entries:
            e['win_percentage'] = e['wins'] / e['games'] * 100 if e['games'] else 0.0
            e['award_crown'] = e['wins'] == max_wins and e['games'] == min_games_for_max_wins
            e['host_award'] = e['hosts'] == max_hosts and e['hosts'] > 0
            e['hosting'] = e['hosts'] > 0
            e['streak_award'] = e['max_streak'] == max_streak and max_streak > 0
            e['participation_award'] = e['max_participation_streak'] == max_participation and max_participation > 0

        summary = {
            'max_wins': max_wins,
            'max_win_percentage': max(e['win_percentage'] for e in entries),
            'longest_streak': max_streak,
            'longest_participation_streak': max_participation,
        }

    entries.sort(key=lambda e: (-e['avg_points'], -e['wins']))
    return entries, summary
