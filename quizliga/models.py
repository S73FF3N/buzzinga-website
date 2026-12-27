"""Quizliga: rating and star reviews for the quizzes in ``gameFiles.QuizGameResult``.

``RatingSnapshot`` is derived data: :func:`quizliga.services.rating.recompute_ratings` rebuilds it
from the confirmed results whenever a result changes. ``QuizReview`` is source data.
"""

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


class RatingSnapshot(models.Model):
    """A player's rating after one quiz (one row per player and rated quiz)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="quiz_ratings")
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE, related_name="+",
                                     verbose_name="Organisation")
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


class PlayerBadge(models.Model):
    """An unlocked badge (one row per player and badge; ``count`` for repeats). Derived data."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="quiz_badges")
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE, related_name="+",
                                     verbose_name="Organisation")
    key = models.CharField("Badge", max_length=40)
    result = models.ForeignKey("gameFiles.QuizGameResult", on_delete=models.CASCADE, null=True, blank=True,
                               related_name="+", help_text="Quiz, in dem das Badge zuerst verdient wurde.")
    unlocked_on = models.DateField("Freigeschaltet am")
    count = models.PositiveIntegerField("Anzahl", default=1)
    last_earned_on = models.DateField("Zuletzt verdient am")

    class Meta:
        ordering = ["unlocked_on", "id"]
        unique_together = ("user", "organization", "key")
        verbose_name = "Badge"
        verbose_name_plural = "Badges"

    def __str__(self):
        return f"{self.user}: {self.key}"


class XPEntry(models.Model):
    """XP (and badges) a player earned through one event. Derived data.

    Kinds: ``quiz`` (played), ``host`` (hosted), ``review`` (reviewed a quiz, or reviews on a
    hosted quiz), ``content`` (contributed elements or categories).
    """

    QUIZ, HOST, REVIEW, CONTENT, SEASON = "quiz", "host", "review", "content", "season"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="quiz_xp")
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE, related_name="+",
                                     verbose_name="Organisation")
    result = models.ForeignKey("gameFiles.QuizGameResult", on_delete=models.CASCADE, null=True, blank=True,
                               related_name="xp_entries")
    kind = models.CharField("Art", max_length=10)
    season = models.ForeignKey("QuizSeason", on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    seq = models.PositiveIntegerField("Reihenfolge")
    earned_on = models.DateField("Datum")
    xp = models.PositiveIntegerField("XP")
    breakdown = models.JSONField("Aufschlüsselung", default=list)
    badges = models.JSONField("Badges", default=list, help_text='[{"key": …, "count": …, "new": …}]')
    level_before = models.PositiveSmallIntegerField(default=1)
    level_after = models.PositiveSmallIntegerField(default=1)
    coins = models.PositiveIntegerField("Geistesblitze", default=0)
    coin_breakdown = models.JSONField("Aufschlüsselung Geistesblitze", default=list)

    class Meta:
        ordering = ["seq", "id"]
        verbose_name = "XP-Eintrag"
        verbose_name_plural = "XP-Einträge"

    def __str__(self):
        return f"{self.user} +{self.xp} XP"


class Crown(models.Model):
    """Who holds the crown of a game type (most wins, ties stay with the earlier holder). Derived data."""

    game_type = models.ForeignKey("gameFiles.GameType", on_delete=models.CASCADE, related_name="quiz_crowns")
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE, related_name="+",
                                     verbose_name="Organisation")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="quiz_crowns")
    wins = models.PositiveIntegerField("Siege")
    since = models.DateField("Seit")

    class Meta:
        unique_together = ("organization", "game_type")
        verbose_name = "Krone"
        verbose_name_plural = "Kronen"

    def __str__(self):
        return f"{self.game_type}: {self.user}"


class SparkTransaction(models.Model):
    """Geistesblitze that are *not* derived: purchases and corrections.

    The balance is the sum of the derived ``XPEntry.coins`` plus these bookings; they survive
    every recompute.
    """

    # WISH: category wishes were removed; their past bookings keep this kind.
    SHOP, MOTTO, CORRECTION, BET, BOUNTY, WISH = "shop", "motto", "correction", "bet", "bounty", "wish"
    KIND_CHOICES = [(SHOP, "Shop"), (MOTTO, "Profil-Spruch"), (CORRECTION, "Korrektur"), (BET, "Tipp"),
                    (BOUNTY, "Kopfgeld"), (WISH, "Themenwunsch")]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="spark_transactions")
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE, related_name="+",
                                     verbose_name="Organisation")
    amount = models.IntegerField("Geistesblitze", help_text="Negativ: ausgegeben, positiv: gutgeschrieben.")
    kind = models.CharField("Art", max_length=20, choices=KIND_CHOICES)
    item = models.CharField("Artikel", max_length=40, blank=True)
    reason = models.CharField("Grund", max_length=160)
    created_at = models.DateTimeField("Gebucht", auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name = "Geistesblitze-Buchung"
        verbose_name_plural = "Geistesblitze-Buchungen"

    def __str__(self):
        return f"{self.user} {self.amount:+d} ({self.reason})"


class QuizCosmetics(models.Model):
    """A player's quiz settings: display name, and from the shop frame, background, name colour, motto."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="quiz_cosmetics")
    frame = models.CharField("Rahmen", max_length=20, blank=True)
    background = models.CharField("Hintergrund", max_length=20, blank=True)
    name_color = models.CharField("Namensfarbe", max_length=20, blank=True)
    motto = models.CharField("Profil-Spruch", max_length=60, blank=True)
    display_name = models.CharField("Anzeigename", max_length=30, blank=True,
                                    help_text="Steht in der Quizliga statt des Benutzernamens.")

    class Meta:
        verbose_name = "Quiz-Shop-Auswahl"
        verbose_name_plural = "Quiz-Shop-Auswahl"

    def __str__(self):
        return f"{self.user}"


class QuizSeason(models.Model):
    """A period with its own ranking, in which everyone starts at 1000 again.

    A season belongs to an organisation and to one of its competitions (``competition``) or, without
    one, to all of them. Seasons of an organisation that could contain the same quiz must not overlap. The all-time rating, XP and badges run on.
    """

    name = models.CharField("Name", max_length=60)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE, related_name="+",
                                     verbose_name="Organisation",
                                     help_text="Der Wettbewerb muss zu dieser Organisation gehören.")
    competition = models.ForeignKey("organizations.Competition", on_delete=models.CASCADE, null=True, blank=True,
                                    related_name="quiz_seasons", verbose_name="Wettbewerb",
                                    help_text="Leer: gilt für alle Wettbewerbe der Organisation.")
    start = models.DateField("Erster Tag")
    end = models.DateField("Letzter Tag")
    min_quizzes = models.PositiveSmallIntegerField(
        "Quizze bis zur Wertung", default=5,
        help_text="Wer weniger gewertete Quizze in der Saison hat, wird nicht platziert.")
    closed = models.BooleanField(
        "Abgeschlossen", default=False, editable=False,
        help_text="Nach dem letzten Tag einmal neu berechnet (Preise, Titel).")

    class Meta:
        ordering = ["-start"]
        verbose_name = "Saison"
        verbose_name_plural = "Saisons"

    def __str__(self):
        return f"{self.name} ({self.competition})" if self.competition_id else self.name

    def clean(self):
        if self.start and self.end:
            if self.end < self.start:
                raise ValidationError("Der letzte Tag liegt vor dem ersten.")
            if (self.competition_id and self.organization_id
                    and self.competition.organization_id != self.organization_id):
                raise ValidationError("Der Wettbewerb gehört nicht zu dieser Organisation.")
            clash = QuizSeason.objects.filter(start__lte=self.end, end__gte=self.start,
                                              organization=self.organization_id).exclude(pk=self.pk)
            if self.competition_id:
                clash = clash.filter(Q(competition=self.competition_id) | Q(competition__isnull=True))
            if clash.exists():
                raise ValidationError(f"Überschneidet sich mit der Saison „{clash.first()}“.")

    @property
    def is_running(self):
        return self.start <= timezone.localdate() <= self.end

    @property
    def is_over(self):
        return self.end < timezone.localdate()

    @property
    def days_left(self):
        return (self.end - timezone.localdate()).days


class QuizPlan(models.Model):
    """Teams fixed with the team generator before a quiz. Players can tip on them, and the result
    entered with exactly these teams is linked (``result``): that settles the tips and, for fair
    teams, brings everyone a bonus."""

    OPEN, PLAYED, CANCELLED, EXPIRED = "open", "played", "cancelled", "expired"
    STATUS_CHOICES = [(OPEN, "Offen"), (PLAYED, "Gespielt"), (CANCELLED, "Abgesagt"), (EXPIRED, "Abgelaufen")]

    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE, related_name="+",
                                     verbose_name="Organisation")
    fair = models.BooleanField("Faire Teams", default=False)
    teams = models.JSONField("Teams", default=list, help_text='[{"name": …, "members": [user ids], "chance": 0..1}]')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=OPEN)
    result = models.OneToOneField("gameFiles.QuizGameResult", on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="plan")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Quiz-Plan"
        verbose_name_plural = "Quiz-Pläne"

    def __str__(self):
        return f"Plan {self.pk} ({self.created_at:%d.%m.%Y})"

    def member_sets(self):
        return [frozenset(team["members"]) for team in self.teams]


class QuizBet(models.Model):
    OPEN, WON, LOST, REFUNDED = "open", "won", "lost", "refunded"
    STATUS_CHOICES = [(OPEN, "Offen"), (WON, "Gewonnen"), (LOST, "Verloren"), (REFUNDED, "Erstattet")]

    plan = models.ForeignKey(QuizPlan, on_delete=models.CASCADE, related_name="bets")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="quiz_bets")
    team = models.PositiveSmallIntegerField("Team (Index im Plan)")
    stake = models.PositiveIntegerField("Einsatz")
    chance = models.FloatField("Siegchance beim Tipp")
    payout = models.PositiveIntegerField("Auszahlung", default=0)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=OPEN)
    created_at = models.DateTimeField(auto_now_add=True)
    settled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("plan", "user")
        verbose_name = "Tipp"
        verbose_name_plural = "Tipps"


class QuizBounty(models.Model):
    OPEN, CLAIMED, EXPIRED = "open", "claimed", "expired"
    STATUS_CHOICES = [(OPEN, "Offen"), (CLAIMED, "Kassiert"), (EXPIRED, "Abgelaufen")]

    placed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    target = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="quiz_bounties")
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE, related_name="+",
                                     verbose_name="Organisation")
    amount = models.PositiveIntegerField("Kopfgeld")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=OPEN)
    created_at = models.DateTimeField(auto_now_add=True)
    settled_at = models.DateTimeField(null=True, blank=True)
    result = models.ForeignKey("gameFiles.QuizGameResult", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="+")
    winners = models.JSONField("Kassiert von (User-IDs)", default=list, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Kopfgeld"
        verbose_name_plural = "Kopfgelder"



class LiveGame(models.Model):
    """A quiz played live at a Quizabend: the quizmaster runs it on the website and enters what the teams
    say in the room (``quizliga/services/live.py`` holds the rules). A second page shows the board
    without solutions, e.g. on a projector.

    When the game is over, the result is entered as a :class:`gameFiles.QuizGameResult` with these teams.
    """

    RUNNING, FINISHED, ABORTED = "running", "finished", "aborted"
    STATUS_CHOICES = [(RUNNING, "Läuft"), (FINISHED, "Beendet"), (ABORTED, "Abgebrochen")]

    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    organization = models.ForeignKey("organizations.Organization", on_delete=models.CASCADE, related_name="+",
                                     verbose_name="Organisation")
    competition = models.ForeignKey("organizations.Competition", on_delete=models.CASCADE, related_name="+",
                                    verbose_name="Wettbewerb")
    quizmaster = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+",
                                   verbose_name="Quizmaster")
    category = models.ForeignKey("gameFiles.Category", on_delete=models.CASCADE, related_name="live_games",
                                 verbose_name="Quiz")
    plan = models.ForeignKey("QuizPlan", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                             verbose_name="Festgelegte Teams")
    teams = models.JSONField("Teams", default=list, help_text='[{"name": …, "members": [user ids]}]')
    target_score = models.PositiveSmallIntegerField("Punkte zum Sieg", default=10)
    element_ids = models.JSONField("Runden", default=list)
    position = models.PositiveSmallIntegerField("Gespielte Runden", default=0)
    scores = models.JSONField("Punkte", default=list)
    state = models.JSONField("Stand", default=dict)
    version = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=RUNNING, db_index=True)
    result = models.OneToOneField("gameFiles.QuizGameResult", on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="live_game")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Live-Quiz"
        verbose_name_plural = "Live-Quizze"

    def __str__(self):
        return f"Live: {self.category} ({self.created_at:%d.%m.%Y})"

    @property
    def rounds(self):
        return len(self.element_ids)

    @property
    def running(self):
        return self.status == self.RUNNING
