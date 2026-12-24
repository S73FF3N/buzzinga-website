"""URLs for the test settings: urls.py without the apps from other repositories."""

from django.contrib import admin
from django.urls import include, path

from gameFiles import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.home, name="home"),
    path('datenschutz/', views.privacy, name="privacy"),
    # allauth (no namespace, its views reverse their own names) before our accounts URLs
    path('accounts/', include('allauth.urls')),
    path('accounts/', include(('accounts.urls', 'accounts'), namespace='accounts')),
    path('gameFiles/', include(('gameFiles.urls', 'gameFiles'), namespace='gamefiles')),
    path('quizliga/', include('quizliga.urls')),
    path('organisation/', include('organizations.urls')),
]
