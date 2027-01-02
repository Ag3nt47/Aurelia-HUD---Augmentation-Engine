"""Every sign, vehicle and aircraft number that comes into a playing video gets a quick snapshot, and is looked into from
that in the background: also when it has long gone out of the picture.

Two threads do the work, one for what is written and one for what drives, so that neither waits for the other. What came out
stands in one list at the left, each with its snapshot. The signs' windows at the right are ``ambient``'s, which asks here.
"""

from __future__ import annotations

import logging
import os
import threading
import re
import time
from typing import Any, Callable, Iterable, Optional

from PySide6.QtCore import QObject, QPointF, Signal
from PySide6.QtGui import QImage

from .. import quiet
from ..mind import closer, consensus, lettering, premises, registered, scripts, signs, tails, vehicles
from ..mind import eyes as sight
from ..mind.eyes import PEOPLE
from ..mind.lookup import COMPANY, PRIVATE, UNSHOWN
from ..mind.nets import SURE, Written
from ..mind.places import country_name
from ..mind.sightings import CALLSIGN, SIGN, VEHICLE, Album, Sighting, alike, everyday, flat, garbled
from ..mind.tongues import Translator
from ..spatial.storyteller import Story
from .follow import BOXES_FIRST_S
from .scan import Row, ScanPanel

log = logging.getLogger("aurelia.hud")
TITLE = "Seen on the way"
LOOSE = "loose"
VEHICLES = {"car", "truck", "bus", "train", "motorcycle", "boat", "airplane", "van", "tram", "helicopter"}
LEAST_SIDE = 44                 # a vehicle smaller than this in the video's own pixels tells nothing
ALOFT = {"airplane", "helicopter"}
TAG_TALL = 26                   # pixels: her tags are no taller than this, the line on a tram that is near is
AGAIN_EVERY_S, AGAIN_MOST = 1.4, 14       # so often, and so many times, what stands on the vehicle that has the scan card is read from how it looks just then
ROOM = 0.7                      # the kept pictures are gone through only while no more of the processor than this is in use
TWO_FROM = 4            # cores: from here on two pictures are read side by side while nothing plays
AFTER_S = 300.0                 # and for so long after their video is over
WIDEST_VIEW, WIDEST_ALOFT = 960, 1600       # a view is kept no larger than this: what is painted on an aircraft is small, and all there is of it is wanted


SAME_STILL_S, SAME_MOVING_S = 30.0, 1.0       # a vehicle that comes back in the same place within so long is the same one


def _overlap(one: tuple, other: tuple) -> float:
    """How much two boxes share of what they cover together, from 0 to 1."""
    (x, y, w, h), (a, b, c, d) = one, other
    both = max(0.0, min(x + w, a + c) - max(x, a)) * max(0.0, min(y + h, b + d) - max(y, b))
    return both / max(w * h + c * d - both, 1e-6)


class Sightings(QObject):
    changed = Signal()
    ready = Signal(object)              # one is looked into: on whichever thread it was
    settled = Signal()                  # the shops she found agree on a street

    def __init__(self, research: Any) -> None:
        super().__init__(research)
        self.research, self.host = research, research.host
        self.album = Album()
        self.lettering = lettering.Lettering()          # all that is written, and on what: also what is no sign
        self.scripts = scripts.Letters(research.nets)
        self.translator = Translator(research.abilities, max(1, min(2, research.nets.threads)))
        self.street, self.agree = "", []        # where the shops she found all stand together, and which these are
        self._stood: dict[int, tuple[str, tuple, float]] = {}       # where each vehicle was last
        self.scanning = ""              # the vehicle that has the scan card: read again and again as it turns and comes nearer
        self._numbers: set[str] = set()         # what her tags say at the moment: each thing she follows has one
        self._scanned_at = 0.0
        self._fresh: Any = None         # how that one looks right now, until it was read
        self._again: dict[str, tuple[int, float]] = {}
        self.first = ""                 # the one she or the person is on now: it goes before all others
        self.panel = ScanPanel(self.host.manager.tokens, self.host.manager.tidy)
        self.panel.place, self.panel.foot = "left", 1
        self.host.manager.guests.append(self.panel)
        self._wake = threading.Condition()
        self._waits_since = 0.0
        self.moments = closer.Moments()         # pictures of what went by, to be gone through closely
        self.closely_now = 0                    # how many she is reading at this moment
        self._closer: Optional[threading.Thread] = None
        self._beside: Optional[threading.Thread] = None
        self._video, self._ended = 0, 0.0       # which video, and since when it is over
        self._run = 0
        self._about: dict[str, Any] = {}        # what is known of a make of car: asked for once
        self._pictures: dict[int, tuple[float, QImage]] = {}
        self.changed.connect(self.list_them)

    # -- from the follower's and the reader's side
    def begin(self, title: str, same: bool) -> None:
        if not same:
            self.album.clear()
            self.lettering.clear()
            self.scripts.clear()
            self.moments.clear()
            self.street, self.agree = "", []
            self.host._back.emit("aurelia-signs")       # the list that was asked for told of the video before
            self._video += 1
            self._again, self._fresh, self._stood = {}, None, {}
            self._pictures.clear()
        self._run += 1
        for able in ((SIGN, CALLSIGN), (VEHICLE,)):
            quiet.start(threading.Thread(target=self._work, args=(self._run, able), name=f"aurelia-look-into-{able[0]}", daemon=True))
        self._ended = 0.0
        if not quiet.under_way(self._closer):
            self._closer = threading.Thread(target=self._go_through, name="aurelia-look-closely", daemon=True)
            quiet.start(self._closer)
        if (os.cpu_count() or 1) >= TWO_FROM and not quiet.under_way(self._beside):
            self._beside = threading.Thread(target=self._go_through, args=(True,), name="aurelia-look-closely-too", daemon=True)
            quiet.start(self._beside)

    def _calm(self) -> bool:
        """Whether nothing plays that a second reader could make stutter: the video is halted, or it is over and little else goes on."""
        return bool(self.research.follower.still or self._ended and quiet.busy() < ROOM)

    def _may(self) -> bool:
        """Whether she may go on with the kept pictures: while their video is followed, and for a while after."""
        return not self.host.ignoring and (not self._ended or time.monotonic() - self._ended < AFTER_S)

    def _boxes_wait(self) -> bool:
        """Whether lettering that is in the video right now has not been read yet: that comes before what has gone by. Not for ever."""
        targeting, now = self.research.follower.targeting, time.monotonic()
        if targeting is None or not targeting.targets.behind:
            self._waits_since = 0.0
            return False
        self._waits_since = self._waits_since or now
        if now - self._waits_since > 2 * BOXES_FIRST_S:
            self._waits_since = 0.0             # one old picture, and then the boxes again
            return False
        return True

    def _room(self) -> bool:
        """Waits until the processor has room. A video that plays, or a game, never waits for this: on a computer with four cores
        and no graphics card that means she catches up when the video is paused or over."""
        while self._may():
            if not self._ended and self._boxes_wait():
                time.sleep(0.3)
                continue
            if quiet.busy() < ROOM or self.research.follower.still:       # a video that is halted has nothing to stutter
                return True
            time.sleep(0.6)
        return False

    def _go_through(self, beside: bool = False) -> None:
        with quiet.turns.patient():             # two of these held up the tram that stood there for 25 s
            self._through(beside)

    def _through(self, beside: bool) -> None:
        """The kept pictures one after the other, each closely. What is found goes the same way as what the quick look finds.
        ``beside``: a second reader next to the first, while nothing plays. Two at a time took 2.3 s for each picture, one after the
        other 3.8 s, and the same was read."""
        while not self._ended or self._may() and len(self.moments):
            moment = self.moments.next() if self._may() and (self._ended or not self._boxes_wait()) and (not beside or self._calm()) and self.research.abilities.has("reader") else None
            if moment is None:
                with self._wake:
                    self._wake.wait(0.8)
                continue
            video, began = self._video, time.monotonic()
            with self._wake:
                self.closely_now += 1
            self.changed.emit()
            try:
                picture, boxes = moment.picture(), []
                vehicles_only = bool(moment.near) and moment.glimpse       # the rest of this picture has its turn when it is gone through
                if vehicles_only:
                    for carrier, written in closer.on_vehicles(self.research.nets, picture, moment.carriers, self.letters(), self.research.abilities.has("reader_fine")):
                        if video == self._video and self._room():
                            self.read([one for one in written if (moment.theirs is None or not moment.theirs(one)) and not self.research.is_hers(one)], {}, picture, moment.at, moment.carriers)
                for written in () if vehicles_only else closer.pieces(self.research.nets, picture, self.letters(), lambda: video == self._video and self._room(), moment.only):
                    boxes += [one.box for one in written]
                    written = [one for one in written if (moment.theirs is None or not moment.theirs(one)) and not self.research.is_her_line(one.text)]
                    if written and video == self._video:
                        self.read(written, {}, picture, moment.at, moment.carriers)
                self.moments.had(moment, boxes, picture.shape[1], picture.shape[0])
            except Exception:
                log.exception("A kept picture could not be gone through")
            log.info("a kept picture took %.1f s; %d more to read, %d let go; %d signs so far", time.monotonic() - began, len(self.moments), self.moments.dropped, len(self.album.known(SIGN)))
            with self._wake:
                self.closely_now -= 1
            self.changed.emit()
        self.moments.clear()

    def tell(self) -> None:
        """What signs did you see: all of them, and what she has not gone through yet."""
        found = [one for one in self.album.known(SIGN) if one.sure and one.text]
        left = self.to_read
        still = f" I still have {left} picture{'s' if left != 1 else ''} to go through closely, so there may be more." if left else ""
        others = lettering.lines(self._written_on_vehicles(), self.lettering.by_themselves())
        if not found and not others:
            return self.host.say("No signs so far." + still)
        many = f"{len(found) or 'No'} sign{'s' if len(found) != 1 else ''}"
        story = Story("aurelia-signs", "Signs in this video", ttl_seconds=600)
        story.card("signs", "table", f"{many} in this video", {"columns": ["It says", "In English, or what it is"],
                   "rows": [[one.text[:80], (one.english or getattr(one.found, "kind", "") or everyday(one.text) or "")[:90]] for one in found[-30:]] + others[-12:]}, slot="primary_left")
        self.host._scene.emit(story.build())
        by = sorted({one.by for one in found if one.by})
        helped = sum(bool(one.by) for one in found)
        on = len(others) - bool(self.lettering.by_themselves())
        beside = f" The list also has what is written on {'one vehicle' if on == 1 else f'{on} vehicles'}." if on else " The list also has numbers and letters that stand by themselves." if others else ""
        self.host.say(f"{many}.{beside}{f' {helped} of them {by[0]} read for me.' if by else ''}{still}")


    @property
    def to_read(self) -> int:
        """How many pictures she has not gone through closely yet: she knows what she may still have missed."""
        return self.moments.left + self.closely_now

    @property
    def unseen(self) -> int:
        """How many stretches of the video she had no look at so far, for want of time."""
        return self.moments.unseen + self.closely_now

    def keep(self, picture: Any, at: float, theirs: Optional[Callable[[Any], bool]] = None) -> None:
        """A picture of what goes by, kept to be read when there is time. On a slow computer one reading takes many seconds, and
        what passed meanwhile would never have been looked at."""
        self.moments.offer(picture, at, self._carriers(), theirs)
        self.moments.settle()

    def end(self) -> None:
        self._run += 1
        self.moments.settle()
        self._ended = time.monotonic()
        with self._wake:
            self._wake.notify_all()
        self.panel.clear()

    def letters(self) -> str:
        """The other reader for the letters of the country the video is in, or for those she sees and cannot read, fetched when it is first of use. "" for none."""
        return self.scripts.ask(self.land(), self.research.ambient.title or "")

    def land(self) -> str:
        ambient = self.research.ambient
        return (ambient.where.country if ambient.where is not None else "") or ambient.land

    def read(self, written: list[Any], keys: dict[int, str], picture: Any, at: float, carriers: Optional[list] = None,
             theirs: Optional[Callable[[Any], bool]] = None, keep: bool = True) -> None:
        """On the reader's thread: all lettering in one picture that is of the street, and what each piece is followed by."""
        height, width = picture.shape[:2]
        if carriers is None:                    # the quick look: this picture is kept too, for a closer one
            carriers = self._carriers()
            if keep:                            # no other program's window lay over the video
                self.moments.offer(picture, at, carriers, theirs)
        written = [one for one in written if not self._a_tag(one, picture) and not _LABEL.search(one.text.strip()) and not self._of_the_page(one.text)]
        written, touched = self.lettering.sort_out(written, carriers, at)       # what stands on a tram or an aircraft is told of that
        for number in touched:
            self._written_on(number)
        people = [box for name, box in self._followed() if name.lower() in PEOPLE]
        for board in signs.whole(written):
            pieces = [one for row in board for one in row]
            lines = [lettering.maker(" ".join(one.text for one in row)) for row in board]
            left, top = min(p.box[0] for p in pieces), min(p.box[1] for p in pieces)
            right, bottom = max(p.box[0] + p.box[2] for p in pieces), max(p.box[1] + p.box[3] for p in pieces)
            score, tall = sum(p.score for p in pieces) / len(pieces), max(p.size[1] for p in pieces)
            if makers_mark(" ".join(lines), (left + right) / 2 / width, (top + bottom) / 2 / height, tall / height):
                continue
            if len(lines) == 1 and self._tail_read(lines[0], score, ((left + right) / 2, (top + bottom) / 2), (right - left, tall), carriers, at):
                continue
            if re.fullmatch(r"\W*[A-Z0-9 ·.-]{5,11}\W*", " ".join(lines)) and lettering.is_plate(" ".join(lines)) and lettering.by_a_road(carriers):
                continue                        # a number plate, whose car went on while it was read: nowhere is it kept
            if not any(signs.read(line) for line in [*lines, " ".join(lines)]) and not any(self.translator_knows(line) or everyday(line) for line in lines):
                for one in pieces:              # no sign, and written there all the same: a platform's number, a line, three letters
                    self.lettering.by_itself(one, at)
                continue
            for one in pieces:
                if signs.figure(one.text):      # the number beside a name: a house, a bus stop's lines
                    self.lettering.by_itself(one, at)
            if garbled(" ".join(lines)) or re.search(r"[|→←↑↓⇒]", " ".join(lines)) and not re.search(r"[^\W\d_]{4,}", " ".join(lines)):
                continue
            room = 0.35 * tall
            view = picture[max(0, int(top - room)):min(height, int(bottom + room)), max(0, int(left - room)):min(width, int(right + room))].copy()
            cut = left < 4 or top < 4 or right > width - 4 or bottom > height - 4 or self._under_a_window(picture, left, top, right, bottom)      # by the edge: not the view to keep
            sign = self.album.sign(lines, [keys.get(id(p), "") for p in pieces], view, at, score, tall * (0.45 if cut else 1.0), cut=cut)
            if sign is not None and not sign.private:
                sign.private = any(min(right, x + w) - max(left, x) > 0.2 * (right - left) and min(bottom, y + h) - max(top, y) > 0.2 * (bottom - top) for x, y, w, h in people)
        self.album.forget_marks([one.text for one in list(self.research.follower.finds.laid_over)])
        with self._wake:
            self._wake.notify_all()

    def translator_knows(self, line: str) -> bool:
        from ..mind.tongues import by_table
        return bool(by_table(line))

    @staticmethod
    def _under_a_window(picture: Any, left: float, top: float, right: float, bottom: float) -> bool:
        """Whether the lettering runs into one of her own windows, which are blacked out: half of "SHERPANI" is no word."""
        down = slice(max(0, int(top)), max(1, int(bottom)))
        for x in (left, right):
            strip = picture[down, max(0, int(x) - 10):int(x) + 10]
            if strip.size and strip.shape[1] >= 8 and strip[:, :3].any() != strip[:, -3:].any():
                return True
        return False

    def _of_the_page(self, text: str) -> bool:
        """The name of the browser's page, or the end of it, as it stands on her own label or in a tab: "in Berlin, Germany - video"."""
        said = re.findall(r"\w+", text.lower())
        page = re.findall(r"\w+", (self.research.ambient.title or "").lower())
        return len(said) >= 3 and bool(_PAGES.intersection(said)) and any(page[n:n + len(said)] == said for n in range(len(page)))

    def _a_tag(self, one: Any, picture: Any) -> bool:
        """The small number on one of her own boxes, where her windows are in the picture."""
        said = one.text.strip()
        return said.isdigit() and one.size[1] <= 0.024 * picture.shape[0] and any(track.number == int(said) for track in list(self.research.follower.tracker.tracks))

    def _carriers(self) -> list[tuple[str, tuple, int]]:
        """The vehicles in the picture now: what they are called, where they are in the video's own pixels, and their numbers."""
        follower = self.research.follower
        up = 1 / max(1e-6, follower._scale)
        return [(t.name, tuple(v * up for v in t.box), t.number) for t in list(follower.tracker.shown) if not t.lost and t.name.lower() in VEHICLES]

    def _aloft(self, at: float) -> list[Sighting]:
        """The aircraft that were in the video about then."""
        with self.album.lock:
            return [one for one in self.album.known(VEHICLE) if not one.nothing and one.first - AROUND_S <= at <= one.last + AROUND_S
                    and one.text.lower().split()[-1:] and one.text.lower().split()[-1] in {"airplane", "plane", "aircraft", "helicopter", "jet"}]

    def _tail_read(self, text: str, score: float, middle: tuple, size: tuple, carriers: list, at: float) -> bool:
        """Whether this is an aircraft's number, where the box around the aircraft was not over it. It is put down for that aircraft, and is no sign."""
        said = tails.alone(text)
        if not said or not (tails.number(said) or self._aloft(at)):
            return False
        piece = Written(said, score, middle, size, 0.0)
        plane = self._whose(piece, carriers, at)
        if plane is None:
            self.lettering.by_itself(piece, at)
        elif self.lettering.on_vehicle(*plane, [piece], at):
            self._written_on(plane[0])
        return True

    def _whose(self, one: Any, carriers: list, at: float) -> Optional[tuple[int, str]]:
        """The aircraft a number belongs to that stands beside its box, or was read while the box was lost: its number with the follower,
        and what it is. None when there are several it could be."""
        x, y = one.middle
        near = []
        for name, (left, top, w, h), number in carriers:
            kind = name.lower().split()[-1] if name else ""
            if kind in lettering.ALOFT and left - 0.3 * w <= x <= left + 1.3 * w and top - 0.3 * h <= y <= top + 1.3 * h:
                near.append((number, kind))
        if len(near) == 1:
            return near[0]
        planes = self._aloft(at) if not near else []
        if len(planes) != 1:
            return None
        return max(int(key[1:]) for key in planes[0].keys if key[1:].isdigit()), "helicopter" if "helicopter" in planes[0].text.lower() else "airplane"

    def _written_on(self, number: int) -> None:
        """Something new was read on a vehicle: it goes into its line, and an aircraft's number is looked up."""
        with self.album.lock:
            one = self.album.of(f"v{number}")
            if one is None:
                return
            rows = self.lettering.rows(number)
            tail = "" if one.tail else self.lettering.tail(number)
            if rows == one.written and not tail:
                return
            one.written = rows
            self.research.record.add("written on", on=one.title, rows=rows, number=tail)
            if tail and one.views:
                one.tail = tail
                self._number(one, one.views[0][1])
        self._told(one)
        self.changed.emit()

    def numbered(self, track: int, tail: str) -> None:
        """The aircraft's number as the lock-on read it, whole and in one piece: it is the aircraft's, also where the pictures kept of it were too small."""
        with self.album.lock:
            one = self.album.of(f"v{track}")
            if one is None or one.tail or not one.views:
                return
            one.tail = tail
            self.research.record.add("written on", on=one.title, rows=one.written, number=tail)
            self._number(one, one.views[0][1])
        self._told(one)
        self.changed.emit()

    def _number(self, one: Sighting, picture: Any) -> Sighting:
        """An aircraft's number goes into the album. Another there that is this one with a sign of the state's mark misread: the one of
        them stays that is from the country this is in, or else the one that was read more often."""
        where = self.research.ambient.where
        land = country_name(where.country) if where is not None and where.country else ""

        def worth(number: str) -> tuple:
            return bool(land) and tails.state(number) == land, self.lettering.support(number)
        with self.album.lock:
            like = [s for s in self.album.all if s.kind == CALLSIGN and tails.one_misread(s.text, one.tail)]
            right = max([one.tail, *(s.text for s in like)], key=worth)
            wrong = {one.tail, *(s.text for s in like)} - {right}
            self.album.all[:] = [s for s in self.album.all if not (s.kind == CALLSIGN and s.text in wrong)]
            for plane in self.album.all:
                if plane.kind == VEHICLE and plane.tail in wrong:
                    plane.tail = right
                    plane.rows = {label: value for label, value in plane.rows.items() if label not in ("Number", "Owner", "Registered in", "Now")}
            one.tail = right
            return self.album.callsign(right, f"tail{right}", picture, one.last, one.views[0][0])

    def _written_on_vehicles(self) -> list[tuple[str, dict[str, str]]]:
        return [(one.title, one.written) for one in self.album.known(VEHICLE) if one.written and not one.nothing]

    def _followed(self) -> list[tuple[str, tuple]]:
        follower = self.research.follower
        up = 1 / max(1e-6, follower._scale)
        return [(t.name, tuple(v * up for v in t.box)) for t in list(follower.tracker.shown) if not t.lost]

    def passes(self, track: Any, full: Any, scale: float, at: float, words: str) -> None:
        """On the finder's thread: a vehicle is in this picture. The view is cut out only when it is among the best of it so far."""
        if track.name.lower() not in VEHICLES:
            return
        x, y, w, h = (v / scale for v in track.box)
        carries, its = track.name.lower() in lettering.CARRIERS, f"v{track.number}" == self.scanning
        self._scanned_at = at if its else self._scanned_at
        # The one that has the card; and when that is not in the picture, the next tram or bus: its line may be there for three seconds.
        again = carries and self._fresh is None and (its or track.name.lower() in lettering.ON_RAILS | {"bus"} and at - self._scanned_at > 1.0)
        self._carry_on(track, at)
        self.album.there(track.number, at)
        wanted = self.album.wants_view(track.number, w * h)
        if min(w, h) < LEAST_SIDE or not (again or wanted):
            return
        height, width = full.shape[:2]
        whole = x > 2 and y > 2 and x + w < width - 2 and y + h < height - 2
        side = 0.04 * max(w, h)
        left, top = max(0, int(x - side)), max(0, int(y - side))
        view = full[top:min(height, int(y + h + side)), left:min(width, int(x + w + side)), ::-1].copy()
        if min(view.shape[:2]) >= 24:
            self._without_tags(view, left, top, at)
            import cv2
            small = (WIDEST_ALOFT if track.name.lower() in lettering.CARRIERS else WIDEST_VIEW) / max(view.shape[:2])
            view = cv2.resize(view, None, fx=small, fy=small, interpolation=cv2.INTER_AREA) if small < 1 else view
            if again:
                self._fresh = (track.number, track.name.lower(), view, at)
            self._numbers = {str(t.number) for t in list(self.research.follower.tracker.shown)}
            if wanted:
                self.album.vehicle(track.number, words, track.colour, view, at, w * h, whole)

    def _carry_on(self, track: Any, at: float) -> None:
        """A vehicle that was lost for a moment comes back under a new number, and often as another kind: the ship that lies there is a
        "boat" and then a "cruise ship". In the same place it is the same one, for long when the picture stands still."""
        if track.number not in self._stood:
            follower = self.research.follower
            shown = {other.number for other in list(follower.tracker.shown) if other.number != track.number}
            still = bool(getattr(follower, "still", False))
            for number, (name, box, last) in sorted(self._stood.items(), key=lambda kept: -kept[1][2]):
                if number not in shown and at - last < (SAME_STILL_S if still else SAME_MOVING_S) and (still or name == track.name.lower()) and _overlap(box, track.box) > 0.6:
                    self.album.same(track.number, number)
                    break
        self._stood[track.number] = (track.name.lower(), tuple(track.box), at)
        if len(self._stood) > 60:
            del self._stood[min(self._stood, key=lambda number: self._stood[number][2])]

    def _without_tags(self, view: Any, left: int, top: int, taken: Optional[float] = None) -> None:
        """Her own tags are taken out of a view, where they could not be kept out of the picture: "17 red tram" is no line 17. They get
        the colour of what is around them, so that the view can still be looked at."""
        follower = self.research.follower
        area = getattr(follower, "area", None)
        if area is None or follower.unseen is not None:
            return
        tall, wide = view.shape[:2]
        for a, b, c, d in follower.tags_lately(taken):
            x0, y0 = int(a - area[0] - left), int(b - area[1] - top)
            x1, y1 = min(wide, x0 + int(c)), min(tall, y0 + int(d))
            x0, y0 = max(0, x0), max(0, y0)
            if x1 - x0 < 2 or y1 - y0 < 2:
                continue
            around = view[max(0, y0 - 4):min(tall, y1 + 4), max(0, x0 - 4):min(wide, x1 + 4)].reshape(-1, 3)
            edge = [view[row, x0:x1] for row, there in ((y0 - 1, y0 > 0), (y1, y1 < tall)) if there]
            view[y0:y1, x0:x1] = sum(line.astype(float) for line in edge) / len(edge) if edge else around.mean(axis=0)

    # -- looking into them
    def _work(self, run: int, able: tuple[str, ...]) -> None:
        while run == self._run:
            if VEHICLE in able:
                try:
                    self._read_again()
                except Exception:
                    log.exception("What stands on the scanned vehicle could not be read again")
            one = None if self.host.ignoring else self.album.next(time.monotonic(), able, self.first)
            if one is None:
                self.translator.rest()
                with self._wake:
                    self._wake.wait(0.35)
                continue
            self._finish(one)

    def look_into(self, key: str) -> Optional[Sighting]:
        """The one followed by this key, looked into by now or on this thread. None when no snapshot of it was taken."""
        one = self.album.of(key)
        if one is None:
            return None
        ends = time.monotonic() + 12
        while one.busy and time.monotonic() < ends:
            time.sleep(0.05)
        if not one.done and not one.busy:
            with self.album.lock:
                one.busy, one.tries = True, one.tries + 1
                one.looked = one.views[0][0] if one.views else 0.0
            self._finish(one)
        return one

    def _finish(self, one: Sighting) -> None:
        wait = False
        try:
            wait = self._vehicle(one) if one.kind == VEHICLE else self._callsign(one) if one.kind == CALLSIGN else self._sign(one)
        except Exception:
            log.exception("A snapshot could not be looked into")
        self.album.finish(one, time.monotonic(), bool(wait))
        no_sign = one.kind == SIGN and one.nothing
        self.research.record.add("snapshot", sort="no sign" if no_sign else one.kind, text=one.text, name=one.title, english=one.english, chance=one.chance, tries=one.tries,
                                 found=getattr(one.found, "kind", "") if one.found is not None else "")
        self.changed.emit()
        if one.done and not no_sign:
            self.ready.emit(one)

    def _sign(self, one: Sighting) -> bool:
        """Read once more from its best views, larger than it stood in the picture; then translated; then looked for on the map."""
        research, letters = self.research, self.letters()
        doubtful = not one.fixed and max((good for lines, (_, good) in one.said.items() if lines == one.lines), default=0.0) < SURE
        fine = doubtful and research.abilities.want("reader_fine")
        board = closely(research.nets, one, letters, fine)
        if board is not None:
            self.album.sign(board[0], one.keys, None, one.last, board[1], 0.0, one.kind, one if fine or board[1] >= SURE else None)
        with self.album.lock:
            planes = [s.text for s in self.album.all if s.kind == CALLSIGN]
        if any(tails.piece_of(one.text, plane) for plane in planes):
            one.nothing = True                  # the same number once more, half of it or with a sign misread
            return False
        if len(one.lines) == 1 and self._tail_read(one.text, board[1] if board is not None else 0.8, (0.0, 0.0), (10.0, 10.0), [], one.last):
            one.nothing = True                  # hazy it was a word, and closely it is the number of an aircraft
            with self.album.lock:
                self.album.all[:] = [s for s in self.album.all if s is not one]
            return False
        land, wait = self.land(), doubtful and not fine and "reader_fine" in research.abilities.getting
        if one.text:
            read = max((good for lines, (_, good) in one.said.items() if lines == one.lines), default=0.0)
            said = self.translator.english(one.text, land, read=read)
            if said is None and len(one.lines) > 1:
                each = [self.translator.english(line, land, read=read) for line in one.lines]
                if any(each):
                    said = next(s for s in each if s)._replace(english=" · ".join(s.english if s else line for s, line in zip(each, one.lines)))
            if said is not None:
                one.english, one.language = said.english, said.language
            else:
                wait = wait or any(key.startswith("translate_") for key in list(research.abilities.getting))
        titled = set(re.findall(r"\w+", (research.ambient.title or "").lower()))
        # "be Berlin" in a video of Berlin is no shop of that name, and nor is a word of the page's title
        said_so = all(word in titled for word in re.findall(r"\w{3,}", one.text.lower()))
        if one.found is None and research.scholar.online and not everyday(one.text) and not said_so:
            where = research.ambient.where
            near = (where.lat, where.lon) if where is not None and not where.wide else None
            names = [one.text, *one.lines] if len(one.lines) > 1 else [one.text]
            for name in list(dict.fromkeys(names))[:3]:
                sort = signs.read(name)
                if sort is None or sort.kind not in (signs.BUILDING, signs.STREET):
                    continue
                if near is None and consensus.known(name.strip()):
                    continue                    # "GUARD", somewhere in the Philippines: one plain word finds something in every country
                one.found = premises.find(name.title() if name.isupper() else name, near, land, ask=research.scholar.lookup._web, whole=one.text)
                if one.found is not None:
                    self._which_branch(one)
                    break
        return wait

    def _which_branch(self, new: Sighting) -> None:
        """One more was found on the map: with the others it may tell which branch of each the camera went by, and so the street."""
        with self.album.lock:
            found = {id(one): one for one in self.album.known(SIGN) if one.found is not None}
            found[id(new)] = new
        where = self.research.ambient.where
        town = (where.town or where.name) if where is not None and not where.wide else ""
        chosen = premises.together({str(key): one.found for key, one in found.items()}, town)
        for key, shop in chosen.items():
            one = found[int(key)]
            if (shop.lat, shop.lon) != (one.found.lat, one.found.lon):
                shop.branches = one.found.branches
                one.found = shop
        if chosen:
            self.street = premises.their_street(chosen)
            self.agree = [found[int(key)].title for key in chosen]
            log.info("%s stand together%s", ", ".join(self.agree), f" on {self.street}" if self.street else "")
            self.settled.emit()

    def _callsign(self, one: Sighting) -> bool:
        """What the open networks and lists tell of an aircraft. One that belongs to a person is told by its type alone: that is seen to there."""
        one.rows = {"Registered in": state} if (state := tails.state(one.text)) else {}
        if self.research.scholar.online:
            found = self.research.scholar.lookup.aircraft(one.text)
            if found.facts:
                one.name = found.facts.get("Type", "")
                one.rows = dict(list(found.facts.items())[:6])
                self._known_by_number(one, found.facts)
            if found.facts.get("Owner") not in (None, PRIVATE, COMPANY) and found.facts.get("Now") != UNSHOWN and found.code:       # those who may be followed, as everywhere
                one.spot = next(((s["lat"], s["lon"]) for s in found.spots if s.get("label") == one.text), None)
                there = self.research.proof.earth.aircraft(found.code, one.spot)
                if there is not None:
                    one.spot, one.globe = there[1] or one.spot, there[2]
                    one.rows = {**one.rows, "God's Eye View": there[0]}
        return False

    def _known_by_number(self, one: Sighting, facts: dict[str, str]) -> None:
        """The register knows the type better than any eye: the aircraft itself is called by it from now on."""
        for plane in self.album.known(VEHICLE):
            if plane.tail == one.text and facts.get("Type"):
                plane.name, plane.chance = facts["Type"], 98
                plane.rows = plane.rows | {label: facts[label] for label in ("Owner", "Registered in", "Now") if label in facts}
                if flown := self._airline_by_register(plane):
                    plane.airline = flown
                self._told(plane)

    @staticmethod
    def _airline_by_register(plane: Sighting) -> str:
        """The airline the register gives, when that is one: a name that was read beside the aircraft may stand on the one behind it. A bank
        that owns it is no airline, and then the paint counts."""
        owner = plane.rows.get("Owner", "")
        return owner if owner and (tails.airline(owner) or tails.airlines_in(owner)) else ""

    def painted_on(self, track: int) -> dict[str, str]:
        """The number, the airline and whatever is known by them, of the aircraft the follower has under this number."""
        with self.album.lock:
            one = next((one for one in self.album.known(VEHICLE) if f"v{track}" in one.keys and (one.tail or one.airline or one.written)), None)
            number = next((n for n in self.album.known(CALLSIGN) if one is not None and one.tail and n.text == one.tail), None)
        if one is None:
            return {}
        rows = {**one.written, "Number": one.tail, "Airline": one.airline, "Type": one.name if vehicles.exact(one.name) else "", **one.rows, **(number.rows if number is not None else {})}
        return {label: value for label, value in rows.items() if value}

    def _told(self, one: Sighting) -> None:
        """What a vehicle was found to be stands on its tag over the video too."""
        name = one.name or one.kind_now
        for key in one.keys if name else ():
            self.research.follower.settled(int(key[1:]), name, one.chance)
        if one.tail or one.airline or one.written:
            tracks = [int(key[1:]) for key in one.keys]
            self.research.number_read(tracks, self.painted_on(tracks[0]) if tracks else {})

    def _vehicle(self, one: Sighting) -> bool:
        """What it is, from its best views together. Which model only when two sharp ones agree: rather a true "estate car" than a guess."""
        if not sight.ready():
            return False
        research = self.research
        views, kind = [view for _, view in list(one.views)], one.text.split()[-1] if one.text else "car"
        refused = set().union(*(research.follower.refused.get(int(key[1:]), set()) for key in one.keys))
        seen, now, there = vehicles.judge(research.eyes, views, kind, refused, vehicles.named_in(research.ambient.title or ""))
        from .research import _leads
        best = seen.best
        one.nothing, one.chance = not there, seen.chance
        if one.nothing:
            one.name = one.kind_now = ""
            if kind in vehicles.LONG and max(views[0].shape[:2]) >= vehicles.LEAST_PX:
                research.no_vehicle({int(key[1:]) for key in one.keys})
            return False
        one.kind_now = now if now != kind else ""
        one.name = best.name if best is not None and best.name.lower() not in PEOPLE and seen.sure != "no" and _leads(seen) else ""
        rows: dict[str, str] = {}
        strip = None
        if now in ALOFT:
            strip = self._painted(one, views, rows)
        if now in ("car", "truck", "bus", "van") and research.abilities.has("plates") and research.abilities.has("reader"):
            land = next(filter(None, (registered.country(research.nets, view) for view in views[:2])), "")
            rows |= {"Plate": land} if land else {}             # only the country goes with the rest of what is known of the car: a window may be kept
        if one.name and vehicles.exact(one.name) and research.scholar.online:
            if one.name not in self._about:
                self._about[one.name] = research.scholar.lookup.about(one.name, best.sort if best is not None else "vehicle", news=False)
            about = self._about[one.name]
            rows |= {**({"What it is": about.line[:110]} if about.line else {}), **dict(list(about.facts.items())[:4])}
        one.rows = rows
        self._told(one)
        if one.tail:                            # last of all: the register's answer may come at once, and goes before what the eye says
            number = self._number(one, strip if strip is not None else views[0])
            self._known_by_number(number, number.rows)
            with self._wake:
                self._wake.notify_all()
        if now in lettering.CARRIERS:           # what it is does not wait for this
            try:
                self._read_views(one, now)
            except Exception:
                log.exception("What stands on a vehicle could not be read")
        return False

    def _read_views(self, one: Sighting, now: str) -> None:
        """What stands on a tram, a bus or a boat, from its best views, enlarged, with the large reader for what is hazy."""
        research = self.research
        if not research.abilities.has("reader"):
            return
        fine = research.abilities.has("reader_fine") and now not in ALOFT
        read = [self._read_view(one, view, fine) for _, view in list(one.views[:2])]
        for number in [int(key[1:]) for key in list(one.keys)]:
            for n, written in enumerate(read):
                self.lettering.on_vehicle(number, now, written, one.first - n - 1.0)        # views of moments of their own
            self._written_on(number)

    def _read_again(self) -> None:
        """The vehicle that has the card, as it looks just now: a tram shows its line only from the front, and a ship its name only
        from the side. A few looks agree on what one alone could get wrong."""
        fresh, self._fresh = self._fresh, None
        if fresh is None or self.host.ignoring or not self.research.abilities.has("reader"):
            return
        number, name, view, at = fresh
        key, one = f"v{number}", self.album.of(f"v{number}")
        times, last = self._again.get(key, (0, 0.0))
        if one is None or times >= AGAIN_MOST or at - last < AGAIN_EVERY_S:
            return
        self._again[key] = (times + 1, at)
        self.lettering.on_vehicle(number, one.kind_now or name, self._read_view(one, view, False), at)
        self._written_on(number)

    def _read_view(self, one: Sighting, view: Any, fine: bool) -> list:
        research = self.research
        own = {lettering.flat(word) for word in (one.title, one.text, f"{one.colour} {one.name}")}       # her own tag over it, cut off or not
        return [w for w in research.nets.writing(view, 0.6, longest=1600, letters=self.letters(), fine=fine)
                if not research.is_hers(w) and not (w.text.strip() in self._numbers and w.size[1] < TAG_TALL) and not (len(lettering.flat(w.text)) >= 6 and any(lettering.flat(w.text) in word for word in own))]

    def _painted(self, one: Sighting, views: list, rows: dict[str, str]) -> Any:
        """An airline's name, a flight and the aircraft's own number, read from the aircraft's views. Returns the piece the number stands on."""
        research = self.research
        if not research.abilities.has("reader"):
            return None
        painted = tails.read(research.nets, views, research.abilities.has("sharpener"))
        one.airline, one.tail = self._airline_by_register(one) or painted.airline or one.airline, painted.number or one.tail
        if painted.flight:
            rows["Flight"] = painted.flight
            if research.scholar.online:
                facts = research.scholar.lookup.flight(painted.flight).facts
                rows |= {label: facts[label] for label in ("From", "To", "Now") if label in facts}
        if one.tail:
            rows["Number"] = one.tail
        return painted.strip

    # -- the list at the left
    def list_them(self) -> None:
        """On the window's thread. The latest first; signs and vehicles by turns, so that neither pushes the other out."""
        if not self.research.follower.on or self.host.ignoring or self.host._away:
            return self.panel.clear()
        screen = self.host.manager._screen_for(QPointF(self.host.manager._pointer()))
        room = 4 if screen.height() < 1000 else 6 if screen.height() < 1300 else 8
        numbers = {flat(one.text) for one in self.album.known(CALLSIGN)}         # an aircraft's number stands there once, as what it is
        written = [one for one in (*self.album.known(SIGN), *self.album.known(CALLSIGN)) if one.done and one.sure and (one.told or everyday(one.text) or len(flat(one.text)) >= 4) and not (one.kind == SIGN and flat(one.text) in numbers)]
        driven = self._apart(one for one in self.album.known(VEHICLE) if one.views and not one.nothing and (one.done or one.last - one.first > 1.0))
        written.sort(key=lambda one: (one.told, one.first))
        chosen = (written[-max(room - 3, room - len(driven)):] + driven[-max(3, room - len(written)):])[-room:] if driven else written[-room:]
        chosen.sort(key=lambda one: -one.first)
        loose = self.lettering.by_themselves()
        if loose:                               # one line for all of them, below what has a name
            chosen = [*chosen[:room - 1], Sighting(LOOSE, 0, text=" · ".join(loose[:8]))]
        rows = [self._row(one) for one in chosen]
        # What was locked on to and logged besides: half of the list is its, where there is enough of it.
        intel = self.host.features.all.get("intel") if getattr(self.host, "features", None) is not None else None
        if intel is not None and intel.on:
            here = {flat(one.text) for one in chosen} | {flat(row.name) for row in rows}
            if more := intel.rows(here, max(room // 2, room - len(rows))):
                rows = [*rows[:max(0, room - len(more))], *more]
        sheet = self.research.follower.sheet
        # She knows what she may have missed so far, and says so.
        title = f"{TITLE} · {left} picture{'s' if left != 1 else ''} to read" if (left := self.to_read) else TITLE
        self.panel.show_rows(title, rows, QPointF(sheet.geometry().center()) if sheet is not None else QPointF())

    def _apart(self, vehicles: Iterable[Sighting]) -> list[Sighting]:
        """One of each sort: ten grey cars are one line, with the best picture of them. One whose plate, number or line was read is a line of its own."""
        out: dict[str, Sighting] = {}
        for one in vehicles:
            name = one.tail or self.plate(one)[0] or one.written.get(lettering.NUMBER) or one.written.get(lettering.LINE) or ("aircraft" if any(word in one.title.lower() for word in ("plane", "aircraft", "jet")) else one.title.lower())      # one plane is white in the sun and grey against it
            held = out.pop(name, None)
            out[name] = held if held is not None and len(held.rows) >= len(one.rows) and held.views[0][0] > one.views[0][0] else one
        return list(out.values())

    def _row(self, one: Sighting) -> Row:
        if one.kind == LOOSE:
            return Row("#", one.text[:80], "numbers and letters by themselves", None, "read")
        if one.kind == VEHICLE:
            plate, _, land = self.plate(one)
            line = " · ".join(filter(None, (f"Plate {plate}" if plate else "", land if plate else "", vehicle_line(one, bool(plate)))))
            title = one.title
        else:
            title = one.title
            found = one.found
            what = " · ".join(filter(None, (getattr(found, "kind", ""), getattr(found, "serves", "")))) if found is not None else aircraft_line(one) if one.kind == CALLSIGN else one.name or everyday(one.text) or signs_kind(one.text)
            line = " · ".join(dict.fromkeys(filter(None, (f"“{one.english}”" if one.english else "", what))))
        return Row({VEHICLE: "▣", CALLSIGN: "✈"}.get(one.kind, "≡"), title[:1].upper() + title[1:80], line[:110], self._picture(one), "" if one.kind == VEHICLE else "read")

    def plate(self, one: Sighting) -> tuple[str, Any, str]:
        """What the plate of a car says, the piece of the picture with it, and its country. The follower has them only as long as the video is followed."""
        follower = self.research.follower
        for key in one.keys if one.kind == VEHICLE else ():
            number = int(key[1:])
            if text := follower.plate_text(number):
                return text, follower.plate_views.get(number), follower.plate_lands.get(number, "")
        return "", None, ""

    def _picture(self, one: Sighting) -> Optional[QImage]:
        if not one.views:
            return None
        good, view = one.views[0]
        strip = self.plate(one)[1]
        if strip is not None:                   # the car, and its plate below it as large as there is room
            import cv2
            import numpy as np
            wide = view.shape[1]
            tall = max(1, round(strip.shape[0] * wide / strip.shape[1]))
            good, view = good + strip.shape[1] / 1e4, np.vstack([view, cv2.resize(strip, (wide, min(tall, round(0.6 * view.shape[0]))), interpolation=cv2.INTER_CUBIC)])
        held = self._pictures.get(one.number)
        if held is None or held[0] != good:
            import cv2
            import numpy as np
            small = min(1.0, 168 / max(view.shape[:2]))
            piece = np.ascontiguousarray(cv2.resize(view, None, fx=small, fy=small, interpolation=cv2.INTER_AREA) if small < 1 else view)
            image = QImage(piece.data, piece.shape[1], piece.shape[0], piece.strides[0], QImage.Format.Format_BGR888).copy()
            held = self._pictures[one.number] = (good, image)
        return held[1]


def closely(nets: Any, one: Sighting, letters: str = "", fine: bool = False) -> Optional[tuple[list[str], float]]:
    """A sign read again from its best views, larger than it stood in the picture: its lines, and how well they were read."""
    best: Optional[tuple[list[str], float]] = None
    read_well = max((len(flat("".join(said))) for said, (_, good) in one.said.items() if good >= 0.9), default=0)
    for _, view in list(one.views[:2]):
        large = round(min(4.0, max(1.0, 640 / max(view.shape[:2]))) * max(view.shape[:2]))
        boards = signs.whole(nets.writing(view, 0.6, longest=large, letters=letters, fine=fine))
        if not boards:
            continue
        board = max(boards, key=lambda board: sum(len(p.text) for row in board for p in row))
        pieces, lines = [p for row in board for p in row], [" ".join(p.text for p in row) for row in board]
        score = sum(p.score for p in pieces) / len(pieces)
        if not any(alike(a, b) for a in lines for b in one.lines) and len(flat("".join(lines))) < (0.6 if fine else 1.0) * len(flat(one.text)) or len(flat("".join(lines))) < 0.9 * read_well:
            continue                    # a corner of it only
        lines = [closer.mended(line, score) for line in lines]
        if best is None or score * len(flat("".join(lines))) > best[1] * len(flat("".join(best[0]))):
            best = (lines, score)
        if score >= (0.8 if fine else SURE):
            break
    return best


_ADDRESS = re.compile(r"(?:^|[\s@])@?[\w-]+(?:\.[\w-]+)*\.(?:com|net|org|tv|io|co|me|info|[a-z]{2})\b|(?:^|\s)@\w{3,}|©", re.I)


def makers_mark(text: str, across: float, down: float, tall: float) -> bool:
    """Whether this is the mark of whoever made the video: a small address in a corner. It is no sign of the street, and
    nobody asked who filmed it."""
    return tall < (0.12 if text.lstrip().startswith("©") else 0.06) and (across < 0.28 or across > 0.72) and (down < 0.2 or down > 0.8) and bool(_ADDRESS.search(text))


def vehicle_line(one: Sighting, plated: bool = False) -> str:
    """What stands below a vehicle's name: its number and whose it is, what is known of the make, or the country its plate is from."""
    known = [one.rows.get("Number", ""), lettering.line_of(one.written), f"Flight {one.rows['Flight']}" if "Flight" in one.rows else "", one.rows.get("Owner", ""),
             one.rows.get("What it is", ""), f"Plate: {one.rows['Plate']}" if "Plate" in one.rows and not plated else ""]
    return " · ".join(filter(None, known)) or ("" if one.done or plated else "looking closer")


def aircraft_line(one: Sighting) -> str:
    owner, now, state = (one.rows.get(label, "") for label in ("Owner", "Now", "Registered in"))
    return " · ".join(filter(None, (one.name, owner, "" if now.startswith("not") else now, f"registered in {state}" if state and not owner else ""))) or "aircraft number"


#: What her own tags begin with, "[VID] grey car", also cut short or misread, and the foot of her lists, "and 2 more".
_LABEL = re.compile(r"^\[ ?[a-z]{3}(?:\W|$)|^and \d+ more$", re.IGNORECASE)


_PAGES = {"video", "videos", "google", "youtube", "chrome", "edge", "firefox", "wikipedia"}       # words of a page's name and of no street
AROUND_S = 4.0          # an aircraft's number read so shortly before or after the aircraft was followed is about that aircraft


def signs_kind(text: str) -> str:
    sign = signs.read(text)
    return (sign.rows.get("Means") or sign.rows.get("It is a") or "") if sign else ""


def jpeg(one: Sighting) -> bytes:
    import cv2
    return cv2.imencode(".jpg", one.best, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes() if one.best is not None else b""


def rows_of(one: Sighting) -> dict[str, str]:
    """What a window tells of a sign: whose it is, what it says in English, and what is known of the place."""
    rows = {"It says": one.text[:80]}
    if one.english:
        rows["In English"] = one.english[:110]
    if one.found is not None:
        rows |= one.found.rows()
    rows |= one.rows
    if one.language:
        rows["Language"] = one.language
    return rows

