"""Recompute the ratings when a quiz result, its teams or its players change."""

from django.db.models.signals import m2m_changed, post_delete, post_save
from django.dispatch import receiver

from gameFiles.models import QuizGameResult, QuizTeam

from .services.rating import schedule_recompute


@receiver(post_save, sender=QuizGameResult)
@receiver(post_delete, sender=QuizGameResult)
@receiver(post_save, sender=QuizTeam)
@receiver(post_delete, sender=QuizTeam)
def result_changed(sender, **kwargs):
    schedule_recompute()


@receiver(m2m_changed, sender=QuizTeam.members.through)
def members_changed(sender, action, **kwargs):
    if action in ("post_add", "post_remove", "post_clear"):
        schedule_recompute()
