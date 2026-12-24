from django.urls import path, include
from django.contrib import admin
from django.conf import settings
from django.conf.urls.static import static
from django.contrib.staticfiles.urls import staticfiles_urlpatterns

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
