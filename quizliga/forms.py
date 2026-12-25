from django import forms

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
