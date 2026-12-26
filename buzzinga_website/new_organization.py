"""Anyone signed in may found an organisation and becomes its admin (/organisation/neu/).

The organisations themselves (members, invitations, competitions …) come from noxt-orgs; who may
create one is this website's rule. Further admins are still appointed by the site admin.

Apps are switched on by the site admin only: afterwards in the admin, or beforehand by giving the founder
a link for one app (``accounts.app_limit``); their organisations then have exactly that app.
"""

from django import forms
from django.apps import apps
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.utils.text import slugify

from accounts.app_limit import limit_of
from organizations.audit import log, name as name_of
from organizations.current import switch_org
from organizations.models import APP_CHOICES, KICKER, AuditEntry, Membership, Organization, OrgApp

CREATED = "organization.created"
UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"})


def available_apps():
    return [(key, label) for key, label in APP_CHOICES if key != KICKER or apps.is_installed("kicker")]


def limit():
    """How many organisations one person may found (settings: ``ORGANIZATIONS_PER_PERSON``)."""
    return getattr(settings, "ORGANIZATIONS_PER_PERSON", 5)


def may_create(user):
    """The site admin always; others up to the limit. Deleted organisations no longer count."""
    return user.is_superuser or AuditEntry.objects.filter(actor=user, action=CREATED).count() < limit()


def free_slug(name):
    base = slugify(name.translate(UMLAUTS))[:70] or "organisation"
    slug, n = base, 1
    while Organization.objects.filter(slug=slug).exists():
        n += 1
        slug = f"{base}-{n}"
    return slug


class NewOrganizationForm(forms.Form):
    name = forms.CharField(label="Name", min_length=2, max_length=80,
                           widget=forms.TextInput(attrs={"class": "form-control", "autofocus": True}))
    # only for the site admin
    apps = forms.MultipleChoiceField(label="Apps", widget=forms.CheckboxSelectMultiple, required=False)

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        if not user.is_superuser:
            del self.fields["apps"]
            return
        self.fields["apps"].choices = available_apps()
        self.fields["apps"].initial = [key for key, _ in available_apps()]

    def app_keys(self):
        if self.user.is_superuser:
            return self.cleaned_data["apps"]
        only = limit_of(self.user)
        return [only] if only else []

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        if Organization.objects.filter(name__iexact=name).exists():
            raise forms.ValidationError("Eine Organisation mit diesem Namen gibt es schon.")
        return name


@transaction.atomic
def create(user, name, app_keys):
    """A new organisation with ``user`` as its admin and ``app_keys`` switched on."""
    org = Organization.objects.create(name=name, slug=free_slug(name))
    Membership.objects.create(user=user, organization=org, role=Membership.ADMIN)
    OrgApp.objects.bulk_create([OrgApp(organization=org, app=key) for key in app_keys])
    log(org, user, CREATED, f"{name_of(user)} hat die Organisation „{org.name}“ angelegt")
    return org


@login_required
def new_organization(request):
    allowed = may_create(request.user)
    form = NewOrganizationForm(request.POST or None, user=request.user)
    if request.method == "POST" and allowed and form.is_valid():
        try:
            app_keys = form.app_keys()
            org = create(request.user, form.cleaned_data["name"], app_keys)
        except IntegrityError:  # someone was faster with the same name
            form.add_error("name", "Eine Organisation mit diesem Namen gibt es schon.")
        else:
            switch_org(request, org)
            messages.success(request, f"„{org.name}“ ist angelegt und du bist Admin. " + (
                "Lade jetzt Mitglieder ein und lege einen Wettbewerb an." if app_keys else
                "Mitglieder kannst du schon einladen. Wettbewerbe gehen, sobald der Admin der Website eine App "
                "für euch freigeschaltet hat."))
            return redirect("organizations:manage")
    return render(request, "new_organization.html", {"form": form, "allowed": allowed, "limit": limit()},
                  status=200 if allowed else 403)
