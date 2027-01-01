"""A number on a car in a race or a rally: which car it is, which event, and which numbers were seen so far.

A 36 alone may be a house, a bus line or a speed limit. It is a race number when it stands on a car or a motorcycle and something else
says that there is a race: the title of the page, or the name of the event on the same board, or three cars with a number each that share
a sponsor. The event is looked up by its name; the page that is found has to name a race and the same place, or it is not told of.

Who drives or owns a car is neither asked for nor shown. What firm a sponsor is, other readers tell."""

from __future__ import annotations

import logging
import re
import threading
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from . import premises
from .intel import Finding, Piece, Tools
from .lettering import is_plate
from .lookup import WIKI, sentences

log = logging.getLogger(__name__)

RACED = frozenset({"car", "motorcycle", "truck", "van"})
SURE, TWICE = 0.96, 1.4       # read once as well as this, or twice fairly, a number is put on the list
CARS = 3                        # so many cars with a number and the same sponsor make a race, where no title says so
VIDEOS = 4                      # kept in mind at a time
AGAIN_S = 60.0                  # the net was not reached: asked again after this
LIMITS = frozenset(str(n) for n in range(10, 131, 10))         # the speed a lorry may drive stands on its back

_NUMBER = re.compile(r"(?:No\.?|Nr\.?|#)?\s*([1-9]\d{0,2}[A-Z]?|0\d{0,2})", re.IGNORECASE)
#: These are races whatever else is said.
_RACE = re.compile(r"\b(?:grand prix|grands prix|motor ?sports?|car races?|car rally|(?:vintage|classic|historic|veteran|motor|auto|car|stage|desert|road)(?: (?:&|and) \w+)?(?: cars?| motor)? (?:rally|rallye|race|races|racing|run)|"
                   r"rall(?:y|ye) (?:car|cars|cross|raid|stage|championship)|rallycross|autocross|hill ?climb|touring cars?|stock cars?|endurance race|motorrennen|autorennen|bergrennen|oldtimer-?rall(?:y|ye)|"
                   r"concours d.elegance|formula (?:1|one|2|two|3|three|4|four|e)|nascar|dakar|mille miglia|motogp|superbike)\b", re.IGNORECASE)
#: And these may be something else: a rally of a party, a race of runners.
_MAYBE = re.compile(r"\b(?:rally|rallye|rallies|rali|rajd|rallia|race|races|racing|rennen|corsa|course automobile|carrera|corrida|race ?track|speedway|raceway|circuit|ралли|гонка|гонки|レース|ラリー|拉力赛|رالی|रैली)(?!\w)", re.IGNORECASE)
_VENUE = re.compile(r"((?:[A-ZÀ-Ý][\w'’.&-]* ){1,5}(?:Stadium|Circuit|Speedway|Raceway|Racecourse|Race ?track|Motodrome|Motorsport Park|Autodrome|Aerodrome|Airfield)"
                    r"|(?:Aut[oó]dromo|Circuit|Circuito|Stade|Stadion) (?:(?:de|di|do|da|du|del|la|the) )*[A-ZÀ-Ý][\w'’.-]+(?: [A-ZÀ-Ý][\w'’.-]+)?)")
_ANY = frozenset("""the a an of in at and for to on from with de la le der die das vintage classic historic veteran old cars car motor auto automobile rally rallye race races racing run event video youtube show parade
    day annual international national grand prix championship cup trophy start finish stage full hd live highlights part street""".split())
_SAYS_WHO = re.compile(r"(?:[A-Z]\. ?){1,2}[^\W\d_]{2,}|(?:driver|owner|pilote?|fahrer|co-?driver|navigator)\b.*", re.IGNORECASE)
_BRIEF = re.compile(r"[A-Z]{1,3}|[\d\s-]+|[A-Z]{1,3}[ -]?\d{1,4}", re.IGNORECASE)            # the half of a plate, as on an old car, and other numbers


@dataclass
class _Car:
    numbers: Counter = field(default_factory=Counter)           # how well each was read, all readings together
    best: float = 0.0
    made: str = ""
    beside: set[str] = field(default_factory=set)
    kind: str = "car"

    @property
    def number(self) -> str:
        """The one read most. A 3 is given up for the 32 of the same car: a figure is lost more easily than found."""
        best = max(self.numbers, key=lambda one: (self.numbers[one], len(one)), default="")
        longer = [one for one in self.numbers if len(one) > len(best) and best in one and self.numbers[one] >= 0.9]
        return max(longer, key=lambda one: self.numbers[one], default=best)


@dataclass
class Event:
    name: str = ""
    line: str = ""
    page: str = ""
    site: str = ""
    spot: Optional[dict] = None
    sources: list[str] = field(default_factory=list)


@dataclass
class _Video:
    cars: dict[int, _Car] = field(default_factory=dict)
    named: str = ""                             # the event, as it was read on a board
    good: float = 0.0
    event: Optional[Event] = None
    place: Optional[dict] = None                # of the grounds the title names
    place_site: str = ""
    asked: str = ""                             # by what it was looked up, and when that failed
    failed: float = -1e9


_videos: "OrderedDict[str, _Video]" = OrderedDict()
_lock = threading.RLock()


def clear() -> None:
    with _lock:
        _videos.clear()


def _video(title: str) -> _Video:
    with _lock:
        one = _videos.setdefault(title, _Video())
        _videos.move_to_end(title)
        while len(_videos) > VIDEOS:
            _videos.popitem(last=False)
        return one


def seen(title: str) -> list[tuple[str, str]]:
    """Every race number of this video with the car it stood on, by number. What the car is, is empty where nobody could tell."""
    with _lock:
        cars = list(_videos[title].cars.values()) if title in _videos else []
        made: dict[str, set[str]] = {}
        for car in cars:
            if car.number and (car.numbers[car.number] >= TWICE or car.best >= SURE):
                made.setdefault(car.number, set()).update({car.made} - {""})
    # Two makes for one number: one of them is wrong, and nobody knows which.
    return [(number, next(iter(makes)) if len(makes) == 1 else "") for number, makes in sorted(made.items(), key=lambda one: (int(re.sub(r"\D", "", one[0]) or 0), one[0]))]


def look(piece: Piece, tools: Tools) -> Optional[Finding]:
    if piece.plate or (piece.on and piece.on.lower().split()[-1] not in RACED):
        return None
    said = " ".join(piece.text.split())
    lettering = [text for text in (*piece.lines, *piece.beside) if text and not _NUMBER.fullmatch(text.strip())]
    board = next((text for text in lettering if _RACE.search(text)), "")
    if number := _NUMBER.fullmatch(said):
        return _number(number[1].upper(), piece, tools, lettering, board)
    if numbers := [one for text in piece.lines if (one := _NUMBER.fullmatch(text.strip()))]:
        # The whole board was taken for one piece: the event, the number and the sponsor.
        return _number(numbers[0][1].upper(), piece, tools, lettering, board) if len(numbers) == 1 else None
    if _RACE.search(said) and (piece.on or _raced(piece.title)) and piece.score >= 0.75 and not _advert(said):
        return _event_on_board(said, piece, tools)
    return None


def _advert(said: str) -> bool:
    return len(said.split()) > 12 or bool(re.search(r"https?:|www\.|\.com\b", said))


def _raced(title: str) -> bool:
    """Whether the title says that there is a race of cars. "Rally" alone is one where something in it drives."""
    return bool(_RACE.search(title) or _MAYBE.search(title) and re.search(r"\b(?:cars?|motor\w*|auto\w*|moto\w*|vintage|classic|drift\w*|lap|laps|driv\w+|wrc|stage|f1|gp)\b", title, re.IGNORECASE))


def _number(number: str, piece: Piece, tools: Tools, lettering: list[str], board: str) -> Optional[Finding]:
    if not piece.on:
        return None                             # on no car: a house, or a stand
    title_says, video = _raced(piece.title), _video(piece.title)
    kind = piece.on.lower().split()[-1]
    beside = list(dict.fromkeys(text.strip() for text in lettering if _shown(text, piece)))
    if kind in ("truck", "van") and number in LIMITS and not (title_says or board):
        return None
    with _lock:
        car = video.cars.setdefault(piece.carrier or -int(re.sub(r"\D", "", number) or 0) - 1, _Car(kind=kind))
        car.numbers[number] += max(0.0, piece.score)
        car.best = max(car.best, piece.score)
        car.made = piece.carrier_is or car.made
        car.beside |= {_flat(text) for text in beside if len(_flat(text)) >= 4}
        shared = Counter(text for one in video.cars.values() for text in one.beside)
        numbered = len({one.number for one in video.cars.values() if one.beside and any(shared[text] >= CARS for text in one.beside)})
        if board:
            _named(video, board, piece.score)
        mine = car.number
    if not (title_says or board or numbered >= CARS):
        return None                             # a taxi, a lorry, a police car. It is kept in mind, in case two more come
    sure = mine == number and (piece.score >= SURE or car.numbers[number] >= TWICE)
    event = _event(video, piece, tools)
    others = [(one, made) for one, made in seen(piece.title) if one != mine]
    rows = {"On": piece.carrier_is or f"{kind}, make not known"}
    if event.name:
        rows["Event"] = event.name[:70]
    if beside := [text for text in beside if not _RACE.search(text)]:
        rows["Beside it"] = " · ".join(beside[:3])[:70]
    if others:
        every = sorted([mine, *(one for one, _ in others)], key=lambda one: (int(re.sub(r"\D", "", one) or 0), one))
        rows["Numbers so far"] = ", ".join(every[-14:])
    ties = [f"{one} on a {made}" for one, made in others if made][:4]
    found = Finding("Race number", mine, rows=rows, line=event.line, site=event.site, ties=ties, sources=list(event.sources), sure=sure)
    return _placed(found, event, video, piece)


def _shown(text: str, piece: Piece) -> bool:
    """Neither a plate nor a half of one, nor somebody's name."""
    text = text.strip()
    return len(_flat(text)) >= 3 and not is_plate(text) and not _BRIEF.fullmatch(text) and not _SAYS_WHO.fullmatch(text) and text != piece.text


def _event_on_board(said: str, piece: Piece, tools: Tools) -> Finding:
    video = _video(piece.title)
    with _lock:
        _named(video, said, piece.score)
    event = _event(video, piece, tools)
    rows = {"Seen on": piece.carrier_is or f"a {piece.on}"} if piece.on else {}
    if year := re.search(r"\b(?:19|20)\d\d\b", said):
        rows["Year"] = year[0]
    if numbers := [number for number, _ in seen(piece.title)]:
        rows["Numbers so far"] = ", ".join(numbers[-14:])
    found = Finding("Event", event.name or said, rows=rows, line=event.line, site=event.site, sources=list(event.sources), sure=piece.score >= SURE or bool(event.page))
    return _placed(found, event, video, piece)


def _named(video: _Video, board: str, good: float) -> None:
    if good > video.good:
        video.named, video.good = " ".join(board.split()), good


def _placed(found: Finding, event: Event, video: _Video, piece: Piece) -> Finding:
    if event.page:
        found.links.append(("Encyclopedia", event.page))
    if video.place_site:
        found.links.append(("The grounds", video.place_site))
    if event.spot:
        found.spots = [event.spot]
    elif video.place:
        found.spots = [video.place]
    elif piece.spot is not None and piece.town:
        found.spots = [{"lat": piece.spot[0], "lon": piece.spot[1], "label": piece.town}]        # the town only, and it says no more than that
    if found.spots:
        lat, lon = found.spots[0]["lat"], found.spots[0]["lon"]
        found.links.append(("Map", f"https://www.openstreetmap.org/?mlat={lat:.5f}&mlon={lon:.5f}#map={16 if event.spot or video.place else 12}/{lat:.5f}/{lon:.5f}"))
    return found


# -- the event
def event_named(title: str) -> str:
    """The event in a page's title: the part that says it is a race, without where it is and who shows it."""
    parts = [part.strip() for part in re.split(r"\s+[-–—|]\s+", re.sub(r"\s*[-–—|]\s*YouTube\s*$", "", title)) if part.strip()]
    part = next((part for part in parts if _RACE.search(part)), next((part for part in parts if _MAYBE.search(part)), ""))
    part = re.sub(r"\.(?:webm|ogv|mp4)$", "", part, flags=re.IGNORECASE)
    return re.split(r"\s+(?:in|at|near)\s+(?=[A-ZÀ-Ý])", part)[0].strip(" ,:·")[:90]


def _own(name: str) -> set[str]:
    """The words of a name that not every race has."""
    return {word for word in re.findall(r"[^\W\d_]{3,}", name.lower()) if word not in _ANY}


def _event(video: _Video, piece: Piece, tools: Tools) -> Event:
    """Looked up once for a video, and once more when its boards give it a better name."""
    titled = event_named(piece.title) if _raced(piece.title) else ""
    name = video.named if video.good >= SURE and (_own(video.named) or not titled) else titled or video.named
    with _lock:
        if video.event is not None and video.asked == name:
            return video.event
        if not name:
            return Event()
        if not tools.online or time.monotonic() - video.failed < AGAIN_S:
            return video.event or Event(name)
        video.asked, before = name, video.event
        video.event = before or Event(name)                 # who asks meanwhile gets the name alone, and does not ask as well
    try:
        found = _look_up(name, piece, tools.web)
        _grounds(video, piece, tools.web)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        log.info("An event could not be looked up: %s", error)
        with _lock:
            video.failed, video.asked = time.monotonic(), ""
        return video.event or Event(name)
    with _lock:
        video.event = found or (before if before is not None and before.page else Event(name))
        return video.event


def _look_up(name: str, piece: Piece, web: Optional[Callable[..., Any]]) -> Optional[Event]:
    """Its page in the encyclopedia. It must be the page of a race, and speak of this one: of its own name, or of the town where that is all there is."""
    if web is None or not _own(name) and not piece.town:
        return None                             # "Vintage car rally": there are a thousand
    plain = re.sub(r"\b(?:19|20)\d\d\b", "", name).strip()
    ask = {"action": "query", "format": "json", "formatversion": 2, "generator": "search", "gsrsearch": " ".join(filter(None, (plain, piece.town if piece.town.lower() not in plain.lower() else ""))), "gsrlimit": 5,
           "prop": "extracts|info|coordinates|pageprops", "exintro": 1, "explaintext": 1, "exlimit": 5, "inprop": "url", "ppprop": "wikibase_item|disambiguation", "redirects": 1}
    pages = sorted((web(WIKI, ask, pause=0.1).get("query") or {}).get("pages") or [], key=lambda page: page.get("index", 99))
    own, town, fits = _own(name) - _own(piece.town), piece.town.lower(), []
    for page in pages:
        title, text = str(page.get("title", "")), str(page.get("extract", ""))
        if "disambiguation" in (page.get("pageprops") or {}) or title.startswith("List of") or not text or not (_RACE.search(title) or _MAYBE.search(title) or _RACE.search(sentences(text, 1))):
            continue
        if own and own <= _own(title) or not own and town and re.search(rf"\b{re.escape(town)}\b", f"{title} {sentences(text, 1)}".lower()) and (_RACE.search(title) or _MAYBE.search(title)):
            fits.append(page)
    if not fits or not own and len(fits) > 1:
        return None                             # two races in one town, and nothing says which
    page = fits[0]
    spot, item = (page.get("coordinates") or [None])[0], (page.get("pageprops") or {}).get("wikibase_item", "")
    found = Event(str(page["title"]), sentences(str(page["extract"]), 1, 220), str(page.get("fullurl", "")), spot={"lat": spot["lat"], "lon": spot["lon"], "label": str(page["title"])} if spot else None, sources=["Wikipedia"])
    if item:
        try:
            claims = web("https://www.wikidata.org/w/api.php", {"action": "wbgetentities", "ids": item, "props": "claims", "format": "json"}, pause=0.1)["entities"][item]["claims"]
            sites = [str(claim["mainsnak"]["datavalue"]["value"]) for claim in claims.get("P856", []) if claim.get("rank") != "deprecated" and "datavalue" in claim["mainsnak"]]
            found.site = next((site for site in sites if site.startswith("https://")), "")
            found.sources += ["Wikidata"] if found.site else []
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return found


def _grounds(video: _Video, piece: Piece, web: Optional[Callable[..., Any]]) -> None:
    """Where it is held, when the title names a stadium or a circuit."""
    venue = _VENUE.search(piece.title)
    if web is None or venue is None or not (piece.spot or piece.country):
        return
    there = premises.find(venue[1], near=piece.spot, country=piece.country, town=piece.town, ask=web)
    if there is not None:
        video.place = {"lat": there.lat, "lon": there.lon, "label": there.name}
        video.place_site = there.site if there.site.startswith("https://") else ""


def _flat(text: str) -> str:
    return re.sub(r"[\W_]", "", text).upper()


__all__ = ["Event", "clear", "event_named", "look", "seen"]
