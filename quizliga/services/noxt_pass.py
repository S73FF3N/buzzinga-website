"""noxt!-Pass: what the quiz knows about the Kickerliga (only if it is installed in this project).

Read-only and loosely coupled: the Kickerliga is looked up through the app registry and its public
helpers. Without it everything here returns empty values and the noxt!-Pass badges are hidden.
Kickerliga changes do not trigger a quiz recompute; the badges catch up with the next one.
"""

from django.apps import apps
from django.urls import NoReverseMatch, reverse


def kicker_available():
    return apps.is_installed("kicker")


def kicker_weeks(user_ids):
    """``{(user id, ISO year, ISO week)}`` of counted Kickerliga matches."""
    if not kicker_available():
        return set()
    Match = apps.get_model("kicker", "Match")
    out = set()
    rows = (Match.objects.counted().exclude(ended_at=None)
            .values_list("ended_at", "blue_defender__user_id", "blue_attacker__user_id",
                         "red_defender__user_id", "red_attacker__user_id"))
    for ended_at, *uids in rows:
        year, week, _ = ended_at.isocalendar()
        out.update((uid, year, week) for uid in uids if uid in user_ids)
    return out


def kicker_levels(user_ids):
    """``user id -> Kickerliga level`` for users with a Kickerliga player."""
    if not kicker_available():
        return {}
    from kicker.gamification import level_for_xp
    from kicker.services.stats import player_xp

    Player = apps.get_model("kicker", "Player")
    players = dict(Player.objects.filter(user_id__in=user_ids).values_list("pk", "user_id"))
    xp = player_xp(list(players))
    return {uid: level_for_xp(xp.get(pid, 0)) for pid, uid in players.items()}


def kicker_profile(user):
    """Level, title and link of the user's Kickerliga profile, or None."""
    if not kicker_available():
        return None
    from kicker.gamification import level_for_xp, title_for_level
    from kicker.services.stats import player_xp

    player = apps.get_model("kicker", "Player").objects.filter(user=user).first()
    if player is None:
        return None
    level = level_for_xp(player_xp([player.pk]).get(player.pk, 0))
    try:
        url = player.get_absolute_url()
    except NoReverseMatch:
        url = ""
    return {"level": level, "title": title_for_level(level), "url": url}
