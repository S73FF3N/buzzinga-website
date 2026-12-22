import random
from collections import defaultdict
from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase

from gameFiles.models import QuizGameResult
from gameFiles.services.leaderboard import compute_leaderboard, quiz_points, ranked_teams

from .helpers import QuizFixtures


def old_leaderboard(results):
    """The algorithm of the former ``leaderboard_view`` (fixed team1..team4), kept as reference."""
    user_stats = defaultdict(lambda: {'points': 0.0, 'games': 0, 'wins': 0, 'hosts': 0, 'streak': 0,
                                      'max_streak': 0, 'participation_streak': 0, 'max_participation_streak': 0})
    for result in results:
        scores = {f'team{i}': result[f'team{i}_points'] for i in range(1, 5)}
        if result['quizmaster'] is not None:
            user_stats[result['quizmaster']]['hosts'] += 1
        max_score = max(scores.values())
        winners = set()
        for team_key in [t for t, s in scores.items() if s == max_score]:
            for user in result[f'{team_key}_users']:
                user_stats[user]['wins'] += 1
                winners.add(user)
        players = set().union(*(result[f'team{i}_users'] for i in range(1, 5)))
        participants_all = set(players) | ({result['quizmaster']} if result['quizmaster'] else set())
        for user in winners:
            if user in players:
                user_stats[user]['streak'] += 1
                user_stats[user]['max_streak'] = max(user_stats[user]['max_streak'], user_stats[user]['streak'])
        for user in players:
            if user not in winners:
                user_stats[user]['streak'] = 0
        for user in list(user_stats.keys()):
            if user not in participants_all:
                user_stats[user]['streak'] = 0
        for user in user_stats.keys():
            if user in participants_all:
                user_stats[user]['participation_streak'] += 1
                user_stats[user]['max_participation_streak'] = max(user_stats[user]['max_participation_streak'],
                                                                   user_stats[user]['participation_streak'])
            else:
                user_stats[user]['participation_streak'] = 0
        min_score = min(scores.values())
        shifted = {t: s - min_score for t, s in scores.items()}
        total = sum(shifted.values())
        if total == 0:
            continue
        for team_key, value in shifted.items():
            for user in result[f'{team_key}_users']:
                user_stats[user]['points'] += value / total * 10
                user_stats[user]['games'] += 1
    return {u: s for u, s in user_stats.items() if s['games'] > 0 or s['hosts'] > 0}


class FakeTeam(SimpleNamespace):
    """Stand-in for QuizTeam: ``members.all()`` like a related manager."""

    def __hash__(self):
        return id(self)

    def __eq__(self, other):
        return self is other


def fake_result(old):
    teams = []
    for i in range(1, 5):
        users = old[f'team{i}_users']
        teams.append(FakeTeam(slot=i, points=old[f'team{i}_points'],
                              members=SimpleNamespace(all=lambda users=users: list(users))))
    return SimpleNamespace(quizmaster=old['quizmaster'], teams=SimpleNamespace(all=lambda: teams))


class SameAsBeforeTests(SimpleTestCase):
    """For quizzes with four filled teams the leaderboard must not change."""

    def test_random_histories_match_the_old_algorithm(self):
        rng = random.Random(7)
        people = [f"u{i}" for i in range(12)]
        for _ in range(30):
            history = []
            for _ in range(rng.randint(1, 15)):
                pool = rng.sample(people, rng.randint(5, 12))
                quizmaster, players = pool[0], pool[1:]
                teams = [players[i::4] for i in range(4)]
                old = {'quizmaster': quizmaster}
                for i, members in enumerate(teams, start=1):
                    old[f'team{i}_users'] = members
                    old[f'team{i}_points'] = rng.choice([0, 1, 2, 3, 5, 5, 8])
                history.append(old)

            expected = old_leaderboard(history)
            entries, _ = compute_leaderboard([fake_result(r) for r in history])
            got = {e['user']: e for e in entries}
            self.assertEqual(set(got), set(expected))
            for user, stats in expected.items():
                entry = got[user]
                avg = stats['points'] / stats['games'] if stats['games'] else 0
                self.assertAlmostEqual(entry['avg_points'], avg)
                for key in ['games', 'wins', 'hosts', 'max_streak', 'max_participation_streak']:
                    self.assertEqual(entry[key], stats[key], (user, key))


class QuizPointsTests(SimpleTestCase):
    def team(self, points, slot=1):
        return FakeTeam(points=points, slot=slot)

    def test_last_team_gets_zero_and_all_sum_to_ten(self):
        a, b, c = self.team(9), self.team(7), self.team(5)
        points = quiz_points([a, b, c])
        self.assertAlmostEqual(points[a], 10 * 4 / 6)
        self.assertAlmostEqual(points[b], 10 * 2 / 6)
        self.assertEqual(points[c], 0)

    def test_all_level_is_none(self):
        self.assertIsNone(quiz_points([self.team(3), self.team(3)]))
        self.assertIsNone(quiz_points([]))

    def test_ranked_teams_share_places(self):
        a, b, c = self.team(5, 1), self.team(8, 2), self.team(5, 3)
        self.assertEqual([(p, t.slot) for p, t in ranked_teams([a, b, c])], [(1, 2), (2, 1), (2, 3)])


class LeaderboardFromDatabaseTests(QuizFixtures, TestCase):
    def test_only_confirmed_results_count(self):
        self.quiz([(5, ["anna"]), (1, ["ben"])], day=1)
        self.quiz([(1, ["anna"]), (9, ["ben"])], day=2, status=QuizGameResult.PENDING)
        self.quiz([(1, ["anna"]), (9, ["ben"])], day=3, status=QuizGameResult.REJECTED)
        entries, summary = compute_leaderboard(QuizGameResult.objects.confirmed().with_teams())
        by_name = {e['user'].username: e for e in entries}
        self.assertEqual(by_name['anna']['wins'], 1)
        self.assertEqual(by_name['ben']['wins'], 0)
        self.assertEqual(by_name['quizmaster']['hosts'], 1)
        self.assertEqual(summary['max_wins'], 1)

    def test_three_teams_score_like_four(self):
        # With three real teams the last one gets 0, as with four (no phantom team any more).
        self.quiz([(9, ["anna"]), (7, ["ben"]), (5, ["carla"])])
        entries, _ = compute_leaderboard(QuizGameResult.objects.confirmed().with_teams())
        by_name = {e['user'].username: e for e in entries}
        self.assertAlmostEqual(by_name['anna']['avg_points'], 10 * 4 / 6)
        self.assertEqual(by_name['carla']['avg_points'], 0)
