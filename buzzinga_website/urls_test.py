"""URLs for the test settings: urls.py without the apps from other repositories."""

from django.contrib import admin
from django.urls import include, path

from gameFiles import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.home, name="home"),
    path('accounts/', include(('accounts.urls', 'accounts'), namespace='accounts')),
    path('gameFiles/', include(('gameFiles.urls', 'gameFiles'), namespace='gamefiles')),
    path('quizliga/', include('quizliga.urls')),
]
