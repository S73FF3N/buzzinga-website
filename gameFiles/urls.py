from django.urls import path
from . import views
from accounts import views as account_views
from buzzinga_website.start import moved

urlpatterns = [
    path('api/quiz-results/', views.quiz_results_api, name='quiz_results_api'),

    # Old addresses of pages that moved into the areas Spielen, Quizliga and Offline (308).
    path('', moved('play:catalog')),
    path('categories/<int:game_type>/', moved('play:catalog', query={'spielart': 'game_type'})),
    path('<int:game_type>/<int:id>/', moved('play:quiz', drop=('game_type',), pk='id')),
    path('solution-form/', moved('offline:solutions')),
    path('solution/<int:game_type>/<int:category_element>/', moved('offline:solution')),
    path('instructions/', moved('offline:instructions')),
    path('leaderboard/', moved('quizliga:leaderboard')),
    path('quiz/new/', moved('quizliga:result-create')),
    path('quiz/<int:pk>/', moved('quizliga:result')),
    path('quiz/<int:pk>/edit/', moved('quizliga:result-edit')),
    path('quiz/<int:pk>/delete/', moved('quizliga:result-delete')),
    path('quiz/<int:pk>/confirm/', moved('quizliga:result-confirm')),
    path('quiz/<int:pk>/reject/', moved('quizliga:result-reject')),

    # Category Views
    path('category-create', views.CategoryCreateView.as_view(), name='category-create'),
    path('category-edit/<int:pk>', views.CategoryEditView.as_view(), name='category-edit'),
    path('category-delete/<int:pk>', views.CategoryDeleteView.as_view(), name='category-delete'),

    # Autocomplete Views
    path('category-autocomplete', views.CategoryAutocomplete.as_view(), name='category-autocomplete'),
    path('category-element-autocomplete/', views.CategoryElementAutocomplete.as_view(), name='category-element-autocomplete'),
    path('user-autocomplete', views.UserAutocomplete.as_view(), name='user-autocomplete'),

    # AJAX Calls
    path('ajax/get_profile_table/<str:per_page>/', account_views.get_profile_table, name='get_profile_table'),
    path('ajax/set_profile_filter/<str:per_page>/', account_views.set_profile_filter, name='set_profile_filter'),
]

# Dynamic CRUD operations for multiple models
models = ["sound", "image", "question", "hint", "whoknowsmore", "sort"]

for model in models:
    urlpatterns.extend([
        path(f'{model}-create', getattr(views, f"{model.capitalize()}CreateView").as_view(), name=f'{model}-create'),
        path(f'{model}-edit/<int:pk>', getattr(views, f"{model.capitalize()}EditView").as_view(), name=f'{model}-edit'),
        path(f'{model}-delete/<int:pk>', getattr(views, f"{model.capitalize()}DeleteView").as_view(), name=f'{model}-delete'),
        path(f'{model}-download/<int:category_id>', getattr(views, f"{model.capitalize()}DownloadView").as_view(), name=f'{model}-download'),
    ])
