"""What somebody in a picture is wearing: every piece that can be made out, its colour, what sort it is, and where to find
one like it.

The clothes are looked at, and not the person. Who it is, how old, from where or how they are is neither asked nor told;
a picture that is looked at here stays on this computer and is not kept.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from importlib import resources
from typing import Any, Callable, Iterable, Optional, Sequence
from urllib.parse import quote_plus

import numpy as np

from . import outfit

Box = tuple[int, int, int, int]                 # left, top, width, height


@dataclass(frozen=True)
class Kind:
    """``spot``: where on the body it is worn, for one spot has one piece. ``top`` and ``foot``: between which heights of a person who
    stands its middle is, from the top of the head (0) to the feet (1). ``most``: how much of their height it takes up at most.
    ``least``: how sure the finder has to be."""

    spot: str
    top: float
    foot: float
    most: float
    least: float


WORN: dict[str, Kind] = {
    "hat": Kind("head", -0.05, 0.2, 0.25, 0.28), "helmet": Kind("head", -0.05, 0.25, 0.25, 0.32), "glasses": Kind("eyes", 0.0, 0.2, 0.1, 0.3),
    "headphones": Kind("ears", -0.02, 0.25, 0.2, 0.4), "earring": Kind("ear", 0.02, 0.24, 0.08, 0.42), "necklace": Kind("neck", 0.08, 0.36, 0.22, 0.4), "scarf": Kind("scarf", 0.08, 0.5, 0.45, 0.4),
    "tie": Kind("tie", 0.12, 0.45, 0.5, 0.3), "over": Kind("over", 0.12, 0.62, 0.85, 0.25), "top": Kind("top", 0.12, 0.55, 0.6, 0.2), "vest": Kind("vest", 0.12, 0.55, 0.55, 0.25),
    "dress": Kind("dress", 0.2, 0.7, 0.85, 0.3), "bottom": Kind("legs", 0.4, 0.95, 0.65, 0.22), "belt": Kind("waist", 0.35, 0.62, 0.1, 0.4), "shoes": Kind("feet", 0.8, 1.04, 0.3, 0.22),
    "bag": Kind("bag", 0.15, 0.95, 0.45, 0.42), "backpack": Kind("back", 0.1, 0.65, 0.5, 0.35), "watch": Kind("wrist", 0.2, 0.7, 0.09, 0.35), "bracelet": Kind("wrist", 0.2, 0.7, 0.08, 0.35),
    "ring": Kind("hand", 0.2, 0.7, 0.04, 0.45), "glove": Kind("hands", 0.2, 0.75, 0.2, 0.35), "umbrella": Kind("umbrella", -0.4, 1.0, 1.0, 0.35), "apron": Kind("apron", 0.2, 0.8, 0.75, 0.4),
}
#: What the finder is asked for, and which kind that is.
NAMES: dict[str, str] = {
    "hat": "hat", "baseball cap": "hat", "beanie": "hat", "helmet": "helmet", "glasses": "glasses", "sunglasses": "glasses", "headphones": "headphones", "earring": "earring", "necklace": "necklace",
    "scarf": "scarf", "tie": "tie", "bow tie": "tie", "jacket": "over", "suit jacket": "over", "leather jacket": "over", "denim jacket": "over", "puffer jacket": "over", "raincoat": "over", "coat": "over",
    "cardigan": "over", "hoodie": "top", "sweater": "top", "shirt": "top", "polo shirt": "top", "T-shirt": "top", "tank top": "top", "blouse": "top", "vest": "vest", "dress": "dress", "overalls": "dress",
    "swimsuit": "dress", "skirt": "bottom", "trousers": "bottom", "jeans": "bottom", "shorts": "bottom", "leggings": "bottom", "belt": "belt", "shoe": "shoes", "sneaker": "shoes", "boot": "shoes",
    "sandal": "shoes", "high heels": "shoes", "handbag": "bag", "shoulder bag": "bag", "shopping bag": "bag", "safety vest": "vest", "backpack": "backpack", "watch": "watch", "bracelet": "bracelet", "ring": "ring", "umbrella": "umbrella", "glove": "glove", "apron": "apron",
}
#: What else is plain to see, and is told without a crop: how the finder is asked, how it is said, and how sure it has to be.
FEATURES: dict[str, tuple[str, float]] = {"beard": ("a beard", 0.35), "long hair": ("long hair", 0.35), "stroller": ("a stroller", 0.4), "bicycle": ("a bicycle", 0.4), "dog": ("a dog", 0.45)}
#: Asked for so that they are not taken for a glove, a ring or a scarf. Nothing is told of them.
_NOT = ("hand", "face", "hair", "ear", "number bib", "sock")
ASKED = (*NAMES, *FEATURES, *outfit.CARRIED, *_NOT)
#: What the quick finder calls such things. It takes half a second and knows few of them; of a hat, a belt and jewellery it is wrong too often.
_QUICK = {"Glasses": "glasses", "Sneakers": "sneaker", "Leather Shoes": "shoe", "Other Shoes": "shoe", "Boots": "boot", "Sandals": "sandal", "High Heels": "high heels", "Handbag/Satchel": "handbag",
          "Backpack": "backpack", "Umbrella": "umbrella", "Gloves": "glove"}
QUICK = 0.55
_PAIRS = {"shoe": "shoes", "sneaker": "sneakers", "boot": "boots", "sandal": "sandals", "earring": "earrings", "glove": "gloves"}
#: What is said where the closer look does not bear out the finder's own word: a pair of dark trousers is not called jeans on a hunch.
_PLAINER = {"jeans": "trousers", "leggings": "trousers", "leather jacket": "jacket", "denim jacket": "jacket", "puffer jacket": "jacket", "suit jacket": "jacket", "raincoat": "coat", "sneaker": "shoe", "boot": "shoe",
            "high heels": "shoe", "sandal": "shoe", "beanie": "hat", "baseball cap": "hat", "polo shirt": "shirt", "blouse": "shirt", "T-shirt": "shirt", "tank top": "top", "hoodie": "sweater", "swimsuit": "suit", "bow tie": "tie",
            "shoulder bag": "bag", "handbag": "bag", "sunglasses": "glasses"}
JEWELLERY = {"earring", "necklace", "watch", "bracelet", "ring"}
MOST = 8                                        # so many pieces are shown
HELD = "held"                                   # the kind of a piece that is carried, and not worn

#: What sort of each it is, for the eye that names pictures (tools/build_clothes.py): only what can be bought by that name.
SORTS: dict[str, tuple[str, ...]] = {
    "hat": ("straw hat", "fedora", "beanie", "bucket hat", "sun hat", "cowboy hat", "baseball cap", "flat cap", "peaked cap", "hood"),
    "helmet": ("bicycle helmet", "motorcycle helmet", "hard hat", "ski helmet", "cricket helmet", "baseball helmet", "ice hockey helmet"),
    "glasses": ("glasses", "sunglasses", "ski goggles"), "scarf": ("wool scarf", "silk scarf", "bandana"), "tie": ("tie", "bow tie"),
    "over": ("denim jacket", "leather jacket", "puffer jacket", "bomber jacket", "rain jacket", "suit jacket", "ski jacket", "track jacket", "fleece jacket", "trench coat", "wool overcoat", "puffer coat", "parka",
             "raincoat", "plastic rain poncho", "cardigan", "hooded jacket"),
    "top": ("dress shirt", "polo shirt", "flannel shirt", "blouse", "striped shirt", "plaid shirt", "t-shirt", "striped t-shirt", "graphic t-shirt", "tank top", "turtleneck sweater", "knitted sweater", "sweatshirt",
            "hoodie", "long-sleeved t-shirt", "football jersey", "cycling jersey"),
    "vest": ("suit vest", "puffer vest", "safety vest", "tank top", "life jacket", "sports bra"),
    "dress": ("summer dress", "evening dress", "maxi dress", "floral dress", "overalls", "swimsuit", "bikini", "cycling suit", "ski suit",
              "trench coat", "wool overcoat"),
    "bottom": ("trousers", "jeans", "ripped jeans", "chinos", "cargo trousers", "suit trousers", "leggings", "sweatpants", "leather trousers", "shorts", "denim shorts", "sports shorts", "cycling shorts", "pleated skirt",
               "mini skirt", "long skirt", "pencil skirt"),
    "shoes": ("leather dress shoes", "loafers", "high heels", "running shoes", "canvas sneakers", "high-top sneakers", "ankle boots", "hiking boots", "knee-high boots", "rubber boots", "work boots", "flip-flops",
              "sandals", "ballet flats", "football boots", "ice skates"),
    "bag": ("shoulder bag", "tote bag", "crossbody bag", "clutch bag", "shopping bag", "plastic bag", "briefcase"), "watch": ("smartwatch", "wristwatch"),
    "necklace": ("pearl necklace", "gold chain necklace", "silver necklace", "pendant necklace", "bead necklace"), "earring": ("hoop earrings", "pearl earrings", "drop earrings", "stud earrings"),
    "bracelet": ("bangle", "bead bracelet", "wristband"), "ring": ("ring",), "belt": ("belt",), "glove": ("leather gloves", "sports gloves", "knitted gloves"), "headphones": ("headphones", "earbuds"),
    "backpack": ("backpack",), "umbrella": ("umbrella",),
}
#: What a cut-out shows when there is no such piece on it.
OTHER = ("a face", "hair", "an ear", "a bare hand", "a bare arm", "bare legs", "a wall", "a pavement", "grass", "a tree", "a car", "a bicycle", "an animal", "food", "a street", "a sign with letters", "furniture", "a camera")


@dataclass
class Piece:
    kind: str
    called: str                                 # what the finder took it for: "sneaker"
    box: Box                                    # in the picture of the person
    score: float = 0.0
    colour: str = ""
    sort: str = ""                              # what sort of it, when that is plain
    picture: Any = field(default=None, repr=False)

    @property
    def name(self) -> str:
        """As it is said: "black leather jacket", "white sneakers"."""
        return " ".join(filter(None, (self.colour, _PAIRS.get(self.sort, self.sort) or _PAIRS.get(self.called, self.called))))

    @property
    def shop(self) -> str:
        """Where one like it is sold: a search among shops, by these words and nothing else. Of a weapon, nothing."""
        if self.called in outfit.NOT_SOLD:
            return ""
        return f"https://www.google.com/search?udm=28&q={quote_plus(self.name)}"


@dataclass
class Worn:
    pieces: list[Piece] = field(default_factory=list)       # from the head down
    features: list[str] = field(default_factory=list)       # "a beard", "a stroller"
    uniform: Optional[outfit.Uniform] = None
    writing: list[str] = field(default_factory=list)        # "POLICE", "Nike": of what stands on the clothes, what may be told

    def said(self) -> str:
        """In a line or two: the uniform, what stands on it, what is carried, and what else is plain to see."""
        parts = []
        if self.uniform is not None:
            parts.append(self.uniform.said[:1].upper() + self.uniform.said[1:])
        if self.writing:
            parts.append(f"On it: {', '.join(self.writing)}")
        if held := [piece.called for piece in self.pieces if piece.kind == HELD]:
            parts.append(f"Carries: {', '.join(held)}")
        if self.features:
            parts.append(f"Also to be seen: {', '.join(self.features)}")
        return ". ".join(parts)


# -- colour ------------------------------------------------------------------------------------------------------------
def _cloth(picture: np.ndarray, box: Box) -> Optional[np.ndarray]:
    """The pixels of the piece itself, without the street and the skin around it, as rows of L, a, b."""
    import cv2
    x, y, w, h = box
    a, b = max(0, x - w // 3), max(0, y - h // 3)
    near = picture[b:y + h + h // 3, a:x + w + w // 3]
    if min(near.shape[:2]) < 8:
        return None
    scale = min(1.0, 110 / max(near.shape[:2]))
    near = cv2.resize(near, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else near
    inner = (round((x - a) * scale), round((y - b) * scale), max(3, round(w * scale)), max(3, round(h * scale)))
    mask = np.full(near.shape[:2], cv2.GC_BGD, np.uint8)
    mask[inner[1]:inner[1] + inner[3], inner[0]:inner[0] + inner[2]] = cv2.GC_PR_FGD
    middle = np.zeros_like(mask)
    middle[inner[1] + inner[3] // 6:inner[1] + inner[3] - inner[3] // 6, inner[0] + inner[2] // 6:inner[0] + inner[2] - inner[2] // 6] = 1
    if (mask == cv2.GC_BGD).sum() > 40 and (mask == cv2.GC_PR_FGD).sum() > 40:
        try:
            cv2.setRNGSeed(1)
            cv2.grabCut(near, mask, None, np.zeros((1, 65)), np.zeros((1, 65)), 2, cv2.GC_INIT_WITH_MASK)
        except cv2.error:
            pass
    own = (mask == cv2.GC_PR_FGD) & (middle > 0)
    if own.sum() < 0.2 * middle.sum():
        own = middle > 0
    lab = cv2.cvtColor(near, cv2.COLOR_BGR2LAB)[own].astype(np.float32) - (0, 128, 128)
    return lab * (100 / 255, 1, 1)


def _light(picture: np.ndarray) -> tuple[np.ndarray, float]:
    """The tint of the light itself, seen in what has hardly any colour, and how dark the darkest in the picture is. In
    the shade all is a little blue, and beige shorts look grey there. Only that is put right: a warm light and a green
    lawn mislead less than undoing them does."""
    import cv2
    scale = min(1.0, 160 / max(picture.shape[:2]))
    small = cv2.resize(picture, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else picture
    lab = (cv2.cvtColor(np.ascontiguousarray(small), cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float32) - (0, 128, 128)) * (100 / 255, 1, 1)
    plain = lab[np.hypot(lab[:, 1], lab[:, 2]) < 14]
    tint = np.median(plain[:, 1:], axis=0) if len(plain) > 0.15 * len(lab) else np.zeros(2)
    return np.array([0.0, 0.0, 0.8 * float(np.clip(tint[1] + 1.5, -9, 0))]), float(np.percentile(lab[:, 0], 4))


def _shade(lab: np.ndarray) -> np.ndarray:
    """What each pixel would be called, as a number in ``_SHADES``."""
    light, a, b = lab[:, 0], lab[:, 1], lab[:, 2]
    strong, hue = np.hypot(a, b), np.degrees(np.arctan2(b, a)) % 360
    out = np.select([light < 22, light < 78], [0, 1], 2)                            # black, grey, white
    warm = np.select([hue < 5, hue < np.where(light < 50, 50, 42), hue < 72, hue < 103], [9, 5, 6, 7], 8)
    warm = np.where((hue >= 103) & (hue < 190), 8, np.where((hue >= 190) & (hue < 300), 4, np.where((hue >= 300) & (hue < 340), 10, np.where(hue >= 340, 9, warm))))
    warm = np.where((warm == 4) & (light < 30), 3, warm)                            # dark blue
    warm = np.where((warm == 5) & (light > 60) & (strong < 50), 9, warm)                            # a light red is pink
    warm = np.where(np.isin(warm, (5, 6, 7)) & (hue > 28) & (light < 48) & (strong < 48), 11, warm)
    warm = np.where((warm == 7) & (light < 58), 8, warm)                            # a dark yellow is olive
    warm = np.where(np.isin(warm, (6, 7)) & (strong < 30), np.where(light > 55, 12, 11), warm)
    least = np.where(light < 25, 13, np.where((hue > 190) & (hue < 300) & (light > 60), 17, 11))        # white in the shade is lit by the sky
    pale = (hue >= 40) & (hue < 100) & (light > 48) & (light < 82) & (strong > 7.5)
    return np.where(strong > least, warm, np.where(pale, 12, out))


_SHADES = ("black", "grey", "white", "dark blue", "blue", "red", "orange", "yellow", "green", "pink", "purple", "brown", "beige")


def colour_of(picture: np.ndarray, box: Box) -> str:
    """What one would call the colour of a piece: "blue", "black and white". "" where it has none that is plain."""
    lab = _cloth(picture, box)
    if lab is None or len(lab) < 12:
        return ""
    tint, darkest = _light(picture)
    lab = lab - tint
    count = np.bincount(_shade(lab), minlength=len(_SHADES)) / len(lab)
    # Folds and shade make one cloth look like two: a dark blue is black in the creases, a white one grey.
    for dark, plain in ((0, 3), (3, 4), (1, 2), (1, 0), (11, 12)):
        if count[plain] >= count[dark] > 0 and count[plain] > 0.25:
            count[plain] += count[dark]
            count[dark] = 0
    order = np.argsort(-count)
    first, second = order[0], order[1]
    if count[first] >= 0.55 or count[first] >= 0.4 and count[second] < 0.6 * count[first]:
        light = float(np.median(lab[:, 0]))
        return "dark grey" if first in (0, 1) and 18 <= light < 36 and light > darkest + 11 else _SHADES[first]
    if count[first] + count[second] >= 0.72 and count[second] >= 0.27:
        near = {first, second} in ({0, 1}, {1, 2}, {11, 12}, {0, 3}, {3, 4}, {0, 11}, {6, 11}, {5, 6}, {5, 9}, {6, 7}, {5, 11}, {2, 12})       # one cloth in light and shade
        return _SHADES[first] if near else f"{_SHADES[first]} and {_SHADES[second]}"
    return ""


# -- which of what was found is worn by this one -----------------------------------------------------------------------
def _part(inner: Sequence[float], outer: Sequence[float]) -> float:
    """How much of the first box lies in the second, from 0 to 1."""
    across = min(inner[0] + inner[2], outer[0] + outer[2]) - max(inner[0], outer[0])
    down = min(inner[1] + inner[3], outer[1] + outer[3]) - max(inner[1], outer[1])
    return max(0.0, across) * max(0.0, down) / max(1.0, inner[2] * inner[3])


def fits(kind: str, box: Sequence[float], body: Sequence[float], whole: bool = True) -> bool:
    """Whether that piece can be worn there: a "hat" at the knee is a bag. Of somebody who sits, or is not seen as a
    ``whole``, only the size can be told."""
    what, tall = WORN[kind], body[3]
    if not whole or tall < 1.9 * body[2]:
        return box[3] <= 2.6 * what.most * tall
    return what.top <= (box[1] + box[3] / 2 - body[1]) / tall <= what.foot and box[3] <= 1.1 * what.most * tall


def theirs(kind: str, box: Sequence[float], body: Sequence[float], others: Iterable[Sequence[float]]) -> bool:
    """Whether it belongs to the one who is looked at, and not to somebody beside or behind them."""
    if _part(box, body) < (0.35 if kind == "umbrella" else 0.6):
        return False
    if kind == "umbrella" and box[2] < 0.5 * body[2] and box[3] < 2 * box[2]:
        return False                            # an open one is wider than that: it is held by somebody far behind
    middle = box[0] + box[2] / 2
    off = abs(middle - body[0] - body[2] / 2) / body[2]
    for other in others:
        if _part(box, other) < 0.85 or _part(other, body) > 0.9 and _part(body, other) > 0.7:
            continue
        if fits(kind, box, other) and abs(middle - other[0] - other[2] / 2) / other[2] < off:
            return False
    return True


def choose(seen: Iterable[Any], body: Sequence[float], others: Sequence[Sequence[float]] = (), whole: bool = True) -> list[tuple[str, Any]]:
    """What is worn, as (kind, find): one piece for each place on the body, the surest; of shoes, gloves and earrings one stands for
    the pair. A dress or a suit is not also a shirt and a skirt."""
    kept: dict[str, tuple[str, Any]] = {}
    for one in sorted(seen, key=lambda s: -s.score):
        kind = NAMES.get(one.name)
        if kind is None or one.score < WORN[kind].least or min(one.box[2:]) < 8 or not fits(kind, one.box, body, whole) or not theirs(kind, one.box, body, others):
            continue
        kept.setdefault(WORN[kind].spot, (kind, one))

    def score(spot: str) -> float:
        return kept[spot][1].score if spot in kept else 0.0
    if "dress" in kept:
        rest = [spot for spot in ("over", "top", "vest", "legs") if spot in kept and spot != "over"]
        long = rest == ["legs"] and kept["legs"][1].name == "skirt" and score("legs") <= score("dress")      # the lower half of a dress or a coat
        if not long and any(score(spot) > 0.7 * score("dress") for spot in rest):
            del kept["dress"]
        else:
            for spot in rest:
                del kept[spot]
    for spot in ("over", "top"):                # half of a shirt, or the front of a jacket
        if "vest" in kept and spot in kept and _part(kept["vest"][1].box, kept[spot][1].box) > 0.8:
            del kept["vest" if score("vest") <= score(spot) or _part(kept[spot][1].box, kept["vest"][1].box) < 0.6 else spot]
    if "over" in kept and kept.get("legs", ("", None))[0] == "bottom" and kept["legs"][1].name == "skirt" and kept["over"][1].name in ("coat", "raincoat"):
        del kept["legs"]                        # the foot of a long coat
    if "over" in kept and "top" in kept and _part(kept["over"][1].box, kept["top"][1].box) > 0.75:
        del kept["over" if score("top") > score("over") else "top"]     # the same thing, called twice: what is under a jacket shows only in part
    if "tie" in kept and not {"over", "top", "vest"} & set(kept):
        del kept["tie"]
    return sorted(kept.values(), key=lambda k: (k[0] == "umbrella", k[1].box[1] + k[1].box[3] / 2))


# -- what sort it is ---------------------------------------------------------------------------------------------------
_table: Optional[tuple[list[tuple[str, str]], np.ndarray]] = None


def _names() -> tuple[list[tuple[str, str]], np.ndarray]:
    global _table
    if _table is None:
        with resources.files("aurelia.data").joinpath("clothes.npz").open("rb") as file:
            held = np.load(file)
            rows = held["table"].astype(np.float32)
            _table = [tuple(str(line).split("\t")) for line in held["names"]], rows / np.linalg.norm(rows, axis=1, keepdims=True)    # type: ignore[assignment]
    return _table       # type: ignore[return-value]


SURE, LEAD = 0.07, 0.012


def sort_of(kind: str, called: str, numbers: np.ndarray) -> Optional[str]:
    """What sort of it a cut-out shows, by what the eye made of it. None when it shows no such thing. Where none stands out the finder's own
    word stays (""), or a plainer one if the eye does not see that at all."""
    names, table = _names()
    scores = table @ numbers
    mine = sorted(((float(s), name) for s, (of, name) in zip(scores, names) if of == kind), reverse=True)
    other = max(float(s) for s, (of, _) in zip(scores, names) if not of)
    if not mine:
        return ""
    if other > mine[0][0] + 0.02:
        return None
    lead = mine[0][0] - (mine[1][0] if len(mine) > 1 else 0.0)
    if mine[0][0] >= SURE and lead >= LEAD:
        return mine[0][1]
    alike = max((s for s, name in mine if called.lower().split()[-1] in name), default=None)
    return _PLAINER.get(called, "") if alike is not None and alike < mine[0][0] - LEAD or alike is None and called in _PLAINER else ""


# -- all of it ---------------------------------------------------------------------------------------------------------
def cut(picture: np.ndarray, box: Box, room: float = 0.06) -> np.ndarray:
    x, y, w, h = box
    side = round(room * max(w, h))
    return picture[max(0, y - side):y + h + side, max(0, x - side):x + w + side]


def look(picture: np.ndarray, body: Sequence[float], seek: Callable[..., list], quick: Sequence[Any] = (), numbers: Optional[Callable[[np.ndarray], np.ndarray]] = None,
         still: Callable[[], bool] = lambda: True, told: Callable[[Worn], None] = lambda worn: None, lines: Callable[[], Sequence[str]] = tuple, country: str = "") -> Worn:
    """Every piece on the one person whose place in the picture is ``body``. ``quick`` is what the quick finder saw in it: the people beside
    them, and the shoes and bags it knows, which are ``told`` at once. ``seek`` finds the rest by name, in some seconds. ``numbers`` is
    the eye that names pictures. ``lines`` reads what stands on the clothes. ``still``: whether it is wanted yet; it is given up between two steps."""
    others = [one.box for one in quick if one.name.lower() == "person" and _part(one.box, body) * _part(body, one.box) < 0.6]
    first = [replace(one, name=_QUICK[one.name]) for one in quick if one.name in _QUICK and one.score >= QUICK]
    known: dict[tuple[str, Box], Piece] = {}
    whole = body[1] > 2 and body[1] + body[3] < picture.shape[0] - 2       # else the edge of the picture cuts off the head or the feet

    def made(finds: Sequence[Any]) -> list[Piece]:
        out = []
        for kind, one in choose(finds, body, others, whole):
            if not still():
                break
            if (kind, one.box) not in known:
                known[kind, one.box] = _piece(picture, kind, one, numbers)
            if known[kind, one.box].kind and known[kind, one.box].name not in [p.name for p in out]:       # the upper and the lower half of one coat
                out.append(known[kind, one.box])
        out = sorted(out, key=lambda p: -p.score)[:MOST]
        return sorted(out, key=lambda p: (p.kind == "umbrella", p.box[1] + p.box[3] / 2))
    pieces = made(first) if first else []
    if pieces and still():
        told(Worn(pieces))
    written = list(lines()) if still() else []
    uniform = outfit.uniform_of(numbers(cut(picture, (int(body[0]), int(body[1]), int(body[2]), int(body[3])), 0.04)), written) if numbers is not None and still() else None
    writing = outfit.told(written, country)
    if (uniform or writing) and still():
        told(Worn(pieces, uniform=uniform, writing=writing))
    if not still():
        return Worn()
    seen = seek(picture, ASKED, least=0.18, each=4, soon=True)
    held = {WORN[kind].spot for kind, _ in choose(seen, body, others, whole)}
    pieces = made([*seen, *(one for one in first if WORN[NAMES[one.name]].spot not in held)])
    if numbers is not None:
        things = outfit.carried(seen, body, others, lambda box: numbers(cut(picture, box, 0.1)), still)
        room = MOST - len(things)
        pieces = [piece for piece in pieces if piece in sorted(pieces, key=lambda p: -p.score)[:room]]
        pieces += [Piece(HELD, name, one.box, one.score, picture=cut(picture, one.box, 0.1).copy()) for name, one in things]
    plain = [said for name, (said, least) in FEATURES.items()
             if any(one.name == name and one.score >= least and _part(one.box, body) > 0.3 and (name not in ("beard", "long hair") or theirs("hat", one.box, body, others)) for one in seen)]
    return Worn(pieces, plain, uniform, writing)


def _piece(picture: np.ndarray, kind: str, one: Any, numbers: Optional[Callable[[np.ndarray], np.ndarray]]) -> Piece:
    """What was found, with its colour and its sort. Without a kind where the closer look says that it is no such thing."""
    near = cut(picture, one.box)
    piece = Piece(kind, one.name, one.box, one.score, picture=near.copy())
    if numbers is not None and min(near.shape[:2]) >= 16:
        sort = sort_of(kind, one.name, numbers(near))
        if sort is None:
            piece.kind = ""
            return piece
        piece.sort = sort
    if kind not in ("glasses", *JEWELLERY):         # too little of it to tell metal from skin
        piece.colour = colour_of(picture, one.box)
    return piece
