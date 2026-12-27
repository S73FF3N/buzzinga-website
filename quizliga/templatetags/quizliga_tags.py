from django import template
from django.utils.html import format_html, format_html_join

register = template.Library()


@register.simple_tag
def stars(value, size=""):
    """Five star icons for ``value`` (0–5, halves rounded), e.g. ★★★⯪☆."""
    if value is None:
        return ""
    halves = round(float(value) * 2)
    icons = []
    for i in range(5):
        filled = halves - 2 * i
        icons.append("fa-solid fa-star" if filled >= 2 else "fa-solid fa-star-half-stroke" if filled == 1
                     else "fa-regular fa-star")
    return format_html(
        '<span class="quiz-stars text-warning {}" title="{} von 5 Sternen">{}</span>',
        size, f"{float(value):.1f}".replace(".", ","),
        format_html_join("", '<i class="{}"></i>', ((icon,) for icon in icons)),
    )


@register.filter
def signed(value):
    return f"{value:+d}" if value else "±0"


@register.filter
def percent(value):
    return "" if value is None else f"{value * 100:.0f} %"


@register.simple_tag
def avatar(user, portraits, size=""):
    """The user's avatar (with frame and background from the quiz shop) from ``portraits``
    (see ``quizliga.avatar.portraits``), or the initials of their display name."""
    entry = (portraits or {}).get(getattr(user, "pk", None)) or {}
    css = " ".join(part for part in ("ql-avatar", size, entry.get("classes", "")) if part)
    if entry.get("svg"):
        return format_html('<span class="{}" aria-hidden="true">{}</span>', css, entry["svg"])
    name = entry.get("name") or (user.username if user else "?")
    initials = "".join(part[0] for part in name.split()[:2]).upper() or "?"
    return format_html('<span class="{}" aria-hidden="true">{}</span>', css, initials)


@register.simple_tag
def player_name(user, portraits):
    """The display name in the colour bought in the quiz shop; the username as tooltip."""
    entry = (portraits or {}).get(getattr(user, "pk", None)) or {}
    name = entry.get("name") or user.username
    css = " ".join(part for part in ("ql-name", entry.get("name_class", "")) if part)
    if name != user.username:
        return format_html('<span class="{}" title="@{}">{}</span>', css, user.username, name)
    return format_html('<span class="{}">{}</span>', css, name)


@register.filter
def qname(user):
    """Display name of a single user (one query; in lists use ``player_name`` with portraits)."""
    from ..names import name_of

    return name_of(user)

# Grouped by task: Quizabende covers results and plans, Ich covers profile, badges and shop.
NAV = [
    ("uebersicht", "Übersicht", "quizliga:overview"),
    ("quizabende", "Quizabende", "quizliga:results"),
    ("rangliste", "Rangliste", "quizliga:leaderboard"),
    ("saisons", "Saisons", "quizliga:seasons"),
    ("teams", "Teams & Tipps", "quizliga:teams"),
    ("ich", "Ich", "quizliga:me"),
]


@register.inclusion_tag("quizliga/_nav.html", takes_context=True)
def quizliga_nav(context, active=""):
    """The sub-navigation of all Quizliga pages, with the user's balance."""
    from django.urls import reverse

    from ..services.wallet import balance

    request = context.get("request")
    user = getattr(request, "user", None)
    logged_in = bool(user and user.is_authenticated)
    items = [{"key": key, "label": label, "url": reverse(name), "active": key == active}
             for key, label, name in NAV if logged_in or key == "uebersicht"]
    org = getattr(request, "quiz_org", None)
    return {"items": items, "balance": balance(user, org) if logged_in and org else None,
            "shop_url": reverse("quizliga:account") if logged_in else ""}


@register.filter
def in_set(value, collection):
    return value in (collection or ())


@register.filter
def split(value):
    return value.split()


@register.filter
def field_named(form, name):
    return form[name]


@register.filter
def get_item(mapping, key):
    """``mapping[key]`` in templates (``None`` if missing)."""
    return (mapping or {}).get(key)
