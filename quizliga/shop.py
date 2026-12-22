"""Quiz shop catalogue (paid in Geistesblitze ⚡). Pure data; buying is in ``services/wallet.py``.

Everything is cosmetic: nothing here touches rating, XP or badges.

Outfit pieces are drawn by the shared app ``avatars``; bought pieces go to the shared wardrobe and
can be worn in the Kickerliga too. Pieces typical of the Kickerliga (jersey, goalie shirt, ball …)
are only sold there, quiz pieces (buzzer, quizmaster jacket, owl …) only here.
"""

from dataclasses import dataclass

from avatars import drawing


@dataclass(frozen=True)
class Item:
    key: str
    name: str
    price: int
    slot: str

    @property
    def code(self):
        return f"{self.slot}:{self.key}"


OUTFIT_SLOTS = {"top": "Oberteile", "bottom": "Hosen", "shoes": "Schuhe", "acc_hand": "In der Hand",
                "acc_neck": "Hals & Schulter", "acc_pet": "Begleiter"}
OUTFIT_PRICES = {
    "top": {"stripes": 60, "office": 100, "labcoat": 120, "hawaii": 120, "xmas": 150, "robe": 200, "leather": 200,
            "quiz_jacket": 300, "tux": 300},
    "bottom": {"jeans": 60, "joggers": 60, "suit": 100, "kilt": 120, "golf": 150},
    "shoes": {"sneakers": 80, "slippers": 100, "patent": 150, "cowboy_boots": 150},
    "acc_hand": {"cards": 60, "buzzer": 100, "magnifier": 120},
    "acc_neck": {"bowtie": 80},
    "acc_pet": {"owl": 250, "parrot": 300},
}
# Not for sale: earned by playing (services/wallet.earned); value = how to get it.
EARNED = {
    ("acc_hand", "golden_mic"): "Badge „Showmaster“ (20 Quizze moderiert)",
    ("acc_neck", "crown_pin"): "Krone einer Spielart – nur solange du sie trägst",
    ("acc_hand", "golden_buzzer"): "Eine Saison gewinnen (Badge „Quizmeister“)",
}
# Pieces the installed avatars app cannot draw yet (older noxt-avatars) are left out.
EARNED = {k: v for k, v in EARNED.items() if k[1] in dict(drawing.choices(k[0]))}

FRAMES = [Item("buzzer", "Buzzer-Rot", 100, "frame"), Item("gold", "Gold", 300, "frame"),
          Item("bulbs", "Glühbirnen (animiert)", 400, "frame")]
BACKGROUNDS = [Item(k, n, 50, "background") for k, n in (("blue", "Blau"), ("purple", "Lila"), ("teal", "Türkis"),
                                                         ("orange", "Orange"))] + [
    Item("studio", "TV-Studio", 200, "background"), Item("library", "Bibliothek", 200, "background"),
    Item("chalk", "Tafel mit Formeln", 200, "background")]

NAME_COLOR_PRICE = 150
NAME_COLORS = [("gold", "Gold"), ("red", "Rot"), ("orange", "Orange"), ("green", "Grün"), ("teal", "Türkis"),
               ("blue", "Blau"), ("purple", "Lila"), ("pink", "Pink")]
MOTTO_PRICE = 50
MOTTO_CHANGE_PRICE = 20
MOTTO_MAX_LENGTH = 60
UNLOCK_NAME_COLOR = "unlock:name_color"
UNLOCK_MOTTO = "unlock:motto"


def _outfit(slot):
    names = dict(drawing.choices(slot))
    return sorted((Item(key, names[key], price, slot) for key, price in OUTFIT_PRICES[slot].items() if key in names),
                  key=lambda i: (i.price, i.name))


OUTFIT = {slot: _outfit(slot) for slot in OUTFIT_SLOTS}
EARNED_ITEMS = [{"slot": slot, "key": key, "name": dict(drawing.choices(slot))[key], "requires": text}
                for (slot, key), text in EARNED.items()]
ITEMS = {i.code: i for i in [*FRAMES, *BACKGROUNDS] + [i for items in OUTFIT.values() for i in items]}


def item(slot, key):
    return ITEMS.get(f"{slot}:{key}")


def avatar_classes(cosmetics):
    out = []
    if cosmetics and item("frame", cosmetics.frame):
        out.append(f"ql-frame ql-frame-{cosmetics.frame}")
    if cosmetics and item("background", cosmetics.background):
        out.append(f"ql-bg ql-bg-{cosmetics.background}")
    return " ".join(out)


def name_class(cosmetics):
    return f"ql-nc ql-nc-{cosmetics.name_color}" if cosmetics and cosmetics.name_color in dict(NAME_COLORS) else ""
