"""URLs of the Buzzinga areas Spielen, Erstellen and Offline (the Quizliga has its own app).

Each list is included with its own namespace in the project's urls.py:
``play`` under /buzzinga/spielen/, ``create`` under /buzzinga/erstellen/, ``offline`` under
/buzzinga/offline/. The editing views and the downloads stay under /buzzinga/spiele/ (``gameFiles``).
"""

from django.urls import path

from . import views

play = ([
    path('', views.catalog, name='catalog'),
    path('<int:pk>/', views.category_detail, name='quiz'),
], 'play')

create = ([
    path('', views.my_quizzes, name='my-quizzes'),
], 'create')

offline = ([
    path('', views.offline_home, name='home'),
    path('anleitung/', views.instructions_view, name='instructions'),
    path('loesungen/', views.solution_form_view, name='solutions'),
    path('loesungen/<int:game_type>/<int:category_element>/', views.solution, name='solution'),
], 'offline')
