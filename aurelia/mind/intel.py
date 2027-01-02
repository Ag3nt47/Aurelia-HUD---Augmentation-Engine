"""What a piece of lettering in a video is, and what is known of it.

``targets`` puts a box on every piece and has it read. Here each piece that was read is handed to the readers below, the most
particular first: the first one that knows what it is gives a ``Finding``, which becomes a brief window and a line in the log.
A reader is one module with ``look(piece, tools)``. It may wait for the net: it never runs on the window's thread.
"""

from __future__ import annotations

import importlib
import logging
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

log = logging.getLogger(__name__)

#: Modules of this package, the most particular first. One that is not there is passed over.
READERS = ("intel_flights", "intel_emblems", "intel_plates", "intel_races", "intel_roads", "intel_transit", "intel_makers", "intel_adverts", "intel_shops", "intel_brands", "intel_numbers")


@dataclass(frozen=True)
class Piece:
    """One sign, number or advertisement, as it was read."""

    key: str                                    # of its box
    text: str
    lines: tuple[str, ...] = ()
    score: float = 0.0
    picture: Any = field(default=None, repr=False)      # its best view, blue-green-red
    on: str = ""                                # what it stands on: "car", "tram", "airplane", "boat", "train", "" for a sign by itself
    carrier: int = 0                            # the number of that vehicle among those that are followed
    carrier_is: str = ""                        # what that vehicle was found to be: "Porsche 911", "Viking XPRS"
    beside: tuple[str, ...] = ()                # what else is written on the same thing
    country: str = ""                           # two letters, of the place in the video, when it is known
    town: str = ""
    spot: Optional[tuple[float, float]] = None
    title: str = ""                             # of the page the video is on
    plate: bool = False                         # a number plate: shown, and neither looked up nor kept


@dataclass
class Tools:
    """What a reader may ask. Any of them can be missing."""

    web: Optional[Callable[..., Any]] = None    # get_json(address, params), as lookup._web: raises OSError or ValueError
    lookup: Any = None                          # mind.lookup.Lookup: about(name, sort, news=False), skies
    translator: Any = None                      # mind.tongues.Translator: english(text, land, read=score)
    nets: Any = None                            # mind.nets.Nets
    online: bool = True
    eyes: Any = None                            # mind.eyes.Eyes: tells a flag from another by its looks


class Answers:
    """What the table of facts has answered already. Several readers ask it the same about one name, and it lets itself be asked
    only so often in a minute: a question is put once, and what it refused is not remembered."""

    KEPT = 200

    def __init__(self) -> None:
        self._held: OrderedDict[tuple, Any] = OrderedDict()
        self._lock = threading.Lock()

    def of(self, web: Callable[..., Any]) -> Callable[..., Any]:
        def ask(address: str, params: Optional[dict] = None, **more: Any) -> Any:
            if "www.wikidata.org" not in address:
                return web(address, params, **more)
            key = (address, *sorted((params or {}).items()))
            with self._lock:
                if key in self._held:
                    self._held.move_to_end(key)
                    return self._held[key]
            said = web(address, params, **more)
            if (params or {}).get("action") == "wbsearchentities":      # the small answers: all that is known of a great firm is a megabyte
                with self._lock:
                    self._held[key] = said
                    while len(self._held) > self.KEPT:
                        self._held.popitem(last=False)
            return said
        return ask


@dataclass
class Finding:
    """For one brief window. Only what is known: nothing is guessed, and a guess that is worth telling is marked in ``sure``."""

    what: str                                   # "Race number", "Tail number", "Advertisement", "Builder's plate", "Flag", "Road sign"
    name: str                                   # what it is about, short: "36", "9N-AIY", "Viking Line"
    english: str = ""                           # where it was in another language
    rows: dict[str, str] = field(default_factory=dict)          # four at most, short
    line: str = ""                              # one sentence of public information
    site: str = ""                              # its own website, https
    links: list[tuple[str, str]] = field(default_factory=list)  # (label, https address)
    spots: list[dict] = field(default_factory=list)             # {"lat", "lon", "label"}: shown on the map
    ties: list[str] = field(default_factory=list)               # what it has to do with other things in the video: "same firm as on tram 7095"
    sources: list[str] = field(default_factory=list)
    sure: bool = True
    kept: bool = True                           # False: shown, and put down nowhere


def look(piece: Piece, tools: Tools, readers: tuple[str, ...] = READERS) -> Optional[Finding]:
    """The first reader that knows what it is. One that fails leaves the others."""
    for name in readers:
        try:
            module = importlib.import_module(f".{name}", __package__)
        except ModuleNotFoundError as missing:
            if missing.name and missing.name.endswith(name):
                continue
            raise
        try:
            found = module.look(piece, tools)
        except Exception:
            log.warning("%s could not look at a piece of lettering", name, exc_info=True)
            continue
        if found is not None:
            return found
        if piece.plate and name == "intel_plates":
            return None                         # a plate goes no further than this
    return None
