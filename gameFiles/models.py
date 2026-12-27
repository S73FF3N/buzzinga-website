from django.db import models
from django.core.files.storage import FileSystemStorage
from django.conf import settings
from django.dispatch import receiver
from django.contrib.auth.models import User

import os
from datetime import date
import unicodedata
from pathlib import Path
import logging
logger = logging.getLogger(__name__)

def upload_storage():
    # Passed to the file fields as a callable so migrations record a reference to this
    # function instead of the machine-specific UPLOAD_ROOT path.
    return FileSystemStorage(location=settings.UPLOAD_ROOT, base_url='/uploads')

import random
import uuid

DIFFICULTY = [(i + 1, i + 1) for i in range(10)]

LICENSE = (
    ('CC0', 'Creative Commons Zero Public Domain'),
    ('CC BY', 'Creative Commons Attribution'),
    ('CC BY-SA', 'Creative Commons Attribution-ShareAlike')
)

SORT_GAME_TYPE_ID = 6

GAME_TYPE_FOLDER_MAP = {
    2: "sounds",
    1: "images",
}


class GameType(models.Model):
    name_de = models.CharField(max_length=50, verbose_name="Name")
    description = models.TextField(verbose_name="Beschreibung", blank=True, null=True)
    logo = models.CharField(max_length=20, blank=True)
    available = models.BooleanField(default=True)

    def amount_categories(self):
        categories = Category.objects.filter(game_type=self, private=False)
        return categories.count()

    def __str__(self):
        return self.name_de


class CategoryManager(models.Manager):
    def public_for_game_type(self, game_type):
        return self.filter(game_type=game_type, private=False)
    

class Category(models.Model):
    objects = CategoryManager()
    
    name_de = models.CharField(max_length=50, verbose_name="Name")
    game_type = models.ForeignKey(GameType, default=1, on_delete=models.CASCADE, verbose_name="Spielart", related_name="categories")
    description_de = models.TextField(verbose_name="Beschreibung")
    private = models.BooleanField(default=True, verbose_name="Privat")
    logo = models.CharField(max_length=20, blank=True)

    created_on = models.DateTimeField(auto_now_add=True, db_index=True)
    created_by = models.ForeignKey('auth.User', default=1, on_delete=models.SET_DEFAULT)
    review_requested_at = models.DateTimeField(null=True, blank=True, db_index=True,
                                               verbose_name="Zur Prüfung eingereicht am",
                                               help_text="Gesetzt, solange das Quiz oder neue Fragen auf die Redaktion warten.")

    # Spielart (id) → related name of its elements
    ELEMENTS = {1: "images", 2: "sounds", 3: "hints", 4: "questions", 5: "whoknowsmoreelements",
                SORT_GAME_TYPE_ID: "sorts"}

    def get_related_objects(self):
        related_name = self.ELEMENTS.get(self.game_type_id)
        if related_name:
            return getattr(self, related_name).all()
        return []

    def amount_files(self):
        related_objects = self.get_related_objects()
        return related_objects.filter(private_new=False).count() if related_objects else 0

    def examples(self):
        related_objects = self.get_related_objects().filter(private_new=False)
        category_element_id_list = list(related_objects.values_list('id', flat=True))
        random_category_element_id_list = random.sample(category_element_id_list, min(len(category_element_id_list), 5))
        return related_objects.filter(id__in=random_category_element_id_list)

    def latest_elements(self):
        related_objects = self.get_related_objects()
        if related_objects:
            latest_create_date = related_objects.order_by('-created_on').first().created_on.date()
            amount_elements = related_objects.filter(created_on__date=latest_create_date).count()
        else:
            latest_create_date = date(1900, 1, 1)
            amount_elements = 0
        return {'category_name': self.name_de, 'amount_elements': amount_elements, 'latest_create_date': latest_create_date}

    def __str__(self):
        return self.name_de

    class Meta:
        permissions = [
            ("can_change_private", "Can change private status of categories and elements"),
            ("can_view_public_elements", "Can view public elements in profile table"),
            ("can_view_noxt_menu", "Can view the Noxt menu"),
        ]


class CategoryElement(models.Model):
    category = models.ForeignKey(Category, on_delete=models.CASCADE, verbose_name="Kategorie")
    private_new = models.BooleanField(default=True, verbose_name="Privat")
    explicit = models.BooleanField(default=False, verbose_name="Explizit")
    solution = models.CharField(max_length=80, verbose_name="Lösung")
    difficulty = models.PositiveIntegerField(choices=DIFFICULTY, verbose_name="Schwierigkeit")

    created_on = models.DateTimeField(auto_now_add=True, db_index=True)
    created_by = models.ForeignKey('auth.User', default=1, on_delete=models.SET_DEFAULT)

    class Meta:
        abstract = True
        unique_together = ('solution', 'category')

    def __str__(self):
        return self.solution

    def clean_filename(name):
        return unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("utf-8").replace(" ", "_")

    def get_upload_path(instance, filename):
        ext = filename.split('.')[-1]
        filename_solution = f"{CategoryElement.clean_filename(instance.solution)}.{ext}"
        return f"{instance.category.game_type.name_de}/{instance.category.name_de}/{filename_solution}"


def get_upload_path(instance, filename): 
    """Generate the upload path dynamically based on the game type and category name."""
    
    # Ensure category exists
    if not instance.category:
        return os.path.join("uncategorized", filename)

    # Get game type folder, defaulting to 'other' if not mapped
    game_type = GAME_TYPE_FOLDER_MAP.get(instance.category.game_type.id, "other")

    # Format category name safely
    category_name = instance.category.name_de.replace(" ", "_")

    return os.path.join(game_type, category_name, filename)


class Image(CategoryElement):
    category = models.ForeignKey(
        Category, on_delete=models.CASCADE, related_name="images"
    )
    image_file = models.ImageField(upload_to=get_upload_path, storage=upload_storage, verbose_name="Bilddatei")
    author = models.CharField(max_length=50, verbose_name="Urheber")
    license = models.CharField(choices=LICENSE, max_length=100, verbose_name="Lizenz")
    file_changed = models.BooleanField(default=False, verbose_name="Datei bearbeitet?")


class Sound(CategoryElement):
    category = models.ForeignKey(
        Category, on_delete=models.CASCADE, related_name="sounds"
    )
    sound_file = models.FileField(upload_to=get_upload_path, storage=upload_storage, verbose_name="Sounddatei")


class Question(CategoryElement):
    category = models.ForeignKey(
        Category, on_delete=models.CASCADE, related_name="questions"
    )
    quiz_question = models.CharField(max_length=150, verbose_name="Frage")
    option1 = models.CharField(max_length=80, verbose_name="Option 1")
    option2 = models.CharField(max_length=80, verbose_name="Option 2")
    option3 = models.CharField(max_length=80, verbose_name="Option 3")


class Hints(CategoryElement):
    category = models.ForeignKey(
        Category, on_delete=models.CASCADE, related_name="hints"
    )
    hint1 = models.CharField(max_length=80, verbose_name="Hinweis 1")
    hint2 = models.CharField(max_length=80, verbose_name="Hinweis 2")
    hint3 = models.CharField(max_length=80, verbose_name="Hinweis 3")
    hint4 = models.CharField(max_length=80, verbose_name="Hinweis 4")
    hint5 = models.CharField(max_length=80, verbose_name="Hinweis 5")
    hint6 = models.CharField(max_length=80, verbose_name="Hinweis 6")
    hint7 = models.CharField(max_length=80, verbose_name="Hinweis 7")
    hint8 = models.CharField(max_length=80, verbose_name="Hinweis 8")
    hint9 = models.CharField(max_length=80, verbose_name="Hinweis 9")
    hint10 = models.CharField(max_length=80, verbose_name="Hinweis 10")


class WhoKnowsMore(CategoryElement):
    category = models.ForeignKey(
        Category, on_delete=models.CASCADE, related_name="whoknowsmoreelements"
    )

    def show_solution(self):
        return self.answers.all().order_by('answer')


class WhoKnowsMoreElement(models.Model):
    category_element = models.ForeignKey(WhoKnowsMore, related_name="answers", on_delete=models.CASCADE)
    answer = models.CharField(max_length=80, verbose_name="Antwort")
    count_id = models.IntegerField(blank=True, null=True)



class Sort(CategoryElement):
    """One round of the "Sortieren" game: elements are sorted by `value` around a fixed reference.

    The reference element is stored on the round itself because every round has exactly one;
    the elements players insert are `SortElement` rows.
    """
    category = models.ForeignKey(
        Category, on_delete=models.CASCADE, related_name="sorts"
    )
    top_label = models.CharField(max_length=50, blank=True, verbose_name="Beschriftung oben",
                                 help_text="z. B. \"mehr Einwohner\" – leer: \"mehr\" bzw. \"weniger\"")
    bottom_label = models.CharField(max_length=50, blank=True, verbose_name="Beschriftung unten",
                                    help_text="z. B. \"weniger Einwohner\" – leer: \"weniger\" bzw. \"mehr\"")
    unit = models.CharField(max_length=20, blank=True, verbose_name="Einheit")
    descending = models.BooleanField(default=True, verbose_name="Größter Wert oben")
    reference_name = models.CharField(max_length=80, verbose_name="Referenzelement")
    reference_value = models.FloatField(verbose_name="Wert")
    reference_display = models.CharField(max_length=80, blank=True, verbose_name="Anzeigetext",
                                         help_text="Ersetzt den Wert bei der Auflösung, z. B. \"etwa 670.000\"")

    def to_game_json(self):
        """Return the round in the format the Buzzinga game reads from `data/sort/*.json`."""
        round_data = {"id": self.id, "criterion": self.solution}
        for key in ("top_label", "bottom_label", "unit"):
            if value := getattr(self, key):
                round_data[key] = value
        if not self.descending:
            round_data["descending"] = False
        round_data["reference"] = _sort_entry(self.reference_name, self.reference_value, self.reference_display)
        round_data["elements"] = [_sort_entry(e.name, e.value, e.display) for e in self.elements.all()]
        return round_data


class SortElement(models.Model):
    category_element = models.ForeignKey(Sort, related_name="elements", on_delete=models.CASCADE)
    name = models.CharField(max_length=80, verbose_name="Element")
    value = models.FloatField(verbose_name="Wert")
    display = models.CharField(max_length=80, blank=True, verbose_name="Anzeigetext")

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.name


def _sort_entry(name, value, display):
    # Whole numbers are written without a trailing ".0" so the JSON reads like hand-written data.
    entry = {"name": name, "value": int(value) if float(value).is_integer() else value}
    if display:
        entry["display"] = display
    return entry


def _delete_file(path):
    Path(path).unlink(missing_ok=True)


@receiver(models.signals.post_delete, sender=Image)
@receiver(models.signals.post_delete, sender=Sound)
def delete_file(sender, instance, *args, **kwargs):
    file_path = getattr(instance, "image_file", None) or getattr(instance, "sound_file", None)
    if file_path and hasattr(file_path, "path"):
        _delete_file(file_path.path)



def quiz_competitions(org, include_archived=False):
    """The organisation's Buzzinga competitions (formerly quiz groups)."""
    from organizations.access import competitions
    from organizations.models import BUZZINGA

    return competitions(org, BUZZINGA, include_archived).order_by('name')


class QuizGameResultQuerySet(models.QuerySet):
    def confirmed(self):
        return self.filter(status=QuizGameResult.CONFIRMED)

    def of_org(self, org):
        """Results of the organisation's competitions (none for ``None``)."""
        if org is None:
            return self.none()
        return self.filter(competition__organization=org)

    def with_teams(self):
        return self.select_related("game_type", "category_ref", "competition", "quizmaster").prefetch_related(
            "teams__members"
        )


class QuizGameResult(models.Model):
    """One played quiz. The teams with their members and points are :class:`QuizTeam` rows.

    Only confirmed results count for the leaderboard. A result entered by the quizmaster (or staff)
    is confirmed right away, anything else waits for the quizmaster (see ``services/quiz_results.py``).
    """
    PENDING, CONFIRMED, REJECTED = "pending", "confirmed", "rejected"
    STATUS_CHOICES = [(PENDING, "Wartet auf Bestätigung"), (CONFIRMED, "Bestätigt"), (REJECTED, "Abgelehnt")]

    objects = QuizGameResultQuerySet.as_manager()

    game_type = models.ForeignKey(GameType, on_delete=models.CASCADE, verbose_name="Spielart")
    category_ref = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="quiz_results", verbose_name="Kategorie")
    category = models.CharField(max_length=100, blank=True, verbose_name="Kategorie (Freitext)",
                                help_text="Nur nötig, wenn die Kategorie nicht auf der Website steht.")

    quiz_date = models.DateField(verbose_name="Quiz-Datum")
    competition = models.ForeignKey('organizations.Competition', on_delete=models.PROTECT,
                                    related_name='quiz_results', verbose_name="Wettbewerb")
    quizmaster = models.ForeignKey(User, on_delete=models.CASCADE, related_name='quizmaster_games', verbose_name="Quizmaster")

    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=PENDING, db_index=True,
                              verbose_name="Status")
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                   verbose_name="Eingetragen von")
    confirmed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                                     verbose_name="Bestätigt/abgelehnt von")
    confirmed_at = models.DateTimeField(null=True, blank=True, verbose_name="Bestätigt/abgelehnt am")
    rejection_reason = models.CharField(max_length=200, blank=True, verbose_name="Ablehnungsgrund")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Quiz-Ergebnis"
        verbose_name_plural = "Quiz-Ergebnisse"

    def __str__(self):
        return f"{self.game_type.name_de} - {self.category_label} on {self.quiz_date}"

    @property
    def category_label(self):
        return self.category_ref.name_de if self.category_ref_id else self.category

    @property
    def is_confirmed(self):
        return self.status == self.CONFIRMED

    def team_list(self):
        """Teams in slot order (uses the prefetch cache when there is one)."""
        return sorted(self.teams.all(), key=lambda team: team.slot)

    def players(self):
        return {user for team in self.teams.all() for user in team.members.all()}

    @property
    def organization_id(self):
        """The organisation the result counts in (that of its competition), or ``None``."""
        return self.competition.organization_id if self.competition_id else None


class QuizTeam(models.Model):
    result = models.ForeignKey(QuizGameResult, on_delete=models.CASCADE, related_name="teams")
    slot = models.PositiveSmallIntegerField(verbose_name="Nr.")
    name = models.CharField(max_length=50, blank=True, verbose_name="Teamname")
    points = models.IntegerField(verbose_name="Punkte")
    members = models.ManyToManyField(User, related_name="quiz_teams", verbose_name="Spieler")

    class Meta:
        ordering = ["slot"]
        unique_together = ("result", "slot")
        verbose_name = "Team"
        verbose_name_plural = "Teams"

    def __str__(self):
        return self.label

    @property
    def label(self):
        return self.name or f"Team {self.slot}"


class PlayRound(models.Model):
    """One round of a quiz played online, alone (Bereich Spielen).

    The server keeps the state: which questions in which order (``element_ids``), where the player is
    (``position``) and what the current question showed (``state``: options, start time, found answers).
    The browser never gets a solution before it has answered. Guests own their rounds through their
    session; signing in afterwards attaches the round to the account.
    """
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="play_rounds",
                                 verbose_name="Quiz")
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, related_name="play_rounds",
                             verbose_name="Spieler")
    kind = models.CharField(max_length=10, verbose_name="Art")
    length = models.PositiveSmallIntegerField(default=0, verbose_name="Gewählte Länge (0 = alle)")
    element_ids = models.JSONField(default=list)
    position = models.PositiveSmallIntegerField(default=0)
    state = models.JSONField(default=dict, blank=True)
    preview = models.BooleanField(default=False, verbose_name="Probespiel",
                                  help_text="Vom Autor oder der Redaktion, mit unveröffentlichten Fragen; zählt nicht.")
    score = models.PositiveIntegerField(default=0, verbose_name="Punkte")
    max_score = models.PositiveIntegerField(default=0, verbose_name="Höchstpunktzahl")
    started_at = models.DateTimeField(auto_now_add=True, db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True, db_index=True)

    class Meta:
        ordering = ["-started_at"]
        verbose_name = "Online-Runde"
        verbose_name_plural = "Online-Runden"

    def __str__(self):
        return f"{self.category} ({self.started_at:%d.%m.%Y %H:%M})"

    @property
    def count(self):
        return len(self.element_ids)

    @property
    def finished(self):
        return self.finished_at is not None

    @property
    def percent(self):
        return round(100 * self.score / self.max_score) if self.max_score else 0


class PlayAnswer(models.Model):
    """The answer to one question of a ``PlayRound``, with what was asked and the right solution."""
    round = models.ForeignKey(PlayRound, on_delete=models.CASCADE, related_name="answers")
    position = models.PositiveSmallIntegerField()
    element_id = models.PositiveIntegerField()
    prompt = models.CharField(max_length=200, blank=True)
    solution = models.CharField(max_length=200, blank=True)
    answer = models.JSONField(default=dict, blank=True)
    points = models.PositiveSmallIntegerField(default=0)
    seconds = models.FloatField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["round", "position"]
        unique_together = ("round", "position")
