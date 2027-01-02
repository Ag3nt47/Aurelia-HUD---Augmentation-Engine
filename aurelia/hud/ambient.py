"""What she does with a playing video by herself, and without a word.

A sign comes into the picture: she takes hold of it, finds out what stands behind the name, puts that up at the side, lets it
scroll, and when the sign has gone out of the picture she lets go and takes the windows down again. Meanwhile she works out
where the street is, from the page's own title, the names she read and how the place looks, and puts up a map of it, the news
from there, and what is in the air over it now.

Number plates are read and shown beside the cars, and looked up nowhere. People get no box unless the pointer is on one, and are never named. What
somebody wears is looked at only when the pointer rests on them (``wardrobe``)."""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass, replace
from typing import Any, Optional

from PySide6.QtCore import QObject, QTimer, Signal

from .. import quiet
from ..mind import consensus, places, premises, signs, tongues
from ..mind.finds import SIGN, one_board, reads_alike
from ..mind.places import country_name
from ..mind.sightings import CALLSIGN, SIGN as SHOT_SIGN, flat
from ..spatial.storyteller import Story
from .sightings import jpeg, rows_of

SIGN_STORY, PLACE_STORY = "aurelia-video-sign", "aurelia-video-place"
HOLD_S, LONGEST_S, AGAIN_S = 4.5, 14.0, 90.0    # a sign is held at least so long; no longer when others wait; and not again so soon
THINGS_AFTER_S, THING_S = 3.0, 9.0       # nobody at the pointer for this long; and how long she stays on one thing
THING_READ_S = 6.0              # once all she found out about a thing stands in its window, it is read for this long
THING_LEFT_S = 12.0             # and that window outlives the thing by no more than this, whatever may still be on its way
#: What is worth a look of its own, and how much. People are followed, and never looked into.
WORTH = {"airplane": 9, "aeroplane": 9, "helicopter": 9, "boat": 6, "ship": 6, "train": 7, "tram": 7, "bus": 6, "truck": 5, "car": 4, "van": 4, "motorcycle": 5, "bicycle": 3,
         "dog": 8, "cat": 8, "horse": 8, "bird": 6, "cow": 7, "sheep": 7, "elephant": 9, "bear": 9, "zebra": 9, "giraffe": 9}
STAYS_S = 2.5           # so long a thing must be going to stay in the picture, by the way it moves, to be taken up by herself
UNSURE_S = 2.6          # how long a sign read once, and not well, waits to be read again before it is asked about
SCROLL_AFTER_S = 2.2
LATE_S = 5.5                    # the window of a sign that went by before it was known stands so long
LINGER_S = 6.0                  # a sign the camera has walked past: what she found out about it is still read for this long
ANSWER_S = 8.0                  # and this long the map may still take to answer about it
log = logging.getLogger("aurelia.hud")
COUNTRY_KM = 250.0           # so much is shown around it when only the country is known
TITLE_SAYS = "the page's title says so"
_A_PLACE = re.compile(r"\b(?:administrative|village|hamlet|town|city|suburb|municipality|locality|neighbou?rhood|county|region|river|road|street)\b", re.IGNORECASE)
_RANK = {signs.BUILDING: 3, signs.STREET: 2, signs.ROAD: 1}


@dataclass
class Where:
    name: str
    lat: float
    lon: float
    country: str = ""
    how: str = ""                   # "the page's title says so", "two names I read meet there"
    exact: bool = False             # the very street, and not only the town
    town: str = ""                  # the name it had before the street was known
    street: bool = False            # worked out from shops that stand together
    wide: bool = False              # only the country is known: it stands on the map by its largest city, and nothing is looked for near there


#: Towns that are a word as well: a "nice walk" is not in Nice.
_ALSO_WORDS = {"nice", "split", "bath", "reading", "mobile", "orange", "tours", "male", "bar", "pau", "best", "street", "city", "center", "centre", "video", "market", "old town", "walking", "driving", "summer", "winter", "spring", "sunny", "along", "central", "union", "victoria", "university"}


_WAYS = r"(?:road|street|avenue|boulevard|square|lane|bridge|strasse|straße|gasse|platz|rue|via|calle|rua)"


def named_in(title: str) -> list:
    """The town a video's own title names: "Walking in Ljubljana", and "Stritarjeva street, Ljubljana - Video" as well."""
    import re
    found = [p for p in places.find(title) if p.lat or p.lon]
    # "Nanjing Road, Shanghai": a street that is named after a town is not in that town
    apart = [p for p in found if not re.search(rf"\b{re.escape(p.name)}\W+{_WAYS}\b", title, re.IGNORECASE)]
    if apart or found:
        return apart or found
    words = re.findall(r"[A-ZÀ-Ý][\w'’-]+(?: [A-ZÀ-Ý][\w'’-]+)?", title)
    for said in [*words, *(part for word in words for part in word.split())]:
        if said.lower() in _ALSO_WORDS:
            continue
        place = places.look_up(said)
        if place is not None and place.name.lower() == said.lower() and place.people >= 100_000 and (place.lat or place.lon):
            return [place]
    return []


def country_in(title: str) -> str:
    """The country a video's title names, by its letters: "Shengli night market, Taiwan - Video"."""
    import re
    for part in reversed(re.split(r"\s[-–—|]\s|,|\bin\b|:", title)):
        if (met := places._region(part.strip())) is not None and not met[1]:
            return met[0]
    return ""


def stays(track: Any, size: tuple) -> float:
    """How many seconds its middle will still be in the picture, going as it goes now."""
    x, y, w, h = track.box
    left = float("inf")
    for at, speed, most in ((x + w / 2, track.speed[0], size[0]), (y + h / 2, track.speed[1], size[1])):
        if most and abs(speed) > 8:
            left = min(left, ((most - at) if speed > 0 else at) / abs(speed))
    return max(0.0, left)


class Ambient(QObject):
    _found = Signal(str, object)    # the key of a sign, and what stands behind it
    _placed = Signal(object)
    _news = Signal(object)

    def __init__(self, research: Any) -> None:
        super().__init__(research)
        self.research, self.host = research, research.host
        self.read: dict[str, signs.Sign] = {}           # everything read in this video
        self.behind: dict[str, Optional[premises.Premises]] = {}
        self.asking: set[str] = set()
        self.done: dict[str, float] = {}                # when each was let go of
        self.links: dict[str, str] = {}                 # what the buttons under a sign open
        self._ask_at = 0.0                              # when the map is asked about the sign she is on
        self.asked: dict[str, str] = {}                 # what each sign said when the map was asked about it
        self.on: Optional[str] = None
        self._empty = ("", "")                  # the sign under the pointer of which nothing more is known, and what it says
        self.by_hand = False                    # the pointer is on the sign she holds
        self.late: Any = None                   # the snapshot whose window is up although the sign has gone by
        self._late_at = self._late_next = 0.0
        self.since = self.shown_at = self.left_at = 0.0
        self._kept: Any = None                          # the sign she is on, kept for when the camera has walked past it
        self.thing: Optional[int] = None                # with nobody at the pointer: the thing in the video she is on by herself
        self._thing_since = self._thing_next = 0.0
        self._thing_is: Any = None                      # that thing as the follower has it, and the story of the window about it
        self._thing_story = ""
        self._thing_left = 0.0                          # when it left the picture or her time on it was up, while its window is still read
        self._thing_known = 0.0                         # when all she found out about it stood in that window
        self._thing_moved = False                       # the pointer has moved since she took it up: somebody is back, however still they hold it now
        self._things_done: dict[int, float] = {}
        self._kinds_done: dict[str, float] = {}
        self._rested = (0, 0, 0.0)                      # where the pointer is, and since when
        self.where: Optional[Where] = None
        self.land = ""                                  # the country it looks like, two letters, when she is sure enough to search by it
        self.title = ""
        self.headlines: list[tuple[str, str, str]] = []
        self.flying: list[str] = []
        self._placing = False
        self._sky_at = self._hunch_at = 0.0
        self._hunches = 0
        self._timer = QTimer(self, interval=300)
        self._timer.timeout.connect(self.tick)
        self._found.connect(self._came)
        self._placed.connect(self._place_known)
        self._news.connect(self._news_came)

    # -- from the follower's side
    def begin(self, title: str) -> None:
        if title != self.title:
            self.read, self.behind, self.done, self.where, self.land, self.headlines, self.flying = {}, {}, {}, None, "", [], []
            self.asked, self.links, self._hunches = {}, {}, 0
        self.title, self.on = title, None
        self._timer.start()
        named = named_in(title or "")
        if named and self.where is None:                # the page says where it is: a person would read that first too
            self._placed.emit(Where(named[0].name, named[0].lat, named[0].lon, named[0].country, TITLE_SAYS))
        elif self.where is None and (land := country_in(title or "")):
            self.land = land
            name = country_name(land)
            if (heart := places.heart_of(name)) is not None:
                self._placed.emit(Where(name, heart.lat, heart.lon, land, TITLE_SAYS, wide=True))
            if self.research.scholar.online:
                quiet.start(threading.Thread(target=self._ask_title, args=(title, land), name="aurelia-video-title", daemon=True))

    def _ask_title(self, title: str, land: str) -> None:
        """A place no table of towns has, by the open map."""
        found = premises.titled(title, land, self.research.scholar.lookup._web)
        if found is not None and self.title == title:
            self._placed.emit(Where(found.name, found.lat, found.lon, land, TITLE_SAYS))

    @property
    def placed(self) -> bool:
        """Whether she knows the town, and not only the country."""
        return self.where is not None and not self.where.wide

    def end(self) -> None:
        self._timer.stop()
        self.research.sightings.end()
        self._let_go()
        self._drop_late()
        self._drop_thing()
        self.host.visor.rest(False)
        self.host._back.emit(PLACE_STORY)

    def saw(self, key: str, sign: signs.Sign) -> None:
        """On the reader's thread: one more sign, or the same one read again."""
        self.read.setdefault(key, sign)

    def looks_like(self, land: str) -> None:
        self.land = land

    def on_globe(self) -> None:
        """The button under the street's map: the globe, over where the video is. For a sign she placed, over that very spot."""
        where = self.where
        if where is None:
            return
        spot = next((f for f in self.behind.values() if f is not None and (f.lat or f.lon)), None)
        place = places.Place(spot.name if where.name.lower() in spot.name.lower() else f"{spot.name}, {where.name}", spot.country, lat=spot.lat, lon=spot.lon, exact=True) if spot is not None else places.Place(where.name, where.country, lat=where.lat, lon=where.lon, exact=where.exact)
        self.research._on_scholar(lambda: self.research.proof.earth.show(place))

    def subject(self) -> Optional[tuple[int, int, int, int]]:
        """Where the sign she is on stands on the screen: her windows about it go to the other side."""
        return self.research.follower.sign_box(self.on) if self.on else None

    # -- one sign at a time
    def tick(self) -> None:
        follower = self.research.follower
        if not follower.on or self.host.ignoring or self.host._away:
            return self.end() if not follower.on else None
        now = time.monotonic()
        # Nobody is at the pointer and she follows the video by herself: what the box says about where the pointer was left is in the way.
        # A box the person pinned is theirs and stays (the visor sees to that): they may well hold the mouse still to read it.
        self.host.visor.rest(self._idle(now) >= THINGS_AFTER_S)
        gone = {one.key for one in follower.finds.left()}
        held = follower.finds.all.get(self.on) if self.on else None
        pointed = self._pointed(follower)
        if pointed is None:
            self._empty = ("", "")
        if pointed is not None and pointed.key != self.on and (pointed.key, self.read[pointed.key].text) != self._empty:
            # The pointer is on a sign: that one is wanted now, whatever she was on, and whether or not she has been on it before.
            self._let_go()
            self.done.pop(pointed.key, None)
            self._take(pointed)
            held = pointed
        self.by_hand = pointed is not None and pointed.key == self.on
        if self.on and (self.on in gone or held is None):
            if not self._lingers(now):
                self._let_go()
        elif held is not None and self.by_hand:
            # Held for as long as the pointer stays on it: it is read through to the end, and nothing else takes its place.
            if self._ask_at and (now >= self._ask_at or held.settled) and self.research.scholar.online:
                self._ask(held)
            if self.shown_at and now - self.shown_at > SCROLL_AFTER_S:
                self._scroll((now - self.shown_at - SCROLL_AFTER_S) * 26.0)
        elif held is not None:
            if self._ask_at and (now >= self._ask_at or held.settled) and self.research.scholar.online:
                self._ask(held)
            waiting = self._next(follower, but=self.on)
            asked = self.asked.get(self.on, "")
            if asked and self.on in self.behind and self.behind[self.on] is None and held.settled and held.text != asked and self.research.scholar.online:
                del self.behind[self.on]            # read better since: the map is asked once more, by what it says after all
                self._ask(held)
            if now - self.since > 2 * LONGEST_S or waiting is not None and (now - self.since > LONGEST_S or self.shown_at and now - self.shown_at > HOLD_S):
                self._let_go()
            elif self.shown_at and now - self.shown_at > SCROLL_AFTER_S:
                self._scroll((now - self.shown_at - SCROLL_AFTER_S) * 26.0)
        self._late(now)
        if self.on is None and self.thing is None and self.late is None and (one := self._next(follower)) is not None:
            self._take(one)                     # not while her window about a thing stands: that one is read to its end first, and the sign has the next turn
        self._things(follower, now)
        if not self.placed and not self.land and self.read and self._hunches < 3 and now - self._hunch_at > 8.0:
            self._hunch_at, self._hunches = now, self._hunches + 1
            quiet.start(threading.Thread(target=self._hunch, name="aurelia-video-land", daemon=True))
        if not self.placed and not self._placing and len(self.read) >= 2:
            self._work_out_where()
        if self.where is not None and now - self._sky_at > 45.0 and any("plane" in str(kind).lower() or "aircraft" in str(kind).lower() for kind in follower.counted):
            self._sky_at = now
            quiet.start(threading.Thread(target=self._sky, name="aurelia-video-sky", daemon=True))

    # -- things, with nobody at the pointer
    def _idle(self, now: float) -> float:
        x, y = self._pointer()
        if (x, y) != self._rested[:2]:
            self._rested = (x, y, now)
        return now - self._rested[2]

    def _things(self, follower: Any, now: float) -> None:
        """Nobody is at the pointer: a car, an animal or an aircraft in the video is locked on to for a while, with what
        she knows of it in a window, and let go again. Signs come first, people are followed and never looked into, and
        what the person locked themselves is theirs.

        The window is there from the moment she takes the thing up, and stays when the camera walks past it before she is done:
        until what she found out has stood there long enough to be read, and not for long after the thing. Only then is the
        next one taken, so that two windows never stand for one look. Somebody back at the pointer ends all of it at once."""
        idle, tracker = self._idle(now), follower.tracker
        if self.thing is not None:
            held = now - self._thing_since
            self._thing_moved = self._thing_moved or idle < 0.6        # remembered: a hand that came back in her first two seconds and rests since is there all the same
            theirs = tracker.locked is not None and (bool(self._thing_left) or tracker.locked != self.thing)
            if self._thing_moved and held > 2.0 or self.on is not None or theirs:
                # The person is back, they put the pointer on a sign (she takes none by herself while this window stands), or something
                # was locked on to that is not hers: after she let go of it that may be this very thing, and then it is theirs.
                self._drop_thing(unlock=not self._thing_left)
                return
            track = tracker.track(self.thing)
            if not self._thing_left and (track is None or track.lost or tracker.locked is None or held > THING_S):
                # Out of the picture, or her time on it is up: she lets go of it, and its window stands on to be read. A cut in the
                # film is the same: the follower has let go of everything then, and nobody took the thing from her.
                self._thing_left, looked = now, follower.handed_on(self.thing)
                follower.unlock()
                self.research.lets_go(self._thing_is, looked)
            if self._thing_left and (now - self._thing_left >= THING_LEFT_S or self._thing_known and now - self._thing_known >= THING_READ_S):
                self._drop_thing()
            return
        if idle < THINGS_AFTER_S or self.on is not None or tracker.locked is not None or now < self._thing_next or getattr(getattr(self.host, "asker", None), "card", None):
            return
        halted = follower.halted_since          # what she has had up in this very picture she does not take up again
        fresh = [t for t in tracker.shown if not t.lost and t.name.lower() in WORTH and now - self._things_done.get(t.number, -1e9) > AGAIN_S
                 and now - (kind := self._kinds_done.get(f"{t.colour} {t.name}".lower(), -1e9)) > 25.0 and (halted is None or kind < halted) and now - t.since > 1.2 and t.box[2] * t.box[3] > 1800]
        # What will be there for a while yet comes before what is large: the nearest car of a row the camera walks along
        # is the largest, and gone before a word about it can be shown.
        size = (follower.area[2], follower.area[3]) if follower.area else (0, 0)
        fresh = [t for t in fresh if stays(t, size) >= STAYS_S]
        one = max(fresh, key=lambda t: (WORTH[t.name.lower()], min(stays(t, size), 6.0) // 1.5, t.box[2] * t.box[3]), default=None)
        if one is None:
            return
        self.research.by_herself = one.number
        if follower.lock(str(one.number)) is None:
            self.research.by_herself = None
            return
        self.thing, self._thing_is, self._thing_since, self._thing_left, self._thing_known, self._thing_moved = one.number, one, now, 0.0, 0.0, False
        self._things_done[one.number] = self._kinds_done[f"{one.colour} {one.name}".lower()] = now
        self.host.sounds.play("lock")
        self._thing_story = self.research.takes_up(one)     # its window at once: what it is called and how it looks. The rest is filled in as it is found

    def answered(self, number: int) -> None:
        """All she could find out about the thing she took up by herself stands in its window now."""
        if number == self.thing and not self._thing_known:
            self._thing_known = time.monotonic()

    def _drop_thing(self, unlock: bool = True) -> None:
        if self.thing is None:
            return
        number, self.thing, self._thing_next = self.thing, None, time.monotonic() + 1.5
        stories, self._thing_story, self._thing_is, self._thing_left, self._thing_known = [self._thing_story], "", None, 0.0, 0.0
        research = self.research
        if unlock and research.follower.tracker.locked == number:
            research.follower.unlock()
        standing = research.scholar.standing
        if standing is not None and getattr(standing, "track", None) == number:
            research.scholar.standing = None
            stories.append(standing.story)
        for story in dict.fromkeys(filter(None, stories)):
            self.host._back.emit(story)         # its window goes with it
        if research.by_herself == number:
            research.by_herself = None

    def _pointed(self, follower: Any) -> Any:
        """The sign the pointer is on, if she has read it."""
        x, y = self._pointer()
        for one in follower.finds.shown:
            box = follower.sign_box(one.key) if one.kind == SIGN and one.key in self.read else None
            if box is not None and box[0] - 10 <= x <= box[0] + box[2] + 10 and box[1] - 10 <= y <= box[1] + box[3] + 10:
                return one
        return None

    @staticmethod
    def _pointer() -> tuple[int, int]:
        from PySide6.QtGui import QCursor
        at = QCursor.pos()
        return at.x(), at.y()

    def _next(self, follower: Any, but: str = "") -> Any:
        now = time.monotonic()
        shown = [one for one in follower.finds.shown if one.kind == SIGN]
        lately = [key for key, at in self.done.items() if now - at <= AGAIN_S]
        done = [one for one in shown if one.key == but or any(reads_alike(one.key, key) for key in lately)]       # "Mobil", read as "Mobll" the last time
        ready = [one for one in shown if one.key != but and one.key in self.read and one not in done and now - one.since > 0.25 and one.box[2] * one.box[3] > 500
                 and not any(one_board(one.box, other.box) for other in done)]       # the second line of a board she has been on already
        return max(ready, key=lambda one: (_RANK.get(self.read[one.key].kind, 0), one.box[2] * one.box[3]), default=None)

    def _lingers(self, now: float) -> bool:
        """The camera has walked past the sign she was on. What she asked about it still comes, and is read down for a moment:
        a walk passes a restaurant in three seconds, and that is no reason not to learn what it is."""
        kept = self._kept
        if kept is None or kept.key != self.on:
            return False
        if not self.left_at:
            self.left_at = now
            if self._ask_at and kept.settled and self.research.scholar.online:
                self._ask(kept)
        if self.on in self.asking:
            return now - self.left_at < ANSWER_S
        if not self.shown_at or now - self.shown_at >= LINGER_S:
            return False
        if now - self.shown_at > SCROLL_AFTER_S:
            self._scroll((now - self.shown_at - SCROLL_AFTER_S) * 26.0)
        return True

    def _take(self, one: Any) -> None:
        self._drop_late()
        self.research.sightings.first = one.key
        self.on, self.since, self.shown_at = one.key, time.monotonic(), 0.0
        self._kept, self.left_at = one, 0.0
        one.held, one.note = True, "ANALYSING"
        self.host.sounds.play("lock")
        self.research.record.add("sign locked", text=one.text, sort=self.read[one.key].kind)
        if one.key in self.behind:
            return self._came(one.key, self.behind[one.key])
        self._ask_at = time.monotonic() + (0.0 if one.settled else UNSURE_S)       # read once and not well: the next reading is waited for
        if not self.research.scholar.online:
            self._show(one.key, None)

    def _ask(self, one: Any) -> None:
        """Asks the map what stands behind the sign she is on, by what it was read as most often."""
        self._ask_at = 0.0
        if one.key in self.asking or one.key in self.behind:
            return
        sign = signs.read(one.text) or self.read[one.key]
        self.read[one.key] = sign
        self.asking.add(one.key)
        self.asked[one.key] = one.text
        quiet.start(threading.Thread(target=self._look_up, args=(one.key, sign, self.where if self.placed else None, self.land), name="aurelia-video-sign", daemon=True))

    def _look_up(self, key: str, sign: signs.Sign, where: Optional[Where], land: str) -> None:
        found = None
        try:
            snapshot = self.research.sightings.look_into(key)       # read again from its best view, translated and looked for, whether it is in sight still or not
            if snapshot is not None:
                found = snapshot.found
            elif sign.kind in (signs.BUILDING, signs.STREET):
                found = premises.find(sign.text.title() if sign.text.isupper() else sign.text, (where.lat, where.lon) if where else None, land or (where.country if where else ""),
                                      ask=self.research.scholar.lookup._web)
        except Exception:
            log.exception("Looking up a sign failed")
        self._found.emit(key, found)

    def _tells_where(self, found: premises.Premises, one: Any = None) -> bool:
        """Whether one sign alone says where the video was filmed. The name of a village does not: signs point to places, and OGER on a
        truck was the end of a haulier's name, read by itself. A short word by itself is too little as well."""
        if not (found.lat or found.lon) or found.others or _A_PLACE.search(found.kind or ""):
            return False
        said = flat(one.text if one is not None else found.name)
        if len(flat(found.name)) < 8 and " " not in found.name.strip():
            return False
        with self.research.sightings.album.lock:
            others = [flat(other.text) for other in self.research.sightings.album.all if other is not one and other.text]
        return not any(said and said in other and len(other) > len(said) for other in others)

    def _came(self, key: str, found: Optional[premises.Premises]) -> None:
        self.asking.discard(key)
        self.behind[key] = found
        if found is not None and not self.placed and self._tells_where(found, self.research.sightings.album.of(key)):
            self._placed.emit(Where(found.town or found.name, found.lat, found.lon, found.country, f"{found.name} is there, and nowhere else by that name", exact=True))
        if key == self.on:
            self._show(key, found)

    def _settled(self) -> None:
        """The shops she found stand together in one street only: these are the branches it was, and there the camera went."""
        sightings, where = self.research.sightings, self.where
        chosen = []
        for key, found in list(self.behind.items()):
            one = sightings.album.of(key)
            if one is None or one.found is None:
                continue
            if found is None or (found.lat, found.lon) != (one.found.lat, one.found.lon):
                self.behind[key] = one.found
        with sightings.album.lock:
            chosen = [one.found for one in sightings.album.all if one.found is not None and one.title in sightings.agree]
        if where is None or not chosen or where.exact and where.how != TITLE_SAYS and not where.street:
            return self._put_place()
        lat, lon = sum(one.lat for one in chosen) / len(chosen), sum(one.lon for one in chosen) / len(chosen)
        town = where.town or where.name
        self.where = replace(where, name=f"{sightings.street}, {town}" if sightings.street else town, town=town, lat=lat, lon=lon, exact=True, street=True,
                             how=f"{', '.join(sightings.agree[:-1])} and {sightings.agree[-1]} stand close together there, and nowhere else in {town} on the map")
        self._put_place()

    def _show(self, key: str, found: Optional[premises.Premises]) -> None:
        sign = self.read.get(key)
        one = self.research.follower.finds.all.get(key) or (self._kept if self._kept is not None and self._kept.key == key else None)
        if sign is None or one is None:
            return
        rows = {"It says": sign.text[:80], **{label: value for label, value in sign.rows.items() if label not in ("Street",)}}
        beside = [other.text for other in self.research.follower.finds.shown if other is not one and other.kind == SIGN and one_board(one.box, other.box)]
        kind = sign.rows.get("It is a", "") or {signs.STREET: "street name", signs.ROAD: "road sign"}.get(sign.kind, "lettering")
        if found is not None:
            rows = {"It says": sign.text[:80], **found.rows()}
            kind = found.kind or kind
        elif sign.kind == signs.BUILDING and self.research.scholar.online:
            rows["On the map"] = "nothing by this name near here" if self.placed else "not looked for: I do not know yet where this is"
        snapshot = self.research.sightings.album.of(key)
        if snapshot is not None and snapshot.english:
            rows = {"It says": rows.pop("It says"), "In English": snapshot.english[:110], **rows, "Language": snapshot.language}
        if beside:
            rows = {"It says": rows.pop("It says"), "Under it": " · ".join(beside)[:80], **rows}
        one.note = kind.upper()[:22]
        if found is None and not (snapshot is not None and snapshot.english) and sign.kind == signs.BUILDING and not any(label != "Find it on a map" for label, _ in sign.links) and not self.by_hand and self.research.scholar.online:
            # What it says stands in the picture, and more is not known: that is no window. The next sign has its turn.
            self.research.record.add("sign passed over", text=sign.text)
            self._empty = (key, sign.text)          # the pointer may rest there on: it is not taken again until more of it is read
            self._let_go()
            return
        story = Story(SIGN_STORY, sign.text[:60], ttl_seconds=45)
        story.entity("sign", "SIGN", "generic", (found.name if found else sign.text)[:60], rows, subtitle=kind,
                     tags=["© OpenStreetMap contributors"] if found else [], slot="secondary_right")
        if found is not None and (found.lat or found.lon) and self.where is not None:
            self._put_place()                       # on the map of the street that is up already
        elif found is not None and (found.lat or found.lon):
            story.map("spot", "WHERE IT IS", [{"id": "p0", "lat": found.lat, "lon": found.lon, "label": found.name[:40], "severity": "info"}], region=", ".join(filter(None, (found.town, country_name(found.country) if found.country else ""))), slot="secondary_right")
        links = [(label, address) for label, address in [*([("Its site", found.site)] if found and found.site else []), *sign.links][:3]]
        self.links = {f"link{n}": address for n, (_, address) in enumerate(links)}
        if links:
            story.actions("do", "GO FURTHER", {f"link{n}": label[:40] for n, (label, _) in enumerate(links)}, slot="secondary_right")
        self._with_picture(story, snapshot)
        self.host._on_scene(story.build())
        self.host.manager.open_all(SIGN_STORY)
        self.shown_at = time.monotonic()
        self.host.sounds.play("found")
        self.research.record.add("sign shown", text=sign.text, rows=rows)

    @staticmethod
    def _with_picture(story: Story, snapshot: Any) -> None:
        if snapshot is not None and snapshot.best is not None:
            snapshot.shown = True
            story.image("seen", "AS SEEN", snapshot.text[:110], jpeg(snapshot), kind="jpeg", slot="secondary_right")

    # -- what has gone out of sight and is known by now
    def _late(self, now: float) -> None:
        """A sign that went by faster than it could be looked up: its window comes when it is known, from the snapshot of it."""
        if self.late is not None:
            if now - self._late_at > LATE_S or self.on is not None or self.thing is not None:
                self._drop_late()
            return
        if self.on is not None or self.thing is not None or now < self._late_next:
            return
        album = self.research.sightings.album
        trace = self.host.features.all.get("trace")          # an aircraft has its own card there
        waiting = [one for one in (*album.known(SHOT_SIGN), *(() if trace is not None and trace.on else album.known(CALLSIGN))) if one.done and one.told and not one.shown and now - one.last < 90.0]
        if not waiting:
            return
        one = max(waiting, key=lambda s: (s.kind == CALLSIGN, s.found is not None, s.last))
        one.shown, self.late, self._late_at = True, one, now
        found, rows = one.found, rows_of(one)
        story = Story(SIGN_STORY, one.title[:60], ttl_seconds=45)
        story.entity("sign", "AIRCRAFT" if one.kind == CALLSIGN else "SIGN", "generic", one.title[:60], rows, subtitle=((found.kind if found else one.name) or "lettering")[:60],
                     tags=["© OpenStreetMap contributors"] if found else [], slot="secondary_right")
        self._with_picture(story, one)
        self.links = {}
        if found is not None and found.site:
            self.links = {"link0": found.site}
            story.actions("do", "GO FURTHER", {"link0": "Its site"}, slot="secondary_right")
        if one.spot is not None:                # an aircraft that may be followed: where it is now
            story.map("spot", "WHERE IT IS NOW", [{"id": "p0", "lat": one.spot[0], "lon": one.spot[1], "label": one.text, "severity": "info"}], slot="secondary_right")
            if one.globe:
                self.links = {"link0": one.globe}
                story.actions("do", "GO FURTHER", {"link0": "Follow it in God's Eye View"}, slot="secondary_right")
        self.host._on_scene(story.build())
        self.host.manager.open_all(SIGN_STORY)
        self.host.sounds.play("found")
        if found is not None and (found.lat or found.lon):
            self.behind.setdefault(next(iter(one.keys), one.text), found)
            if self.where is not None:
                self._put_place()
            elif self._tells_where(found, one):
                self._placed.emit(Where(found.town or found.name, found.lat, found.lon, found.country, f"{found.name} is there, and nowhere else by that name", exact=True))
        self.research.record.add("sign shown", text=one.text, rows=rows, late=True)

    def _drop_late(self) -> None:
        if self.late is None:
            return
        self.late, self._late_next = None, time.monotonic() + 0.6
        if (there := self.host.manager.stories.get(SIGN_STORY)) is not None and there.state == "open":
            self.host._back.emit(SIGN_STORY)

    def _scroll(self, by: float) -> None:
        story = self.host.manager.stories.get(SIGN_STORY)
        for frame in (story.frames.values() if story is not None else ()):
            content = getattr(frame, "content", None)
            if content is not None and hasattr(content, "scroll_to") and content.reach() > 0:
                content.scroll_to(min(by, content.reach()))

    def _let_go(self) -> None:
        if self.on is None:
            return
        one = self.research.follower.finds.all.get(self.on)
        if one is not None:
            one.held, one.note, one.beside = False, "", one.note
        self.done[self.on] = time.monotonic()
        if one is not None:                         # the other lines of the same board are done with it
            for other in self.research.follower.finds.shown:
                if other.kind == SIGN and other is not one and one_board(one.box, other.box):
                    self.done[other.key] = time.monotonic()
        self.on, self.shown_at, self._kept, self.left_at = None, 0.0, None, 0.0
        self.research.sightings.first = ""
        if (there := self.host.manager.stories.get(SIGN_STORY)) is not None and there.state == "open":
            self.host._back.emit(SIGN_STORY)        # what was up about it comes down with it

    # -- where the street is
    def _hunch(self) -> None:
        """The country the street looks like, when she has the eye for it: by that the names on its signs are searched."""
        try:
            held = self.research.follower._newest
            if held is None:
                return
            name, chance = self.research.proof.whereabouts.in_passing(held[1])
            code = next((code for code, said in places._countries().items() if said == name), "")
            if code and chance >= 60 and not self.land:
                self.land = code
                self.research.record.add("video looks like", country=name, chance=chance)
        except Exception:
            log.exception("The country of a video was not guessed")

    def _work_out_where(self) -> None:
        names = [sign.text.title() if sign.text.isupper() else sign.text for sign in self.read.values() if sign.kind in (signs.STREET, signs.BUILDING) and not tongues.ordinary(sign.text)][:5]
        names = [name for name in names if not consensus.known(name)]       # "Coast" and "Guard", read one after the other, are to be found side by side in many a town
        names = [name for name in names if not any(name != other and re.search(rf"\b{re.escape(name)}\b", other, re.IGNORECASE) for other in names)]     # "Guard" is "Coast Guard" again, and no second witness
        if len(names) < 2 or not self.land or not self.research.scholar.online:
            return
        self._placing = True

        def work() -> None:
            from ..mind import spot
            try:
                met = spot.meet(spot.candidates(names, self.land, self.research.scholar.lookup._web))
                if met is not None and len(met.names) >= 2 and not met.others:
                    near = places.nearest(met.lat, met.lon)
                    self._placed.emit(Where(near.name if near else " and ".join(met.names[:2]), met.lat, met.lon, self.land, f"{' and '.join(met.names[:2])} stand side by side there", exact=True))
            except Exception:
                log.exception("Working out where a video is failed")
            finally:
                self._placing = False
        quiet.start(threading.Thread(target=work, name="aurelia-video-where", daemon=True))

    def _place_known(self, where: Where) -> None:
        if self.placed or self.where is not None and where.wide:
            return
        self.where = where
        self.research.record.add("video placed", place=where.name, how=where.how, lat=round(where.lat, 4), lon=round(where.lon, 4))
        self._put_place()
        self.research.proof.earth.warm()           # in case the globe is asked for: it opens at once then
        if self.research.scholar.online and not where.wide:       # what is new in a whole country has nothing to do with the street in the video
            quiet.start(threading.Thread(target=self._fetch_news, args=(premises.bare_name(where.name),), name="aurelia-video-news", daemon=True))

    def _fetch_news(self, town: str) -> None:
        try:
            room = self.research.proof.desk.room
            reports = room.about([town], town, most=4)
            self._news.emit([(r.article.title[:110], r.outlet, r.article.at) for r in reports if town.lower() in r.article.whole[:len(r.article.title) + 300].lower()][:4])     # named far down, it is news about somewhere else
        except Exception:
            log.exception("The news of a place was not had")

    def _news_came(self, headlines: list) -> None:
        self.headlines = headlines
        if self.where is not None and headlines:
            self._put_place()

    def _sky(self) -> None:
        try:
            where = self.where
            flying = self.research.scholar.lookup.skies.near(where.lat, where.lon, 60) if where else []
            from ..mind.skies import called
            self.flying = [f"{one.call or one.number or 'an aircraft'}{f', {called(one.kind)}' if one.kind else ''}{f', {round(one.feet / 100) * 100:,} ft' if one.feet else ''}" for one in flying if one.public][:4]
            self._news.emit(self.headlines)
        except Exception:
            log.exception("The sky over a place was not had")

    def _put_place(self) -> None:
        where = self.where
        if where is None or not self.research.follower.on:
            return
        land = country_name(where.country) if where.country and not where.wide else ""
        story = Story(PLACE_STORY, where.name[:60], ttl_seconds=600)
        spots = [(where.lat, where.lon, where.name[:40]), *((f.lat, f.lon, f.name[:30]) for f in self.behind.values() if f is not None and (f.lat or f.lon))][:8]
        story.map("map", "WHERE THIS IS", [{"id": f"p{n}", "lat": lat, "lon": lon, "label": label, "severity": "info" if n == 0 else "neutral",
                                                **({"radius_km": COUNTRY_KM} if n == 0 and where.wide else {})} for n, (lat, lon, label) in enumerate(spots)],       # no street map of a town nobody named
                  region=f"{where.name}. Which town, I do not know" if where.wide else ", ".join(filter(None, (where.name, land))), slot="primary_left")
        story.actions("go", "GO THERE", {"globe": "Stand there on the globe", "report": "Field report"}, slot="primary_left")
        if where.how != TITLE_SAYS:             # the name stands under the map: only what she worked out herself is explained
            story.entity("place", "HOW I KNOW", "generic", where.name[:60], {"Because": where.how}, slot="primary_left")
        if self.headlines:
            story.timeline("news", f"NEWS FROM {where.name.upper()[:30]}", [{"id": f"n{n}", "ts": outlet[:40] or "news", "label": title} for n, (title, outlet, _) in enumerate(self.headlines)], slot="primary_left")
        if self.flying:
            story.entity("sky", "IN THE AIR THERE NOW", "generic", f"{len(self.flying)} over {where.name}"[:60], {str(n + 1): line for n, line in enumerate(self.flying)},
                         subtitle="now, and not when this was filmed", slot="primary_left")
        self.host._on_scene(story.build())
        self.host.manager.open_all(PLACE_STORY)
