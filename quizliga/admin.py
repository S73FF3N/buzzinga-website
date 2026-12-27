from django.contrib import admin

from .models import (LiveGame, Crown, PlayerBadge, QuizBet, QuizBounty, QuizCosmetics, QuizPlan, QuizReview,
                     QuizSeason, RatingSnapshot, SparkTransaction, XPEntry)


@admin.register(QuizReview)
class QuizReviewAdmin(admin.ModelAdmin):
    list_display = ["result", "user", "stars", "updated_at"]
    list_filter = ["stars"]
    raw_id_fields = ["result", "user"]


@admin.register(RatingSnapshot)
class RatingSnapshotAdmin(admin.ModelAdmin):
    """Derived data: read only. Change the quiz results instead."""
    list_display = ["played_on", "user", "rating", "delta", "result", "organization"]
    list_filter = ["organization", "played_on"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class DerivedAdmin(admin.ModelAdmin):
    """Derived data: read only. Change quiz results or reviews instead (or run quizliga_recompute)."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(PlayerBadge)
class PlayerBadgeAdmin(DerivedAdmin):
    list_display = ["user", "key", "count", "unlocked_on", "last_earned_on", "organization"]
    list_filter = ["organization", "key"]
    search_fields = ["user__username", "key"]


@admin.register(XPEntry)
class XPEntryAdmin(DerivedAdmin):
    list_display = ["earned_on", "user", "kind", "xp", "level_after", "result", "organization"]
    list_filter = ["organization", "kind"]
    search_fields = ["user__username"]


@admin.register(Crown)
class CrownAdmin(DerivedAdmin):
    list_display = ["game_type", "user", "wins", "since", "organization"]
    list_filter = ["organization"]


@admin.register(SparkTransaction)
class SparkTransactionAdmin(admin.ModelAdmin):
    """Purchases and corrections. Staff can add a correction (kind "Korrektur")."""
    list_display = ["created_at", "user", "amount", "kind", "reason", "organization"]
    list_filter = ["organization", "kind"]
    search_fields = ["user__username", "reason", "item"]
    raw_id_fields = ["user"]


@admin.register(QuizCosmetics)
class QuizCosmeticsAdmin(admin.ModelAdmin):
    list_display = ["user", "frame", "background", "name_color", "motto"]
    search_fields = ["user__username"]
    raw_id_fields = ["user"]


@admin.register(QuizSeason)
class QuizSeasonAdmin(admin.ModelAdmin):
    list_display = ["name", "competition", "start", "end", "min_quizzes", "closed", "organization"]
    list_filter = ["organization", "competition"]

    def save_model(self, request, obj, form, change):
        obj.closed = False  # a changed season is evaluated again after its end
        super().save_model(request, obj, form, change)


class QuizBetInline(admin.TabularInline):
    model = QuizBet
    extra = 0
    raw_id_fields = ["user"]


@admin.register(QuizPlan)
class QuizPlanAdmin(admin.ModelAdmin):
    """Use the plan page to cancel a plan (refunds the tips); here only for looking up."""
    list_display = ["created_at", "created_by", "fair", "status", "result", "organization"]
    list_filter = ["organization", "status", "fair"]
    raw_id_fields = ["created_by", "result"]
    inlines = [QuizBetInline]


@admin.register(QuizBounty)
class QuizBountyAdmin(admin.ModelAdmin):
    list_display = ["created_at", "target", "amount", "placed_by", "status", "organization"]
    list_filter = ["organization", "status"]
    raw_id_fields = ["placed_by", "target", "result"]



@admin.register(LiveGame)
class LiveGameAdmin(admin.ModelAdmin):
    list_display = ("category", "organization", "quizmaster", "status", "position", "created_at")
    list_filter = ("status", "organization")
    raw_id_fields = ("quizmaster", "category", "plan", "result", "competition")
    readonly_fields = ("token", "created_at", "updated_at", "finished_at")
