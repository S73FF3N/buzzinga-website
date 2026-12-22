from django.contrib import admin

from .models import Crown, PlayerBadge, QuizReview, RatingSnapshot, XPEntry


@admin.register(QuizReview)
class QuizReviewAdmin(admin.ModelAdmin):
    list_display = ["result", "user", "stars", "updated_at"]
    list_filter = ["stars"]
    raw_id_fields = ["result", "user"]


@admin.register(RatingSnapshot)
class RatingSnapshotAdmin(admin.ModelAdmin):
    """Derived data: read only. Change the quiz results instead."""
    list_display = ["played_on", "user", "rating", "delta", "result"]
    list_filter = ["played_on"]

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
    list_display = ["user", "key", "count", "unlocked_on", "last_earned_on"]
    list_filter = ["key"]
    search_fields = ["user__username", "key"]


@admin.register(XPEntry)
class XPEntryAdmin(DerivedAdmin):
    list_display = ["earned_on", "user", "kind", "xp", "level_after", "result"]
    list_filter = ["kind"]
    search_fields = ["user__username"]


@admin.register(Crown)
class CrownAdmin(DerivedAdmin):
    list_display = ["game_type", "user", "wins", "since"]
