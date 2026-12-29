"""Where a picture was taken, going by what it shows.

A famous building gives it away. Without one there are the script on the signs, the places they name, and how the streets
and the land look: that gives a country with a percentage, and often a wrong one. It is for views and streets. Where a
person or somebody's home is, she does not work out.
"""

from __future__ import annotations

import math
import re
import threading
from dataclasses import dataclass, field
from importlib import resources
from typing import Iterable, Optional

import numpy as np

from .places import Place, country_name, find, look_up
from .sureness import doubt

#: Scripts that one country alone, or a few, write in.
#: One stray sign of a script is what a reader makes of a smudge, or of a script it does not know. A few together are writing.
SCRIPTS = ((r"[\u3040-\u30ff]{2}", ("Japan",), "Japanese"), (r"[\uac00-\ud7af]{2}", ("South Korea",), "Korean"), (r"[\u0e00-\u0e7f]{3}", ("Thailand",), "Thai"), (r"[\u0370-\u03ff]{3}", ("Greece", "Cyprus"), "Greek"),
           (r"[\u0590-\u05ff]{2}", ("Israel",), "Hebrew"), (r"[\u10a0-\u10ff]{3}", ("Georgia",), "Georgian"), (r"[\u0530-\u058f]{3}", ("Armenia",), "Armenian"), (r"[\u1780-\u17ff]{3}", ("Cambodia",), "Khmer"),
           (r"[\u0980-\u09ff]{3}", ("Bangladesh", "India"), "Bengali"), (r"[\u0900-\u097f]{3}", ("India", "Nepal"), "Devanagari"), (r"[\u0e80-\u0eff]{3}", ("Laos",), "Lao"),
           (r"[\u0d00-\u0d7f]{3}", ("India",), "Malayalam"), (r"[\u0b80-\u0bff]{3}", ("India", "Sri Lanka", "Singapore", "Malaysia"), "Tamil"), (r"[\u0c00-\u0c7f]{3}", ("India",), "Telugu"), (r"[\u0c80-\u0cff]{3}", ("India",), "Kannada"),
           (r"[\u0a80-\u0aff]{3}", ("India",), "Gujarati"), (r"[\u0a00-\u0a7f]{3}", ("India",), "Gurmukhi"), (r"[\u0d80-\u0dff]{3}", ("Sri Lanka",), "Sinhala"),
           (r"[\u4e00-\u9fff]{2}(?=.*[\u4e00-\u9fff]{2})", ("China", "Taiwan", "Hong Kong", "Japan", "Singapore"), "Chinese characters"),
           (r"[\u0400-\u04ff]{3}", ("Russia", "Ukraine", "Bulgaria", "Serbia", "North Macedonia", "Kazakhstan", "Kyrgyzstan", "Mongolia", "Belarus"), "Cyrillic"),
           (r"[\u0600-\u06ff]{2}", ("United Arab Emirates", "Egypt", "Jordan", "Morocco", "Oman", "Qatar", "Saudi Arabia", "Tunisia", "Algeria", "Iran", "Pakistan"), "Arabic"))
#: Words on signs that tell the language, and where it is spoken.
WORDS = ((r"\b(rue|sortie|boulangerie|pharmacie|arrêt|mairie|défense)\b", ("France", "Belgium", "Luxembourg", "Senegal", "Monaco"), "French"), (r"\b(straße|strasse|ausfahrt|bäckerei|apotheke|einbahnstraße|bahnhof|rathaus)\b", ("Germany", "Austria", "Switzerland", "Luxembourg"), "German"),
         (r"\b(calle|salida|farmacia|panadería|avenida|ayuntamiento|alto)\b", ("Spain", "Mexico", "Argentina", "Chile", "Colombia", "Peru", "Ecuador", "Bolivia", "Guatemala", "Paraguay", "Panama", "Uruguay"), "Spanish"),
         (r"\b(rua|saída|farmácia|padaria|praça)\b", ("Portugal", "Brazil"), "Portuguese"), (r"\b(uscita|via|farmacia|senso unico|stazione|piazza)\b", ("Italy", "San Marino"), "Italian"), (r"\b(straat|uitgang|apotheek|bakkerij|fietsers)\b", ("Netherlands", "Belgium"), "Dutch"),
         (r"\b(gata|utgång|apotek|infart|gatan)\b", ("Sweden",), "Swedish"), (r"\b(ulica|apteka|wyjście|sklep)\b", ("Poland",), "Polish"), (r"\b(katu|tie|apteekki|kauppa)\b", ("Finland",), "Finnish"), (r"\b(cadde|sokak|eczane|çıkış)\b", ("Turkey",), "Turkish"),
         (r"\b(jalan|keluar|toko)\b", ("Indonesia", "Malaysia"), "Malay or Indonesian"))
HOMES = {"a living room", "a kitchen", "an office"}
LEAST = 22                                      # percent: under that it is anyone's guess


@dataclass
class Whereabouts:
    """What can be said of the place."""

    guesses: list[tuple[str, int]] = field(default_factory=list)      # the country or the spot, in percent, the likeliest first
    clues: list[tuple[str, str]] = field(default_factory=list)        # what it goes by
    spot: Optional[Place] = None                # where it is on the map, when it is one spot
    looks: int = 0                              # how many pictures it goes by

    @property
    def best(self) -> tuple[str, int]:
        return self.guesses[0] if self.guesses else ("", 0)


class Scenes:
    """Adds up what the pictures of one scene, or of one video, give away."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._held: Optional[tuple] = None

    def _table(self) -> tuple[list[str], np.ndarray, np.ndarray, float]:
        with self._lock:
            if self._held is None:
                with resources.files("aurelia.data").joinpath("lands.npz").open("rb") as file:
                    held = np.load(file)
                    table = held["table"].astype(np.float32)
                    self._held = [str(n) for n in held["names"]], table / np.linalg.norm(table, axis=1, keepdims=True), held["usual"].astype(np.float32), float(held["sharp"])
            return self._held

    def lands(self, numbers: Iterable[np.ndarray], words: Iterable[str] = ()) -> Whereabouts:
        """Which country this looks like. ``numbers``: how each picture reads to the recogniser; ``words``: what stands on its signs."""
        names, table, usual, sharp = self._table()
        looks = [np.asarray(n, np.float32) for n in numbers]
        if not looks:
            return Whereabouts()
        mean = np.mean(looks, axis=0)
        mean /= max(1e-6, float(np.linalg.norm(mean)))
        logs = sharp * (table @ mean - usual)
        out = Whereabouts(looks=len(looks))
        text = " ".join(words)
        for pattern, lands, language in (*SCRIPTS, *((p, l, w) for p, l, w in WORDS)):
            if re.search(pattern, text, re.IGNORECASE | re.DOTALL):
                if language == "Chinese characters" and any("Japanese" == said for _, said in out.clues):
                    continue
                here = np.array([name in lands for name in names])
                logs = logs + np.where(here, 5.5 if len(lands) == 1 else 4.0, 0.0)
                out.clues.append(("On the signs", language))
        for place in find(text)[:3] if text else []:
            if (land := country_name(place.country)) in names:
                logs[names.index(land)] += 3.0
                out.clues.append(("A sign names", place.full))
        odds = np.exp(logs - logs.max())
        odds /= odds.sum()
        order = np.argsort(-odds)[:4]
        out.guesses = [(names[n], round(100 * min(0.97, float(odds[n])))) for n in order if odds[n] >= 0.04]
        return out

    @staticmethod
    def landmark(name: str, chance: int, spots: Iterable[dict] = ()) -> Optional[Whereabouts]:
        """A thing there is only one of: where it stands is where the picture was taken."""
        if not any(word[:1].isupper() for word in name.split()):
            return None                         # a street, a bridge, a lake: there are many
        spot = next(iter(spots), None)
        place = Place(name, lat=float(spot["lat"]), lon=float(spot["lon"]), exact=True) if spot else look_up(name)
        return Whereabouts([(name, chance)], [("Landmark", name)], place, 1) if place else None


def may_place(sort: str, name: str, setting: str, people: int) -> str:
    """Why she does not say where this is, or nothing when she may."""
    if name.lower() in {"person", "man", "woman", "child", "baby", "face", "selfie", "people"}:
        return "I do not work out where a person is."
    if setting in HOMES:
        return "This looks like somebody's home or work. I do not work out where that is."
    return ""


def percent(share: float) -> int:
    return round(100 * share) if math.isfinite(share) else 0


def sentence(found: Whereabouts) -> str:
    """The answer in words."""
    name, chance = found.best
    if found.spot is not None:
        return f"That is {name}, so it was taken there." if chance >= 75 else f"It looks like {name}. If so, it was taken there."
    if not name or chance < LEAST:
        return "I cannot tell where this was taken. " + (f"My best guess would be {name}, at {chance} percent." if name else "")
    others = [n for n, _ in found.guesses[1:3]]
    why = f", going by the {found.clues[0][1]} on the signs" if found.clues and found.clues[0][0] == "On the signs" else f", as a sign names {found.clues[0][1]}" if found.clues and found.clues[0][0] == "A sign names" else ", going by how it looks"
    if not doubt(chance):
        return f"This looks like {name}{why}."
    return f"Perhaps {name}: {chance} percent{why}." + (f" If not, {' or '.join(others)}." if others else "")
