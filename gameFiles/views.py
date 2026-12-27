import datetime
from django.shortcuts import render, get_object_or_404, redirect
from django.http import Http404, JsonResponse, HttpResponse, HttpResponseRedirect
from django.views.generic import FormView, CreateView, UpdateView, DeleteView
from django.conf import settings
from django.urls import reverse
from django.contrib.auth.models import User
from django.core.serializers import serialize
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.files.base import ContentFile
from django.contrib import messages
from django.db import transaction
from django.db.models import Count, OuterRef, Q, Subquery, IntegerField
from django.utils import timezone
from django.db.models.expressions import Value
from django.db.models.functions import Coalesce

from .models import GameType, Category, Image, Sound, Question, Hints, WhoKnowsMore, WhoKnowsMoreElement, Sort, SORT_GAME_TYPE_ID, QuizGameResult
from .forms import CategoryForm, ImageForm, ImageEditForm, SoundForm, QuestionForm, WhoKnowsMoreForm, WhoKnowsMoreElementFormSet, WhoKnowsMoreElementFormSetUpdate, ImageDownloadForm, SoundDownloadForm, QuestionDownloadForm, HintForm, HintDownloadForm, WhoKnowsMoreDownloadForm, SortForm, SortElementFormSet, SortElementFormSetUpdate, SortDownloadForm, SolutionForm
from .filters import QuizGameResultFilter
from .services.leaderboard import compute_leaderboard
from .services.quiz_results import open_results_for
from .services import editor, play
from quizliga.models import RatingSnapshot
from quizliga.services import rating, reviews
from quizliga.services import seasons as quiz_seasons
from quizliga.services import stakes as quiz_stakes
from quizliga.models import QuizBounty
from quizliga.services.profile import levels_for
from quizliga import names as quiz_names
from quizliga import avatar as quiz_avatar
from quizliga.access import quizliga_api_required, quizliga_required
from organizations.access import participants_of
from organizations.current import current_competition, current_org, switch_competition
from organizations.models import BUZZINGA

from dal import autocomplete
from itertools import chain
from io import BytesIO
import zipfile
import tempfile
import json
from pathlib import Path
from PIL import ImageFont, ImageDraw
from PIL import Image as PILImage
from rest_framework import serializers as srlz
from rest_framework.renderers import JSONRenderer
import logging
logger = logging.getLogger(__name__)

LEADERBOARD_TABS = ('rating', 'klassisch', 'quizmaster')


ELEMENT_MODELS = (Image, Sound, Question, Hints, WhoKnowsMore, Sort)

# Spielart → name of the element model in the URL names (``<key>-create`` …) and in the editors.
ELEMENT_KEYS = {1: "image", 2: "sound", 3: "hint", 4: "question", 5: "whoknowsmore", SORT_GAME_TYPE_ID: "sort"}


def with_element_count(queryset, public_only=True, name="file_count"):
    """``queryset`` of categories annotated with the number of their elements (questions)."""
    def count(model):
        elements = model.objects.filter(category=OuterRef('pk'))
        if public_only:
            elements = elements.filter(private_new=False)
        return Coalesce(Subquery(elements.values('category').annotate(count=Count('id')).values('count'),
                                 output_field=IntegerField()), Value(0))

    total = count(ELEMENT_MODELS[0])
    for model in ELEMENT_MODELS[1:]:
        total = total + count(model)
    return queryset.annotate(**{name: total})


def public_quizzes():
    """Published quizzes with at least one published question, newest first."""
    return (with_element_count(Category.objects.filter(private=False, game_type__available=True))
            .filter(file_count__gt=0).select_related('game_type').order_by('-created_on'))


def home(request):
    """Start page of Buzzinga: the four areas, in the order of their priority."""
    from quizliga.access import quiz_org
    from buzzinga_website.new_organization import may_create

    newest = list(public_quizzes()[:6])
    featured = _quiz_of_the_day(request.user)
    member = request.user.is_authenticated and quiz_org(request) is not None
    drafts = (Category.objects.filter(created_by=request.user).order_by('-created_on')[:3]
              if request.user.is_authenticated else [])
    return render(request, 'home.html', {
        'newest_quizzes': newest,
        'featured': featured,
        'playable': play.playable_game_types(),
        'game_types': GameType.objects.filter(available=True),
        'quizliga_member': member,
        'may_create_org': request.user.is_authenticated and may_create(request.user),
        'my_latest': drafts,
    })


def _quiz_of_the_day(user):
    """Today's quiz (the choice is cached for the day), with what the start page shows of it."""
    from django.core.cache import cache

    day = timezone.localdate()
    key = f"play:quiz-of-the-day:{day.isoformat()}"
    pk = cache.get(key)
    if pk is None:
        chosen = play.quiz_of_the_day(day)
        pk = chosen.pk if chosen else 0
        cache.set(key, pk, 60 * 60)
    category = Category.objects.filter(pk=pk).select_related('game_type').first() if pk else None
    kind = play.playable(category, user) if category else None
    if not kind:
        return None
    top, _ = play.leaderboard(category, limit=1)
    return {'category': category, 'kind': kind, 'length': play.LENGTHS[kind][0], 'plays': play.plays_of(category),
            'leader': top[0] if top else None, 'best': play.best_of(category, user)}


def catalog(request):
    """Bereich Spielen: all published quizzes, filtered by Spielart (``?spielart=<id>``)."""
    game_types = GameType.objects.filter(available=True)
    quizzes = public_quizzes()
    selected = None
    wanted = request.GET.get('spielart', '')
    if wanted.isdigit():
        selected = game_types.filter(pk=wanted).first()
        if selected:
            quizzes = quizzes.filter(game_type=selected)
    query = request.GET.get('q', '').strip()
    if query:
        quizzes = quizzes.filter(name_de__icontains=query)
    online = request.GET.get('online') == '1'
    if online:
        quizzes = quizzes.filter(game_type__in=play.playable_game_types())
    quizzes = quizzes.annotate(plays=Count('play_rounds', filter=Q(play_rounds__finished_at__isnull=False,
                                                                     play_rounds__preview=False), distinct=True))
    order = request.GET.get('sortierung', 'neu')
    if order == 'beliebt':
        quizzes = quizzes.order_by('-plays', '-created_on')
    elif order == 'name':
        quizzes = quizzes.order_by('name_de')
    else:
        order = 'neu'
    params = request.GET.copy()
    params.pop('sortierung', None)
    base = params.urlencode()
    orders = [{'key': key, 'label': label, 'active': key == order,
               'url': '?' + '&'.join(p for p in (base, f'sortierung={key}') if p)}
              for key, label in (('neu', 'Neu'), ('beliebt', 'Beliebt'), ('name', 'A–Z'))]
    return render(request, 'catalog.html', {
        'quizzes': quizzes, 'game_types': game_types, 'selected': selected, 'query': query, 'online': online,
        'playable': play.playable_game_types(), 'orders': orders,
    })


def category_detail(request, pk):
    """The page of one quiz: what it is, and how to play it (online soon, offline by download)."""
    category = get_object_or_404(Category.objects.select_related('game_type', 'created_by'), pk=pk)
    if not play.may_view(category, request.user):
        raise Http404
    kind = play.playable(category, request.user)
    lengths = play.length_choices(kind, play.elements(category, request.user, kind).count()) if kind else []
    leaders, own_entry = play.standing(category, request.user) if kind and not category.private else ([], None)

    # Mapping game type IDs to download URLs
    download_urls = {
        1: "gamefiles:sound-download",
        2: "gamefiles:image-download",
        3: "gamefiles:hint-download",
        4: "gamefiles:question-download",
        5: "gamefiles:whoknowsmore-download",
        SORT_GAME_TYPE_ID: "gamefiles:sort-download",
    }

    # Get the correct download URL based on category type
    category_download_url = download_urls.get(category.game_type.id, "gamefiles:whoknowsmore-download")

    return render(request, 'category_detail.html', {
        'category': category,
        "category_download_url": category_download_url,
        "review_summary": reviews.category_summary(category),
        "own": editor.may_edit_quiz(category, request.user),
        "kind": kind,
        "lengths": lengths,
        "default_length": play.default_length(lengths),
        "plays": play.plays_of(category),
        "best": play.best_of(category, request.user),
        "leaders": leaders,
        "own_entry": own_entry,
        "ranked_length": play.ranked_length(category, kind) if kind else 0,
    })


def my_quizzes(request):
    """Bereich Erstellen: the quizzes of the signed-in person; for guests what the area offers."""
    if not request.user.is_authenticated:
        return render(request, 'my_quizzes.html', {'game_types': GameType.objects.filter(available=True)})
    categories = with_element_count(
        with_element_count(Category.objects.filter(created_by=request.user), public_only=False, name='total'),
    ).select_related('game_type').order_by('-created_on')
    quizzes = [{
        'category': c,
        'status': editor.STATUS_LABELS[editor.status(c)],
        'add_url': reverse(f"gamefiles:{ELEMENT_KEYS[c.game_type_id]}-create") + f"?category={c.pk}"
        if c.game_type_id in ELEMENT_KEYS else None,
        'reviews': reviews.category_summary(c),
    } for c in categories]
    return render(request, 'my_quizzes.html', {
        'quizzes': quizzes,
        'drafts': sum(1 for q in quizzes if q['category'].private),
        'published': sum(1 for q in quizzes if not q['category'].private),
        'may_publish': editor.is_redaktion(request.user),
        'to_review': editor.review_queue().count() if editor.is_redaktion(request.user) else 0,
    })


def offline_home(request):
    """Bereich Offline: the Windows game for quiz nights with buzzers, all in one place."""
    return render(request, 'offline_home.html', {'game_types': GameType.objects.filter(available=True)})


class SuccessUrlMixin:
    """Back to the quiz editor after saving; questions added or changed by someone outside the Redaktion go
    (back) to the Redaktion (``review_hook``: "added" or "changed")."""
    review_hook = None

    def get_success_url(self):
        obj = getattr(self, 'object', None)
        user = self.request.user
        if obj is not None and not isinstance(obj, Category) and getattr(obj, 'category_id', None):
            if self.review_hook == 'added':
                editor.added_by(obj, user)
            elif self.review_hook == 'changed':
                editor.changed_by(obj, user)
            category = obj.category
        else:
            category = obj if isinstance(obj, Category) and obj.pk else None
        if category is not None and editor.may_edit_quiz(category, user):
            return reverse('create:editor', args=[category.pk])
        return reverse('create:my-quizzes')


class OwnerRequiredMixin:
    """Change or delete only what is one's own: a quiz its author, a question the person who added it or the
    quiz's author; the Redaktion everything. Anything else answers 404."""

    def get_object(self, queryset=None):
        obj = super().get_object(queryset)
        allowed = (editor.may_edit_quiz(obj, self.request.user) if isinstance(obj, Category)
                   else editor.may_edit_element(obj, self.request.user))
        if not allowed:
            raise Http404
        return obj
    

class CategoryInitialMixin:
    """``?category=<id>`` preselects one of the person's own quizzes (link "Frage hinzufügen")."""

    def get_initial(self):
        initial = super().get_initial()
        wanted = self.request.GET.get('category', '')
        if wanted.isdigit() and Category.objects.filter(pk=wanted, created_by=self.request.user).exists():
            initial['category'] = int(wanted)
        return initial


class CategoryCreateView(LoginRequiredMixin, SuccessUrlMixin, CreateView):
    model = Category
    form_class = CategoryForm
    template_name = 'category-edit.html'

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        self.object = form.save()
        return super().form_valid(form)

    def get_form(self, form_class=None):
        if form_class is None:
            form_class = self.get_form_class()
        return form_class(user=self.request.user, **self.get_form_kwargs())


class CategoryEditView(LoginRequiredMixin, OwnerRequiredMixin, SuccessUrlMixin, UpdateView):
    model = Category
    form_class = CategoryForm
    template_name = 'category-edit.html'

    def get_form(self, form_class=None):
        if form_class is None:
            form_class = self.get_form_class()
        return form_class(user=self.request.user, **self.get_form_kwargs())


class ImageEditView(LoginRequiredMixin, OwnerRequiredMixin, SuccessUrlMixin, UpdateView):
    review_hook = 'changed'
    model = Image
    form_class = ImageEditForm
    template_name = 'image-edit.html'

    def get_form(self, form_class=None):
        if form_class is None:
            form_class = self.get_form_class()
        return form_class(user=self.request.user, **self.get_form_kwargs())


class SoundEditView(LoginRequiredMixin, OwnerRequiredMixin, SuccessUrlMixin, UpdateView):
    review_hook = 'changed'
    model = Sound
    form_class = SoundForm
    template_name = 'sound-edit.html'

    def get_form(self, form_class=None):
        if form_class is None:
            form_class = self.get_form_class()
        return form_class(user=self.request.user, **self.get_form_kwargs())


class QuestionEditView(LoginRequiredMixin, OwnerRequiredMixin, SuccessUrlMixin, UpdateView):
    review_hook = 'changed'
    model = Question
    form_class = QuestionForm
    template_name = 'question-edit.html'

    def get_form(self, form_class=None):
        if form_class is None:
            form_class = self.get_form_class()
        return form_class(user=self.request.user, **self.get_form_kwargs())


class HintEditView(LoginRequiredMixin, OwnerRequiredMixin, SuccessUrlMixin, UpdateView):
    review_hook = 'changed'
    model = Hints
    form_class = HintForm
    template_name = 'hint-edit.html'

    def get_form(self, form_class=None):
        if form_class is None:
            form_class = self.get_form_class()
        return form_class(user=self.request.user, **self.get_form_kwargs())


class WhoknowsmoreEditView(LoginRequiredMixin, OwnerRequiredMixin, SuccessUrlMixin, UpdateView):
    review_hook = 'changed'
    model = WhoKnowsMore
    form_class = WhoKnowsMoreForm
    template_name = 'who-knows-more-edit.html'
    object = None

    def get_form(self, form_class=None):
        if form_class is None:
            form_class = self.get_form_class()
        return form_class(user=self.request.user, **self.get_form_kwargs())

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        formset = WhoKnowsMoreElementFormSetUpdate(instance=self.object)
        return self.render_to_response(
            self.get_context_data(form=WhoKnowsMoreForm(instance=self.object),
                                  formset=formset,
                                  )
        )

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        form = WhoKnowsMoreForm(data=self.request.POST, instance=self.object)
        if (form := self.get_form()).is_valid() and (formset := WhoKnowsMoreElementFormSetUpdate(self.request.POST, instance=self.object)).is_valid():
            return self.form_valid(form, formset)
        return self.form_invalid(form, formset)

    def form_valid(self, form, formset):
        self.object = form.save()
        instances = formset.save(commit=False)
        for instance in instances:
            instance.category_element = self.object
            instance.count_id = WhoKnowsMoreElement.objects.filter(category_element=self.object).count() + 1
            instance.save()
        return HttpResponseRedirect(self.get_success_url())

    def form_invalid(self, form, formset):
        # Add non-form errors (e.g., from formset.clean()) to messages
        for error in formset.non_form_errors():
            messages.error(self.request, error)
        return self.render_to_response(self.get_context_data(form=form,
                                                             formset=formset))


class SortFormsetMixin(LoginRequiredMixin, SuccessUrlMixin):
    """Create/edit a Sort round together with its elements in one form submission."""
    model = Sort
    form_class = SortForm
    template_name = 'sort-edit.html'
    formset_class = None

    def get_form(self, form_class=None):
        if form_class is None:
            form_class = self.get_form_class()
        return form_class(user=self.request.user, **self.get_form_kwargs())

    def get_context_data(self, **kwargs):
        if 'formset' not in kwargs:
            kwargs['formset'] = self.formset_class(instance=self.object)
        return super().get_context_data(**kwargs)

    def form_valid(self, form):
        # form.instance already carries the submitted reference name, which the
        # formset needs to reject elements that duplicate it.
        formset = self.formset_class(self.request.POST, instance=form.instance)
        if not formset.is_valid():
            return self.render_to_response(self.get_context_data(form=form, formset=formset))
        with transaction.atomic():
            self.object = form.save()
            formset.instance = self.object
            formset.save()
        return HttpResponseRedirect(self.get_success_url())

    def form_invalid(self, form):
        formset = self.formset_class(self.request.POST, instance=form.instance)
        return self.render_to_response(self.get_context_data(form=form, formset=formset))


class SortCreateView(CategoryInitialMixin, SortFormsetMixin, CreateView):
    formset_class = SortElementFormSet
    review_hook = 'added'

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        return super().form_valid(form)


class SortEditView(OwnerRequiredMixin, SortFormsetMixin, UpdateView):
    formset_class = SortElementFormSetUpdate
    review_hook = 'changed'


class BaseDeleteView(LoginRequiredMixin, OwnerRequiredMixin, SuccessUrlMixin, DeleteView):
    #def get(self, request, *args, **kwargs):
    #    # Skip rendering a confirmation page and directly perform deletion
    #    return self.delete(request, *args, **kwargs)
    
    def delete(self, request, *args, **kwargs):
        messages.success(self.request, f"{self.model.__name__} successfully deleted.")
        return super().delete(request, *args, **kwargs)
    
    #template_name = "confirm_delete.html"


class CategoryDeleteView(BaseDeleteView, LoginRequiredMixin):
    def get_success_url(self):
        return reverse('create:my-quizzes')

    model = Category


class ImageDeleteView(BaseDeleteView, LoginRequiredMixin):
    model = Image


class SoundDeleteView(BaseDeleteView, LoginRequiredMixin):
    model = Sound


class QuestionDeleteView(BaseDeleteView, LoginRequiredMixin):
    model = Question


class HintDeleteView(BaseDeleteView, LoginRequiredMixin):
    model = Hints


class WhoknowsmoreDeleteView(BaseDeleteView, LoginRequiredMixin):
    model = WhoKnowsMore


class SortDeleteView(BaseDeleteView, LoginRequiredMixin):
    model = Sort


class ParentCreateView(CategoryInitialMixin, SuccessUrlMixin, CreateView):
    review_hook = 'added'

    def get_form(self, form_class=None):
        return (form_class or self.get_form_class())(user=self.request.user, **self.get_form_kwargs())

    def form_valid(self, form):
        form.instance.created_by = self.request.user
        self.object = form.save()
        return super().form_valid(form)


class ImageCreateView(LoginRequiredMixin, ParentCreateView):
    model = Image
    form_class = ImageForm
    template_name = 'image-edit.html'

    def form_valid(self, form):
        form.instance.created_by = self.request.user

        img = PILImage.open(form.instance.image_file)
        file_name = form.instance.solution
        width, height = img.size

        font_size = max(int(min(width, height) / 50), 10)
        font_path = Path(settings.BASE_DIR) / "static/fonts/Montserrat-Regular.ttf"
        font = ImageFont.truetype(str(font_path), font_size)

        license_urls = {
            "CC0": "https://creativecommons.org/publicdomain/zero/1.0/deed.de",
            "CC BY": "https://creativecommons.org/licenses/by/4.0/deed.de",
            "CC BY-SA": "https://creativecommons.org/licenses/by-sa/3.0/de/",
        }
        text_license = license_urls.get(form.instance.license, "Unknown License")

        text = f"by {form.instance.author} "
        text += "(modified from original) " if form.instance.file_changed else ""
        text += f"licensed under {form.instance.license}"

        img_edit = ImageDraw.Draw(img)
        text_position = (width - font.getsize(text)[0] - 5, height - font.getsize(text)[1] - 20)
        license_position = (width - font.getsize(text_license)[0] - 5, height - font.getsize(text_license)[1] - 5)

        img_edit.text(text_position, text, (222, 222, 222), font=font)
        img_edit.text(license_position, text_license, (222, 222, 222), font=font)

        with BytesIO() as image_io:
            img.save(image_io, format=img.format)
            form.instance.image_file = ContentFile(image_io.getvalue(), f"{file_name}.{img.format.lower()}")

        return super().form_valid(form)


class SoundCreateView(LoginRequiredMixin, ParentCreateView):
    model = Sound
    form_class = SoundForm
    template_name = 'sound-edit.html'


class QuestionCreateView(LoginRequiredMixin, ParentCreateView):
    model = Question
    form_class = QuestionForm
    template_name = 'question-edit.html'


class HintCreateView(LoginRequiredMixin, ParentCreateView):
    model = Hints
    form_class = HintForm
    template_name = 'hint-edit.html'


class WhoknowsmoreCreateView(LoginRequiredMixin, ParentCreateView):
    model = WhoKnowsMore
    form_class = WhoKnowsMoreForm
    template_name = 'who-knows-more-edit.html'
    object = None

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['object'] = self.object  # Ensure `object` is always in context
        return context
    
    def get(self, request, *args, **kwargs):
        form = self.get_form(self.get_form_class())
        formset = WhoKnowsMoreElementFormSet()
        return self.render_to_response(self.get_context_data(form=form, formset=formset))

    def post(self, request, *args, **kwargs):
        form = self.get_form(self.get_form_class())
        formset = WhoKnowsMoreElementFormSet(self.request.POST)

        if form.is_valid() and formset.is_valid():
            return self.form_valid(form, formset)
        else:
            return self.form_invalid(form, formset)

    def form_valid(self, form, formset):
        form.instance.created_by = self.request.user
        self.object = form.save()
        instances = formset.save(commit=False)

        for instance in instances:
            instance.category_element = self.object
            instance.count_id = WhoKnowsMoreElement.objects.filter(category_element=self.object).count() + 1
            instance.save()

        return redirect(self.get_success_url())

    def form_invalid(self, form, formset):
        return self.render_to_response(self.get_context_data(form=form, formset=formset))

class WhoKnowsMoreElementSerializer(srlz.ModelSerializer):
    class Meta:
        model = WhoKnowsMoreElement
        fields = ('count_id', 'answer')


class WhoKnowsMoreSerializer(srlz.ModelSerializer):
    answers = WhoKnowsMoreElementSerializer(many=True)

    class Meta:
        model = WhoKnowsMore
        fields = ('id', 'solution', 'answers')


class BaseDownloadView(LoginRequiredMixin, FormView):
    """Base class for all download views to reduce redundancy."""
    
    template_name = 'sound-download.html'

    def get_success_url(self):
        category = Category.objects.get(pk=self.kwargs['category_id'])
        return reverse('play:quiz', args=[category.id])

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        category = Category.objects.get(pk=self.kwargs['category_id'])
        ctx.update({
            'category_id': self.kwargs['category_id'],
            'game_type_id': category.game_type.id
        })
        return ctx

    def get_initial(self):
        return {'category': self.kwargs['category_id']}

    def filter_queryset(self, model, form):
        """Filters objects based on form criteria."""
        user = self.request.user
        created_by = form.cleaned_data["created_by"] or User.objects.all()
        difficulty_range = range(
            int(form.cleaned_data["min_difficulty"]),
            int(form.cleaned_data["max_difficulty"]) + 1
        )

        filters = {
            "category": form.cleaned_data["category"],
            "created_by__in": created_by,
            "private_new": False,
            "difficulty__in": difficulty_range,
        }
        
        queryset = model.objects.filter(**filters).distinct()

        if form.cleaned_data["explicit"]:
            queryset = queryset.filter(explicit=False)
        
        if form.cleaned_data["min_upload_date"]:
            queryset = queryset.filter(created_on__gte=form.cleaned_data["min_upload_date"])
        
        if form.cleaned_data["max_upload_date"]:
            queryset = queryset.filter(created_on__lte=form.cleaned_data["max_upload_date"])
        
        if not form.cleaned_data["private_new"]:
            private_queryset = model.objects.filter(created_by=user, private_new=True)
            queryset = list(chain(queryset, private_queryset))
        
        return queryset

    def generate_zip_response(self, files, category_name, folder_name):
        """Creates and returns a zip file response."""
        zip_buffer = BytesIO()
        zip_filename = f"{category_name}.zip"
        
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for file_name, file_path in files:
                zf.write(file_path, f"{folder_name}/{file_name}")

        zip_buffer.seek(0)
        response = HttpResponse(zip_buffer, content_type="application/zip")
        response['Content-Disposition'] = f'attachment; filename={zip_filename}'
        return response


class ImageDownloadView(BaseDownloadView):
    form_class = ImageDownloadForm

    def form_valid(self, form):
        images = self.filter_queryset(Image, form)
        category_name = form.cleaned_data["category"].name_de

        files = [
            (img.image_file.name.split("/")[-1], f"{settings.MEDIA_ROOT}/{img.image_file.name}")
            for img in images
            if len(img.image_file.name.split("/")) > 2
        ]

        return self.generate_zip_response(files, category_name, "Bilder")


class SoundDownloadView(BaseDownloadView):
    form_class = SoundDownloadForm

    def form_valid(self, form):
        sounds = self.filter_queryset(Sound, form)
        category_name = form.cleaned_data["category"].name_de

        files = [
            (snd.sound_file.name.split("/")[-1], f"{settings.MEDIA_ROOT}/{snd.sound_file.name}")
            for snd in sounds
            if len(snd.sound_file.name.split("/")) > 2
        ]

        return self.generate_zip_response(files, category_name, "Audio")


class QuestionDownloadView(BaseDownloadView):
    form_class = QuestionDownloadForm

    def form_valid(self, form):
        questions = self.filter_queryset(Question, form)
        category_name = form.cleaned_data["category"].name_de

        json_str = serialize('json', questions)
        zip_buffer = BytesIO()
        zip_filename = f"{category_name}.zip"
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            with tempfile.NamedTemporaryFile(mode="w+", delete=False) as tmp_file:
                json.dump(json.loads(json_str), tmp_file, indent=6, ensure_ascii=False)
                tmp_file.flush
                tmp_file.seek(0)
                zf.write(tmp_file.name, f"{category_name}.json")
        zip_buffer.seek(0)
        response = HttpResponse(zip_buffer.getvalue(), content_type="application/zip")
        response['Content-Disposition'] = f'attachment; filename={zip_filename}'
        return response


class HintDownloadView(BaseDownloadView):
    form_class = HintDownloadForm

    def form_valid(self, form):
        hints = self.filter_queryset(Hints, form)
        category_name = form.cleaned_data["category"].name_de

        json_str = serialize('json', hints)
        zip_buffer = BytesIO()
        zip_filename = f"{category_name}.zip"
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            with tempfile.NamedTemporaryFile(mode="w+", delete=False) as tmp_file:
                json.dump(json.loads(json_str), tmp_file, indent=6, ensure_ascii=False)
                tmp_file.flush
                tmp_file.seek(0)
                zf.write(tmp_file.name, f"{category_name}.json")
        zip_buffer.seek(0)
        response = HttpResponse(zip_buffer.getvalue(), content_type="application/zip")
        response['Content-Disposition'] = f'attachment; filename={zip_filename}'
        return response


class WhoknowsmoreDownloadView(BaseDownloadView):
    form_class = WhoKnowsMoreDownloadForm

    def form_valid(self, form):
        whoknowsmore = self.filter_queryset(WhoKnowsMore, form)
        category_name = form.cleaned_data["category"].name_de

        serialized_data = WhoKnowsMoreSerializer(whoknowsmore, many=True).data
        json_str = JSONRenderer().render(serialized_data)
        zip_buffer = BytesIO()
        zip_filename = f"{category_name}.zip"
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            with tempfile.NamedTemporaryFile(mode="w+", delete=False) as tmp_file:
                json.dump(json.loads(json_str), tmp_file, indent=6, ensure_ascii=False)
                tmp_file.flush
                tmp_file.seek(0)
                zf.write(tmp_file.name, f"{category_name}.json")
        zip_buffer.seek(0)
        response = HttpResponse(zip_buffer.getvalue(), content_type="application/zip")
        response['Content-Disposition'] = f'attachment; filename={zip_filename}'
        return response

class SortDownloadView(BaseDownloadView):
    form_class = SortDownloadForm

    def form_valid(self, form):
        rounds = self.filter_queryset(Sort, form)
        category_name = form.cleaned_data["category"].name_de

        zip_buffer = BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(f"{category_name}.json", sort_rounds_to_json(rounds))
        response = HttpResponse(zip_buffer.getvalue(), content_type="application/zip")
        response['Content-Disposition'] = f'attachment; filename={category_name}.zip'
        return response


def sort_rounds_to_json(rounds):
    """Serialize Sort rounds into the content of a `data/sort/<category>.json` game file."""
    return json.dumps([r.to_game_json() for r in rounds], indent=2, ensure_ascii=False)


def solution_form_view(request):
    """Handles solution selection through form submission."""
    if request.method == 'POST':
        form = SolutionForm(request.POST)
        if form.is_valid():
            game_type = form.cleaned_data['game_type'].id
            category_element = form.cleaned_data['category_element'].id
            return redirect('offline:solution', game_type=game_type, category_element=category_element)
    else:
        form = SolutionForm()

    return render(request, 'solution_form.html', {'form': form})

def solution(request, game_type, category_element):
    """Fetches and returns the solution based on game type."""
    game_types = {
        "10 Hinweise": (Hints, "Hints"),
        "Wer weiß mehr?": (WhoKnowsMore, "WhoKnowsMore"),
    }

    game = GameType.objects.get(id=game_type)
    model, solution_type = game_types.get(game.name_de, (None, None))

    if not model:
        return render(request, 'solution.html', {'solution': None})

    solution = model.objects.get(id=category_element)
    if solution_type == "WhoKnowsMore":
        solution = solution.show_solution()

    return render(request, 'solution.html', {'solution': {"type": solution_type, "qs": solution}})


@quizliga_api_required
def quiz_results_api(request):
    offset = int(request.GET.get('offset', 0))
    limit = int(request.GET.get('limit', 3))

    org = request.quiz_org
    filterset = QuizGameResultFilter(request.GET, queryset=QuizGameResult.objects.confirmed().of_org(org).with_teams(),
                                     org=org)
    results = filterset.qs.order_by('-quiz_date', '-created_at')[offset:offset+limit]

    results = list(results)
    display = quiz_names.names_for([u for r in results for t in r.teams.all() for u in t.members.all()]
                                   + [r.quizmaster for r in results])
    data = []
    for result in results:
        data.append({
            'id': result.id,
            'url': reverse('quizliga:result', args=[result.id]),
            'game_type': result.game_type.name_de,
            'category': result.category_label,
            'quiz_date': result.quiz_date.strftime('%d.%m.%Y'),
            'quizmaster': display[result.quizmaster_id],
            'teams': [
                {'name': team.label, 'users': [display[u.pk] for u in team.members.all()], 'points': team.points}
                for team in result.team_list()
            ],
        })

    return JsonResponse({'results': data})


@quizliga_required
def leaderboard_view(request):
    """Rangliste of the current organisation: rating (season or all-time), average quiz points, quizmasters."""
    org = request.quiz_org
    quiz_seasons.ensure_closed()
    quiz_stakes.settle_and_recompute()
    data = request.GET.copy()
    if 'competition' not in data:  # the competition looked at last; "" shows all competitions
        current = current_competition(request, BUZZINGA)
        data['competition'] = current.pk if current else ''
    filterset = QuizGameResultFilter(data, queryset=QuizGameResult.objects.confirmed().of_org(org).with_teams(),
                                     org=org)
    # Chronological order matters for the streaks.
    results = filterset.qs.order_by("quiz_date", "created_at", "id")
    leaderboard, summary = compute_leaderboard(results)

    tab = request.GET.get('tab')
    if tab not in LEADERBOARD_TABS:
        tab = 'rating' if RatingSnapshot.objects.filter(organization=org).exists() else 'klassisch'
    tab_urls = {}
    for key in LEADERBOARD_TABS:
        query = request.GET.copy()
        query['tab'] = key
        tab_urls[key] = f"?{query.urlencode()}"

    # The rating is one per person and organisation; a competition only picks whose rating is shown:
    # its participants (its own ranking).
    competition = filterset.form.cleaned_data.get('competition') if filterset.is_valid() else None
    rating_players = None
    if competition:
        switch_competition(request, competition)
        rating_players = participants_of(competition).values('pk')
    season_list = quiz_seasons.seasons_for(org, competition)
    wanted = request.GET.get('saison')
    season = next((s for s in season_list if str(s.pk) == wanted), None)
    if season is None and wanted != 'ewig':
        season = quiz_seasons.running(org, competition)
    if season:
        rating_entries = quiz_seasons.standings(season)
    else:
        rating_entries = rating.standings(org, rating_players)
    season_urls = []
    for key, label in [('ewig', 'Ewige Tabelle')] + [(str(s.pk), str(s.name)) for s in season_list]:
        query = request.GET.copy()
        query['saison'] = key
        query['tab'] = 'rating'
        active = (season is None and key == 'ewig') or (season is not None and key == str(season.pk))
        season_urls.append({'label': label, 'url': f"?{query.urlencode()}", 'active': active})
    levels = levels_for(org, {e['user'].pk for e in leaderboard} | {e['user'].pk for e in rating_entries})
    for entry in chain(leaderboard, rating_entries):
        entry['level'] = levels[entry['user'].pk]

    quizmaster_entries = reviews.quizmaster_standings(filterset.qs)
    shown_users = [e['user'] for e in chain(leaderboard, rating_entries, quizmaster_entries)]
    filters_used = sum(1 for key in ('game_type', 'quiz_date__gte', 'quiz_date__lte', 'quizmaster')
                       if request.GET.get(key))

    return render(request, 'leaderboard.html', {
        'tab': tab,
        'portraits': quiz_avatar.portraits(shown_users, org=org),
        'tab_urls': tab_urls,
        'leaderboard': leaderboard,
        'rating_entries': rating_entries,
        'season': season,
        'season_urls': season_urls if season_list else [],
        'rating_start': rating.rating_start(),
        'provisional_quizzes': rating.PROVISIONAL_QUIZZES,
        'trend_days': rating.TREND_DAYS,
        'quizmaster_entries': quizmaster_entries,
        'min_reviewed_quizzes': reviews.MIN_REVIEWED_QUIZZES,
        'unreviewed': reviews.unreviewed_for(request.user, org),
        'bounty_targets': set(QuizBounty.objects.filter(organization=org, status='open')
                              .values_list('target_id', flat=True)),
        'open_results': open_results_for(request.user, org),
        'filterset': filterset,
        'filters_used': filters_used,
        **summary,
    })


def instructions_view(request):
    return render(request, 'instructions.html')


class CategoryAutocomplete(autocomplete.Select2QuerySetView):
    def get_queryset(self):
        user_categories = Category.objects.filter(created_by=self.request.user)
        public_categories = Category.objects.filter(private=False)
        qs = user_categories | public_categories

        if game_type := self.forwarded.get('game_type'):
            qs = qs.filter(game_type=game_type)

        if self.q:
            qs = qs.filter(name_de__icontains=self.q)

        return qs
    

class CategoryElementAutocomplete(autocomplete.Select2QuerySetView):
    """Autocomplete for filtering category elements by selected Category."""
    def get_queryset(self):
        category_id = self.forwarded.get('category', None)
        game_type_id = self.forwarded.get('game_type', None)
        qs = []
        # Determine the correct model for category elements
        game_types = {
            "10 Hinweise": Hints,
            "Wer weiß mehr?": WhoKnowsMore,
        }

        game_type = get_object_or_404(GameType, id=game_type_id)
        model = game_types.get(game_type.name_de)

        if model:
            if category_id:
                qs = model.objects.filter(category_id=category_id)
            else:
                qs = model.objects.all()
        
        if self.q:
            qs = qs.filter(pk=self.q)

        return qs


class UserAutocomplete(autocomplete.Select2QuerySetView):
    """Active members of the current organisation (nobody without one)."""
    def get_queryset(self):
        from organizations.access import members_of

        if not self.request.user.is_authenticated:
            return User.objects.none()
        qs = members_of(current_org(self.request)).filter(is_active=True)
        competition_id = self.forwarded.get('competition', None)
        if competition_id:
            from organizations.models import Competition

            competition = Competition.objects.filter(pk=competition_id,
                                                     organization=current_org(self.request)).first()
            qs = qs.filter(pk__in=participants_of(competition).values('pk'))
        if self.q:
            qs = quiz_names.search(qs, self.q)
        return qs.distinct().order_by('username')

    def get_result_label(self, result):
        """"Display name (username)" where someone picked a Quizliga name."""
        name = quiz_names.name_of(result)
        return name if name == result.username else f"{name} ({result.username})"


def privacy(request):
    """Datenschutzerklärung. Who is responsible comes from ``SITE_OPERATOR`` in the server's
    settings.py (name, address, email), so personal data stays out of the repository."""
    from django.conf import settings

    operator = dict(getattr(settings, "SITE_OPERATOR", {}) or {})
    address = operator.get("address", "")
    operator["address_lines"] = [line.strip() for line in (address if isinstance(address, (list, tuple))
                                                           else address.split("\n")) if line.strip()]
    return render(request, "privacy.html", {"operator": operator, "updated": PRIVACY_UPDATED})


PRIVACY_UPDATED = datetime.date(2026, 12, 26)
