"""Display names in the Quizliga.

Everyone can pick a name of their own (free, changeable at any time). It replaces the username on
all Quizliga pages; the username stays visible as a hint (tooltip, profile) and in the player search.
Names are unique (ignoring case) and must not equal someone else's username, so nobody can pass
themselves off as someone else.
"""

from django.contrib.auth import get_user_model
from django.db.models import Q

MIN_LENGTH, MAX_LENGTH = 2, 30


class DisplayNameError(ValueError):
    pass


def names_for(users):
    """``user id -> display name`` (the username where no name is set). Two queries at most."""
    from .models import QuizCosmetics

    users = [u for u in users if u is not None and u.pk]
    chosen = dict(QuizCosmetics.objects.filter(user__in=users).exclude(display_name="")
                  .values_list("user_id", "display_name"))
    return {u.pk: chosen.get(u.pk) or u.username for u in users}


def name_of(user):
    return names_for([user]).get(user.pk, getattr(user, "username", "?")) if user else "?"


def clean_name(name):
    return " ".join((name or "").split())


def set_display_name(user, name):
    """Set (or with an empty name remove) the display name. Raises DisplayNameError with a reason."""
    from .models import QuizCosmetics

    name = clean_name(name)
    if name and not MIN_LENGTH <= len(name) <= MAX_LENGTH:
        raise DisplayNameError(f"Der Name muss {MIN_LENGTH} bis {MAX_LENGTH} Zeichen lang sein.")
    if name and not any(ch.isalnum() for ch in name):
        raise DisplayNameError("Der Name braucht mindestens einen Buchstaben oder eine Ziffer.")
    if name:
        users = get_user_model().objects.exclude(pk=user.pk)
        taken = (users.filter(username__iexact=name).exists()
                 or QuizCosmetics.objects.exclude(user=user).filter(display_name__iexact=name).exists())
        if taken:
            raise DisplayNameError("Diesen Namen gibt es schon.")
    cosmetics, _ = QuizCosmetics.objects.get_or_create(user=user)
    cosmetics.display_name = name if name != user.username else ""
    cosmetics.save(update_fields=["display_name"])
    return cosmetics.display_name or user.username


def search(queryset, term):
    """Users whose username or display name contains ``term``."""
    return queryset.filter(Q(username__icontains=term) | Q(quiz_cosmetics__display_name__icontains=term))
