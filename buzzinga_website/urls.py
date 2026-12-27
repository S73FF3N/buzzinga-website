from django.urls import path, include
from django.contrib import admin
from django.conf import settings
from django.conf.urls.static import static
from django.contrib.staticfiles.urls import staticfiles_urlpatterns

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
    # Apps from their own repositories, cloned next to this project and put on sys.path by
    # settings.py (see EXTERNAL_APP_DIRS there).
    path('mealplanner/', include('mealplanner.urls')),
    # invoice-scanner: plain include() keeps the app's own 'invoices' namespace.
    path('invoices/', include('invoices.web_urls')),
    path('invoices/api/', include('invoices.urls')),
    path('kicker/', include('kicker.urls')),
]

urlpatterns += staticfiles_urlpatterns()
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
urlpatterns += static('uploads', document_root=settings.UPLOAD_ROOT)
