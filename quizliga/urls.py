from django.urls import path

from . import views

app_name = "quizliga"

urlpatterns = [
    path("quiz/<int:pk>/bewerten/", views.review_quiz, name="review"),
    path("rating/", views.rating_help, name="rating-help"),
    path("ich/", views.my_profile, name="me"),
    path("ich/avatar/", views.avatar_edit, name="avatar-edit"),
    path("ich/name/", views.set_name, name="name"),
    path("ich/avatar/vorschau/", views.avatar_preview, name="avatar-preview"),
    path("spieler/<int:pk>/", views.profile, name="profile"),
    path("badges/", views.badge_list, name="badges"),
    path("shop/", views.shop_view, name="shop"),
    path("saisons/", views.season_list, name="seasons"),
    path("saisons/verwalten/", views.season_admin, name="season-admin"),
    path("saisons/verwalten/neu/", views.season_edit, name="season-new"),
    path("saisons/verwalten/<int:pk>/", views.season_edit, name="season-edit"),
    path("plan/neu/", views.plan_create, name="plan-create"),
    path("plan/<int:pk>/", views.plan_detail, name="plan"),
    path("einsaetze/", views.stakes_page, name="stakes"),
    path("quizze/", views.results, name="results"),
    path("teams/", views.teams, name="teams"),
    path("konto/", views.account, name="account"),
]
