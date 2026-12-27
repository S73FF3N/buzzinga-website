"""Bereich Erstellen: the editor of one quiz and the Redaktion's list of quizzes handed in."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .models import Category
from .services import editor, play
from .views import ELEMENT_KEYS


def _detail(key, element):
    if key == "question":
        return element.quiz_question
    if key == "image":
        return f"{element.author} · {element.license}"
    if key == "hint":
        return f"1. Hinweis: {element.hint1}"
    if key == "whoknowsmore":
        n = element.answers.count()
        return f"{n} Antwort{'en' if n != 1 else ''}"
    if key == "sort":
        n = element.elements.count() + 1
        return f"{n} Elemente, Referenz {element.reference_name}"
    return ""


def _rows(category, user):
    key = ELEMENT_KEYS.get(category.game_type_id)
    elements = editor.elements_of(category)
    if key is None or elements is None:
        return []
    rows = []
    for element in elements.select_related("created_by").order_by("created_on", "id"):
        rows.append({
            "element": element, "key": key, "detail": _detail(key, element),
            "image": element.image_file.url if key == "image" and element.image_file else None,
            "visible": not element.private_new,
            "mine": element.created_by_id == user.pk,
            "may_edit": editor.may_edit_element(element, user),
            "edit_url": reverse(f"gamefiles:{key}-edit", args=[element.pk]),
            "delete_url": reverse(f"gamefiles:{key}-delete", args=[element.pk]),
        })
    return rows


@login_required
def quiz_editor(request, pk):
    category = get_object_or_404(Category.objects.select_related("game_type", "created_by"), pk=pk)
    if not editor.may_review(category, request.user):
        raise Http404
    if request.method == "POST":
        return _action(request, category)
    rows = _rows(category, request.user)
    key = ELEMENT_KEYS.get(category.game_type_id)
    kind = play.playable(category, request.user, preview=True)
    return render(request, "quiz_editor.html", {
        "category": category, "rows": rows, "checks": editor.checks(category), "ready": editor.ready(category),
        "status": editor.status(category), "status_label": editor.STATUS_LABELS[editor.status(category)],
        "redaktion": editor.is_redaktion(request.user), "own": editor.may_edit_quiz(category, request.user),
        "pending": sum(1 for r in rows if not r["visible"]),
        "add_url": reverse(f"gamefiles:{key}-create") + f"?category={category.pk}" if key else None,
        "kind": kind,
    })


def _action(request, category):
    action = request.POST.get("action")
    user = request.user
    try:
        if action == "submit":
            editor.submit(category, user)
            messages.success(request, "Eingereicht. Die Redaktion sieht sich dein Quiz an.")
        elif action == "withdraw":
            editor.withdraw(category, user)
            messages.info(request, "Einreichung zurückgezogen.")
        elif action == "publish":
            count = editor.publish(category, user)
            messages.success(request, f"Veröffentlicht{f', mit {count} neuen Fragen' if count else ''}.")
        elif action == "unpublish":
            editor.unpublish(category, user)
            messages.info(request, "Das Quiz ist wieder ein Entwurf.")
        elif action in ("show", "hide"):
            model = play.MODELS.get(play.kind_of(category))
            element = get_object_or_404(model, pk=request.POST.get("element"), category=category) if model else None
            if element is None:
                raise Http404
            editor.set_visible(element, user, action == "show")
        else:
            raise PermissionDenied
    except editor.EditorError as error:
        messages.error(request, str(error))
    return redirect("create:editor", pk=category.pk)


@login_required
def review_list(request):
    if not editor.is_redaktion(request.user):
        raise Http404
    quizzes = [{"category": c, "status": editor.STATUS_LABELS[editor.status(c)], "pending": editor.pending(c).count()
                if editor.pending(c) is not None else 0, "ready": editor.ready(c)} for c in editor.review_queue()]
    return render(request, "review_list.html", {"quizzes": quizzes})
