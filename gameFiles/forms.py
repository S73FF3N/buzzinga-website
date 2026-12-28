from dal import autocomplete, forward
from django import forms
from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.forms import inlineformset_factory, BaseInlineFormSet
from django.contrib.auth.models import User

from organizations.access import is_participant
from organizations.models import BUZZINGA, Competition
from .models import GameType, Category, Image, Sound, Question, Hints, WhoKnowsMore, WhoKnowsMoreElement, Sort, SortElement, SORT_GAME_TYPE_ID, DIFFICULTY, QuizGameResult, QuizTeam
from django.db import models
import random


class CategoryForm(forms.ModelForm):
    """Form for Category model."""
    class Meta:
        model = Category
        form_tag = False
        fields = ('name_de', 'game_type', 'description_de', 'logo', 'as_of', 'source')
        widgets = {'as_of': forms.DateTimeInput(attrs={'type': 'datetime-local'}, format='%Y-%m-%dT%H:%M')}

    def __init__(self, *args, **kwargs):
        # Published or not is decided only by the action "Veröffentlichen" in the quiz editor.
        kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        self.fields['as_of'].input_formats = ['%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M', '%d.%m.%Y %H:%M', '%Y-%m-%d', '%d.%m.%Y']


class BaseMediaForm(forms.ModelForm):
    """Base form for Image, Sound, Question, Hint, and WhoKnowsMore models."""
    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        super().__init__(*args, **kwargs)
        if 'private_new' in self.fields and (user is None or not user.has_perm('gameFiles.can_change_private')):
            self.fields.pop('private_new', None)
        if 'category' in self.fields:
            self.fields['category'].label = "Quiz"
            if user is not None and user.is_authenticated:
                # One's own quizzes and published ones (contributions wait for the Redaktion); not others' drafts.
                self.fields['category'].queryset = Category.objects.filter(
                    models.Q(created_by=user) | models.Q(private=False))
    class Meta:
        abstract = True
        widgets = {
            'category': autocomplete.ModelSelect2(url='gamefiles:category-autocomplete'),
        }

#TODO: dynamically pass the game_type to the autocomplete view
class ImageForm(BaseMediaForm):
    """Form for Image model."""
    class Meta(BaseMediaForm.Meta):
        model = Image
        form_tag = False
        fields = ('solution', 'image_file', 'difficulty', 'explicit', 'category', 'private_new', 'author', 'license', 'file_changed')
        widgets = {**BaseMediaForm.Meta.widgets, 'category': autocomplete.ModelSelect2(url='gamefiles:category-autocomplete', forward=(forward.Const(1, 'game_type'),))}


class ImageEditForm(ImageForm):
    """Readonly version of ImageForm for editing."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in ['image_file', 'solution', 'author', 'license', 'file_changed']:
            self.fields[field].disabled = True


class SoundForm(BaseMediaForm):
    """Form for Sound model."""
    class Meta(BaseMediaForm.Meta):
        model = Sound
        fields = ('solution', 'sound_file', 'difficulty', 'explicit', 'category', 'private_new')
        widgets = {**BaseMediaForm.Meta.widgets, 'category': autocomplete.ModelSelect2(url='gamefiles:category-autocomplete', forward=(forward.Const(2, 'game_type'),))}


class QuestionForm(BaseMediaForm):
    """Form for Question model."""
    class Meta(BaseMediaForm.Meta):
        model = Question
        fields = ('solution', 'quiz_question', 'option1', 'option2', 'option3', 'difficulty', 'explicit', 'category', 'private_new')
        widgets = {**BaseMediaForm.Meta.widgets, 'category': autocomplete.ModelSelect2(url='gamefiles:category-autocomplete', forward=(forward.Const(4, 'game_type'),))}
        error_messages = {NON_FIELD_ERRORS: {'unique_together': "%(model_name)s's %(field_labels)s are not unique."}}


class HintForm(BaseMediaForm):
    """Form for Hints model."""
    class Meta(BaseMediaForm.Meta):
        model = Hints
        fields = ('solution', 'hint1', 'hint2', 'hint3', 'hint4', 'hint5', 'hint6', 'hint7', 'hint8', 'hint9', 'hint10', 'difficulty', 'explicit', 'category', 'private_new')
        widgets = {**BaseMediaForm.Meta.widgets, 'category': autocomplete.ModelSelect2(url='gamefiles:category-autocomplete', forward=(forward.Const(3, 'game_type'),))}


class WhoKnowsMoreForm(BaseMediaForm):
    """Form for WhoKnowsMore model."""
    class Meta(BaseMediaForm.Meta):
        model = WhoKnowsMore
        fields = ('solution', 'difficulty', 'explicit', 'category', 'private_new')
        labels = {'solution': "Frage"}
        widgets = {**BaseMediaForm.Meta.widgets, 'category': autocomplete.ModelSelect2(url='gamefiles:category-autocomplete', forward=(forward.Const(5, 'game_type'),))}


class WhoKnowsMoreElementForm(forms.ModelForm):
    """Form for WhoKnowsMoreElement model."""
    class Meta:
        model = WhoKnowsMoreElement
        form_tag = False
        fields = ('id', 'count_id', 'category_element', 'answer')
        widgets = {'count_id': forms.HiddenInput()}

class BaseWhoKnowsMoreElementFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        answers = []
        for form in self.forms:
            if form.cleaned_data.get('DELETE', False):
                continue
            answer = form.cleaned_data.get('answer')
            if answer:
                if answer in answers:
                    raise ValidationError('Es dürfen keine identischen Antworten eingegeben werden.')
                answers.append(answer)

WhoKnowsMoreElementFormSet = inlineformset_factory(
    WhoKnowsMore, WhoKnowsMoreElement, fields=['answer'], extra=10, can_delete=False, max_num=60, validate_max=True,
    formset=BaseWhoKnowsMoreElementFormSet
)
WhoKnowsMoreElementFormSetUpdate = inlineformset_factory(
    WhoKnowsMore, WhoKnowsMoreElement, fields=['answer'], extra=0, can_delete=True, max_num=60, validate_max=True,
    formset=BaseWhoKnowsMoreElementFormSet
)


class SortForm(BaseMediaForm):
    """Form for one Sort round; its elements are edited with SortElementFormSet."""
    class Meta(BaseMediaForm.Meta):
        model = Sort
        fields = ('solution', 'top_label', 'bottom_label', 'unit', 'descending',
                  'reference_name', 'reference_value', 'reference_display',
                  'difficulty', 'explicit', 'category', 'private_new')
        labels = {'solution': "Kriterium"}
        help_texts = {'solution': "Wonach sortiert wird, z. B. \"Einwohnerzahl (Eurostat 2024)\""}
        widgets = {**BaseMediaForm.Meta.widgets, 'category': autocomplete.ModelSelect2(url='gamefiles:category-autocomplete', forward=(forward.Const(SORT_GAME_TYPE_ID, 'game_type'),))}


class BaseSortElementFormSet(BaseInlineFormSet):
    """Rejects duplicate names, including a clash with the round's reference element.

    Must be validated after the round's form, because the reference name is read from
    `self.instance`, which that form fills in during its own validation.
    """
    def clean(self):
        super().clean()
        names = {self.instance.reference_name.strip().casefold()} if self.instance.reference_name else set()
        for form in self.forms:
            if not form.cleaned_data or form.cleaned_data.get('DELETE', False):
                continue
            name = form.cleaned_data.get('name')
            if name:
                key = name.strip().casefold()
                if key in names:
                    raise ValidationError(f'"{name}" kommt mehrfach vor (Elemente und Referenzelement müssen verschieden sein).')
                names.add(key)


SORT_ELEMENT_FORMSET_OPTIONS = dict(
    fields=['name', 'value', 'display'], formset=BaseSortElementFormSet,
    min_num=2, validate_min=True, max_num=60, validate_max=True,
)
SortElementFormSet = inlineformset_factory(Sort, SortElement, extra=8, can_delete=False, **SORT_ELEMENT_FORMSET_OPTIONS)
SortElementFormSetUpdate = inlineformset_factory(Sort, SortElement, extra=0, can_delete=True, **SORT_ELEMENT_FORMSET_OPTIONS)


class BaseDownloadForm(forms.ModelForm):
    """Base form for downloading models."""
    min_difficulty = forms.ChoiceField(choices=DIFFICULTY, label="Minimale Schwierigkeit")
    max_difficulty = forms.ChoiceField(choices=DIFFICULTY, label="Maximale Schwierigkeit")
    min_upload_date = forms.DateField(widget=forms.widgets.DateInput(attrs={'type': 'date'}), label="Neuestes Erstelldatum", required=False)
    max_upload_date = forms.DateField(widget=forms.widgets.DateInput(attrs={'type': 'date'}), label="Ältestes Erstelldatum", required=False)
    amount = forms.IntegerField(label="Anzahl")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['created_by'].initial = None
        self.fields['created_by'].required = False
        self.fields['max_difficulty'].initial = 10

    class Meta:
        abstract = True
        form_tag = False
        fields = ('explicit', 'category', 'private_new', 'created_by')
        widgets = {
            'created_by': autocomplete.ModelSelect2Multiple(url='gamefiles:user-autocomplete'),
        }
        labels = {
            'private_new': "Privates ausschließen",
            'explicit': "Anstößiges ausschließen",
            'category': "Quiz",
            'created_by': "Ersteller",
        }


class ImageDownloadForm(BaseDownloadForm):
    """Download form for Image model."""
    class Meta(BaseDownloadForm.Meta):
        model = Image


class SoundDownloadForm(BaseDownloadForm):
    """Download form for Sound model."""
    class Meta(BaseDownloadForm.Meta):
        model = Sound


class QuestionDownloadForm(BaseDownloadForm):
    """Download form for Question model."""
    class Meta(BaseDownloadForm.Meta):
        model = Question


class HintDownloadForm(BaseDownloadForm):
    """Download form for Hints model."""
    class Meta(BaseDownloadForm.Meta):
        model = Hints


class WhoKnowsMoreDownloadForm(BaseDownloadForm):
    """Download form for WhoKnowsMore model."""
    class Meta(BaseDownloadForm.Meta):
        model = WhoKnowsMore


class SortDownloadForm(BaseDownloadForm):
    """Download form for Sort model."""
    class Meta(BaseDownloadForm.Meta):
        model = Sort


class SolutionForm(forms.Form):
    game_type = forms.ModelChoiceField(
        queryset=GameType.objects.filter(id__in=[3,5]),
        label="Spielart",
        empty_label="Spielart auswählen"
    )

    category = forms.ModelChoiceField(
        queryset=Category.objects.all(),
        label="Quiz (kann leer gelassen werden)",
        required=False,
        widget=autocomplete.ModelSelect2(
            url='gamefiles:category-autocomplete',
            forward=['game_type']  # Filters categories based on game_type
        )
    )

    category_element = forms.ModelChoiceField(
        queryset=Hints.objects.none(),
        label="Element (Gib die ID ein!)",
        required=False,
        widget=autocomplete.ModelSelect2(
            url='gamefiles:category-element-autocomplete',
            forward=['category', 'game_type']  # Filters elements based on category
        )
    )

    def __init__(self, *args, **kwargs):
        super(SolutionForm, self).__init__(*args, **kwargs)

        # Pre-fill queryset for category_element if form has data
        if 'game_type' in self.data:# and 'category' in self.data:
            try:
                game_type_id = int(self.data.get('game_type'))

                # Determine the correct model based on game type
                game_types = {
                    "10 Hinweise": Hints,
                    "Wer weiß mehr?": WhoKnowsMore,
                }

                game_type = GameType.objects.get(id=game_type_id)
                model = game_types.get(game_type.name_de)

                if model:
                    # If category is provided, filter by category_id
                    category_id = self.data.get('category')
                    if category_id:
                        category_id = int(category_id)
                        self.fields['category_element'].queryset = model.objects.filter(category_id=category_id)
                    else:
                        # If category is empty, show all elements of the selected game type
                        self.fields['category_element'].queryset = model.objects.all()

            except (ValueError, TypeError, GameType.DoesNotExist):
                pass  # Ignore invalid IDs


def name_of(user):
    from quizliga.names import name_of as quiz_name

    return quiz_name(user)


class QuizGameResultForm(forms.ModelForm):
    """The quiz itself. Teams come from :func:`quiz_team_formset`.

    ``org``: only its competitions can be chosen; ``user``: participants see the competitions they
    take part in, the organisation's admins all running ones. Quizmaster and players must take part
    in the chosen competition.
    """
    competition = forms.ModelChoiceField(queryset=Competition.objects.none(), label="Wettbewerb")
    quizmaster = forms.ModelChoiceField(
        queryset=User.objects.all(),
        widget=autocomplete.ModelSelect2(
            url='gamefiles:user-autocomplete',
            attrs={'data-placeholder': 'Wähle einen Quizmaster...'},
            forward=('competition',),
        ),
        label="Quizmaster",
    )
    category_ref = forms.ModelChoiceField(
        queryset=Category.objects.all(),
        required=False,
        widget=autocomplete.ModelSelect2(
            url='gamefiles:category-autocomplete',
            attrs={'data-placeholder': 'Quiz der Website wählen …'},
            forward=('game_type',),
        ),
        label="Quiz",
    )

    def __init__(self, *args, org=None, user=None, **kwargs):
        from organizations.access import can_manage, competitions_of, members_of

        from .models import quiz_competitions

        super().__init__(*args, **kwargs)
        choices = quiz_competitions(org) if user is None or can_manage(user, org) else competitions_of(
            user, org, BUZZINGA)
        if self.instance.competition_id:  # editing: keep its competition even if archived
            choices = Competition.objects.filter(pk__in=list(choices.values_list('pk', flat=True))
                                                 + [self.instance.competition_id])
        self.fields['competition'].queryset = choices.order_by('name')
        self.fields['quizmaster'].queryset = members_of(org)

    class Meta:
        model = QuizGameResult
        fields = ['game_type', 'category_ref', 'category', 'competition', 'quiz_date', 'quizmaster']
        labels = {
            'game_type': 'Spielart',
            'category': 'Oder: Quiz als Freitext',
            'quiz_date': 'Quiz-Datum',
        }
        widgets = {
            'quiz_date': forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'),
        }

    def clean(self):
        cleaned = super().clean()
        category_ref = cleaned.get('category_ref')
        game_type = cleaned.get('game_type')
        if category_ref:
            if game_type and category_ref.game_type_id != game_type.id:
                self.add_error('category_ref', "Das Quiz gehört zu einer anderen Spielart.")
            # The free text keeps the name, so the result stays readable if the category is deleted.
            cleaned['category'] = category_ref.name_de
        elif not (cleaned.get('category') or '').strip():
            self.add_error('category_ref', "Wähle ein Quiz oder gib es als Freitext ein.")
        competition, quizmaster = cleaned.get('competition'), cleaned.get('quizmaster')
        if competition and quizmaster and not is_participant(quizmaster, competition):
            self.add_error('quizmaster', f"{name_of(quizmaster)} nimmt nicht an „{competition}“ teil.")
        return cleaned


class QuizTeamForm(forms.ModelForm):
    members = forms.ModelMultipleChoiceField(
        queryset=User.objects.all(),
        widget=autocomplete.ModelSelect2Multiple(
            url='gamefiles:user-autocomplete',
            attrs={'data-placeholder': 'Spieler wählen...'},
            forward=('competition',),
        ),
        label="Spieler",
    )

    def __init__(self, *args, org=None, **kwargs):
        from organizations.access import members_of

        super().__init__(*args, **kwargs)
        self.fields['members'].queryset = members_of(org)

    class Meta:
        model = QuizTeam
        fields = ['name', 'members', 'points']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'optional'}),
        }


class BaseQuizTeamFormSet(BaseInlineFormSet):
    MIN_TEAMS = 2

    # Set by the view before validation, so a quizmaster cannot also play in a team and all players
    # take part in the competition.
    quizmaster = None
    competition = None

    def active_forms(self):
        """Team forms that are filled in and not marked for deletion, in form order."""
        return [form for form in self.forms
                if (form.has_changed() or not form.empty_permitted)
                and not (self.can_delete and self._should_delete_form(form))]

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        team_forms = self.active_forms()
        if len(team_forms) < self.MIN_TEAMS:
            raise ValidationError(f"Es braucht mindestens {self.MIN_TEAMS} Teams.")

        seen = set()
        for form in team_forms:
            for user in form.cleaned_data['members']:
                if self.quizmaster is not None and user == self.quizmaster:
                    raise ValidationError(f"{name_of(user)} ist Quizmaster und kann nicht in einem Team spielen.")
                if user in seen:
                    raise ValidationError(f"{name_of(user)} steht in zwei Teams.")
                if self.competition is not None and not is_participant(user, self.competition):
                    raise ValidationError(f"{name_of(user)} nimmt nicht an „{self.competition}“ teil.")
                seen.add(user)

    def save(self, commit=True):
        """Save the teams and number them 1..n in form order (no gaps after a team is removed)."""
        for form in self.initial_forms:
            if self._should_delete_form(form):
                form.instance.delete()
        # Move the remaining slots out of the way so renumbering never hits the unique constraint.
        QuizTeam.objects.filter(result=self.instance).update(slot=models.F('slot') + 1000)
        teams = []
        for slot, form in enumerate(self.active_forms(), start=1):
            team = form.save(commit=False)
            team.result = self.instance
            team.slot = slot
            team.save()
            form.save_m2m()
            teams.append(team)
        return teams


def quiz_team_formset(extra):
    """Team formset with ``extra`` empty teams (2–8 teams in total)."""
    return inlineformset_factory(
        QuizGameResult, QuizTeam, form=QuizTeamForm, formset=BaseQuizTeamFormSet,
        extra=extra, max_num=8, validate_max=True, can_delete=True,
    )


class RandomTeamAssignmentForm(forms.Form):
    users = forms.ModelMultipleChoiceField(
        queryset=User.objects.all(),
        widget=autocomplete.ModelSelect2Multiple(
            url='gamefiles:user-autocomplete',
        ),
        label="Benutzer (Mehrfachauswahl)",
        required=True
    )
    team_count = forms.IntegerField(min_value=2, max_value=8, initial=4, label="Anzahl Teams")
    mode = forms.ChoiceField(choices=[("fair", "Fair (nach Rating)"), ("random", "Zufall")], initial="fair",
                             label="Modus", widget=forms.RadioSelect, required=False)

    def __init__(self, *args, org=None, **kwargs):
        from organizations.access import members_of

        super().__init__(*args, **kwargs)
        self.org = org
        self.fields['users'].queryset = members_of(org)

    FUNNY_TEAM_NAMES = [
        "Die Quizzraketen", "Die Besserwisser", "Die Ratefüchse", "Die Klugscheißer",
        "Die Denkmaschinen", "Die Wissensgiganten", "Die Antworthelden", "Die Gehirnakrobaten",
        "Die Ratekönige", "Die Schlauberger", "Die Quiztastischen", "Die Superhirne",
        "Die Rätselmeister", "Die Wissensjäger", "Die Denkchampions", "Die Ratebande",
        "Die Tüfteltruppe", "Die Synapsensprinter", "Die Wissenswölfe", "Die Rätselratten",
        "Die Denksportler", "Die Quizonauten", "Die Antwortalpakas", "Die Ratehasen",
        "Die Klugschmiede", "Die Wissenswunder", "Die Quizpiraten", "Die Denkdetektive",
        "Die Rategeister", "Die Quizkamele", "Die Wissenswichte", "Die Rätselrobben",
        "Die Antwortadler", "Die Quizquallen", "Die Denkdrache", "Die Synapsensurfer",
        "Die Wissenswiesel", "Die Ratepandas", "Die Quizkobolde", "Die Antworteulen"
    ]

    def assign_teams(self):
        """``{team name: [users]}`` (fair: balanced by rating, random: shuffled), and the win chances."""
        from quizliga.services.teams import current_ratings, fair_split, win_chances

        users = list(self.cleaned_data['users'])
        count = max(2, min(self.cleaned_data.get('team_count') or 4, len(users)))
        team_names = random.sample(self.FUNNY_TEAM_NAMES, count)
        by_id = {u.pk: u for u in users}
        if (self.cleaned_data.get('mode') or 'fair') == 'fair' and len(users) >= 2:
            split, chances = fair_split(self.org, list(by_id), count)
        else:
            random.shuffle(users)
            split = [[u.pk for u in users[i::count]] for i in range(count)]
            chances = win_chances(split, current_ratings(self.org, list(by_id)))
        teams = {team_names[i]: [by_id[uid] for uid in split[i]] for i in range(count)}
        return teams, dict(zip(team_names, chances))
