"""Who may confirm, edit and delete a quiz result, and the status changes.

The quizmaster is the referee of a quiz, and so are the leads of its competition, the admins of its
organisation and the site admin:

- A result entered by a referee counts right away.
- A result entered by anyone else waits until a referee confirms it. If the
  quizmaster has no usable login, nobody could confirm it, so it counts right away as well.
- A referee can reject a waiting result with a reason. Whoever entered it can then
  correct it, which puts it back in the queue, or delete it.
- Confirmed results can only be changed or deleted by a referee.
"""

from django.utils import timezone

from ..models import QuizGameResult


def is_referee(user, result):
    """Quizmaster of this quiz, lead of its competition, admin of its organisation or site admin."""
    from organizations.joining import can_lead

    if not user.is_authenticated:
        return False
    if user.pk == result.quizmaster_id:
        return True
    return can_lead(user, result.competition) if result.competition_id else user.is_superuser


def quizmaster_can_log_in(result):
    quizmaster = result.quizmaster
    return quizmaster.is_active and quizmaster.has_usable_password()


def can_confirm(user, result):
    return result.status != QuizGameResult.CONFIRMED and is_referee(user, result)


def can_edit(user, result):
    if not user.is_authenticated:
        return False
    if is_referee(user, result):
        return True
    return user.pk == result.created_by_id and result.status != QuizGameResult.CONFIRMED


can_delete = can_edit


def set_confirmed(result, user):
    result.status = QuizGameResult.CONFIRMED
    result.confirmed_by = user
    result.confirmed_at = timezone.now()
    result.rejection_reason = ""


def apply_status_after_save(result, user):
    """Status for a result that ``user`` just entered or changed (not saved here)."""
    if is_referee(user, result) or not quizmaster_can_log_in(result):
        set_confirmed(result, user if is_referee(user, result) else None)
    else:
        result.status = QuizGameResult.PENDING
        result.confirmed_by = None
        result.confirmed_at = None
        result.rejection_reason = ""


def confirm(result, user):
    set_confirmed(result, user)
    result.save(update_fields=["status", "confirmed_by", "confirmed_at", "rejection_reason", "updated_at"])


def reject(result, user, reason):
    result.status = QuizGameResult.REJECTED
    result.confirmed_by = user
    result.confirmed_at = timezone.now()
    result.rejection_reason = reason.strip()[:200]
    result.save(update_fields=["status", "confirmed_by", "confirmed_at", "rejection_reason", "updated_at"])


def open_results_for(user, org):
    """Results of ``org`` that wait for ``user``: to confirm as referee, or their own unconfirmed ones."""
    from django.db.models import Q

    from organizations.joining import led_competitions
    from organizations.models import BUZZINGA

    if not user.is_authenticated or org is None:
        return QuizGameResult.objects.none()
    unconfirmed = QuizGameResult.objects.of_org(org).exclude(status=QuizGameResult.CONFIRMED)
    to_confirm = unconfirmed.filter(status=QuizGameResult.PENDING)
    to_confirm = to_confirm.filter(Q(quizmaster=user) | Q(competition__in=led_competitions(user, org, BUZZINGA)))
    own = unconfirmed.filter(created_by=user)
    return (to_confirm | own).distinct().with_teams().order_by("-quiz_date", "-created_at")
