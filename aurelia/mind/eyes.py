"""Knowing what is in a picture: a moon, a golden retriever, a Ferrari F40, a stag beetle.

SigLIP 2 (Apache-2.0) turns a picture into 768 numbers, and a name into 768 numbers that lie close by
when the name fits. The names of 2,300 things come with Aurelia, so only the picture side runs, on the
processor, in a third of a second. More names are added on this computer:

- **packs**: every kind of beetle, helicopter or whatever a picture called for, made from a list of names;
- **own things**: "this is my dog Rex" keeps the picture's numbers under that name, not the picture.

It says what a thing looks like. Two species or two model years can look alike, so what it is less sure
of is said that way, and people are never named.
"""

from __future__ import annotations

import json
import logging
import math
import re
import threading
import time
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Callable, Iterable, Optional

import numpy as np

from .. import quiet
from ..spatial.paths import store_dir
from . import fetch

SOURCE = "https://huggingface.co/onnx-community/siglip2-base-patch16-224-ONNX/resolve/dedd1e350003/"
log = logging.getLogger("aurelia.mind")
SLOW_MS = 300.0
PICTURE = {"seeing.onnx": ("onnx/vision_model_fp16.onnx", 186039516, "a1959f7bd3993a607e48839f6d01e25b876fe76afda301b028b78eef68aabd95")}
#: The same model with numbers of 32 bits. Many processors work faster in those: on the Linux test computer a look
#: took 245 ms where the other took 405 ms on two cores. On the Windows test computer the two took the same (235 and
#: 205 ms), so she fetches this one only where her looks are slow. The file is twice the size; read without a second,
#: packed copy of its numbers it holds about 390 MB while in use, where the smaller one holds 485 MB. The two agree to 0.9999.
QUICK = {"seeing32.onnx": ("onnx/vision_model.onnx", 371807752, "c0573e3f4140c3a7c4e9cc5912bd6b26a033b46a6a8e8af26cbea262b163bcad")}
#: The full-precision one: with the shrunken one, 65 of 100 photos got the right name first, with this one 76.
WORDS = {"naming.onnx": ("onnx/text_model_fp16.onnx", 564862230, "711da56ada0a4aa11c7dd3320df741081a3cae4f0ae1b5e5c6d5b294738d0eb0"),
         "tokenizer.json": ("tokenizer.json", 34363039, "cb9140fae3ac5122c972d37adf83e1248471a38147ad76f8215c8872c6fd8322")}
SIDE, SURE, LIKELY, EXACT = 224, 0.12, 0.098, 0.14     # of 665 photos: sure is right 8 to 9 times in 10
PEOPLE = {"person", "man", "woman", "child", "baby", "crowd", "face", "hand", "eye", "boy", "girl", "human face"}
#: Names that say what a picture is made of and not what is in it.
PLAIN = {"plain colour", "gradient", "abstract pattern", "circle", "triangle", "square", "star shape", "web page", "text document", "screen", "web site", "table of numbers"}


#: What a picture of a screen looks like. That it is one, anybody sees.
OF_SCREENS = {"web page", "website", "web site", "web browser logo", "computer terminal window", "screenshot", "computer screenshot", "app icon", "text message", "spreadsheet", "presentation slide"}

#: Several names for one thing, and names that only say its kind: neither makes the other doubtful.
SAME = {"Monarch": "monarch butterfly", "full moon": "Moon", "killer whale": "orca", "small white": "cabbage white butterfly", "laptop computer": "laptop", "notebook computer": "laptop",
        "cougar": "puma", "mountain lion": "puma", "aeroplane": "airplane", "gramophone": "phonograph", "stopwatch": "stop watch"}
KINDS_ONLY = {"web browser logo", "company logo", "app icon", "animal", "car", "dog", "cat", "bird", "insect", "vehicle", "food", "plant", "flower", "tree", "building", "mammal", "dessert", "toy", "tool", "furniture"}


#: Names in the lists that are names: they keep their capital.
PROPER = {"Christmas", "Easter", "French", "German", "Belgian", "Persian", "Siamese", "Jacuzzi", "Frisbee", "Segway", "Moon", "Sun", "Earth"}
#: A place that has a name of its own is easily said and easily wrong: it is the one in the picture only when it leads this far.
LANDMARK_LEAD, LANDMARK_LEAST = 0.02, 0.125


def _landmark(guess: "Guess") -> bool:
    """The Moscow Kremlin, and not "harbor": a place with a name of its own."""
    return guess.sort == "place" and any(word[:1].isupper() for word in guess.name.split())


#: What the sky does over a place: it is said of the picture, and is not what the picture is of, unless nothing else is in it.
WEATHER = {"thunderstorm", "lightning", "storm clouds", "clouds", "cloud", "fog", "mist", "rain", "snow", "sunset", "sunrise", "rainbow", "overcast sky", "blue sky", "night sky", "tornado"}


def _weather_behind(kept: dict) -> dict:
    """A storm over a cathedral is a cathedral under a storm: weather names a picture only where it stands clear of what is under it."""
    ranked = list(kept.items())
    under = next((guess for _, guess in ranked[:6] if guess.name.lower() not in WEATHER and guess.sort != "sky"), None)
    if len(ranked) < 2 or under is None:
        return kept
    # Weather that does not stand clear of the thing goes behind everything else: it is neither the name nor the "or".
    behind = [key for key, guess in ranked if guess.name.lower() in WEATHER and guess.score - under.score < 0.02]
    return {**{key: guess for key, guess in ranked if key not in behind}, **{key: kept[key] for key in behind}} if behind else kept


def _no_thin_landmarks(kept: dict) -> dict:
    """A square with a cathedral is not the Kremlin because it looks a little more like it than like St. Peter's: a named place
    that does not stand clear of everything else is left out, and what is left says what kind of place it is."""
    out, ranked = dict(kept), list(kept.items())
    for n, (key, guess) in enumerate(ranked[:4]):
        if not _landmark(guess):
            break                               # a plain thing leads: named places further down do no harm
        after = next((g.score for _, g in ranked[n + 1:]), 0.0)
        if guess.score < LANDMARK_LEAST or guess.score - after < LANDMARK_LEAD:
            del out[key]
        else:
            break
    return out


#: One of these by itself is all there is: a piece of its fur or its wing looks like many other things.
ALONE = {"animal", "dog", "cat", "bird", "bug", "plant", "sky", "screen", "food"}
#: What belongs to a thing is looked for by name.
BELONGS = ((re.compile(r"bicycle|bike|cyclist|helmet|motorcycle|scooter", re.I), ("Bicycle helmet", "crash helmet", "Bicycle wheel", "sunglasses", "goggles", "Glove", "backpack", "disc brake", "running shoe", "water bottle")),
           (re.compile(r"ski|snowboard|climb", re.I), ("ski", "snowboard", "ski mask", "goggles", "backpack", "Glove", "crash helmet")))
FLIES = re.compile(r"aircraft|airplane|plane\b|airliner|jet\b|helicopter|Boeing|Airbus|Cessna|Embraer|Gulfstream|Learjet|biplane|glider|bomber|Concorde", re.I)
CAR_PARTS = ("car wheel", "grille", "Vehicle registration plate", "convertible", "spoiler")


def folder() -> Path:
    return store_dir() / "eyes"


def ready() -> bool:
    return fetch.here(folder(), PICTURE) or fetch.here(folder(), QUICK)


def fetch_eyes(told: Callable[[int], None] = lambda percent: None) -> None:
    fetch.fetch(folder(), PICTURE, SOURCE, told)


#: "A dog or an aircraft" helps nobody.
ALIVE = {"animal", "dog", "cat", "bug", "bird", "plant", "butterfly"}


@dataclass(frozen=True)
class Guess:
    name: str
    sort: str                       # car, dog, bug, animal, sky, place, vehicle, food, plant, thing, screen, own, or a pack's name
    score: float


@dataclass(frozen=True)
class Sight:
    """What a picture seems to show, the likeliest first."""

    guesses: tuple[Guess, ...] = ()
    numbers: Optional[np.ndarray] = field(default=None, compare=False)
    ms: float = 0.0

    @property
    def best(self) -> Optional[Guess]:
        return self.guesses[0] if self.guesses else None

    @property
    def sure(self) -> str:
        """``sure``, ``likely`` or ``no``. Close seconds of another name make it less sure."""
        if not self.guesses or self.guesses[0].score < LIKELY:
            return "no"
        other = next((g for g in self.guesses[1:] if g.name.lower() not in KINDS_ONLY), None)
        lead = self.guesses[0].score - (other.score if other else 0)
        # An exact model is easily said and easily wrong: an old flying wing is not a Boeing 747.
        enough = EXACT if self.guesses[0].sort in ("car", "vehicle") and re.search(r"\d", self.guesses[0].name) else SURE
        return "sure" if self.guesses[0].score >= enough and lead >= 0.006 else "likely"

    @property
    def chance(self) -> int:
        """How likely the first name is right, in percent. Fitted on 665 photos with known answers: of the names she gave
        90 to 95 percent, 93 in 100 were right, of those with 50 to 65 percent 63 (665 photos, five-fold)."""
        if not self.guesses:
            return 0
        best = self.guesses[0]
        other = next((g for g in self.guesses[1:] if g.name.lower() not in KINDS_ONLY), None)
        lead = min(0.03, max(0.0, best.score - (other.score if other else 0)))
        score = best.score - (EXACT - SURE if best.sort in ("car", "vehicle") and re.search(r"\d", best.name) else 0)       # an exact model needs more
        return round(100 * min(0.98, 1 / (1 + math.exp(0.101 - 0.636 * 50 * (score - 0.12) - 0.555 * 100 * lead))))

    def words(self) -> str:
        if self.sure == "no":
            return "something I cannot name"
        first = self.guesses[0].name
        spelt = lambda name: {re.sub(r"our$", "or", re.sub(r"re$", "er", word)) for word in name.lower().split()}     # harbour is harbor, and centre is center
        words, alive, drives = spelt(first), self.guesses[0].sort in ALIVE, self.guesses[0].sort in ("car", "vehicle")       # nothing is "a tram or billboard"
        close = [g.name for g in self.guesses[1:3] if g.name.lower() not in KINDS_ONLY and self.guesses[0].score - g.score < 0.006 and alive == (g.sort in ALIVE) and drives == (g.sort in ("car", "vehicle"))
                 and not words <= spelt(g.name) and not words >= spelt(g.name)]     # "Bicycle helmet or helmet" are one
        return first if self.sure == "sure" or not close else f"{first} or {close[0].lower() if close[0][1:].islower() and ' ' not in close[0] else close[0]}"   # "minivan or billboard": a list wrote it with a capital


#: What may be the name of something that is known to be this already: a mirror seen on a car is not the car.
_FITS = {"car": r"car|taxi|SUV|limousine|van|pickup|convertible|ambulance", "truck": r"truck|pickup|van|engine|bulldozer|excavator|crane|tank", "bus": r"bus\b|camper|recreational",
         "motorcycle": r"motorcycle|scooter|Vespa|Harley", "bicycle": r"bicycle|bike", "train": r"train|locomotive|tram|TGV|Shinkansen|monorail", "boat": r"boat|ship|ferry|canoe|kayak|yacht|gondola|submarine",
         "airplane": r"Airbus|Boeing|Concorde|Raptor|Lightning|SR-71|B-2|Spitfire|air|plane|jet|glider|helicopter|bomber"}
_ALIVE = {"dog": {"dog"}, "cat": {"cat"}, **dict.fromkeys(("bird", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe"), {"animal"})}
#: The shape of a car, and not which one it is.
BODIES = {"sedan", "hatchback", "suv", "minivan", "station wagon", "convertible", "sports car", "coupe", "coupé", "passenger car", "van", "pickup truck", "race car", "limousine"}


KNOWN_KINDS = frozenset((*_FITS, *_ALIVE))
LONG = ("truck", "bus", "train")
NO_CARS = {"cable car", "go-kart", "golf cart", "bumper car", "tank car", "freight car", "streetcar"}       # cars by name only


def fitting(seen: Sight, known: str) -> Sight:
    """The guesses that can be true of something already known to be a car, a dog, a bus."""
    known = known.lower()
    if known in _FITS:
        # A finder of things takes a tram for a truck or a bus as often as for a train: what is long and on a road may be any of the three.
        wide = "|".join(_FITS[k] for k in LONG) if known in LONG else _FITS[known]
        fits = lambda g: g.sort == "own" or known == "car" and g.sort == "car" or g.sort == "vehicle" and re.search(wide, g.name) is not None and not (known == "car" and g.name.lower() in NO_CARS)
    elif known in _ALIVE:
        fits = lambda g: g.sort == "own" or g.sort in _ALIVE[known]
    else:
        fits = lambda g: g.sort not in ("screen", "scene", "place", "sky") and g.name.lower() not in PLAIN
    return Sight(tuple(g for g in seen.guesses if fits(g)), seen.numbers, seen.ms)


#: What a finder of things takes scenery for: a wall of rocks is a boat to it, an awning a truck, a flight of stairs a bench. What a second
#: look must call it, or something of its kind, before the word is said. Measured on 200 cut-outs from street videos.
_LONG = r"truck|pickup|\bvan\b|minivan|fire engine|bulldozer|excavator|crane|bus\b|camper|recreational|train\b|locomotive|tram|streetcar|cable car|TGV|Shinkansen|monorail|ambulance|tractor|jeep"
_ALSO = {**dict.fromkeys(LONG, _LONG), "boat": r"boat\b|ship\b|ferry|canoe|kayak|yacht|gondola|submarine|barge|catamaran|sail|schooner|liner\b|trimaran|yawl",
         "airplane": _FITS["airplane"], "bicycle": r"bicycle\b|bike|cycl", "bench": r"\bbench", "couch": r"couch|sofa|loveseat", "bed": r"\bbed\b|bunk|crib|cradle|daybed",
         "kite": r"\bkite", "skateboard": r"skateboard\b", "surfboard": r"surf", "snowboard": r"snowboard", "skis": r"\bski", "toilet": r"toilet", "horse": r"horse|pony|foal|stallion"}
DOUBTED = frozenset((*_ALSO, *_ALIVE))
#: So much less likely than the first name may its own be. A house, a quay or a café named before it is what it is.
CLOSE, CLOSER, ENOUGH = 0.012, 0.003, 0.095


def holds(seen: Sight, known: str) -> bool:
    """Whether a second look agrees that this is a boat, a truck, a bench. ``seen`` with many guesses, as its own may be far down."""
    known = known.lower()
    if known not in DOUBTED or not seen.best:
        return known not in DOUBTED
    called = re.compile(_ALSO[known], re.I) if known in _ALSO else None
    own = next((g for g in seen.guesses if (called.search(g.name) if called else g.sort in _ALIVE[known]) or g.sort == "own" or known == "truck" and g.sort == "car"), None)
    if own is not None and known == "boat" and any(re.search(r"\bdock\b|\bpier\b|breakwater|harbou?r", g.name) and own.score - g.score <= CLOSER for g in seen.guesses):
        return False                            # houses along the water: a ship and the quay are as likely
    return own is not None and own.score >= ENOUGH and seen.best.score - own.score <= (CLOSER if known in LONG or known == "boat" else CLOSE)


def crop(picture: np.ndarray, box: tuple[float, float, float, float], room: float = 0.08) -> np.ndarray:
    """The thing with a little of what is around it, as near to a square as the picture allows."""
    x, y, w, h = box
    side = max(w, h) * (1 + 2 * room)
    cx, cy = x + w / 2, y + h / 2
    left, top = max(0, round(cx - side / 2)), max(0, round(cy - side / 2))
    right, bottom = min(picture.shape[1], round(cx + side / 2)), min(picture.shape[0], round(cy + side / 2))
    return picture[top:bottom, left:right]


class Eyes:
    """Safe to use from any thread. The model is read when the first picture comes, and let go when none has come for a while."""

    REST_S = 90.0                               # it is read again in half a second, while the pointer comes to rest
    SAME_PICTURE = 0.9                          # so much alike are two looks at one picture

    def __init__(self, threads: int = 2, where: Optional[Path] = None) -> None:
        self.threads, self._where = threads, where
        self._lock = threading.Lock()
        self._net = self._words = None
        self._net_of = ""                           # which file the model was read from
        self.looks = 0                              # pictures looked at since she started
        self._took: list[float] = []                # how long the last looks took, in ms, with the form in use
        self._used = 0.0
        self._names: list[tuple[str, str]] = []
        self._table: Optional[np.ndarray] = None
        self._traits: list[tuple[str, ...]] = []
        self._looks: Optional[np.ndarray] = None
        self.packs: dict[str, tuple[list[str], np.ndarray]] = {}
        self.own: dict[str, list[list[float]]] = {}
        self.nots: list[tuple[str, np.ndarray]] = []        # what she was told a picture does not show
        self._aspects: Optional[tuple] = None

    @property
    def folder(self) -> Path:
        return self._where or folder()

    # -- what is known
    def _load(self) -> None:
        if self._table is not None:
            return
        with resources.files("aurelia.data").joinpath("things.npz").open("rb") as file:
            held = np.load(file)
            self._names = [tuple(str(line).split("\t")) for line in held["names"]]
            table = held["table"].astype(np.float32)
            looks = held["looks"].astype(np.float32)
            self._traits = [tuple(str(line).split("\t")) for line in held["traits"]]
        self._looks = looks / np.linalg.norm(looks, axis=1, keepdims=True)
        self._table = table / np.linalg.norm(table, axis=1, keepdims=True)
        for path in sorted((self.folder / "packs").glob("*.npz")):
            try:
                held = np.load(path)
                rows = held["table"].astype(np.float32)
                self.packs[path.stem] = ([str(n) for n in held["names"]], rows / np.linalg.norm(rows, axis=1, keepdims=True))
            except (OSError, ValueError, KeyError):
                continue
        try:
            self.own = json.loads((self.folder / "own.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.own = {}
        try:
            self.nots = [(str(name), np.asarray(look, np.float32)) for name, look in json.loads((self.folder / "not.json").read_text(encoding="utf-8"))]
        except (OSError, ValueError, TypeError):
            self.nots = []

    def _session(self, name: str):
        import onnxruntime
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = self.threads
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")     # an idle core stays idle
        options.log_severity_level = 3
        if name in QUICK:           # measured: 620 MB held and 1.1 s to read without these, 400 MB and 0.5 s with; a look takes the same
            options.add_session_config_entry("session.disable_prepacking", "1")
            options.graph_optimization_level = onnxruntime.GraphOptimizationLevel.ORT_ENABLE_BASIC
        # The version that comes with the graphics card (1.24) fails over this one step on half-precision models, and reads them without it.
        return quiet.workers(lambda: onnxruntime.InferenceSession(str(self.folder / name), options, providers=["CPUExecutionProvider"], disabled_optimizers=["SimplifiedLayerNormFusion"]))

    def rest(self) -> None:
        """Gives the memory back after a while without pictures."""
        with self._lock:
            if self._net is None or time.monotonic() - self._used <= self.REST_S:
                return
            self._net = self._words = None
        import gc
        gc.collect()
        quiet.give_back()

    def _seeing(self) -> str:
        """The quicker form where it is there, and whole."""
        name, (_, size, _) = next(iter(QUICK.items()))
        try:
            return name if (self.folder / name).stat().st_size == size else "seeing.onnx"
        except OSError:
            return "seeing.onnx"

    @property
    def quick(self) -> bool:
        return self._seeing() != "seeing.onnx"

    @property
    def slow(self) -> bool:
        """Whether a look takes long on this computer: over 300 ms, as measured on the last few."""
        took = sorted(self._took)
        return len(took) >= 5 and took[len(took) // 2] > SLOW_MS

    def _ready_net(self) -> None:
        """With the lock held. The model, read anew when the quicker form has come since."""
        name = self._seeing()
        if self._net is None or name != self._net_of:
            if name != self._net_of:
                self._took = []
            self._net = None                    # the one before goes first: never two at a time
            self._net, self._net_of = self._session(name), name
            quiet.give_back()                   # what reading it took for a moment

    def warm(self) -> None:
        """Reads the model now, so that the first look need not wait for it. The pointer has come to a picture: it will be wanted."""
        if self._net is not None or not ready():
            return

        def work() -> None:
            try:
                self._load()
                with self._lock:
                    self._ready_net()
                    self._used = time.monotonic()
            except Exception as error:              # a broken file is found out, and said, when a picture is looked at
                log.debug("The model could not be read ahead of time: %s", error)
        quiet.start(threading.Thread(target=work, name="aurelia-eyes-warm", daemon=True))

    # -- looking
    def numbers(self, picture: np.ndarray) -> np.ndarray:
        """``picture`` has rows of blue, green, red, as the screen is captured."""
        import cv2
        small = cv2.resize(picture, (SIDE, SIDE), interpolation=cv2.INTER_AREA if min(picture.shape[:2]) > SIDE else cv2.INTER_CUBIC)
        given = (small[:, :, 2::-1].astype(np.float32) / 127.5 - 1).transpose(2, 0, 1)[None]
        with self._lock:
            self._ready_net()
            self._used = time.monotonic()
            self.looks += 1
            began = time.perf_counter()
            with quiet.counting():
                found = self._net.run(["pooler_output"], {"pixel_values": given})[0][0].astype(np.float32)
            self._took = [*self._took[-11:], (time.perf_counter() - began) * 1000]
        return found / np.linalg.norm(found)

    def see(self, picture: np.ndarray, most: int = 5) -> Sight:
        began = time.perf_counter()
        self._load()
        return self.judge(self.numbers(picture), most, began)

    def judge(self, found: np.ndarray, most: int = 5, began: Optional[float] = None) -> Sight:
        self._load()
        guesses = [Guess(name, sort, float(score)) for (name, sort), score in zip(self._names, self._table @ found)]
        for pack, (names, rows) in self.packs.items():
            guesses += [Guess(name, pack, float(score)) for name, score in zip(names, rows @ found)]
        for name, looks in self.own.items():        # two pictures of one thing are far closer than a picture and a word
            close = max(float(np.dot(np.asarray(look, np.float32), found)) for look in looks)
            if close > 0.86:
                guesses.append(Guess(name, "own", 0.12 + (close - 0.86)))
        guesses.sort(key=lambda g: -g.score)
        refused = {name.lower() for name, look in self.nots if float(look @ found) > self.SAME_PICTURE}
        kept: dict[str, Guess] = {}
        for guess in guesses[:60]:
            if refused and (guess.name.lower() in refused or SAME.get(guess.name, "").lower() in refused):
                continue
            if guess.name in SAME:
                guess = Guess(SAME[guess.name], guess.sort, guess.score)
            elif guess.sort == "thing" and guess.name[:1].isupper() and guess.name[1:].islower() and guess.name.split()[0] not in PROPER:
                guess = Guess(guess.name.lower(), guess.sort, guess.score)      # "Fox", "Street light": one list wrote every name with a capital
            kept.setdefault(re.sub(r"[^a-z0-9]", "", guess.name.lower()), guess)
        kept = _weather_behind(_no_thin_landmarks(kept))
        first = next(iter(kept.values()), None)
        if first and first.sort == "screen" and (alive := next((g for g in list(kept.values())[1:3] if g.sort not in ("screen", "scene") and g.score >= LIKELY + (0.0 if first.name == "barcode" else 0.02)), None)):
            key = re.sub(r"[^a-z0-9]", "", alive.name.lower())       # a Dalmatian has the stripes of a barcode, but no barcode looks like a Dalmatian
            kept = {key: alive, **kept}
        return Sight(tuple(kept.values())[:most], found, (time.perf_counter() - began) * 1000 if began else 0.0)

    def kind_called(self, word: str) -> Optional[tuple[str, str]]:
        """The animal, plant or vehicle a word names, with what sort of thing it is."""
        self._load()
        words = {word.lower().strip(" .,;:!?\"'“”()"), word.lower().strip(" .,;:!?\"'“”()").removesuffix("s")}
        return next(((name, sort) for name, sort in self._names if sort in ("animal", "bird", "bug", "dog", "cat", "vehicle") and name.lower() in words and name.lower() not in PLAIN | PEOPLE), None)

    def traits(self, sight: Sight) -> str:
        """Male, female, grown or young, where a picture can tell: "probably a grown male". Empty when it cannot."""
        if not sight.best or sight.numbers is None:
            return ""
        self._load()
        name, sort = sight.best.name.lower(), sight.best.sort
        groups = {sort} if sort in ("dog", "cat") else {t[0] for t in self._traits if re.search(rf"(^|\W){re.escape(t[0])}$", name)}
        groups = groups or {t[0] for t in self._traits if t[0] in ("bear", "monkey", "seal", "fox", "wolf") and t[0] in name}
        if not groups:
            return ""
        group = max(groups, key=len)
        scored = sorted(((float(self._looks[n] @ sight.numbers), t[1]) for n, t in enumerate(self._traits) if t[0] == group), reverse=True)
        lead = scored[0][0] - scored[1][0]
        if lead < 0.008:
            return ""
        said = {"male": "a grown male", "female": "a grown female", "young": "a young one", "grown": "a grown one"}[scored[0][1]]
        return f"{'most likely' if lead > 0.02 else 'perhaps'} {said}"

    def notice(self, numbers: np.ndarray, *aspects: str, least: float = 1.3) -> dict[str, str]:
        """What else can be told of a picture: where it was taken, the light, the weather, what grows there, what the animal
        is doing, what wheels the car has. ``least`` is how far it must stand out from what fits any photo."""
        if self._aspects is None:
            with resources.files("aurelia.data").joinpath("aspects.npz").open("rb") as file:
                held = np.load(file)
                table = held["table"].astype(np.float32)
                self._aspects = ([tuple(str(n).split("\t")) for n in held["names"]], table / np.linalg.norm(table, axis=1, keepdims=True), held["usual"], held["spread"])
        names, table, usual, spread = self._aspects
        stands = (table @ numbers - usual) / spread
        out = {}
        for aspect in aspects:
            ranked = sorted(((float(stands[n]), said) for n, (of, said) in enumerate(names) if of == aspect), reverse=True)
            if ranked and ranked[0][0] >= least and ranked[0][1] != "none":
                out[aspect] = ranked[0][1]
        return out

    def parts(self, picture: np.ndarray, whole: Sight, most: int = 6, still: Optional[Callable[[], bool]] = None,
              first: Optional[Callable[[list], None]] = None) -> list[tuple[Guess, tuple[int, int, int, int]]]:
        """The things in a picture of many things: the helmet, the glasses and the bicycle of a rider. Looks at
        overlapping pieces and keeps a name where one piece shows it far better than the whole does.

        A look at a piece costs a quarter of a second and there are some twenty pieces. So the large pieces come
        first and what they showed is handed to ``first`` at once; the small ones follow, the most promising first,
        for as long as ``still`` says that anybody is looking."""
        height, width = picture.shape[:2]
        if min(height, width) < 120 or whole.numbers is None:
            return []
        best = whole.best
        if best and (best.sort in ALONE or FLIES.search(best.name) or best.sort in self.packs or best.sort == "vehicle" and not re.search(r"bicycle|bike|motorcycle|scooter", best.name, re.I)):
            return []
        near = " ".join(g.name for g in whole.guesses[:4])
        belongs = CAR_PARTS if best and best.sort == "car" else next((names for rule, names in BELONGS if rule.search(near)), ())
        at = {name.lower(): n for n, (name, _) in enumerate(self._names)} if belongs else {}
        rows = {self._names[at[b.lower()]][0]: at[b.lower()] for b in belongs if b.lower() in at}
        found: dict[str, tuple[Guess, tuple[int, int, int, int], float]] = {}
        of_whole = {n: float(self._table[n] @ whole.numbers) for n in rows.values()}

        def look(x: int, y: int, side: int) -> float:
            """Looks at one square. Says how much more it shows of what is looked for than the whole picture does."""
            piece = picture[y:y + side, x:x + side]
            numbers = self.numbers(piece)
            if belongs:
                promise = -1.0
                for name, n in rows.items():
                    score = float(self._table[n] @ numbers)
                    promise = max(promise, score - of_whole[n])
                    if score >= 0.108 and score > found.get(name, (0, 0, 0.0))[2] and score > of_whole[n] - 0.004:
                        found[name] = (Guess(name, self._names[n][1], score), (x, y, piece.shape[1], piece.shape[0]), score)
                return promise
            sight = self.judge(numbers, 3)
            best = sight.best
            other = bool(best) and best.name.lower() not in PEOPLE | PLAIN and not (whole.best and best.name == whole.best.name)
            if other and best.score >= 0.13 and sight.sure == "sure" and (best.name not in found or best.score > found[best.name][0].score):
                found[best.name] = (best, (x, y, piece.shape[1], piece.shape[0]), best.score)
            return best.score if other else 0.0

        def kept() -> list[tuple[Guess, tuple[int, int, int, int]]]:
            # What was looked for comes in the order it was asked for: the helmet before the wheel.
            ranked = sorted(found.values(), key=lambda f: (list(rows).index(f[0].name) if belongs else 0, -f[2]))
            out: list[tuple[Guess, tuple[int, int, int, int]]] = []
            for guess, box, _ in ranked:        # one name for one place
                if all(abs(box[0] - b[0]) + abs(box[1] - b[1]) > 0.35 * min(box[2], b[2]) or box[2] != b[2] and guess.sort != g.sort for g, b in out):
                    out.append((guess, box))
            return out[:most]

        large, small = self._pieces(picture)
        seen = []
        for x, y, side in large:
            if still is not None and not still():
                return kept()
            seen.append((x, y, side, look(x, y, side)))
        if first is not None and small and found:
            first(kept())

        def promise(piece: tuple[int, int, int]) -> float:
            x, y, side = piece
            shared = [(max(0, min(x + side, a + s) - max(x, a)) * max(0, min(y + side, b + s) - max(y, b)), p) for a, b, s, p in seen]
            return max((p for area, p in shared if area >= 0.5 * side * side), default=max((p for _, p in shared), default=0.0))
        for x, y, side in sorted(small, key=promise, reverse=True):
            if still is not None and not still():
                break
            look(x, y, side)
        return kept()

    @staticmethod
    def _pieces(picture: np.ndarray) -> tuple[list[tuple[int, int, int]], list[tuple[int, int, int]]]:
        """Where to look for the parts: overlapping squares of half the picture's length, and of three tenths of it."""
        height, width = picture.shape[:2]
        out: list[list[tuple[int, int, int]]] = []
        for share in (0.5, 0.3):
            side = int(max(64, share * max(height, width)))
            across, down = [max(1, round((length - side) / (side * 0.5)) + 1) if length > side else 1 for length in (width, height)]
            here = []
            for row in range(min(down, 4)):
                for column in range(min(across, 4)):
                    x = round((width - side) * column / max(1, min(across, 4) - 1)) if width > side else 0
                    y = round((height - side) * row / max(1, min(down, 4) - 1)) if height > side else 0
                    if picture[y:y + side, x:x + side].std() >= 12:
                        here.append((x, y, side))
            out.append(here)
        return out[0], out[1]

    # -- learning
    def learn(self, name: str, found: np.ndarray) -> None:
        """This is what it is called from now on."""
        self._load()
        looks = self.own.setdefault(name[:60], [])
        looks.append([round(float(v), 4) for v in found])
        del looks[:-8]
        self._keep()

    def unlearn(self, name: str) -> bool:
        self._load()
        gone = next((known for known in self.own if known.lower() == name.lower()), None)
        if gone:
            del self.own[gone]
            self._keep()
        return bool(gone)

    def refuse(self, name: str, found: np.ndarray) -> None:
        """This is not what it is, whatever it looks like."""
        self._load()
        self.nots = [*self.nots, (name[:60], np.asarray(found, np.float32))][-300:]
        for own in [n for n in self.own if n.lower() == name.lower()]:        # it was taught, and taught wrongly
            self.own[own] = [look for look in self.own[own] if float(np.dot(np.asarray(look, np.float32), found)) <= self.SAME_PICTURE]
            if not self.own[own]:
                del self.own[own]
        self._keep()

    def allow(self, name: str, found: np.ndarray) -> None:
        """It was right after all."""
        self._load()
        self.nots = [(n, look) for n, look in self.nots if n.lower() != name.lower() or float(look @ found) <= self.SAME_PICTURE]
        self._keep()

    def _keep(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        part = self.folder / "own.part"
        part.write_text(json.dumps(self.own), encoding="utf-8")
        part.replace(self.folder / "own.json")
        part = self.folder / "not.part"
        part.write_text(json.dumps([[name, [round(float(v), 4) for v in look]] for name, look in self.nots]), encoding="utf-8")
        part.replace(self.folder / "not.json")

    def can_name(self) -> bool:
        return fetch.here(self.folder, WORDS)

    def fetch_naming(self, told: Callable[[int], None] = lambda percent: None) -> None:
        fetch.fetch(self.folder, WORDS, SOURCE, told)

    def add_pack(self, name: str, things: Iterable[str]) -> int:
        """A database of its own for one kind of thing, made from its names. Kept, and used from now on."""
        self._load()
        known = {re.sub(r"[^a-z0-9]", "", n.lower()) for n, _ in self._names}
        wanted = [t for t in dict.fromkeys(" ".join(t.split()) for t in things) if 1 < len(t) < 60 and re.sub(r"[^a-z0-9]", "", t.lower()) not in known][:600]
        if not wanted:
            return 0
        rows = self._embed([f"a photo of {t}, a kind of {name}." for t in wanted])
        key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "pack"
        where = self.folder / "packs"
        where.mkdir(parents=True, exist_ok=True)
        part = where / f"{key}.part"
        with open(part, "wb") as out:
            np.savez_compressed(out, names=np.array(wanted), table=np.round(rows * 127 / np.abs(rows).max()).astype(np.int8))
        part.replace(where / f"{key}.npz")
        self.packs[key] = (wanted, rows)
        return len(wanted)

    def _embed(self, lines: list[str]) -> np.ndarray:
        from tokenizers import Tokenizer
        words = Tokenizer.from_file(str(self.folder / "tokenizer.json"))
        words.no_padding()
        given = np.zeros((len(lines), 64), np.int64)
        for row, line in enumerate(lines):
            found = [i for i in words.encode(line.lower()).ids if i not in (1, 2)][:63] + [1]
            given[row, :len(found)] = found
        with self._lock:
            if self._words is None:
                self._words = self._session("naming.onnx")
            self._used = time.monotonic()
        with quiet.counting():
            rows = np.concatenate([self._words.run(["pooler_output"], {"input_ids": given[at:at + 16]})[0] for at in range(0, len(given), 16)]).astype(np.float32)
        self._words = None          # large, and rarely wanted
        return rows / np.linalg.norm(rows, axis=1, keepdims=True)
