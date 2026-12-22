from django.urls import path

from . import views

app_name = "quizliga"

urlpatterns = [
    path("quiz/<int:pk>/bewerten/", views.review_quiz, name="review"),
    path("rating/", views.rating_help, name="rating-help"),
    path("ich/", views.my_profile, name="me"),
    path("spieler/<int:pk>/", views.profile, name="profile"),
    path("badges/", views.badge_list, name="badges"),
]
