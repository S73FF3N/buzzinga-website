from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from gameFiles.models import QuizGameResult

from .helpers import QuizFixtures
from organizations.models import CompetitionMember, Membership


class ResultFormMixin:
    def post_data(self, teams, quizmaster=None, **overrides):
        """Form data for the result page; ``teams``: list of (points, [usernames], name)."""
        data = {
            'game_type': self.game_type.pk,
            'category_ref': self.category.pk,
            'category': '',
            'competition': self.group.pk,
            'quiz_date': '2026-12-20',
            'quizmaster': (quizmaster or self.qm).pk,
            'teams-TOTAL_FORMS': str(len(teams)),
            'teams-INITIAL_FORMS': '0',
            'teams-MIN_NUM_FORMS': '0',
            'teams-MAX_NUM_FORMS': '8',
        }
        for i, (points, names, *name) in enumerate(teams):
            data[f'teams-{i}-points'] = '' if points is None else str(points)
            data[f'teams-{i}-name'] = name[0] if name else ''
            data[f'teams-{i}-members'] = [self.users[n].pk for n in names]
        data.update(overrides)
        return data


class CreateResultTests(QuizFixtures, ResultFormMixin, TestCase):
    url = reverse('gameFiles:quiz-result-create')

    def test_login_required(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_form_page_renders(self):
        self.client.force_login(self.users['anna'])
        response = self.client.get(self.url)
        self.assertContains(response, 'teams-3-points')  # four empty teams to start with

    def test_quizmaster_entry_counts_right_away(self):
        self.client.force_login(self.qm)
        response = self.client.post(self.url, self.post_data(
            [(8, ['anna', 'ben'], 'Die Ratefüchse'), (5, ['carla']), (None, [])]))
        result = QuizGameResult.objects.get()
        self.assertRedirects(response, reverse('gameFiles:quiz-result-detail', args=[result.pk]))
        self.assertEqual(result.status, QuizGameResult.CONFIRMED)
        self.assertEqual(result.confirmed_by, self.qm)
        self.assertEqual(result.created_by, self.qm)
        self.assertEqual(result.category, 'Flaggen')
        teams = result.team_list()
        self.assertEqual([(t.slot, t.points, t.label) for t in teams], [(1, 8, 'Die Ratefüchse'), (2, 5, 'Team 2')])
        self.assertEqual(set(teams[0].members.values_list('username', flat=True)), {'anna', 'ben'})

    def test_entry_by_someone_else_waits_for_the_quizmaster(self):
        self.client.force_login(self.users['anna'])
        self.client.post(self.url, self.post_data([(8, ['anna']), (5, ['ben'])]))
        result = QuizGameResult.objects.get()
        self.assertEqual(result.status, QuizGameResult.PENDING)
        self.assertIsNone(result.confirmed_by)

    def test_quizmaster_without_login_confirms_right_away(self):
        ghost = User.objects.create_user('ghost')  # no usable password
        Membership.objects.create(user=ghost, organization=self.org)
        CompetitionMember.objects.create(competition=self.group, user=ghost)
        self.client.force_login(self.users['anna'])
        self.client.post(self.url, self.post_data([(8, ['anna']), (5, ['ben'])], quizmaster=ghost))
        self.assertEqual(QuizGameResult.objects.get().status, QuizGameResult.CONFIRMED)

    def test_needs_two_teams(self):
        self.client.force_login(self.qm)
        response = self.client.post(self.url, self.post_data([(8, ['anna']), (None, [])]))
        self.assertContains(response, 'mindestens 2 Teams')
        self.assertFalse(QuizGameResult.objects.exists())

    def test_player_in_two_teams_is_refused(self):
        self.client.force_login(self.qm)
        response = self.client.post(self.url, self.post_data([(8, ['anna']), (5, ['anna', 'ben'])]))
        self.assertContains(response, 'anna steht in zwei Teams')

    def test_quizmaster_cannot_play(self):
        self.client.force_login(self.qm)
        response = self.client.post(self.url, self.post_data([(8, ['anna', 'quizmaster']), (5, ['ben'])]))
        self.assertContains(response, 'ist Quizmaster')

    def test_team_needs_points_and_players(self):
        self.client.force_login(self.qm)
        response = self.client.post(self.url, self.post_data([(8, ['anna']), (None, ['ben'])]))
        self.assertFalse(QuizGameResult.objects.exists())
        self.assertEqual(response.status_code, 200)

    def test_category_text_without_website_category(self):
        self.client.force_login(self.qm)
        self.client.post(self.url, self.post_data([(8, ['anna']), (5, ['ben'])], category_ref='', category='Eigenbau'))
        result = QuizGameResult.objects.get()
        self.assertIsNone(result.category_ref)
        self.assertEqual(result.category_label, 'Eigenbau')

    def test_some_category_is_required(self):
        self.client.force_login(self.qm)
        response = self.client.post(self.url, self.post_data([(8, ['anna']), (5, ['ben'])], category_ref=''))
        self.assertContains(response, 'Wähle eine Kategorie')

    def test_prefill_from_team_generator(self):
        self.client.force_login(self.users['anna'])
        anna, ben = self.users['anna'], self.users['ben']
        response = self.client.get(f"{self.url}?team_1_name=Die+Eulen&team_1={anna.pk}&team_2={ben.pk}")
        formset = response.context['formset']
        self.assertEqual(formset.forms[0].initial, {'name': 'Die Eulen', 'members': [anna.pk]})
        self.assertEqual(formset.forms[1].initial['members'], [ben.pk])

    def test_prefilled_team_without_points_is_not_dropped(self):
        self.client.force_login(self.qm)
        data = self.post_data([(8, ['anna']), (None, ['ben'])])
        response = self.client.post(f"{self.url}?team_1={self.users['anna'].pk}&team_2={self.users['ben'].pk}", data)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(QuizGameResult.objects.exists())


class ConfirmRejectTests(QuizFixtures, ResultFormMixin, TestCase):
    def setUp(self):
        self.result = self.quiz([(8, ['anna']), (5, ['ben'])], status=QuizGameResult.PENDING,
                                created_by=self.users['anna'])

    def test_quizmaster_confirms(self):
        self.client.force_login(self.qm)
        self.client.post(reverse('gameFiles:quiz-result-confirm', args=[self.result.pk]))
        self.result.refresh_from_db()
        self.assertEqual(self.result.status, QuizGameResult.CONFIRMED)
        self.assertEqual(self.result.confirmed_by, self.qm)

    def test_players_cannot_confirm(self):
        for name in ['anna', 'ben']:
            self.client.force_login(self.users[name])
            response = self.client.post(reverse('gameFiles:quiz-result-confirm', args=[self.result.pk]))
            self.assertEqual(response.status_code, 403)

    def test_staff_confirms(self):
        self.client.force_login(self.admin)
        self.client.post(reverse('gameFiles:quiz-result-confirm', args=[self.result.pk]))
        self.result.refresh_from_db()
        self.assertEqual(self.result.status, QuizGameResult.CONFIRMED)

    def test_reject_needs_reason_then_creator_corrects(self):
        self.client.force_login(self.qm)
        url = reverse('gameFiles:quiz-result-reject', args=[self.result.pk])
        self.client.post(url, {'reason': ''})
        self.result.refresh_from_db()
        self.assertEqual(self.result.status, QuizGameResult.PENDING)
        self.client.post(url, {'reason': 'Ben hatte 6 Punkte'})
        self.result.refresh_from_db()
        self.assertEqual(self.result.status, QuizGameResult.REJECTED)
        self.assertEqual(self.result.rejection_reason, 'Ben hatte 6 Punkte')

        self.client.force_login(self.users['anna'])
        team1, team2 = self.result.team_list()
        data = self.post_data([(8, ['anna']), (6, ['ben'])])
        data.update({'teams-INITIAL_FORMS': '2', 'teams-0-id': team1.pk, 'teams-1-id': team2.pk,
                     'teams-0-result': self.result.pk, 'teams-1-result': self.result.pk})
        response = self.client.post(reverse('gameFiles:quiz-result-edit', args=[self.result.pk]), data)
        self.assertRedirects(response, reverse('gameFiles:quiz-result-detail', args=[self.result.pk]))
        self.result.refresh_from_db()
        self.assertEqual(self.result.status, QuizGameResult.PENDING)
        self.assertEqual(self.result.rejection_reason, '')
        self.assertEqual([t.points for t in self.result.team_list()], [8, 6])

    def test_detail_page(self):
        self.client.force_login(self.qm)
        response = self.client.get(reverse('gameFiles:quiz-result-detail', args=[self.result.pk]))
        self.assertContains(response, 'wartet auf quizmaster')
        self.assertContains(response, 'Bestätigen')

    def test_leaderboard_lists_open_result_for_quizmaster(self):
        self.client.force_login(self.qm)
        response = self.client.get(reverse('gameFiles:leaderboard'))
        self.assertContains(response, 'Zu erledigen')
        self.assertContains(response, 'bitte bestätigen')
        self.assertEqual(response.context['leaderboard'], [])  # pending results do not count


class EditDeleteTests(QuizFixtures, ResultFormMixin, TestCase):
    def setUp(self):
        self.result = self.quiz([(8, ['anna']), (5, ['ben']), (3, ['carla'])], created_by=self.users['anna'])

    def edit_data(self, teams, delete=()):
        data = self.post_data([(p, names) for p, names in teams])
        existing = self.result.team_list()
        data['teams-INITIAL_FORMS'] = str(len(existing))
        for i, team in enumerate(existing):
            data[f'teams-{i}-id'] = team.pk
            data[f'teams-{i}-result'] = self.result.pk
        for i in delete:
            data[f'teams-{i}-DELETE'] = 'on'
        return data

    def test_creator_cannot_change_a_confirmed_result(self):
        self.client.force_login(self.users['anna'])
        self.assertEqual(self.client.get(reverse('gameFiles:quiz-result-edit', args=[self.result.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('gameFiles:quiz-result-delete', args=[self.result.pk])).status_code, 403)

    def test_quizmaster_removes_a_team_and_slots_are_renumbered(self):
        self.client.force_login(self.qm)
        data = self.edit_data([(8, ['anna']), (5, ['ben']), (3, ['carla'])], delete=[1])
        response = self.client.post(reverse('gameFiles:quiz-result-edit', args=[self.result.pk]), data)
        self.assertEqual(response.status_code, 302)
        self.result.refresh_from_db()
        self.assertEqual([(t.slot, t.points) for t in self.result.team_list()], [(1, 8), (2, 3)])
        self.assertEqual(self.result.status, QuizGameResult.CONFIRMED)

    def test_staff_deletes(self):
        self.client.force_login(self.admin)
        url = reverse('gameFiles:quiz-result-delete', args=[self.result.pk])
        self.assertContains(self.client.get(url), 'Endgültig löschen')
        self.client.post(url)
        self.assertFalse(QuizGameResult.objects.exists())


class ApiAndLeaderboardTests(QuizFixtures, TestCase):
    def test_api_lists_only_confirmed_results_with_team_names(self):
        confirmed = self.quiz([(8, ['anna']), (5, ['ben'])])
        self.quiz([(8, ['anna']), (5, ['ben'])], status=QuizGameResult.PENDING)
        self.client.force_login(self.users['carla'])
        data = self.client.get(reverse('gameFiles:quiz_results_api')).json()['results']
        self.assertEqual([r['id'] for r in data], [confirmed.pk])
        self.assertEqual(data[0]['teams'][0], {'name': 'Team 1', 'users': ['anna'], 'points': 8})
        self.assertEqual(data[0]['url'], reverse('gameFiles:quiz-result-detail', args=[confirmed.pk]))

    def test_team_generator_links_to_prefilled_form(self):
        self.client.force_login(self.users['anna'])
        names = ['anna', 'ben', 'carla', 'dirk', 'emil']
        response = self.client.post(reverse('quizliga:teams'), {
            'action': 'generate', 'users': [self.users[n].pk for n in names], 'team_count': '2'})
        teams = response.context['generated']
        self.assertEqual(len(teams), 2)
        self.assertEqual(sorted(len(t['users']) for t in teams), [2, 3])
        self.assertIn('team_2=', response.context['prefill_url'])
        self.assertContains(response, 'Teams festlegen')
        self.assertContains(response, 'Nur Ergebnis eintragen')
