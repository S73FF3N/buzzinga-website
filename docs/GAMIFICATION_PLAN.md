# Gamification für Buzzinga: Umsetzungsplan

Stand: 22.12.2026 · Grundlage: `buzzinga-website@532eb39`, `kicker@993af56`

Ziel: Die Quizrunden auf der Buzzinga-Website bekommen eine Gamification nach dem Vorbild der Kickerliga (Rating, Badges, Ingame-Währung, Avatare mit Shop, Saisons) und zusätzlich ein Sterne-Bewertungssystem für gespielte Quizze. Kicker und Buzzinga bleiben eigenständige Bereiche, nutzen aber dieselben Benutzerkonten. Wo es sinnvoll ist, teilen sie sich etwas.

---

## 1. Ausgangslage

### Buzzinga heute
- Django 5.2. Apps: `gameFiles` (Spielinhalte, Rangliste) und `accounts`. Die Kickerliga, `mealplanner` und `invoices` werden als eigene Repos in dasselbe Projekt eingebunden (`settings.py` liegt nicht im Repo).
- Ein gespieltes Quiz ist ein **`QuizGameResult`**: Spielart, Kategorie (**Freitext**), Datum, Wettbewerb (`auth.Group`), Quizmaster, **genau 4 Teams** als M2M auf `User` mit Punkten. Eingetragen wird über das Formular auf der Ranglistenseite, ohne Bestätigung, ohne Bearbeiten und ohne Ergebnisseite.
- Die Rangliste (`leaderboard_view`) rechnet bei jedem Aufruf alles neu: normierte Punkte (0–10 je Quiz), Siege, Moderationen, Sieg- und Teilnahmeserie, dazu Krone, Host-, Serien- und Teilnahme-Award. Das sind schon erste Gamification-Ansätze, auf denen wir aufbauen können.
- Es gibt einen Zufalls-Teamgenerator (`RandomTeamAssignmentForm`) mit lustigen Teamnamen.
- Gespielt wird im **Buzzinga-Spiel** (Windows-Installer). Es liest die Inhalte von der Website, meldet aber keine Ergebnisse zurück.

### Was die Kickerliga mitbringt (Vorlage)
| Baustein | Umsetzung im Kicker | übertragbar? |
|---|---|---|
| Rating | OpenSkill (Plackett-Luce), `1000 + 40·(μ − 3σ)`, komplett aus der Historie neu berechnet, Torabstand-Faktor, Erklärseite | **Ja**. Plackett-Luce kann von Haus aus mehr als 2 Teams und unterschiedliche Teamgrößen, passt also gut zu Quizzen mit bis zu 4 Teams. |
| XP/Level | 1–50, Titel, abgeleitet | Ja, mit eigenen Titeln |
| Badges | 86 Stück, 3 Seltenheiten, Mehrfach-, geheime und private Badges, Katalog in `gamification.py`, Vergabe durch Abspielen der Historie (`progress.py`) | Konzept 1:1, Katalog neu |
| Währung | Kickcoins: abgeleitete `CoinEntry` + feste `CoinTransaction`. Kontostand = Summe aus beidem | Konzept 1:1 |
| Avatar & Shop | SVG-Baukasten (`avatar*.py`), `Player.avatar`/`cosmetics` als JSON, Shop mit Outfits, Rahmen, Hintergründen, Spruch, Namensfarbe, Freischaltungen | **Teilen** (siehe Abschnitt 2) |
| Saisons | `Season` (Start, Ende, Mindestspiele), Saisonwertung ab 1000, Podest, Titel „Meister <Saison>“ | Ja |
| Bestätigung | Gegnerteam bestätigt nachgetragene Ergebnisse | Ja, in vereinfachter Form (Quizmaster als Schiedsrichter) |
| Matchmaker, Prognosen | faire Teams aus Ratings, Prognose-Check | **Ja**, ersetzt den Zufallsgenerator |
| Einsätze/Tippspiel/Kopfgeld | `wagers.py` | Später, optional |

---

## 2. Architektur: eigenständig, aber verbunden

### Grundsatz
**Pro Bereich eigene Wertung, eigene Währung, eigene Badges. Gemeinsam sind nur die Identität und das Aussehen der Person.**

```
                ┌──────────────── auth.User (gemeinsam) ────────────────┐
                │                                                         │
      ┌─────────▼─────────┐     ┌──────────────────────┐     ┌───────────▼───────────┐
      │  kicker (Repo)    │     │  avatars (NEU, Repo) │     │  quizliga (NEU, App   │
      │  Player, Rating,  │────▶│  Look, Garderobe,    │◀────│  in buzzinga-website) │
      │  Kickcoins, Shop  │     │  Renderer, Katalog-  │     │  Rating, Geistes-     │
      │                   │     │  Registry            │     │  blitze, Shop, Sterne │
      └───────────────────┘     └──────────────────────┘     └───────────────────────┘
```

### 2.1 Neue App `quizliga` (im Repo buzzinga-website)
- Sie liegt im Repo buzzinga-website, weil `QuizGameResult` dort lebt, und hängt nur an `gameFiles`, `auth` und `avatars`.
- **Kein Import aus `kicker`.** Funktionen, die beide brauchen (Rating-Formeln, Bestätigungs-Modal), werden kopiert und angepasst, nicht geteilt. So bleiben die beiden Bereiche unabhängig deploybar.
- Gleiche Prinzipien wie im Kicker:
  - Quelldaten sind Quizergebnisse, Bewertungen und Käufe. Alles andere (Ratings, XP, Badges, verdiente Coins) ist abgeleitet und wird von `manage.py quizliga_recompute` neu gebaut.
  - Korrekturen im Admin wirken dadurch automatisch auf alles.

### 2.2 Geteilte App `avatars` (neues kleines Repo, z. B. `noxt-avatars`)
Die Avatar-Zeichnung (`avatar.py`, `avatar_body.py`, `avatar_accessories.py`, `avatar_animals.py`, rund 1.400 Zeilen) wandert aus dem Kicker in eine neutrale App. Beide Bereiche binden sie ein.

**Empfohlenes Modell: „Ein Gesicht, zwei Outfits, ein Kleiderschrank“**
- **Look** (Frisur, Haut, Augen, Gesicht, Statur, Tierform) gilt **einmal pro Person**. Wer im Kicker schon einen Avatar gebaut hat, ist in Buzzinga sofort wiederzuerkennen. Das ist die wichtigste Synergie.
- **Outfit, Rahmen, Hintergrund** gelten **pro Bereich** (`context = "kicker" | "buzzinga"`). Man kann im Kicker das Trikot tragen und im Quiz den Doktorhut.
- **Kleiderschrank**: Gekaufte Teile gehören der Person und lassen sich in beiden Bereichen anziehen. Kaufen kann man ein Teil aber nur im Shop seines Bereichs mit dessen Währung. Bereichstypische Teile (Kickerliga-Trikot, Quizmaster-Sakko) gibt es nur im jeweiligen Shop.
- Spitzname und Namensfarbe: Der Spitzname wird gemeinsam geführt. Die Namensfarbe zählt als Shop-Artikel und ist damit ebenfalls „einmal kaufen, überall nutzen“.

Modelle in `avatars`:
```python
class AvatarProfile(Model):      # 1:1 zu User
    user, nickname, look: JSON
class AvatarStyle(Model):        # pro User und Bereich
    user, context, outfit: JSON, frame, background, name_color, motto
class WardrobeItem(Model):       # Besitz, quellenneutral
    user, key ("outfit:top:hoodie"), acquired_via ("kicker_shop"|"buzzinga_shop"|"unlock"), acquired_at
```
- **Katalog-Registry:** Jeder Bereich meldet in `AppConfig.ready()` seine Artikel an: `avatars.registry.register(item, shop="buzzinga", price=…)`. Der Renderer kennt alle Teile, die Shops zeigen nur ihre eigenen.
- **Freischaltungen** (Goldmedaille, Zepter …) bleiben Logik des jeweiligen Bereichs. `avatars` fragt nur über einen registrierten Callback ab, was freigeschaltet ist.

**Migration im Kicker** (eigener PR im Kicker-Repo, abwärtskompatibel):
1. `avatars` als Abhängigkeit aufnehmen. Eine Datenmigration kopiert `Player.avatar` nach `AvatarProfile.look`/`AvatarStyle(context="kicker")` und Shop-Käufe aus `CoinTransaction(kind="shop")` nach `WardrobeItem`.
2. `kicker/avatar*.py` wird zu dünnen Wrappern um `avatars`. Templates und Tests bleiben unverändert.
3. Die Felder `Player.avatar`/`cosmetics` bleiben eine Version lang erhalten und werden danach entfernt.

> **Zwischenlösung, falls das Herauslösen zu groß ist:** `quizliga` nutzt den Renderer des Kickers nur, wenn er da ist (`apps.is_installed("kicker")`), sonst Initialen. Das ist schnell gebaut, koppelt aber die Bereiche. Deshalb nur als Phase-1-Brücke gedacht.

---

## 3. Fachkonzept

### 3.1 Datengrundlage verbessern (Voraussetzung)
Das jetzige `QuizGameResult` reicht für eine faire Wertung nicht aus. Deshalb:

| Änderung | Warum |
|---|---|
| `QuizTeam(result, slot, name, points)` + `members` (M2M User) statt fester `team1..4`-Felder. Eine Datenmigration übernimmt die Altdaten, leere Teams entfallen. | 2–8 Teams möglich, Teamnamen aus dem Generator bleiben erhalten, die Rating-Logik wird einfacher |
| `category_ref = FK(Category, null=True)` neben dem bisherigen Freitext | Bewertungen und Statistiken je Kategorie, Belohnung für die Ersteller |
| `status` (offen/bestätigt/abgelehnt), `created_by`, `confirmed_by` | Schutz vor Fantasie-Ergebnissen, denn jetzt geht es um Coins |
| Ergebnisseite `/quizliga/quiz/<id>/` sowie Bearbeiten/Löschen (Ersteller, Quizmaster, Staff) | Ort für Rating-Änderungen, XP, Badges, Konfetti und Sterne |

**Bestätigung (vereinfacht gegenüber dem Kicker):** Der Quizmaster ist der Schiedsrichter. Trägt er selbst ein, zählt das Ergebnis sofort. Trägt jemand anderes ein, bestätigt der Quizmaster oder ein Staff-Mitglied. Hat der Quizmaster keinen aktiven Login, zählt das Ergebnis sofort.

### 3.2 Rating („Quiz-Rating“)
- **OpenSkill Plackett-Luce**, Abhängigkeit `openskill>=6.2,<7` wie im Kicker. Jedes Quiz ist ein Wettkampf mehrerer Teams, Rangfolge nach Punkten, Gleichstand ist erlaubt (gleicher Rang).
- Anzeige wie im Kicker: `1000 + 40·(μ − 3σ)`, vorläufig unter 5 Quizzen.
- **Punkteabstand:** Faktor 0,8–1,25 je nach Abstand zum nächstplatzierten Team relativ zur Siegerpunktzahl (analog `margin_factor`). Die normierten 0–10-Punkte der heutigen Rangliste bleiben als Kennzahl „Ø Quizpunkte“ erhalten.
- **Unterschiedliche Teamgrößen:** Die Teamstärke ist der Durchschnitt der Spieler (entschieden am 22.12.2026, siehe Abschnitt 8). Ein 3er-Team gilt also nicht automatisch als stärker als ein 2er-Team. Einzelspieler-Teams sind erlaubt.
- **Der Quizmaster wird nicht gewertet** (er spielt nicht mit). Er bekommt XP, Coins und Bewertungen.
- **Ein Rating pro Person** über alle Wettbewerbe. Die Rangliste filtert weiterhin nach `quiz_group`.
- **Spielart-Skills** (analog zu den Schuss-Skills): Für jede Spielart (Bilder, Sounds, Hinweise, Fragen, Wer weiß mehr?, Sortieren) gibt es eine Teilwertung mit Stufen Bronze bis Meister. Das Profil zeigt sie als Radar-Diagramm, und für jede Spielart gibt es eine **Krone**.
- Transparenz: Erklärseite „Rating verstehen“ und eine Aufschlüsselung pro Quiz auf der Ergebnisseite, nach dem Vorbild von `kicker/services/explain.py`.

### 3.3 Fairer Teamgenerator & Prognose (eigene Idee, aus dem Matchmaker)
- Der `RandomTeamAssignmentForm` bekommt einen Modus **„Fair“**: Er verteilt die Anwesenden so, dass die Siegchancen der Teams möglichst gleich sind (bei bis zu 12 Personen per Snake-Draft mit anschließender Optimierung durch Tauschen). „Zufall“ und die lustigen Namen bleiben erhalten.
- Ein Button „Mit diesen Teams eintragen“ füllt das Ergebnisformular vor. Das spart Tipparbeit und liefert eine verlässliche Herkunft für einen Coin-Bonus (signiertes Token wie `quelle` im Kicker).
- **Prognose-Check:** Für jedes Quiz werden die Siegchancen vorab gespeichert. Die Ergebnisseite zeigt „Überraschung!“, wenn ein Außenseiter gewinnt.

### 3.4 XP und Level
- XP pro Quiz: +20 Teilnahme, +15 Sieg, +5 für Platz 2, +25 fürs Moderieren, +5 für die erste Bewertung, Bonus-XP für neue Badges (25/50/100).
- Level 1–50 mit eigenen Titeln, zum Beispiel *Ratefuchs → Besserwisser → Klugscheißer → Wandelndes Lexikon → Quizgott*. Die Kurve ist auf die Quizfrequenz abgestimmt (deutlich seltener als Kickerspiele, also flacher).

### 3.5 Ingame-Währung „Geistesblitze“ ⚡
Sie funktioniert wie die Kickcoins: abgeleitete `CoinEntry` + feste `CoinTransaction`, Kontostand = beides zusammen. Rückwirkende Korrekturen nehmen nichts zurück, sperren aber Käufe, bis der Kontostand wieder im Plus ist.

**Verdienen**
| Anlass | Geistesblitze |
|---|---|
| Quiz gespielt / Sieg / Platz 2 | 5 / +5 / +2 |
| Quiz moderiert | 10 |
| Moderiertes Quiz erreicht Ø ≥ 4 Sterne (mind. 3 Bewertungen) | +10 |
| Quiz bewertet (mit Sternen) | 1 (höchstens 1 pro Quiz) |
| Faire Teams aus dem Generator verwendet | +2 für alle |
| Neues Badge / Wiederholung | 10/25/50 bzw. 2/5/10 |
| Level-Aufstieg | 10 × Level |
| **Inhalte beisteuern:** Element wird öffentlich (`private_new=False`) | 1 (max. 20/Woche) |
| Eigene öffentliche Kategorie wird in einem Quiz gespielt | 3 für den Ersteller |

Das Inhalte-Beisteuern gibt es so im Kicker nicht. Es belohnt genau das, wovon die Buzzinga-Website lebt: neue Bilder, Sounds und Fragen.

**Ausgeben** (keine Auswirkung auf Rating, XP oder Badges)
- Avatar-Shop (Abschnitt 3.6)
- Profil-Spruch, Namensfarbe
- Später: **Tippspiel** (vor Quizbeginn auf ein Team tippen, Quote aus der Prognose), **Kopfgeld** auf den Ranglistenersten, **Themenwunsch** (Coins für eine Wunschkategorie fürs nächste Quiz bieten; der Quizmaster sieht die Wünsche und kassiert die Hälfte, wenn er sie erfüllt)

**Keine Umtauschmöglichkeit Kickcoins ↔ Geistesblitze** (Bereiche bleiben eigenständig, und keine Liga kann die andere „finanzieren“).

### 3.6 Avatare und Avatarshop
- Der Avatar-Editor kommt aus `avatars`. In Buzzinga steht er unter `/quizliga/ich/avatar/` und bearbeitet denselben Look wie im Kicker.
- **Buzzinga-Shopartikel** (Beispiele, zu zeichnen in `quizliga/avatar_items.py`):
  - Oberteile: Quizmaster-Sakko mit Glitzer, Uni-Robe, Pulli „Ich hab's gewusst“, Laborkittel
  - Kopf: Doktorhut, Denkerkappe mit Glühbirne, Einstein-Frisur (als Frisur-Freischaltung)
  - Hand: Buzzer (rot, leuchtet), Moderationskarten, Lupe, Bücherstapel
  - Begleiter: Eule, Papagei („Lösung! Lösung!“)
  - Rahmen: Buzzer-Rot, Glühbirnen-Kranz (animiert)
  - Hintergründe: TV-Studio, Bibliothek, Tafel mit Formeln
- **Nur zu verdienen:** goldener Buzzer (Saisonsieg), Quizmaster-Mikrofon (20 moderierte Quizze mit Ø ≥ 4 Sternen), Kronen-Anstecker (Spielart-Krone, verschwindet bei Verlust)
- Avatar erscheint in: Rangliste, Ergebnisseite, Profil, Teamgenerator (Teams mit Avataren), Quiz-Historie, auf Wunsch in der Navbar.

### 3.7 Saisons
- `QuizSeason(name, start, end, min_quizzes, quiz_group = FK(Group, null=True))`. Saisons desselben Wettbewerbs dürfen sich nicht überschneiden. Ohne Gruppe gilt die Saison für alle Wettbewerbe.
- In jeder Saison starten alle bei 1000. Gesamt-Rating, XP und Badges laufen weiter.
- Saisonseite mit Podest. Der Sieger bekommt den Titel „Quizmeister <Saison>“ und den goldenen Buzzer, Platz 1–3 eine Coin-Prämie (100/50/25, feste Buchung beim Saisonabschluss).
- Empfehlung: Quartalssaisons (bei ca. 1–2 Quizzen pro Woche gibt es so genug Spiele für eine Wertung).
- **Saison-Awards** (Auswertung der heutigen Awards je Saison): meiste Siege, bester Quizmaster (Sterne), längste Serie, treueste Teilnahme.

### 3.8 Bewertungssystem: 0–5 Sterne je Quiz (neu)
- `QuizReview(result, user, stars 0..5, comment (opt., 280 Zeichen), created_at, updated_at)`, eindeutig pro (Quiz, Person).
- **Wer darf bewerten:** nur Teilnehmer des Quiz, nicht der Quizmaster. Möglich ab Bestätigung des Ergebnisses für 14 Tage, Änderungen sind in dieser Zeit erlaubt.
- **0 Sterne ist eine echte Wertung.** Die UI unterscheidet „nicht bewertet“ von „0 Sterne“ (eigener Button „0 – war nichts“).
- **Anonymität:** Öffentlich sind nur der Durchschnitt und die Anzahl. Einzelwertungen und Kommentare sieht nur der Quizmaster, und zwar ohne Namen (nach dem Vorbild der „privaten Badges“).
- **Anzeige:**
  - Ergebnisseite: Sterne-Widget mit Durchschnitt
  - Profil des Quizmasters: „Quizmaster-Wertung“ (Ø, Anzahl, Verlauf)
  - neuer Reiter **„Quizmaster“** in der Rangliste (Ø Sterne, ab 3 bewerteten Quizzen, bayesianisch geglättet, damit eine einzelne 5-Sterne-Wertung niemanden an die Spitze bringt)
  - Kategorie-Detailseite: Ø Sterne der Quizze, in denen die Kategorie gespielt wurde. Daraus entsteht eine Liste der **beliebtesten Kategorien**.
- Die Startseite und die Ergebnisseite erinnern an offene Bewertungen („Du hast 2 Quizze noch nicht bewertet“).
- Sterne fließen nicht ins Rating ein, nur in Coins und Badges des Quizmasters.

### 3.9 Badge-Katalog (Entwurf, ~45 Badges in 8 Kategorien)
Vergabe wie im Kicker: durch Abspielen der Historie, Mehrfach-Badges für Ereignisse, einmalige Meilensteine (`ONCE_ONLY`), geheime und private Badges.

| Kategorie | Badges (Auswahl) |
|---|---|
| **Meilensteine** | Erstes Quiz, 10/50/100 Quizze, 10/25/50 Siege, Rating 1100/1200/1300 |
| **Leistung** | Kantersieg (≥ 50 % mehr Punkte als Platz 2) ×, Fotofinish (Sieg mit 1 Punkt) ×, Riesentöter (Sieg mit < 25 % Siegchance) ×, Seriensieger 3/5 in Folge, Einzelkämpfer (allein als Team gewonnen) |
| **Spielarten** | Bild-, Sound-, Hinweis-, Frage-, Wer-weiß-mehr- und Sortier-Profi (je 5 Siege), Allrounder (in allen Spielarten gewonnen, episch), Kronenträger × |
| **Teamplay** | Teamplayer (mit 5/10 verschiedenen Partnern gewonnen), Dream Team (5 Siege mit derselben Person), Neue Gesichter (erstes Quiz mit jemandem) × |
| **Quizmaster** | Erste Moderation, 5/20/50 moderiert, Publikumsliebling (5 Quizze mit Ø ≥ 4,5), Sternenhagel (Quiz mit lauter 5ern, ab 4 Bewertungen) ×, Vielseitig (alle Spielarten moderiert); privat: Harte Kritik (ein Quiz mit Ø < 2) |
| **Treue** | Stammgast (Teilnahmeserie 5/10/20, die heutige `participation_streak`), Saisonteilnehmer (Mindestquizze erfüllt), Jahresringe (12 Monate in Folge dabei) |
| **Community** | Kritiker (10/50 Bewertungen abgegeben), Sammler (25/100 öffentliche Elemente beigesteuert), Kategoriegründer (eigene Kategorie öffentlich), Gespielt! (eigene Kategorie wurde 5× gespielt) |
| **Geheim / Spaß** | Silberner Löffel (5× Platz 2 in Folge, privat), Rote Laterne (letzter Platz mit 0 Punkten, privat), Nachteule (Quiz nach 22 Uhr), Doppelmoderation (2 Quizze an einem Tag moderiert) |

× = Mehrfach-Badge

### 3.10 Bereichsübergreifend: „noxt!-Pass“ (Synergie, optional)
Die Bereiche bleiben getrennt. Ein **kleiner gemeinsamer Block** auf beiden Profilseiten zeigt aber beide Welten:
- „Kicker-Level 14 · Quiz-Level 9“ mit Link zum jeweils anderen Profil (nur sichtbar, wenn man Zugriff auf den anderen Bereich hat)
- **Doppelpass-Badges** (in `avatars` bzw. einem Mini-Modul `crossover`, jeweils mit Avatar-Belohnung statt Coins):
  - *Doppelagent:* in derselben Woche ein Kickerspiel und ein Quiz gespielt
  - *Zehnkämpfer:* Level 10 in beiden Bereichen
  - *Doppelmeister:* Saisonsieg in beiden Bereichen (episch)
- Diese Badges lesen nur über eine kleine Schnittstelle (`level_for(user)`, `played_on(user, week)`), die jeder Bereich registriert. Es gibt also keine direkten Imports.

---

## 4. Technischer Entwurf `quizliga`

```
quizliga/
  models.py          QuizTeam, QuizSeason, RatingSnapshot, XPEntry, CoinEntry,
                     CoinTransaction, PlayerBadge, QuizReview, Forecast
  gamification.py    Level-Titel, Badge-Katalog, Seltenheiten
  shop.py            Buzzinga-Artikel + Registrierung bei avatars
  services/
    rating.py        OpenSkill Plackett-Luce für n Teams
    progress.py      XP + Badges durch Abspielen der Historie
    coins.py         abgeleitete Geistesblitze
    wallet.py        Käufe (select_for_update, wie Kicker)
    seasons.py       Saisonwertung, Abschluss, Prämien
    reviews.py       Sterne, Glättung, Freigabefenster
    teams.py         fairer Generator, Siegchancen, Prognose
    recompute.py     alles in einer Transaktion neu berechnen
  management/commands/quizliga_recompute.py
  templates/quizliga/…  (im Look der Buzzinga-Website, Bootstrap)
  tests/
```
- **Auslöser für die Neuberechnung:** Signale `post_save`/`post_delete` auf `QuizGameResult`, `QuizTeam`, `QuizReview` sowie Bestätigungen rufen `recompute()` auf. Bei wenigen hundert Quizzen pro Jahr dauert das Millisekunden, wie im Kicker.
- **`leaderboard_view`** liest nur noch die abgeleiteten Tabellen. Die heutige Logik (Serien, Awards) zieht nach `services/stats.py` um und wird getestet. Die bisherige Rangliste bleibt als Reiter „Klassisch (Ø Punkte)“ erhalten.
- **URLs:** `/quizliga/` (Dashboard), `rangliste/`, `quiz/<id>/`, `profil/<user>/`, `ich/avatar/`, `shop/`, `saisons/`, `badges/`, `rating/`. Die Navbar-Punkte „noxt!“ bzw. „Rangliste“ verlinken dorthin.
- **Zugriff:** Berechtigung `quizliga.use_quizliga` analog zu `kicker.use_kicker`. Standardmäßig bekommt sie jeder, der in einer Quizgruppe ist.
- **Tests:** Jede Regel wird wie im Kicker durch Tests abgesichert (Rating mit 2–4 Teams und Gleichstand, Badge-Wiederholungen, Kontostand < 0, Bewertungsfenster, Migration der Altdaten).
- **Deployment (PythonAnywhere):** `pip install openskill`, `INSTALLED_APPS += ["avatars", "quizliga"]`, `migrate`, `collectstatic`, `quizliga_recompute`, danach Reload.

---

## 5. Umsetzung in Phasen

| Phase | Inhalt | Ergebnis für Nutzer | Aufwand* |
|---|---|---|---|
| **0 Fundament** | `QuizTeam`-Migration, `category_ref`, Status und Bestätigung, Ergebnisseite, Bearbeiten/Löschen, Tests für die bestehende Ranglistenlogik | sauberere Erfassung, eine Seite pro Quiz | M |
| **1 Rating & Bewertung** | OpenSkill, Rangliste mit Trend, Rating-Erklärseite, **Sterne-Bewertung**, Quizmaster-Reiter | „echte“ Spielstärke, Feedback für Quizmaster | M |
| **2 Fortschritt** | XP/Level, Badge-Katalog, Badge-Seite, Konfetti auf der Ergebnisseite, Spielart-Skills und -Kronen | Sammeln und Aufsteigen | L |
| **3 Avatare (geteilt)** | Repo `avatars`, Kicker-Migration (eigener Kicker-PR), Avatar-Editor in Buzzinga, Avatare überall | Wiedererkennung über beide Bereiche | L |
| **4 Geistesblitze & Shop** | Geistesblitze verdienen, Konto-Seite, Buzzinga-Shopartikel, Spruch, Namensfarbe, Belohnung fürs Inhalte-Beisteuern | Motivation zum Moderieren und Beisteuern | M |
| **5 Saisons** | Saisons pro Wettbewerb, Podest, Titel, Prämien, Saison-Awards | Neustart-Spannung jedes Quartal | S |
| **6 Extras** | fairer Teamgenerator + Prognose, Tippspiel/Kopfgeld/Themenwunsch, noxt!-Pass & Doppelpass-Badges | Synergie & Langzeitmotivation | M |

\* S ≈ 1–2, M ≈ 3–5, L ≈ 6–10 Arbeitstage

Jede Phase ist für sich auslieferbar. Phase 3 kann parallel zu 1/2 laufen. Ist sie noch nicht fertig, gilt bis dahin die Brückenlösung aus Abschnitt 2.2.

---

## 6. Weitere Ideen (Backlog)
1. **Ergebnisse direkt aus dem Buzzinga-Spiel melden:** Ein kleiner `POST /quizliga/api/results/` (Token pro Quizmaster) nimmt Teams und Punkte entgegen, auf Wunsch auch pro Frage (wer hat gebuzzert, richtig/falsch). Das entspricht der Live-Erfassung im Kicker und erlaubt „Drama“-Badges (Schnellster Buzzer, Aufholjagd, Joker-Sieg).
2. **Monats-Quests:** „Spiele 3 verschiedene Spielarten“, „Bewerte 3 Quizze“, Belohnung in Geistesblitzen. Ein Grund mehr, regelmäßig vorbeizuschauen.
3. **Jahresrückblick („Buzzinga Wrapped“)** im Dezember: meistgespielte Spielart, Lieblingspartner, beste Kategorie, Sterne-Durchschnitt als Quizmaster.
4. **Kategorie-Kronen:** Wer in einer Kategorie die meisten Siege hat, trägt deren Krone (analog zur Skill-Krone).
5. **Datenexport** (CSV/JSON) wie im Kicker.
6. **Elo-freie Ansicht für Gelegenheitsspieler:** Neben dem Rating bleibt „Ø Quizpunkte“ als niedrigschwellige Kennzahl erhalten.

---

## 7. Entscheidungen (22.12.2026)

1. **Avatar:** ein Look für beide Bereiche, Outfit, Rahmen und Hintergrund pro Bereich, gemeinsamer Kleiderschrank.
2. **Rating:** ein Rating pro Person über alle Wettbewerbe; die Rangliste filtert weiter nach Wettbewerb.
3. **Währung:** strikt getrennt von den Kickcoins, keine Wechselstube. Name: **Geistesblitze ⚡**.
4. **Bewertungen:** Quizmaster sehen nur Durchschnitt und anonyme Einzelwertungen.
5. **Saisons:** Quartal, pro Wettbewerb (ohne Wettbewerb gilt eine Saison für alle).
6. **Altdaten:** **keine rückwirkende Vergabe** von Rating, XP, Badges und Geistesblitzen. Gewertet wird ab dem Start der jeweiligen Phase. Quizze davor bleiben in der klassischen Rangliste (Ø Quizpunkte) und in der Historie sichtbar.
   - Technisch: Jede Phase bekommt ein Startdatum (Konstante bzw. Einstellung). Die Neuberechnung spielt nur Quizze ab diesem Datum ab.

## 8. Stand der Umsetzung

### Phase 0 (erledigt)
Umgesetzt in der App `gameFiles` (dort lebt `QuizGameResult`), noch nicht in einer neuen App:
- `QuizTeam` (2–8 Teams mit Namen) statt `team1..team4`. Die Migrationen 0016–0018 übernehmen die Altdaten. Leere Teams entfallen dabei, Altergebnisse gelten als bestätigt, und der Kategorie-Freitext wird mit einer Website-Kategorie verknüpft, wenn der Name eindeutig passt.
  - Folge: Bei Quizzen, in denen ein leeres Team mit Punkten stand (z. B. 3 Teams + leeres 4. Team mit 0), ändern sich die Ø Quizpunkte, weil das „Phantom-Team“ nicht mehr mitgerechnet wird. Ein 3er-Quiz wird jetzt genauso gewertet wie ein 4er-Quiz (letztes Team 0, alle zusammen 10).
- `category_ref` (Website-Kategorie, Freitext bleibt als Rückfall), `status`, `created_by`, `confirmed_by`, `confirmed_at`, `rejection_reason`.
- Bestätigung durch den Quizmaster (Regeln in `gameFiles/services/quiz_results.py`), Ablehnen mit Begründung, Korrigieren durch den Eintragenden.
- Eigene Seiten für Eintragen, Ergebnis, Bearbeiten und Löschen (`/gameFiles/quiz/…`). Die Rangliste zeigt offene Ergebnisse und zählt nur bestätigte.
- Der Teamgenerator bildet 2–8 Teams und füllt das Ergebnisformular vor.
- Die Ranglistenlogik liegt jetzt in `gameFiles/services/leaderboard.py`. Ein Test prüft auf Zufallsdaten, dass sie für Quizze mit vier besetzten Teams genau die alten Werte liefert.
- Tests: `python manage.py test gameFiles --settings=buzzinga_website.settings_test`.

**Für spätere Phasen merken:** Wer ein Ergebnis einträgt und sich selbst als Quizmaster angibt, bestätigt es selbst. Solange es nur um die Rangliste geht, ist das unkritisch. Sobald Moderieren Geistesblitze oder XP bringt (Phase 2/4), sollte es die Belohnung erst geben, wenn mindestens ein Teilnehmer das Quiz bestätigt oder bewertet hat.

### Phase 1 (erledigt)
Neue App `quizliga` (Modelle `RatingSnapshot` und `QuizReview`):
- **Rating:** OpenSkill Plackett-Luce für 2–8 Teams, angezeigt als `1000 + 40·(μ − 3σ)`, Faktor für den Punkteabstand 0,75–1,25 (`quizliga/services/rating.py`). Gewertet werden nur bestätigte Quizze ab `QUIZ_RATING_START` (Standard: 01.01.2027), also nichts rückwirkend. Bei jeder Änderung an einem Ergebnis, einem Team oder den Spielern wird nach dem Commit einmal alles neu berechnet; von Hand geht das mit `python manage.py quizliga_recompute`.
- **Rangliste mit Reitern:** *Rating* (mit Trend über 30 Tage, „vorläufig“ unter 5 Quizzen), *Ø Quizpunkte* (die bisherige Rangliste) und *Quizmaster* (Sterne, geglättet, ab 3 bewerteten Quizzen). Solange noch kein Quiz gewertet ist, öffnet die Seite den Reiter Ø Quizpunkte.
- **Ergebnisseite:** Rating nach dem Quiz und Änderung je Spieler, Siegchance je Team, Faktor für den Punkteabstand.
- **Erklärseite** `/quizliga/rating/`.
- **Sterne 0–5:** nur Teilnehmer, 14 Tage ab Bestätigung, änderbar und zurückziehbar, 0 Sterne als eigene Wahl. Öffentlich sind Durchschnitt und Anzahl, Quizmaster und Admins sehen Einzelwertungen und Kommentare ohne Namen. Die Rangliste erinnert an noch nicht bewertete Quizze, und die Kategorieseite zeigt die Sterne der Quizze, in denen die Kategorie gespielt wurde.

**Ausrollen (PythonAnywhere), in dieser Reihenfolge:**
1. `pip install "openskill>=6.2,<7"` im virtualenv der Web-App.
2. In `buzzinga_website/settings.py` (nicht im Repo) `"quizliga"` zu `INSTALLED_APPS` hinzufügen. Optional `QUIZ_RATING_START = "2027-01-01"` auf ein anderes Startdatum setzen. **Erst danach** `git pull`, denn `urls.py` bindet `quizliga` bereits ein.
3. `git pull`, `python manage.py migrate`, `python manage.py collectstatic --noinput`, `python manage.py quizliga_recompute`, dann Reload.

### Phase 2 (erledigt)
- **XP und Level 1–50** (`quizliga/gamification.py`): +20 fürs Spielen, +15 für den Sieg, +5 für Platz 2 (ab 3 Teams), +25 fürs Moderieren, +5 fürs Bewerten, dazu 25/50/100 XP für neue Badges. Gleiche Levelkurve wie die Kickerliga, Titel von *Ratefuchs* bis *Quizgott*.
- **Moderieren zählt erst, wenn jemand anderes dafür einsteht:** Das Ergebnis hat nicht der Quizmaster selbst eingetragen, oder ein Teilnehmer hat das Quiz bewertet (siehe Notiz in Phase 0).
- **44 feste Badges in 8 Kategorien plus ein „Profi“-Badge je Spielart** (bei 6 Spielarten 50), mit Mehrfach-, geheimen und privaten Badges. Abweichend vom Entwurf: „Nachteule“ entfällt (die Uhrzeit eines Quiz wird nicht erfasst), der „Silberne Löffel“ braucht 3 statt 5 zweite Plätze in Folge, und die Rating-Badges liegen bei 1300/1450/1600 (das angezeigte Rating steigt anfangs für alle) und zählen erst ab dem 5. gewerteten Quiz.
- **Spielart-Skills** (Quizpunkte je Spielart, Bronze bis Meister) mit Radar im Profil, **Kronen** je Spielart (meiste Siege, mindestens 3; bei Gleichstand behält sie, wer sie hat).
- **Profilseite** `/quizliga/spieler/<id>/` (Level, Rating-Verlauf, Spielarten, Badges, zuletzt verdient), `/quizliga/ich/`, **Badge-Seite** `/quizliga/badges/`.
- **Ergebnisseite:** XP, Level-Aufstiege und Badges je Person, Konfetti bei neuen Badges oder Level-Aufstiegen (für Quizze der letzten 7 Tage).
- **Rangliste:** Level hinter den Namen, Namen verlinken aufs Profil.
- Nichts rückwirkend: XP und Badges zählen ab `QUIZ_PROGRESS_START` (Standard: wie `QUIZ_RATING_START`). Beiträge (öffentliche Elemente und Kategorien) zählen ab demselben Datum; sie lösen keine eigene Neuberechnung aus (Massen-Uploads), sondern werden bei der nächsten Neuberechnung oder mit `quizliga_recompute` berücksichtigt.
- Neuberechnung: Ratings, dann XP/Badges/Kronen, einmal pro Transaktion. Gemessen: ca. 0,6 s für 300 Quizze mit Bewertungen.

**Ausrollen:** `git pull`, `python manage.py migrate quizliga`, `python manage.py quizliga_recompute`, Reload. (Der Rest wie bei Phase 1.)

### Phase 3 (erledigt)
- **Neues Repo `noxt-avatars`** (Django-App `avatars`): Zeichencode aus der Kickerliga, `AvatarProfile` (Aussehen, einmal pro Person), `AvatarStyle` (Outfit je Bereich), `WardrobeItem` (Kleiderschrank).
- Abweichend vom Entwurf gibt es keine Katalog-Registry: Alle Teile werden zentral in `avatars` gezeichnet, und jeder Bereich entscheidet in seinem Shop, was er verkauft. Rahmen, Hintergründe, Namensfarbe und Spruch bleiben Sache des jeweiligen Bereichs. Die Kickerliga speichert ihr Outfit weiter in `Player.avatar`; Spieler ohne Login behalten dort ihren ganzen Avatar.
- **Kickerliga** (Branch `claude/shared-avatars`): nutzt das gemeinsame Aussehen, legt Käufe im Kleiderschrank ab und lässt Teile aus anderen Shops anziehen. Migration `0018_shared_avatars` übernimmt bestehende Avatare und Käufe. Verdiente Teile (Ölkännchen, Zepter, Steckbrief, Goldmedaille) bleiben Kicker-exklusiv.
- **Quiz:** Avatar-Editor `/quizliga/ich/avatar/` mit Live-Vorschau (Aussehen frei, Tier-Avatare und Outfit-Teile nur aus dem Kleiderschrank), Avatare in Rangliste, Ergebnisseite, Teamgenerator und als ganze Figur im Profil. Wer keinen Avatar hat, wird mit Initialen angezeigt.
- „Avatar entfernen“ entfernte das gemeinsame Aussehen in beiden Bereichen (seit „Avatar je Liga“ nur noch im jeweiligen Bereich, siehe unten).

**Ausrollen (PythonAnywhere), in dieser Reihenfolge:**
1. `cd ~/buzzinga-website && git clone https://github.com/S73FF3N/noxt-avatars.git avatars-app`
2. In `buzzinga_website/settings.py`: `sys.path.append(str(BASE_DIR / "avatars-app"))` und `"avatars"` in `INSTALLED_APPS` **vor** `"kicker"` und `"quizliga"`.
3. Kicker aktualisieren: `cd kicker-app && git pull` (nach dem Merge von `claude/shared-avatars`).
4. `cd ~/buzzinga-website && git pull && python manage.py migrate && python manage.py collectstatic --noinput`, dann Reload.

### Phase 4 (erledigt)
- **Geistesblitze ⚡ verdienen** (Regeln in `quizliga/gamification.py`, abgeleitet mit XP und Badges, ab `QUIZ_PROGRESS_START`): Quiz gespielt 5, Sieg +5, Platz 2 +2 (ab 3 Teams), moderiert 10 (sobald jemand anderes dafür einsteht), Quiz erreicht Ø 4 Sterne aus mindestens 3 Bewertungen +10 für den Quizmaster, Bewertung 1, neues Badge 10/25/50 (Wiederholung 2/5/10), Level-Aufstieg 10 × Level, öffentliches Element 1 (höchstens 20 pro Woche), eigene Kategorie gespielt 3.
  - Abweichend vom Entwurf: Der Bonus für faire Teams kommt mit dem fairen Teamgenerator in Phase 6.
- **Ausgeben:** Käufe sind feste Buchungen (`SparkTransaction`); Staff kann im Admin Korrekturen buchen. Kontostand = verdient + Buchungen; unter null ist kein Kauf möglich.
- **Quiz-Shop** `/quizliga/shop/`:
  - Kleidung, die nicht Kicker-typisch ist (Hemden, Hosen, Schuhe …), dazu neue Quiz-Teile in `noxt-avatars` (Laborkittel, Quizmaster-Sakko, Uni-Robe, Buzzer, Moderationskarten, Lupe, Fliege, Eule, Papagei).
  - Gekaufte Kleidung landet im gemeinsamen Kleiderschrank. Im Kicker-Editor erscheinen Quiz-Teile erst, wenn man sie besitzt (`ELSEWHERE` in `kicker/shop.py`).
  - Nur zu verdienen: Goldenes Mikrofon (Badge „Showmaster“), Kronen-Anstecker (nur solange man eine Krone trägt). Beide gibt es nur im Quiz.
  - Rahmen (Buzzer-Rot, Gold, Glühbirnen animiert), Hintergründe (Farben, TV-Studio, Bibliothek, Tafel), Profil-Spruch (50, Änderung 20) und Namensfarbe (150).
- **Konto** `/quizliga/konto/` mit allen Buchungen und den Regeln; Kontostand in Rangliste und eigenem Profil, Geistesblitze je Person auf der Ergebnisseite.
- Kleinere Korrekturen dabei: Quiz-Seiten lesbar auf dem dunklen Hintergrund (`ql-page`), Erinnerung an offene Bewertungen auf drei Links gekürzt, Konfetti-Skript wurde in Phase 2 versehentlich auch in den Seitentitel geschrieben.

**Ausrollen:** `cd avatars-app && git pull` (neue Teile), Kicker-Branch `claude/shared-avatars` aktualisieren, dann `git pull`, `python manage.py migrate quizliga`, `python manage.py collectstatic --noinput`, `python manage.py quizliga_recompute`, Reload.

### Phase 5 (erledigt)
- **Saisons** (`QuizSeason`, im Django-Admin unter „Quizliga → Saisons“): Name, erster und letzter Tag, Wettbewerb (leer = alle) und Quizze bis zur Wertung. Saisons, die dasselbe Quiz enthalten könnten, dürfen sich nicht überschneiden.
- **Saisonwertung:** Die Quizze der Saison werden mit der Rating-Formel ab 1000 neu durchgerechnet (`quizliga/services/seasons.py`). Es zählt nichts vor dem Rating-Start. Wer zu wenige Quizze hat, steht als „noch nicht platziert“ in der Tabelle.
- **Rangliste:** Der Reiter „Rating“ zeigt die laufende Saison des gewählten Wettbewerbs. Darüber lässt sich zwischen früheren Saisons und der ewigen Tabelle wechseln.
- **Saisonseite** `/quizliga/saisons/`: Podest beendeter Saisons, Zwischenstand der laufenden, Saison-Awards (meiste Siege, längste Siegesserie, treueste Teilnahme, beliebtester Quizmaster).
- **Saisonende** (abgeleitet, wie XP): Badges „Saisonteilnehmer“ (platziert), „Podest“ (Platz 1–3) und „Quizmeister“ (Platz 1), alle mehrfach. ⚡ 100/50/25 für das Podest. Der Sieger trägt den Titel „Quizmeister <Saison>“ im Profil und kann den **goldenen Buzzer** anziehen. Nach dem letzten Tag rechnet die Rangliste oder die Saisonseite einmal neu (`ensure_closed`), damit niemand auf eine Ergebnisänderung warten muss.

**Ausrollen:** `cd avatars-app && git pull` (goldener Buzzer), Kicker aktualisieren, dann `git pull`, `python manage.py migrate quizliga`, Reload; danach die erste Saison im Admin anlegen.

### Phase 6 (erledigt)
- **Fairer Teamgenerator** (Modus „Fair“ oder „Zufall“): Teamgrößen gleichmäßig, dann so lange Spieler getauscht, bis die Siegchancen aus den Ratings möglichst gleich sind (`quizliga/services/teams.py`). Jedes Team zeigt seine Siegchance.
- **Teams festlegen → Quiz-Plan** (`/quizliga/plan/<id>/`): Die Einteilung bleibt in der Sitzung auf dem Server und wird beim Festlegen gespeichert, Teams lassen sich also nicht nachträglich unterschieben. „Ergebnis eintragen“ füllt das Formular vor. Spielen genau diese Teams, wird das Ergebnis mit dem Plan verknüpft.
  - Bei fairen Teams bekommt jeder Spieler ⚡ 2, Badge „Fair Play“ nach 5 solchen Quizzen.
- **Tippspiel** auf einen Plan: 5–100 ⚡, ein Tipp pro Person, bis das Ergebnis eingetragen ist (höchstens 48 Stunden). Wer mitspielt, tippt nur aufs eigene Team. Auszahlung Einsatz × 0,9 ÷ Siegchance (mindestens Einsatz + 1, höchstens das Fünffache), sobald das Ergebnis bestätigt ist; Absagen oder Ablauf erstatten.
- **Kopfgeld** (10–200 ⚡): Das erste bestätigte Quiz, in dem das Team der Person nicht gewinnt, zahlt an das Siegerteam (geteilt); 🎯 in der Rangliste; nach 30 Tagen zurück.
- **Themenwunsch** (10–100 ⚡ für eine öffentliche Kategorie): Wer als Erstes ein bestätigtes Quiz damit moderiert (nicht der Wünschende), bekommt die Hälfte; nach 60 Tagen zurück.
- Seite **Einsätze** `/quizliga/einsaetze/` mit offenen Plänen, Kopfgeldern und Themenwünschen. Abgerechnet wird vor jeder Neuberechnung und beim Öffnen von Rangliste, Plan- oder Einsätze-Seite.
- Badges „Erster Tipp“, „Orakel“, „Außenseiter-Riecher“, „Kopfgeldjäger“, „Wunscherfüller“, „Fair Play“.
- **Prognose-Check** auf der Ergebnisseite: Favorit gegen Sieger, „Überraschung!“ bei unter 30 % Siegchance.
- **noxt!-Pass** (nur wenn die Kickerliga im Projekt installiert ist): Quiz- und Kicker-Level im Profil, Badges „Doppelagent“ (Kicker und Quiz in derselben Woche) und „Zehnkämpfer“ (Level 10 in beiden). Änderungen im Kicker lösen keine Quiz-Neuberechnung aus; die Badges ziehen beim nächsten Mal nach.
- Abweichend vom Entwurf: Der noxt!-Pass zeigt sich nur im Quiz-Profil, das Kicker-Profil bleibt unverändert. Doppelpass-Badges bringen XP und Geistesblitze wie andere Badges, keine eigenen Avatar-Teile.

**Ausrollen:** `git pull`, `python manage.py migrate quizliga`, Reload.

### Rating-Modell: Teamstärke gemittelt (erledigt)
Reines Plackett-Luce addiert die Stärken der Teammitglieder; ein größeres Team galt dadurch als deutlich stärker (5 Personen auf 2 Teams: etwa 90 % zu 10 %). Entscheidung: **mitteln statt addieren.**
- Jedes Team wird als ein Spieler mit dem mittleren μ und der mittleren Varianz σ² seiner Spieler gewertet (`team_rating`, `rate_quiz` in `quizliga/services/rating.py`).
- Die Änderung wird wie bei OpenSkill innerhalb des Teams verteilt: Spieler mit unsichererem Rating bewegen sich mehr; der Teamschnitt bewegt sich um die Änderung des Teams.
- Siegchancen (Ergebnisseite, Teamgenerator, Tippspiel) nutzen dieselbe Teamstärke. Bei gleich starken Spielern steht es jetzt 50 : 50, egal wie groß die Teams sind.
- 1 gegen 1 rechnet exakt wie vorher. Bestehende Ratings werden beim nächsten `quizliga_recompute` (oder der nächsten Ergebnisänderung) neu berechnet.

## 9. Änderungen nach dem Rollout

### Themenwünsche entfernt
Themenwünsche (Geistesblitze für eine Wunschkategorie) und das Badge „Wunscherfüller“ sind wieder ausgebaut. Die Migration `0006_remove_category_wishes` erstattet offene Wünsche, bevor die Tabelle gelöscht wird; abgeschlossene Buchungen bleiben im Konto sichtbar. Das Badge verschwindet mit der nächsten Neuberechnung, samt seiner XP und Geistesblitze.

### Schlichteres Design und neue Seitenstruktur
- **Grundsystem** (`gameFiles/static/css/custom.css`, neu geschrieben): Bootstraps dunkles Farbschema (`data-bs-theme="dark"`) statt vieler Einzelkorrekturen, Systemschrift, linksbündiger Text, normale Großschreibung ohne Schatten, Gelb als einzige Akzentfarbe für Aktionen, keine wackelnden Knöpfe und keine globalen Formular-Kästen mehr. Ältere Klassen (`info-card`, `shape`, `tab-pane`, `table-nice` …) bleiben, sehen aber ruhig aus.
- **Navigation:** schlanke Leiste mit eigenem Eintrag „Quizliga“ (für die Gruppe mit `can_view_noxt_menu`), Meldungen zentral im Basis-Template.
- **Quizliga:** gemeinsame Unternavigation auf allen Seiten (Rangliste · Quizze · Teams & Tipps · Saisons · Badges · Shop · Ich, rechts der Kontostand). Jede Seite hat eine Aufgabe:
  - *Rangliste:* nur noch die Tabellen; Filter eingeklappt, Saisons als Auswahl, „Zu erledigen“ oben.
  - *Quizze* (neu, `/quizliga/quizze/`): alle Ergebnisse als Liste mit Siegern und Sternen statt des Karussells.
  - *Teams & Tipps* (neu, `/quizliga/teams/`): Teamgenerator, festgelegte Teams und Kopfgelder; `/quizliga/einsaetze/` leitet hierher.
  - *Ich:* Profil mit vier Kennzahlen, Rating-Verlauf, Spielarten, Zuletzt und Badges als kompakte Liste.
- Gemeinsame Bausteine statt Wiederholungen: `_nav.html`, `_person.html` (Avatar, Name, Level), `_todo.html`, `_shop_item.html`, `_badge_tile.html`.

### Eigene Anzeigenamen
In der Quizliga kann sich jede Person einen Namen geben: auf dem eigenen Profil unter „Name ändern“. Er ist kostenlos und jederzeit änderbar, 2–30 Zeichen lang und eindeutig. Er darf auch nicht der Benutzername von jemand anderem sein. Der Name ersetzt den Benutzernamen auf allen Quiz-Seiten, in Buchungstexten und Meldungen. Der Benutzername bleibt als Tooltip und im Profil sichtbar, und die Spielersuche findet beide (`quizliga/names.py`, Feld `QuizCosmetics.display_name`). Die Kickerliga ist davon nicht betroffen.

### Avatar je Liga
Alle Eigenschaften des Avatars dürfen sich zwischen Quizliga und Kickerliga unterscheiden (`noxt-avatars` 1.4.0, Feld `AvatarStyle.look`).
- Im Avatar-Editor schaltet „Aussehen mit der Kickerliga teilen“ zwischen dem gemeinsamen und einem eigenen Aussehen um. Voreingestellt ist das gemeinsame, bestehende Avatare ändern sich also nicht.
- Das Outfit war schon vorher je Liga getrennt. Der Kleiderschrank bleibt gemeinsam.
- „Avatar entfernen“ wirkt nur noch in der Liga, in der man es tut.
