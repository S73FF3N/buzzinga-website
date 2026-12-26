import secrets

from django.conf import settings
from django.db import models
from django.urls import reverse

from organizations.models import APP_CHOICES


def new_code():
    return secrets.token_urlsafe(12)


class AppLink(models.Model):
    """A link with a random code (/s/<code>/) made by the site admin: whoever comes in through it only
    gets this one app, see ``accounts.app_limit``."""

    app = models.CharField("App", max_length=20, choices=APP_CHOICES)
    code = models.CharField("Code", max_length=40, unique=True, default=new_code, editable=False)
    note = models.CharField("Notiz", max_length=120, blank=True, help_text="Nur für dich, z. B. wer den Link bekommt.")
    active = models.BooleanField("Aktiv", default=True, help_text="Ausgeschaltet: Der Link geht nicht mehr. Wer "
                                                                  "schon darüber gekommen ist, behält seine App.")
    created_at = models.DateTimeField("Angelegt", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "App-Link"
        verbose_name_plural = "App-Links"

    def __str__(self):
        return f"{self.get_app_display()}{f' ({self.note})' if self.note else ''}"

    def get_absolute_url(self):
        return reverse("app-link", args=[self.code])


class AppLimit(models.Model):
    """This person only has one app, and so do the organisations they found."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="app_limit",
                                verbose_name="Benutzer")
    app = models.CharField("App", max_length=20, choices=APP_CHOICES)
    link = models.ForeignKey(AppLink, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Über Link")
    created_at = models.DateTimeField("Seit", auto_now_add=True)

    class Meta:
        ordering = ["user__username"]
        verbose_name = "Beschränkung auf eine App"
        verbose_name_plural = "Beschränkungen auf eine App"

    def __str__(self):
        return f"{self.user}: nur {self.get_app_display()}"
