"""Playing a quiz online, alone (Bereich Spielen, docs/UX_UMBAU_PLAN.md 3.1).

The server is the referee: it picks the questions, remembers what each question showed and checks
the answers. The browser only gets what it has to display, a solution only after the answer.

Four kinds, by the elements of the quiz:

``choice``  Multiple Choice (``Question``): the solution and three wrong options, shuffled.
``image``   Bilderquiz (``Image``): the picture and up to four options, the wrong ones being the
            solutions of other pictures of the same quiz, so authors need nothing extra.
``list``    Wer weiß mehr? (``WhoKnowsMore``): free text against the list of answers, forgiving
            small typos, until the time is up or the player stops.
``sort``    Sortieren (``Sort``): bring the elements and the reference into order.
``hint``    10 Hinweise (``Hints``): hints one after another, four options as for pictures; the
            fewer hints needed, the more points.

Every question is worth ``MAX_POINTS``. One state machine for one player; it is meant to carry the
online quiz nights of the Quizliga later (several players per round).
"""

import datetime
import random
import re
import unicodedata

from django.db import transaction
from django.db.models import Count, Max
from django.utils import timezone

from ..models import Hints, Image, PlayAnswer, PlayRound, Question, Sort, WhoKnowsMore

MAX_POINTS = 10
CHOICE_SECONDS = 20
GRACE_SECONDS = 3  # network and rendering: answers this late still count
GUEST_ROUNDS_KEPT_DAYS = 30
SESSION_KEY = "play_rounds"

KINDS = {"questions": "choice", "images": "image", "whoknowsmoreelements": "list", "sorts": "sort", "hints": "hint"}
MODELS = {"choice": Question, "image": Image, "list": WhoKnowsMore, "sort": Sort, "hint": Hints}
LENGTHS = {"choice": (10, 20, 0), "image": (10, 20, 0), "list": (1, 3, 0), "sort": (3, 5, 0), "hint": (5, 10, 0)}
HINT_SECONDS = 120
LABELS = {"choice": ("Frage", "Fragen"), "image": ("Bild", "Bilder"), "list": ("Liste", "Listen"),
          "sort": ("Runde", "Runden"), "hint": ("Begriff", "Begriffe")}
MIN_ELEMENTS = {"image": 2, "hint": 2}  # at least one wrong option


class PlayError(Exception):
    """An answer that does not fit the round (stale page, finished round, nonsense)."""


# --- Which quizzes can be played --------------------------------------------------------------------

def playable_game_types():
    """Ids of the Spielarten that can be played online."""
    from ..models import Category

    return [game_type for game_type, related in Category.ELEMENTS.items() if related in KINDS]


def kind_of(category):
    from ..models import Category

    return KINDS.get(Category.ELEMENTS.get(category.game_type_id))


def may_view(category, user):
    """Published quizzes for everyone, drafts for their author and the Redaktion."""
    from .editor import may_edit_quiz

    return not category.private or may_edit_quiz(category, user)


def may_preview(category, user):
    """Probespielen, with the questions that are not published yet: the quiz's author and the Redaktion."""
    from .editor import may_edit_quiz

    return may_edit_quiz(category, user)


def elements(category, user, kind=None, preview=False):
    """The elements a round of ``category`` draws from: published ones (all of them in a Probespiel and in a
    draft, which only its author and the Redaktion play), nothing explicit for guests, only complete ones."""
    kind = kind or kind_of(category)
    if kind is None:
        return MODELS["choice"].objects.none()
    queryset = MODELS[kind].objects.filter(category=category)
    if not category.private and not preview:
        queryset = queryset.filter(private_new=False)
    if not user.is_authenticated:
        queryset = queryset.exclude(explicit=True)
    if kind == "image":
        queryset = queryset.exclude(image_file="")
    elif kind == "list":
        queryset = queryset.annotate(n=Count("answers")).filter(n__gt=0)
    elif kind == "sort":
        queryset = queryset.annotate(n=Count("elements")).filter(n__gt=0)
    return queryset


def playable(category, user, preview=False):
    """The kind if ``category`` can be played online by ``user``, else ``None``."""
    kind = kind_of(category)
    if kind is None or not may_view(category, user) or (preview and not may_preview(category, user)):
        return None
    return kind if elements(category, user, kind, preview).count() >= MIN_ELEMENTS.get(kind, 1) else None


def length_choices(kind, available):
    """``(value, label)`` for the round lengths that make sense with ``available`` elements; 0 is all."""
    one, many = LABELS[kind]
    choices = [(n, f"{n} {many}") for n in LENGTHS[kind] if 0 < n < available]
    return choices + [(0, f"Alle {available} {many}" if available > 1 else f"1 {one}")]


def default_length(choices):
    """The length preselected among ``choices``: the shortest real one, else all."""
    return choices[0][0] if choices else 0


# --- Rounds -------------------------------------------------------------------------------------------

def start(category, user, session, length=0, preview=False):
    """A new round. Drafts are always a Probespiel: they never count."""
    preview = preview or category.private
    kind = playable(category, user, preview)
    if kind is None:
        raise PlayError("Dieses Quiz kann nicht online gespielt werden.")
    ids = list(elements(category, user, kind, preview).values_list("id", flat=True))
    random.shuffle(ids)
    if length:
        ids = ids[:length]
    PlayRound.objects.filter(user=None, started_at__lt=timezone.now()
                             - datetime.timedelta(days=GUEST_ROUNDS_KEPT_DAYS)).delete()
    round_ = PlayRound.objects.create(category=category, user=user if user.is_authenticated else None, kind=kind,
                                      length=length, element_ids=ids, max_score=MAX_POINTS * len(ids), preview=preview)
    tokens = session.get(SESSION_KEY, [])
    session[SESSION_KEY] = (tokens + [str(round_.token)])[-20:]
    return round_


def owned(round_, request):
    """Whether the person may play/see ``round_``: their account's, or one this browser started.

    A guest's round started in this browser becomes the account's once they sign in.
    """
    user = request.user
    if round_.user_id is not None:
        return user.is_authenticated and user.pk == round_.user_id
    if str(round_.token) not in request.session.get(SESSION_KEY, []):
        return False
    if user.is_authenticated:
        round_.user = user
        round_.save(update_fields=["user"])
    return True


def _element(round_):
    """The current element, skipping ones deleted since the round started. ``None`` when finished."""
    model = MODELS[round_.kind]
    while round_.position < round_.count:
        element = model.objects.filter(pk=round_.element_ids[round_.position]).first()
        if element is not None:
            return element
        round_.element_ids = round_.element_ids[:round_.position] + round_.element_ids[round_.position + 1:]
        round_.max_score = MAX_POINTS * round_.count
        round_.save(update_fields=["element_ids", "max_score"])
    if round_.finished_at is None:
        round_.finished_at = timezone.now()
        round_.save(update_fields=["finished_at"])
    return None


def _time_limit(kind, element, state):
    if kind in ("choice", "image"):
        return CHOICE_SECONDS
    if kind == "hint":
        return HINT_SECONDS
    if kind == "list":
        return min(300, max(60, 30 + 6 * len(state["answers"])))
    return None


def _new_state(round_, element):
    state = {"element": element.pk, "started": timezone.now().isoformat()}
    if round_.kind == "choice":
        options = list(dict.fromkeys(o for o in (element.solution, element.option1, element.option2, element.option3) if o))
        random.shuffle(options)
        state["options"] = options
    elif round_.kind in ("image", "hint"):
        others = {}
        for solution in (MODELS[round_.kind].objects.filter(category=round_.category).exclude(pk=element.pk)
                         .values_list("solution", flat=True)):
            if _normalize(solution) != _normalize(element.solution):
                others.setdefault(_normalize(solution), solution)
        options = [element.solution] + random.sample(list(others.values()), min(3, len(others)))
        random.shuffle(options)
        state["options"] = options
        if round_.kind == "hint":
            state["hints"] = _hints(element)
            state["shown"] = 1
    elif round_.kind == "list":
        state["answers"] = list(element.answers.order_by("answer").values_list("answer", flat=True))
        state["found"] = []
    elif round_.kind == "sort":
        keys = ["r"] + [str(pk) for pk in element.elements.values_list("pk", flat=True)]
        random.shuffle(keys)
        state["order"] = keys
    return state


def _elapsed(state):
    return (timezone.now() - datetime.datetime.fromisoformat(state["started"])).total_seconds()


def question(round_):
    """What the browser shows for the current question, or ``{"done": True}``. Starts its clock."""
    element = _element(round_)
    if element is None:
        return {"done": True}
    state = round_.state
    if state.get("element") != element.pk:
        state = round_.state = _new_state(round_, element)
        round_.save(update_fields=["state"])
    limit = _time_limit(round_.kind, element, state)
    data = {"done": False, "kind": round_.kind, "element": element.pk, "index": round_.position + 1, "count": round_.count,
            "score": round_.score, "max_points": MAX_POINTS,
            "seconds_left": None if limit is None else max(0, round(limit - _elapsed(state))),
            "seconds": limit}
    if round_.kind == "choice":
        data.update(prompt=element.quiz_question, options=state["options"])
    elif round_.kind == "image":
        data.update(prompt="Was ist auf dem Bild?", options=state["options"], image=element.image_file.url,
                    credit=f"{element.author} · {element.license}")
    elif round_.kind == "hint":
        data.update(prompt="Wer oder was ist gesucht?", options=state["options"], hints=state["hints"][:state["shown"]],
                    total_hints=len(state["hints"]), points_now=_hint_points(state))
    elif round_.kind == "list":
        data.update(prompt=element.solution, total=len(state["answers"]),
                    found=[state["answers"][i] for i in state["found"]])
    elif round_.kind == "sort":
        top, bottom = _sort_labels(element)
        values = _sort_values(element)
        data.update(prompt=element.solution, top_label=top, bottom_label=bottom,
                    items=[_sort_item(element, key, reveal=key == "r", values=values) for key in state["order"]])
    return data


def answer(round_, payload):
    """Check an answer to the current question. Locks the round; returns what the browser shows next."""
    with transaction.atomic():
        round_ = PlayRound.objects.select_for_update().get(pk=round_.pk)
        if round_.finished_at is not None:
            raise PlayError("Die Runde ist schon vorbei.")
        element = _element(round_)
        state = round_.state
        if element is None or state.get("element") != element.pk:
            raise PlayError("Die Frage hat sich geändert. Bitte neu laden.")
        if payload.get("element") not in (None, element.pk):
            raise PlayError("Die Frage hat sich geändert. Bitte neu laden.")
        handler = {"choice": _answer_choice, "image": _answer_choice, "list": _answer_list, "sort": _answer_sort,
                   "hint": _answer_hint}
        return handler[round_.kind](round_, element, state, payload)


def _late(round_, element, state):
    limit = _time_limit(round_.kind, element, state)
    return limit is not None and _elapsed(state) > limit + GRACE_SECONDS


def _finish_question(round_, element, state, points, prompt, solution, given, result):
    PlayAnswer.objects.create(round=round_, position=round_.position, element_id=element.pk, prompt=prompt[:200],
                              solution=solution[:200], answer=given, points=points, seconds=round(_elapsed(state), 1))
    round_.score += points
    round_.position += 1
    round_.state = {}
    if round_.position >= round_.count:
        round_.finished_at = timezone.now()
    round_.save(update_fields=["score", "position", "state", "finished_at"])
    return {**result, "points": points, "score": round_.score, "done": round_.finished_at is not None}


def _answer_choice(round_, element, state, payload):
    options = state["options"]
    choice = payload.get("choice")
    if choice is not None and (not isinstance(choice, int) or not 0 <= choice < len(options)):
        raise PlayError("Unbekannte Antwort.")
    late = _late(round_, element, state)
    correct = choice is not None and not late and options[choice] == element.solution
    prompt = element.quiz_question if round_.kind == "choice" else element.solution
    return _finish_question(
        round_, element, state, MAX_POINTS if correct else 0, prompt, element.solution,
        {"choice": None if choice is None else options[choice], "late": late},
        {"correct": correct, "late": late, "chosen": choice,
         "solution": options.index(element.solution) if element.solution in options else None,
         "solution_text": element.solution},
    )


def _hints(element):
    return [h for h in (getattr(element, f"hint{i}") for i in range(1, 11)) if h and h.strip()]


def _hint_points(state):
    """Full points with the first hint, one step less per further hint, at least 1."""
    total = len(state["hints"]) or 1
    return max(1, round(MAX_POINTS * (total - state["shown"] + 1) / total))


def _answer_hint(round_, element, state, payload):
    if payload.get("more"):
        if _late(round_, element, state):
            return {"late": True, "hints": state["hints"][:state["shown"]]}
        state["shown"] = min(state["shown"] + 1, len(state["hints"]))
        round_.state = state
        round_.save(update_fields=["state"])
        return {"hints": state["hints"][:state["shown"]], "points_now": _hint_points(state)}
    options = state["options"]
    choice = payload.get("choice")
    if choice is not None and (not isinstance(choice, int) or not 0 <= choice < len(options)):
        raise PlayError("Unbekannte Antwort.")
    late = _late(round_, element, state)
    correct = choice is not None and not late and options[choice] == element.solution
    shown = state["shown"]
    return _finish_question(
        round_, element, state, _hint_points(state) if correct else 0, element.solution, element.solution,
        {"choice": None if choice is None else options[choice], "late": late, "hints": shown},
        {"correct": correct, "late": late, "chosen": choice, "hints": state["hints"], "shown": shown,
         "solution": options.index(element.solution) if element.solution in options else None,
         "solution_text": element.solution},
    )


def _answer_list(round_, element, state, payload):
    answers, found = state["answers"], state["found"]
    if "guess" in payload:
        if _late(round_, element, state):
            return {"late": True, "found": [answers[i] for i in found]}
        index, already = match(str(payload["guess"])[:100], answers, found)
        if index is not None and not already:
            found.append(index)
            round_.state = state
            round_.save(update_fields=["state"])
        return {"match": None if index is None else answers[index], "already": already,
                "found": [answers[i] for i in found]}
    if not payload.get("finish"):
        raise PlayError("Unbekannte Antwort.")
    points = round(MAX_POINTS * len(found) / len(answers)) if answers else 0
    return _finish_question(
        round_, element, state, points, element.solution, f"{len(found)} von {len(answers)}",
        {"found": [answers[i] for i in found]},
        {"found": [answers[i] for i in found], "missed": [a for i, a in enumerate(answers) if i not in found],
         "total": len(answers)},
    )


def _sort_labels(element):
    more, less = "mehr", "weniger"
    if element.descending:
        return element.top_label or more, element.bottom_label or less
    return element.top_label or less, element.bottom_label or more


def format_value(value, unit=""):
    if float(value).is_integer():
        text = f"{int(value):,}".replace(",", ".")
    else:
        text = f"{value:,.2f}".rstrip("0").rstrip(".").replace(",", " ").replace(".", ",").replace(" ", ".")
    return f"{text} {unit}".strip()


def _sort_values(element):
    values = {"r": (element.reference_name, element.reference_value, element.reference_display)}
    for item in element.elements.all():
        values[str(item.pk)] = (item.name, item.value, item.display)
    return values


def _sort_item(element, key, reveal=False, values=None):
    name, value, display = (values or _sort_values(element))[key]
    item = {"key": key, "name": name, "reference": key == "r"}
    if reveal:
        item["value"] = display or format_value(value, element.unit)
    return item


def _answer_sort(round_, element, state, payload):
    order = payload.get("order")
    if not isinstance(order, list) or sorted(map(str, order)) != sorted(state["order"]):
        raise PlayError("Unbekannte Reihenfolge.")
    order = [str(key) for key in order]
    values = _sort_values(element)

    def before(a, b):  # may a stand above b?
        va, vb = values[a][1], values[b][1]
        return va >= vb if element.descending else va <= vb

    pairs = [(order[i], order[j]) for i in range(len(order)) for j in range(i + 1, len(order))]
    right = sum(1 for a, b in pairs if before(a, b))
    points = round(MAX_POINTS * right / len(pairs)) if pairs else MAX_POINTS
    solution = sorted(values, key=lambda k: values[k][1], reverse=element.descending)
    sorted_values = [values[k][1] for k in solution]
    return _finish_question(
        round_, element, state, points, element.solution, f"{right} von {len(pairs)} Paaren richtig",
        {"order": [values[k][0] for k in order]},
        {"solution": [_sort_item(element, k, reveal=True, values=values) for k in solution],
         "placed": [values[k][1] == sorted_values[i] for i, k in enumerate(order)],
         "pairs": len(pairs), "right": right},
    )


# --- Typing answers (Wer weiß mehr?) ------------------------------------------------------------------

ARTICLES = {"der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "the", "a", "an",
            "le", "la", "les", "l", "el", "il", "lo", "los", "las"}


def _normalize(text):
    text = unicodedata.normalize("NFKD", text.lower().replace("ß", "ss"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    words = re.sub(r"[^a-z0-9]+", " ", text).split()
    meaningful = [w for w in words if w not in ARTICLES]
    return " ".join(meaningful or words)


def _variants(answer):
    """The answer itself and, if it has a note in brackets, the answer without it."""
    variants = {_normalize(answer)}
    without = re.sub(r"\(.*?\)|\[.*?\]", " ", answer)
    if without.strip():
        variants.add(_normalize(without))
    return {v for v in variants if v} | {v.replace(" ", "") for v in variants if v}


def _distance(a, b, limit):
    """Levenshtein distance of ``a`` and ``b``, or ``limit + 1`` once it is larger than ``limit``."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        if min(current) > limit:
            return limit + 1
        previous = current
    return previous[-1]


def tolerance(text):
    """Typos forgiven: none in short words, one up to 7 letters, two beyond."""
    length = len(text.replace(" ", ""))
    return 0 if length <= 3 else 1 if length <= 7 else 2


def match(guess, answers, found=()):
    """``(index, already_found)`` of the answer ``guess`` means, or ``(None, False)``.

    Case, accents, punctuation, articles and notes in brackets do not matter; small typos are forgiven.
    An answer not found yet wins over one already found, the closest over the others.
    """
    normalized = _normalize(guess)
    if not normalized:
        return None, False
    best = None
    for index, answer in enumerate(answers):
        for variant in _variants(answer):
            for candidate in {normalized, normalized.replace(" ", "")}:
                limit = tolerance(variant)
                distance = _distance(candidate, variant, limit)
                if distance <= limit:
                    rank = (index in found, distance)
                    if best is None or rank < best[0]:
                        best = (rank, index)
    if best is None:
        return None, False
    return best[1], best[1] in found


# --- Statistics ---------------------------------------------------------------------------------------

def plays_of(category):
    return category.play_rounds.filter(finished_at__isnull=False, preview=False).count()


def best_of(category, user):
    """The person's best finished round of ``category`` in percent, or ``None``."""
    if not user.is_authenticated:
        return None
    rounds = category.play_rounds.filter(user=user, finished_at__isnull=False, max_score__gt=0, preview=False)
    return max((r.percent for r in rounds.only("score", "max_score")), default=None)


def most_played(since_days=30):
    """Quiz ids by finished rounds in the last ``since_days`` days, most played first."""
    since = timezone.now() - datetime.timedelta(days=since_days)
    return list(PlayRound.objects.filter(finished_at__gte=since, preview=False).values("category")
                .annotate(n=Count("id"), last=Max("finished_at")).order_by("-n", "-last")
                .values_list("category", flat=True))


# --- Bestenliste and Quiz des Tages -------------------------------------------------------------------

LEADERBOARD_SIZE = 10


def ranked_length(category, kind=None):
    """How many questions a round needs to count for the Bestenliste: the shortest offered length, or all
    questions if the quiz has fewer. Short rounds of 100 % would otherwise beat long ones."""
    from django.contrib.auth.models import AnonymousUser

    kind = kind or kind_of(category)
    if kind is None:
        return 0
    available = elements(category, AnonymousUser(), kind).count()
    return min(LENGTHS[kind][0], available) or 1


def _rank_key(round_):
    duration = (round_.finished_at - round_.started_at).total_seconds()
    return (-round_.score / round_.max_score, -round_.count, duration, round_.finished_at)


def leaderboard(category, limit=LEADERBOARD_SIZE):
    """The best round per person (signed in, at least ``ranked_length`` questions): list of dicts with
    ``place``, ``user``, ``name``, ``round``, ``percent``, ``seconds``; best first.

    Order: percent, then more questions, then faster, then earlier."""
    from quizliga.names import names_for

    minimum = ranked_length(category)
    best = {}
    for round_ in (category.play_rounds.filter(user__isnull=False, finished_at__isnull=False, max_score__gt=0,
                                               preview=False)
                   .select_related("user")):
        if round_.count < minimum:
            continue
        current = best.get(round_.user_id)
        if current is None or _rank_key(round_) < _rank_key(current):
            best[round_.user_id] = round_
    rounds = sorted(best.values(), key=_rank_key)
    names = names_for([r.user for r in rounds])
    entries = [{"place": place, "user": r.user, "name": names[r.user_id], "round": r, "percent": r.percent,
                "seconds": round((r.finished_at - r.started_at).total_seconds())}
               for place, r in enumerate(rounds, start=1)]
    return entries if limit is None else entries[:limit], entries


def standing(category, user, limit=LEADERBOARD_SIZE):
    """``(top, own)``: the top entries and the person's own entry if it is not among them."""
    top, everyone = leaderboard(category, limit)
    own = next((e for e in everyone if user.is_authenticated and e["user"].pk == user.pk), None)
    return top, (own if own and own["place"] > limit else None)


def quiz_of_the_day(day=None):
    """The same playable quiz for everyone all day, a different one the next day (by a hash of the date)."""
    import hashlib

    from django.contrib.auth.models import AnonymousUser

    from ..models import Category

    day = day or timezone.localdate()
    candidates = list(Category.objects.filter(private=False, game_type__available=True,
                                              game_type__in=playable_game_types()).order_by("pk"))
    if not candidates:
        return None
    start_at = int(hashlib.sha256(day.isoformat().encode()).hexdigest(), 16) % len(candidates)
    guest = AnonymousUser()
    for offset in range(len(candidates)):
        category = candidates[(start_at + offset) % len(candidates)]
        if playable(category, guest):
            return category
    return None
