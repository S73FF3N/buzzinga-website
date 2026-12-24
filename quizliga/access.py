"""Who may use the Quizliga: members of an organisation that has Buzzinga switched on.

Everything of the Quizliga (results, rankings, profiles, shop, stakes) belongs to the organisation
the person is working in (``organizations.current.current_org``). Objects of another organisation
answer 404, so nobody learns they exist.
"""

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, render

from organizations.access import can_use_app, members_of
from organizations.current import current_org
from organizations.models import BUZZINGA


def quiz_org(request):
    """The current organisation if the person may use the Quizliga there, else ``None``."""
    org = current_org(request)
    return org if org is not None and can_use_app(request.user, org, BUZZINGA) else None


def quizliga_required(view):
    """Signed in, and the current organisation has Buzzinga: ``request.quiz_org`` is set."""
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        org = quiz_org(request)
        if org is None:
            return render(request, "quizliga/no_access.html", {"org": current_org(request)}, status=403)
        request.quiz_org = org
        return view(request, *args, **kwargs)

    return wrapper


def quizliga_api_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"error": "Nicht angemeldet."}, status=401)
        org = quiz_org(request)
        if org is None:
            return JsonResponse({"error": "Kein Zugriff auf die Quizliga."}, status=403)
        request.quiz_org = org
        return view(request, *args, **kwargs)

    return wrapper


def result_or_404(request, pk, queryset=None):
    from gameFiles.models import QuizGameResult

    queryset = QuizGameResult.objects.all() if queryset is None else queryset
    return get_object_or_404(queryset.of_org(request.quiz_org), pk=pk)


def member_or_404(request, pk):
    """A member of the current organisation."""
    user = members_of(request.quiz_org).filter(pk=pk).first()
    if user is None:
        raise Http404
    return user
