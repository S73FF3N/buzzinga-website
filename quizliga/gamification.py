"""Catalogue of XP rules, levels, game-type skills and badges (data plus small helpers).

The award logic lives in :mod:`quizliga.services.progress`.
"""

from dataclasses import dataclass

# ----------------------------------------------------------------------------- XP
XP_QUIZ = 20          # every played quiz
XP_WIN = 15           # first place (shared on a tie)
XP_SECOND = 5         # second place, only with three teams or more
XP_HOST = 25          # hosted quiz, once someone besides the quizmaster vouched for it
XP_REVIEW = 5         # reviewed a quiz

# ----------------------------------------------------------------------------- Geistesblitze ⚡
COINS_QUIZ = 5
COINS_WIN = 5
COINS_SECOND = 2              # only with three teams or more
COINS_HOST = 10               # hosted quiz (vouched for, see XP_HOST)
COINS_LOVED = 10              # hosted quiz reaches Ø >= 4 stars from at least 3 reviews (once per quiz)
LOVED_AVERAGE, LOVED_REVIEWS = 4, 3
COINS_REVIEW = 1
COINS_BADGE = {"common": 10, "rare": 25, "epic": 50}
COINS_BADGE_REPEAT = {"common": 2, "rare": 5, "epic": 10}
COINS_PER_LEVEL = 10          # a level-up brings 10 × the new level
COINS_ELEMENT = 1             # a contributed public element ...
COINS_ELEMENTS_PER_WEEK = 20  # ... at most this many per calendar week
COINS_CATEGORY_PLAYED = 3     # your public category was played in a quiz
SEASON_PRIZES = {1: 100, 2: 50, 3: 25}  # Geistesblitze for the season podium
COINS_FAIR_TEAMS = 2          # played with fair teams from the team generator (exactly as fixed)

# ----------------------------------------------------------------------------- levels
MAX_LEVEL = 50

TITLES = [
    (1, "Ratefuchs"),
    (3, "Besserwisser"),
    (5, "Klugscheißer"),
    (8, "Denksportler"),
    (11, "Wissensjäger"),
    (15, "Quizprofi"),
    (20, "Wandelndes Lexikon"),
    (25, "Universalgenie"),
    (30, "Rätselmeister"),
    (40, "Quizlegende"),
    (50, "Quizgott"),
]


def xp_for_level(level):
    """Total XP needed to reach ``level`` (level 1 = 0 XP).

    Same curve as the Kickerliga. With about 1–2 quizzes a week (plus reviews and badges) a player
    reaches level 11–13 after a year.
    """
    return 25 * (level - 1) * (level + 2)


def level_for_xp(xp):
    level = 1
    while level < MAX_LEVEL and xp >= xp_for_level(level + 1):
        level += 1
    return level


def title_for_level(level):
    title = TITLES[0][1]
    for min_level, name in TITLES:
        if level >= min_level:
            title = name
    return title


def level_info(xp):
    level = level_for_xp(xp)
    floor = xp_for_level(level)
    info = {"level": level, "title": title_for_level(level), "xp": xp, "into_level": xp - floor}
    if level >= MAX_LEVEL:
        info.update(level_span=0, to_next=0, progress=100)
    else:
        ceil = xp_for_level(level + 1)
        info.update(level_span=ceil - floor, to_next=ceil - xp, progress=round(100 * (xp - floor) / (ceil - floor)))
    return info


# ----------------------------------------------------------------------------- game-type skills
TIER_NAMES = ["–", "Bronze", "Silber", "Gold", "Meister"]
# Quiz points (0–10 per quiz, see gameFiles/services/leaderboard.py) collected in one game type.
SKILL_THRESHOLDS = (10, 40, 100, 200)
CROWN_MIN_WINS = 3


def skill_info(points):
    tier = sum(1 for t in SKILL_THRESHOLDS if points >= t)
    nxt = SKILL_THRESHOLDS[tier] if tier < len(SKILL_THRESHOLDS) else None
    floor = SKILL_THRESHOLDS[tier - 1] if tier else 0
    progress = 100 if nxt is None else round(100 * (points - floor) / (nxt - floor))
    return {"tier": tier, "tier_name": TIER_NAMES[tier], "points": points, "next": nxt, "progress": progress}


# ----------------------------------------------------------------------------- badges
RARITY_XP = {"common": 25, "rare": 50, "epic": 100}
RARITY_LABELS = {"common": "Gewöhnlich", "rare": "Selten", "epic": "Episch"}

CATEGORIES = [
    ("milestones", "Meilensteine"),
    ("performance", "Leistung"),
    ("gametypes", "Spielarten"),
    ("team", "Teamplay"),
    ("host", "Quizmaster"),
    ("loyalty", "Treue"),
    ("community", "Community"),
    ("seasons", "Saisons"),
    ("stakes", "Tipps & Einsätze"),
    ("noxt", "noxt!-Pass"),
    ("fun", "Spaß & Geheimes"),
]


@dataclass(frozen=True)
class Badge:
    key: str
    name: str
    description: str
    category: str
    icon: str = "fa-solid fa-award"
    rarity: str = "common"
    counter: str | None = None   # Progress counter compared with ``target``; None: awarded on an event
    target: int = 0
    repeatable: bool = False     # event badges that can be earned again (bonus XP only the first time)
    secret: bool = False         # condition hidden until unlocked
    private: bool = False        # only the owner sees it

    @property
    def xp(self):
        return RARITY_XP[self.rarity]

    @property
    def rarity_label(self):
        return RARITY_LABELS[self.rarity]


def _milestone(key, name, counter, target, rarity, icon, text):
    return Badge(key, name, text, "milestones", icon=icon, rarity=rarity, counter=counter, target=target)


STATIC_BADGES = [
    # Meilensteine
    _milestone("quizzes_1", "Erstes Quiz", "quizzes", 1, "common", "fa-solid fa-flag", "Dein erstes gewertetes Quiz."),
    _milestone("quizzes_10", "Stammspieler", "quizzes", 10, "common", "fa-solid fa-user-check", "10 Quizze gespielt."),
    _milestone("quizzes_50", "Quizveteran", "quizzes", 50, "rare", "fa-solid fa-medal", "50 Quizze gespielt."),
    _milestone("quizzes_100", "Quizlegende", "quizzes", 100, "epic", "fa-solid fa-landmark", "100 Quizze gespielt."),
    _milestone("wins_1", "Erster Sieg", "wins", 1, "common", "fa-solid fa-trophy", "Dein erster Quizsieg."),
    _milestone("wins_10", "Siegertyp", "wins", 10, "common", "fa-solid fa-trophy", "10 Quizze gewonnen."),
    _milestone("wins_25", "Champion", "wins", 25, "rare", "fa-solid fa-trophy", "25 Quizze gewonnen."),
    _milestone("wins_50", "Unaufhaltsam", "wins", 50, "epic", "fa-solid fa-trophy", "50 Quizze gewonnen."),
    # The shown rating rises for everyone at first (the uncertainty shrinks), hence the high marks.
    _milestone("rating_1300", "Aufsteiger", "rating", 1300, "common", "fa-solid fa-arrow-trend-up",
               "Rating 1300 erreicht (zählt ab dem 5. gewerteten Quiz)."),
    _milestone("rating_1450", "Elite", "rating", 1450, "rare", "fa-solid fa-gem",
               "Rating 1450 erreicht (zählt ab dem 5. gewerteten Quiz)."),
    _milestone("rating_1600", "Großmeister", "rating", 1600, "epic", "fa-solid fa-chess-king",
               "Rating 1600 erreicht (zählt ab dem 5. gewerteten Quiz)."),

    # Leistung
    Badge("landslide", "Kantersieg", "Gewonnen mit mindestens doppelt so vielen Punkten wie das zweitbeste Team.",
          "performance", icon="fa-solid fa-hammer", repeatable=True),
    Badge("photo_finish", "Fotofinish", "Allein gewonnen, mit genau einem Punkt Vorsprung.",
          "performance", icon="fa-solid fa-camera", repeatable=True),
    Badge("giant_killer", "Riesentöter", "Gewonnen, obwohl dein Team vorher unter 25 % Siegchance hatte.",
          "performance", icon="fa-solid fa-dragon", rarity="rare", repeatable=True),
    Badge("hattrick", "Hattrick", "3 Quizze in Folge gewonnen.", "performance", icon="fa-solid fa-fire", repeatable=True),
    Badge("win_streak_5", "Siegesserie", "5 Quizze in Folge gewonnen.", "performance", icon="fa-solid fa-fire-flame-curved",
          rarity="rare", counter="streak", target=5),
    Badge("lone_wolf", "Einzelkämpfer", "Allein als Team gewonnen, gegen mindestens ein Team mit zwei oder mehr Spielern.",
          "performance", icon="fa-solid fa-user-ninja", rarity="rare", repeatable=True),

    # Spielarten (dazu je Spielart ein "Profi"-Badge, siehe game_type_badges)
    Badge("allrounder", "Allrounder", "In jeder Spielart mindestens einmal gewonnen.", "gametypes",
          icon="fa-solid fa-shapes", rarity="epic"),
    Badge("crown", "Kronenträger", f"Die Krone einer Spielart erobert (die meisten Siege, mindestens {CROWN_MIN_WINS}).",
          "gametypes", icon="fa-solid fa-crown", rarity="rare", repeatable=True),

    # Teamplay
    Badge("new_partner", "Neue Gesichter", "Zum ersten Mal mit jemandem im selben Team gespielt.", "team",
          icon="fa-solid fa-handshake", repeatable=True),
    Badge("teamplayer", "Teamplayer", "Mit 5 verschiedenen Partnern gewonnen.", "team",
          icon="fa-solid fa-people-group", counter="partners_won", target=5),
    Badge("networker", "Netzwerker", "Mit 10 verschiedenen Partnern gewonnen.", "team",
          icon="fa-solid fa-diagram-project", rarity="rare", counter="partners_won", target=10),
    Badge("dream_team", "Dream Team", "5 Siege mit derselben Person im Team.", "team",
          icon="fa-solid fa-heart", rarity="rare", counter="best_duo", target=5),

    # Quizmaster
    Badge("host_1", "Erste Moderation", "Dein erstes Quiz als Quizmaster.", "host", icon="fa-solid fa-microphone",
          counter="hosts", target=1),
    Badge("host_5", "Moderator", "5 Quizze moderiert.", "host", icon="fa-solid fa-microphone", counter="hosts", target=5),
    Badge("host_20", "Showmaster", "20 Quizze moderiert.", "host", icon="fa-solid fa-microphone-lines",
          rarity="rare", counter="hosts", target=20),
    Badge("host_50", "Quiz-Ikone", "50 Quizze moderiert.", "host", icon="fa-solid fa-star", rarity="epic",
          counter="hosts", target=50),
    Badge("host_all_types", "Vielseitig", "Jede Spielart mindestens einmal moderiert.", "host",
          icon="fa-solid fa-layer-group", rarity="rare", counter="hosted_all_types", target=1),
    Badge("crowd_favourite", "Publikumsliebling",
          "5 moderierte Quizze mit Ø mindestens 4,5 Sternen (je mindestens 3 Bewertungen).", "host",
          icon="fa-solid fa-heart-circle-check", rarity="rare", counter="loved_quizzes", target=5),
    Badge("star_shower", "Sternenhagel", "Ein moderiertes Quiz mit lauter 5-Sterne-Bewertungen (mindestens 4).",
          "host", icon="fa-solid fa-star", rarity="rare", repeatable=True),
    Badge("double_shift", "Doppelschicht", "Zwei Quizze an einem Tag moderiert.", "host",
          icon="fa-solid fa-clock", secret=True),
    Badge("tough_crowd", "Harte Kritik", "Ein moderiertes Quiz mit Ø unter 2 Sternen (mindestens 3 Bewertungen).",
          "host", icon="fa-solid fa-cloud-rain", private=True),

    # Treue
    Badge("regulars_5", "Stammgast", "5 Quizze deines Wettbewerbs in Folge dabei (spielend oder moderierend).",
          "loyalty", icon="fa-solid fa-couch", counter="best_presence_streak", target=5),
    Badge("regulars_10", "Inventar", "10 Quizze deines Wettbewerbs in Folge dabei.", "loyalty",
          icon="fa-solid fa-couch", rarity="rare", counter="best_presence_streak", target=10),
    Badge("regulars_20", "Urgestein", "20 Quizze deines Wettbewerbs in Folge dabei.", "loyalty",
          icon="fa-solid fa-mountain", rarity="epic", counter="best_presence_streak", target=20),
    Badge("year_rings", "Jahresringe", "12 Monate in Folge bei mindestens einem Quiz dabei.", "loyalty",
          icon="fa-solid fa-tree", rarity="epic", counter="month_streak", target=12),

    # Community
    Badge("critic_10", "Kritiker", "10 Quizze bewertet.", "community", icon="fa-solid fa-pen-nib",
          counter="reviews", target=10),
    Badge("critic_50", "Feuilletonist", "50 Quizze bewertet.", "community", icon="fa-solid fa-newspaper",
          rarity="rare", counter="reviews", target=50),
    Badge("collector_25", "Sammler", "25 öffentliche Elemente (Bilder, Sounds, Fragen …) beigesteuert.",
          "community", icon="fa-solid fa-box-archive", counter="elements", target=25),
    Badge("collector_100", "Archivar", "100 öffentliche Elemente beigesteuert.", "community",
          icon="fa-solid fa-building-columns", rarity="rare", counter="elements", target=100),
    Badge("founder", "Kategoriegründer", "Eine eigene öffentliche Kategorie angelegt.", "community",
          icon="fa-solid fa-folder-plus", counter="categories", target=1),
    Badge("played_5", "Gespielt!", "Eine deiner Kategorien wurde in 5 Quizzen gespielt.", "community",
          icon="fa-solid fa-gamepad", rarity="rare", counter="best_category_plays", target=5),

    # Saisons
    Badge("season_champion", "Quizmeister", "Eine Saison gewonnen.", "seasons", icon="fa-solid fa-trophy",
          rarity="epic", repeatable=True),
    Badge("season_podium", "Podest", "In einer Saison unter den ersten drei.", "seasons",
          icon="fa-solid fa-ranking-star", rarity="rare", repeatable=True),
    Badge("season_regular", "Saisonteilnehmer", "In einer Saison genug Quizze für die Wertung gespielt.", "seasons",
          icon="fa-solid fa-calendar-check", repeatable=True),

    # Tipps & Einsätze
    Badge("tip_first", "Erster Tipp", "Deinen ersten Tipp abgegeben (und abgerechnet bekommen).", "stakes",
          icon="fa-solid fa-ticket", counter="tips", target=1),
    Badge("tip_oracle", "Orakel", "5 Tipps gewonnen.", "stakes", icon="fa-solid fa-eye", rarity="rare",
          counter="tips_won", target=5),
    Badge("tip_underdog", "Außenseiter-Riecher", "Einen Tipp auf ein Team mit unter 30 % Siegchance gewonnen.",
          "stakes", icon="fa-solid fa-dog", rarity="rare", repeatable=True),
    Badge("bounty_hunter", "Kopfgeldjäger", "Ein Kopfgeld mitkassiert.", "stakes", icon="fa-solid fa-crosshairs",
          repeatable=True),
    Badge("fair_play", "Fair Play", "5 Quizze mit fairen Teams aus dem Teamgenerator gespielt.", "stakes",
          icon="fa-solid fa-scale-balanced", counter="fair_quizzes", target=5),

    # noxt!-Pass (only with the Kickerliga installed)
    Badge("double_agent", "Doppelagent", "In derselben Woche ein Kickerspiel und ein Quiz gespielt.", "noxt",
          icon="fa-solid fa-user-secret", rarity="rare"),
    Badge("decathlete", "Zehnkämpfer", "Level 10 im Quiz und in der Kickerliga.", "noxt",
          icon="fa-solid fa-medal", rarity="epic"),

    # Spaß & Geheimes
    Badge("silver_spoon", "Silberner Löffel", "3 Quizze in Folge auf Platz 2.", "fun", icon="fa-solid fa-spoon",
          secret=True, private=True),
    Badge("red_lantern", "Rote Laterne", "Letzter Platz ohne einen einzigen Punkt.", "fun",
          icon="fa-solid fa-lightbulb", repeatable=True, private=True),
]


def game_type_badge_key(game_type_id):
    return f"gametype_{game_type_id}"


PROFI_WINS = 5


def game_type_badges(game_types):
    """One "Profi" badge per game type (5 wins in it)."""
    return [Badge(game_type_badge_key(gt.pk), f"{gt.name_de}-Profi", f"{PROFI_WINS} Siege in „{gt.name_de}“.",
                  "gametypes", icon="fa-solid fa-puzzle-piece") for gt in game_types]


def all_badges(game_types, with_kicker=True):
    """The catalogue; the noxt!-Pass badges only with the Kickerliga installed (and, if
    ``with_kicker`` is False, e.g. for an organisation without it, not at all)."""
    from django.apps import apps

    badges = [b for b in STATIC_BADGES if b.category != "noxt" or (with_kicker and apps.is_installed("kicker"))]
    # Game-type badges go right before "Allrounder".
    index = next(i for i, b in enumerate(badges) if b.key == "allrounder")
    return badges[:index] + game_type_badges(game_types) + badges[index:]


def badges_by_key(game_types, with_kicker=True):
    return {badge.key: badge for badge in all_badges(game_types, with_kicker)}
