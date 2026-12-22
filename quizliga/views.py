from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from gameFiles.models import QuizGameResult

from .forms import ReviewForm
from .models import QuizReview
from .services import rating, reviews


@login_required
@require_POST
def review_quiz(request, pk):
    result = get_object_or_404(QuizGameResult, pk=pk)
    if not reviews.can_review(request.user, result):
        raise PermissionDenied
    review = QuizReview.objects.filter(result=result, user=request.user).first()
    if request.POST.get("withdraw"):
        if review:
            review.delete()
            messages.info(request, "Deine Bewertung ist zurückgezogen.")
        return redirect("gameFiles:quiz-result-detail", pk=pk)

    form = ReviewForm(request.POST, instance=review)
    if form.is_valid():
        review = form.save(commit=False)
        review.result = result
        review.user = request.user
        review.save()
        messages.success(request, "Danke für deine Bewertung!")
    else:
        messages.error(request, "Bitte wähle 0 bis 5 Sterne.")
    return redirect("gameFiles:quiz-result-detail", pk=pk)


def rating_help(request):
    return render(request, "quizliga/rating_help.html", {
        "start": rating.rating_start(),
        "provisional": rating.PROVISIONAL_QUIZZES,
        "trend_days": rating.TREND_DAYS,
        "review_days": reviews.REVIEW_DAYS,
        "min_reviewed": reviews.MIN_REVIEWED_QUIZZES,
        "factors": [
            ("10 : 9 (fast gleichauf)", rating.margin_factor([10, 9])),
            ("10 : 5", rating.margin_factor([10, 5])),
            ("10 : 0 (letztes Team ohne Punkte)", rating.margin_factor([10, 0])),
        ],
    })


@login_required
def my_profile(request):
    return redirect("quizliga:profile", pk=request.user.pk)


@login_required
def profile(request, pk):
    from django.contrib.auth.models import User

    from .gamification import level_info
    from .models import RatingSnapshot, XPEntry
    from .services import profile as profile_service
    from .services.progress import progress_start, xp_totals

    player = get_object_or_404(User, pk=pk)
    history = list(RatingSnapshot.objects.filter(user=player).select_related("result__game_type").order_by("seq"))
    badges = profile_service.catalog()
    recent = []
    for entry in XPEntry.objects.filter(user=player).select_related("result__game_type").order_by("-seq")[:10]:
        names = [badges[b["key"]].name for b in entry.badges
                 if b["key"] in badges and (not badges[b["key"]].private or player == request.user)]
        recent.append({"entry": entry, "badge_names": names})
    return render(request, "quizliga/profile.html", {
        "player": player,
        "own": player == request.user,
        "level": level_info(xp_totals([player.pk]).get(player.pk, 0)),
        "rating": history[-1] if history else None,
        "rated_quizzes": len(history),
        "chart_labels": [s.played_on.strftime("%d.%m.%y") for s in history],
        "chart_values": [s.rating for s in history],
        "recent_ratings": list(reversed(history[-8:])),
        "skills": profile_service.skills_for(player),
        "badge_groups": profile_service.badges_of(player, request.user),
        "recent_xp": recent,
        "start": progress_start(),
        "provisional": rating.PROVISIONAL_QUIZZES,
    })


@login_required
def badge_list(request):
    from .gamification import RARITY_XP
    from .services import profile as profile_service

    return render(request, "quizliga/badges.html", {
        "groups": profile_service.badge_page(request.user),
        "rarity_xp": RARITY_XP,
    })
