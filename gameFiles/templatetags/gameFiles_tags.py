from django import template

register = template.Library()

@register.filter
def to_class_name(value):
    return value.__class__.__name__

@register.filter
def getattribute(obj, attr):
    return getattr(obj, attr)

@register.filter
def get_label(field):
    return field.label

@register.filter
def get_errors(field):
    """Returns errors of a form field"""
    if hasattr(field, 'errors'):
        return field.errors
    return None

@register.filter
def get_field(form, field_name):
    """
    Returns a form field by its name using dictionary-style access
    """
    try:
        return form[field_name]
    except (KeyError, TypeError):
        return None

AREAS = {"play": "spielen", "quizliga": "quizliga", "create": "erstellen", "offline": "offline"}


@register.simple_tag(takes_context=True)
def buzzinga_area(context):
    """The area of Buzzinga the page belongs to: spielen, quizliga, erstellen, offline or "" (start page).

    By URL namespace; the editors and the content table still live under /buzzinga/spiele/ and
    /accounts/profile/ and belong to Erstellen, the downloads belong to Spielen.
    """
    request = context.get("request")
    match = getattr(request, "resolver_match", None)
    if match is None:
        return ""
    if match.namespace in AREAS:
        return AREAS[match.namespace]
    name = match.url_name or ""
    if match.namespace == "gamefiles":
        return "spielen" if name.endswith("-download") else "erstellen"
    if match.namespace == "accounts" and name.startswith(("profile", "download")):
        return "erstellen"
    return ""
