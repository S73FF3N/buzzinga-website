"""People who only get one app.

The site admin makes a link with a random code in the admin ("App-Links"). Opening it is remembered in
the session; the account that signs up or signs in there is then limited to the link's app for good
(``AppLimit``). Nobody can pick the app themselves, since the code cannot be guessed.

Not limited: site admins, people who already belong to an organisation, and people who already have a
limit (a second link changes nothing). The site admin lifts or changes a limit in the admin.
"""

from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.cache import never_cache

SESSION_KEY = "app_link"
# Where the apps live. A limited person is sent back to the start page from every other one.
PREFIXES = {"/buzzinga/": "buzzinga", "/kicker/": "kicker", "/mealplanner/": "mealplanner", "/invoices/": "invoices"}


def _link(request):
    from .models import AppLink

    code = request.session.get(SESSION_KEY)
    return AppLink.objects.filter(code=code, active=True).first() if code else None


def limit_of(user):
    """Key of the only app of ``user``, or ``None`` (no limit)."""
    from .models import AppLimit

    if not user.is_authenticated or user.is_superuser:
        return None
    return AppLimit.objects.filter(user=user).values_list("app", flat=True).first()


def visible_app(request):
    """The only app to show: the person's limit, or before signing in the link they opened."""
    if request.user.is_authenticated:
        return limit_of(request.user)
    link = _link(request)
    return link.app if link else None


def apply_link(sender, request, user, **kwargs):
    """Signal receiver (signed up, signed in): the link opened in this session counts for ``user``."""
    from organizations.models import Membership

    from .models import AppLimit

    if request is None or not hasattr(request, "session"):
        return
    link = _link(request)
    if link is None or user.is_superuser or Membership.objects.current().filter(user=user).exists():
        return
    AppLimit.objects.get_or_create(user=user, defaults={"app": link.app, "link": link})


@never_cache
def open_link(request, code):
    from .models import AppLink

    link = get_object_or_404(AppLink, code=code, active=True)
    request.session[SESSION_KEY] = link.code
    if request.user.is_authenticated:
        apply_link(None, request, request.user)
    return redirect("start")


class AppLimitMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        app = next((app for prefix, app in PREFIXES.items() if request.path_info.startswith(prefix)), None)
        if app is not None and limit_of(request.user) not in (None, app):
            return redirect("start")
        return self.get_response(request)
