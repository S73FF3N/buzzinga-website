"""Entering, viewing, correcting and confirming quiz results."""

import datetime

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import QuizGameResultForm, quiz_team_formset
from .models import QuizGameResult
from .services import quiz_results as rules
from .services.leaderboard import quiz_points, ranked_teams
from organizations.access import members_of
from organizations.current import current_competition
from organizations.models import BUZZINGA
from quizliga.access import quizliga_required, result_or_404
from quizliga.forms import ReviewForm
from quizliga import avatar as quiz_avatar
from quizliga.models import QuizPlan
from quizliga.names import name_of
from quizliga.services import profile, rating, reviews, stakes

NEW_RESULT_TEAMS = 4
CELEBRATE_DAYS = 7
SURPRISE_BELOW = 0.3  # a winner with less than 30 % pre-quiz chance is a surprise  # confetti for new badges and level-ups on recent quizzes
MAX_TEAMS = 8


def _prefilled_teams(query, org):
    """Teams passed by the team generator: ``team_1_name=…&team_1=<user id>&team_1=…``."""
    teams = []
    for number in range(1, MAX_TEAMS + 1):
        ids = [value for value in query.getlist(f'team_{number}') if value.isdigit()]
        if not ids:
            continue
        members = list(members_of(org).filter(pk__in=ids).values_list('pk', flat=True))
        if members:
            teams.append({'name': query.get(f'team_{number}_name', '')[:50], 'members': members})
    return teams


def _open_plan(plan_id, org):
    from quizliga.models import QuizPlan

    if not (plan_id or '').isdigit():
        return None
    plan = QuizPlan.objects.filter(pk=plan_id, organization=org).first()
    return plan if plan and stakes.plan_open(plan) else None


def _result_form_page(request, result=None):
    org = request.quiz_org
    creating = result is None
    plan = None
    if creating:
        result = QuizGameResult(created_by=request.user)
        plan = _open_plan(request.GET.get('plan'), org)
        initial_teams = ([{'name': t['name'], 'members': t['members']} for t in plan.teams] if plan
                         else _prefilled_teams(request.GET, org))
        extra = max(NEW_RESULT_TEAMS, len(initial_teams))
    else:
        initial_teams = []
        extra = 1 if result.teams.count() < MAX_TEAMS else 0
    TeamFormSet = quiz_team_formset(extra)

    if request.method == 'POST':
        form = QuizGameResultForm(request.POST, instance=result, org=org, user=request.user)
        formset = TeamFormSet(request.POST, instance=result, prefix='teams', form_kwargs={'org': org})
        form_ok = form.is_valid()
        formset.quizmaster = form.cleaned_data.get('quizmaster') if form_ok else None
        formset.competition = form.cleaned_data.get('competition')
        if form_ok and formset.is_valid():
            with transaction.atomic():
                result = form.save(commit=False)
                rules.apply_status_after_save(result, request.user)
                result.save()
                formset.instance = result
                formset.save()
                linked = plan is not None and stakes.link_result(plan, result)
            if plan is not None and not linked:
                messages.warning(request, "Die Teams weichen vom festgelegten Plan ab. Tipps und Fair-Bonus gelten "
                                          "deshalb nicht für dieses Ergebnis.")
            if result.is_confirmed:
                messages.success(request, "Ergebnis gespeichert.")
            else:
                messages.info(request, f"Ergebnis gespeichert. Es zählt, sobald {name_of(result.quizmaster)} "
                                       "es bestätigt hat.")
            return redirect('gameFiles:quiz-result-detail', pk=result.pk)
    else:
        initial = None
        if creating:
            competition = current_competition(request, BUZZINGA)
            initial = {'quiz_date': timezone.localdate(), 'competition': competition.pk if competition else None}
        form = QuizGameResultForm(instance=result, initial=initial, org=org, user=request.user)
        formset = TeamFormSet(instance=result, prefix='teams', initial=initial_teams or None, form_kwargs={'org': org})

    return render(request, 'quiz_result_form.html', {
        'form': form,
        'formset': formset,
        'result': None if creating else result,
        'needs_confirmation_hint': creating,
        'plan': plan,
    })


def _log(request, result, action, what):
    """Referee actions go to the organisation's log."""
    from organizations.audit import log, name

    log(request.quiz_org, request.user, action,
        f"{name(request.user)} hat das Quiz-Ergebnis vom {result.quiz_date:%d.%m.%Y} "
        f"({result.game_type.name_de}, {result.competition}) {what}")


@quizliga_required
def quiz_result_create(request):
    return _result_form_page(request)


@quizliga_required
def quiz_result_edit(request, pk):
    result = result_or_404(request, pk)
    if not rules.can_edit(request.user, result):
        raise PermissionDenied
    return _result_form_page(request, result)


@quizliga_required
def quiz_result_detail(request, pk):
    result = result_or_404(request, pk, QuizGameResult.objects.with_teams())
    teams = result.team_list()
    points = quiz_points(teams) or {}
    snapshots = {snap.user_id: snap for snap in result.rating_snapshots.all()}
    rows = []
    for place, team in ranked_teams(teams):
        members = [{'user': user, 'rating': snapshots.get(user.pk)} for user in team.members.all()]
        chance = next((m['rating'].win_chance for m in members if m['rating']), None)
        rows.append({'place': place, 'team': team, 'members': members, 'quiz_points': points.get(team),
                     'win_chance': chance})

    prognosis = None
    rated_rows = [row for row in rows if row['win_chance'] is not None]
    if rated_rows and rows[0]['place'] == 1 and sum(1 for row in rows if row['place'] == 1) == 1:
        favourite = max(rated_rows, key=lambda row: row['win_chance'])
        winner = rows[0]
        prognosis = {'favourite': favourite, 'winner': winner, 'hit': favourite is winner,
                     'surprise': winner['win_chance'] is not None and winner['win_chance'] < SURPRISE_BELOW}
    plan = QuizPlan.objects.filter(result=result).first()
    own_review = result.reviews.filter(user=request.user).first()
    gains = sorted(profile.xp_for_result(result, request.user).values(), key=lambda row: -row['xp'])
    recent = result.quiz_date >= timezone.localdate() - datetime.timedelta(days=CELEBRATE_DAYS)
    celebrate = recent and any(row['level_up'] or any(b['new'] for b in row['badges']) for row in gains)
    people = [m['user'] for row in rows for m in row['members']] + [result.quizmaster]
    return render(request, 'quiz_result_detail.html', {
        'result': result,
        'rows': rows,
        'portraits': quiz_avatar.portraits(people, org=request.quiz_org),
        'all_level': bool(teams) and not points,
        'rated': bool(snapshots),
        'rating_start': rating.rating_start(),
        'margin_factor': next(iter(snapshots.values())).margin_factor if snapshots else None,
        'can_confirm': rules.can_confirm(request.user, result),
        'can_edit': rules.can_edit(request.user, result),
        'can_delete': rules.can_delete(request.user, result),
        'gains': gains,
        'prognosis': prognosis,
        'plan': plan,
        'celebrate': celebrate,
        'review_summary': reviews.summary(result),
        'can_review': reviews.can_review(request.user, result),
        'review_deadline': reviews.review_deadline(result),
        'own_review': own_review,
        'review_form': ReviewForm(instance=own_review),
        'review_details': reviews.anonymous_reviews(result) if reviews.can_see_details(request.user, result) else None,
    })


@quizliga_required
@require_POST
def quiz_result_confirm(request, pk):
    result = result_or_404(request, pk)
    if not rules.can_confirm(request.user, result):
        raise PermissionDenied
    rules.confirm(result, request.user)
    _log(request, result, "result.confirmed", "bestätigt")
    messages.success(request, "Ergebnis bestätigt. Es zählt jetzt für die Rangliste.")
    return redirect('gameFiles:quiz-result-detail', pk=pk)


@quizliga_required
@require_POST
def quiz_result_reject(request, pk):
    result = result_or_404(request, pk)
    if not rules.can_confirm(request.user, result):
        raise PermissionDenied
    reason = request.POST.get('reason', '').strip()
    if not reason:
        messages.error(request, "Bitte gib einen Grund an, damit das Ergebnis korrigiert werden kann.")
        return redirect('gameFiles:quiz-result-detail', pk=pk)
    rules.reject(result, request.user, reason)
    _log(request, result, "result.rejected", f"abgelehnt ({reason[:80]})")
    messages.info(request, "Ergebnis abgelehnt.")
    return redirect('gameFiles:quiz-result-detail', pk=pk)


@quizliga_required
def quiz_result_delete(request, pk):
    result = result_or_404(request, pk)
    if not rules.can_delete(request.user, result):
        raise PermissionDenied
    if request.method == 'POST':
        _log(request, result, "result.deleted", "gelöscht")
        result.delete()
        messages.success(request, "Ergebnis gelöscht.")
        return redirect('gameFiles:leaderboard')
    return render(request, 'quiz_result_delete.html', {'result': result})
