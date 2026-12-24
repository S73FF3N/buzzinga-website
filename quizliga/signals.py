"""Recompute ratings, XP and badges when a quiz result, its teams, its players, a review, a season or the
organisation of a quiz group change.

Contributed elements and categories are not watched (bulk uploads would recompute for every row);
their badges catch up with the next recompute or ``manage.py quizliga_recompute``.
"""

from django.db.models.signals import m2m_changed, post_delete, post_save
from django.dispatch import receiver

from gameFiles.models import QuizGameResult, QuizGroupOrganization, QuizTeam

from .models import QuizReview, QuizSeason
from .services.recompute import schedule_recompute


@receiver(post_save, sender=QuizGameResult)
@receiver(post_delete, sender=QuizGameResult)
@receiver(post_save, sender=QuizTeam)
@receiver(post_delete, sender=QuizTeam)
@receiver(post_save, sender=QuizReview)
@receiver(post_delete, sender=QuizReview)
@receiver(post_save, sender=QuizSeason)
@receiver(post_delete, sender=QuizSeason)
@receiver(post_save, sender=QuizGroupOrganization)
@receiver(post_delete, sender=QuizGroupOrganization)
def source_changed(sender, **kwargs):
    schedule_recompute()


@receiver(m2m_changed, sender=QuizTeam.members.through)
def members_changed(sender, action, **kwargs):
    if action in ("post_add", "post_remove", "post_clear"):
        schedule_recompute()
