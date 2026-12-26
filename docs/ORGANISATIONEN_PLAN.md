# Plan: Organisationen und Wettbewerbe

Stand: 24.12.2026 · betrifft `buzzinga-website`, `kicker` und `noxt-avatars`

## 0. Entscheidungen und Stand

Entschieden (24.12.2026):
- Organisationen zum Start: **noxt!** und **Familie Schroekirschlüschwa**. Steffen gehört zu beiden, die acht Familienmitglieder nur zur Familie, alle anderen zu noxt!. Die Familie nutzt nur Buzzinga. Steffen ist einziger Admin beider Organisationen.
- Eine Person kann mehreren Organisationen angehören.
- Rating, XP, Badges und Münzen werden pro Organisation geführt.
- Google-Registrierung ohne Einladung bleibt möglich; so ein Konto gehört zunächst zu keiner Organisation.

Stand: **Phase 1 umgesetzt** (Abschnitt 8), **Phase 2 umgesetzt** für Buzzinga und Kickerliga (Abschnitte 9 und 10), **Phase 3 umgesetzt** (Abschnitt 12), **Phase 4 umgesetzt** (Abschnitt 13), **Ergänzungen 1–7 aus Abschnitt 6 umgesetzt** (Abschnitt 14).

## 1. Ausgangslage im Code

| Thema | Buzzinga (Quizliga) | Kickerliga |
|---|---|---|
| Zugang | jeder angemeldete Nutzer | Permission `kicker.use_kicker` (`kicker/access.py`) |
| „Wettbewerb“ | gibt es schon, als `auth.Group` (`QuizGameResult.quiz_group`, `QuizSeason.quiz_group`) | gibt es nicht; alle Spiele gehören zu einer Liga |
| Saisons | `QuizSeason`, optional pro Gruppe | `Season`, global, Name global eindeutig |
| Spieler | `User` direkt | `Player` (optional mit `User`, Gastspieler ohne Login möglich, `name` global eindeutig) |
| Rating, XP, Badges, Kronen, Währung | global pro User, aus der Historie neu berechnet | global pro Player, aus der Historie neu berechnet |
| Avatar | gemeinsam über `noxt-avatars` (`AvatarProfile`, `AvatarStyle` pro App-Kontext, `WardrobeItem`) | dito; Standard-Outfit fest im Code (`kicker/shop.py`: „noxt!-Shirt“) |
| Nutzerlisten | `User.objects.all()` in Formularen und Autocomplete (`gameFiles/forms.py:294,341,415`, `gameFiles/views.py:852`) | alle `Player` |
| Registrierung | nur über Google oder durch den Admin (`accounts/adapters.py`) | über buzzinga-website |

Folgen für den Plan:

- Buzzinga hat das Konzept „Wettbewerb“ schon. Es wird von `auth.Group` auf ein eigenes Modell umgezogen, nicht neu erfunden.
- Alles Abgeleitete (Rating, XP, Badges, Kronen, „Kickerfamilie“, Rangliste) ist heute global. Sobald Nutzer nur ihre eigene Organisation sehen, **muss das pro Organisation gerechnet werden**. Sonst verrät z. B. eine Krone oder ein Rating Spiele aus einer fremden Organisation, und Badges wie „Kickerfamilie“ („mit allen aktiven Mitspielern gespielt“) ergeben keinen Sinn. Das ist der größte Umbau.
- Kicker ist eine eigenständige App mit eigener Testumgebung (`devsite`). Das Organisationsmodell gehört deshalb in ein eigenes Paket, das beide Apps nutzen, wie bei `noxt-avatars`.

## 2. Zielbild (Datenmodell)

Neues Paket **`noxt-orgs`** (App-Label `organizations`):

```
Organization      name, slug, logo, Farben, aktiv, angelegt_von (Seiten-Admin)
Membership        user, organization, role (admin | member), status (aktiv | ausgetreten),
                  beigetreten_am, ausgetreten_am            unique (user, organization)
OrgApp            organization, app ("kicker" | "buzzinga"), aktiv, freigeschaltet_am,
                  settings (JSON, App-Optionen der Org)      unique (organization, app)
Invitation        organization, email, role, competitions[], token (Hash), läuft_ab,
                  eingeladen_von, angenommen_von, angenommen_am, widerrufen
Competition       organization, app, name, slug, beschreibung, beitritt (offen | auf Einladung),
                  settings (JSON, z. B. Mindestspiele, Torziel, Spieltage), archiviert
CompetitionMember competition, user, beigetreten_am, ausgetreten_am, rolle (spieler | leitung)
OrgAvatarPolicy   organization, standard_outfit (JSON), gesperrte Teile, exklusive Teile, Farben
```

Bestehende Modelle bekommen:

- `organization` als Fremdschlüssel auf allen **Quelldaten**: `kicker.Player`, `Match`, `TableCare`, `Challenge`, `Bounty`, `Bet`, `CoinTransaction`, `MatchDay`, `Availability`, `ScheduledMatch`; `gameFiles.QuizGameResult`, `QuizPlan`, `QuizBet`, `QuizBounty`, `SparkTransaction`, `QuizCosmetics`.
- `competition` auf `Match`, `ScheduledMatch`, `QuizGameResult` (ersetzt `quiz_group`) und auf beiden Saison-Modellen.
- Abgeleitete Daten (`RatingSnapshot`, `XPEntry`, `PlayerBadge`, `Crown`, `CoinEntry`, `Forecast` …) erben die Organisation über ihr Spiel. Wo es kein Spiel gibt (z. B. `PlayerBadge`, `Crown`), bekommen sie zusätzlich `organization`, und die Eindeutigkeit wird `(user, organization, key)`.
- Eindeutigkeiten werden pro Organisation: `Player.name`, `Season.name`, `MatchDay.date` (bzw. pro Wettbewerb).

### Rollen und Rechte

| Rolle | darf |
|---|---|
| Jeder angemeldete Nutzer | eigene Organisationen anlegen (und wird deren Org-Admin) |
| Seiten-Admin (`is_superuser`) | Organisationen anlegen, archivieren; Apps freischalten; Org-Admins ernennen und absetzen; alles sehen (Django-Admin) |
| Org-Admin (`Membership.role = admin`) | Nutzer einladen und entfernen, Rollen innerhalb der Org (nur `member`/`admin`, wenn der Seiten-Admin das erlaubt, siehe Frage 6), Wettbewerbe und Saisons verwalten, Spieltage, Ergebnisse bestätigen, Avatar-Standards der Org |
| Wettbewerbsleitung (optional, `CompetitionMember.rolle = leitung`) | Saisons und Ergebnisse dieses einen Wettbewerbs |
| Mitglied | Apps der Org nutzen, an Wettbewerben teilnehmen, in denen es Mitglied ist |

Org-Admins arbeiten **nicht** im Django-Admin (dort sähen sie alle Organisationen), sondern in einer eigenen Oberfläche „Organisation verwalten“.

### Zugriffsprüfung (ersetzt `kicker.use_kicker`)

```
darf_app(user, org, app) = Membership aktiv
                           und OrgApp(org, app) aktiv
darf_wettbewerb(user, c) = darf_app(user, c.organization, c.app)
                           und (CompetitionMember aktiv oder Org-Admin)
```

Eine zentrale Funktion in `organizations.access`, dazu Dekoratoren `org_app_required("kicker")` und ein DRF-Permission-Objekt für `kicker/api.py`.

### Aktive Organisation

- Middleware setzt `request.org` aus der Session; ein Umschalter im Menü, wenn jemand mehreren Orgs angehört. Mit nur einer Org sieht man davon nichts.
- Ruft jemand einen Link auf ein Objekt einer anderen eigenen Org auf, wird automatisch umgeschaltet. Objekte fremder Orgs ergeben 404 (nicht 403, damit nichts über ihre Existenz verraten wird).
- Alle Abfragen laufen über einen Manager `.for_org(org)`. Ein Test mit zwei Orgs prüft für jede Seite, dass nichts aus der zweiten Org auftaucht (siehe Abschnitt 5).

## 3. Fachliche Regeln

### Organisationen
- Jeder angemeldete Nutzer kann unter `/organisation/neu/` eine Organisation anlegen und wird automatisch ihr Admin (`buzzinga_website/new_organization.py`, höchstens 5 pro Person, `ORGANIZATIONS_PER_PERSON`).
  - **Apps schaltet nur der Seiten-Admin frei.** Eine neue Organisation hat zunächst keine; die Startseite zeigt ihm, welche noch warten.
  - **App-Links** (`accounts/app_limit.py`): Der Seiten-Admin legt im Django-Admin unter „App-Links“ einen Link mit Zufallscode an (`/s/<code>/`). Wer darüber ein Konto anlegt oder sich ohne Organisation anmeldet, hat dauerhaft nur diese eine App; seine neuen Organisationen sind genau dafür freigeschaltet. Aufheben oder ändern: „Beschränkungen auf eine App“.
- Weitere Org-Admins ernennt der Seiten-Admin.
- Ein Nutzer kann mehreren Organisationen angehören (Modell erlaubt es von Anfang an, auch wenn es zunächst selten ist).
- Austritt / Entfernen: Spiele bleiben erhalten, die Person erscheint als „ehemaliges Mitglied“ (Name bleibt in alten Spielen, aber nicht in aktuellen Ranglisten).

### Apps
- `OrgApp` schaltet Kickerliga bzw. Buzzinga pro Org frei. Ohne Freischaltung: Menüpunkt weg, URL ergibt die bestehende „Kein Zugriff“-Seite mit Hinweis, wer die App freischalten kann.
- Cross-App-Features (noxt!-Pass-Badges, gemeinsamer Kleiderschrank) nur, wenn **beide** Apps in derselben Org aktiv sind.

### Wettbewerbe
- Gehören zu genau einer Org und einer App. Teilnehmer sind eine Teilmenge der Org-Mitglieder.
- Jedes Spiel / Quiz gehört zu genau einem Wettbewerb. Alle Beteiligten müssen Teilnehmer sein (Formular bietet nur sie an).
- **Rating:** eins pro Person, Org und App, aus allen Spielen der Org über alle Wettbewerbe (Ihre Vorgabe „Ratings gelten unabhängig vom Wettbewerb“).
- **Ranglisten pro Wettbewerb:**
  - *Ewige Tabelle des Wettbewerbs* = Teilnehmer sortiert nach ihrem (wettbewerbsunabhängigen) Rating, dazu Spiele/Siege **in diesem Wettbewerb**.
  - *Saisontabelle* = wie heute (alle starten bei 1000), aber nur mit den Spielen dieses Wettbewerbs. Buzzinga macht das mit `quiz_group` schon so; die Kickerliga übernimmt es.
- Saisons gehören zu einem Wettbewerb; Überschneidungsprüfung nur innerhalb des Wettbewerbs.
- Kicker-Spieltagskalender, Bereitschaften und automatischer Spielplan laufen pro Wettbewerb (jeder Wettbewerb kann eigene Spieltage haben, z. B. Standort A und B).
- XP, Badges, Kronen und Währung: pro Org (nicht pro Wettbewerb), sonst wird es für die Spieler unübersichtlich.

### Einladungen
- Org-Admin gibt E-Mail-Adresse(n), Rolle und optional Wettbewerbe an; die Seite verschickt einen Link mit Token (7 Tage gültig, einmalig, widerrufbar).
- **Bestehender Nutzer** (E-Mail gehört schon zu einem Konto, `login_emails.trusted_owner`): nach dem Login „Einladung annehmen / ablehnen“. Ohne Zustimmung wird niemand Mitglied.
- **Neuer Nutzer:** Der Link öffnet eine Registrierung nur für diese Einladung (Google oder Benutzername + Passwort). Die Adresse gilt danach als bestätigt. Die allgemeine Registrierung bleibt geschlossen; `AccountAdapter.is_open_for_signup` lässt nur mit gültigem Token durch. Für die Google-Selbstregistrierung (`SocialAccountAdapter.is_open_for_signup`) muss entschieden werden, ob sie ohne Einladung offen bleibt (Frage 5).
- Kicker-Gastspieler ohne Login: Einladung kann direkt mit einem bestehenden `Player` verknüpft werden, so übernimmt die neue Person dessen Spiele (die bestehende Seite „Das bin ich“ `kicker:claim` wird dafür eingeschränkt auf die eigene Org).

### Avatare
- `OrgAvatarPolicy` legt fest:
  - **Standard-Outfit** der Org (heute fest „noxt!-Shirt, Neon-Shorts, barfuß“ in `kicker/shop.py`), inkl. Org-Farben/Logo auf dem Shirt.
  - **Exklusive Teile** (nur in dieser Org kauf- oder tragbar, z. B. Firmentrikot).
  - **Gesperrte Teile** (z. B. „shirtless“/„bikini“ in einer Firmen-Org).
  - optional **Pflicht-Outfit im Wettbewerb** (z. B. Trikot in der Liga-Ansicht), getrennt vom frei gewählten Outfit.
- Umsetzung in `noxt-avatars`: Rendering bekommt die Policy als Parameter; gesperrte Teile werden durch den Standard ersetzt, nicht gelöscht (wechselt jemand die Org, ist sein Kleiderschrank noch da).
- Kleiderschrank (`WardrobeItem`) bleibt pro Person; exklusive Teile bekommen `organization`.

## 4. Umsetzung in Phasen

Jede Phase ist für sich auslieferbar und ändert für noxt!-Nutzer möglichst wenig sichtbar.

**Phase 0 – Entscheidungen** (Abschnitt 7) klären.

**Phase 1 – Fundament (kein sichtbares Verhalten)**
- Paket `noxt-orgs` mit `Organization`, `Membership`, `OrgApp`, Middleware, `access`-Helfern, Django-Admin für den Seiten-Admin.
- Datenmigration: Organisation „noxt!“ anlegen, Mitglieder übernehmen (Frage 1), Kicker und Buzzinga für noxt! freischalten, bisherige `use_kicker`-Inhaber und Staff-Nutzer als Admins/Mitglieder übernehmen.

**Phase 2 – Mandantentrennung**
- `organization`-Feld auf allen Quelldaten (nullable → befüllen mit noxt! → `NOT NULL`).
- Managers `.for_org()`, alle Views, Formulare, Autocompletes, API, Exporte, Management-Commands (`kicker_recompute`, `kicker_schedule`, `quizliga_recompute`) org-bewusst; Recompute pro Org.
- `kicker.use_kicker` durch `darf_app` ersetzen (Permission bleibt als Übergang erhalten).
- Isolationstests mit zwei Organisationen.

**Phase 3 – Wettbewerbe**
- Modell `Competition` + Teilnehmer.
- Buzzinga: jede bisherige `auth.Group` mit Quiz-Ergebnissen → Wettbewerb in noxt!, Mitglieder übernehmen, `quiz_group` → `competition`.
- Kicker: ein Wettbewerb „Kickerliga“ in noxt! mit allen Spielern, alle Spiele, Saisons und Spieltage dorthin.
- Ranglisten, Saisons, Kalender, Matchmaker pro Wettbewerb; Wettbewerbsauswahl in der Navigation, wenn es mehrere gibt.

**Phase 4 – Org-Verwaltung und Einladungen**
- Oberfläche für Org-Admins: Mitglieder, Einladungen, Rollen, Wettbewerbe, Saisons, Spieltage.
- Oberfläche für den Seiten-Admin: Organisationen, Apps, Org-Admins (reicht zunächst im Django-Admin).
- Einladungs-Workflow inkl. E-Mail und Registrierung per Token.

**Phase 5 – Avatar-Richtlinien**
- `OrgAvatarPolicy`, Anpassung `noxt-avatars` und beider Shops.

**Phase 6 – Ergänzungen** (Abschnitt 6), nach Bedarf.

## 5. Risiken und wie man sie abfängt

| Risiko | Gegenmaßnahme |
|---|---|
| Daten einer Org tauchen in einer anderen auf (vergessener Filter) | Org-Filter im Manager statt in jeder View; Test, der mit zwei Orgs jede URL abruft und nach Namen der fremden Org sucht |
| Recompute dauert länger bzw. rechnet die falsche Menge | pro Org rechnen; Tests, dass ein Spiel in Org B Ratings in Org A nicht verändert |
| Ratings/XP für noxt! ändern sich durch die Migration | vor und nach der Migration exportieren und vergleichen (ein Command `org_migration_check`); solange alle bisherigen Daten in noxt! liegen, muss alles gleich bleiben |
| Zwei Repos + zwei Pakete gleichzeitig ändern | Reihenfolge: `noxt-orgs` → `noxt-avatars` → `kicker` → `buzzinga-website`; Versionen pinnen statt `@main` |
| Einladungslinks werden weitergegeben | einmalig, ablaufend, Token nur gehasht gespeichert, Annahme protokolliert |
| Datenschutz | Datenschutzerklärung ergänzen (Org-Admins sehen Name und E-Mail ihrer Mitglieder); Austritt/Löschung definieren |

## 6. Vorschläge für Ergänzungen und Verbesserungen

1. **Einladungslink zum Teilen** (mehrfach nutzbar, mit Ablaufdatum und Höchstzahl), z. B. für einen Teams-Kanal. Spart dem Org-Admin das Eintippen von Adressen.
2. **Beitritt per E-Mail-Domain:** Wer sich mit Google und `@noxt.de` anmeldet, landet nach Bestätigung durch den Org-Admin (oder automatisch) in noxt!. Passt gut zum vorhandenen Google-Login.
3. **Beitrittsanfrage für Wettbewerbe:** offene Wettbewerbe, denen Mitglieder selbst beitreten können, statt dass der Org-Admin jeden einzeln hinzufügt.
4. **Wettbewerbsleitung als eigene Rolle**, damit z. B. die Quiz-Runde einer Abteilung ihre Saisons selbst pflegt, ohne Org-Admin zu sein.
5. **Org-Branding:** Logo, Farben und Name im Seitenkopf. Dieselben Farben treiben das Standard-Outfit, so muss man sie nur einmal pflegen.
6. **Protokoll der Admin-Aktionen** (eingeladen, entfernt, Ergebnis bestätigt, Rolle geändert), für Nachvollziehbarkeit bei mehreren Admins.
7. **Wettbewerbsarten:** heute nur Liga mit Saisons; später Turnier (K.-o./Gruppen) als eigener Typ am selben Modell.
8. **Wettbewerbsübergreifende Ehrungen** innerhalb der Org („Org-Meister“ über alle Wettbewerbe), da das Rating ohnehin wettbewerbsunabhängig ist.
9. **Archivieren statt Löschen** für Organisationen und Wettbewerbe; Historie bleibt lesbar.
10. **Export pro Org** (bestehenden Kicker-Export und Quiz-Daten zusammenführen), damit eine Org ihre Daten mitnehmen kann.
11. **Benachrichtigungen** (E-Mail, später Push) für Einladung, Spiel zu bestätigen, Saisonende.
12. **Grenzen pro Org** (Anzahl Mitglieder/Wettbewerbe) und eine Übersicht für den Seiten-Admin, falls später fremde Organisationen dazukommen.
13. **Quizinhalte:** Kategorien und Fragen sind heute global. Vorschlag: globaler Fundus für alle plus optional org-private Kategorien (z. B. Firmen-Insider-Quiz).
14. **Subdomain oder URL-Präfix pro Org** (`noxt.buzzinga.de` oder `/o/noxt/…`) als spätere Option; für den Start reicht die aktive Org in der Session.

## 7. Offene Fragen (mit Empfehlung)

1. **Wer gehört nach der Migration zu noxt!?** Alle bestehenden Konten, oder nur Kicker-Spieler und Mitglieder bestimmter Quiz-Gruppen? Gibt es heute Quiz-Gruppen, die nicht zu noxt! gehören (Freundeskreis)? Empfehlung: Liste der Gruppen durchgehen; Nicht-noxt!-Gruppen werden eigene Organisationen.
2. **Mehrere Organisationen pro Person?** Empfehlung: ja im Modell, mit Org-Umschalter.
3. **Rating, XP, Badges, Währung pro Organisation?** Empfehlung: ja (sonst Datenleck und unsinnige Badges). Der Avatar-Look und der Kleiderschrank bleiben pro Person.
4. **Ranglisten pro Wettbewerb:** Reicht „Teilnehmer nach globalem Rating + Saisontabelle aus Wettbewerbsspielen“, oder soll es auch eine ewige Tabelle nur aus Wettbewerbsspielen geben? Empfehlung: Ersteres, das ist mit Ihrer Vorgabe konsistent.
5. **Google-Selbstregistrierung ohne Einladung** weiter erlauben? Dann landet so ein Konto ohne Organisation und sieht nur eine Hinweisseite. Empfehlung: erlauben, aber ohne Org kein Zugriff auf Apps (plus Domain-Beitritt, Vorschlag 2).
6. **Dürfen Org-Admins weitere Org-Admins ernennen?** Ihre Vorgabe: der Seiten-Admin weist den Org-Admin aus. Empfehlung: nur der Seiten-Admin, später ggf. Org-Admins mit „Inhaber“-Rolle.
7. **Kicker-Gastspieler ohne Login** behalten? Empfehlung: ja, pro Org, mit Übernahme bei Einladung.

## 8. Phase 1: umgesetzt

App `organizations` (vorerst in diesem Repository; sie importiert nichts aus den anderen Apps und kann in Phase 2 in ein eigenes Paket wandern, wenn die Kickerliga sie braucht):

- Modelle `Organization`, `Membership` (Rolle Admin/Mitglied, Austritt über `left_at`, Historie bleibt), `OrgApp`.
- `organizations.access`: `organizations_of`, `is_member`, `is_org_admin`, `can_manage`, `app_enabled`, `can_use_app`.
- `organizations.current.current_org(request)`: aktive Organisation aus der Session, sonst die zuerst beigetretene.
- Umschalter in der Navigationsleiste, nur für Personen in mehreren Organisationen (`POST /organisation/wechseln/`).
- Django-Admin für Organisationen und Mitgliedschaften, nur für Superuser.
- Datenmigration legt noxt! mit Kickerliga und Buzzinga an.
- Befehle `org_create` und `org_members`.
- Die Apps prüfen die Organisation noch nicht; für die Nutzer ändert sich außer dem Umschalter nichts.

### Einspielen auf dem Server

1. In `settings.py` (nicht im Repository) **vor dem Deploy** ergänzen, nach der `TEMPLATES`-Definition:

   ```python
   from organizations.conf import configure as configure_orgs
   configure_orgs(globals())
   ```

   Ohne diese Zeilen startet die Seite nicht mehr, weil `urls.py` die neue App einbindet.
2. `python manage.py migrate`
3. Familie anlegen und Mitglieder zuordnen, jeweils erst mit `--dry-run` prüfen:

   ```bash
   python manage.py org_create "Familie Schroekirschlüschwa" --apps buzzinga
   python manage.py org_members familie-schroekirschlueschwa --add Ilka Curchy Renan Jannes Sven Janike Gregor Ingrid Steffen --dry-run
   python manage.py org_members noxt --add Steffen --admin --dry-run
   python manage.py org_members familie-schroekirschlueschwa --add Steffen --admin --dry-run
   python manage.py org_members noxt --rest --dry-run
   ```

   Namen werden als Benutzername, sonst als eindeutiger Vorname gesucht; ist ein Name unbekannt oder mehrdeutig, wird nichts gespeichert. Ohne `--dry-run` wiederholen. `--rest` nimmt alle Konten, die zu keiner Organisation gehören, in noxt! auf, deshalb zuletzt.
4. Kontrolle: `python manage.py org_members noxt` und `python manage.py org_members familie-schroekirschlueschwa`.

## 9. Phase 2 für Buzzinga: umgesetzt

Die App `organizations` kommt jetzt aus dem Paket **noxt-orgs** (`requirements.txt`); App-Name und Migrationen sind gleich geblieben.

**Zuordnung**
- Quiz-Gruppen (bis Phase 3 weiter `auth.Group`) gehören über „Quizgruppen der Organisationen“ (`gameFiles.QuizGroupOrganization`) zu einer Organisation. Ihre Ergebnisse zählen nur dort.
- Saisons, Quiz-Pläne, Kopfgelder und Geistesblitze-Buchungen haben eine Organisation.
- Rating, XP, Badges und Kronen werden pro Organisation berechnet; jede Person startet in jeder Organisation bei 1000.
- Kontostand pro Organisation. Was jemand gekauft hat (Rahmen, Spruch, Namensfarbe, Outfit), gehört der Person, wie der gemeinsame Kleiderschrank.
- Beiträge (öffentliche Elemente und Kategorien) gehören zu keiner Organisation und zählen in jeder, in der die Person Mitglied ist.
- noxt!-Pass-Badges gibt es nur in Organisationen, die auch die Kickerliga haben.

**Sichtbarkeit und Rechte**
- Alle Quizliga-Seiten, die Rangliste und die Ergebnis-API brauchen einen Login und eine Organisation, für die Buzzinga freigeschaltet ist. Die Rangliste war bisher öffentlich.
- Objekte einer anderen Organisation ergeben 404; Auswahllisten (Quizgruppe, Quizmaster, Spieler, Kopfgeld-Ziel, Benutzersuche) enthalten nur Mitglieder bzw. Gruppen der aktiven Organisation.
- Der Menüpunkt „Quizliga“ erscheint, wenn Buzzinga für die aktive Organisation freigeschaltet ist (bisher: Berechtigung `can_view_noxt_menu`).
- Schiedsrichter eines Quiz (bestätigen, ablehnen, bestätigte Ergebnisse ändern) sind der Quizmaster und die Admins der Organisation, nicht mehr alle Staff-Nutzer. Der Seiten-Admin (Superuser) darf es weiterhin überall.

**Migration**
- Jede benutzte Quiz-Gruppe geht an die Organisation, zu der die meisten ihrer Spieler, Quizmaster und Gruppenmitglieder gehören. Es zählen nur Personen, die genau einer Organisation angehören; ohne Stimmen oder bei Gleichstand mit noxt! geht die Gruppe an noxt!.
- Saisons folgen ihrer Gruppe (Saisons für alle Gruppen: noxt!), Pläne und Kopfgelder ihren Spielern, Buchungen der Person (bei Steffen: noxt!).
- Abgeleitete Daten (Rating, XP, Badges, Kronen) werden gelöscht und danach neu berechnet.

Nebenbei behoben: Die Seite „Quizze“ stürzte ab, sobald es ein bestätigtes Ergebnis gab (fehlender Template-Filter `get_item`).

## 10. Phase 2 für die Kickerliga: umgesetzt

Repository `kicker`, Abschnitt „Organisationen“ im README.

- Spieler, Spiele, Saisons, Spieltage, angesetzte Spiele, Spielplan-Läufe und Tischpflege haben eine Organisation; alles andere gehört über Spieler oder Spiel dazu.
- Eine Person hat pro Organisation einen eigenen Spieler (`Player.user` ist kein 1:1 mehr). Rating, XP, Badges, Kronen und Kickcoins sind damit getrennt. Ein Spiel gehört zur Organisation seiner vier Spieler; Spieler zweier Organisationen können nicht zusammen spielen.
- Zugang: Mitglied einer Organisation mit freigeschalteter Kickerliga (statt Berechtigung `kicker.use_kicker`).
- Die Views laufen im Bereich der aktiven Organisation (`kicker/tenancy.py`): Die Standard-Manager liefern dann nur deren Objekte, neue Objekte bekommen sie, Auswahllisten zeigen nur ihre Spieler. Seiten zu fremden Spielern oder Spielen ergeben 404.
- Neuberechnung, Abrechnung der Einsätze und der tägliche Spielplan laufen je Organisation, auch aus dem Django-Admin und den Befehlen.
- Admin-Rechte in der App (Ergebnisse korrigieren oder löschen, Spieltage umstellen, für andere bestätigen) haben die Admins der Organisation und der Seiten-Admin, nicht mehr alle Staff-Nutzer.
- Migration: Alle bestehenden Kicker-Daten gehören zu noxt!.
- Der noxt!-Pass der Quizliga liest nur die Kickerliga derselben Organisation.

## 11. Phase 2 einspielen (Buzzinga und Kickerliga zusammen)

Voraussetzung: Phase 1 ist eingespielt und die Mitglieder sind zugeordnet (`org_members`), denn die Migration ordnet die Quiz-Gruppen danach zu.

```bash
cd ~/buzzinga-website && git pull origin master
pip install -r requirements.txt
cd ~/buzzinga-website/kicker-app && git pull origin main
cd ~/buzzinga-website && python manage.py migrate
python manage.py quizliga_recompute
python manage.py kicker_recompute
python manage.py collectstatic --noinput
```

Danach im Django-Admin unter „Quizgruppen der Organisationen“ prüfen, ob jede Gruppe richtig zugeordnet ist, und neue Quiz-Gruppen dort zuordnen (Ratings, XP und Badges werden danach automatisch neu berechnet). Zum Schluss die Web-App neu laden.

Wer bisher nur über Staff-Rechte Ergebnisse bestätigen oder Spieltage umstellen durfte, braucht jetzt die Rolle „Admin der Organisation“ (`org_members <org> --add <name> --admin`).

## 12. Phase 3: Wettbewerbe (umgesetzt)

Entschieden (24.12.2026): Teilnehmer sind in beiden Apps Konten (Gäste der Kickerliga ohne Login nehmen an keinem Wettbewerb teil); Kalender, Bereitschaft und Spielplan der Kickerliga gelten pro Wettbewerb; beim Eintragen sind nur Teilnehmer wählbar; die Verwaltungsseiten für Org-Admins kommen gleich mit.

**noxt-orgs 0.3**
- `Competition` (Organisation, App, Name, Beschreibung, archiviert) mit Teilnehmern (`CompetitionMember`, Austritt über `left_at`).
- Der gewählte Wettbewerb pro App steht in der Session (`current_competition`); ohne Wahl der erste, an dem man teilnimmt.
- `/organisation/verwaltung/` für Admins der Organisation (Menüpunkt „Verwaltung“): Wettbewerbe anlegen, bearbeiten, archivieren, Teilnehmer wählen; Links zu den Saisons der Apps.

**Buzzinga**
- Aus jeder Quiz-Gruppe wird ein Wettbewerb ihrer Organisation; Teilnehmer sind die Gruppenmitglieder und alle, die in ihren Quizzen gespielt oder moderiert haben. Ergebnisse und Saisons verweisen auf den Wettbewerb; `QuizGroupOrganization` und die Verwendung von `auth.Group` entfallen.
- Beim Eintragen: Wettbewerbe, an denen man teilnimmt (Org-Admins: alle laufenden); Quizmaster und Spieler müssen teilnehmen.
- Rangliste: die Teilnehmer des gewählten Wettbewerbs (zuletzt gewählter als Standard, „alle“ wählbar) nach ihrem Rating in der Organisation; Saisons des Wettbewerbs.
- Saisons verwalten Org-Admins unter `/quizliga/saisons/verwalten/`.

**Kickerliga**
- Spiele, Saisons, Spieltage, Bereitschaften, angesetzte Spiele und Spielplan-Läufe gehören zu einem Wettbewerb. Die Migration legt pro Organisation mit Kicker-Daten den Wettbewerb „Kickerliga“ an (Teilnehmer: die Konten der Spieler) und verschiebt alles dorthin.
- Die Seiten zeigen den gewählten Wettbewerb (Auswahl unter der Navigation): Rangliste und Auswahllisten nur mit Teilnehmern, Spielliste, Kalender und Spielplan des Wettbewerbs. Das Spielerprofil zeigt die ganze Organisation.
- Neuberechnung und Abrechnung laufen immer für die ganze Organisation, der tägliche Spielplan pro Wettbewerb.
- Saisons verwalten Org-Admins unter `/kicker/saisons/verwalten/` (für den gewählten Wettbewerb).

### Einspielen

```bash
cd ~/buzzinga-website && git pull origin master
pip install -r requirements.txt
cd ~/buzzinga-website/kicker-app && git pull origin main
cd ~/buzzinga-website && python manage.py migrate
python manage.py quizliga_recompute
python manage.py kicker_recompute
python manage.py collectstatic --noinput
```

Danach die Web-App neu laden und unter „Verwaltung“ die Wettbewerbe und ihre Teilnehmer prüfen. Wer in der Kickerliga bisher nur als Gast (ohne Login) spielte, kann in neuen Spielen nicht mehr ausgewählt werden; seine bisherigen Spiele bleiben erhalten.

## 13. Phase 4: Mitglieder und Einladungen (umgesetzt)

**noxt-orgs 0.4**
- Unter „Verwaltung“ sehen Admins der Organisation die Mitglieder (Name, Rolle, dabei seit) und können Mitglieder entfernen; die Mitgliedschaft endet (`left_at`), Ergebnisse und Historie bleiben. Admins der Organisation ernennt und entfernt weiter nur der Seiten-Admin, sich selbst kann man nicht entfernen.
- „Einladen“: eine oder mehrere E-Mail-Adressen (höchstens 20), optional gleich in Wettbewerbe. Jede Adresse bekommt eine Mail mit persönlichem Link; die Ergebnisseite zeigt die Links einmal zum Weitergeben, falls eine Mail nicht ankommt. Adressen, die schon zu einem Mitglied gehören, werden übersprungen.
- Der Link ist 7 Tage gültig und nur einmal nutzbar; gespeichert wird nur ein Hash. Eine neue Einladung an dieselbe Adresse ersetzt die offene. Offene und abgelaufene Einladungen lassen sich neu verschicken (neuer Link) oder widerrufen.
- Hinter dem Link: anmelden oder Konto anlegen, danach ausdrücklich annehmen oder ablehnen. Annehmen macht die Person zum Mitglied (auch wieder, nach einem Austritt) und zum Teilnehmer der Wettbewerbe und wechselt in die Organisation.
- Django-Admin: „Einladungen“ für den Seiten-Admin.

**Buzzinga**
- Die Registrierung mit Benutzername und Passwort öffnete sich zunächst nur mit einer gültigen Einladung. Inzwischen ist sie für alle offen, mit Bestätigung der Adresse per Code (siehe `GOOGLE_LOGIN_PLAN.md`).

**Kickerliga**
- „Das bin ich“ und „Profil bearbeiten“ laufen für die ganze Organisation: Neue Mitglieder können wieder einen Gast-Spieler übernehmen, auch wenn ein Wettbewerb gewählt ist (seit Phase 3 fehlten Gäste dort).

### Einspielen

Wie Phase 3 (Abschnitt 12): `git pull` in beiden Repositories, `pip install -r requirements.txt`, `migrate`, `collectstatic`, Web-App neu laden. Eine Neuberechnung ist nicht nötig.

Für den Mailversand müssen in `settings.py` `EMAIL_BACKEND` (bzw. `EMAIL_HOST` …) und `DEFAULT_FROM_EMAIL` gesetzt sein, wie schon für „Passwort vergessen“. Optional `ORGANIZATIONS_SITE_NAME = "Buzzinga"` für den Betreff (sonst der Hostname).

## 14. Ergänzungen 1–7 (umgesetzt)

Betrifft vier Pakete/Repos: noxt-orgs 0.5, noxt-avatars 1.5, buzzinga-website, kicker.

1. **Einladungslink zum Teilen:** Unter „Verwaltung“ → „Einladungslinks zum Teilen“: Gültigkeit in Tagen, optionale Höchstzahl, optional gleich Wettbewerbe. Der Link (`/organisation/beitreten/<token>/`) bleibt dort zum Kopieren stehen, bis er abläuft, ausgeschöpft ist oder widerrufen wird. Wer ihn öffnet, meldet sich an oder legt ein Konto an (die Registrierung öffnet sich wie bei einer Einladung) und tritt bei. Nur neue Mitglieder zählen gegen die Höchstzahl.
2. **Beitritt per E-Mail-Domain:** Im Django-Admin bei der Organisation (nur Seiten-Admin): Domains (z. B. `noxt.de`) und „Sofort Mitglied“ oder „Beitrittsanfrage an die Admins“. Geprüft wird bei jeder Anmeldung, und zwar nur mit *bestätigten* Adressen (Google-Anmeldung, im Admin bestätigte Anmelde-Adressen). Wer ausgetreten ist oder entfernt wurde, kommt so nicht zurück, nur per Einladung. Anfragen entscheiden die Admins unter „Verwaltung“.
3. **Beitritt zu Wettbewerben:** Jeder Wettbewerb hat eine Teilnahmeregel: „Nur durch die Leitung“ (wie bisher), „Auf Anfrage“ oder „Offen für alle Mitglieder“. Mitglieder sehen unter „Wettbewerbe“ (`/organisation/`) alle Wettbewerbe ihrer Organisation, treten offenen bei, fragen an oder treten aus.
4. **Wettbewerbsleitung:** Im Wettbewerbsformular wählt der Org-Admin Teilnehmer als Leitung. Die Leitung verwaltet Teilnehmer und Anfragen ihres Wettbewerbs (`/organisation/wettbewerb/<id>/leitung/`), seine Saisons (Quizliga und Kickerliga) und sein Turnier; in der Quizliga ist sie zudem Schiedsrichter seiner Quizze. Org-Admins können weiterhin alles.
5. **Darstellung:** Unter „Verwaltung“ → „Darstellung“: Kurzname, Logo (höchstens 1 MB), Haupt- und Akzentfarbe. Logo und Kurzname stehen in der Navigationsleiste der Website (mit der Hauptfarbe unterstrichen) und über der Navigation der Kickerliga. Das Standard-Shirt der Avatare trägt in beiden Apps die Hauptfarbe und den Kurznamen statt des neongrünen noxt!-Shirts (die Standard-Hose bleibt).
6. **Protokoll:** „Verwaltung“ → „Protokoll“ (zuletzt 10 Einträge auch auf der Übersicht): Einladungen, Links, Beitritte, entfernte Mitglieder, Wettbewerbe und Teilnehmer, Anfragen, Rollenwechsel (aus dem Django-Admin), Darstellung; aus den Apps bestätigte/abgelehnte/gelöschte Quiz-Ergebnisse, gelöschte Kicker-Spiele, von Admins bestätigte abgelehnte Kicker-Ergebnisse, Spieltage, Saisons und Auslosungen.
7. **Wettbewerbsarten:** Liga mit Saisons (wie bisher) oder Turnier, nur in der Kickerliga (Quizze mit vielen Teams passen nicht in einen Turnierbaum). Turnier: feste Zweierteams, K.-o.-System oder Gruppenphase und danach K.-o.; gesetzt nach Rating, Freilose für die Besten. Gespielt wird mit normalen Spielen des Wettbewerbs, die zählen wie immer für Rating, XP und Badges; die Zuordnung zur Partie passiert automatisch.

### Einspielen

Wie gewohnt: `git pull` (buzzinga-website und kicker-app), `pip install -r requirements.txt` (bringt noxt-orgs 0.5 und noxt-avatars 1.5), `migrate`, `collectstatic`, Web-App neu laden. Keine Neuberechnung nötig.

Logos werden unter `MEDIA_ROOT/organizations/` gespeichert und unter `MEDIA_URL` ausgeliefert; auf PythonAnywhere muss `/media/` als statische Zuordnung eingerichtet sein (wie für die vorhandenen Uploads).

## 15. Einstellungen der Kickerliga und Startseite (umgesetzt)

**Kickerliga, pro Wettbewerb** (`/kicker/einstellungen/`, Leitung und Org-Admins; auch verlinkt unter „Verwaltung“):
- *Spiele pro Spieltag* (Standard 2, 0–8): so viele Spiele berechnet der automatische Spielplan höchstens pro Spieltag; individuell angesetzte Spiele zählen mit, 0 schaltet die Automatik ab.
- *Schussarten erfassen* (Standard an). Aus: Die Live-Erfassung fragt beim Tor nur „Tor“ oder „Eigentor“ (die Stange bleibt), andere Schussarten lehnt der Server ab. Auf den Seiten des Wettbewerbs entfallen die Skill-Kronen. Schuss-Skills und die Badge-Kategorie „Schüsse“ verschwinden aus Profil und Badge-Seite, sobald kein laufender Wettbewerb der Organisation mehr Schussarten erfasst (Rating, XP und Badges gelten für die ganze Organisation).

**Website:**
- `/` ist die Startseite: Apps der Organisation (Buzzinga immer, Kickerliga wenn freigeschaltet), „Wettbewerbe“ und für Org-Admins „Verwaltung“; Organisationswechsel oben rechts. Nach dem Anmelden und Abmelden geht es dorthin.
- Buzzinga liegt unter `/buzzinga/` (Start), `/buzzinga/spiele/…` (bisher `/gameFiles/…`) und `/buzzinga/quizliga/…` (bisher `/quizliga/…`). Die alten Adressen leiten dauerhaft weiter (308, Methode und Daten bleiben).
- In Buzzinga führt das Raster-Symbol oben rechts zurück zur Startseite, in der Kickerliga der Name der Organisation über der Navigation.
- Startseite und alle Seiten der Organisation (Wettbewerbe, Verwaltung, Einladungen, Beitritt, Leitung, Darstellung, Protokoll) haben ein eigenes, neutrales Layout aus noxt-orgs (ab 0.6): Logo, Name und Farbe der Organisation, Wechsler, „Start“, „Wettbewerbe“, „Verwaltung“, Abmelden – keine Buzzinga-Navigation. Die Saison-Verwaltung der Apps bleibt im Layout der jeweiligen App.
- Mealplanner und Rechnungen bleiben unter ihren bisherigen Adressen und erscheinen nicht auf der Startseite (keine Apps der Organisationen).

### Einspielen

`git pull` (buzzinga-website und kicker-app), `migrate`, `collectstatic`, Web-App neu laden. Keine neuen Pakete, keine Neuberechnung.
