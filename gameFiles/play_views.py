"""Bereich Spielen: start a round, play it (a page plus a small JSON API), see the result."""

import json

from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from .models import Category, PlayRound
from .services import play


def _round_or_404(request, token):
    round_ = get_object_or_404(PlayRound.objects.select_related("category__game_type"), token=token)
    if not play.owned(round_, request):
        raise Http404
    return round_


@require_POST
def start(request, pk):
    category = get_object_or_404(Category.objects.select_related("game_type"), pk=pk)
    if not play.may_view(category, request.user):
        raise Http404
    preview = bool(request.POST.get("probe")) or category.private
    kind = play.playable(category, request.user, preview)
    if kind is None:
        messages.error(request, "Dieses Quiz kann noch nicht online gespielt werden.")
        return redirect("play:quiz", pk=pk)
    try:
        length = int(request.POST.get("length", 0))
    except ValueError:
        length = 0
    if length not in play.LENGTHS[kind]:
        length = 0
    round_ = play.start(category, request.user, request.session, length, preview)
    return redirect("play:round", token=round_.token)


def round_page(request, token):
    round_ = _round_or_404(request, token)
    category = round_.category
    if not round_.finished:
        return render(request, "play_round.html", {
            "round": round_, "category": category,
            "question_url": reverse("play:question", args=[round_.token]),
            "answer_url": reverse("play:answer", args=[round_.token]),
        })
    best = play.best_of(category, request.user)
    top, everyone = play.leaderboard(category)
    place = next((e["place"] for e in everyone if e["round"].pk == round_.pk), None)
    return render(request, "play_result.html", {
        "leaders": top, "place": place, "ranked_length": play.ranked_length(category, round_.kind),
        "share_url": request.build_absolute_uri(reverse("play:quiz", args=[category.pk])),
        "round": round_, "category": category, "answers": round_.answers.all(), "best": best,
        "new_best": best is not None and round_.user_id == request.user.pk and best == round_.percent,
        "lengths": play.length_choices(round_.kind, play.elements(category, request.user, round_.kind,
                                                                  round_.preview).count()),
        "length": round_.length,
    })


@require_GET
def question(request, token):
    round_ = _round_or_404(request, token)
    data = play.question(round_)
    if data["done"]:
        data["url"] = reverse("play:round", args=[round_.token])
    return JsonResponse(data)


@require_POST
def answer(request, token):
    round_ = _round_or_404(request, token)
    try:
        payload = json.loads(request.body or b"{}")
        if not isinstance(payload, dict):
            raise ValueError
    except ValueError:
        return JsonResponse({"error": "Ungültige Anfrage."}, status=400)
    try:
        result = play.answer(round_, payload)
    except play.PlayError as error:
        return JsonResponse({"error": str(error)}, status=409)
    if result.get("done"):
        result["url"] = reverse("play:round", args=[round_.token])
    return JsonResponse(result)
