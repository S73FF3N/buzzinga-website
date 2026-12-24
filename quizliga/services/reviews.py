"""Star reviews (0–5) for played quizzes.

- Only players of the quiz review it, not the quizmaster, and only once it is confirmed.
- Reviews are open for :data:`REVIEW_DAYS` days after the confirmation (for results confirmed
  without a date, e.g. migrated ones, after the quiz date). Within that time a review can be
  changed or withdrawn.
- 0 stars is a real review; "not reviewed" is no row at all.
- Public: average and count. The quizmaster (and the admins of the organisation) also see the
  single reviews and comments, without names and in random order.
"""

import datetime
import random

from django.db.models import Avg, Count, Q
from django.utils import timezone

REVIEW_DAYS = 14
MIN_REVIEWED_QUIZZES = 3   # for the quizmaster leaderboard
PRIOR_REVIEWS = 5          # Bayesian smoothing: as if every quizmaster had 5 reviews at the average


def review_deadline(result):
    start = timezone.localtime(result.confirmed_at).date() if result.confirmed_at else result.quiz_date
    return start + datetime.timedelta(days=REVIEW_DAYS)


def is_open(result):
    return result.is_confirmed and timezone.localdate() <= review_deadline(result)


def is_player(user, result):
    return user.is_authenticated and result.teams.filter(members=user).exists()


def can_review(user, result):
    return is_open(result) and user.pk != result.quizmaster_id and is_player(user, result)


def can_see_details(user, result):
    from gameFiles.services.quiz_results import is_referee

    return is_referee(user, result)


def summary(result):
    data = result.reviews.aggregate(average=Avg("stars"), count=Count("id"))
    return {"average": data["average"], "count": data["count"]}


def anonymous_reviews(result):
    """Stars and comments without names, shuffled so the order does not give anyone away."""
    reviews = [{"stars": r.stars, "comment": r.comment} for r in result.reviews.all()]
    random.shuffle(reviews)
    return reviews


def unreviewed_for(user, org):
    """Confirmed quizzes of ``org`` ``user`` played in, can still review and has not reviewed yet."""
    from gameFiles.models import QuizGameResult

    if not user.is_authenticated or org is None:
        return []
    since = timezone.localdate() - datetime.timedelta(days=REVIEW_DAYS + 1)
    recent = Q(confirmed_at__date__gte=since) | Q(confirmed_at__isnull=True, quiz_date__gte=since)
    candidates = (QuizGameResult.objects.confirmed().of_org(org)
                  .filter(recent, teams__members=user)
                  .exclude(quizmaster=user).exclude(reviews__user=user)
                  .select_related("game_type", "category_ref", "quizmaster").distinct()
                  .order_by("-quiz_date"))
    return [result for result in candidates if is_open(result)]


def quizmaster_standings(results):
    """Quizmaster leaderboard over ``results`` (confirmed quiz results, already filtered).

    Sorted by a smoothed average (Bayes) so a single 5-star review does not win; only quizmasters
    with at least :data:`MIN_REVIEWED_QUIZZES` reviewed quizzes are ranked.
    """
    from ..models import QuizReview

    reviews = QuizReview.objects.filter(result__in=results).select_related("result__quizmaster")
    per_master = {}
    total, count = 0, 0
    for review in reviews:
        master = review.result.quizmaster
        row = per_master.setdefault(master.pk, {"user": master, "stars": 0, "reviews": 0, "quizzes": set()})
        row["stars"] += review.stars
        row["reviews"] += 1
        row["quizzes"].add(review.result_id)
        total += review.stars
        count += 1
    if not count:
        return []
    mean = total / count
    entries = []
    for row in per_master.values():
        reviewed = len(row["quizzes"])
        if reviewed < MIN_REVIEWED_QUIZZES:
            continue
        entries.append({
            "user": row["user"],
            "average": row["stars"] / row["reviews"],
            "score": (PRIOR_REVIEWS * mean + row["stars"]) / (PRIOR_REVIEWS + row["reviews"]),
            "reviews": row["reviews"],
            "quizzes": reviewed,
        })
    entries.sort(key=lambda e: (-e["score"], -e["reviews"]))
    return entries


def category_summary(category):
    from ..models import QuizReview

    data = QuizReview.objects.filter(result__category_ref=category, result__status="confirmed").aggregate(
        average=Avg("stars"), count=Count("id"), quizzes=Count("result", distinct=True))
    return data
