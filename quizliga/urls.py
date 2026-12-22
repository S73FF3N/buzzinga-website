from django.urls import path

from . import views

app_name = "quizliga"

urlpatterns = [
    path("quiz/<int:pk>/bewerten/", views.review_quiz, name="review"),
    path("rating/", views.rating_help, name="rating-help"),
]
