"""What somebody in a picture is wearing: every piece that can be made out, its colour, what sort it is, and where to find
one like it.

The clothes are looked at, and not the person. Who it is, how old, from where or how they are is neither asked nor told;
a picture that is looked at here stays on this computer and is not kept.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional
from urllib.parse import quote_plus

import numpy as np

#: What is looked for, by the place on the body where it is worn: from the top of the box about the person (0) to its foot (1).
#: Then how much of the person's height it may take up at most, and how sure the finder has to be.
WORN: dict[str, tuple[float, float, float, float]] = {
    "hat": (-0.06, 0.24, 0.22, 0.24), "cap": (-0.06, 0.24, 0.2, 0.24), "helmet": (-0.06, 0.26, 0.26, 0.26), "glasses": (0.0, 0.24, 0.1, 0.2), "sunglasses": (0.0, 0.24, 0.1, 0.2),
    "headphones": (-0.04, 0.26, 0.2, 0.24), "earring": (0.02, 0.26, 0.08, 0.2), "necklace": (0.08, 0.42, 0.2, 0.2), "scarf": (0.08, 0.6, 0.45, 0.24), "tie": (0.12, 0.55, 0.35, 0.24),
    "jacket": (0.08, 0.75, 0.65, 0.2), "coat": (0.08, 0.9, 0.85, 0.2), "hoodie": (0.05, 0.7, 0.6, 0.22), "sweater": (0.08, 0.7, 0.55, 0.2), "shirt": (0.08, 0.7, 0.55, 0.2),
    "T-shirt": (0.08, 0.7, 0.55, 0.2), "vest": (0.08, 0.7, 0.55, 0.24), "dress": (0.08, 0.95, 0.85, 0.22), "skirt": (0.35, 0.95, 0.5, 0.22), "trousers": (0.35, 1.02, 0.62, 0.2),
    "jeans": (0.35, 1.02, 0.62, 0.2), "shorts": (0.35, 0.8, 0.35, 0.22), "belt": (0.35, 0.65, 0.1, 0.22), "shoe": (0.8, 1.06, 0.18, 0.2), "sneaker": (0.8, 1.06, 0.18, 0.2),
    "boot": (0.65, 1.06, 0.35, 0.22), "sandal": (0.8, 1.06, 0.16, 0.22), "handbag": (0.15, 0.95, 0.4, 0.22), "backpack": (0.08, 0.75, 0.5, 0.22), "watch": (0.25, 0.75, 0.09, 0.2),
    "bracelet": (0.25, 0.75, 0.08, 0.2), "ring": (0.25, 0.75, 0.05, 0.2), "umbrella": (-0.4, 1.0, 1.0, 0.3), "glove": (0.3, 0.75, 0.15, 0.24),
}
#: One place on the body, one piece: a coat is not a jacket and a sweater as well.
_SPOTS = (("hat", "cap", "helmet"), ("glasses", "sunglasses"), ("jacket", "coat", "hoodie", "sweater", "shirt", "T-shirt", "vest", "dress"), ("trousers", "jeans", "shorts", "skirt"),
          ("shoe", "sneaker", "boot", "sandal"), ("handbag",), ("backpack",), ("watch", "bracelet"))
#: Said of a pair, as anybody would.
_PAIRS = {"shoe": "shoes", "sneaker": "sneakers", "boot": "boots", "sandal": "sandals", "earring": "earrings", "glove": "gloves"}
JEWELLERY = {"earring", "necklace", "watch", "bracelet", "ring"}
#: What sort of each it is, for the eye that names things: only what can be bought by that name.
SORTS: dict[str, tuple[str, ...]] = {
    "hat": ("straw hat", "fedora", "beanie", "bucket hat", "sun hat", "cowboy hat"), "cap": ("baseball cap", "flat cap"), "helmet": ("bicycle helmet", "motorcycle helmet", "hard hat"),
    "jacket": ("denim jacket", "leather jacket", "puffer jacket", "blazer", "bomber jacket", "rain jacket", "suit jacket"), "coat": ("trench coat", "wool overcoat", "puffer coat", "parka", "raincoat"),
    "shirt": ("dress shirt", "polo shirt", "flannel shirt", "blouse", "striped shirt"), "T-shirt": ("plain t-shirt", "striped t-shirt", "graphic t-shirt", "tank top"),
    "sweater": ("turtleneck sweater", "knitted cardigan", "crew neck sweater"), "dress": ("summer dress", "evening dress", "maxi dress", "floral dress"),
    "trousers": ("chinos", "cargo trousers", "suit trousers", "leggings", "sweatpants"), "skirt": ("pleated skirt", "mini skirt", "long skirt"), "shorts": ("denim shorts", "sports shorts"),
    "shoe": ("leather dress shoes", "loafers", "high heels", "running shoes", "canvas sneakers"), "sneaker": ("running shoes", "canvas sneakers", "high-top sneakers"),
    "boot": ("ankle boots", "hiking boots", "knee-high boots", "rubber boots"), "sandal": ("flip-flops", "leather sandals"),
    "handbag": ("shoulder bag", "tote bag", "crossbody bag", "clutch bag", "shopping bag"), "backpack": ("hiking backpack", "laptop backpack"),
    "watch": ("smartwatch", "wristwatch with a leather strap", "metal wristwatch"),
}


@dataclass
class Piece:
    kind: str
    box: tuple[int, int, int, int]              # in the picture of the person
    score: float = 0.0
    colour: str = ""
    sort: str = ""                              # what sort of it, when that is plain
    picture: Any = field(default=None, repr=False)

    @property
    def name(self) -> str:
        """As it is said: "black leather jacket", "white sneakers"."""
        plain = _PAIRS.get(self.kind, self.kind)
        return " ".join(filter(None, (self.colour, self.sort or plain)))

    @property
    def shop(self) -> str:
        """Where one like it is sold: a search among shops, by what it looks like."""
        return f"https://www.google.com/search?udm=28&q={quote_plus(self.name)}"


def colour_of(picture: np.ndarray) -> str:
    """The colour of its middle. "" where it has none of its own: a picture blue-green-red."""
    from .tracks import colour_name
    height, width = picture.shape[:2]
    return colour_name(picture[height // 5:max(height // 5 + 1, height - height // 5), width // 5:max(width // 5 + 1, width - width // 5)])


def fits(kind: str, box: tuple, tall: int) -> bool:
    """Whether that piece can be worn there: a "hat" at the knee is a bag."""
    top, bottom, most, _ = WORN[kind]
    _, y, _, h = box
    return top <= (y + h / 2) / tall <= bottom and h <= most * tall * 1.1


def choose(seen: Iterable[Any], tall: int) -> list[tuple[str, tuple, float]]:
    """One piece for each place on the body, the surest; of shoes, gloves and earrings one stands for the pair."""
    kept: list[tuple[str, tuple, float]] = []
    for one in sorted(seen, key=lambda s: -s.score):
        if one.name not in WORN or one.score < WORN[one.name][3] or not fits(one.name, one.box, tall):
            continue
        spot = next((group for group in _SPOTS if one.name in group), (one.name,))
        rivals = [k for k in kept if k[0] in spot]
        # An open jacket over a shirt is two pieces: the one under it is much smaller and lies within the other.
        if rivals and not (spot is _SPOTS[2] and len(rivals) == 1 and {one.name, rivals[0][0]} & {"jacket", "coat", "vest"} and {one.name, rivals[0][0]} & {"shirt", "T-shirt", "sweater", "hoodie", "dress"}):
            continue
        kept.append((one.name, one.box, one.score))
    return sorted(kept, key=lambda k: (k[0] in ("umbrella",), k[1][1] + k[1][3] / 2))


def look(picture: np.ndarray, seek: Callable[..., list], sort: Optional[Callable[[np.ndarray, tuple[str, ...]], str]] = None) -> list[Piece]:
    """Every piece on the one person this picture is of, from the head down. ``seek``: finds things by their names. ``sort``: tells
    which of several names fits a picture, "" when none does clearly."""
    height, width = picture.shape[:2]
    out = []
    for kind, (x, y, w, h), score in choose(seek(picture, tuple(WORN), least=0.2, each=2), height):
        side = round(0.06 * max(w, h))
        crop = picture[max(0, y - side):min(height, y + h + side), max(0, x - side):min(width, x + w + side)]
        if min(crop.shape[:2]) < 6:
            continue
        piece = Piece(kind, (x, y, w, h), score, "" if kind in ("glasses", "ring") else colour_of(picture[max(0, y):y + h, max(0, x):x + w]), picture=crop.copy())
        if sort is not None and kind in SORTS and min(crop.shape[:2]) >= 28:
            piece.sort = sort(crop, SORTS[kind])
        out.append(piece)
    return out
