"""What kind of uniform somebody wears, what stands on it, and what they carry.

It is told of the clothes and the things, as they are seen: "a police uniform", "a trombone". Who somebody is, and where they or
their family come from, is neither asked nor told, and no name that stands on a uniform is read out: of the lettering only the
words of a service ("POLICE") and the make of the clothes are kept.
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib import resources
from typing import Any, Callable, Iterable, Optional, Sequence

import numpy as np

from . import brands
from .brands import flat

Box = tuple[int, int, int, int]                 # left, top, width, height

#: Each kind of uniform: how it is said, and how it would be described to the eye that names pictures (tools/build_clothes.py).
UNIFORMS: dict[str, tuple[str, tuple[str, ...]]] = {
    "police": ("a police uniform", ("a police officer in uniform", "a person wearing a police uniform", "riot police with helmets")),
    "fire": ("firefighter's gear", ("a firefighter in turnout gear", "a person wearing a firefighter's jacket and helmet", "a wildland firefighter in a yellow shirt and helmet")),
    "military": ("a military uniform", ("a soldier in camouflage uniform", "a person wearing a military uniform", "an army officer in dress uniform")),
    "medical": ("hospital clothes", ("a surgeon in scrubs", "a nurse in scrubs", "a doctor in a white coat with a stethoscope")),
    "ambulance": ("ambulance uniform", ("a paramedic in uniform", "an ambulance worker in a high-visibility jacket")),
    "kitchen": ("kitchen clothes", ("a chef in a white chef's jacket", "a cook wearing an apron and a cook's hat")),
    "hi-vis": ("high-visibility work clothes", ("a worker in a high-visibility vest", "a construction worker with a hard hat and a safety vest")),
    "flight": ("flight crew uniform", ("an airline pilot in uniform", "a flight attendant in uniform")),
    "security": ("a security guard's uniform", ("a security guard in uniform",)),
    "railway": ("railway uniform", ("a train conductor in uniform",)),
    "laboratory": ("a lab coat or clean-room suit", ("a scientist in a white lab coat",)),
}
#: What people look like who wear none.
PLAIN = ("a person in everyday clothes", "a pedestrian in a jacket and jeans", "a person in a coat", "a person in a t-shirt", "a man in a suit", "a woman in a dress", "a tennis player", "a person in sports clothes",
         "a person in a raincoat", "a person seen from behind", "a hand holding something", "a statue", "an old painting of people", "a person in a costume", "a naked person", "a screen", "a person in a black jacket",
         "a person with a backpack")
#: How far a uniform has to stand out from those, and from the next kind of uniform.
SURE, STANDS_OUT, LEAD = 0.1, 0.035, 0.012
#: A word of the service on it says which one it is, where the looks leave it open.
OPEN = -0.03

#: What is written on uniforms, without spaces and accents, and the service it tells.
SERVICES: dict[str, tuple[str, ...]] = {
    "police": ("police", "policia", "policja", "policie", "policija", "polis", "polisen", "politi", "politie", "poliisi", "polizei", "polizia", "gendarmerie", "gendarmeria", "carabinieri", "guardiacivil", "sheriff", "rendorseg",
               "politia", "警察", "警视", "경찰", "полиция", "полиція", "αστυνομια", "ตำรวจ", "شرطة", "پلیس"),
    "fire": ("fire", "firerescue", "firedept", "firebrigade", "firefighter", "feuerwehr", "pompiers", "sapeurspompiers", "bomberos", "bombeiros", "vigilidelfuoco", "brandweer", "straz", "hasici", "gasilci", "tuzolto", "消防", "소방", "пожарная"),
    "military": ("army", "navy", "airforce", "marines", "usarmy", "usnavy", "usairforce", "bundeswehr", "coastguard"),
    "ambulance": ("ambulance", "paramedic", "ems", "emt", "rettungsdienst", "notarzt", "ambulancia", "ambulanza", "samu", "救急", "скорая"),
    "security": ("security", "securite", "seguridad", "sicherheit", "sicherheitsdienst", "ochrona", "sicurezza", "seguranca", "保安", "警備"),
    "flight": ("cabincrew", "flightcrew", "groundcrew"),
}
_SERVICE = {flat(word): kind for kind, words in SERVICES.items() for word in words}
#: Other words that stand on working clothes and tell no name.
WORDS = frozenset(("staff", "crew", "press", "steward", "volunteer", "medic", "rescue", "event", "team", "doctor", "nurse", "marshal", "traffic", "conductor", "driver", "guide", "maintenance", "engineer", "coach", "presse", "prensa"))
_MAKES = ("clothes shop", "shoe shop", "sports", "outdoor", "bag", "watches", "fashion accessories")

#: What can be carried, as the finder is asked for it, and how sure the finder has to be. The eye that names pictures has to say the same.
CARRIED: dict[str, float] = {
    "suitcase": 0.35, "briefcase": 0.38, "mobile phone": 0.35, "camera": 0.35, "video camera": 0.35, "tripod": 0.4, "tablet computer": 0.38, "laptop": 0.38, "book": 0.38, "newspaper": 0.38, "sheet of paper": 0.38,
    "coffee cup": 0.35, "water bottle": 0.38, "ice cream": 0.35, "bouquet of flowers": 0.35, "guitar": 0.35, "violin": 0.35, "trumpet": 0.38, "trombone": 0.38, "skateboard": 0.35, "tennis racket": 0.35, "ball": 0.35,
    "surfboard": 0.38, "hockey stick": 0.38, "broom": 0.38, "hammer": 0.4, "shovel": 0.4, "toolbox": 0.4, "clipboard": 0.4, "microphone": 0.38, "walkie-talkie": 0.38, "shield": 0.38, "rifle": 0.5, "stethoscope": 0.3,
    "gas mask": 0.4, "air tank": 0.4, "knife": 0.5, "frying pan": 0.38,
}
#: Between these the eye decides.
_ALIKE = ({"camera", "video camera"}, {"trumpet", "trombone"}, {"guitar", "violin"}, {"book", "newspaper", "sheet of paper"}, {"briefcase", "suitcase"})
#: What a cut-out shows when it is none of them.
ELSE = ("a face", "hair", "an ear", "a bare hand", "a bare arm", "bare legs", "a wall", "a pavement", "grass", "a tree", "a car", "an animal", "food", "a street", "a sign with letters", "furniture", "a shirt", "a jacket", "an apron",
        "trousers", "a shoe", "a hat", "a helmet", "a glove", "a belt", "a backpack", "a handbag", "a shopping bag", "a wristwatch", "a window", "a door", "a rope", "a wheel", "a kitchen", "a machine", "a pole")
SEEN = 0.09                                     # how well the eye has to see it
#: No shop is looked for where one like these is sold.
NOT_SOLD = frozenset(("rifle", "knife", "shield", "gas mask"))
MOST = 3                                        # so many things are shown

_held: dict[str, tuple[list[str], np.ndarray]] = {}


@dataclass(frozen=True)
class Uniform:
    kind: str                                   # "police"
    said: str                                   # "a police uniform"
    read: str = ""                              # the word on it that says so: "POLICE"


def rows() -> dict[str, list[tuple[str, str]]]:
    """What the eye is taught, as (name, how it is described): for tools/build_clothes.py."""
    return {"uniform": [*((kind, f"a photo of {line}.") for kind, (_, lines) in UNIFORMS.items() for line in lines), *(("", f"a photo of {line}.") for line in PLAIN)],
            "carried": [*((name, f"a photo of a {name}.") for name in CARRIED), *(("", f"a photo of {line}.") for line in ELSE)]}


def _table(which: str) -> tuple[list[str], np.ndarray]:
    if which not in _held:
        with resources.files("aurelia.data").joinpath("outfit.npz").open("rb") as file:
            held = np.load(file)
            table = held[f"{which}_table"].astype(np.float32)
            _held[which] = [str(name) for name in held[f"{which}_names"]], table / np.linalg.norm(table, axis=1, keepdims=True)
    return _held[which]


def _best(which: str, numbers: np.ndarray) -> dict[str, float]:
    names, table = _table(which)
    best: dict[str, float] = {}
    for name, score in zip(names, table @ (numbers / max(1e-9, float(np.linalg.norm(numbers))))):
        best[name] = max(best.get(name, -1.0), float(score))
    return best


# -- what is written on it ---------------------------------------------------------------------------------------------
def service(text: str) -> str:
    """Which service the lettering names: "police" of "POLICE MEDIC", else nothing. Only whole words count, or all of it together."""
    parts = [flat(word) for word in text.split()]
    for said in (flat(text), *(a + b for a, b in zip(parts, parts[1:])), *parts):
        if said in _SERVICE:
            return _SERVICE[said]
    return ""


def told(lines: Iterable[str], country: str = "") -> list[str]:
    """Of what stands on somebody's clothes, what may be told: the words of a service, and the make. All else may be a name."""
    kept: list[str] = []
    for line in lines:
        words = line.split()
        known = [word for n, word in enumerate(words) if flat(word) in _SERVICE or flat(word) in WORDS or n and flat(words[n - 1] + word) in _SERVICE or n + 1 < len(words) and flat(word + words[n + 1]) in _SERVICE]
        if known:
            said = " ".join(known)
        else:
            make = brands.likely(line, country)
            said = make.name if make is not None and make.alike == 1 and make.kind in _MAKES else ""
        if said and flat(said) not in map(flat, kept):
            kept.append(said)
    return kept[:3]


# -- the uniform -------------------------------------------------------------------------------------------------------
def uniform_of(numbers: Optional[np.ndarray], lines: Sequence[str] = ()) -> Optional[Uniform]:
    """What kind of uniform it is, by what the eye made of the whole person and by the words on it. None when it may as well be none."""
    word, kind = next(((line, found) for line in lines if (found := service(line))), ("", ""))
    if numbers is None:
        return None
    best = _best("uniform", numbers)
    plain = best.pop("")
    if kind and best[kind] >= plain + OPEN:
        return Uniform(kind, UNIFORMS[kind][0], told([word])[0])
    first, second = sorted(best, key=lambda name: -best[name])[:2]
    if best[first] < SURE or best[first] < plain + STANDS_OUT:
        return None
    if best[first] - best[second] < LEAD:
        return Uniform("", "a uniform or working clothes")      # which one is open
    return Uniform(first, UNIFORMS[first][0])


# -- what they carry ---------------------------------------------------------------------------------------------------
def same(found: str, numbers: np.ndarray) -> str:
    """What the eye calls a cut-out that the finder took for ``found``: that, or something much like it. Nothing where it sees another thing."""
    best = _best("carried", numbers)
    other = best.pop("")
    name = max(best, key=lambda one: best[one])
    if best[name] < max(SEEN, other) or name != found and not any({name, found} <= alike for alike in _ALIKE):
        return ""
    return name


def _part(inner: Sequence[float], outer: Sequence[float]) -> float:
    across = min(inner[0] + inner[2], outer[0] + outer[2]) - max(inner[0], outer[0])
    down = min(inner[1] + inner[3], outer[1] + outer[3]) - max(inner[1], outer[1])
    return max(0.0, across) * max(0.0, down) / max(1.0, inner[2] * inner[3])


def carried(seen: Iterable[Any], body: Sequence[float], others: Sequence[Sequence[float]], numbers: Callable[[Box], np.ndarray], still: Callable[[], bool] = lambda: True) -> list[tuple[str, Any]]:
    """What this one person carries, as (name, find), the surest first. ``numbers``: what the eye makes of that part of the picture."""
    kept: list[tuple[str, Any]] = []
    for one in sorted(seen, key=lambda s: -s.score):
        if len(kept) >= MOST or not still():
            break
        if one.name not in CARRIED or one.score < CARRIED[one.name] or min(one.box[2:]) < 12 or _part(one.box, body) < 0.5:
            continue
        middle = one.box[0] + one.box[2] / 2
        off = abs(middle - body[0] - body[2] / 2) / body[2]
        if any(_part(one.box, other) > 0.85 and abs(middle - other[0] - other[2] / 2) / other[2] < off for other in others):
            continue                                            # it is nearer to somebody else
        name = same(one.name, numbers(one.box))
        if name and not any(name == had or _part(one.box, find.box) > 0.6 for had, find in kept):
            kept.append((name, one))
    return kept
