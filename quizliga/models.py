"""Quizliga: rating and star reviews for the quizzes in ``gameFiles.QuizGameResult``.

``RatingSnapshot`` is derived data: :func:`quizliga.services.rating.recompute_ratings` rebuilds it
from the confirmed results whenever a result changes. ``QuizReview`` is source data.
"""

from django.conf import settings
from django.core.validators import MaxValueValidator
from django.db import models


class RatingSnapshot(models.Model):
    """A player's rating after one quiz (one row per player and rated quiz)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="quiz_ratings")
    result = models.ForeignKey("gameFiles.QuizGameResult", on_delete=models.CASCADE, related_name="rating_snapshots")
    team = models.ForeignKey("gameFiles.QuizTeam", on_delete=models.CASCADE, related_name="rating_snapshots")
    seq = models.PositiveIntegerField("Reihenfolge")
    played_on = models.DateField("Quiz-Datum")
    mu = models.FloatField()
    sigma = models.FloatField()
    rating_before = models.IntegerField("Rating vorher")
    rating = models.IntegerField("Rating")
    delta = models.IntegerField("Änderung")
    win_chance = models.FloatField("Siegchance des Teams vorher")
    margin_factor = models.FloatField("Faktor Punkteabstand")

    class Meta:
        ordering = ["seq", "id"]
        unique_together = ("user", "result")
        verbose_name = "Rating-Stand"
        verbose_name_plural = "Rating-Stände"

    def __str__(self):
        return f"{self.user} {self.rating} ({self.delta:+d})"


class QuizReview(models.Model):
    """0–5 stars from a player for a quiz. Only the average is public."""

    result = models.ForeignKey("gameFiles.QuizGameResult", on_delete=models.CASCADE, related_name="reviews")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="quiz_reviews")
    stars = models.PositiveSmallIntegerField("Sterne", validators=[MaxValueValidator(5)])
    comment = models.CharField("Kommentar", max_length=280, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("result", "user")
        verbose_name = "Quiz-Bewertung"
        verbose_name_plural = "Quiz-Bewertungen"

    def __str__(self):
        return f"{self.result}: {self.stars}★"
