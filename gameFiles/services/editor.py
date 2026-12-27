"""Bereich Erstellen: who may change a quiz, whether it is ready, and how it gets published.

Only the person who created a quiz changes it. Publishing stays with the Redaktion (permission ``gameFiles.can_change_private``): it publishes a quiz
and its questions directly. Everyone else hands a quiz in once the checks pass
(``Category.review_requested_at``); the Redaktion sees it in its list and publishes it. Questions added
to a published quiz, and published questions changed by someone outside the Redaktion, wait for the
Redaktion again.
"""

from django.db import transaction
from django.utils import timezone

from ..models import Category

MIN_QUESTIONS = {"images": 5, "sounds": 5, "questions": 5, "hints": 3, "whoknowsmoreelements": 1, "sorts": 1}
MIN_DESCRIPTION = 10
MIN_LIST_ANSWERS = 5
MIN_SORT_ELEMENTS = 3


def is_redaktion(user):
    return user.is_authenticated and (user.is_staff or user.has_perm("gameFiles.can_change_private"))


def may_edit_quiz(category, user):
    """Changing a quiz (settings, questions, deleting it) is for the person who created it, nobody else."""
    return user.is_authenticated and category.created_by_id == user.pk


def may_edit_element(element, user):
    """A question: the person who added it, or the author of its quiz."""
    return user.is_authenticated and (element.created_by_id == user.pk or may_edit_quiz(element.category, user))


def may_review(category, user):
    """Opening the editor, Probespiel and drafts: the author, and the Redaktion to check and publish."""
    return may_edit_quiz(category, user) or is_redaktion(user)


def elements_of(category):
    elements = category.get_related_objects()
    return elements if hasattr(elements, "filter") else None


def pending(category):
    """Questions not visible yet (waiting for the Redaktion, or hidden by it)."""
    elements = elements_of(category)
    return elements.filter(private_new=True) if elements is not None else None


def status(category):
    """``draft``, ``review`` (handed in), ``published`` or ``published_review`` (new questions handed in)."""
    if category.private:
        return "review" if category.review_requested_at else "draft"
    return "published_review" if category.review_requested_at else "published"


STATUS_LABELS = {"draft": "Entwurf", "review": "Zur Prüfung eingereicht", "published": "Veröffentlicht",
                 "published_review": "Neue Fragen in Prüfung"}


def checks(category):
    """What must be true before a quiz is published: list of ``{"ok": bool, "text": str}``."""
    related = Category.ELEMENTS.get(category.game_type_id)
    elements = elements_of(category)
    count = elements.count() if elements is not None else 0
    minimum = MIN_QUESTIONS.get(related, 5)
    one, many = ("Frage", "Fragen") if related not in ("whoknowsmoreelements", "sorts") else (
        ("Liste", "Listen") if related == "whoknowsmoreelements" else ("Runde", "Runden"))
    items = [
        {"ok": len((category.description_de or "").strip()) >= MIN_DESCRIPTION,
         "text": f"Beschreibung mit mindestens {MIN_DESCRIPTION} Zeichen"},
        {"ok": count >= minimum, "text": f"Mindestens {minimum} {one if minimum == 1 else many} (jetzt {count})"},
    ]
    if elements is None:
        return items
    if related == "images":
        missing = [e.solution for e in elements if not (e.author.strip() and e.license and e.image_file)]
        items.append({"ok": not missing, "text": "Jedes Bild mit Datei, Urheber und Lizenz"
                      + (f" (fehlt bei: {', '.join(missing[:5])})" if missing else "")})
    elif related == "questions":
        bad = [e.solution for e in elements
               if len({o.strip().lower() for o in (e.solution, e.option1, e.option2, e.option3)}) < 4]
        items.append({"ok": not bad, "text": "Vier verschiedene Antworten je Frage"
                      + (f" (doppelt bei: {', '.join(bad[:5])})" if bad else "")})
    elif related == "whoknowsmoreelements":
        short = [e.solution for e in elements if e.answers.count() < MIN_LIST_ANSWERS]
        items.append({"ok": not short, "text": f"Mindestens {MIN_LIST_ANSWERS} Antworten je Liste"
                      + (f" (zu wenige bei: {', '.join(short[:5])})" if short else "")})
    elif related == "sorts":
        short = [e.solution for e in elements if e.elements.count() < MIN_SORT_ELEMENTS - 1]
        items.append({"ok": not short, "text": f"Mindestens {MIN_SORT_ELEMENTS} Elemente je Runde (mit Referenz)"
                      + (f" (zu wenige bei: {', '.join(short[:5])})" if short else "")})
    return items


def ready(category):
    return all(item["ok"] for item in checks(category))


class EditorError(Exception):
    pass


def submit(category, user):
    """Hand the quiz (or its new questions) in to the Redaktion."""
    if not may_edit_quiz(category, user):
        raise EditorError("Das ist nicht dein Quiz.")
    if category.private and not ready(category):
        raise EditorError("Das Quiz ist noch nicht bereit: Sieh dir die Prüfliste an.")
    waiting = pending(category)
    if not category.private and not (waiting is not None and waiting.exists()):
        raise EditorError("Es gibt keine neuen Fragen zu prüfen.")
    category.review_requested_at = timezone.now()
    category.save(update_fields=["review_requested_at"])


def withdraw(category, user):
    """The author takes a hand-in back; the Redaktion turns it down."""
    if not may_review(category, user):
        raise EditorError("Das ist nicht dein Quiz.")
    category.review_requested_at = None
    category.save(update_fields=["review_requested_at"])


@transaction.atomic
def publish(category, user, questions=True):
    """The Redaktion publishes the quiz and, with ``questions``, all its questions that are not visible yet."""
    if not is_redaktion(user):
        raise EditorError("Veröffentlichen darf nur die Redaktion.")
    if category.private and not ready(category):
        raise EditorError("Das Quiz ist noch nicht bereit: Sieh dir die Prüfliste an.")
    category.private = False
    category.review_requested_at = None
    category.save(update_fields=["private", "review_requested_at"])
    count = 0
    if questions:
        waiting = pending(category)
        count = waiting.update(private_new=False) if waiting is not None else 0
    return count


def unpublish(category, user):
    if not is_redaktion(user):
        raise EditorError("Nur die Redaktion kann ein Quiz zurückziehen.")
    category.private = True
    category.save(update_fields=["private"])


def set_visible(element, user, visible):
    if not is_redaktion(user):
        raise EditorError("Fragen freigeben darf nur die Redaktion.")
    element.private_new = not visible
    element.save(update_fields=["private_new"])


def changed_by(element, user):
    """After someone outside the Redaktion changed a question: a published one waits for the Redaktion again."""
    if is_redaktion(user):
        return
    category = element.category
    if not element.private_new:
        type(element).objects.filter(pk=element.pk).update(private_new=True)
        element.private_new = True
    if not category.private and category.review_requested_at is None:
        category.review_requested_at = timezone.now()
        category.save(update_fields=["review_requested_at"])


def added_by(element, user):
    """A new question in a published quiz is handed in at once, so the Redaktion sees it."""
    if is_redaktion(user):
        return
    category = element.category
    if not category.private and category.review_requested_at is None:
        category.review_requested_at = timezone.now()
        category.save(update_fields=["review_requested_at"])


def review_queue():
    return (Category.objects.filter(review_requested_at__isnull=False).select_related("game_type", "created_by")
            .order_by("review_requested_at"))
