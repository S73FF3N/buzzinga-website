"""The quiz side of the shared avatars (``avatars``, repo noxt-avatars).

The look is shared with the Kickerliga; the outfit here is the quiz's own (context ``buzzinga``).
Pieces from the shared wardrobe (e.g. bought in the Kickcoin shop) can be worn here.
"""

from django import forms

from avatars import drawing, services

CONTEXT = "buzzinga"
LOOK_KEYS = services.LOOK_KEYS
OUTFIT_KEYS = [k for k in services.OUTFIT_KEYS if k != "number"]


def portraits(users, full=False, org=None):
    """Per user id: ``svg`` (or "" without an avatar), ``classes`` (frame, background),
    ``name_class`` (name colour) and ``name`` (display name, else the username).
    The crown pin shows for crowns in ``org`` (in any organisation without one); the standard shirt
    wears the colour and short name of ``org``.
    A handful of queries for any number of users."""
    from . import shop
    from .models import Crown, QuizCosmetics
    from .services.wallet import shown

    users = [u for u in users if u is not None and u.pk]
    ids = {u.pk for u in users}
    configs = services.configs(users, CONTEXT)
    crowns = Crown.objects.filter(user_id__in=ids)
    if org is not None:
        crowns = crowns.filter(organization=org)
    crowned = set(crowns.values_list("user_id", flat=True))
    cosmetics = {c.user_id: c for c in QuizCosmetics.objects.filter(user_id__in=ids)}
    out = {}
    for user in users:
        uid = user.pk
        config = configs.get(uid)
        own = cosmetics.get(uid)
        out[uid] = {
            "svg": drawing.render(drawing.with_brand(shown(config, uid in crowned), org), full=full) if config else "",
            "classes": shop.avatar_classes(own),
            "name_class": shop.name_class(own),
            "name": (own.display_name if own and own.display_name else "") or user.username,
        }
    return out


def config_for(user):
    """The quiz avatar as drawn (``None`` without an avatar)."""
    from .services.wallet import crown_holder, shown

    config = services.config_for(user, CONTEXT)
    return shown(config, crown_holder(user)) if config else None


class AvatarForm(forms.Form):
    """Look (free, except animals) and the quiz outfit (standard pieces and the wardrobe)."""

    def __init__(self, *args, initial_config=None, owned=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.owned = set(owned)
        start = drawing.clean(initial_config or drawing.DEFAULT)
        for key, (label, opts) in drawing.OPTIONS.items():
            values = [(v, l) for v, l, _ in opts if services.allowed(self.owned, key, v)]
            if key in drawing.MULTI:
                self.fields[key] = forms.MultipleChoiceField(label=label, choices=values, required=False,
                                                             initial=start[key], widget=forms.CheckboxSelectMultiple)
            elif len(values) > 1:
                self.fields[key] = forms.ChoiceField(label=label, choices=values, initial=start[key],
                                                     widget=forms.RadioSelect, required=key in LOOK_KEYS)
        self.fields["number"] = forms.IntegerField(label="Trikotnummer", min_value=1, max_value=99, required=False,
                                                   initial=start["number"])

    def groups(self):
        """Look first, then the outfit; each choice with its swatch colour."""
        for section, keys in (("Aussehen", LOOK_KEYS), ("Outfit", OUTFIT_KEYS)):
            items = []
            for key in keys:
                if key not in self.fields:
                    continue
                label, opts = drawing.OPTIONS[key]
                field = self[key]
                multi = key in drawing.MULTI
                current = field.value() or ([] if multi else "")
                allowed = dict(self.fields[key].choices)
                items.append({
                    "key": key, "label": label, "multi": multi,
                    "choices": [{"value": v, "label": l, "colour": c,
                                 "checked": v in current if multi else str(v) == str(current)}
                                for v, l, c in opts if v in allowed],
                })
            for item in items:
                item["has_jersey"] = item["key"] == "top" and any(c["value"] == "jersey" for c in item["choices"])
            yield section, items

    def config(self):
        data = dict(self.cleaned_data)
        if data.get("number") is None:
            data.pop("number", None)
        return services.wearable(data, self.owned)
