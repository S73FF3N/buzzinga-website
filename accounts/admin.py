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
from .models import AppLimit, AppLink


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


class SiteAdminOnly:
    """Which apps people get is up to the superuser, not to other staff."""

    def has_module_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    has_add_permission = has_change_permission = has_delete_permission = has_view_permission


@admin.register(AppLink)
class AppLinkAdmin(SiteAdminOnly, admin.ModelAdmin):
    list_display = ["app", "note", "url", "active", "people", "created_at"]
    list_filter = ["app", "active"]
    fields = ["app", "note", "active", "url"]
    readonly_fields = ["url"]

    def get_queryset(self, request):
        self.request = request
        return super().get_queryset(request)

    @admin.display(description="Link zum Weitergeben")
    def url(self, obj):
        return self.request.build_absolute_uri(obj.get_absolute_url()) if obj.pk else "erscheint nach dem Speichern"

    @admin.display(description="Personen")
    def people(self, obj):
        return obj.applimit_set.count()


@admin.register(AppLimit)
class AppLimitAdmin(SiteAdminOnly, admin.ModelAdmin):
    list_display = ["user", "app", "link", "created_at"]
    list_filter = ["app"]
    search_fields = ["user__username", "user__email"]
    autocomplete_fields = ["user"]
