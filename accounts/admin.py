"""Sign-in addresses on the user page of the admin.

The admin stores a person's Google address (or any other) here as a confirmed address; signing in
with Google using it then opens this account instead of creating a new one.
"""

from allauth.account.models import EmailAddress
from django import forms
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin

from . import login_emails


class LoginEmailForm(forms.ModelForm):
    class Meta:
        model = EmailAddress
        fields = ("email", "verified", "primary")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        user = getattr(self.instance, "user", None) if self.instance.user_id else None
        if user is not None:
            login_emails.check_free(email, user)
        return email


class LoginEmailInline(admin.TabularInline):
    model = EmailAddress
    form = LoginEmailForm
    extra = 1
    verbose_name = "Anmelde-Adresse"
    verbose_name_plural = ("Anmelde-Adressen (z. B. das Google-Konto: „bestätigt“ angehakt, dann meldet "
                           "Google mit dieser Adresse bei diesem Konto an statt ein neues anzulegen)")

    def get_formset(self, request, obj=None, **kwargs):
        formset = super().get_formset(request, obj, **kwargs)
        formset.form.base_fields["verified"].initial = True
        return formset


User = get_user_model()
_base = type(admin.site._registry[User]) if User in admin.site._registry else UserAdmin


class UserWithLoginEmailsAdmin(_base):
    inlines = [*getattr(_base, "inlines", []), LoginEmailInline]


if User in admin.site._registry:
    admin.site.unregister(User)
admin.site.register(User, UserWithLoginEmailsAdmin)
