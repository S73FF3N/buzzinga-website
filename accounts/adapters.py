"""allauth rules for this site (see buzzinga_website/auth_settings.py)."""

from allauth.account.adapter import DefaultAccountAdapter
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.contrib import messages
from django.shortcuts import redirect

from . import confirmation, login_emails

EMAIL_STAGE = "allauth.account.stages.EmailVerificationStage"

TAKEN = ("Zu dieser Google-Adresse gibt es schon ein Konto, sie ist dort aber noch nicht als "
         "Anmelde-Adresse hinterlegt. Melde dich mit Benutzername und Passwort an und verknüpfe "
         "Google unter „Meine Inhalte“ → „Anmeldung“, oder bitte den Admin, die Adresse zu hinterlegen.")
OTHER_ACCOUNT = "Dieses Google-Konto ist als Anmelde-Adresse eines anderen Kontos hinterlegt."


class AccountAdapter(DefaultAccountAdapter):
    """Anyone may sign up with any address; the address is confirmed by a code (``confirmation``)."""

    def get_login_stages(self):
        return ["accounts.confirmation.ConfirmNewAccountsStage" if stage == EMAIL_STAGE else stage
                for stage in super().get_login_stages()]

    def authenticate(self, request, **credentials):
        request.asks_for_confirmation = True  # see confirmation.UnconfirmedAccountsGate
        return super().authenticate(request, **credentials)


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    def is_open_for_signup(self, request, sociallogin):
        return True

    def pre_social_login(self, request, sociallogin):
        """allauth has looked up the account (by linked Google account, else by email). Only let a
        match by email through if the address is a trusted sign-in address of exactly that account;
        otherwise allauth would sign in and wipe the account's password, or a second account would
        be created for the same person."""
        emails = [e.email for e in sociallogin.email_addresses if e.verified]
        owners = {login_emails.trusted_owner(email) for email in emails} - {None}
        if sociallogin.state.get("process") == "connect":
            user = request.user
            if owners and user.pk not in owners:
                self._refuse(request, OTHER_ACCOUNT, "socialaccount_connections")
            return
        if sociallogin.account.pk or not sociallogin.user.pk:
            return  # Google account already linked, or a new account
        if confirmation.is_unconfirmed(sociallogin.user):
            # Someone signed up with this address but never confirmed it. Google proves whose it is.
            confirmation.hand_over(sociallogin.user, emails)
            return
        if sociallogin.user.pk not in owners:
            self._refuse(request, TAKEN, "account_login")

    def _refuse(self, request, text, to):
        messages.error(request, text)
        raise ImmediateHttpResponse(redirect(to))

    def populate_user(self, request, sociallogin, data):
        user = super().populate_user(request, sociallogin, data)
        if user.email:
            user.email = user.email.lower()
        return user
