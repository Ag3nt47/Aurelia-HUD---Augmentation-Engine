"""Flags: which country's it is.

``aurelia/data/flags.npz`` holds a small chart of each: which colour stands where. A flag in a
video hangs in folds, is seen from the side or from behind, in the shade or against the light. So colours are compared by how
likely they are a red, a blue or a white in such light, and each drawing is laid on the picture in some hundred ways. What fits
no drawing well, or two about as well, is "a flag" and nothing more: a wrong country is worse than none.

Where flags may be is for the finder in ``nets``. Laying the drawings on takes some hundredths of a second for each; the recogniser of ``eyes``, where it
is there, is asked first, one look for each flag: it has seen flags as they are, and knows far more of them in folds (``name``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Iterable

import numpy as np

from .places import country_name

Box = tuple[int, int, int, int]                 # left, top, width, height

_MORE = {"GB-ENG": "England", "GB-SCT": "Scotland", "GB-WLS": "Wales", "EU": "European Union"}
COLOURS = "rmoygsbkw"
#: What the colours are printed in: red, green, blue. Two where makers differ.
_INKS = {"r": ((206, 17, 38), (225, 30, 20)), "m": ((138, 21, 56), (110, 20, 35)), "o": ((255, 130, 20), (240, 110, 30)), "y": ((255, 209, 0), (252, 220, 40)), "g": ((0, 122, 61), (0, 155, 70)),
         "s": ((90, 175, 230), (0, 135, 210)), "b": ((0, 40, 120), (0, 70, 165)), "k": ((12, 12, 12), (35, 35, 38)), "w": ((255, 255, 255), (238, 238, 236))}
FINE = (48, 32)                                 # width and height of the charts that are kept
#: What a camera turns into one another: yellow in a fold is orange, and dark blue in the sun is light blue.
_LIKE, KIN = {"y": "o", "o": "y", "b": "sk", "s": "b", "r": "m", "m": "r", "k": "b"}, 0.65
WIDE, TALL = 24, 16                             # of the grid in which a drawing and a picture are compared
STEPS = 16                                      # shades of each of red, green and blue that are told apart
LEAST = (24, 18)                                # smaller than this on the picture one in four was taken for another, so it is a flag and no more
WELL = 0.72                                     # how well a drawing has to fit
APART = 0.2                                     # and how much better than any other, in the fields where the two differ
CLOSE = 0.14                                    # those that fit about as well as the best are held against it one by one
SIGN, FAINT = 0.16, 0.45                        # where they differ only in a sign as small as this, that has to be much clearer: far off, arms fade into the cloth
RIVALS = 10                                     # so many are laid on more exactly
NUDGES = 32                                     # ways tried in each round of that
SMALLER = 0.2                                   # what a drawing loses that fits only a part of the box: Poland's is in half of all others
READS = 0.125                                   # so near to the name of a flag the recogniser puts a picture of one, and hardly ever anything else
NOTHING = 0.085                                 # below this it is most likely no flag at all
MOST = 4                                        # looked at in one picture, the surest first
SMALL = 30                                      # pixels: in a flag lower than this the arms on it are a speck
FLAG = 0.5                                      # from here on the finder is right that it is some flag
GUESS = 0.15                                    # from here on it is worth a look whether it is one


@dataclass(frozen=True)
class Flag:
    """One flag in a picture. ``code`` is empty when it is a flag and nobody can say which."""

    box: Box
    code: str = ""                              # two letters, or "GB-SCT", "EU"
    name: str = ""
    score: float = 0.0
    like: tuple[str, ...] = ()                  # names of those it may be, the likeliest first, when it cannot be told

    @property
    def sure(self) -> bool:
        return bool(self.code)

    @property
    def country(self) -> str:
        """Two letters, of the country it is in."""
        return self.code[:2] if self.code and self.code != "EU" else ""

    @property
    def said(self) -> str:
        return f"flag of {_the(self.name)}" if self.code else f"a flag, {' or '.join(self.like)}" if self.like else "a flag"


def _the(name: str) -> str:
    """As it stands in a sentence: the Netherlands, the United Kingdom, France."""
    if name.startswith("The "):
        return f"the {name[4:]}"
    return f"the {name}" if re.match(r"(?:United|European|Dominican Rep|Central African|Democratic|Republic|Czech Rep)", name) or name.split()[0] in ("Netherlands", "Philippines", "Bahamas", "Maldives", "Gambia", "Comoros", "Seychelles") or name.endswith("Islands") else name


# -- the drawings
@lru_cache(maxsize=1)
def drawn() -> dict[str, np.ndarray]:
    """Each flag by its code: a small chart with the number of a colour in ``COLOURS`` for each point."""
    from importlib import resources
    with resources.files("aurelia.data").joinpath("flags.npz").open("rb") as file:
        held = np.load(file)
        return dict(zip((str(code) for code in held["codes"]), held["charts"]))


@lru_cache(maxsize=1)
def _said() -> tuple[list[str], np.ndarray, int]:
    """How each flag reads to the recogniser of ``eyes`` by its name, and after those what hangs about and is none."""
    from importlib import resources
    with resources.files("aurelia.data").joinpath("flags.npz").open("rb") as file:
        held = np.load(file)
        table = held["table"].astype(np.float32)
        return [str(code) for code in held["codes"]], table / np.linalg.norm(table, axis=1, keepdims=True), len(held["codes"])


def name_of(code: str) -> str:
    return _MORE.get(code) or country_name(code)


@lru_cache(maxsize=1)
def _drawings() -> tuple[list[str], np.ndarray, np.ndarray, np.ndarray]:
    """Each flag as it is flown and as it is seen from behind: whose it is, how much of each colour is in each field of the grid, and what each field
    counts for. A small sign counts for more than its size, or Morocco and a red cloth would be the same. The last are cloths of one
    colour, "": what fits one of those as well is no flag."""
    codes, grids, charts = [], [], []
    step_x, step_y = FINE[0] // WIDE, FINE[1] // TALL
    for code, chart in [*drawn().items(), *(("", np.full(FINE[::-1], n, np.uint8)) for n in range(len(COLOURS)))]:
        each = np.stack([(chart == n) for n in range(len(COLOURS))]).astype(np.float32)
        grid = each.reshape(len(COLOURS), TALL, step_y, WIDE, step_x).mean((2, 4))
        turned = grid[:, :, ::-1]
        codes.append(code)
        grids.append(grid)
        charts.append(chart)
        if np.abs(grid - turned).mean() > 0.002:
            codes.append(code)
            grids.append(turned)
            charts.append(chart[:, ::-1])
    table = np.stack(grids)
    weights = table / np.sqrt(np.maximum(table.mean((2, 3)), 0.004))[:, :, None, None]
    return codes, table, weights / weights.sum((1, 2, 3), keepdims=True), np.stack(charts)


# -- the colours
@lru_cache(maxsize=1)
def _light() -> np.ndarray:
    """For each shade a camera may give (red, green and blue in steps) how well it goes with each colour of a flag, from 0 to 1. Worked out by
    putting the inks in many lights: bright, in the shade, in haze, in a cold or a warm one, and through a camera that overdoes its colours."""
    chance = np.random.default_rng(5)
    many, out = 24000, []
    for ink in COLOURS:
        rgb = np.array(_INKS[ink], np.float32)[chance.integers(0, 2, many)] / 255
        bright = np.exp(chance.normal(-0.22, 0.38, (many, 1)))
        tint = np.exp(chance.normal(0, 0.1, (many, 3)))
        grey = rgb.mean(1, keepdims=True)
        rgb = grey + (rgb - grey) * chance.uniform(0.6, 1.25, (many, 1))
        haze = chance.uniform(0, 0.28, (many, 1)) * chance.uniform(0, 1, (many, 1))
        seen = np.clip((rgb * bright * tint) * (1 - haze) + haze * np.array([0.75, 0.8, 0.88]) + chance.normal(0, 0.025, (many, 3)), 0, 0.999)
        cells = np.zeros((STEPS,) * 3, np.float32)
        np.add.at(cells, tuple((seen * STEPS).astype(int).T), 1)
        for axis in range(3):
            cells = np.apply_along_axis(lambda line: np.convolve(line, (0.25, 0.5, 0.25), "same"), axis, cells)
        out.append(cells / many)
    held = np.stack(out, -1)
    held = (held + 2e-6) / (held.max(-1, keepdims=True) + 2e-5)
    out = held.copy()
    for ink, others in _LIKE.items():
        for other in others:
            out[..., COLOURS.index(ink)] = np.maximum(out[..., COLOURS.index(ink)], KIN * held[..., COLOURS.index(other)])
    return out


def _maps(picture: np.ndarray) -> np.ndarray:
    """How well each point goes with each colour: colours, height, width."""
    steps = (np.asarray(picture[..., :3]) >> 4).astype(int)
    return _light()[steps[..., 2], steps[..., 1], steps[..., 0]].transpose(2, 0, 1)


# -- laying the drawings on
#: A way of hanging within the box found for it: left, top, right, bottom, how far the free end hangs down, and its fold: how deep, how many to the width, and where they begin.
@lru_cache(maxsize=1)
def _views() -> np.ndarray:
    sides = ((0.0, 1.0), (0.0, 0.88), (0.12, 1.0), (0.06, 0.94), (0.12, 0.88))
    hang = [(lean, 0.0, 1.0, 0.0) for lean in (-0.3, -0.15, 0.0, 0.15, 0.3)] + [(0.0, 0.07, many, start) for many in (1.0, 1.7) for start in (0.0, 1.57, 3.14, 4.71)]
    return np.array([(x0, y0, x1, y1, *more) for x0, x1 in sides for y0, y1 in sides for more in hang], np.float32)


def _points(views: np.ndarray, wide: int, tall: int) -> tuple[np.ndarray, np.ndarray]:
    """Where the fields of a grid lie in the box, for each way of hanging."""
    u, v = np.meshgrid((np.arange(wide, dtype=np.float32) + 0.5) / wide, (np.arange(tall, dtype=np.float32) + 0.5) / tall)
    x0, y0, x1, y1, lean, deep, many, start = (views[:, n, None, None] for n in range(8))
    # One that leans or folds needs room above and below: its bands are that much narrower than the box.
    high = (y1 - y0) * (1 - 0.6 * abs(lean) - 1.2 * abs(deep))
    return x0 + (x1 - x0) * u, y0 + (y1 - y0 - high) / 2 + high * v + (y1 - y0) * (0.8 * lean * (u - 0.5) + deep * np.sin(2 * np.pi * many * u + start))


def _size(views: np.ndarray) -> np.ndarray:
    return np.clip(views[:, 2] - views[:, 0], 0, 1) * np.clip(views[:, 3] - views[:, 1], 0, 1)


#: The box of the finder is loose or tight by about so much; the rest of a flag is not to be passed over in silence.
_ENDS = np.array([(-0.06, -0.06, 0.84, 0.84, -0.4, -0.12, 0.7, -9.0), (0.16, 0.16, 1.06, 1.06, 0.4, 0.12, 2.6, 9.0)], np.float32)


@lru_cache(maxsize=1)
def _nudges() -> np.ndarray:
    """Small changes to a way of hanging, in rounds that grow finer."""
    chance = np.random.default_rng(11)
    each = np.array([0.06, 0.06, 0.06, 0.06, 0.12, 0.04, 0.35, 1.0], np.float32)
    return np.stack([np.vstack([np.zeros(8), chance.normal(0, 1, (NUDGES - 1, 8))]) * each * finer for finer in (1.0, 0.6, 0.35, 0.2)]).astype(np.float32)


@lru_cache(maxsize=1)
def _quick() -> tuple[np.ndarray, np.ndarray]:
    xs, ys = _points(_views(), WIDE, TALL)
    return np.clip((ys * 48).astype(int), 0, 47) * 72 + np.clip((xs * 72).astype(int), 0, 71), _size(_views())


def _laid(chart: np.ndarray, maps: np.ndarray, view: np.ndarray, weight: np.ndarray) -> tuple[np.ndarray, float]:
    """The drawing laid on more exactly: how it hangs, and how well it fits."""
    wide, tall = FINE
    which = np.arange(tall * wide), chart.reshape(-1).astype(int)
    best = -1.0
    for nudge in _nudges():
        views = np.clip(view + nudge, _ENDS[0], _ENDS[1])
        xs, ys = _points(views, wide, tall)
        at = np.clip((ys * 64).astype(int), 0, 63) * 96 + np.clip((xs * 96).astype(int), 0, 95)
        fits = maps[which[1][None], at.reshape(len(views), -1)] @ weight - SMALLER * (1 - _size(views))
        n = int(fits.argmax())
        view, best = views[n], float(fits[n])
    return view, best


def match(piece: np.ndarray, also: Iterable[str] = ()) -> list[tuple[str, float, float]]:
    """Which flags this piece of a picture may be, the likeliest first: code, how well it fits, and by how much it beats each other one at
    the least, in the fields where the two differ. A cloth of one colour has the code "". ``also``: codes that are to be held against it in any case."""
    import cv2
    codes, table, weights, charts = _drawings()
    small = cv2.resize(piece[..., :3], (72, 48), interpolation=cv2.INTER_AREA if piece.shape[0] > 48 else cv2.INTER_LINEAR)
    maps = np.stack([cv2.blur(one, (3, 3)) for one in _maps(small)])
    at, size = _quick()
    views = maps.reshape(len(COLOURS), -1)[:, at].transpose(1, 0, 2, 3)         # ways, colours, grid
    fits = weights.reshape(len(weights), -1) @ views.reshape(len(views), -1).T - SMALLER * (1 - size)[None, :]
    chosen: list[int] = []
    for n in np.argsort(-fits.max(1)):
        if all(codes[n] != codes[m] or not codes[n] for m in chosen):
            chosen.append(int(n))
        if len(chosen) == RIVALS:
            break
    for code in also:
        if all(codes[n] != code for n in chosen):
            chosen.append(max((n for n, one in enumerate(codes) if one == code), key=lambda n: fits[n].max()))
    fine = _maps(cv2.resize(piece[..., :3], (96, 64), interpolation=cv2.INTER_AREA if piece.shape[0] > 64 else cv2.INTER_LINEAR)).reshape(len(COLOURS), -1)
    fit: dict[int, float] = {}
    spread: dict[int, float] = {}
    seen: dict[int, np.ndarray] = {}            # for each of them the picture as it lies under that drawing: colours, fields
    for n in chosen:
        each = np.bincount(charts[n].reshape(-1), minlength=len(COLOURS)) / charts[n].size
        weight = 1 / np.sqrt(np.maximum(each, 0.004))[charts[n].reshape(-1)]
        view, fit[n] = _laid(charts[n], fine, _views()[fits[n].argmax()], (weight / weight.sum()).astype(np.float32))
        spread[n] = float(_size(view[None])[0])
        xs, ys = _points(view[None], *FINE)
        seen[n] = fine[:, (np.clip((ys * 64).astype(int), 0, 63) * 96 + np.clip((xs * 96).astype(int), 0, 95)).reshape(-1)]
    fields = np.arange(FINE[0] * FINE[1])

    def beats(a: int, b: int) -> float:
        """Only where the drawings differ: Mexico's is Italy's but for the eagle. It is asked where the one says it lies, and where the
        other does, unless that one passes over more of the box: a red cloth is in every corner of China's."""
        one, other = charts[a].reshape(-1).astype(int), charts[b].reshape(-1).astype(int)
        apart = one != other
        if apart.sum() < 12:
            return 0.0
        where = fields[apart]
        mine, theirs = ((seen[n][one[apart], where] - seen[n][other[apart], where]).mean() for n in (a, b))
        much = 1.0 if apart.mean() > SIGN or not codes[b] else FAINT
        return much * float(mine if spread[a] > spread[b] + 0.04 else (mine + theirs) / 2) + 2.5 * max(0.0, fit[a] - fit[b])
    top = max(fit.values())
    close = [n for n in chosen if fit[n] > top - CLOSE or codes[n] in also]
    worst = {n: min((beats(n, m) for m in close if m != n), default=1.0) for n in close}
    return [(codes[n], fit[n], worst[n]) for n in sorted(close, key=lambda n: -min(worst[n], APART) - 2 * fit[n])]


def _settle(found: list[tuple[str, float, float]], country: str = "", sure: float = 1.0) -> tuple[str, float, tuple[str, ...]]:
    """By its colours alone: the one it is, or "" and those it may be."""
    code, fit, ahead = found[0]
    asked = WELL + 0.1 * (1 - min(1.0, sure))             # the less the finder was sure that it is a flag, the better it has to look like one
    if not code or fit < asked:
        return "", fit, ()
    if ahead >= APART or fit >= 0.85 and ahead >= 0.6 * APART:
        return code, fit, ()
    near = [one for one, its, behind in found if one and its >= WELL and behind > -APART]
    return _here(near, country), fit, tuple(name_of(one) for one in near) if len(near) <= 3 else ()


def _here(near: list[str], country: str) -> str:
    """Romania's and Chad's are the same cloth. In a street of Bucharest it is Romania's."""
    return country.upper() if country and country.upper() in near else ""


def name(piece: np.ndarray, eyes: Any = None, country: str = "", sure: float = 1.0) -> tuple[str, float, tuple[str, ...]]:
    """Whose flag this piece of a picture shows: its code, or "" and the names of those it may be. ``eyes``: the recogniser (``numbers``). It knows
    flags from photographs, whatever their folds, but mixes up those with the same bands; laying the drawings on tells those apart. What only one of the two says has to be much clearer."""
    if eyes is None:
        return _settle(match(piece), country, sure)
    codes, table, many = _said()
    reads = table @ np.asarray(eyes.numbers(piece), np.float32)
    if sure < FLAG and reads[:many].max() < NOTHING:
        return "", 0.0, ()                      # neither the finder nor this one sees a flag: no need to lay any on
    first = np.argsort(-reads[:many])[:5]
    found = match(piece, [codes[n] for n in first])
    return _agree(found, dict(zip(codes, map(float, reads))), float(reads[many:].max()), country, sure, piece.shape[0])


def _agree(found: list[tuple[str, float, float]], reads: dict[str, float], none: float, country: str = "", sure: float = 1.0, tall: int = 99) -> tuple[str, float, tuple[str, ...]]:
    """What both say together. The bounds are from some hundred flags that were drawn, folded, shaded and made small."""
    (best, top), (other, second) = sorted(reads.items(), key=lambda one: -one[1])[:2]
    laid = {code: (fit, ahead) for code, fit, ahead in found}
    fit, ahead = laid.get(best, (0.0, -1.0))
    lead, clear = top - second, top >= READS and top > none
    if clear and lead >= 0.03 and fit >= 0.3 and (ahead > -0.25 or fit < 0.6):
        return best, fit, ()
    if clear and fit >= 0.6 and ahead > -0.1 and lead >= (0.025 if laid.get(other, (0.0, 0.0))[0] > fit - 0.15 else 0.012):
        return best, fit, ()
    code, fit, ahead = found[0]
    if code and fit >= WELL - 0.06 and top - reads[code] < (0.02 if clear else 0.03) and (top > NOTHING or sure >= FLAG):
        # The rest that is nearly as good by both.
        near = [one for one, its, behind in found if one and its >= fit - 0.12 and behind > -2 * APART and reads[one] > reads[code] - 0.02]
        if ahead >= (0.06 if tall >= SMALL else APART) and (len(near) < 2 or reads[code] > max(reads[one] for one in near if one != code) + 0.006 or ahead >= 2 * APART and tall >= SMALL):
            return code, fit, ()
        if ahead > -0.06:
            return _here(near, country), fit, tuple(name_of(one) for one in near) if 1 < len(near) <= 3 else ()
    return "", fit, ()


def find(picture: np.ndarray, boxes: Iterable[Any], country: str = "", eyes: Any = None) -> list[Flag]:
    """The flags at ``boxes``: what the finder took for flags, as ``Seen`` or as (left, top, width, height[, how sure]). ``country``: two letters, of the
    place in the picture when it is known; it decides only between flags that look the same. What is no flag by its looks is left out, unless the finder was sure."""
    out: list[Flag] = []
    height, width = picture.shape[:2]
    rows = []
    for one in boxes:
        if hasattr(one, "box"):
            if getattr(one, "name", "Flag").lower() != "flag":
                continue
            rows.append((*one.box, float(getattr(one, "score", 1.0))))
        else:
            rows.append((*one[:4], float(one[4]) if len(one) > 4 else 1.0))
    looked = 0
    for x, y, w, h, sure in sorted(rows, key=lambda row: -row[4]):
        x, y, right, bottom = max(0, round(x)), max(0, round(y)), min(width, round(x + w)), min(height, round(y + h))
        box = (x, y, right - x, bottom - y)
        if box[2] < 5 or box[3] < 5 or sure < GUESS or any(_within(box, other.box) > 0.5 for other in out):
            continue
        looked += 1
        if looked > MOST:
            break
        code, score, like = ("", 0.0, ()) if box[2] < LEAST[0] or box[3] < LEAST[1] else name(picture[y:bottom, x:right], eyes, country, sure)
        if code or sure >= FLAG:
            out.append(Flag(box, code, name_of(code) if code else "", score, like))
    return out


def _within(a: Box, b: Box) -> float:
    wide, tall = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]), min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(0, wide) * max(0, tall) / max(1, min(a[2] * a[3], b[2] * b[3]))


def look(nets: Any, picture: np.ndarray, near: Iterable[Box] = (), country: str = "", eyes: Any = None, soon: bool = True) -> list[Flag]:
    """Flags in a whole picture, and from closer by on what is at ``near``: a ship, a locomotive, a building. The finder sees a picture
    small, and a flag on the front of a train is part of the train to it until that is looked at by itself. One run of the finder for each."""
    from .nets import Seen
    height, width = picture.shape[:2]
    found = list(nets.things(picture, GUESS, soon=soon))
    for x, y, w, h in near:
        x, y, right, bottom = max(0, round(x)), max(0, round(y)), min(width, round(x + w)), min(height, round(y + h))
        if right - x > 40 and bottom - y > 40:
            found += [Seen(one.name, one.score, (one.box[0] + x, one.box[1] + y, *one.box[2:])) for one in nets.things(picture[y:bottom, x:right], GUESS, soon=soon)]
    return find(picture, [one for one in found if one.name == "Flag"], country, eyes)


__all__ = ["Flag", "drawn", "find", "look", "match", "name", "name_of"]
