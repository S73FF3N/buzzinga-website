"""Sign-in with django-allauth: password or a linked Google account.

The server's settings.py is not in the repository, so the configuration lives here and is
applied from there (and from the test settings) with::

    from .auth_settings import configure as configure_auth
    configure_auth(globals())

(imported under its own name: other apps, e.g. the invoice scanner, bring a ``configure`` too).
``configure`` puts the allauth apps at the end of ``INSTALLED_APPS`` (so this project's templates
for the sign-in pages win over allauth's own), adds the middleware and backends that are missing
and sets the allauth options. Client ID and secret come from the environment (``GOOGLE_CLIENT_ID``,
``GOOGLE_CLIENT_SECRET``); without them the Google button is simply not shown.

Rules (docs/GOOGLE_LOGIN_PLAN.md):
- Anyone may create an account, by signing in with Google or with any email address, a username and
  a password. The address is confirmed by a code sent by mail before the first sign-in
  (accounts/confirmation.py), so the server must be able to send mail. Older accounts are not asked.
- A Google address that is stored as a confirmed sign-in address of an existing account
  (admin, or ``manage.py login_emails --add``) signs in to that account, never into a new one.
- An address that only appears unconfirmed at an account is refused with a hint instead of
  creating a second account (and allauth never gets to wipe that account's password).
"""

import os

AUTH_APPS = [
    "django.contrib.sites",
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
]
AUTH_MIDDLEWARE = "allauth.account.middleware.AccountMiddleware"
LIMIT_MIDDLEWARE = "accounts.app_limit.AppLimitMiddleware"  # people with only one app
AUTH_GATE = "accounts.confirmation.UnconfirmedAccountsGate"
AUTH_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]


def google_apps(environ=os.environ):
    client_id, secret = environ.get("GOOGLE_CLIENT_ID", ""), environ.get("GOOGLE_CLIENT_SECRET", "")
    return [{"client_id": client_id, "secret": secret, "key": ""}] if client_id and secret else []


def configure(settings, environ=os.environ):
    """Apply the sign-in configuration to a settings module's ``globals()``."""
    # Templates are looked up in app order: allauth's own templates must come after ours
    # (accounts/templates/account/login.html, allauth/layouts/base.html …).
    apps = [app for app in settings.get("INSTALLED_APPS", []) if app not in AUTH_APPS]
    settings["INSTALLED_APPS"] = apps + AUTH_APPS
    middleware = list(settings.get("MIDDLEWARE", []))
    middleware += [m for m in (LIMIT_MIDDLEWARE, AUTH_MIDDLEWARE) if m not in middleware]
    settings["MIDDLEWARE"] = middleware
    backends = list(settings.get("AUTHENTICATION_BACKENDS", []))
    backends += [b for b in AUTH_BACKENDS if b not in backends]
    settings["AUTHENTICATION_BACKENDS"] = [AUTH_GATE] + [b for b in backends if b != AUTH_GATE]
    settings.setdefault("SITE_ID", 1)

    settings.update(
        LOGIN_URL="account_login",
        LOGIN_REDIRECT_URL="start",  # the app selection at "/"
        ACCOUNT_LOGOUT_REDIRECT_URL="start",
        ACCOUNT_LOGIN_METHODS={"username", "email"},
        ACCOUNT_SIGNUP_FIELDS=["email*", "username*", "password1*", "password2*"],
        ACCOUNT_EMAIL_VERIFICATION="mandatory",  # for sign-ups only, see accounts/confirmation.py
        ACCOUNT_EMAIL_VERIFICATION_BY_CODE_ENABLED=True,
        ACCOUNT_EMAIL_VERIFICATION_SUPPORTS_RESEND=True,
        ACCOUNT_EMAIL_VERIFICATION_SUPPORTS_CHANGE=True,  # mistyped address
        ACCOUNT_SIGNUP_FORM_HONEYPOT_FIELD="homepage_url",  # hidden; only bots fill it in
        ACCOUNT_RATE_LIMITS={"signup": "5/m/ip,30/h/ip"},
        ACCOUNT_UNIQUE_EMAIL=True,
        ACCOUNT_ADAPTER="accounts.adapters.AccountAdapter",
        ACCOUNT_DEFAULT_HTTP_PROTOCOL="https",
        SOCIALACCOUNT_ADAPTER="accounts.adapters.SocialAccountAdapter",
        SOCIALACCOUNT_AUTO_SIGNUP=True,
        SOCIALACCOUNT_EMAIL_AUTHENTICATION=True,
        SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT=True,
        SOCIALACCOUNT_LOGIN_ON_GET=False,
        SOCIALACCOUNT_PROVIDERS={
            "google": {
                "APPS": google_apps(environ),
                "SCOPE": ["profile", "email"],
                "AUTH_PARAMS": {"access_type": "online", "prompt": "select_account"},
                "EMAIL_AUTHENTICATION": True,
            }
        },
        # PythonAnywhere ends HTTPS at its proxy; this keeps the Google callback on https.
        SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"),
    )
