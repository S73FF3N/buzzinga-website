from django import forms

from .models import QuizReview

STAR_CHOICES = [(n, str(n)) for n in range(6)]


class ReviewForm(forms.ModelForm):
    stars = forms.TypedChoiceField(choices=STAR_CHOICES, coerce=int, widget=forms.RadioSelect, label="Sterne")

    class Meta:
        model = QuizReview
        fields = ["stars", "comment"]
        widgets = {"comment": forms.TextInput(attrs={"placeholder": "optional, sieht nur der Quizmaster (ohne Namen)"})}
        labels = {"comment": "Kommentar"}
