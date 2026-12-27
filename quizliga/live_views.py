"""Live-Quiz at a Quizabend: start it, run it as quizmaster, show it on a second screen.

The quizmaster's page and the screen ask the server for the state (``stand/``) and redraw; only the
quizmaster sends actions (``aktion/``). No WebSockets: the screen asks again every second.
"""

import datetime
import json

from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from organizations.current import current_competition
from organizations.models import BUZZINGA

from .access import quizliga_api_required, quizliga_required
from .forms import LiveSetupForm, live_team_formset
from .models import LiveGame, QuizPlan
from .services import live, stakes

NEW_TEAMS = 4
SHOWN_HOURS = 12  # running games older than this are not listed any more


def running_games(org):
    """Live-Quizze of ``org`` running now (not the forgotten ones)."""
    since = timezone.now() - datetime.timedelta(hours=SHOWN_HOURS)
    return (LiveGame.objects.filter(organization=org, status=LiveGame.RUNNING, updated_at__gte=since)
            .select_related("category", "quizmaster"))


def _game(request, token):
    return get_object_or_404(LiveGame.objects.select_related("category", "category__game_type"),
                             token=token, organization=request.quiz_org)


@quizliga_required
def live_new(request):
    """Choose competition, quiz and teams, then start. ``?plan=`` takes the teams of an open plan,
    ``team_1=…&team_1_name=…`` those of the team generator."""
    from gameFiles.quiz_views import _prefilled_teams

    org = request.quiz_org
    plan_id = request.POST.get("plan") or request.GET.get("plan") or ""
    plan = QuizPlan.objects.filter(pk=plan_id, organization=org).first() if plan_id.isdigit() else None
    if plan is not None and not stakes.plan_open(plan):
        plan = None
    initial_teams = ([{"name": t["name"], "members": t["members"]} for t in plan.teams] if plan
                     else _prefilled_teams(request.GET, org))
    TeamFormSet = live_team_formset(max(NEW_TEAMS, len(initial_teams)) - len(initial_teams))

    if request.method == "POST":
        form = LiveSetupForm(request.POST, org=org, user=request.user)
        formset = TeamFormSet(request.POST, prefix="teams", form_kwargs={"org": org})
        formset.quizmaster = request.user
        formset.competition = form.cleaned_data.get("competition") if form.is_valid() else None
        if form.is_valid() and formset.is_valid():
            try:
                game = live.start(organization=org, competition=form.cleaned_data["competition"],
                                  quizmaster=request.user, category=form.cleaned_data["category"],
                                  teams=formset.teams(), target_score=form.cleaned_data["target_score"], plan=plan)
            except live.LiveError as exc:
                messages.error(request, str(exc))
            else:
                return redirect("quizliga:live", token=game.token)
    else:
        competition = current_competition(request, BUZZINGA)
        initial = {"competition": competition.pk if competition else None}
        if request.GET.get("quiz", "").isdigit():
            initial["category"] = int(request.GET["quiz"])
        form = LiveSetupForm(initial=initial, org=org, user=request.user)
        formset = TeamFormSet(prefix="teams", initial=initial_teams or None, form_kwargs={"org": org})

    return render(request, "quizliga/live_new.html", {
        "form": form, "formset": formset, "plan": plan, "media": form.media + formset.media,
    })


@quizliga_required
def live_master(request, token):
    """The quizmaster's page; everyone else gets the screen."""
    game = _game(request, token)
    if game.quizmaster_id != request.user.pk:
        return redirect("quizliga:live-screen", token=token)
    return render(request, "quizliga/live.html", {"game": game, "master": True})


@quizliga_required
def live_screen(request, token):
    """The board without solutions, e.g. on a projector."""
    game = _game(request, token)
    return render(request, "quizliga/live.html", {"game": game, "master": False})


@quizliga_api_required
def live_state(request, token):
    game = _game(request, token)
    master = game.quizmaster_id == request.user.pk and request.GET.get("screen") != "1"
    return JsonResponse(_payload(request, game, master))


@quizliga_api_required
@require_POST
def live_action(request, token):
    game = _game(request, token)
    if game.quizmaster_id != request.user.pk:
        raise Http404
    try:
        payload = json.loads(request.body or b"{}")
    except ValueError:
        return JsonResponse({"error": "Ungültige Anfrage."}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "Ungültige Anfrage."}, status=400)
    try:
        game = live.act(game, payload.get("action"), payload)
    except live.LiveError as exc:
        return JsonResponse({"error": str(exc), "state": _payload(request, game, True)}, status=409)
    return JsonResponse(_payload(request, game, True))


def _payload(request, game, master):
    from django.urls import reverse

    data = live.snapshot(game, master=master)
    data["now"] = timezone.now().timestamp()
    if game.result_id:
        data["result_url"] = reverse("quizliga:result", args=[game.result_id])
    return data
