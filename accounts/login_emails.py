"""Sign-in addresses: which email (e.g. a Google account) belongs to which account.

A *trusted* address is a confirmed allauth ``EmailAddress`` that belongs to exactly one account and
that no other account uses, neither as an address nor in its user email field. Signing in with
Google using a trusted address opens that account. Admins store addresses in the admin (user page,
"Anmelde-Adressen") or with ``manage.py login_emails --add USER EMAIL``.
"""

from collections import Counter

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction


def _norm(email):
    return (email or "").strip().lower()


def holders(email, exclude_user_id=None):
    """Ids of the accounts that use ``email`` anywhere (address table or user email field)."""
    from allauth.account.models import EmailAddress

    email = _norm(email)
    if not email:
        return set()
    ids = set(EmailAddress.objects.filter(email__iexact=email).values_list("user_id", flat=True))
    ids |= set(get_user_model().objects.filter(email__iexact=email).values_list("pk", flat=True))
    ids.discard(exclude_user_id)
    return ids


def trusted_owner(email):
    """Id of the one account ``email`` is a trusted sign-in address of, else ``None``."""
    from allauth.account.models import EmailAddress

    confirmed = set(EmailAddress.objects.filter(email__iexact=_norm(email), verified=True)
                    .values_list("user_id", flat=True))
    if len(confirmed) != 1:
        return None
    owner = confirmed.pop()
    return owner if not holders(email, exclude_user_id=owner) else None


def check_free(email, user):
    """Raise ``ValidationError`` if another account uses ``email``."""
    if holders(email, exclude_user_id=user.pk):
        raise ValidationError(f"Die Adresse {_norm(email)} gehört schon zu einem anderen Konto.")


@transaction.atomic
def add(user, email):
    """Store ``email`` as a confirmed sign-in address of ``user`` (idempotent)."""
    from allauth.account.models import EmailAddress

    email = _norm(email)
    if "@" not in email:
        raise ValidationError(f"„{email}“ ist keine E-Mail-Adresse.")
    check_free(email, user)
    address = EmailAddress.objects.filter(user=user, email__iexact=email).first()
    if address is None:
        has_primary = EmailAddress.objects.filter(user=user, primary=True).exists()
        address = EmailAddress.objects.create(user=user, email=email, verified=True, primary=not has_primary)
    elif not address.verified:
        address.verified = True
        address.save(update_fields=["verified"])
    if not user.email:
        user.email = email
        user.save(update_fields=["email"])
    return address


def report():
    """What to look at before switching on the Google sign-in."""
    from allauth.account.models import EmailAddress

    users = list(get_user_model().objects.filter(is_active=True).order_by("username"))
    counts = Counter(_norm(u.email) for u in users if u.email)
    confirmed = set(EmailAddress.objects.filter(verified=True).values_list("user_id", flat=True))
    return {
        "without_email": [u for u in users if not u.email],
        "duplicates": {email: [u for u in users if _norm(u.email) == email]
                       for email, n in counts.items() if n > 1},
        "without_sign_in_address": [u for u in users if u.pk not in confirmed],
    }


def sync_user_emails():
    """Store each account's user email as a confirmed sign-in address where that is unambiguous.
    Returns ``(added, skipped)`` lists of users."""
    added, skipped = [], []
    for user in get_user_model().objects.filter(is_active=True).exclude(email="").order_by("username"):
        try:
            before = trusted_owner(user.email)
            add(user, user.email)
            if before != user.pk:
                added.append(user)
        except ValidationError:
            skipped.append(user)
    return added, skipped
