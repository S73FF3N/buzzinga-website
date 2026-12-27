import json
from django.shortcuts import redirect, reverse
from django.urls import path
from django.contrib import admin, messages
from django.db import IntegrityError, transaction
from django.core.files.storage import default_storage
from django.utils.dateparse import parse_datetime
from django.contrib.auth import get_user_model
from django.utils.timezone import now
from django.contrib.auth.models import User
from .models import (
    PlayAnswer, PlayRound,
    GameType, Category, Sound, Image, Question, Hints,
    WhoKnowsMore, WhoKnowsMoreElement, Sort, SortElement, SORT_GAME_TYPE_ID, QuizGameResult, QuizTeam
)

# Base JSON Upload Mixin
class JsonUploadMixin:
    """Mixin to handle JSON file uploads and database insertion."""

    # GameType the category created for an upload is filed under; set by each concrete admin.
    game_type_id = None

    def get_urls(self):
        urls = super().get_urls()
        model_name = self.model._meta.model_name.lower()
        custom_urls = [
            path("upload-json/", self.admin_site.admin_view(self.upload_json), name=f"upload-json-{model_name}"),
            path("confirm-insert/", self.admin_site.admin_view(self.confirm_insert), name=f"confirm-insert-{model_name}"),
        ]
        return custom_urls + urls

    def changelist_view(self, request, extra_context=None):
        """Pass the upload and confirm URLs of *this* admin to the template."""
        extra_context = extra_context or {}
        model_name = self.model._meta.model_name.lower()
        extra_context["upload_url"] = reverse(f"admin:upload-json-{model_name}")
        extra_context["confirm_url"] = reverse(f"admin:confirm-insert-{model_name}")
        return super().changelist_view(request, extra_context=extra_context)

    def upload_json(self, request):
        """Handles JSON file upload and stores data in session."""
        if request.method == "POST" and request.FILES.get("json_file"):
            json_file = request.FILES["json_file"]
            file_name = json_file.name.rsplit(".", 1)[0]  # Extract file name without extension
            file_path = f"temp/{json_file.name}"

            path = default_storage.save(file_path, json_file)
            try:
                with default_storage.open(path, "rb") as file:
                    data = json.loads(file.read().decode("utf-8"))
                request.session["json_data"] = data
                request.session["json_file_name"] = file_name
                messages.success(request, "File uploaded successfully. Review the data below.")
            except (json.JSONDecodeError, UnicodeDecodeError):
                messages.error(request, "Invalid JSON file - expected UTF-8 encoded JSON.")
            
            return redirect("..")

        return redirect("..")

    def confirm_insert(self, request):
        """Processes and inserts uploaded JSON data into the database."""
        data = request.session.pop("json_data", [])
        file_name = request.session.pop("json_file_name", "uploaded_json")

        if not data:
            messages.error(request, "No data available to insert.")
            return redirect("..")

        User = get_user_model()
        default_user = User.objects.filter(pk=1).first()

        try:
            with transaction.atomic():
                # Create a category for the uploaded dataset
                new_category, _ = Category.objects.get_or_create(
                    name_de=file_name,
                    game_type=GameType.objects.get(pk=self.game_type_id),
                    defaults={"description_de": "Uploaded via JSON", "created_on": now(), "created_by": default_user}
                )
                self.process_data(data, new_category, default_user)
        except (KeyError, TypeError) as e:
            messages.error(request, f"The uploaded file does not match the expected format for "
                                    f"{self.model._meta.verbose_name_plural}: missing or invalid {e}.")
            return redirect("..")
        except IntegrityError:
            # Solutions are unique per category, so an already imported file lands here.
            messages.error(request, f"Nothing was inserted: the category \"{file_name}\" already "
                                    f"contains one of these solutions.")
            return redirect("..")

        messages.success(request, f"{self.model._meta.verbose_name_plural.capitalize()} data successfully inserted.")
        return redirect("..")

    def process_data(self, data, category, default_user):
        """Must be overridden in child classes to handle model-specific insertions."""
        raise NotImplementedError


# Registering simple models
for model in [GameType, Category, Sound, Image, Question]:
    @admin.register(model)
    class DefaultAdmin(admin.ModelAdmin):
        list_display = ['name_de'] if hasattr(model, 'name_de') else ['solution']


class QuizTeamInline(admin.TabularInline):
    model = QuizTeam
    extra = 0
    filter_horizontal = ['members']


@admin.register(QuizGameResult)
class QuizGameResultAdmin(admin.ModelAdmin):
    list_display = ['quiz_date', 'game_type', 'category_label', 'competition', 'quizmaster', 'status']
    list_filter = ['status', 'game_type', 'competition']
    search_fields = ['category', 'category_ref__name_de', 'quizmaster__username']
    raw_id_fields = ['category_ref', 'quizmaster', 'created_by', 'confirmed_by']
    readonly_fields = ['created_at', 'updated_at']
    inlines = [QuizTeamInline]
    actions = ['confirm_results']

    @admin.display(description="Kategorie")
    def category_label(self, obj):
        return obj.category_label

    @admin.action(description="Ergebnisse bestätigen")
    def confirm_results(self, request, queryset):
        from .services.quiz_results import confirm
        results = list(queryset.exclude(status=QuizGameResult.CONFIRMED))
        for result in results:
            confirm(result, request.user)
        self.message_user(request, f"{len(results)} Ergebnis(se) bestätigt.")

# HintAdmin with JSON upload
@admin.register(Hints)
class HintAdmin(JsonUploadMixin, admin.ModelAdmin):
    change_list_template = "admin/populate_db.html"
    list_display = ['solution']
    game_type_id = 3

    def process_data(self, data, category, default_user):
        """Inserts Hints data from JSON."""
        for entry in data:
            # Accepts both a plain list of hint objects and a Django fixture dump,
            # which wraps the same keys in a per-object "fields" dict.
            fields = entry.get("fields", entry)
            created_by = User.objects.filter(pk=fields.get("created_by", 1)).first() or default_user
            created_on = parse_datetime(fields["created_on"]) if "created_on" in fields else now()

            Hints.objects.create(
                category=category,
                private_new=fields.get("private_new", False),
                explicit=fields.get("explicit", False),
                solution=fields["solution"],
                difficulty=fields.get("difficulty", 5),
                created_on=created_on,
                created_by=created_by,
                **{f"hint{i}": fields.get(f"hint{i}", "") for i in range(1, 11)}
            )


# WhoKnowsMore Admin
class WhoKnowsMoreElementInline(admin.TabularInline):
    model = WhoKnowsMoreElement
    extra = 2


@admin.register(WhoKnowsMore)
class WhoKnowsMoreAdmin(JsonUploadMixin, admin.ModelAdmin):
    list_display = ['category', 'solution']
    inlines = [WhoKnowsMoreElementInline]
    change_list_template = "admin/whoknowsmore_changelist.html"
    game_type_id = 5

    def process_data(self, data, category, default_user):
        """Inserts WhoKnowsMore data from JSON."""
        for entry in data:
            wkm_instance = WhoKnowsMore.objects.create(
                category=category,
                difficulty=5,
                solution=entry["solution"],
                created_by=default_user
            )

            WhoKnowsMoreElement.objects.bulk_create([
                WhoKnowsMoreElement(category_element=wkm_instance, answer=ans["answer"], count_id=ans["count_id"])
                for ans in entry["answers"]
            ])


# Sort Admin
class SortElementInline(admin.TabularInline):
    model = SortElement
    extra = 2


@admin.register(Sort)
class SortAdmin(JsonUploadMixin, admin.ModelAdmin):
    list_display = ['category', 'solution']
    inlines = [SortElementInline]
    change_list_template = "admin/sort_changelist.html"
    game_type_id = SORT_GAME_TYPE_ID

    def process_data(self, data, category, default_user):
        """Inserts Sort rounds from a game file (`data/sort/*.json` of the Buzzinga game)."""
        for entry in data:
            reference = entry["reference"]
            sort_round = Sort.objects.create(
                category=category,
                difficulty=5,
                solution=entry["criterion"],
                top_label=entry.get("top_label", ""),
                bottom_label=entry.get("bottom_label", ""),
                unit=entry.get("unit", ""),
                descending=entry.get("descending", True),
                reference_name=reference["name"],
                reference_value=reference["value"],
                reference_display=reference.get("display", ""),
                created_by=default_user,
            )
            SortElement.objects.bulk_create([
                SortElement(category_element=sort_round, name=e["name"], value=e["value"], display=e.get("display", ""))
                for e in entry["elements"]
            ])


class PlayAnswerInline(admin.TabularInline):
    model = PlayAnswer
    extra = 0
    can_delete = False
    readonly_fields = ("position", "prompt", "solution", "answer", "points", "seconds")
    fields = readonly_fields


@admin.register(PlayRound)
class PlayRoundAdmin(admin.ModelAdmin):
    list_display = ("category", "user", "kind", "score", "max_score", "started_at", "finished_at")
    list_filter = ("kind",)
    search_fields = ("category__name_de", "user__username")
    raw_id_fields = ("category", "user")
    readonly_fields = ("token", "kind", "element_ids", "position", "state", "score", "max_score", "finished_at")
    inlines = [PlayAnswerInline]
