from django.apps import AppConfig


class AccountConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'accounts'

    def ready(self):
        from allauth.account.signals import user_signed_up
        from django.contrib.auth.signals import user_logged_in

        from .app_limit import apply_link

        user_signed_up.connect(apply_link, dispatch_uid="accounts_app_link_signup")
        user_logged_in.connect(apply_link, dispatch_uid="accounts_app_link_login")
