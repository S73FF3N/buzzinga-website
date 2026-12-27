"""Live-Quiz at a Quizabend: the rules of "Wer weiß mehr?" and "Sortieren" as in the Buzzinga game.

The teams sit in the same room and tell the quizmaster their answers; the quizmaster enters them on the
website (later the players are meant to enter them in an app themselves). The server keeps the whole
state in :class:`quizliga.models.LiveGame`, a second page shows it without solutions.

Both games go round the table. On its turn a team has a few seconds (30 or 20, the clock only shows
the time: as in the game, the quizmaster decides when it is up):

- **Wer weiß mehr?** The team names one answer of the list. Right: the answer shows up and the next
  team is on. Wrong or none: the team is out of this round. The last team left gets a point; if all
  answers are found, every team still in gets one.
- **Sortieren** One element is already in the list. The team picks an element and names the place it
  belongs in. Right: it goes in, next team. Wrong or none: the team is out and the element stays in the
  pool. The last team left gets a point; if everything is sorted, every team still in gets one.

The game is over when a team has reached the points to win, or after the last round. Then the result is
saved with these teams, entered by the quizmaster, so it counts right away.
"""

import copy
import random
import time

from django.db import transaction
from django.utils import timezone

from gameFiles.models import SORT_GAME_TYPE_ID, Category
from gameFiles.services import play

WHO_KNOWS_MORE_GAME_TYPE_ID = 5
KINDS = {WHO_KNOWS_MORE_GAME_TYPE_ID: "list", SORT_GAME_TYPE_ID: "sort"}
TURN_SECONDS = {"list": 30, "sort": 20}
MIN_TEAMS, MAX_TEAMS = 2, 8
UNDO_STEPS = 20

# Phases of a game
BETWEEN = "between"     # before a round: scores, "Nächste Runde"
READY = "ready"         # Wer weiß mehr?: the topic is shown, the first turn has not started
TURN = "turn"           # a team is on
ROUND_OVER = "round_over"
GAME_OVER = "game_over"


class LiveError(Exception):
    """An action that does not fit the current state; the message is for the quizmaster."""


def kind_of(category):
    return KINDS.get(category.game_type_id)


def categories_for(user):
    """Quizzes a quizmaster can choose: published ones and their own drafts, of the games playable live."""
    from django.db.models import Q

    return (Category.objects.filter(game_type_id__in=KINDS)
            .filter(Q(private=False) | Q(created_by=user))
            .select_related("game_type").order_by("game_type_id", "name_de"))


def rounds_of(category, user):
    """Ids of the complete rounds of ``category`` (all of them in a draft)."""
    kind = kind_of(category)
    if kind is None:
        return []
    return list(play.elements(category, user, kind).values_list("pk", flat=True))


# --- Starting -------------------------------------------------------------------------------------

def start(*, organization, competition, quizmaster, category, teams, target_score, plan=None):
    """A new running game; ``teams``: ``[{"name": …, "members": [user ids]}]`` in playing order."""
    from ..models import LiveGame

    element_ids = rounds_of(category, quizmaster)
    if not element_ids:
        raise LiveError("Dieses Quiz hat keine spielbaren Runden.")
    random.shuffle(element_ids)
    teams = [{"name": (t.get("name") or "").strip()[:50] or f"Team {i}", "members": list(t["members"])}
             for i, t in enumerate(teams, start=1)]
    return LiveGame.objects.create(
        organization=organization, competition=competition, quizmaster=quizmaster, category=category,
        plan=plan, teams=teams, target_score=target_score, element_ids=element_ids,
        scores=[0] * len(teams),
        state={"phase": BETWEEN, "turn": 0 if kind_of(category) == "list" else -1, "active": [True] * len(teams),
               "message": "", "tone": "", "history": [], "undo": []},
    )


# --- Views of the state ---------------------------------------------------------------------------

def snapshot(game, master=False):
    """What the pages show. Without ``master`` nothing is in it that the teams must not see yet."""
    state = game.state
    kind = kind_of(game.category)
    members = _member_names(game)
    data = {
        "version": game.version,
        "status": game.status,
        "kind": kind,
        "quiz": game.category.name_de,
        "phase": state["phase"],
        "round": game.position,
        "rounds": game.rounds,
        "target": game.target_score,
        "teams": [{"name": t["name"], "members": members[i], "score": s, "active": a}
                  for i, (t, s, a) in enumerate(zip(game.teams, game.scores, state["active"]))],
        "turn": state["turn"] if state["phase"] == TURN else None,
        "turn_seconds": TURN_SECONDS[kind],
        "turn_left": _turn_left(game) if state["phase"] == TURN else None,
        "message": state.get("message", ""),
        "tone": state.get("tone", ""),
        "round_winners": state.get("round_winners", []),
        "history": state.get("history", []),
        "board": None,
    }
    if state.get("board"):
        data["board"] = _board_view(kind, state["board"], master, state["phase"] in (ROUND_OVER, GAME_OVER))
    if state["phase"] == GAME_OVER:
        best = max(game.scores)
        data["winners"] = [i for i, s in enumerate(game.scores) if s == best]
    if master:
        data["can_undo"] = bool(state.get("undo")) and game.running
        data["result_id"] = game.result_id
    return data


def _member_names(game):
    """Display names of each team's players, in alphabetical order (two queries)."""
    from django.contrib.auth import get_user_model

    from ..names import names_for

    ids = {uid for team in game.teams for uid in team["members"]}
    names = names_for(get_user_model().objects.filter(pk__in=ids))
    return [sorted((names[uid] for uid in team["members"] if uid in names), key=str.casefold)
            for team in game.teams]


def _turn_left(game):
    elapsed = time.time() - game.state.get("turn_started", time.time())
    return max(0, round(TURN_SECONDS[kind_of(game.category)] - elapsed))


def _board_view(kind, board, master, reveal):
    """Wer weiß mehr?: the quizmaster sees all answers, the room the found ones. Sortieren: the values stay
    hidden from everyone until the end of the round (the server checks the places)."""
    if kind == "list":
        return {
            "title": board["title"],
            "total": len(board["answers"]),
            "found": board["found"],
            "answers": [{"n": a["n"], "text": a["text"] if master or reveal or a["n"] in board["found"] else None,
                         "found": a["n"] in board["found"]} for a in board["answers"]],
        }
    items = {e["n"]: e for e in board["elements"]}
    items[0] = board["reference"]

    def item(n, show_value):
        element = items[n]
        view = {"n": n, "name": element["name"], "reference": n == 0}
        if show_value:
            view["value"] = element.get("display") or play.format_value(element["value"], board["unit"])
        return view

    view = {
        "title": board["criterion"],
        "top_label": board["top_label"],
        "bottom_label": board["bottom_label"],
        "sorted": [item(n, reveal) for n in board["sorted"]],
        "pool": [item(n, False) for n in board["pool"]],
        "last": board.get("last"),
    }
    if reveal:
        ordered = sorted(items, key=lambda n: items[n]["value"], reverse=board["descending"])
        view["solution"] = [dict(item(n, True), placed=n in board["sorted"]) for n in ordered]
    return view


# --- Rounds ---------------------------------------------------------------------------------------

def _load_board(game):
    kind = kind_of(game.category)
    element_id = game.element_ids[game.position]
    if kind == "list":
        element = game.category.whoknowsmoreelements.get(pk=element_id)
        answers = sorted(element.answers.all(), key=lambda a: (a.count_id is None, a.count_id or 0, a.pk))
        return {"element": element_id, "title": element.solution,
                "answers": [{"n": n, "text": a.answer} for n, a in enumerate(answers, start=1)], "found": []}
    element = game.category.sorts.get(pk=element_id)
    top, bottom = play._sort_labels(element)
    elements = list(element.elements.all())
    random.shuffle(elements)
    return {
        "element": element_id, "criterion": element.solution, "top_label": top, "bottom_label": bottom,
        "unit": element.unit, "descending": element.descending,
        "reference": {"name": element.reference_name, "value": element.reference_value,
                      "display": element.reference_display},
        "elements": [{"n": n, "name": e.name, "value": e.value, "display": e.display}
                     for n, e in enumerate(elements, start=1)],
        "pool": list(range(1, len(elements) + 1)),
        "sorted": [0],
        "last": None,
    }


def _next_turn(state):
    """The next team still in the round, after the current one."""
    n = len(state["active"])
    for offset in range(1, n + 1):
        candidate = (state["turn"] + offset) % n
        if state["active"][candidate]:
            state["turn"] = candidate
            break
    state["turn_started"] = time.time()


def _start_turn(state):
    state["phase"] = TURN
    state["turn_started"] = time.time()


def _end_round(game, all_done):
    """Every team still in gets a point: the last one left, or all of them when nothing is left to find."""
    state = game.state
    winners = [i for i, active in enumerate(state["active"]) if active]
    for i in winners:
        game.scores[i] += 1
    state["round_winners"] = winners
    state["phase"] = ROUND_OVER
    state["history"].append({"round": game.position + 1, "title": state["board"].get("title")
                             or state["board"].get("criterion"), "winners": winners, "all": all_done})
    if all_done:
        state["message"] = "Alles gelöst!" if kind_of(game.category) == "list" else "Alles sortiert!"
        state["tone"] = "right"


def _eliminate(game, message):
    state = game.state
    state["active"][state["turn"]] = False
    state["message"], state["tone"] = message, "wrong"
    if sum(state["active"]) <= 1:
        _end_round(game, all_done=False)
    else:
        _next_turn(state)


def _game_over(game):
    return max(game.scores) >= game.target_score or game.position >= game.rounds


# --- Actions of the quizmaster -------------------------------------------------------------------

def act(game, action, payload=None):
    """Apply an action of the quizmaster, save and return the new state. Raises :class:`LiveError`."""
    from ..models import LiveGame

    payload = payload or {}
    with transaction.atomic():
        game = LiveGame.objects.select_for_update().select_related("category").get(pk=game.pk)
        if not game.running:
            raise LiveError("Das Quiz ist schon beendet.")
        if action == "undo":
            _undo(game)
        else:
            handler = ACTIONS.get(action)
            if handler is None:
                raise LiveError("Unbekannte Aktion.")
            before = _memento(game)
            game.state["message"], game.state["tone"] = "", ""
            handler(game, payload)
            if action != "abort":
                game.state["undo"] = (game.state.get("undo", []) + [before])[-UNDO_STEPS:]
        if game.state["phase"] == GAME_OVER and game.running:
            _finish(game)
        game.version += 1
        game.save()
    return game


def _memento(game):
    state = {k: v for k, v in game.state.items() if k != "undo"}
    return {"state": copy.deepcopy(state), "scores": list(game.scores), "position": game.position}


def _undo(game):
    stack = game.state.get("undo") or []
    if not stack:
        raise LiveError("Es gibt nichts rückgängig zu machen.")
    memento = stack.pop()
    game.state = dict(memento["state"], undo=stack)
    game.scores, game.position = memento["scores"], memento["position"]
    if game.state["phase"] == TURN:
        game.state["turn_started"] = time.time()  # the team gets its time again


def _phase(game, *phases):
    if game.state["phase"] not in phases:
        raise LiveError("Das passt gerade nicht. Lade die Seite neu.")


def _next_round(game, payload):
    """From the scores (or the end of a round) to the next round, or to the winners."""
    _phase(game, BETWEEN, ROUND_OVER)
    state = game.state
    if state["phase"] == ROUND_OVER:
        game.position += 1
        if _game_over(game):
            state["phase"] = GAME_OVER
            return
    state["board"] = _load_board(game)
    state["active"] = [True] * len(game.teams)
    state["round_winners"] = []
    if kind_of(game.category) == "list":
        # Wer weiß mehr?: the team on at the end of the last round starts; the quizmaster starts the clock
        state["phase"] = READY
    else:
        # Sortieren: the next team starts right away
        _next_turn(state)
        state["phase"] = TURN


def _go(game, payload):
    _phase(game, READY)
    _start_turn(game.state)


def _wrong(game, payload):
    _phase(game, TURN)
    _eliminate(game, "Falsch!" if kind_of(game.category) == "list" else "Keine Antwort")


def _found(game, payload):
    """Wer weiß mehr?: the team on named answer ``n``."""
    _phase(game, TURN)
    if kind_of(game.category) != "list":
        raise LiveError("Nur bei „Wer weiß mehr?“.")
    state, board = game.state, game.state["board"]
    try:
        n = int(payload.get("answer"))
    except (TypeError, ValueError):
        raise LiveError("Diese Antwort gibt es nicht.")
    if not any(a["n"] == n for a in board["answers"]):
        raise LiveError("Diese Antwort gibt es nicht.")
    if n in board["found"]:
        raise LiveError("Schon gelöst!")
    board["found"].append(n)
    state["message"], state["tone"] = "Richtig!", "right"
    if len(board["found"]) == len(board["answers"]):
        _end_round(game, all_done=True)
    else:
        _next_turn(state)


def is_valid_placement(sorted_values, value, slot, descending=True):
    """Whether ``value`` fits into ``slot`` (1-based: 1 above the first item, len+1 below the last) of an
    already sorted list. Equal neighbours count as right."""
    above = sorted_values[slot - 2] if slot > 1 else None
    below = sorted_values[slot - 1] if slot <= len(sorted_values) else None
    if descending:
        return (above is None or above >= value) and (below is None or value >= below)
    return (above is None or above <= value) and (below is None or value <= below)


def _place(game, payload):
    """Sortieren: the team on puts element ``element`` into place ``slot``."""
    _phase(game, TURN)
    if kind_of(game.category) != "sort":
        raise LiveError("Nur bei „Sortieren“.")
    board = game.state["board"]
    try:
        n, slot = int(payload.get("element")), int(payload.get("slot"))
    except (TypeError, ValueError):
        raise LiveError("Wähle ein Element und einen Platz.")
    if n not in board["pool"]:
        raise LiveError("Dieses Element gibt es nicht mehr.")
    if not 1 <= slot <= len(board["sorted"]) + 1:
        raise LiveError("Diesen Platz gibt es nicht.")
    elements = {e["n"]: e for e in board["elements"]}
    value_of = lambda m: board["reference"]["value"] if m == 0 else elements[m]["value"]  # noqa: E731
    values = [value_of(m) for m in board["sorted"]]
    if is_valid_placement(values, elements[n]["value"], slot, board["descending"]):
        board["sorted"].insert(slot - 1, n)
        board["pool"].remove(n)
        board["last"] = {"n": n, "right": True}
        game.state["message"], game.state["tone"] = "Richtig!", "right"
        if not board["pool"]:
            _end_round(game, all_done=True)
        else:
            _next_turn(game.state)
    else:
        board["last"] = {"n": n, "right": False, "slot": slot}
        _eliminate(game, f"Falsch: {elements[n]['name']}")


def _end_early(game, payload):
    """End the game after this round (or now, between rounds): the scores so far count."""
    _phase(game, BETWEEN, ROUND_OVER)
    if game.state["phase"] == ROUND_OVER:
        game.position += 1
    if game.position == 0:
        raise LiveError("Noch keine Runde gespielt. Brich das Quiz ab, wenn es nicht stattfindet.")
    game.state["phase"] = GAME_OVER


def _abort(game, payload):
    game.status = game.ABORTED
    game.finished_at = timezone.now()


ACTIONS = {"next": _next_round, "go": _go, "wrong": _wrong, "found": _found, "place": _place,
           "end": _end_early, "abort": _abort}


# --- Result ----------------------------------------------------------------------------------------

def _finish(game):
    """Save the result with the teams and their points (entered by the quizmaster: it counts right away)."""
    from gameFiles.models import QuizGameResult, QuizTeam
    from gameFiles.services import quiz_results as rules

    from . import stakes

    category = game.category
    result = QuizGameResult(game_type_id=category.game_type_id, category_ref=category, category=category.name_de,
                            quiz_date=timezone.localdate(), competition=game.competition,
                            quizmaster=game.quizmaster, created_by=game.quizmaster)
    rules.apply_status_after_save(result, game.quizmaster)
    result.save()
    for slot, (team, points) in enumerate(zip(game.teams, game.scores), start=1):
        row = QuizTeam.objects.create(result=result, slot=slot, name=team["name"], points=points)
        row.members.set(team["members"])
    if game.plan_id:
        stakes.link_result(game.plan, result)
    game.result = result
    game.status = game.FINISHED
    game.finished_at = timezone.now()
    game.state["undo"] = []
