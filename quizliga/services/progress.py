"""XP, levels, badges and crowns, derived by replaying the history.

Events in chronological order (all from :func:`progress_start` on, nothing retroactive):

- confirmed quizzes: XP for playing, placing and hosting, event and counter badges, crowns
- reviews: XP for the reviewer, star badges for the quizmaster
- contributed public elements and categories: community badges

Like the ratings, everything is rebuilt by :func:`recompute_progress`, so corrections (a changed
result, a withdrawn review) are reflected everywhere. Each organisation has its own XP, badges and
crowns; the noxt!-Pass badges only exist in organisations that use the Kickerliga too.

Hosting counts (XP, host badges) once someone other than the quizmaster vouched for the quiz:
somebody else entered the result, or at least one player reviewed it. A quizmaster cannot farm
XP by entering made-up quizzes.
"""

import datetime
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .. import gamification as g
from .rating import PROVISIONAL_QUIZZES, rating_start

UPSET_BELOW = 0.25
LOVED_MIN_REVIEWS, LOVED_AVERAGE = 3, 4.5
SHOWER_MIN_REVIEWS = 4
TOUGH_MIN_REVIEWS, TOUGH_AVERAGE = 3, 2


def progress_start():
    """First date that counts for XP and badges: ``QUIZ_PROGRESS_START``, else the rating start."""
    value = getattr(settings, "QUIZ_PROGRESS_START", None)
    if value is None:
        return rating_start()
    if isinstance(value, str):
        value = datetime.date.fromisoformat(value)
    return value


@dataclass
class Progress:
    xp: int = 0
    quizzes: int = 0
    wins: int = 0
    streak: int = 0
    second_streak: int = 0
    hosts: int = 0
    hosted_all_types: int = 0
    reviews: int = 0
    tips: int = 0
    tips_won: int = 0
    fair_quizzes: int = 0
    rating: int = 0              # only set once the player is no longer provisional
    rated_quizzes: int = 0
    elements: int = 0
    categories: int = 0
    best_category_plays: int = 0
    best_presence_streak: int = 0
    month_streak: int = 0
    partners_played: set = field(default_factory=set)
    partners_won: set = field(default_factory=set)
    duo_wins: Counter = field(default_factory=Counter)
    won_types: set = field(default_factory=set)
    hosted_types: set = field(default_factory=set)
    host_days: Counter = field(default_factory=Counter)
    presence: Counter = field(default_factory=Counter)   # competition -> current streak
    months: set = field(default_factory=set)
    loved: set = field(default_factory=set)              # hosted quizzes with Ø >= 4.5
    badges: dict = field(default_factory=dict)           # key -> {"result", "first", "count", "last"}

    def counter(self, name):
        if name == "partners_won":
            return len(self.partners_won)
        if name == "best_duo":
            return max(self.duo_wins.values(), default=0)
        if name == "loved_quizzes":
            return len(self.loved)
        return getattr(self, name)


def _month_streak(months, year, month):
    """Consecutive months with an entry, ending at (year, month)."""
    run = 0
    while (year, month) in months:
        run += 1
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return run


class Replay:
    def __init__(self, catalog, available_types, kicker_weeks=frozenset(), kicker_levels=None, fair_results=frozenset()):
        self.kicker_weeks = kicker_weeks
        self.kicker_levels = kicker_levels or {}
        self.fair_results = fair_results
        self.catalog = catalog
        self.counter_badges = [b for b in catalog.values() if b.counter]
        self.available_types = available_types
        self.progress = defaultdict(Progress)
        self.entries = []
        self.seq = 0
        self.group_members = defaultdict(set)
        self.gt_wins = defaultdict(Counter)
        self.crowns = {}                       # game type id -> [user id, since]
        self.category_plays = Counter()
        self.quiz_stars = defaultdict(list)
        self.showered = set()
        self.loved_paid = set()
        self.hosted = set()                    # results whose hosting counted (vouched for)
        self.week_elements = Counter()

    # -- entries --------------------------------------------------------------------------------
    def entry(self, uid, kind, result_id, day):
        return {"user_id": uid, "kind": kind, "result_id": result_id, "season_id": None, "earned_on": day, "xp": 0,
                "breakdown": [], "badges": [], "level_before": g.level_for_xp(self.progress[uid].xp),
                "coins": 0, "coin_breakdown": []}

    def gain(self, entry, label, xp):
        entry["xp"] += xp
        entry["breakdown"].append({"label": label, "xp": xp})
        self.progress[entry["user_id"]].xp += xp

    def earn(self, entry, label, coins):
        """Geistesblitze for this entry."""
        entry["coins"] += coins
        entry["coin_breakdown"].append({"label": label, "coins": coins})

    def close(self, entry):
        uid = entry["user_id"]
        if ("decathlete" in self.catalog and g.level_for_xp(self.progress[uid].xp) >= 10
                and self.kicker_levels.get(uid, 0) >= 10):
            self.unlock(entry, "decathlete")
        self.check_counters(entry)
        entry["level_after"] = g.level_for_xp(self.progress[entry["user_id"]].xp)
        for level in range(entry["level_before"] + 1, entry["level_after"] + 1):
            self.earn(entry, f"Level {level}", g.COINS_PER_LEVEL * level)
        if entry["xp"] or entry["badges"] or entry["coins"]:
            self.seq += 1
            entry["seq"] = self.seq
            self.entries.append(entry)

    def unlock(self, entry, key):
        badge = self.catalog[key]
        p = self.progress[entry["user_id"]]
        record = p.badges.get(key)
        if record is None:
            p.badges[key] = {"result": entry["result_id"], "first": entry["earned_on"], "count": 1,
                             "last": entry["earned_on"]}
            entry["badges"].append({"key": key, "count": 1, "new": True})
            self.gain(entry, f"Badge: {badge.name}", badge.xp)
            self.earn(entry, f"Badge: {badge.name}", g.COINS_BADGE[badge.rarity])
        elif badge.repeatable:
            record["count"] += 1
            record["last"] = entry["earned_on"]
            entry["badges"].append({"key": key, "count": record["count"], "new": False})
            self.earn(entry, f"Badge: {badge.name} ({record['count']}.)", g.COINS_BADGE_REPEAT[badge.rarity])

    def check_counters(self, entry):
        p = self.progress[entry["user_id"]]
        for badge in self.counter_badges:
            if badge.key not in p.badges and p.counter(badge.counter) >= badge.target:
                self.unlock(entry, badge.key)

    # -- quizzes --------------------------------------------------------------------------------
    def quiz(self, result, snapshots, reviewed, category_owner):
        from gameFiles.services.leaderboard import ranked_teams

        day = result.quiz_date
        teams = sorted(result.teams.all(), key=lambda t: t.slot)
        members = {team.pk: [u.pk for u in team.members.all()] for team in teams}
        points = sorted({t.points for t in teams}, reverse=True)
        level = len(points) < 2
        best = points[0]
        second = points[1] if not level else None
        sole_winner = sum(1 for t in teams if t.points == best) == 1
        places = {team.pk: place for place, team in ranked_teams(teams)}
        last_place = max(places.values())
        gt = result.game_type_id
        entries = {}

        for team in teams:
            ids = members[team.pk]
            place = places[team.pk]
            for uid in ids:
                p = self.progress[uid]
                e = entries[uid] = self.entry(uid, "quiz", result.pk, day)
                p.quizzes += 1
                self.gain(e, "Quiz gespielt", g.XP_QUIZ)
                self.earn(e, "Quiz gespielt", g.COINS_QUIZ)
                if result.pk in self.fair_results:
                    p.fair_quizzes += 1
                    self.earn(e, "Faire Teams", g.COINS_FAIR_TEAMS)
                if "double_agent" in self.catalog and (uid, *day.isocalendar()[:2]) in self.kicker_weeks:
                    self.unlock(e, "double_agent")
                snap = snapshots.get((result.pk, uid))
                if snap:
                    p.rated_quizzes += 1
                    if p.rated_quizzes >= PROVISIONAL_QUIZZES:
                        p.rating = snap.rating

                partners = [o for o in ids if o != uid]
                if any(o not in p.partners_played for o in partners):
                    self.unlock(e, "new_partner")
                p.partners_played.update(partners)

                if level:
                    continue
                won = place == 1
                if won:
                    p.wins += 1
                    p.streak += 1
                    self.gain(e, "Sieg", g.XP_WIN)
                    self.earn(e, "Sieg", g.COINS_WIN)
                    if p.streak == 3:
                        self.unlock(e, "hattrick")
                    p.partners_won.update(partners)
                    p.duo_wins.update(partners)
                    if sole_winner and (best >= 2 * second if second > 0 else best > 0):
                        self.unlock(e, "landslide")
                    if sole_winner and best - second == 1:
                        self.unlock(e, "photo_finish")
                    if snap and snap.win_chance < UPSET_BELOW:
                        self.unlock(e, "giant_killer")
                    if len(ids) == 1 and any(len(members[o.pk]) >= 2 for o in teams if o is not team):
                        self.unlock(e, "lone_wolf")
                    self.game_type_win(e, gt, day)
                else:
                    p.streak = 0
                if place == 2 and len(teams) >= 3:
                    self.gain(e, "Platz 2", g.XP_SECOND)
                    self.earn(e, "Platz 2", g.COINS_SECOND)
                p.second_streak = p.second_streak + 1 if place == 2 else 0
                if p.second_streak == 3:
                    self.unlock(e, "silver_spoon")
                if place == last_place and team.points == 0:
                    self.unlock(e, "red_lantern")

        master = result.quizmaster_id
        host_entry = self.entry(master, "host", result.pk, day)
        if result.created_by_id not in (None, master) or result.pk in reviewed:
            p = self.progress[master]
            p.hosts += 1
            self.hosted.add(result.pk)
            self.gain(host_entry, "Quiz moderiert", g.XP_HOST)
            self.earn(host_entry, "Quiz moderiert", g.COINS_HOST)
            p.hosted_types.add(gt)
            p.hosted_all_types = int(bool(self.available_types) and self.available_types <= p.hosted_types)
            p.host_days[day] += 1
            if p.host_days[day] == 2:
                self.unlock(host_entry, "double_shift")
        entries.setdefault(master, host_entry)

        present = set(entries)
        group = self.group_members[result.competition_id]
        group.update(present)
        for uid in group:
            p = self.progress[uid]
            if uid in present:
                p.presence[result.competition_id] += 1
                p.best_presence_streak = max(p.best_presence_streak, p.presence[result.competition_id])
                p.months.add((day.year, day.month))
                p.month_streak = max(p.month_streak, _month_streak(p.months, day.year, day.month))
            else:
                p.presence[result.competition_id] = 0

        owner_entry = None
        if result.category_ref_id and category_owner.get(result.category_ref_id):
            owner = category_owner[result.category_ref_id]
            self.category_plays[result.category_ref_id] += 1
            p = self.progress[owner]
            p.best_category_plays = max(p.best_category_plays, self.category_plays[result.category_ref_id])
            if owner not in entries:
                owner_entry = self.entry(owner, "content", result.pk, day)
            self.earn(entries.get(owner) or owner_entry, "Deine Kategorie wurde gespielt", g.COINS_CATEGORY_PLAYED)

        for e in entries.values():
            self.close(e)
        if host_entry is not entries[master]:
            self.close(host_entry)  # quizmaster also played? (not allowed by the form, but be safe)
        if owner_entry:
            self.close(owner_entry)

    def game_type_win(self, entry, gt, day):
        uid = entry["user_id"]
        p = self.progress[uid]
        wins = self.gt_wins[gt]
        wins[uid] += 1
        p.won_types.add(gt)
        if wins[uid] == g.PROFI_WINS and g.game_type_badge_key(gt) in self.catalog:
            self.unlock(entry, g.game_type_badge_key(gt))
        if self.available_types and self.available_types <= p.won_types:
            self.unlock(entry, "allrounder")
        holder = self.crowns.get(gt)
        if wins[uid] >= g.CROWN_MIN_WINS and (holder is None or (holder[0] != uid and wins[uid] > wins[holder[0]])):
            self.crowns[gt] = [uid, day]
            self.unlock(entry, "crown")

    # -- reviews --------------------------------------------------------------------------------
    def review(self, review, day):
        result = review.result
        e = self.entry(review.user_id, "review", result.pk, day)
        self.progress[review.user_id].reviews += 1
        self.gain(e, "Quiz bewertet", g.XP_REVIEW)
        self.earn(e, "Quiz bewertet", g.COINS_REVIEW)
        self.close(e)

        stars = self.quiz_stars[result.pk]
        stars.append(review.stars)
        master = result.quizmaster_id
        p = self.progress[master]
        average = sum(stars) / len(stars)
        if len(stars) >= LOVED_MIN_REVIEWS and average >= LOVED_AVERAGE:
            p.loved.add(result.pk)
        else:
            p.loved.discard(result.pk)
        me = self.entry(master, "review", result.pk, day)
        if (len(stars) >= g.LOVED_REVIEWS and average >= g.LOVED_AVERAGE and result.pk not in self.loved_paid
                and result.pk in self.hosted):
            self.loved_paid.add(result.pk)
            self.earn(me, "Dein Quiz kam gut an", g.COINS_LOVED)
        if len(stars) >= SHOWER_MIN_REVIEWS and min(stars) == 5 and result.pk not in self.showered:
            self.showered.add(result.pk)
            self.unlock(me, "star_shower")
        if len(stars) >= TOUGH_MIN_REVIEWS and average < TOUGH_AVERAGE:
            self.unlock(me, "tough_crowd")
        self.close(me)

    # -- seasons --------------------------------------------------------------------------------
    def season_end(self, season, entries, day):
        """Prizes of a finished season: badges for everyone placed, Geistesblitze for the podium."""
        for entry in entries:
            if not entry["place"]:
                continue
            e = self.entry(entry["user"].pk, "season", None, day)
            e["season_id"] = season.pk
            self.unlock(e, "season_regular")
            if entry["place"] <= 3:
                self.unlock(e, "season_podium")
                self.earn(e, f"Platz {entry['place']} in der Saison {season.name}", g.SEASON_PRIZES[entry["place"]])
            if entry["place"] == 1:
                self.unlock(e, "season_champion")
            self.close(e)

    # -- tips and bounties ----------------------------------------------------------------------
    def bet(self, bet, day):
        p = self.progress[bet.user_id]
        e = self.entry(bet.user_id, "stake", None, day)
        p.tips += 1
        if bet.status == "won":
            p.tips_won += 1
            if bet.chance < 0.3:
                self.unlock(e, "tip_underdog")
        self.close(e)

    def bounty(self, bounty, day):
        for uid in bounty.winners:
            e = self.entry(uid, "stake", bounty.result_id, day)
            self.unlock(e, "bounty_hunter")
            self.close(e)

    # -- contributions --------------------------------------------------------------------------
    def contribution(self, uid, kind, day):
        p = self.progress[uid]
        e = self.entry(uid, "content", None, day)
        if kind == "category":
            p.categories += 1
        else:
            p.elements += 1
            week = (uid, *day.isocalendar()[:2])
            self.week_elements[week] += 1
            if self.week_elements[week] <= g.COINS_ELEMENTS_PER_WEEK:
                self.earn(e, "Element beigesteuert", g.COINS_ELEMENT)
        self.close(e)


def _fair_results(results):
    """Results played with exactly the fair teams of their plan (team generator)."""
    from ..models import QuizPlan

    plans = {p.result_id: p for p in QuizPlan.objects.filter(fair=True, result__in=[r.pk for r in results])}
    out = set()
    for result in results:
        plan = plans.get(result.pk)
        if plan and {frozenset(u.pk for u in t.members.all()) for t in result.teams.all()} == set(plan.member_sets()):
            out.add(result.pk)
    return out


def _contributions(start):
    """``(date, created_on, kind, user id)`` of public elements and categories created from ``start``."""
    from gameFiles.models import Category, Hints, Image, Question, Sort, Sound, WhoKnowsMore

    rows = []
    for model in (Image, Sound, Question, Hints, WhoKnowsMore, Sort):
        for created_on, uid in (model.objects.filter(private_new=False, created_on__date__gte=start)
                                .values_list("created_on", "created_by_id")):
            rows.append((created_on, "element", uid))
    for created_on, uid in (Category.objects.filter(private=False, created_on__date__gte=start)
                            .values_list("created_on", "created_by_id")):
        rows.append((created_on, "category", uid))
    return rows


@transaction.atomic
def recompute_progress():
    """Rebuild XP entries, badges and crowns of every organisation. Returns the number of XP entries."""
    from ..models import Crown, PlayerBadge, XPEntry
    from .rating import quiz_organizations

    XPEntry.objects.all().delete()
    PlayerBadge.objects.all().delete()
    Crown.objects.all().delete()
    count = 0
    for org in quiz_organizations():
        count += _replay_progress(org)
    return count


def _replay_progress(org):
    """XP, badges and crowns of one organisation: only its quizzes, seasons and stakes count.

    Contributions (public elements and categories) belong to no organisation: they count in every
    organisation their author is a member of.
    """

    from gameFiles.models import Category, GameType, QuizGameResult
    from organizations.models import KICKER, Membership

    from ..models import (Crown, PlayerBadge, QuizBet, QuizBounty, QuizReview, QuizSeason, RatingSnapshot,
                          XPEntry)

    from . import noxt_pass

    start = progress_start()
    game_types = list(GameType.objects.all())
    results = list(QuizGameResult.objects.confirmed().of_org(org).filter(quiz_date__gte=start)
                   .prefetch_related("teams__members"))
    players = {u.pk for r in results for t in r.teams.all() for u in t.members.all()} | {r.quizmaster_id for r in results}
    with_kicker = org.has_app(KICKER)
    catalog = g.badges_by_key(game_types, with_kicker)
    replay = Replay(catalog, {gt.pk for gt in game_types if gt.available},
                    kicker_weeks=noxt_pass.kicker_weeks(players, org) if with_kicker else frozenset(),
                    kicker_levels=noxt_pass.kicker_levels(players, org) if with_kicker else {},
                    fair_results=_fair_results(results))
    result_ids = {r.pk for r in results}
    reviews = list(QuizReview.objects.filter(result_id__in=result_ids).select_related("result"))
    reviewed = {r.result_id for r in reviews}
    snapshots = {(s.result_id, s.user_id): s
                 for s in RatingSnapshot.objects.filter(organization=org, result_id__in=result_ids)}
    category_owner = dict(Category.objects.filter(pk__in={r.category_ref_id for r in results if r.category_ref_id})
                          .values_list("pk", "created_by_id"))

    events = []
    for r in results:
        events.append(((r.quiz_date, 0, r.created_at, r.pk), "quiz", r))
    for review in reviews:
        day = max(timezone.localtime(review.created_at).date(), review.result.quiz_date)
        events.append(((day, 1, review.created_at, review.pk), "review", review))
    from .seasons import standings

    today = timezone.localdate()
    for season in QuizSeason.objects.filter(organization=org, end__lt=today, end__gte=start):
        events.append(((season.end + datetime.timedelta(days=1), 3, season.end, season.pk), "season", season))

    def local_day(moment):
        return timezone.localtime(moment).date()

    for bet in QuizBet.objects.filter(plan__organization=org, status__in=("won", "lost"), settled_at__date__gte=start):
        events.append(((local_day(bet.settled_at), 4, bet.settled_at, bet.pk), "bet", bet))
    for bounty in QuizBounty.objects.filter(organization=org, status="claimed", settled_at__date__gte=start):
        events.append(((local_day(bounty.settled_at), 4, bounty.settled_at, bounty.pk), "bounty", bounty))
    members = set(Membership.objects.current().filter(organization=org).values_list("user_id", flat=True))
    for index, (created_on, kind, uid) in enumerate(_contributions(start)):
        if uid in members:
            events.append(((timezone.localtime(created_on).date(), 2, created_on, index), kind, uid))
    events.sort(key=lambda e: e[0])

    for (day, *_), kind, obj in events:
        if kind == "quiz":
            replay.quiz(obj, snapshots, reviewed, category_owner)
        elif kind == "review":
            replay.review(obj, day)
        elif kind == "season":
            replay.season_end(obj, standings(obj), day)
        elif kind == "bet":
            replay.bet(obj, day)
        elif kind == "bounty":
            replay.bounty(obj, day)
        else:
            replay.contribution(obj, kind, day)

    XPEntry.objects.bulk_create([XPEntry(organization=org, **e) for e in replay.entries])
    PlayerBadge.objects.bulk_create([
        PlayerBadge(user_id=uid, organization=org, key=key, result_id=rec["result"], unlocked_on=rec["first"],
                    count=rec["count"], last_earned_on=rec["last"])
        for uid, p in replay.progress.items() for key, rec in p.badges.items()
    ])
    Crown.objects.bulk_create([
        Crown(game_type_id=gt, organization=org, user_id=uid, since=since, wins=replay.gt_wins[gt][uid])
        for gt, (uid, since) in replay.crowns.items()
    ])
    return len(replay.entries)


# ------------------------------------------------------------------------------- reading
def xp_totals(org, user_ids=None):
    from django.db.models import Sum

    from ..models import XPEntry

    qs = XPEntry.objects.filter(organization=org)
    if user_ids is not None:
        qs = qs.filter(user_id__in=user_ids)
    return dict(qs.values_list("user_id").annotate(total=Sum("xp")).values_list("user_id", "total"))


def level_of(user, org):
    return g.level_info(xp_totals(org, [user.pk]).get(user.pk, 0))
