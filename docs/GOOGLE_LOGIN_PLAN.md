# Anmeldung mit Google (django-allauth): Plan

Ziel: Wer ein Konto hat, kann sich außer mit Benutzername und Passwort auch mit einem verknüpften Google-Konto anmelden. Weitere Anbieter (Apple, Microsoft, GitHub …) sollen später ohne Umbau dazukommen.

Weil Website, Quizliga, Kickerliga, Mealplanner und Rechnungs-Scanner im selben Django-Projekt laufen und sich die Sitzung teilen, gilt eine Google-Anmeldung automatisch überall.

## 1. Ausgangslage

- `django-allauth==65.10.0` steht in `requirements.txt`.
- `accounts/templates/login.html` lädt `{% load socialaccount %}`. allauth ist also in der `settings.py` auf dem Server eingetragen (die Datei liegt nicht im Repo), sonst würde die Anmeldeseite nicht laden.
- Ein erster Versuch vom 22.07.2025 hat `allauth.urls` eingebunden (Commits `4dc0679`, `edb3a77`) und das wieder zurückgenommen (`931d0b0`, `790d592`).
  - Ursache: allauth wurde **innerhalb** des Namensraums `accounts` eingebunden. allauth ruft seine Seiten aber ohne Namensraum auf (`account_login`, `socialaccount_signup` …). Deshalb fand Django die Adressen nicht.
- Übrig ist ein Block „Sign in with:“ im Login-Template. Er erscheint nie, weil `socialaccount_providers` nirgends gesetzt wird.
- Eigene Anmelde-Views: `accounts:login`, `accounts:logout` (seit dem Fix ein POST-Formular), Passwort-Reset von Django. `LOGIN_URL = "accounts:login"`.
- Kickerliga: eigene Anmeldeseite (`kicker:login`) mit denselben Konten. Zugang nur mit der Berechtigung `kicker.use_kicker`.
- Es gibt keine Selbstregistrierung. Konten legt der Admin an.

## 2. Entscheidungen (offen; mit Empfehlung)

| Frage | Empfehlung |
|---|---|
| Dürfen sich neue Personen per Google selbst registrieren? | **Nein**, zunächst nur bestehende Konten. Unbekannte Google-Konten bekommen den Hinweis „Kein Konto zu dieser Adresse – bitte beim Admin melden“. Öffnen lässt sich das später mit einer Zeile im Adapter. |
| Bestehende Konten automatisch über die E-Mail-Adresse verknüpfen? | **Ja**, wenn Google die Adresse als bestätigt meldet und **genau ein** aktives Konto sie trägt. Vorher prüfen wir die Adressen (Abschnitt 6). Alternativ nur manuelle Verknüpfung im Profil. Das ist sicherer, aber jede Person muss sich einmal mit Passwort anmelden. |
| Passwort-Anmeldung behalten? | **Ja.** Google kommt als zusätzlicher Weg dazu. |
| Wer ist für Anmeldung und Passwort-Reset zuständig: eigene Views oder allauth? | **allauth** für Anmelden, Abmelden, Passwort-Reset und verknüpfte Konten. Die bisherigen Adressen `accounts:login` usw. bleiben als Weiterleitung erhalten, damit keine Links brechen. |

## 3. Technischer Aufbau

### 3.1 Einstellungen ins Repo holen
Die allauth-Konfiguration kommt in ein neues, versioniertes Modul `buzzinga_website/auth_settings.py`. Die Server-`settings.py` bindet es mit `from .auth_settings import *` ein, die Test-Einstellungen ebenso. So ist die Konfiguration nachvollziehbar und getestet. Geheimnisse kommen nur aus Umgebungsvariablen.

```python
INSTALLED_APPS += [
    "django.contrib.sites",            # SocialApp hängt an Site
    "allauth", "allauth.account", "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
]
MIDDLEWARE += ["allauth.account.middleware.AccountMiddleware"]
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",                 # Berechtigungen, Admin
    "allauth.account.auth_backends.AuthenticationBackend",       # Anmeldung über allauth
]
SITE_ID = 1

ACCOUNT_LOGIN_METHODS = {"username", "email"}
ACCOUNT_EMAIL_VERIFICATION = "none"          # Konten legt der Admin an
ACCOUNT_ADAPTER = "accounts.adapters.AccountAdapter"            # Registrierung zu
SOCIALACCOUNT_ADAPTER = "accounts.adapters.SocialAccountAdapter"
SOCIALACCOUNT_EMAIL_AUTHENTICATION = True
SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT = True
SOCIALACCOUNT_LOGIN_ON_GET = False           # Anmelde-Knopf als POST (Standard, CSRF-sicher)
SOCIALACCOUNT_PROVIDERS = {
    "google": {
        "APPS": [{"client_id": os.environ["GOOGLE_CLIENT_ID"],
                  "secret": os.environ["GOOGLE_CLIENT_SECRET"]}],
        "SCOPE": ["profile", "email"],
        "AUTH_PARAMS": {"access_type": "online", "prompt": "select_account"},
        "EMAIL_AUTHENTICATION": True,
    }
}
LOGIN_REDIRECT_URL = "home"
ACCOUNT_LOGOUT_REDIRECT_URL = "home"
ACCOUNT_DEFAULT_HTTP_PROTOCOL = "https"
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")   # PythonAnywhere
```

Die Zugangsdaten über `APPS` in den Einstellungen statt als `SocialApp` im Admin: kein Datenbankeintrag nötig, nichts Geheimes in der Datenbank. Sie kommen aus der `.env` bzw. aus der WSGI-Datei auf PythonAnywhere.

### 3.2 URLs
In `buzzinga_website/urls.py` kommt **ohne Namensraum** und **vor** `accounts.urls`:
```python
path("accounts/", include("allauth.urls")),
path("accounts/", include(("accounts.urls", "accounts"), namespace="accounts")),
```
Danach gilt:
- allauth stellt `/accounts/login/`, `/accounts/logout/`, `/accounts/password/reset/…`, `/accounts/3rdparty/` (verknüpfte Konten) und `/accounts/google/login/` mit `/callback/` bereit.
- `accounts.urls` behält Profil und Downloads. Die Namen `accounts:login`, `accounts:logout` und `accounts:password_reset` werden Weiterleitungen auf die allauth-Seiten (mit `next`). Templates und `LOGIN_URL` funktionieren dadurch weiter.
- Ein Test prüft, dass sich keine Pfade doppeln.

### 3.3 Adapter (`accounts/adapters.py`)
- `AccountAdapter.is_open_for_signup` → `False`: keine Registrierung per Formular.
- `SocialAccountAdapter.is_open_for_signup` → `False`: ein unbekanntes Google-Konto legt kein Konto an.
- `SocialAccountAdapter.pre_social_login` verknüpft nur, wenn:
  - Google die Adresse als bestätigt meldet (`email_verified`),
  - genau **ein** aktives Konto die Adresse trägt.
- Sonst erscheint eine verständliche Meldung, und es wird nichts verknüpft.

### 3.4 Oberfläche
- **Anmeldeseite** (`accounts/templates/account/login.html`, überschreibt die allauth-Vorlage im neuen Design):
  - großer Knopf „Mit Google anmelden“ (POST-Formular auf `provider_login_url`, `next` bleibt erhalten),
  - darunter Benutzername/E-Mail und Passwort sowie „Passwort vergessen?“.
  - Der alte Block „Sign in with:“ entfällt.
- **Weitere allauth-Seiten** im Website-Layout und auf Deutsch (`LANGUAGE_CODE = "de"`, allauth bringt Übersetzungen mit): Abmelden, Passwort-Reset, Fehler- und Abbruchseiten (`socialaccount/login_cancelled.html`, `authentication_error.html`).
- **„Meine Inhalte“/Profil:** neuer Abschnitt „Anmeldung“ mit „Google verknüpfen“ bzw. „Verknüpfung lösen“ (`socialaccount_connections`). Lösen geht nur, wenn ein Passwort gesetzt ist, sonst sperrt man sich aus. allauth prüft das selbst.
- **Kickerliga** (`kicker/templates/kicker/login.html`): derselbe Google-Knopf mit `next=/kicker/`.
  - Er wird nur angezeigt, wenn die URL `google_login` existiert (`{% url 'google_login' as g %}`).
  - So läuft die eigenständige Entwicklungsumgebung der Kickerliga ohne allauth weiter.

### 3.5 Was sich nicht ändert
Berechtigungen (`kicker.use_kicker`, noxt!-Menü), Profile, Quizliga, Avatare. Wer sich per Google anmeldet, ist derselbe Django-Benutzer wie vorher.

## 4. Google einrichten (macht der Betreiber, ca. 15 Minuten)

1. In der [Google Cloud Console](https://console.cloud.google.com/) ein Projekt anlegen, z. B. „noxt Anmeldung“.
2. **Google Auth Platform → Branding:**
   - App-Name „noxt!/Buzzinga“, Support-E-Mail und Logo,
   - Startseite sowie Links auf Datenschutzerklärung und Impressum,
   - autorisierte Domain eintragen.
3. **Zielgruppe:** „Extern“, danach auf **„In Produktion“** stellen. Im Testmodus können sich nur eingetragene Testnutzer anmelden. Für die Bereiche `openid`, `email` und `profile` ist keine Prüfung durch Google nötig.
4. **Clients → Client erstellen → Webanwendung:**
   - Autorisierte Weiterleitungs-URI: `https://<domain>/accounts/google/login/callback/`, für jede genutzte Domain einzeln.
   - Für lokale Tests zusätzlich `http://localhost:8000/accounts/google/login/callback/`.
5. Client-ID und Client-Secret in die Umgebungsvariablen `GOOGLE_CLIENT_ID` und `GOOGLE_CLIENT_SECRET` auf PythonAnywhere eintragen (`.env` bzw. WSGI-Datei). **Nicht ins Repo.**

## 5. PythonAnywhere

- Die Seite muss über **HTTPS** laufen; „Force HTTPS“ im Web-Tab einschalten. Google akzeptiert für echte Domains nur HTTPS-Weiterleitungen.
- Der Server muss `oauth2.googleapis.com` und `openidconnect.googleapis.com` erreichen. Bei kostenpflichtigen Konten ist das gegeben. Bei Free-Konten gilt eine Allowlist, die Google-APIs enthält. Das prüfen wir einmal mit `curl`.
- `python manage.py migrate` legt die Tabellen von `sites`, `account` und `socialaccount` an, soweit sie fehlen.
- Danach im Admin unter **Sites** die Site 1 auf die echte Domain stellen (statt `example.com`). Die Domain erscheint in Mails zum Passwort-Reset.

## 6. Daten vorher prüfen

Die automatische Verknüpfung ist nur so sicher wie die E-Mail-Adressen der bestehenden Konten. Vor dem Einschalten:

- Konten **ohne** E-Mail-Adresse auflisten. Sie können Google nur manuell im Profil verknüpfen.
- **Doppelte** Adressen auflisten (Groß-/Kleinschreibung egal). Sie werden nicht automatisch verknüpft und sollten bereinigt werden.
- Ein kleines Kommando `python manage.py check_login_emails` gibt beides aus.
- Optional: E-Mail-Adressen der bestehenden Konten als `EmailAddress` übernehmen (`verified=False`, `primary=True`), damit allauths Passwort-Reset sie findet.

## 7. Tests

- Neue Test-Einstellungen mit `auth_settings` und Dummy-Zugangsdaten.
- Google wird nicht live angesprochen. Die Tests bauen ein `SocialLogin` mit `email_verified` und spielen den Ablauf mit `allauth.socialaccount.helpers.complete_social_login` durch.
- Fälle:
  - Bekannte, bestätigte Adresse: Anmeldung klappt und verknüpft. Die zweite Anmeldung klappt über die Verknüpfung, auch nach einer Adressänderung.
  - Unbekannte Adresse: keine Anmeldung, kein neues Konto, verständliche Meldung.
  - Unbestätigte oder doppelte Adresse: keine automatische Verknüpfung.
  - `next` bleibt erhalten (z. B. `/kicker/` und `/quizliga/`).
  - Alte Adressen `accounts:login` und `accounts:password_reset` leiten weiter.
  - Passwort-Anmeldung und Abmelden per POST funktionieren weiter.
  - Kickerliga: Der Google-Knopf erscheint nur mit allauth.
- Manuell auf dem Server: einmal mit einem echten Google-Konto anmelden, abbrechen, verknüpfen und lösen.

## 8. Umsetzung in Schritten

1. **Vorbereitung** (Repo, ohne sichtbare Änderung): `auth_settings.py`, Adapter, Prüf-Kommando, Tests. PR in buzzinga-website.
2. **Server vorbereiten:** Daten prüfen (Abschnitt 6), Google-Client anlegen (Abschnitt 4), Umgebungsvariablen setzen, `settings.py` auf `auth_settings` umstellen, `migrate`, Site-Domain setzen.
3. **Einschalten** (Repo): URLs, neue Anmeldeseite, Profil-Abschnitt, Weiterleitungen. PR in buzzinga-website, kleiner PR in kicker für den Knopf.
4. **Ausprobieren** mit zwei, drei Konten, dann Bescheid geben.
5. **Später, optional:**
   - weitere Anbieter (je ein Eintrag in `INSTALLED_APPS` und `SOCIALACCOUNT_PROVIDERS`),
   - Registrierung per Google öffnen (mit Freischaltung durch den Admin),
   - Passkeys/WebAuthn, das allauth 65 ebenfalls kann.

## 9. Risiken

| Risiko | Gegenmaßnahme |
|---|---|
| Falsche oder doppelte E-Mail im Konto verknüpft Google mit der falschen Person | Verknüpfung nur bei bestätigter Adresse und genau einem Treffer; Adressen vorher prüfen |
| allauth-URLs kollidieren mit `accounts.urls` (wie 2025) | allauth ohne Namensraum vor `accounts`, alte Namen als Weiterleitung, Test auf doppelte Pfade |
| Google-App bleibt im Testmodus | Auf „In Produktion“ stellen (Abschnitt 4.3) |
| Callback über `http` statt `https` | `ACCOUNT_DEFAULT_HTTP_PROTOCOL = "https"`, `SECURE_PROXY_SSL_HEADER`, Force HTTPS |
| Datenschutz | Datenschutzerklärung um „Anmeldung mit Google“ ergänzen (Empfänger Google, Daten: Name, E-Mail, Google-ID) |
