# Plan: Neue Informationsarchitektur für Buzzinga

Stand: 26.12.2026 · betrifft `buzzinga-website` (Apps `gameFiles`, `quizliga`, `accounts`)

## 0. Entscheidungen und Stand

Entschieden (26.12.2026), alle Empfehlungen aus Abschnitt 6 angenommen:
- Bereiche heißen **Spielen · Quizliga · Erstellen · Offline**.
- Spielen geht **ohne Konto**; Ergebnisse speichern nur mit Konto.
- Single-Player-Runden bringen **keine XP/Geistesblitze** und zählen **nicht** ins Quiz-Rating; stattdessen globale Bestleistungen je Quiz.
- **Single-Player-MVP: Multiple Choice, Bilderquiz, Wer weiß mehr?, Sortieren** (Sortieren abweichend von der ursprünglichen Empfehlung schon im MVP).
- Bilderquiz mit **4 Antwortoptionen** statt Freitext; Freitext später.
- `/buzzinga/` bleibt eigene Startseite (2.4).
- Sichtbarkeit „nur meine Organisation“ später (Phase 4/5).

Stand: **Phase 1 umgesetzt** (Abschnitt 7), **Phase 2 umgesetzt** (Abschnitt 8), **Phase 3 umgesetzt** (Abschnitt 9), **Phase 4 umgesetzt** (Abschnitt 10).

## 0a. Ziel

Buzzinga bekommt vier Bereiche, in dieser Reihenfolge der Priorität:

| # | Bereich (Arbeitstitel) | Kurz | Heute |
|---|---|---|---|
| 1 | **Spielen** | Quizze direkt im Browser spielen, allein (Single Player) | gibt es nicht |
| 2 | **Quizliga** | Organisationen planen Quizabende, tragen Ergebnisse ein, sehen Ranglisten; später online Multiplayer | vorhanden, verteilt auf `/spiele/` und `/quizliga/` |
| 3 | **Erstellen** | eigene Quizze anlegen, verwalten, veröffentlichen | vorhanden, versteckt hinter dem Benutzernamen („Meine Inhalte“) |
| 4 | **Offline** | Windows-Spiel mit Buzzern: Installation, Anleitung, Downloads, Lösungen | vorhanden, verteilt auf „Spiele“, „Lösungen“, „Anleitung“, „Installer“ |

Die Priorität soll man der Seite ansehen: Reihenfolge in der Navigation, Größe der Einstiege auf der Startseite, und was ein Besucher ohne Anmeldung als Erstes tun kann.

## 1. Ausgangslage

### Navigation heute (`gameFiles/templates/index.html`)

```
Home · Spiele · Lösungen · Quizliga* · Anleitung · Installer      [Apps] [Org] [Wettbewerbe/Verwaltung] [<user>] [Abmelden]
                                                                   * nur wenn die Organisation Buzzinga freigeschaltet hat
```

Probleme:

- Die Navigation ist nach **Seiten** gebaut, nicht nach **Aufgaben**. Drei der sechs Punkte (Spiele, Lösungen, Installer) und die Anleitung gehören alle zum Offline-Spiel.
- „Spiele“ ist heute ein **Download-Katalog**. Nach dem Umbau wird „Spielen“ aber online spielen bedeuten. Das Wort muss frei werden.
- Erstellen ist der einzige Ort für eigene Inhalte, aber nur über den Benutzernamen erreichbar („Meine Inhalte“, `accounts:profile`). Ein Gast erfährt davon nur über einen Satz auf der Startseite.
- Die Quizliga ist über zwei URL-Bäume verteilt: Rangliste und Quiz-Ergebnisse unter `/buzzinga/spiele/` (`gameFiles:leaderboard`, `gameFiles:quiz-result-*`), alles andere unter `/buzzinga/quizliga/`. Die Aktiv-Markierung im Menü braucht deshalb Sonderregeln (`'/spiele/quiz/' in path`).
- Die Startseite `/buzzinga/` erklärt das Offline-Spiel („buzz! Controller“), nicht das, was künftig Priorität 1 ist.

### Was es schon gibt und wiederverwendet wird

- **Inhalte:** `GameType` (Spielart) → `Category` (aus Nutzersicht: *ein Quiz*) → `CategoryElement` (Frage, Bild, Sound, 10 Hinweise, Wer weiß mehr?, Sortieren). Sichtbarkeit über `Category.private` und `CategoryElement.private_new`, Schwierigkeit, `explicit`. Bilder tragen Urheber und Lizenz.
- **Bewertungen** je Quiz (`quizliga/services/reviews.py`, auf der Detailseite schon angezeigt).
- **Quizliga:** Saisons, Quizplan (`plan/neu/`), Ergebnisse mit Bestätigung, Teams & Tipps, Rating, Badges, Shop, Profil; alles pro Organisation.
- **Offline-Schnittstelle:** `gameFiles:quiz_results_api` und die Download-Views `*-download`. Das Windows-Programm und der Installer kennen diese Adressen; sie müssen stabil bleiben (oder per 308 umgeleitet werden, wie schon bei `/gameFiles/` → `/buzzinga/spiele/`).

## 2. Zielbild

### 2.1 Begriffe (einheitlich in der ganzen Oberfläche)

| Intern | In der Oberfläche |
|---|---|
| `Category` | **Quiz** |
| `CategoryElement` | **Frage** (bei Bildern/Sounds/Hinweisen ebenfalls „Frage“; nur im Editor spezifisch) |
| `GameType` | **Spielart** |
| `private=False` | **veröffentlicht** (statt „nicht privat“) |
| `QuizGameResult` | **Quizabend** bzw. **Ergebnis** (Quizliga) |

Heute steht „Kategorie“, „Quiz“ und „Spiel“ für dasselbe. Für die neue Navigation ist ein klares Wort wichtiger als jede andere Einzelmaßnahme.

### 2.2 Hauptnavigation

```
[Logo]  Spielen · Quizliga · Erstellen · Offline                 [Org ▾] [Avatar ▾ : Profil, Meine Quizze, Quizliga-Konto, Verwaltung, Abmelden]
```

- Vier Punkte statt sechs, in der Reihenfolge der Priorität.
- **Quizliga** ist **immer** sichtbar. Ohne Organisation mit Buzzinga führt sie auf eine Vorstellungsseite („Für Vereine, Firmen, Freundeskreise … Organisation anlegen“). Seit jeder Angemeldete eine Organisation gründen kann (Commit `aba9fe6`), ist das der natürliche Weg dorthin. Heute ist der Bereich für Gäste unsichtbar.
- Der Installer wandert aus der Hauptnavigation in den Bereich Offline.
- Rechts wird zusammengefasst: Organisation (Switcher wie heute) und ein **Benutzermenü** statt mehrerer einzelner Buttons (Wettbewerbe, Verwaltung, Benutzername, Abmelden).
- Mobil: unten eine feste Leiste mit den vier Bereichen (Spielen ist auf dem Handy der Hauptfall).

### 2.3 URL-Struktur

| Bereich | Neue Adresse | Inhalt | Alte Adresse (308) |
|---|---|---|---|
| Start | `/buzzinga/` | Einstieg, Spielen im Vordergrund | — |
| 1 Spielen | `/buzzinga/spielen/` | Katalog (alle veröffentlichten Quizze, Filter Spielart/Schwierigkeit/Bewertung) | `/buzzinga/spiele/`, `/buzzinga/spiele/categories/<gt>/` |
| | `/buzzinga/spielen/<quiz>/` | Quiz-Seite: **Spielen** (primär), Bestenliste, Bewertung, *Offline herunterladen* (sekundär) | `/buzzinga/spiele/<gt>/<id>/` |
| | `/buzzinga/spielen/<quiz>/runde/<id>/` | das Spiel selbst | neu |
| 2 Quizliga | `/buzzinga/quizliga/` | Übersicht der Organisation (nächster Quizabend, Rangliste-Ausschnitt, offene Bestätigungen) | — |
| | `/buzzinga/quizliga/rangliste/` | Rangliste | `/buzzinga/spiele/leaderboard/` |
| | `/buzzinga/quizliga/ergebnisse/…` | Ergebnisse eintragen, bestätigen | `/buzzinga/spiele/quiz/…` |
| | übrige `/buzzinga/quizliga/…` | wie heute (Plan, Saisons, Teams, Badges, Shop, Ich) | — |
| 3 Erstellen | `/buzzinga/erstellen/` | Meine Quizze (Entwürfe, veröffentlicht), „Neues Quiz“ | `accounts:profile` (Inhaltsteil) |
| | `/buzzinga/erstellen/<quiz>/` | Quiz-Editor: Fragen, Einstellungen, Probespiel, Veröffentlichen | `/buzzinga/spiele/*-create`, `*-edit/<pk>` |
| 4 Offline | `/buzzinga/offline/` | Was ist das, was brauche ich, Download Installer | — |
| | `/buzzinga/offline/anleitung/` | heutige Anleitung | `/buzzinga/spiele/instructions/` |
| | `/buzzinga/offline/loesungen/` | Lösungen nachschlagen | `/buzzinga/spiele/solution-form/`, `solution/…` |
| Technik | `/buzzinga/spiele/api/…`, `*-download/…` | **unverändert lassen** (Windows-Programm) | — |

Begründung für den Katalog unter „Spielen“: Es gibt nur **einen** Katalog. Ein Quiz ist dasselbe, ob man es online spielt oder für das Offline-Spiel herunterlädt; die Quiz-Seite bietet beides an, online zuerst. Ein zweiter Katalog unter „Offline“ würde Pflege und Bewertungen aufspalten. Der Offline-Bereich verlinkt auf den Katalog mit dem Filter „herunterladbar“.

### 2.4 Startseite `/buzzinga/`

Von oben nach unten:

1. **Hero „Jetzt spielen“**: ein empfohlenes Quiz (oder „Quiz des Tages“) mit großem Spielen-Button, darunter 4–6 Karten aus dem Katalog (neu, beliebt, am besten bewertet). Kein Login nötig.
2. **Quizliga**: für Mitglieder der nächste geplante Quizabend und die eigene Platzierung; für alle anderen ein Teaser mit „Organisation anlegen“.
3. **Erstellen**: „Eigenes Quiz bauen“ mit den Spielarten als Icons; für Angemeldete „Weiter bearbeiten: <letzter Entwurf>“.
4. **Offline**: kleine Karte „Quizabend mit Buzzern? Windows-Spiel herunterladen“.
5. Die YouTube-Videos rutschen ans Ende oder in den Offline-Bereich.

Die App-Übersicht unter `/` (`start.html`) bleibt; nur der Kartentext für Buzzinga ändert sich (z. B. „Quizze online spielen, eigene erstellen – und die Quizliga deiner Organisation“).

## 3. Die Bereiche im Einzelnen

### 3.1 Bereich 1: Spielen (Single Player, neu)

**Leitidee:** Aus den vorhandenen Inhalten ohne Zusatzaufwand für Autoren spielbare Runden machen.

Eignung der Spielarten für Single Player:

| Spielart | Online-Mechanik | Aufwand | Vorschlag MVP |
|---|---|---|---|
| Multiple Choice (`Question`) | 4 Antworten, Timer | gering | **ja** |
| Bilderquiz (`Image`) | Bild zeigen, 4 Antwortoptionen aus Lösungen *anderer* Fragen desselben Quiz | gering | **ja** |
| Wer weiß mehr? (`WhoKnowsMore`) | Freitext gegen die Antwortliste, Zeitlimit, „x von y gefunden“ | mittel (Tippfehler-Toleranz) | **ja**, passt ideal zu Single Player |
| Audioquiz (`Sound`) | wie Bilderquiz, mit Audio-Player | gering, aber Rechtefrage (s. u.) | später |
| Sortieren (`Sort`) | Elemente in die richtige Reihenfolge bringen (Details unten) | mittel | **ja** (entschieden) |
| 10 Hinweise (`Hints`) | Hinweise nacheinander aufdecken, weniger Hinweise = mehr Punkte; Freitext oder Auswahl | mittel | Phase 3 |

Antwortoptionen für Bild- und Audioquiz entstehen automatisch aus den Lösungen der anderen Fragen desselben Quiz (bei Bedarf derselben Schwierigkeit). So braucht kein Autor zusätzliche Daten.

**Sortieren im Detail:** Eine Frage (`Sort`) hat ein Referenzelement mit Wert und eine Liste `SortElement`. Angezeigt werden das Referenzelement (fest platziert, mit Wert) und die übrigen Elemente in zufälliger Reihenfolge; der Spieler ordnet sie ein (oben/unten gemäß `top_label`, `bottom_label`, `descending`). Bedienung: Drag & Drop am Rechner, auf dem Handy zusätzlich „antippen und Platz wählen“, weil Drag & Drop dort unzuverlässig ist. Punkte je Element an der richtigen Position (Variante: nach Anzahl vertauschter Paare, damit „fast richtig“ belohnt wird). Die Auflösung zeigt alle Werte mit `display`/`unit`. Gleiche Werte gelten als austauschbar.

**Wer weiß mehr? im Detail:** Freitext-Eingabe gegen `WhoKnowsMoreElement.answer` mit Toleranz für Groß-/Kleinschreibung, Akzente, Artikel und kleine Tippfehler (Abstand ≤ 1 bei kurzen, ≤ 2 bei langen Antworten). Zeitlimit je Frage, Anzeige „x von y gefunden“, am Ende die vollständige Liste mit den verpassten Antworten.

**Ablauf einer Runde:** Quiz wählen → Länge (10 / 20 / alle) und Schwierigkeit → Fragen nacheinander → Ergebnis mit Punkten, richtigen Lösungen, „Nochmal“ / „Anderes Quiz“ / „Bewerten“ / „Teilen“.

**Gäste und Angemeldete:** Spielen geht ohne Konto. Angemeldete bekommen gespeicherte Ergebnisse, persönliche Bestleistung und einen Platz in der Bestenliste des Quiz. Nach der ersten Gastrunde ein dezenter Hinweis „Anmelden, um dein Ergebnis zu speichern“.

**Technik (Empfehlung):**
- Neue App `play` mit den Modellen `PlayRound` (Quiz, Nutzer oder anonymer Schlüssel, Einstellungen, Start, Ende, Punkte) und `PlayAnswer` (Runde, Frage, Antwort, richtig, Zeit).
- **Der Server prüft die Antworten.** Der Client bekommt je Frage nur, was er anzeigen muss (Bild, Optionen), nicht die Lösung. Sonst sind Bestenlisten wertlos.
- Ablauf als kleine Zustandsmaschine auf dem Server (Runde → nächste Frage → Antwort → …). Dieselbe Maschine trägt später das Online-Multiplayer der Quizliga (3.2); dafür muss sie von Anfang an „mehrere Teilnehmer je Runde“ zulassen, auch wenn das MVP nur einen hat.
- Oberfläche: eine Seite mit wenig JavaScript (fetch auf eine JSON-API), mobil zuerst.
- Bestenliste je Quiz und gespielte Runden zählen als Beliebtheit für den Katalog.

**Abgrenzung zur Quizliga:** Single-Player-Runden zählen **nicht** ins Quiz-Rating der Organisation; das bleibt den echten Quizabenden vorbehalten. Ob es dafür XP oder Geistesblitze gibt, ist eine offene Frage (Abschnitt 6).

### 3.2 Bereich 2: Quizliga

Inhaltlich weitgehend fertig; der Umbau betrifft Struktur und Einstieg:

- Alle Quizliga-Seiten unter `/buzzinga/quizliga/`; Rangliste und Ergebnisse aus `gameFiles` dorthin verschieben (Views können bleiben, nur Routen und Namen wandern; alte Namen per Redirect).
- Neue **Übersichtsseite** als Einstieg: nächster geplanter Quizabend, offene Bestätigungen („2 Ergebnisse warten auf dich“), Top 5 der Rangliste, laufende Saison.
- Unternavigation (`quizliga_tags.NAV`) nach Aufgaben gruppieren: **Übersicht · Quizabende** (Plan + Ergebnisse) **· Rangliste · Saisons · Teams & Tipps · Ich** (Profil, Badges, Shop). Heute sind es sieben gleichrangige Punkte.
- „Ergebnis eintragen“ als klar sichtbarer Button auf der Übersicht.
- Vorstellungsseite für Nicht-Mitglieder (siehe 2.2).
- **Später: online Multiplayer.** Ein geplanter Quizabend bekommt „Online durchführen“: Quizmaster startet, Spieler treten mit Code/Link bei, Ergebnis wird am Ende automatisch als `QuizGameResult` eingetragen (Status bestätigt, da vom System gemessen). Technisch: Zustandsmaschine aus 3.1 plus Echtzeitkanal (Django Channels über das schon vorhandene `asgi.py`, oder für den Anfang Polling).

### 3.3 Bereich 3: Erstellen

- Eigene Seite **„Meine Quizze“** statt der Tabelle im Profil: Karten je Quiz mit Status (Entwurf / veröffentlicht), Anzahl Fragen, Bewertung, Anzahl Online-Runden.
- **Quiz-Editor** als eine Seite je Quiz: oben Name, Spielart, Beschreibung; darunter die Fragen als Liste mit „Frage hinzufügen“. Heute gibt es je Spielart eigene Create-/Edit-Views mit eigener Seite; die bleiben technisch, werden aber aus dem Editor heraus (Modal oder Unterseite mit Rücksprung) aufgerufen.
- **Veröffentlichen** als bewusster Schritt mit Prüfung: Mindestzahl Fragen (z. B. 10), Lizenzangaben bei Bildern vollständig, Beschreibung vorhanden. Der heutige Haken „Privat“ an Quiz und einzelner Frage wird zu: Quiz = Entwurf/veröffentlicht; einzelne Frage = „ausgeblendet“ (selten gebraucht, daher nur im Detail).
- **Probespielen**: Button im Editor startet eine Runde aus 3.1 im Vorschau-Modus (auch für Entwürfe, nur für den Autor). Das verbindet Bereich 3 direkt mit Bereich 1.
- Später: Sichtbarkeit „nur meine Organisation“ (für Quizabende der Liga), Kopieren eines fremden Quiz als Vorlage.

### 3.4 Bereich 4: Offline

Eine Landingpage, die alles zum Windows-Spiel bündelt:

1. Was ist das? (Quizmaster + bis zu vier Spieler/Teams mit Buzzern, Video)
2. Was brauche ich? (Windows, Buzz!-Controller)
3. **Installer herunterladen** (der eine große Button)
4. Quizze besorgen → Link in den Katalog mit Filter, Erklärung der Ordnerstruktur
5. Anleitung (bisherige Accordion-Seite)
6. **Lösungen nachschlagen** (bisherige Seite „Lösungen“, die das Offline-Spiel referenziert)
7. Ergebnisse in die Quizliga eintragen → Link in Bereich 2

## 4. Umsetzung in Phasen

Jede Phase ist für sich auslieferbar; die Seite ist nach jeder Phase konsistent.

| Phase | Inhalt | Ergebnis für Nutzer |
|---|---|---|
| **1 Struktur** | Neue Navigation (4 Bereiche + Benutzermenü), neue URLs mit 308-Redirects, Offline-Landingpage (Anleitung, Installer, Lösungen umgezogen), Quizliga-Routen konsolidiert + Übersichtsseite, „Meine Quizze“ als eigene Seite, Begriffe vereinheitlicht. „Spielen“ zeigt den Katalog (vorerst mit Download als einziger Aktion und Hinweis „Online spielen: bald“). | aufgeräumte Seite, noch keine neue Funktion |
| **2 Spielen-MVP** | App `play`, Multiple Choice + Bilderquiz + Wer weiß mehr? + Sortieren, Gäste erlaubt, Ergebnisseite, Speichern für Angemeldete. Startseite mit Hero „Jetzt spielen“. | Priorität 1 ist live |
| **3 Spielen ausbauen** | Bestenlisten je Quiz, 10 Hinweise, ggf. Audioquiz, Quiz des Tages, Teilen-Link, Katalog nach Beliebtheit | Wiederkehr-Gründe |
| **4 Erstellen ausbauen** | Quiz-Editor auf einer Seite, Veröffentlichen mit Prüfung, Probespielen | mehr und bessere Inhalte für Bereich 1 |
| **5 Online-Multiplayer** | Quizabend der Quizliga online durchführen, Ergebnis automatisch eintragen | Bereich 2 vollständig |

Phase 1 vor Phase 2, weil das MVP einen Ort in der Navigation braucht und das Wort „Spiele“ heute belegt ist. Phase 1 ist überwiegend Templates, URLs und Redirects, also klein und risikoarm.

## 5. Risiken

| Risiko | Gegenmaßnahme |
|---|---|
| Windows-Programm/Installer ruft alte Adressen auf (`api/quiz-results`, Downloads, `/media/installer/…`) | Diese Routen nicht verschieben; alle anderen alten Adressen per 308 umleiten (Muster `start.legacy_redirect`), Test je alter URL |
| **Rechte an Bildern und Audios**: Herunterladen für den privaten Quizabend ist etwas anderes als öffentliches Abspielen auf der Website. Songausschnitte und Promi-Fotos sind kritisch. | Online nur Inhalte mit freier Lizenz bzw. eigene Fotos; Urheber und Lizenz in der Runde anzeigen; Audioquiz online erst nach Klärung; im Editor Lizenzfeld Pflicht für Veröffentlichung |
| Lösungen im Browser einsehbar → Bestenlisten manipulierbar | Server prüft Antworten (3.1) |
| Explizite Inhalte (`explicit`) für Gäste | standardmäßig ausgeblendet, Filter nur für Angemeldete |
| Bestehende Tests referenzieren URL-Namen (`gameFiles:leaderboard` u. a.) | Namen beim Umzug als Alias behalten oder Tests in derselben Änderung anpassen |
| Begriffsumstellung „Kategorie“ → „Quiz“ halb erledigt | in Phase 1 alle Templates in einem Durchgang |

## 6. Offene Fragen (mit Empfehlung)

Alle am 26.12.2026 wie empfohlen entschieden (Abschnitt 0); bei Frage 5 kommt Sortieren dazu.

1. **Namen der Bereiche** – „Spielen · Quizliga · Erstellen · Offline“? Alternativen: „Quizze“, „Studio“, „Quizabend (offline)“. *Empfehlung:* Verben für Aktionen (Spielen, Erstellen), Eigennamen für Produkte (Quizliga), „Offline“ als klarer Gegensatz zu online.
2. **Gäste im Single Player** – ohne Konto spielen? *Empfehlung:* ja, Speichern nur mit Konto.
3. **Belohnung im Single Player** – XP/Geistesblitze für Online-Runden? Die Quizliga rechnet pro Organisation, Single Player ist organisationslos. *Empfehlung:* zunächst nein; eigene, globale Erfolge/Bestleistungen. Später ggf. ein kleiner Bonus in der aktiven Organisation.
4. **Zählen Single-Player-Runden ins Quiz-Rating?** *Empfehlung:* nein.
5. **Welche Spielarten im MVP?** *Empfehlung:* Multiple Choice, Bilderquiz, Wer weiß mehr?
6. **Freitext oder Auswahl** bei Bilder-/Hinweisquiz? *Empfehlung:* Auswahl (4 Optionen) im MVP, Freitext mit Tippfehler-Toleranz als Option später.
7. **Bleibt `/buzzinga/` die Startseite des Spielen-Bereichs**, oder wird `/buzzinga/spielen/` direkt der Einstieg? *Empfehlung:* eigene Startseite wie in 2.4, weil sie auch Quizliga und Erstellen anteasern soll.
8. **Quizze nur für die eigene Organisation** (Sichtbarkeit zwischen privat und öffentlich) – jetzt oder später? *Empfehlung:* später (Phase 4/5), Datenmodell aber in Phase 4 schon vorsehen.

## 7. Phase 1: umgesetzt (27.12.2026)

- **Navigation** (`gameFiles/templates/index.html`): Spielen · Quizliga · Erstellen · Offline, rechts App-Übersicht, Organisation und ein Benutzermenü (Quizliga-Profil, Meine Quizze, Konto und alle Fragen, Wettbewerbe bzw. Verwaltung, Abmelden). Auf dem Handy eine Leiste mit den vier Bereichen unten. Der aktive Bereich kommt aus `{% buzzinga_area %}` (`gameFiles/templatetags/gameFiles_tags.py`) nach URL-Namespace.
- **URLs** (`gameFiles/area_urls.py`, `quizliga/urls.py`): `play` unter `/buzzinga/spielen/`, `create` unter `/buzzinga/erstellen/`, `offline` unter `/buzzinga/offline/`; Rangliste und Quizabende unter `/buzzinga/quizliga/` (`quizliga:leaderboard`, `quizliga:result…`, Liste jetzt `quizabende/`). Alle alten Adressen antworten mit 308 (`start.moved`). Unverändert unter `/buzzinga/spiele/`: API, Downloads, Editoren, Autocomplete.
- **Startseite**: die vier Bereiche, Spielen groß mit den neuesten Quizzen und Spielarten.
- **Spielen**: ein Katalog mit Filter nach Spielart und Suche (statt Spielarten → Kategorien); Quiz-Seite mit „Online spielen (bald)“ und „Für Offline herunterladen“. Entwürfe (`private`) sieht nur ihr Autor (und Staff), sonst 404.
- **Quizliga**: Übersichtsseite (nächste eingeteilte Teams, Zu erledigen, eigenes Rating, Top 5, letzte Quizabende, „Ergebnis eintragen“); für Gäste und Personen ohne Quizliga eine Vorstellungsseite. Unternavigation: Übersicht · Quizabende · Rangliste · Saisons · Teams & Tipps · Ich (Badges und Shop über „Ich“).
- **Erstellen**: „Meine Quizze“ als Karten mit Status, Fragenzahl, Bewertung und „+ Frage“ (wählt das Quiz im Formular vor, nur eigene); nach dem Speichern geht es dorthin zurück. Für Gäste eine Vorstellungsseite.
- **Offline**: Landingpage mit fünf Schritten (Ausstattung, Installer, Quizze, Anleitung/Lösungen, Ergebnis in die Quizliga); Anleitung und Lösungen hängen darunter.
- **Begriffe**: „Kategorie“ heißt in der Oberfläche „Quiz“ (Formulare, Tabellen, Anleitung, Badge-Texte; Badge-Schlüssel unverändert). Modelle und `verbose_name` blieben, damit keine Migration nötig ist.
- Tests: `gameFiles/tests/test_areas.py`; bestehende Tests auf die neuen URL-Namen umgestellt.

Bewusst noch nicht in Phase 1:
- Die Editoren liegen weiter unter `/buzzinga/spiele/…-create|-edit` (Umzug mit dem Quiz-Editor in Phase 4).
- Veröffentlichen bleibt bei der Redaktion (Recht `gameFiles.can_change_private`); der Schritt „Veröffentlichen mit Prüfung“ kommt in Phase 4.
- Beobachtet, nicht geändert: In `category_detail` zeigt Spielart 1 auf `sound-download` und 2 auf `image-download`, `Category.get_related_objects` ordnet 1 aber Bildern und 2 Sounds zu. Bitte mit den Spielart-IDs auf dem Server abgleichen.

### Einspielen

Keine Migration. Nach dem Deploy einmal prüfen: `/buzzinga/spiele/leaderboard/` leitet auf `/buzzinga/quizliga/rangliste/` um, und das Windows-Spiel lädt Ergebnisse weiter über `/buzzinga/spiele/api/quiz-results/`.

## 8. Phase 2: Spielen-MVP umgesetzt (27.12.2026)

Online spielen, allein, ohne Konto: **Multiple Choice, Bilderquiz, Wer weiß mehr?, Sortieren**.

- **Ablauf:** Quiz-Seite → Länge wählen (z. B. 10/20/alle Fragen, 1/3/alle Listen, 3/5/alle Runden; nur was das Quiz hergibt) → „Jetzt spielen“ → Fragen nacheinander → Ergebnisseite mit Prozent, Punkten, allen Antworten, „Nochmal“ und „Anderes Quiz“.
- **Server als Schiedsrichter** (`gameFiles/services/play.py`): wählt und mischt die Fragen, merkt sich je Frage, was angezeigt wurde, und prüft die Antworten. Der Browser bekommt keine Lösung vor seiner Antwort; die Zeit wird auf dem Server gemessen (3 Sekunden Kulanz).
- **Spielarten:**
  - Multiple Choice: Lösung + drei falsche Optionen gemischt, 20 Sekunden.
  - Bilderquiz: vier Optionen aus den Lösungen anderer Bilder desselben Quiz (braucht mindestens zwei Bilder), Urheber und Lizenz unter dem Bild, 20 Sekunden.
  - Wer weiß mehr?: Freitext, Groß-/Kleinschreibung, Akzente, Satzzeichen, Artikel und Zusätze in Klammern egal, Tippfehler bis 1 (bis 7 Buchstaben) bzw. 2 (länger), Wörter bis 3 Buchstaben exakt. Zeit 30 s + 6 s je Antwort (60–300 s). Punkte nach Anteil gefundener Antworten.
  - Sortieren: Referenz mit Wert, die anderen gemischt; Ziehen am Griff (Maus und Touch) oder Pfeiltasten. Punkte nach dem Anteil richtig geordneter Paare, gleiche Werte gelten als austauschbar.
- **Je Frage 10 Punkte**; Ergebnis in Prozent.
- **Gäste:** Runde gehört dem Browser (Sitzung), wird nach 30 Tagen gelöscht; wer sich danach im selben Browser anmeldet, bekommt sie ins Konto. Explizite Fragen nur für Angemeldete.
- **Angemeldete:** Runden gespeichert, Bestleistung je Quiz auf Quiz- und Ergebnisseite.
- **Entwürfe** kann ihr Autor schon spielen (Probespiel, inklusive unveröffentlichter Fragen).
- **Startseite:** Hero „Jetzt spielen“ mit dem meistgespielten Quiz der letzten 30 Tage (sonst dem neuesten spielbaren). **Katalog:** Markierung „online“ und Filter „Online spielbar“.
- Audioquiz und 10 Hinweise zeigen weiter „gibt es online noch nicht“.
- Datenschutzerklärung um gespeicherte Runden und das Sitzungs-Cookie für Gäste ergänzt.

Technisch: Modelle `PlayRound` und `PlayAnswer` in `gameFiles` (Migration `0024_play_rounds`), abweichend vom Plan keine eigene App `play` – so braucht der Server keine Änderung an `INSTALLED_APPS`. Views `gameFiles/play_views.py`, Oberfläche `gameFiles/static/js/play.js` (ohne Bibliotheken), Templates `play_round.html`, `play_result.html`. URLs unter `/buzzinga/spielen/`: `<quiz>/start/`, `runde/<token>/`, `runde/<token>/frage/`, `runde/<token>/antwort/`. Runden im Admin unter „Online-Runden“. Tests: `gameFiles/tests/test_play.py`.

Offen für Phase 3: Bestenliste je Quiz (die Daten sind da), 10 Hinweise, Audioquiz (nach Klärung der Rechte), Quiz des Tages, Teilen.

### Einspielen

```bash
python manage.py migrate
python manage.py collectstatic --noinput
```

`collectstatic`, weil `gameFiles/static/js/play.js` neu ist und `custom.css` sich geändert hat.

## 9. Phase 3: Spielen ausgebaut (27.12.2026)

- **10 Hinweise online:** Hinweise einzeln aufdecken (Knopf oder Taste H), vier Antworten zur Wahl wie beim Bilderquiz (aus den anderen Begriffen des Quiz, mindestens zwei nötig). Mit dem ersten Hinweis gibt es 10 Punkte, je weiterem Hinweis einen weniger (bei 10 Hinweisen bis 1 Punkt), falsch 0. 120 Sekunden je Begriff. Der Browser bekommt nur die schon aufgedeckten Hinweise.
- **Bestenliste je Quiz** (Quiz-Seite und Ergebnisseite, Top 10, die eigene Zeile hervorgehoben, eigener Platz auch außerhalb der Top 10): beste Runde je angemeldeter Person, nach Prozent, dann mehr Fragen, dann kürzerer Zeit. Es zählen nur Runden ab der kürzesten angebotenen Länge (z. B. 10 Fragen, bei kleineren Quizzen alle), damit kurze Runden mit 100 % nicht vorne stehen. Angezeigt wird der Anzeigename der Quizliga, sonst der Benutzername. Entwürfe haben keine Bestenliste. Entschieden (27.12.2026): Die Bestenliste ist für alle sichtbar, auch für Gäste. Den Anzeigenamen kann jeder Angemeldete im Konto festlegen (Benutzermenü → „Konto und alle Fragen“, `accounts:display-name`), nicht mehr nur in der Quizliga.
- **Quiz des Tages** auf der Startseite (statt „meistgespielt“): für alle am selben Tag dasselbe spielbare Quiz, aus einem Hash des Datums gewählt, eine Stunde im Cache; dazu Rekord und eigene Bestleistung.
- **Teilen** auf der Ergebnisseite: Teilen-Menü des Geräts, sonst wird Text und Link zum Quiz kopiert.
- **Katalog:** Sortierung Neu / Beliebt (abgeschlossene Runden) / A–Z, „x-mal gespielt“ an den Karten.
- Audioquiz bleibt offline, bis die Rechte an den Sounds geklärt sind (Abschnitt 5).

Keine Migration. Tests in `gameFiles/tests/test_play.py` (`HintTests`, `LeaderboardTests`, `QuizOfTheDayTests`).

### Einspielen

```bash
python manage.py collectstatic --noinput
```

(`play.js` und `custom.css` haben sich geändert.)

## 10. Phase 4: Erstellen ausgebaut (27.12.2026)

- **Quiz-Editor** unter `/buzzinga/erstellen/<quiz>/` (`create:editor`): Status, alle Fragen mit Kurzinfo (Frage, Bild-Vorschau, Antworten, Elemente), Sichtbarkeit, Bearbeiten/Löschen je Frage, „Frage hinzufügen“, Einstellungen, Ansehen, Quiz löschen. Nach Anlegen, Bearbeiten oder Löschen geht es dorthin zurück. „Meine Quizze“, Quiz-Seite und Startseite führen in den Editor.
- **Prüfliste** (`gameFiles/services/editor.py`): Beschreibung ab 10 Zeichen; mindestens 5 Fragen (Bilder, Sounds, Multiple Choice), 3 Begriffe (10 Hinweise), 1 Liste bzw. Runde; je Bild Datei, Urheber und Lizenz; vier verschiedene Antworten je Multiple-Choice-Frage; mindestens 5 Antworten je Liste; mindestens 3 Elemente je Sortier-Runde.
- **Veröffentlichen bleibt bei der Redaktion** (Recht `gameFiles.can_change_private` oder Staff), mit klarem Ablauf:
  - Autorinnen und Autoren reichen ein, sobald die Prüfliste grün ist (`Category.review_requested_at`), und können zurückziehen.
  - Die Redaktion sieht alles Eingereichte unter `/buzzinga/erstellen/pruefen/`, veröffentlicht ein Quiz samt Fragen mit einem Klick, gibt neue Fragen frei, blendet einzelne aus, zieht ein Quiz zurück oder lehnt eine Einreichung ab.
  - Neue Fragen in einem veröffentlichten Quiz und Änderungen an veröffentlichten Fragen durch jemanden außerhalb der Redaktion werden automatisch eingereicht und sind bis zur Freigabe unsichtbar.
- **Probespielen** im Editor: für Autor und Redaktion mit allen Fragen, auch den unsichtbaren; Probe-Runden (`PlayRound.preview`) zählen nicht für Bestenliste, Bestleistung und Statistik. Runden in Entwürfen sind immer Probespiele.
- **Sicherheitslücke geschlossen:** Bisher konnte jeder Angemeldete über die Adressen `…-edit/<id>` und `…-delete/<id>` fremde Quizze und Fragen ändern oder löschen, und Fragen in fremde Entwürfe legen. Jetzt: Quiz nur Autor und Redaktion, Frage zusätzlich wer sie angelegt hat; sonst 404. Neue Fragen nur in eigene oder veröffentlichte Quizze.
- Bewusst nicht gemacht: Die Formulare für einzelne Fragen bleiben unter `/buzzinga/spiele/…-create|-edit|-delete`. Ein Umzug hätte viele Verweise (auch der Fragen-Tabelle im Konto) geändert, ohne dass Nutzer etwas davon merken; sie gehören in der Navigation schon zum Bereich Erstellen.

Migration `0025_review_and_preview`. Tests: `gameFiles/tests/test_editor.py`.

### Einspielen

```bash
python manage.py migrate
python manage.py collectstatic --noinput
```

Wer veröffentlichen darf, steuert weiter das Recht „Can change private status of categories and elements“ im Admin (Benutzer oder Gruppe).

## 11. Nachträge (27.12.2026)

- **Wer weiß mehr?:** ein Raster mit einer leeren Kachel je möglicher Lösung; jede richtige Antwort füllt die nächste freie Kachel (in der Reihenfolge des Findens, damit die Position nichts verrät). Beim Auflösen erscheinen die verpassten Lösungen grau in den übrigen Kacheln.
- **10 Hinweise:** Beschreibung des Quiz über dem Spiel, rechts ein Kasten „So geht's“ mit den Regeln (auf dem Handy unter dem Spiel).
- **Bearbeiten nur durch den Ersteller:** Ein Quiz ändern, seine Einstellungen, seine Fragen und das Löschen sind nur für die Person, die es angelegt hat (eine beigesteuerte Frage zusätzlich für ihre Autorin bzw. ihren Autor). Die Redaktion kann fremde Quizze nicht mehr inhaltlich ändern, behält aber im Editor die Prüf-Aufgaben: ansehen, probespielen, veröffentlichen, Fragen freigeben oder ausblenden, zurückziehen, Einreichung ablehnen. Im Django-Admin kann der Superuser weiterhin alles ändern.

## 12. Phase 5a: Live-Quiz in der Quizliga (27.12.2026)

Erster Schritt zu Quizabenden online: **„Wer weiß mehr?“** und **„Sortieren“** live, nach den Regeln des Buzzinga-Spiels (Repo `S73FF3N/buzzinga`, `whoknowsmore_quiz.py` und `sort_quiz.py`). Die Teams sitzen im selben Raum und sagen dem Quizmaster ihre Antworten; **nur der Quizmaster gibt ein.** Eingaben der Spieler per App kommen bewusst erst in einer späteren Phase.

- **Start** (`/buzzinga/quizliga/live/neu/`, Knopf „Live-Quiz starten“ in Übersicht und Quizabende, „Live spielen“ bei festgelegten Teams): Quiz (veröffentlicht oder eigener Entwurf), Wettbewerb, Punkte zum Sieg, 2–8 Teams in Spielreihenfolge. Teams aus einem Plan werden übernommen. Es gelten dieselben Regeln wie beim Eintragen: Der Quizmaster spielt nicht mit, niemand steht in zwei Teams und alle nehmen am Wettbewerb teil.
- **Quizmaster-Seite** (`live/<token>/`): Bei „Wer weiß mehr?“ alle Antworten als nummerierte Kacheln, ein Klick heißt „genannt“. Beim Sortieren erst das Element und dann den Platz anklicken; die Website prüft die Reihenfolge selbst. Dazu die Knöpfe „Falsch / keine Antwort“, „Rückgängig“ (bis zu 20 Schritte), „Nächste Runde“, „Quiz hier beenden“ und „Quiz abbrechen“. Tasten wie im Spiel: Nummer + Enter, F, Z, Enter.
- **Anzeige** (`live/<token>/anzeige/`, für Beamer oder Fernseher, mit Vollbild): Spielstand, wer dran ist, Uhr (30 s bzw. 20 s) und die gefundenen Antworten. Sie füllt genau das Fenster, ohne Navigation und ohne Scrollen: Spielfeld und Teamliste werden so skaliert, dass alles sichtbar ist. Lange Listen werden kleiner, auf großen Bildschirmen wird alles größer (bis 2×). Im Hochformat stehen die Teams oben. Lösungen und Werte erscheinen erst, wenn die Runde vorbei ist. Sie fragt jede Sekunde nach dem Stand, ohne WebSockets, und läuft deshalb auch auf PythonAnywhere.
- **Regeln:** Reihum ist ein Team dran. Richtig: Das nächste Team ist dran. Falsch oder keine Antwort: Das Team ist für diese Runde raus. Das letzte verbliebene Team bekommt 1 Punkt; ist alles gefunden bzw. sortiert, bekommen ihn alle, die noch drin sind. Wie im Spiel läuft die Uhr nur zur Anzeige, der Quizmaster entscheidet. Das Quiz endet bei den Punkten zum Sieg oder nach der letzten Runde.
- **Ergebnis:** Am Ende wird automatisch ein `QuizGameResult` mit Teams und Punkten eingetragen. Quizmaster und Eintragender ist der Quizmaster, deshalb ist es sofort bestätigt. Rating, XP und Badges rechnen wie gewohnt neu. Bei Teams aus einem Plan werden die Tipps abgerechnet.
- Unter jedem Teamnamen stehen seine Spieler (Anzeigenamen), auf der Quizmaster-Seite, der Anzeige und in der Endwertung.
- In der Übersicht steht „Läuft gerade“ mit dem Link zur Anzeige (für den Quizmaster auch „weiter leiten“).

Code: Modell `quizliga.LiveGame` (Migration `quizliga/0013_live_game`), Regeln in `quizliga/services/live.py`, Seiten in `quizliga/live_views.py`, `gameFiles/static/js/live.js`. Tests: `quizliga/tests/test_live.py`.

Nächste Schritte: weitere Spielarten (Multiple Choice, Bilderquiz, 10 Hinweise) live, danach Antworten der Spieler per Handy.

## 13. Bestätigungsdialoge als Modals (27.12.2026)

Alle Rückfragen („… löschen?“, „Tippen?“, „Kaufen?“, „Quiz abbrechen?“ usw.) erscheinen als Modal statt als Browser-Dialog. Das Modal sieht überall gleich aus und hat auf dem Handy große Knöpfe nebeneinander.

- `gameFiles/static/js/confirm.js`, in `index.html` eingebunden. In Vorlagen: `data-confirm="Frage"` an einem Formular (vor dem Absenden, egal mit welchem Knopf) oder an einem Knopf bzw. Link. Optional sind `data-confirm-label` (Text des Bestätigungsknopfs) und `data-confirm-danger` (rot). Im JavaScript: `bzConfirm(text, {label, danger}).then(ok => …)`.
- Bestätigt wird das Formular mit genau dem Knopf gesendet, der gedrückt wurde.
- Seiten des Pakets noxt-orgs (z. B. „Mitglied entfernen“) laden das Skript über `templates/organizations/base.html`. Ihre `return confirm('…')`-Aufrufe werden beim Laden umgestellt. Fragen auf „löschen/entfernen/absagen/abbrechen/zurückziehen/ablehnen?“ bekommen ohne eigene Beschriftung den passenden roten Knopf.
- Ohne Bootstrap fällt das Skript auf den Browser-Dialog zurück.
- Ein Test (`gameFiles/tests/test_confirm.py`) stellt sicher, dass Vorlagen und Spiel-Skripte kein `confirm()` mehr enthalten.
