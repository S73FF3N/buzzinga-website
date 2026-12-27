from dal import autocomplete
from django import forms
from django.contrib.auth.models import User

from .models import QuizReview, QuizSeason

STAR_CHOICES = [(n, str(n)) for n in range(6)]


class ReviewForm(forms.ModelForm):
    stars = forms.TypedChoiceField(choices=STAR_CHOICES, coerce=int, widget=forms.RadioSelect, label="Sterne")

    class Meta:
        model = QuizReview
        fields = ["stars", "comment"]
        widgets = {"comment": forms.TextInput(attrs={"placeholder": "optional, sieht nur der Quizmaster (ohne Namen)"})}
        labels = {"comment": "Kommentar"}


class SeasonForm(forms.ModelForm):
    """A season of ``org`` (organisation admins): for one of its competitions or all of them."""

    class Meta:
        model = QuizSeason
        fields = ["name", "competition", "start", "end", "min_quizzes"]
        widgets = {"start": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                   "end": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, org, competitions=None, **kwargs):
        """``competitions``: the ones a competition lead may choose (no season for all of them)."""
        from gameFiles.models import quiz_competitions

        super().__init__(*args, **kwargs)
        self.instance.organization = org
        if competitions is None:
            self.fields["competition"].queryset = quiz_competitions(org, include_archived=True)
            self.fields["competition"].empty_label = "Alle Wettbewerbe"
        else:
            self.fields["competition"].queryset = competitions
            self.fields["competition"].required = True
        for name, field in self.fields.items():
            field.widget.attrs.setdefault("class", "form-select" if name == "competition" else "form-control")


class LiveSetupForm(forms.Form):
    """Starting a Live-Quiz: competition, quiz (published or an own draft) and the points to win."""

    competition = forms.ModelChoiceField(queryset=None, label="Wettbewerb")
    category = forms.ModelChoiceField(queryset=None, label="Quiz")
    target_score = forms.IntegerField(min_value=1, max_value=50, initial=10, label="Punkte zum Sieg",
                                      help_text="Das Quiz endet, sobald ein Team so viele Punkte hat, "
                                                "spätestens nach der letzten Runde.")

    def __init__(self, *args, org, user, **kwargs):
        from organizations.access import can_manage, competitions_of
        from organizations.models import BUZZINGA

        from gameFiles.models import quiz_competitions

        from .services import live

        super().__init__(*args, **kwargs)
        self.user = user
        competitions = quiz_competitions(org) if can_manage(user, org) else competitions_of(user, org, BUZZINGA)
        self.fields["competition"].queryset = competitions.order_by("name")
        self.fields["category"].queryset = live.categories_for(user)
        self.fields["category"].label_from_instance = (
            lambda c: f"{c.game_type.name_de}: {c.name_de}" + (" (Entwurf)" if c.private else ""))

    def clean(self):
        from organizations.access import is_participant

        from quizliga.names import name_of

        from .services import live

        cleaned = super().clean()
        competition, category = cleaned.get("competition"), cleaned.get("category")
        if competition and not is_participant(self.user, competition):
            self.add_error("competition", f"{name_of(self.user)} nimmt nicht an „{competition}“ teil "
                                          "und kann dort nicht Quizmaster sein.")
        if category and not live.rounds_of(category, self.user):
            self.add_error("category", "Dieses Quiz hat noch keine spielbare Runde.")
        return cleaned


class LiveTeamForm(forms.Form):
    name = forms.CharField(max_length=50, required=False, label="Teamname",
                           widget=forms.TextInput(attrs={"placeholder": "optional"}))
    members = forms.ModelMultipleChoiceField(
        queryset=User.objects.none(), label="Spieler",
        widget=autocomplete.ModelSelect2Multiple(url="gamefiles:user-autocomplete", forward=("competition",),
                                                 attrs={"data-placeholder": "Spieler wählen …"}))

    def __init__(self, *args, org=None, **kwargs):
        from organizations.access import members_of

        super().__init__(*args, **kwargs)
        self.fields["members"].queryset = members_of(org)


class BaseLiveTeamFormSet(forms.BaseFormSet):
    """2–8 teams; nobody twice, not the quizmaster, everyone in the competition."""

    quizmaster = None
    competition = None

    def teams(self):
        return [{"name": form.cleaned_data.get("name", ""), "members": [u.pk for u in form.cleaned_data["members"]]}
                for form in self.forms if form.cleaned_data.get("members")]

    def clean(self):
        from organizations.access import is_participant

        from quizliga.names import name_of

        from .services import live

        if any(self.errors):
            return
        seen = set()
        for form in self.forms:
            for user in form.cleaned_data.get("members", []):
                if self.quizmaster is not None and user == self.quizmaster:
                    raise forms.ValidationError(f"{name_of(user)} ist Quizmaster und kann nicht in einem Team spielen.")
                if user in seen:
                    raise forms.ValidationError(f"{name_of(user)} steht in zwei Teams.")
                if self.competition is not None and not is_participant(user, self.competition):
                    raise forms.ValidationError(f"{name_of(user)} nimmt nicht an „{self.competition}“ teil.")
                seen.add(user)
        if len(self.teams()) < live.MIN_TEAMS:
            raise forms.ValidationError(f"Es braucht mindestens {live.MIN_TEAMS} Teams.")


def live_team_formset(extra):
    from .services import live

    return forms.formset_factory(LiveTeamForm, formset=BaseLiveTeamFormSet, extra=extra,
                                 max_num=live.MAX_TEAMS, validate_max=True)
