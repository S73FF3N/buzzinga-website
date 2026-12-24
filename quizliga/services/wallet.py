"""Geistesblitze ⚡: balance, the quiz shop, and what a player may wear.

Earned Geistesblitze are derived (``XPEntry.coins``, rebuilt with XP and badges); purchases are
fixed bookings (``SparkTransaction``). Balance = both together, per organisation: Geistesblitze
earned in one organisation are spent there. What someone bought (frames, unlocks, outfit) belongs
to the person, like the shared wardrobe, wherever it was paid for. If a later correction pushes the
balance below zero, nothing is taken back, but nothing can be bought until it is positive again.
"""

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Sum

from avatars import services as shared

from .. import shop
from ..avatar import CONTEXT

WARDROBE_SOURCE = "buzzinga_shop"
SHOWMASTER_BADGE = "host_20"
CHAMPION_BADGE = "season_champion"


class ShopError(Exception):
    pass


# ------------------------------------------------------------------------------------- balance
def balances(org, user_ids):
    from ..models import SparkTransaction, XPEntry

    earned = dict(XPEntry.objects.filter(organization=org, user_id__in=user_ids).values_list("user_id").annotate(s=Sum("coins"))
                  .values_list("user_id", "s"))
    booked = dict(SparkTransaction.objects.filter(organization=org, user_id__in=user_ids).values_list("user_id")
                  .annotate(s=Sum("amount")).values_list("user_id", "s"))
    return {uid: (earned.get(uid) or 0) + (booked.get(uid) or 0) for uid in user_ids}


def balance(user, org):
    return balances(org, [user.pk])[user.pk] if user and user.pk and org else 0


def ledger(user, org, limit=50):
    """Earned and spent Geistesblitze in ``org``, newest first."""
    from ..models import SparkTransaction, XPEntry

    rows = [{"date": e.earned_on, "amount": e.coins, "parts": e.coin_breakdown, "result": e.result}
            for e in XPEntry.objects.filter(user=user, organization=org, coins__gt=0)
            .select_related("result__game_type")]
    rows += [{"date": t.created_at.date(), "amount": t.amount, "parts": [{"label": t.reason, "coins": t.amount}],
              "result": None} for t in SparkTransaction.objects.filter(user=user, organization=org)]
    rows.sort(key=lambda r: r["date"], reverse=True)
    return rows[:limit]


@transaction.atomic
def spend(user, org, amount, kind, reason, item=""):
    """Book ``-amount`` in ``org`` if the user can afford it there, else raise ShopError."""
    from ..models import SparkTransaction

    if org is None:
        raise ShopError("Dafür musst du zu einer Organisation gehören.")
    get_user_model().objects.select_for_update().filter(pk=user.pk).first()  # one purchase at a time
    have = balance(user, org)
    if amount > have:
        raise ShopError(f"Dafür fehlen dir {amount - have} Geistesblitze (Kontostand: {have}).")
    return SparkTransaction.objects.create(user=user, organization=org, amount=-amount, kind=kind, reason=reason,
                                           item=item)


# ------------------------------------------------------------------------------------- owning
def bought(user):
    """Codes bought in the quiz shop (frames, backgrounds, unlocks, outfit), in any organisation."""
    from ..models import SparkTransaction

    return set(SparkTransaction.objects.filter(user=user, kind=SparkTransaction.SHOP).exclude(item="")
               .values_list("item", flat=True))


def crown_holder(user, org=None):
    """Holds a crown in ``org`` (in any organisation without one)."""
    from ..models import Crown

    crowns = Crown.objects.filter(user=user)
    return (crowns.filter(organization=org) if org is not None else crowns).exists()


def earned(user):
    """Outfit codes earned by playing (not for sale), in any organisation."""
    from ..models import PlayerBadge

    out = set()
    badges = set(PlayerBadge.objects.filter(user=user, key__in=(SHOWMASTER_BADGE, CHAMPION_BADGE))
                 .values_list("key", flat=True))
    if SHOWMASTER_BADGE in badges:
        out.add("acc_hand:golden_mic")
    if CHAMPION_BADGE in badges:
        out.add("acc_hand:golden_buzzer")
    if crown_holder(user):
        out.add("acc_neck:crown_pin")
    return out


def wearable_codes(user):
    """Everything the player may wear in the quiz: shared wardrobe and earned pieces."""
    return shared.wardrobe(user) | earned(user)


def shown(config, holds_crown):
    """The avatar as drawn: the crown pin comes off once its owner lost the crown."""
    if config.get("acc_neck") == "crown_pin" and not holds_crown:
        return {**config, "acc_neck": "none"}
    return config


def cosmetics(user):
    from ..models import QuizCosmetics

    return QuizCosmetics.objects.get_or_create(user=user)[0]


# ------------------------------------------------------------------------------------- buying
@transaction.atomic
def buy(user, org, slot, key):
    from ..models import SparkTransaction

    it = shop.item(slot, key)
    if it is None:
        raise ShopError("Diesen Artikel gibt es nicht.")
    if it.code in bought(user) or (slot in shop.OUTFIT_SLOTS and it.code in shared.wardrobe(user)):
        raise ShopError("Den hast du schon.")
    label = shop.OUTFIT_SLOTS.get(slot) or {"frame": "Rahmen", "background": "Hintergrund"}[slot]
    spend(user, org, it.price, SparkTransaction.SHOP, f"{label}: {it.name}", item=it.code)
    if slot in shop.OUTFIT_SLOTS:
        shared.add_to_wardrobe(user, it.code, WARDROBE_SOURCE)
    wear(user, slot, key)
    return it


def wear(user, slot, key):
    """Put a piece on (``key`` "" takes it off: back to the standard piece / no frame)."""
    if slot in shop.OUTFIT_SLOTS:
        if key and not shared.allowed(wearable_codes(user), slot, key):
            raise ShopError(shop.EARNED.get((slot, key), "Das musst du erst kaufen."))
        config = shared.config_for(user, CONTEXT) or shared.split({})[1]
        shared.save_outfit(user, CONTEXT, {**config, slot: key or None})
        return
    if slot not in ("frame", "background"):
        raise ShopError("Unbekannte Auswahl.")
    if key and f"{slot}:{key}" not in bought(user):
        raise ShopError("Den musst du erst kaufen.")
    c = cosmetics(user)
    setattr(c, slot, key or "")
    c.save()


@transaction.atomic
def set_name_color(user, org, colour):
    from ..models import SparkTransaction

    if colour and colour not in dict(shop.NAME_COLORS):
        raise ShopError("Diese Farbe gibt es nicht.")
    if shop.UNLOCK_NAME_COLOR not in bought(user):
        if not colour:
            return
        spend(user, org, shop.NAME_COLOR_PRICE, SparkTransaction.SHOP, "Namensfarbe freigeschaltet",
              item=shop.UNLOCK_NAME_COLOR)
    c = cosmetics(user)
    c.name_color = colour or ""
    c.save()


@transaction.atomic
def set_motto(user, org, text):
    """First motto: unlock price; every later change: change price. Removing is free."""
    from ..models import SparkTransaction

    text = " ".join((text or "").split())[: shop.MOTTO_MAX_LENGTH]
    c = cosmetics(user)
    if text == c.motto:
        return
    if text:
        if shop.UNLOCK_MOTTO not in bought(user):
            spend(user, org, shop.MOTTO_PRICE, SparkTransaction.SHOP, "Profil-Spruch freigeschaltet", item=shop.UNLOCK_MOTTO)
        else:
            spend(user, org, shop.MOTTO_CHANGE_PRICE, SparkTransaction.MOTTO, "Profil-Spruch geändert")
    c.motto = text
    c.save()
