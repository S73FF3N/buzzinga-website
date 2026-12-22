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
    (see ``quizliga.avatar.portraits``), or their initials."""
    entry = (portraits or {}).get(getattr(user, "pk", None)) or {}
    css = " ".join(part for part in ("ql-avatar", size, entry.get("classes", "")) if part)
    if entry.get("svg"):
        return format_html('<span class="{}" aria-hidden="true">{}</span>', css, entry["svg"])
    name = (user.get_full_name() or user.username) if user else "?"
    initials = "".join(part[0] for part in name.split()[:2]).upper() or "?"
    return format_html('<span class="{}" aria-hidden="true">{}</span>', css, initials)


@register.simple_tag
def player_name(user, portraits):
    """The username in the colour bought in the quiz shop."""
    entry = (portraits or {}).get(getattr(user, "pk", None)) or {}
    if entry.get("name_class"):
        return format_html('<span class="{}">{}</span>', entry["name_class"], user.username)
    return user.username


@register.filter
def get_item(mapping, key):
    return (mapping or {}).get(key)
