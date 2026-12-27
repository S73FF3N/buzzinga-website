"""URLs of the Buzzinga areas Spielen, Erstellen and Offline (the Quizliga has its own app).

Each list is included with its own namespace in the project's urls.py:
``play`` under /buzzinga/spielen/, ``create`` under /buzzinga/erstellen/, ``offline`` under
/buzzinga/offline/. The editing views and the downloads stay under /buzzinga/spiele/ (``gameFiles``).
"""

from django.urls import path

from . import editor_views, play_views, views

play = ([
    path('', views.catalog, name='catalog'),
    path('<int:pk>/', views.category_detail, name='quiz'),
    path('<int:pk>/start/', play_views.start, name='start'),
    path('runde/<uuid:token>/', play_views.round_page, name='round'),
    path('runde/<uuid:token>/frage/', play_views.question, name='question'),
    path('runde/<uuid:token>/antwort/', play_views.answer, name='answer'),
], 'play')

create = ([
    path('', views.my_quizzes, name='my-quizzes'),
    path('<int:pk>/', editor_views.quiz_editor, name='editor'),
    path('pruefen/', editor_views.review_list, name='review'),
], 'create')

offline = ([
    path('', views.offline_home, name='home'),
    path('anleitung/', views.instructions_view, name='instructions'),
    path('loesungen/', views.solution_form_view, name='solutions'),
    path('loesungen/<int:game_type>/<int:category_element>/', views.solution, name='solution'),
], 'offline')
