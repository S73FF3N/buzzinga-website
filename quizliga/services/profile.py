"""Read-side helpers for the player profile, the badge page and the result page."""

from collections import Counter, defaultdict

from django.db.models import Count

from .. import gamification as g
from .progress import progress_start, xp_totals


def catalog():
    from gameFiles.models import GameType

    return g.badges_by_key(GameType.objects.all())


def visible_badge(badge, viewer_owns):
    """Name and description as the viewer may see them (secret badges stay hidden until unlocked)."""
    if badge.secret and not viewer_owns:
        return {"name": "???", "description": "Geheimes Badge. Die Bedingung erfährst du, wenn du es hast."}
    return {"name": badge.name, "description": badge.description}


def skills_for(user):
    """Quiz points, wins and tier per game type, plus crowns. Only quizzes from the progress start."""
    from gameFiles.models import GameType, QuizGameResult
    from gameFiles.services.leaderboard import quiz_points

    from ..models import Crown

    points, wins, played = Counter(), Counter(), Counter()
    results = (QuizGameResult.objects.confirmed().filter(quiz_date__gte=progress_start(), teams__members=user)
               .distinct().prefetch_related("teams__members"))
    for result in results:
        teams = list(result.teams.all())
        normalized = quiz_points(teams) or {}
        best = max(t.points for t in teams)
        for team in teams:
            if any(m.pk == user.pk for m in team.members.all()):
                played[result.game_type_id] += 1
                points[result.game_type_id] += normalized.get(team, 0)
                if normalized and team.points == best:
                    wins[result.game_type_id] += 1
    crowns = {c.game_type_id: c for c in Crown.objects.filter(user=user)}
    skills = []
    for gt in GameType.objects.filter(available=True).order_by("pk"):
        info = g.skill_info(round(points[gt.pk], 1))
        info.update(game_type=gt, wins=wins[gt.pk], played=played[gt.pk], crown=crowns.get(gt.pk))
        skills.append(info)
    return skills


def badges_of(user, viewer):
    """The user's badges grouped by category, hiding private ones from other viewers."""
    from ..models import PlayerBadge

    badges = catalog()
    own = viewer.pk == user.pk
    rows = defaultdict(list)
    for pb in PlayerBadge.objects.filter(user=user).order_by("-last_earned_on"):
        badge = badges.get(pb.key)
        if badge is None or (badge.private and not own):
            continue
        rows[badge.category].append({"badge": badge, "count": pb.count, "unlocked_on": pb.unlocked_on,
                                     "last_earned_on": pb.last_earned_on})
    return [(label, rows[key]) for key, label in g.CATEGORIES if rows[key]]


def badge_page(viewer):
    """All badges by category with how many players have them and whether the viewer has them."""
    from ..models import PlayerBadge

    badges = catalog()
    holders = dict(PlayerBadge.objects.values_list("key").annotate(n=Count("user")).values_list("key", "n"))
    top = {}
    for key, uid, count in (PlayerBadge.objects.filter(count__gt=1).order_by("key", "-count", "unlocked_on")
                            .values_list("key", "user__username", "count")):
        top.setdefault(key, (uid, count))
    mine = {pb.key: pb for pb in PlayerBadge.objects.filter(user=viewer)}
    groups = defaultdict(list)
    for badge in badges.values():
        owned = mine.get(badge.key)
        groups[badge.category].append({
            "badge": badge, **visible_badge(badge, owned is not None), "owned": owned,
            "holders": None if badge.private else holders.get(badge.key, 0),
            "holders_label": "" if badge.private else f"{holders.get(badge.key, 0)} Spieler",
            "top": None if badge.private or not badge.repeatable else top.get(badge.key),
        })
    return [(label, groups[key]) for key, label in g.CATEGORIES if groups[key]]


def xp_for_result(result, viewer):
    """XP entries of a quiz (playing and hosting) per user, with badge objects resolved.

    Private badges are only listed for their owner.
    """
    badges = catalog()
    per_user = {}
    for entry in result.xp_entries.filter(kind__in=["quiz", "host"]).select_related("user"):
        row = per_user.setdefault(entry.user_id, {"user": entry.user, "xp": 0, "coins": 0, "badges": [],
                                                  "level_up": None})
        row["xp"] += entry.xp
        row["coins"] += entry.coins
        if entry.level_after > entry.level_before:
            row["level_up"] = (entry.level_after, g.title_for_level(entry.level_after))
        for item in entry.badges:
            badge = badges.get(item["key"])
            if badge and (not badge.private or entry.user_id == viewer.pk):
                row["badges"].append({"badge": badge, "count": item["count"], "new": item["new"]})
    return per_user


def levels_for(user_ids):
    totals = xp_totals(user_ids)
    return {uid: g.level_for_xp(totals.get(uid, 0)) for uid in user_ids}
