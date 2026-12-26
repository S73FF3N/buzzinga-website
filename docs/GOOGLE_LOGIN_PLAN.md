# Anmeldung mit Google (django-allauth)

Man kann sich mit Benutzername oder E-Mail und Passwort anmelden oder mit einem Google-Konto. Website, Quizliga, Kickerliga, Mealplanner und Rechnungs-Scanner teilen sich die Sitzung, deshalb gilt eine Anmeldung überall.

## 1. Regeln

| Frage | Entscheidung |
|---|---|
| Wer darf sich per Google registrieren? | **Jeder.** Ein unbekanntes Google-Konto legt automatisch ein neues Konto an (Benutzername aus dem Namen, E-Mail bestätigt). |
| Und ohne Google? | **Jeder**, mit beliebiger E-Mail-Adresse, Benutzername und Passwort (`/accounts/signup/`). Vor der ersten Anmeldung muss ein Code aus der Bestätigungsmail eingegeben werden (15 Minuten gültig). Wer abbricht, bekommt beim nächsten Anmelden einen neuen. Bestehende Konten werden nicht gefragt. |
| Adresse schon vergeben? | Es entsteht kein zweites Konto. Die Seite sagt das nicht, die Adresse bekommt aber eine Mail mit dem Link „Passwort vergessen“. |
| Jemand registriert eine fremde Adresse? | Ohne Code kommt er nicht hinein, auch nicht über die Anmeldeseite der Kickerliga. Meldet sich die Person später mit Google an, bekommt sie das Konto, und das Passwort von der Registrierung wird ungültig. |
| Wie kommen bestehende Konten zu Google? | Der Admin **hinterlegt** die Google-Adresse (z. B. `…@gmail.com`) als bestätigte **Anmelde-Adresse** des Kontos. Wer sich mit dieser Adresse bei Google anmeldet, landet im vorhandenen Konto, und Google ist ab dann fest verknüpft. Alternativ verknüpft die Person Google selbst unter „Meine Inhalte“ → „Anmeldung“. |
| Was passiert mit einer Adresse, die nur im E-Mail-Feld eines Kontos steht, aber nicht hinterlegt ist? | Die Anmeldung wird **abgelehnt**, mit dem Hinweis, sich mit Passwort anzumelden und Google zu verknüpfen oder den Admin zu fragen. Es entsteht kein zweites Konto. allauth würde in diesem Fall sonst das Passwort des Kontos unbrauchbar machen (Schutz gegen gekaperte Adressen); auch das verhindert die Ablehnung. |
| Und wenn mehrere Konten dieselbe Adresse nutzen? | Dann ist die Adresse nicht eindeutig. Die Anmeldung wird abgelehnt, bis der Admin aufgeräumt hat. |
| Passwort-Anmeldung? | Bleibt. Anmelden geht mit Benutzername oder E-Mail. |
| Zuständig für Anmelden, Abmelden, Passwort ändern und vergessen, verknüpfte Konten | allauth. Die alten Namen `accounts:login`, `accounts:logout` und `accounts:password_reset` funktionieren weiter. |

## 2. Aufbau

- **`buzzinga_website/auth_settings.py`**: die ganze Konfiguration, versioniert.
  - `configure_auth(globals())` (Import unter eigenem Namen, siehe Abschnitt 4) stellt die allauth-Apps ans Ende, ergänzt fehlende Apps (`django.contrib.sites`, allauth, Google), Middleware und Backends und setzt die allauth-Optionen.
  - Client-ID und Secret kommen aus `GOOGLE_CLIENT_ID` und `GOOGLE_CLIENT_SECRET`. Fehlen sie, wird der Google-Knopf nicht gezeigt.
- **`accounts/adapters.py`**:
  - Registrierung offen, per Google und per Formular.
  - `pre_social_login` lässt einen Treffer über die E-Mail nur durch, wenn die Adresse eine vertrauenswürdige Anmelde-Adresse genau dieses Kontos ist. Beim Verknüpfen im Profil wird eine Adresse abgelehnt, die einem anderen Konto gehört.
- **`accounts/confirmation.py`**: Bestätigung neuer Konten per Code. „Unbestätigt“ ist ein Konto, das noch nie angemeldet war und nur unbestätigte Adressen hat. Gegen Spam: verstecktes Feld im Formular und höchstens 5 Registrierungen pro Minute und 30 pro Stunde je IP-Adresse.
  - Voraussetzung ist der Mailversand in `settings.py` (`EMAIL_HOST` …, `DEFAULT_FROM_EMAIL`), wie für „Passwort vergessen“.
- **`accounts/login_emails.py`**: „Vertrauenswürdig“ heißt: bestätigte allauth-`EmailAddress`, die genau einem Konto gehört und von keinem anderen Konto benutzt wird, weder als Adresse noch im E-Mail-Feld.
- **Admin**: Auf der Benutzerseite gibt es den Abschnitt „Anmelde-Adressen“. Dort die Google-Adresse eintragen, „bestätigt“ ist vorausgewählt. Eine Adresse, die schon einem anderen Konto gehört, wird abgelehnt.
- **Kommando** `python manage.py login_emails`:
  - ohne Option: Bericht (Konten ohne E-Mail, doppelte Adressen, Konten ohne bestätigte Anmelde-Adresse),
  - `--add BENUTZER EMAIL`: Adresse hinterlegen,
  - `--sync-user-emails`: die E-Mail jedes Kontos als Anmelde-Adresse übernehmen, wo sie eindeutig ist.
- **URLs**: `allauth.urls` steht ohne Namensraum vor `accounts.urls` unter `/accounts/`. Der Versuch von 2025 scheiterte am Namensraum.
- **Oberfläche**:
  - eigene Anmeldeseite mit „Mit Google anmelden“ (POST),
  - alle übrigen allauth-Seiten im Website-Layout (`accounts/templates/allauth/layouts/base.html`),
  - auf „Meine Inhalte“ der Abschnitt „Anmeldung“ (Google verknüpfen, Passwort ändern oder festlegen).
- **Kickerliga**: Auf ihrer Anmeldeseite erscheint derselbe Google-Knopf, sobald allauth mit Google eingerichtet ist (`next=/kicker/`).

## 3. Google einrichten (Betreiber, ca. 15 Minuten)

1. In der [Google Cloud Console](https://console.cloud.google.com/) ein Projekt anlegen, z. B. „noxt Anmeldung“.
2. **Google Auth Platform → Branding:**
   - App-Name, Support-E-Mail und Logo,
   - Links auf Startseite, Datenschutzerklärung und Impressum,
   - die Domain als autorisierte Domain.
3. **Zielgruppe:** „Extern“, dann **„In Produktion“** stellen. Im Testmodus kommen nur eingetragene Testnutzer rein. Für `openid`, `email` und `profile` ist keine Prüfung durch Google nötig.
4. **Clients → Client erstellen → Webanwendung**, autorisierte Weiterleitungs-URI: `https://<domain>/accounts/google/login/callback/`, für jede genutzte Domain einzeln.
5. Client-ID und Secret als Umgebungsvariablen `GOOGLE_CLIENT_ID` und `GOOGLE_CLIENT_SECRET` auf dem Server setzen. Nicht ins Repo.

## 4. Ausrollen (Checkliste)

1. `git pull`
2. In der Server-`settings.py` am Ende einfügen:
   ```python
   from .auth_settings import configure as configure_auth
   configure_auth(globals())
   ```
   - Unter eigenem Namen importieren: Der Rechnungs-Scanner bringt ebenfalls ein `configure` mit (`from invoices.integration import configure`). Ohne Umbenennung wird dessen Aufruf überschrieben, und `invoices` fehlt in `INSTALLED_APPS`.
   - Eigene allauth-Einträge, die schon in der Datei stehen, können bleiben. `configure_auth` stellt die allauth-Apps ans Ende von `INSTALLED_APPS`, damit unsere Vorlagen für die Anmeldeseiten gewinnen, ergänzt, was fehlt, und setzt die Optionen.
3. Umgebungsvariablen setzen.
   - PythonAnywhere: in der WSGI-Datei vor `get_wsgi_application()` (`os.environ["GOOGLE_CLIENT_ID"] = "…"`) oder über eine `.env`, die dort geladen wird.
4. `python manage.py migrate`: Tabellen für `sites`, `account` und `socialaccount`, soweit sie noch fehlen.
5. Admin → **Soziale Anwendungen**: eine dort eventuell angelegte Google-App (vom Versuch 2025) löschen. Die Zugangsdaten kommen jetzt aus den Umgebungsvariablen, und zwei Google-Apps führen zu einem Fehler.
6. Admin → **Websites**: Site 1 auf die echte Domain stellen (statt `example.com`). Sie erscheint in den Mails zum Passwort-Reset.
7. Web-Tab: **Force HTTPS** einschalten.
8. `python manage.py login_emails` ausführen und das Ergebnis ansehen. Dann:
   - die Google-Adressen der bestehenden Nutzer hinterlegen (Admin oder `--add`),
   - optional `--sync-user-emails`, damit auch die bisherigen E-Mail-Adressen als Anmelde-Adressen gelten.
9. `python manage.py collectstatic --noinput`, Web-App neu laden.
10. Ausprobieren:
   - mit einem hinterlegten Google-Konto (landet im alten Konto),
   - mit einem neuen (legt ein Konto an),
   - Abbrechen bei Google,
   - Verknüpfen im Profil.
11. Datenschutzerklärung ergänzen: Anmeldung mit Google; Empfänger Google; Daten: Name, E-Mail-Adresse, Google-ID.

## 5. Tests

`accounts/test_google.py` spielt die Abläufe ab der Rückkehr von Google durch (`complete_social_login`), ohne Google anzusprechen:
- neue Person,
- hinterlegte Adresse (Passwort bleibt erhalten, danach fest verknüpft),
- Adresse nur im E-Mail-Feld (abgelehnt, kein zweites Konto, Passwort bleibt),
- doppelte Adresse,
- Verknüpfen im Profil.

Dazu kommen Tests für das Kommando, den Admin, die Anmeldeseite (Knopf, `next`), die Passwort-Anmeldung per Benutzername und E-Mail, die alten URLs, doppelte Pfade und `configure`.

## 6. Später möglich

- Weitere Anbieter (Apple, Microsoft, GitHub): je ein Eintrag in `AUTH_APPS` und `SOCIALACCOUNT_PROVIDERS`.
- Passkeys mit `allauth.mfa`.
- Eine Freischaltung neuer Google-Konten durch den Admin, falls offene Registrierung zu Problemen führt.
