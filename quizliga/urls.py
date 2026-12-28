from django.urls import path

from buzzinga_website.start import moved
from gameFiles import quiz_views
from gameFiles import views as game_views

from . import live_views, views

app_name = "quizliga"

urlpatterns = [
    path("", views.overview, name="overview"),
    path("rangliste/", game_views.leaderboard_view, name="leaderboard"),
    # Ergebnisse: the results entered, confirmed and reviewed in the organisation
    path("ergebnisse/", views.results, name="results"),
    path("ergebnisse/neu/", quiz_views.quiz_result_create, name="result-create"),
    path("ergebnisse/<int:pk>/", quiz_views.quiz_result_detail, name="result"),
    path("ergebnisse/<int:pk>/bearbeiten/", quiz_views.quiz_result_edit, name="result-edit"),
    path("ergebnisse/<int:pk>/loeschen/", quiz_views.quiz_result_delete, name="result-delete"),
    path("ergebnisse/<int:pk>/bestaetigen/", quiz_views.quiz_result_confirm, name="result-confirm"),
    path("ergebnisse/<int:pk>/ablehnen/", quiz_views.quiz_result_reject, name="result-reject"),
    path("ergebnisse/<int:pk>/bewerten/", views.review_quiz, name="review"),
    path("quiz/<int:pk>/bewerten/", moved("quizliga:review")),
    # Former addresses of the Ergebnisse (named "Quizabende" until 2026-12).
    path("quizabende/", moved("quizliga:results")),
    path("quizabende/neu/", moved("quizliga:result-create")),
    path("quizabende/<int:pk>/", moved("quizliga:result")),
    path("quizabende/<int:pk>/bearbeiten/", moved("quizliga:result-edit")),
    path("quizabende/<int:pk>/loeschen/", moved("quizliga:result-delete")),
    path("quizabende/<int:pk>/bestaetigen/", moved("quizliga:result-confirm")),
    path("quizabende/<int:pk>/ablehnen/", moved("quizliga:result-reject")),
    path("quizabende/<int:pk>/bewerten/", moved("quizliga:review")),
    path("quizze/", moved("quizliga:results")),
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
    # Live-Quiz: the quizmaster runs a quiz on the website, a second screen shows the board
    path("live/neu/", live_views.live_new, name="live-new"),
    path("live/<uuid:token>/", live_views.live_master, name="live"),
    path("live/<uuid:token>/anzeige/", live_views.live_screen, name="live-screen"),
    path("live/<uuid:token>/stand/", live_views.live_state, name="live-state"),
    path("live/<uuid:token>/aktion/", live_views.live_action, name="live-action"),
    path("plan/neu/", views.plan_create, name="plan-create"),
    path("plan/<int:pk>/", views.plan_detail, name="plan"),
    path("einsaetze/", views.stakes_page, name="stakes"),
    path("teams/", views.teams, name="teams"),
    path("konto/", views.account, name="account"),
]
