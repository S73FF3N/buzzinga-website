from django.contrib import admin

from .models import QuizReview, RatingSnapshot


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
