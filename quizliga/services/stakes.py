"""Stakes with Geistesblitze: tips on planned teams, bounties and category wishes.

All stakes are fixed bookings (``SparkTransaction``): the stake is paid when placing it, winnings
and refunds are booked when :func:`settle` decides it. Settling runs before every recompute and
when the leaderboard or the stakes page is opened (to catch expiry).

- **Tip:** on a team of a quiz plan, 5–100 ⚡, once per plan, until the result is entered. Players can
  only tip on their own team (nobody profits from losing on purpose). Payout
  ``stake × 0.9 ÷ chance``, at least stake + 1, at most five times the stake. Decided by the result
  linked to the plan once it is confirmed; a plan without a result expires after 48 hours (refund).
- **Bounty:** 10–200 ⚡ on a player. The first confirmed quiz afterwards in which their team does not
  win pays the bounty to the winning team(s), shared. Back to the one who placed it after 30 days.
- **Category wish:** 10–100 ⚡ for a website category. The first quizmaster (not you) who hosts a
  confirmed quiz with it gets half; the rest is gone. Back after 60 days.
"""

import datetime

from django.db import transaction
from django.utils import timezone

from .wallet import ShopError, spend

BET_MIN, BET_MAX, BET_MAX_FACTOR, BET_MARGIN = 5, 100, 5, 0.9
PLAN_HOURS = 48
BOUNTY_MIN, BOUNTY_MAX, BOUNTY_DAYS = 10, 200, 30
WISH_MIN, WISH_MAX, WISH_DAYS = 10, 100, 60


def _book(user_id, amount, kind, reason):
    from ..models import SparkTransaction

    SparkTransaction.objects.create(user_id=user_id, amount=amount, kind=kind, reason=reason)


def payout_for(stake, chance):
    return max(stake + 1, min(BET_MAX_FACTOR * stake, round(stake * BET_MARGIN / max(chance, 0.01))))


def _check_amount(amount, low, high):
    try:
        amount = int(amount)
    except (TypeError, ValueError):
        raise ShopError("Bitte einen Betrag angeben.")
    if not low <= amount <= high:
        raise ShopError(f"Erlaubt sind {low} bis {high} Geistesblitze.")
    return amount


# ------------------------------------------------------------------------------------- plans and tips
def create_plan(user, generated):
    """A plan from the team generator's output (kept in the session, so the teams are the server's)."""
    from ..models import QuizPlan

    return QuizPlan.objects.create(created_by=user, fair=generated["fair"], teams=generated["teams"])


def plan_open(plan):
    from ..models import QuizPlan

    return (plan.status == QuizPlan.OPEN and plan.result_id is None
            and plan.created_at >= timezone.now() - datetime.timedelta(hours=PLAN_HOURS))


def link_result(plan, result):
    """Link a saved result to its plan if exactly the planned teams played. Returns True if linked."""
    if plan.result_id or not plan_open(plan):
        return False
    played = {frozenset(u.pk for u in team.members.all()) for team in result.teams.all()}
    if played != set(plan.member_sets()):
        return False
    plan.result = result
    plan.save(update_fields=["result"])
    return True


@transaction.atomic
def place_bet(user, plan, team, stake):
    from ..models import QuizBet, SparkTransaction

    if not plan_open(plan):
        raise ShopError("Für diesen Plan kann man nicht mehr tippen.")
    if QuizBet.objects.filter(plan=plan, user=user).exists():
        raise ShopError("Du hast schon getippt.")
    try:
        team = int(team)
        chance = plan.teams[team]["chance"]
    except (TypeError, ValueError, IndexError):
        raise ShopError("Dieses Team gibt es nicht.")
    own = next((i for i, t in enumerate(plan.teams) if user.pk in t["members"]), None)
    if own is not None and team != own:
        raise ShopError("Wer mitspielt, kann nur auf das eigene Team tippen.")
    stake = _check_amount(stake, BET_MIN, BET_MAX)
    spend(user, stake, SparkTransaction.BET, f"Tipp auf {plan.teams[team]['name'] or f'Team {team + 1}'}")
    return QuizBet.objects.create(plan=plan, user=user, team=team, stake=stake, chance=chance)


@transaction.atomic
def cancel_plan(plan, user):
    from ..models import QuizPlan, SparkTransaction

    if not (user.is_staff or user.pk == plan.created_by_id):
        raise ShopError("Nur wer die Teams festgelegt hat, kann sie absagen.")
    if plan.result_id or plan.status != QuizPlan.OPEN:
        raise ShopError("Dieser Plan ist schon entschieden.")
    plan.status = QuizPlan.CANCELLED
    plan.save(update_fields=["status"])
    _refund_bets(plan, "Tipp erstattet (Teams abgesagt)")


def _refund_bets(plan, reason):
    from ..models import QuizBet, SparkTransaction

    now = timezone.now()
    for bet in plan.bets.filter(status=QuizBet.OPEN):
        _book(bet.user_id, bet.stake, SparkTransaction.BET, reason)
        bet.status, bet.settled_at = QuizBet.REFUNDED, now
        bet.save(update_fields=["status", "settled_at"])


def _winning_sets(result):
    teams = list(result.teams.all())
    best = max(t.points for t in teams)
    return {frozenset(u.pk for u in t.members.all()) for t in teams if t.points == best}


# ------------------------------------------------------------------------------------- bounties and wishes
@transaction.atomic
def place_bounty(user, target, amount):
    from ..models import QuizBounty, SparkTransaction

    if target == user:
        raise ShopError("Auf dich selbst kannst du kein Kopfgeld aussetzen.")
    amount = _check_amount(amount, BOUNTY_MIN, BOUNTY_MAX)
    spend(user, amount, SparkTransaction.BOUNTY, f"Kopfgeld auf {target.username}")
    return QuizBounty.objects.create(placed_by=user, target=target, amount=amount)


@transaction.atomic
def place_wish(user, category, amount):
    from ..models import CategoryWish, SparkTransaction

    if category.private:
        raise ShopError("Nur öffentliche Kategorien können gewünscht werden.")
    amount = _check_amount(amount, WISH_MIN, WISH_MAX)
    spend(user, amount, SparkTransaction.WISH, f"Themenwunsch „{category.name_de}“")
    return CategoryWish.objects.create(user=user, category=category, amount=amount)


# ------------------------------------------------------------------------------------- settling
@transaction.atomic
def settle():
    """Decide whatever can be decided. Returns True if anything changed."""
    from gameFiles.models import QuizGameResult

    from ..models import CategoryWish, QuizBet, QuizBounty, QuizPlan, SparkTransaction

    now = timezone.now()
    changed = False

    for plan in (QuizPlan.objects.filter(status=QuizPlan.OPEN, result__status=QuizGameResult.CONFIRMED)
                 .prefetch_related("result__teams__members")):
        winners = _winning_sets(plan.result)
        sets = plan.member_sets()
        for bet in plan.bets.filter(status=QuizBet.OPEN):
            if sets[bet.team] in winners:
                bet.payout = payout_for(bet.stake, bet.chance)
                bet.status = QuizBet.WON
                _book(bet.user_id, bet.payout, SparkTransaction.BET, "Tipp gewonnen")
            else:
                bet.status = QuizBet.LOST
            bet.settled_at = now
            bet.save(update_fields=["status", "payout", "settled_at"])
        plan.status = QuizPlan.PLAYED
        plan.save(update_fields=["status"])
        changed = True

    stale = now - datetime.timedelta(hours=PLAN_HOURS)
    for plan in QuizPlan.objects.filter(status=QuizPlan.OPEN, result=None, created_at__lt=stale):
        plan.status = QuizPlan.EXPIRED
        plan.save(update_fields=["status"])
        _refund_bets(plan, "Tipp erstattet (kein Ergebnis eingetragen)")
        changed = True

    for bounty in QuizBounty.objects.filter(status=QuizBounty.OPEN).select_related("target"):
        results = (QuizGameResult.objects.confirmed()
                   .filter(created_at__gt=bounty.created_at, quiz_date__gte=timezone.localtime(bounty.created_at).date(),
                           teams__members=bounty.target).distinct()
                   .prefetch_related("teams__members").order_by("quiz_date", "created_at"))
        for result in results:
            winners = _winning_sets(result)
            if any(bounty.target_id in team for team in winners):
                continue  # survived this one
            hunters = sorted({uid for team in winners for uid in team})
            share = bounty.amount // len(hunters)
            for uid in hunters:
                _book(uid, share, SparkTransaction.BOUNTY, f"Kopfgeld auf {bounty.target.username} kassiert")
            bounty.status, bounty.result, bounty.winners, bounty.settled_at = QuizBounty.CLAIMED, result, hunters, now
            bounty.save(update_fields=["status", "result", "winners", "settled_at"])
            changed = True
            break
        else:
            if bounty.created_at < now - datetime.timedelta(days=BOUNTY_DAYS):
                _book(bounty.placed_by_id, bounty.amount, SparkTransaction.BOUNTY,
                      f"Kopfgeld auf {bounty.target.username} abgelaufen")
                bounty.status, bounty.settled_at = QuizBounty.EXPIRED, now
                bounty.save(update_fields=["status", "settled_at"])
                changed = True

    for wish in CategoryWish.objects.filter(status=CategoryWish.OPEN).select_related("category"):
        result = (QuizGameResult.objects.confirmed()
                  .filter(category_ref=wish.category, created_at__gt=wish.created_at)
                  .exclude(quizmaster=wish.user_id).order_by("quiz_date", "created_at").first())
        if result:
            _book(result.quizmaster_id, wish.amount // 2, SparkTransaction.WISH,
                  f"Themenwunsch „{wish.category.name_de}“ erfüllt")
            wish.status, wish.result, wish.settled_at = CategoryWish.FULFILLED, result, now
            wish.save(update_fields=["status", "result", "settled_at"])
            changed = True
        elif wish.created_at < now - datetime.timedelta(days=WISH_DAYS):
            _book(wish.user_id, wish.amount, SparkTransaction.WISH, f"Themenwunsch „{wish.category.name_de}“ abgelaufen")
            wish.status, wish.settled_at = CategoryWish.EXPIRED, now
            wish.save(update_fields=["status", "settled_at"])
            changed = True
    return changed


def settle_and_recompute():
    """For page views: settle what expired and, if something changed, rebuild the badges."""
    from .recompute import recompute_all

    if settle():
        recompute_all()
