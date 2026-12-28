from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from gameFiles.models import QuizGameResult

from avatars import drawing

from organizations.models import KICKER

from . import avatar as quiz_avatar
from .access import member_or_404, quizliga_required, result_or_404
from .forms import ReviewForm
from .models import QuizCosmetics, QuizReview
from .gamification import COINS_FAIR_TEAMS
from . import names as quiz_names
from .services import noxt_pass, rating, reviews, seasons


@quizliga_required
@require_POST
def review_quiz(request, pk):
    result = result_or_404(request, pk)
    if not reviews.can_review(request.user, result):
        raise PermissionDenied
    review = QuizReview.objects.filter(result=result, user=request.user).first()
    if request.POST.get("withdraw"):
        if review:
            review.delete()
            messages.info(request, "Deine Bewertung ist zurückgezogen.")
        return redirect("quizliga:result", pk=pk)

    form = ReviewForm(request.POST, instance=review)
    if form.is_valid():
        review = form.save(commit=False)
        review.result = result
        review.user = request.user
        review.save()
        messages.success(request, "Danke für deine Bewertung!")
    else:
        messages.error(request, "Bitte wähle 0 bis 5 Sterne.")
    return redirect("quizliga:result", pk=pk)


def overview(request):
    """Einstieg in die Quizliga: what is next and what waits for the person in the current organisation.

    Guests and people without an organisation that uses the Quizliga see what it is and how to get it.
    """
    from organizations.current import current_org

    from buzzinga_website.new_organization import may_create

    from .access import quiz_org

    org = quiz_org(request) if request.user.is_authenticated else None
    if org is None:
        return render(request, "quizliga/intro.html", {
            "org": current_org(request) if request.user.is_authenticated else None,
            "may_create": request.user.is_authenticated and may_create(request.user),
        })
    request.quiz_org = org

    from gameFiles.models import QuizGameResult

    from .live_views import running_games
    from gameFiles.services.quiz_results import open_results_for

    from .models import QuizPlan
    from .services import stakes

    seasons.ensure_closed()
    stakes.settle_and_recompute()
    plans = [p for p in QuizPlan.objects.filter(organization=org, status=QuizPlan.OPEN, result__isnull=True)[:5]
             if stakes.plan_open(p)]
    season = seasons.running(org)
    leaders = (seasons.standings(season) if season else rating.standings(org))[:5]
    latest = list(QuizGameResult.objects.confirmed().of_org(org).with_teams()
                  .order_by("-quiz_date", "-created_at")[:3])
    mine = next((e for e in rating.standings(org, [request.user.pk])), None)
    people = [e["user"] for e in leaders] + [r.quizmaster for r in latest]
    return render(request, "quizliga/overview.html", {
        "org": org, "plans": plans, "season": season, "leaders": leaders, "latest": latest, "mine": mine,
        "open_results": open_results_for(request.user, org), "unreviewed": reviews.unreviewed_for(request.user, org),
        "portraits": quiz_avatar.portraits(people, org=org),
        "live_games": running_games(org),
        "season_new": not season and _season_rights(request),
    })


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


@quizliga_required
def my_profile(request):
    return redirect("quizliga:profile", pk=request.user.pk)


@quizliga_required
def profile(request, pk):

    from .gamification import level_info
    from .models import RatingSnapshot, XPEntry
    from .services import profile as profile_service
    from .services.progress import progress_start, xp_totals

    org = request.quiz_org
    player = member_or_404(request, pk)
    history = list(RatingSnapshot.objects.filter(user=player, organization=org)
                   .select_related("result__game_type").order_by("seq"))
    badges = profile_service.catalog(org)
    deltas = {s.result_id: s.delta for s in history}
    kinds = {"quiz": "", "host": "Moderiert: ", "review": "Bewertet: ", "content": "Beitrag", "season": "Saison",
             "stake": "Tipp/Kopfgeld"}
    recent = []
    for entry in (XPEntry.objects.filter(user=player, organization=org).select_related("result__game_type", "result__category_ref", "season")
                  .order_by("-seq")[:10]):
        names = [badges[b["key"]].name for b in entry.badges
                 if b["key"] in badges and (not badges[b["key"]].private or player == request.user)]
        if entry.result:
            label = f"{kinds.get(entry.kind, '')}{entry.result.game_type.name_de} – {entry.result.category_label}"
        elif entry.season:
            label = f"Saison {entry.season.name}"
        else:
            label = kinds.get(entry.kind, "")
        recent.append({"entry": entry, "badge_names": names, "label": label,
                       "delta": deltas.get(entry.result_id) if entry.kind == "quiz" else None})
    from .services import wallet

    portraits = quiz_avatar.portraits([player], full=True, org=org)
    badge_groups = profile_service.badges_of(player, request.user, org)
    return render(request, "quizliga/profile.html", {
        "player": player,
        "portraits": portraits,
        "figure": portraits[player.pk]["svg"],
        "figure_classes": portraits[player.pk]["classes"],
        "titles": seasons.titles_of(player, org),
        "display_name": portraits[player.pk]["name"],
        "name_limits": (quiz_names.MIN_LENGTH, quiz_names.MAX_LENGTH),
        "kicker": noxt_pass.kicker_profile(player, org) if org.has_app(KICKER) else None,
        "motto": QuizCosmetics.objects.filter(user=player).values_list("motto", flat=True).first() or "",
        "balance": wallet.balance(player, org) if player == request.user else None,
        "own": player == request.user,
        "level": level_info(xp_totals(org, [player.pk]).get(player.pk, 0)),
        "rating": history[-1] if history else None,
        "rated_quizzes": len(history),
        "chart_labels": [s.played_on.strftime("%d.%m.%y") for s in history],
        "chart_values": [s.rating for s in history],
        "badge_count": sum(len(items) for _, items in badge_groups),
        "skills": profile_service.skills_for(player, org),
        "badge_groups": badge_groups,
        "recent_xp": recent,
        "start": progress_start(),
        "provisional": rating.PROVISIONAL_QUIZZES,
    })


@quizliga_required
def badge_list(request):
    from .gamification import RARITY_XP
    from .services import profile as profile_service

    return render(request, "quizliga/badges.html", {
        "groups": profile_service.badge_page(request.user, request.quiz_org),
        "rarity_xp": RARITY_XP,
    })


@quizliga_required
def avatar_edit(request):
    from avatars import drawing
    from avatars import services as shared

    from . import avatar

    from .services.wallet import wearable_codes

    owned = wearable_codes(request.user)
    if request.method == "POST" and request.POST.get("remove"):
        shared.clear_look(request.user, avatar.CONTEXT)
        messages.success(request, "Avatar entfernt. Im Quiz werden wieder deine Initialen angezeigt.")
        return redirect("quizliga:me")

    current = avatar.config_for(request.user)
    form = avatar.AvatarForm(request.POST or None, initial_config=current, owned=owned)
    if request.method == "POST" and form.is_valid():
        config = form.config()
        shared.save_look(request.user, config, avatar.CONTEXT, shared=bool(request.POST.get("share_look")))
        shared.save_outfit(request.user, avatar.CONTEXT, config)
        messages.success(request, "Avatar gespeichert.")
        return redirect("quizliga:me")
    config = current or drawing.DEFAULT
    return render(request, "quizliga/avatar_edit.html", {
        "form": form,
        "has_avatar": current is not None,
        "portrait": drawing.render(drawing.with_brand(config, request.quiz_org)),
        "figure": drawing.render(drawing.with_brand(config, request.quiz_org), full=True),
        "wardrobe_size": len(owned),
        "shares_look": shared.shares_look(request.user, avatar.CONTEXT),
    })


@quizliga_required
def avatar_preview(request):
    """SVG for the editor's live preview (``view=full``: whole figure). Pieces the user does not
    own fall back to the standard piece, unknown values to the defaults."""
    from django.http import HttpResponse

    from avatars import drawing
    from avatars import services as shared

    config = request.GET.dict()
    for key in drawing.MULTI:
        config[key] = request.GET.getlist(key)
    from .services.wallet import wearable_codes

    config = shared.wearable(config, wearable_codes(request.user))
    svg = drawing.render(drawing.with_brand(config, request.quiz_org), full=request.GET.get("view") == "full")
    return HttpResponse(svg, content_type="image/svg+xml")


@quizliga_required
def shop_view(request):
    from avatars import services as shared

    from . import shop
    from .services import wallet

    user, org = request.user, request.quiz_org
    if request.method == "POST":
        action = request.POST.get("action")
        slot, _, key = request.POST.get("item", "").partition(":")
        try:
            if action == "buy":
                item = wallet.buy(user, org, slot, key)
                messages.success(request, f"Gekauft und angezogen: {item.name}.")
            elif action == "wear":
                wallet.wear(user, slot, key)
                messages.success(request, "Angezogen." if key else "Abgelegt.")
            elif action == "motto":
                wallet.set_motto(user, org, request.POST.get("motto", ""))
                messages.success(request, "Profil-Spruch gespeichert.")
            elif action == "name_color":
                wallet.set_name_color(user, org, request.POST.get("name_color", ""))
                messages.success(request, "Namensfarbe gespeichert.")
        except wallet.ShopError as exc:
            messages.error(request, str(exc))
        return redirect(f"{request.path}#{request.POST.get('anchor', '')}")

    bought = wallet.bought(user)
    wearable = wallet.wearable_codes(user)
    config = quiz_avatar.config_for(user) or drawing.DEFAULT
    has_avatar = quiz_avatar.config_for(user) is not None
    cos = wallet.cosmetics(user)

    def outfit_rows(items):
        return [{"item": i, "owned": i.code in wearable, "worn": has_avatar and config[i.slot] == i.key,
                 "figure": drawing.render({**drawing.with_brand(config, request.quiz_org), i.slot: i.key}, full=True)} for i in items]

    def cosmetic_rows(items):
        worn = getattr(cos, items[0].slot)
        return [{"item": i, "owned": i.code in bought, "worn": worn == i.key,
                 "classes": f"ql-frame ql-frame-{i.key}" if i.slot == "frame" else f"ql-bg ql-bg-{i.key}"}
                for i in items]

    earned_now = wallet.earned(user)
    return render(request, "quizliga/shop.html", {
        "balance": wallet.balance(user, org),
        "has_avatar": has_avatar,
        "portrait": drawing.render(drawing.with_brand(config, request.quiz_org)),
        "outfit": [{"slot": slot, "label": label, "rows": outfit_rows(shop.OUTFIT[slot])}
                   for slot, label in shop.OUTFIT_SLOTS.items()],
        "earned": [{**e, "unlocked": f"{e['slot']}:{e['key']}" in earned_now,
                    "worn": has_avatar and config[e["slot"]] == e["key"],
                    "figure": drawing.render({**drawing.with_brand(config, request.quiz_org), e["slot"]: e["key"]}, full=True)} for e in shop.EARNED_ITEMS],
        "frames": cosmetic_rows(shop.FRAMES),
        "backgrounds": cosmetic_rows(shop.BACKGROUNDS),
        "cosmetics": cos,
        "name_colors": shop.NAME_COLORS,
        "name_color_price": shop.NAME_COLOR_PRICE,
        "name_color_unlocked": shop.UNLOCK_NAME_COLOR in bought,
        "motto_unlocked": shop.UNLOCK_MOTTO in bought,
        "motto_price": shop.MOTTO_PRICE,
        "motto_change_price": shop.MOTTO_CHANGE_PRICE,
        "motto_max": shop.MOTTO_MAX_LENGTH,
        "kicker_pieces": len(shared.wardrobe(user) - {i.code for items in shop.OUTFIT.values() for i in items}),
    })


@quizliga_required
def account(request):
    from . import gamification as g
    from .services import wallet

    return render(request, "quizliga/account.html", {
        "balance": wallet.balance(request.user, request.quiz_org),
        "rows": wallet.ledger(request.user, request.quiz_org),
        "rules": [
            ("Quiz gespielt", g.COINS_QUIZ), ("Sieg", g.COINS_WIN), ("Platz 2 (ab 3 Teams)", g.COINS_SECOND),
            ("Quiz moderiert (sobald jemand anderes dafür einsteht)", g.COINS_HOST),
            (f"Dein moderiertes Quiz erreicht Ø {g.LOVED_AVERAGE} Sterne (ab {g.LOVED_REVIEWS} Bewertungen)", g.COINS_LOVED),
            ("Quiz bewertet", g.COINS_REVIEW),
            (f"Öffentliches Element beigesteuert (höchstens {g.COINS_ELEMENTS_PER_WEEK} pro Woche)", g.COINS_ELEMENT),
            ("Dein veröffentlichtes Quiz wurde an einem Quizabend gespielt", g.COINS_CATEGORY_PLAYED),
        ],
        "badge_coins": g.COINS_BADGE,
        "badge_repeat_coins": g.COINS_BADGE_REPEAT,
        "per_level": g.COINS_PER_LEVEL,
    })


@quizliga_required
def season_list(request):
    from . import gamification as g
    from .models import QuizSeason

    seasons.ensure_closed()
    rows, people = [], []
    for season in QuizSeason.objects.filter(organization=request.quiz_org).select_related("competition", "organization"):
        if season.start > timezone.localdate():
            rows.append({"season": season, "upcoming": True})
            continue
        results = list(seasons.results_of(season))
        entries = seasons.standings(season, results)
        podium = seasons.podium(season, entries)
        awards = seasons.awards(season, results)
        people += [e["user"] for e in podium] + [u for a in awards for u in a["users"]]
        rows.append({"season": season, "podium": podium, "awards": awards, "quizzes": len(results),
                     "placed": sum(1 for e in entries if e["place"]), "leaders": entries[:5] if season.is_running else []})
        people += [e["user"] for e in rows[-1]["leaders"]]
    may_manage = _season_rights(request)
    editable = set(request.season_scope.values_list("pk", flat=True)) if may_manage else set()
    return render(request, "quizliga/seasons.html", {
        "rows": rows, "portraits": quiz_avatar.portraits(people, org=request.quiz_org), "prizes": g.SEASON_PRIZES,
        "may_manage": may_manage, "editable": editable,
    })


@quizliga_required
@require_POST
def plan_create(request):
    from .services import stakes

    generated = request.session.pop("quiz_generator", None)
    if not generated or len(generated.get("teams", [])) < 2 or generated.get("organization") != request.quiz_org.pk:
        messages.error(request, "Bitte zuerst Teams einteilen.")
        return redirect("quizliga:teams")
    plan = stakes.create_plan(request.user, request.quiz_org, generated)
    messages.success(request, "Teams festgelegt. Jetzt kann getippt werden, bis das Ergebnis eingetragen ist.")
    return redirect("quizliga:plan", pk=plan.pk)


@quizliga_required
def plan_detail(request, pk):
    from django.contrib.auth.models import User

    from .models import QuizBet, QuizPlan
    from .services import stakes, wallet

    stakes.settle_and_recompute()
    plan = get_object_or_404(QuizPlan, pk=pk, organization=request.quiz_org)
    if request.method == "POST":
        try:
            if request.POST.get("action") == "cancel":
                stakes.cancel_plan(plan, request.user)
                messages.info(request, "Teams abgesagt, alle Tipps sind erstattet.")
            else:
                bet = stakes.place_bet(request.user, plan, request.POST.get("team"), request.POST.get("stake"))
                messages.success(request, f"Getippt: {bet.stake} ⚡, mögliche Auszahlung "
                                          f"{stakes.payout_for(bet.stake, bet.chance)} ⚡.")
        except wallet.ShopError as exc:
            messages.error(request, str(exc))
        return redirect("quizliga:plan", pk=pk)

    members = {u.pk: u for u in User.objects.filter(pk__in=[uid for t in plan.teams for uid in t["members"]])}
    bets = list(plan.bets.select_related("user").order_by("created_at"))
    teams = []
    for index, team in enumerate(plan.teams):
        teams.append({
            "index": index, "name": team["name"] or f"Team {index + 1}", "chance": team["chance"],
            "members": [members[uid] for uid in team["members"] if uid in members],
            "payout_10": stakes.payout_for(10, team["chance"]),
            "bets": [b for b in bets if b.team == index],
        })
    people = list(members.values()) + [b.user for b in bets]
    return render(request, "quizliga/plan.html", {
        "plan": plan, "teams": teams, "portraits": quiz_avatar.portraits(people, org=request.quiz_org),
        "own_team": next((t["index"] for t in teams if request.user in t["members"]), None),
        "open": stakes.plan_open(plan), "my_bet": next((b for b in bets if b.user_id == request.user.pk), None),
        "can_cancel": stakes.plan_open(plan) and stakes.can_cancel(plan, request.user),
        "balance": wallet.balance(request.user, request.quiz_org), "limits": (stakes.BET_MIN, stakes.BET_MAX),
        "hours": stakes.PLAN_HOURS, "fair_bonus": COINS_FAIR_TEAMS,
        "bet_won": QuizBet.WON,
    })


@quizliga_required
def results(request):
    """All confirmed quizzes, newest first, with what still needs doing on top."""
    from django.core.paginator import Paginator
    from django.db.models import Avg, Count

    from gameFiles.filters import QuizGameResultFilter
    from gameFiles.models import QuizGameResult
    from gameFiles.services.quiz_results import open_results_for

    from .services import competition_pick

    org = request.quiz_org
    chosen = competition_pick.pick(request, org)
    filterset = QuizGameResultFilter(competition_pick.filter_data(request, chosen), queryset=QuizGameResult.objects.confirmed().of_org(org).with_teams()
                                     .annotate(stars=Avg("reviews__stars"), review_count=Count("reviews", distinct=True)),
                                     org=org)
    page = Paginator(filterset.qs.order_by("-quiz_date", "-created_at"), 20).get_page(request.GET.get("seite"))
    rows, people = [], []
    for result in page:
        teams = result.team_list()
        best = max((t.points for t in teams), default=None)
        winners = [t for t in teams if t.points == best]
        members = [u for t in winners for u in t.members.all()]
        people += members + [result.quizmaster]
        rows.append({"result": result, "winners": winners, "members": members, "teams": len(teams)})
    query = request.GET.copy()
    query.pop("seite", None)
    return render(request, "quizliga/results.html", {
        "rows": rows, "page": page, "query": query.urlencode(), "filterset": filterset, "pick": chosen,
        "portraits": quiz_avatar.portraits(people, org=org),
        "open_results": open_results_for(request.user, org), "unreviewed": reviews.unreviewed_for(request.user, org),
    })


def _prefill_url(teams):
    """Link to the result form with the generator's teams filled in (without fixing them)."""
    from urllib.parse import urlencode

    from django.urls import reverse

    params = []
    for number, (name, users) in enumerate((t for t in teams.items() if t[1]), start=1):
        params.append((f"team_{number}_name", name))
        params.extend((f"team_{number}", user.pk) for user in users)
    return f"{reverse('quizliga:result-create')}?{urlencode(params)}"


@quizliga_required
def teams(request):
    """Team generator, fixed teams to tip on, and bounties."""
    from gameFiles.forms import RandomTeamAssignmentForm
    from organizations.access import members_of

    from .models import QuizBounty, QuizPlan
    from .services import stakes, wallet

    org = request.quiz_org
    generated, chances, prefill_url = None, {}, None
    form = RandomTeamAssignmentForm(request.POST if request.POST.get("action") == "generate" else None, org=org)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "bounty":
            try:
                target = member_or_404(request, request.POST.get("target") or 0)
                stakes.place_bounty(request.user, org, target, request.POST.get("amount"))
                messages.success(request, f"Kopfgeld auf {quiz_names.name_of(target)} ausgesetzt.")
            except wallet.ShopError as exc:
                messages.error(request, str(exc))
            return redirect(f"{request.path}#kopfgeld")
        if action == "generate" and form.is_valid():
            generated, chances = form.assign_teams()
            prefill_url = _prefill_url(generated)
            # Kept server-side: "Teams festlegen" turns exactly this into a quiz plan.
            request.session["quiz_generator"] = {
                "organization": org.pk,
                "fair": (form.cleaned_data["mode"] or "fair") == "fair",
                "teams": [{"name": name, "members": [u.pk for u in users], "chance": chances[name]}
                          for name, users in generated.items() if users],
            }

    stakes.settle_and_recompute()
    open_plans = [p for p in QuizPlan.objects.filter(organization=org, status=QuizPlan.OPEN, result=None)[:10]
                  if stakes.plan_open(p)]
    bounties = list(QuizBounty.objects.filter(organization=org).select_related("placed_by", "target", "result")[:20])
    player_users = list(members_of(org).filter(is_active=True, quiz_teams__result__in=QuizGameResult.objects.of_org(org))
                        .exclude(pk=request.user.pk).distinct())
    player_names = quiz_names.names_for(player_users)
    players = sorted(({"user": u, "label": player_names[u.pk] if player_names[u.pk] == u.username
                       else f"{player_names[u.pk]} ({u.username})"} for u in player_users), key=lambda p: p["label"].lower())
    generated_rows = [{"name": name, "users": users, "chance": chances.get(name)}
                      for name, users in (generated or {}).items()]
    people = [u for row in generated_rows for u in row["users"]] + [b.target for b in bounties] + [b.placed_by for b in bounties]
    return render(request, "quizliga/teams.html", {
        "form": form, "generated": generated_rows, "fair": (form.cleaned_data.get("mode") or "fair") == "fair"
        if generated else False, "prefill_url": prefill_url,
        "open_plans": open_plans, "bounties": bounties, "players": players,
        "bounty_limits": (stakes.BOUNTY_MIN, stakes.BOUNTY_MAX), "bounty_days": stakes.BOUNTY_DAYS,
        "portraits": quiz_avatar.portraits(people, org=org),
    })


def stakes_page(request):
    """Old address of the stakes page."""
    return redirect("quizliga:teams")


@quizliga_required
@require_POST
def set_name(request):
    try:
        name = quiz_names.set_display_name(request.user, request.POST.get("name", ""))
        messages.success(request, f"Du heißt jetzt „{name}“.")
    except quiz_names.DisplayNameError as exc:
        messages.error(request, str(exc))
    return redirect("quizliga:me")


def _season_rights(request):
    """Sets ``request.led``, ``request.is_org_admin`` and ``request.season_scope`` (the seasons the person may
    manage); returns whether they may manage seasons at all: organisation admins and competition leads."""
    from django.db.models import Q

    from organizations.access import can_manage
    from organizations.joining import led_competitions
    from organizations.models import BUZZINGA

    from .models import QuizSeason

    org = request.quiz_org
    request.led = led_competitions(request.user, org, BUZZINGA)
    request.is_org_admin = can_manage(request.user, org)
    seasons_ = QuizSeason.objects.filter(organization=org)
    if not request.is_org_admin:  # leads: only the seasons of their competitions
        seasons_ = seasons_.filter(Q(competition__in=request.led))
    request.season_scope = seasons_
    return request.is_org_admin or request.led.exists()


def _season_admin(view):
    """Admins of the organisation and competition leads (404 for everyone else)."""
    from functools import wraps

    from django.http import Http404

    @quizliga_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not _season_rights(request):
            raise Http404
        return view(request, *args, **kwargs)

    return wrapper


@_season_admin
def season_admin(request):
    seasons_ = request.season_scope.select_related("competition")
    return render(request, "quizliga/season_admin.html", {"seasons": seasons_})


@_season_admin
def season_edit(request, pk=None):
    from .forms import SeasonForm
    from .models import QuizSeason

    from organizations.audit import log, name

    season = get_object_or_404(request.season_scope, pk=pk) if pk else None
    if request.method == "POST" and request.POST.get("delete") and season is not None:
        season.delete()
        log(request.quiz_org, request.user, "season.deleted", f"{name(request.user)} hat die Quiz-Saison „{season.name}“ gelöscht")
        messages.success(request, f"Saison „{season.name}“ gelöscht.")
        return redirect("quizliga:season-admin")
    form = SeasonForm(request.POST or None, instance=season, org=request.quiz_org,
                      competitions=None if request.is_org_admin else request.led)
    if request.method == "POST" and form.is_valid():
        season = form.save()
        log(request.quiz_org, request.user, "season.saved", f"{name(request.user)} hat die Quiz-Saison „{season.name}“ "
                                                            f"({season.competition or 'alle Wettbewerbe'}) gespeichert")
        messages.success(request, f"Saison „{season.name}“ gespeichert.")
        return redirect("quizliga:season-admin")
    return render(request, "quizliga/season_form.html", {"form": form, "season": season})
