from allauth.account import views as allauth_views
from django.urls import path
from django.contrib.auth import views as auth_views
from django.views.generic import RedirectView

from . import views


urlpatterns = [
    # Signing in and out is done by allauth (same paths, included first in urls.py); the old names
    # stay so that existing links and templates keep working.
    path('login/', allauth_views.login, name='login'),
    path('logout/', allauth_views.logout, name='logout'),
    path('password_reset/', RedirectView.as_view(pattern_name='account_reset_password', query_string=True),
         name='password_reset'),
    # Links from password-reset mails sent before the switch to allauth:
    path('password_reset/done/', auth_views.PasswordResetDoneView.as_view(), name='password_reset_done'),
    path('reset/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(), name='password_reset_confirm'),
    path('reset/done/', auth_views.PasswordResetCompleteView.as_view(), name='password_reset_complete'),
    path('profile/<str:per_page>/', views.profile_view, name='profile'),
    path('name/', views.set_display_name, name='display-name'),
    path('download/<str:active_table>/<str:element_string>/', views.DownloadView.as_view(), name='download'),
    path('download/<str:active_table>/all/', views.DownloadView.as_view(), name='download_all'),
]