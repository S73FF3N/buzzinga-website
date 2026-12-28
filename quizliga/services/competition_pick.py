"""Which competition the Rangliste and the Ergebnisse show, and the pills to switch it.

``?competition=<pk>`` picks one (and remembers it as the current competition), ``?competition=`` all of
them; without the parameter the current competition is shown. With only one competition there is
nothing to pick: its name is shown instead.
"""

from organizations.current import current_competition, switch_competition
from organizations.models import BUZZINGA

# Query parameters that belong to a choice within one competition and are dropped when switching.
DROPPED = ("competition", "saison", "seite")


def pick(request, org):
    """``{"competition": the chosen one or None (all), "choices": pills (empty if there is only one),
    "single": the only competition or None}``."""
    from gameFiles.models import quiz_competitions

    competitions = list(quiz_competitions(org))
    raw = request.GET.get("competition")
    if raw is None:
        competition = current_competition(request, BUZZINGA)
    elif raw == "":
        competition = None
    else:
        competition = (quiz_competitions(org, include_archived=True).filter(pk=raw).first()
                       if raw.isdigit() else None)
        if competition is not None:
            switch_competition(request, competition)
    if competition is not None and competition not in competitions:  # an archived one, chosen to read it
        competitions.append(competition)

    choices = []
    if len(competitions) > 1:
        for key, label in [("", "Alle")] + [(str(c.pk), c.name + (" (archiviert)" if c.archived else ""))
                                            for c in competitions]:
            query = request.GET.copy()
            for name in DROPPED:
                query.pop(name, None)
            query["competition"] = key
            active = key == (str(competition.pk) if competition else "")
            choices.append({"label": label, "url": f"?{query.urlencode()}", "active": active})
    return {"competition": competition, "choices": choices,
            "single": competitions[0] if len(competitions) == 1 else None}


def filter_data(request, chosen):
    """The request's query with the chosen competition, for ``QuizGameResultFilter``."""
    data = request.GET.copy()
    data["competition"] = chosen["competition"].pk if chosen["competition"] else ""
    return data
