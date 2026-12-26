"""Confirming the email address of a new account (sign-up with username and password).

Whoever signs up gets a code by mail and is only signed in after entering it. Accounts from before
this rule (made by the admin, or through an invitation when nothing was checked) are not asked:
only an account that has never been signed in to and has no confirmed address is *unconfirmed*.
"""

from allauth.account.stages import EmailVerificationStage
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction


def is_unconfirmed(user):
    """True for a sign-up that was never completed. Accounts made in the admin have no address
    entry, or a confirmed one."""
    from allauth.account.models import EmailAddress

    if user.last_login is not None:
        return False
    confirmed = list(EmailAddress.objects.filter(user=user).values_list("verified", flat=True))
    return bool(confirmed) and not any(confirmed)


@transaction.atomic
def hand_over(user, emails):
    """Give an unconfirmed account to the proven owner of its address: whoever typed the address into
    the sign-up form may be someone else, so their password stops working."""
    from allauth.account.models import EmailAddress

    user.set_unusable_password()
    user.save(update_fields=["password"])
    for address in EmailAddress.objects.filter(user=user):
        if address.email.lower() in {email.lower() for email in emails}:
            address.verified = True
            address.save(update_fields=["verified"])


class ConfirmNewAccountsStage(EmailVerificationStage):
    """allauth's step between password and session, but only for sign-ups."""

    def handle(self):
        if not self.login.signup and not is_unconfirmed(self.login.user):
            return None, True
        return super().handle()


class UnconfirmedAccountsGate:
    """Authentication backend, first in the list: refuses unconfirmed accounts at sign-in forms other
    than allauth's (the Kickerliga has its own), which know nothing about the code. allauth's form
    marks the request (``AccountAdapter.authenticate``) and asks for the code afterwards.

    Deliberately without ``get_user``: it never signs anyone in."""

    def authenticate(self, request, username=None, password=None, **credentials):
        if username is None or getattr(request, "asks_for_confirmation", False):
            return None
        User = get_user_model()
        user = User._default_manager.filter(**{User.USERNAME_FIELD: username}).first()
        if user is not None and is_unconfirmed(user):
            raise PermissionDenied
        return None
