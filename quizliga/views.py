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
