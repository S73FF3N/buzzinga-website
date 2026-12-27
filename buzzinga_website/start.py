"""The start page at "/": the apps the person can use, and the organisation management for its admins.

Buzzinga lives under /buzzinga/ (content and Quizliga), the Kickerliga under /kicker/. The old
addresses /gameFiles/… and /quizliga/… answer with a permanent redirect (308: method and body stay,
so programs that post there keep working).
"""

from django.apps import apps
from django.http import HttpResponsePermanentRedirect
from django.shortcuts import render
from django.urls import NoReverseMatch, reverse

from accounts.app_limit import visible_app
from organizations.access import can_manage, enabled_apps
from organizations.current import current_org
from organizations.models import BUZZINGA, KICKER, Organization

from .new_organization import may_create


def _url(name):
    try:
        return reverse(name)
    except NoReverseMatch:
        return ""


def app_cards(request):
    """The apps to show, only one for people limited to it (``accounts.app_limit``)."""
    only = visible_app(request)
    return [card for card in _all_cards(request, only) if only in (None, card["key"])]


def _all_cards(request, only):
    """Buzzinga always (its content is public), the Kickerliga where the current
    organisation has it. ``locked`` with a hint if signing in or a membership is still missing."""
    user = request.user
    org = current_org(request) if user.is_authenticated else None
    org_apps = enabled_apps(org)
    cards = [{
        "key": BUZZINGA, "name": "Buzzinga", "icon": "fa-solid fa-lightbulb", "url": _url("home"),
        "text": "Quizze spielen und selbst erstellen"
                + (" – und die Quizliga deiner Organisation." if BUZZINGA in org_apps else "."),
    }]
    if apps.is_installed("kicker") and _url("kicker:dashboard"):
        if KICKER in org_apps:
            cards.append({"key": KICKER, "name": "Kickerliga", "icon": "fa-solid fa-futbol",
                          "url": _url("kicker:dashboard"), "text": "Tischkicker: Spiele, Rangliste, Turniere."})
        elif not user.is_authenticated:
            cards.append({"key": KICKER, "name": "Kickerliga", "icon": "fa-solid fa-futbol",
                          "url": _url("kicker:dashboard"), "text": "Für Mitglieder einer Organisation: anmelden.",
                          "locked": True})
        elif only == KICKER:
            cards.append({"key": KICKER, "name": "Kickerliga", "icon": "fa-solid fa-futbol",
                          "url": _url("organizations:home"), "locked": True,
                          "text": "Für Mitglieder einer Organisation."})
    return cards


def start(request):
    org = current_org(request) if request.user.is_authenticated else None
    return render(request, "start.html", {
        "cards": app_cards(request), "org": org,
        "manage": org is not None and can_manage(request.user, org),
        "without_apps": (Organization.objects.filter(active=True).exclude(apps__enabled=True)
                         if request.user.is_superuser else []),
        "may_create": request.user.is_authenticated and may_create(request.user),
    })


def legacy_redirect(prefix):
    """A view that sends /<old>/<rest> to ``prefix`` + <rest> (query string kept)."""
    def view(request, rest=""):
        query = request.META.get("QUERY_STRING", "")
        response = HttpResponsePermanentRedirect(prefix + rest + (f"?{query}" if query else ""))
        response.status_code = 308
        return response

    return view


def moved(pattern_name, query=None, drop=(), **rename):
    """A view for an old address whose page now has the URL name ``pattern_name``: a 308 there.

    The old URL's keyword arguments are passed on; ``rename`` maps new names to old ones
    (``pk="id"``), ``query`` maps a query parameter to an old argument (``{"spielart": "game_type"}``),
    ``drop`` names old arguments the new address no longer needs.
    The query string of the request is kept.
    """
    def view(request, **kwargs):
        args = {new: kwargs.pop(old) for new, old in rename.items()}
        extra = {param: kwargs.pop(old) for param, old in (query or {}).items()}
        args.update({key: value for key, value in kwargs.items() if key not in drop})
        target = reverse(pattern_name, kwargs=args)
        params = request.GET.copy()
        for key, value in extra.items():
            params[key] = value
        response = HttpResponsePermanentRedirect(target + (f"?{params.urlencode()}" if params else ""))
        response.status_code = 308
        return response

    return view
