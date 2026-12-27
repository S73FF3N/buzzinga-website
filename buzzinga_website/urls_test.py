"""URLs for the test settings: urls.py without the apps from other repositories."""

from django.contrib import admin
from django.urls import include, path

from gameFiles import area_urls, views

from accounts.app_limit import open_link

from . import start
from .new_organization import new_organization

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', start.start, name="start"),
    path('s/<str:code>/', open_link, name="app-link"),
    path('buzzinga/', views.home, name="home"),
    path('datenschutz/', views.privacy, name="privacy"),
    # allauth (no namespace, its views reverse their own names) before our accounts URLs
    path('accounts/', include('allauth.urls')),
    path('accounts/', include(('accounts.urls', 'accounts'), namespace='accounts')),
    # The four areas of Buzzinga (docs/UX_UMBAU_PLAN.md): Spielen, Quizliga, Erstellen, Offline.
    path('buzzinga/spielen/', include(area_urls.play)),
    path('buzzinga/quizliga/', include('quizliga.urls')),
    path('buzzinga/erstellen/', include(area_urls.create)),
    path('buzzinga/offline/', include(area_urls.offline)),
    # Editing, downloads and the API for the Windows game (whose addresses stay as they are).
    path('buzzinga/spiele/', include(('gameFiles.urls', 'gameFiles'), namespace='gamefiles')),
    # Old addresses (bookmarks, links in mails, the installer): permanent redirects.
    path('gameFiles/', start.legacy_redirect('/buzzinga/spiele/')),
    path('gameFiles/<path:rest>', start.legacy_redirect('/buzzinga/spiele/')),
    path('quizliga/', start.legacy_redirect('/buzzinga/quizliga/')),
    path('quizliga/<path:rest>', start.legacy_redirect('/buzzinga/quizliga/')),
    path('organisation/neu/', new_organization, name="organization-new"),
    path('organisation/', include('organizations.urls')),
]
