"""Entering, viewing, correcting and confirming quiz results."""

import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import QuizGameResultForm, quiz_team_formset
from .models import QuizGameResult
from .services import quiz_results as rules
from .services.leaderboard import quiz_points, ranked_teams
from quizliga.forms import ReviewForm
from quizliga import avatar as quiz_avatar
from quizliga.services import profile, rating, reviews

NEW_RESULT_TEAMS = 4
CELEBRATE_DAYS = 7  # confetti for new badges and level-ups on recent quizzes
MAX_TEAMS = 8


def _prefilled_teams(query):
    """Teams passed by the team generator: ``team_1_name=…&team_1=<user id>&team_1=…``."""
    teams = []
    for number in range(1, MAX_TEAMS + 1):
        ids = [value for value in query.getlist(f'team_{number}') if value.isdigit()]
        if not ids:
            continue
        members = list(User.objects.filter(pk__in=ids).values_list('pk', flat=True))
        if members:
            teams.append({'name': query.get(f'team_{number}_name', '')[:50], 'members': members})
    return teams


def _result_form_page(request, result=None):
    creating = result is None
    if creating:
        result = QuizGameResult(created_by=request.user)
        initial_teams = _prefilled_teams(request.GET)
        extra = max(NEW_RESULT_TEAMS, len(initial_teams))
    else:
        initial_teams = []
        extra = 1 if result.teams.count() < MAX_TEAMS else 0
    TeamFormSet = quiz_team_formset(extra)

    if request.method == 'POST':
        form = QuizGameResultForm(request.POST, instance=result)
        formset = TeamFormSet(request.POST, instance=result, prefix='teams')
        form_ok = form.is_valid()
        formset.quizmaster = form.cleaned_data.get('quizmaster') if form_ok else None
        if form_ok and formset.is_valid():
            with transaction.atomic():
                result = form.save(commit=False)
                rules.apply_status_after_save(result, request.user)
                result.save()
                formset.instance = result
                formset.save()
            if result.is_confirmed:
                messages.success(request, "Ergebnis gespeichert.")
            else:
                messages.info(request, f"Ergebnis gespeichert. Es zählt, sobald {result.quizmaster.username} "
                                       "es bestätigt hat.")
            return redirect('gameFiles:quiz-result-detail', pk=result.pk)
    else:
        initial = {'quiz_date': timezone.localdate()} if creating else None
        form = QuizGameResultForm(instance=result, initial=initial)
        formset = TeamFormSet(instance=result, prefix='teams', initial=initial_teams or None)

    return render(request, 'quiz_result_form.html', {
        'form': form,
        'formset': formset,
        'result': None if creating else result,
        'needs_confirmation_hint': creating,
    })


@login_required
def quiz_result_create(request):
    return _result_form_page(request)


@login_required
def quiz_result_edit(request, pk):
    result = get_object_or_404(QuizGameResult, pk=pk)
    if not rules.can_edit(request.user, result):
        raise PermissionDenied
    return _result_form_page(request, result)


@login_required
def quiz_result_detail(request, pk):
    result = get_object_or_404(QuizGameResult.objects.with_teams(), pk=pk)
    teams = result.team_list()
    points = quiz_points(teams) or {}
    snapshots = {snap.user_id: snap for snap in result.rating_snapshots.all()}
    rows = []
    for place, team in ranked_teams(teams):
        members = [{'user': user, 'rating': snapshots.get(user.pk)} for user in team.members.all()]
        chance = next((m['rating'].win_chance for m in members if m['rating']), None)
        rows.append({'place': place, 'team': team, 'members': members, 'quiz_points': points.get(team),
                     'win_chance': chance})

    own_review = result.reviews.filter(user=request.user).first()
    gains = sorted(profile.xp_for_result(result, request.user).values(), key=lambda row: -row['xp'])
    recent = result.quiz_date >= timezone.localdate() - datetime.timedelta(days=CELEBRATE_DAYS)
    celebrate = recent and any(row['level_up'] or any(b['new'] for b in row['badges']) for row in gains)
    people = [m['user'] for row in rows for m in row['members']] + [result.quizmaster]
    return render(request, 'quiz_result_detail.html', {
        'result': result,
        'rows': rows,
        'portraits': quiz_avatar.portraits(people),
        'all_level': bool(teams) and not points,
        'rated': bool(snapshots),
        'rating_start': rating.rating_start(),
        'margin_factor': next(iter(snapshots.values())).margin_factor if snapshots else None,
        'can_confirm': rules.can_confirm(request.user, result),
        'can_edit': rules.can_edit(request.user, result),
        'can_delete': rules.can_delete(request.user, result),
        'gains': gains,
        'celebrate': celebrate,
        'review_summary': reviews.summary(result),
        'can_review': reviews.can_review(request.user, result),
        'review_deadline': reviews.review_deadline(result),
        'own_review': own_review,
        'review_form': ReviewForm(instance=own_review),
        'review_details': reviews.anonymous_reviews(result) if reviews.can_see_details(request.user, result) else None,
    })


@login_required
@require_POST
def quiz_result_confirm(request, pk):
    result = get_object_or_404(QuizGameResult, pk=pk)
    if not rules.can_confirm(request.user, result):
        raise PermissionDenied
    rules.confirm(result, request.user)
    messages.success(request, "Ergebnis bestätigt. Es zählt jetzt für die Rangliste.")
    return redirect('gameFiles:quiz-result-detail', pk=pk)


@login_required
@require_POST
def quiz_result_reject(request, pk):
    result = get_object_or_404(QuizGameResult, pk=pk)
    if not rules.can_confirm(request.user, result):
        raise PermissionDenied
    reason = request.POST.get('reason', '').strip()
    if not reason:
        messages.error(request, "Bitte gib einen Grund an, damit das Ergebnis korrigiert werden kann.")
        return redirect('gameFiles:quiz-result-detail', pk=pk)
    rules.reject(result, request.user, reason)
    messages.info(request, "Ergebnis abgelehnt.")
    return redirect('gameFiles:quiz-result-detail', pk=pk)


@login_required
def quiz_result_delete(request, pk):
    result = get_object_or_404(QuizGameResult, pk=pk)
    if not rules.can_delete(request.user, result):
        raise PermissionDenied
    if request.method == 'POST':
        result.delete()
        messages.success(request, "Ergebnis gelöscht.")
        return redirect('gameFiles:leaderboard')
    return render(request, 'quiz_result_delete.html', {'result': result})
