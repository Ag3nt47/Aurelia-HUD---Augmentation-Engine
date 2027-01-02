"""Intelligence: every piece of lettering she locked on to in a video gets a brief window at the side, is tied to what else was
seen, and is put down in the log.

The boxes come from ``targeting``, what a piece is from ``mind.intel``. One window stands at a time, for a few seconds each, so that
twenty signs of a street are twenty short looks and not a wall of windows. The one the pointer is on comes first and stays.
A number plate is shown on its box and stands in no window and no log.
"""

from __future__ import annotations

import re
import time
from collections import deque
from dataclasses import dataclass, field, replace
from typing import Any, Optional

from PySide6.QtCore import QTimer

from ...mind import brands, consensus, fetch, intel
from ...mind.commands import Command
from ...mind.correlate import Seen, ties
from ...mind.intel_numbers import right_way
from ...mind.lettering import SAYS
from ...mind.sightings import flat
from ...mind.targets import LINKED, LOGGED
from ...spatial.storyteller import Story
from ..sightings import Row, makers_mark
from . import Feature

CARD_S, LONG_S, POINTED_S = 4.5, 7.0, 1.0       # a window stands so long; one with more to read; and the pointer rests so long on a box first
WORTH_WAITING_S = 300.0         # who wants to be left alone for longer is not waited for: what is known is shown
SHORT_S = 8.0                   # a pause no longer than this is waited out
MOST_WAITING, MOST_KEPT, AT_ONCE = 8, 300, 2
MARKS = {"Number": "#", "Race number": "#", "Flag": "⚑", "Tail number": "✈", "Airline": "✈", "Advertisement": "◈", "Road sign": "➤"}
SMALL_WORD = 2
SCRAP_S = 3.0                   # so long a few odd letters must stand there unchanged to be worth the log
BORNE_S, BORNE_EACH_S, BORNE_MOST = 3.0, 1.0, 4       # a name on a vehicle has to stand so long in what was read of it; looked at so often; and so many names of one vehicle
TAIL_READ = 0.85                # an aircraft's number has to be read this well to be the aircraft's
#: "[INFO] GREY BICYCLE", and "AURELIA" with the tick and the cross behind it.
_HEADING = re.compile(r"\[?(?:INFO|[IN]?NFO|ENT|IMG|VID|BTN)\]|^AURELIA ?[VY√✓/]? ?[X×]?$")


@dataclass
class Entry:
    """One line of the log."""

    key: str
    text: str
    piece: Any
    at: float
    found: Optional[intel.Finding] = None
    ties: list[str] = field(default_factory=list)
    seen: int = 1
    on: str = ""
    shown: bool = False
    again: float = 0.0              # when to look it up once more: a place asked for quiet
    tries: int = 0
    track: Optional[int] = None     # the followed thing it stands on
    borne: bool = False             # a name from the vehicle's own scan: it stands in the log once something is known of it
    drawn: bool = False             # a flag or a round plate, known by its looks
    view: Any = field(default=None, repr=False)     # the lettering itself, as well as it was seen

    @property
    def title(self) -> str:
        return (self.found.name if self.found is not None and self.found.name else self.text)[:80]

    @property
    def line(self) -> str:
        found = self.found
        parts = [found.what if found is not None else "", f"“{found.english}”" if found is not None and found.english and flat(found.english) != flat(self.title) else "",
                 f"on a {self.on}" if self.on else "", self.ties[0] if self.ties else "", f"seen {self.seen} times" if self.seen > 2 else ""]
        return " · ".join(filter(None, parts))[:110]


class Intel(Feature):
    key = "intel"
    title = "Lock on to every sign, number and word in a video"
    names = ("intelligence gathering", "intel", "lettering lock-on")
    orders = (
        ("log", r"(?:show|open|pull up|read)(?: me)? (?:the |your )?(?:intel(?:ligence)?|target|scan)(?: gathering)? log|what (?:did|have) you (?:log|logged|gathered?|scanned?)"),
    )
    prompts = ("I lock on to every sign, number and word in a video from now on.", "I leave the lettering in videos alone.")

    def setup(self) -> None:
        self.entries: dict[str, Entry] = {}         # by what it says
        self._by_key: dict[str, Entry] = {}         # by the box
        self._waiting: deque[Entry] = deque()
        self._busy, self._ask_next = 0, deque()
        self._answers, self._told_barred = intel.Answers(), False
        self._card: Optional[Entry] = None
        self._card_until = self._rests_from = 0.0
        self._rests_on = ""
        self._run = -1
        self._borne: dict[tuple[int, str], float] = {}              # names on vehicles: since when they stand there
        self._borne_asked: set[tuple[int, str]] = set()
        self._borne_at = 0.0
        self._scraps: dict[str, tuple[str, Any, float]] = {}        # by box: what it seemed to say, the picture, and since when
        self._links: dict[str, tuple[str, str]] = {}
        self.hud.manager.always.add(self.story_id())
        self._timer = QTimer(self)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self._look)
        targeting = self.hud.research.follower.targeting
        if targeting is not None:
            targeting.settled.connect(self._settled)

    def start(self) -> None:
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self._drop()

    def quieted(self, quiet: bool) -> None:
        self._timer.stop() if quiet else self._timer.start()

    def erase(self) -> None:
        self.entries.clear()
        self._by_key.clear()
        self._waiting.clear()
        self._scraps.clear()
        self._borne.clear()
        self._borne_asked.clear()

    # -- from the boxes
    def _settled(self, board: Any, picture: Any, stood: bool = False) -> None:
        research, follower = self.hud.research, self.hud.research.follower
        if not self.on or follower.area is None or self.hud.ignoring:
            return
        if follower.run != self._run:               # another video: another log
            self._run = follower.run
            self.erase()
            self._ask_next.clear()
        if board.plate:
            return                                  # its box says what it says, and nothing else ever does
        if _HEADING.search(board.text):
            return                                  # one of her own windows was over it in the picture
        stands = None if board.kind else follower.targeting.targets.stands(board.box)
        if stands is not None and makers_mark(board.text, *stands):
            return                                  # it has its box; who made the video is no news from the street
        text = right_way(board.text.strip())
        text = consensus.serial(text) or text
        if len({flat(word) for word in text.split()}) == 1:
            text = text.split()[0]                  # one number in two boxes that lie over each other: "G-1636 G-1636"
        if not board.kind:
            where = research.ambient.where
            text = consensus.set_right(text, (where.country if where is not None else "") or getattr(research.ambient, "land", ""))
            text = brands.among(text, self._names_here()) or text
            if consensus.half(text) and follower.targeting.targets.at_edge(board.box):
                self._scraps[board.key] = (board.text, picture, time.monotonic())
                return                              # the rest of it is out of the picture: asked again once it has come in
            # Half of a number was read before, and now the other half: "PCG-16", "G-1636".
            text = next((whole for other in (*(one.text for one in self.entries.values() if not one.drawn), *(one[0] for one in self._scraps.values())) if (whole := consensus.overlapped(other, text))), text)
        said = flat(f"{board.kind} {text}") if board.kind else flat(text)
        if not said:
            return
        # A caption may say whose the aircraft is.
        self.hud.features["trace"].read(board.lines, time.monotonic())
        if self._bit_of_a_name(text, follower.targeting.carrier(follower, board) if not board.kind else None):
            return                                  # "nes", where Scandlines stands on that ferry: it has its box
        known, before = self._same(said), next((self._by_key[key] for key in (board.key, *board.members) if key in self._by_key), None)
        if known is None and not board.kind and (mine := set(consensus.words(text))) and consensus.english() >= mine:
            # "GUARD", and "GUARD COAST GUARD": some of the words of a sign of which she knows whose it is.
            known = next((one for one in self.entries.values() if one.found is not None and (one.found.site or one.found.line) and len(set(consensus.words(one.text))) > 1 and mine <= set(consensus.words(one.text))), None)
        if known is None and not board.kind:
            # The same sign from another side, or half hidden: what was read of it before says more, or less.
            others = [one for one in self.entries.values() if not one.drawn]
            match = consensus.compare(text, [one.text for one in others])
            if match is not None and match.how == consensus.SAME:
                known = others[match.index]
                follower.targeting.words[board.key] = (known.found.english if known.found is not None else "") or known.text
            elif match is not None:
                before = others[match.index]
                text = consensus.joined(text, before.text)
                said = flat(text)
                known = self._same(said)
                known = None if known is before else known
            elif before is None and not stood and consensus.scrap(text, board.score):
                self._scraps[board.key] = (board.text, picture, time.monotonic())
                return
        if known is None and before is not None:    # the same box, and more of it was read now: that takes the place of the worse reading
            self.entries = {words: one for words, one in self.entries.items() if one is not before}
            if before in self._waiting:
                self._waiting.remove(before)
            if before in self._ask_next:
                self._ask_next.remove(before)
            for key in board.members:
                follower.targeting.words.pop(key, None)
        if known is not None:
            known.seen += 1
            known.key = board.key
            self._by_key[board.key] = known
            self._mark(known)
            return
        carrier = follower.targeting.carrier(follower, board)
        where = research.ambient.where
        video = getattr(research, "_video", None)
        piece = intel.Piece(board.key, text, tuple(right_way(line) for line in board.lines), board.score, picture, board.kind if board.kind == "flag" else self._kind(carrier), carrier.number if carrier is not None else 0,
                            self._called(carrier), self._beside(board, carrier), (where.country if where is not None else "") or getattr(research.ambient, "land", ""),
                            (where.town or where.name) if where is not None and research.ambient.placed else "", (where.lat, where.lon) if where is not None and research.ambient.placed else None,
                            getattr(video, "window", "") or "")
        if text != board.text and not board.kind:
            follower.targeting.words[board.key] = text
        entry = Entry(board.key, follower.targeting.words.get(board.key, text) if board.kind else text, piece, time.monotonic(), on=piece.on, drawn=bool(board.kind), view=board.strip,
                      seen=before.seen + 1 if before is not None and known is None else 1,
                      track=carrier.number if carrier is not None and carrier.name.lower() in ("airplane", "helicopter") else None)
        if len(self.entries) >= MOST_KEPT:
            self.entries.pop(next(iter(self.entries)))
        self.entries[said] = self._by_key[board.key] = entry
        self._ask_next.append(entry)
        self._ask()

    def _names_here(self) -> list[str]:
        """The names that were found out in this video, and its town: what a half-read sign most likely says."""
        where = self.hud.research.ambient.where
        names = [where.town or where.name] if where is not None else []
        for one in self.entries.values():
            if one.found is not None and one.found.sure and (one.found.site or one.found.line):
                names += [one.found.name, one.found.rows.get("Run by", "")]
        return [name for name in dict.fromkeys(names) if name]

    def _bit_of_a_name(self, text: str, carrier: Any) -> bool:
        """Whether it is the beginning or the end of something longer that was read on the same vehicle."""
        said = flat(text)
        if carrier is None or len(said) > 6 or said.isdigit() and len(said) < 3:
            return False
        album = self.hud.research.sightings.album
        with album.lock:
            one = album.of(f"v{carrier.number}")
            whole = [flat(part) for part in one.written.get(SAYS, "").split(", ")] + [flat(one.tail)] if one is not None else []
        whole += [flat(entry.text) for entry in self.entries.values() if entry.piece.carrier == carrier.number]
        return any(len(name) >= len(said) + 3 and (name.startswith(said) or name.endswith(said)) for name in whole)

    def _names_on_vehicles(self, now: float) -> None:
        """What the scan of a vehicle read on it, from its best pictures together: a ferry's line and her name. Each is looked up as a sign is."""
        if now - self._borne_at < BORNE_EACH_S:
            return
        self._borne_at = now
        research = self.hud.research
        album, where, video = research.sightings.album, research.ambient.where, getattr(research, "_video", None)
        with album.lock:
            seen = [(one, one.written.get(SAYS, ""), next((int(key[1:]) for key in one.keys if key[1:].isdigit()), 0)) for one in album.all if one.kind == "vehicle" and not one.nothing]
        for one, says, number in seen:
            names = [name for name in says.split(", ") if len(flat(name)) >= 4 and not name.replace(" ", "").isdigit() and not consensus.cut(name) and not consensus.scrap(name, 1.0)]
            for name in names[:BORNE_MOST]:
                since = self._borne.setdefault((number, flat(name)), now)
                if now - since < BORNE_S or sum(key[0] == number for key in self._borne_asked) >= BORNE_MOST or any(flat(name) == asked for _, asked in self._borne_asked):
                    continue
                self._borne_asked.add((number, flat(name)))
                before = self._same(flat(name))
                if before is not None and before.found is not None and (before.found.site or before.found.line):
                    continue
                placed = where is not None and research.ambient.placed
                kind = (one.kind_now or (one.text.split() or ["car"])[-1]).lower()
                piece = intel.Piece(f"w{number}-{flat(name)}", name, (name,), 0.95, one.best, kind, number, one.name,
                                    tuple(other for other in names if other != name)[:8], (where.country if where is not None else "") or getattr(research.ambient, "land", ""),
                                    (where.town or where.name) if placed else "", (where.lat, where.lon) if placed else None, getattr(video, "window", "") or "")
                self._ask_next.append(Entry(piece.key, name, piece, time.monotonic(), on=one.name.lower() or piece.on, borne=True, view=one.best))
                self._ask()

    def _stood(self, follower: Any, now: float) -> None:
        """Odd letters that still stand there, and still say the same, are no slip of the reader."""
        for key, (text, picture, since) in list(self._scraps.items()):
            if now - since < SCRAP_S:
                continue
            del self._scraps[key]
            board = next((one for one in follower.targeting.targets.boards() if key in one.members or one.key == key), None)
            if board is not None and consensus.half(board.text) and follower.targeting.targets.at_edge(board.box):
                self._scraps[key] = (text, picture, now)
                continue
            if board is not None and board.settled and flat(board.text) == flat(text):
                self._settled(board, picture, stood=True)

    def _same(self, said: str) -> Optional[Entry]:
        if said in self.entries:
            return self.entries[said]
        from difflib import SequenceMatcher
        if len(said) < 5 or said.isdigit():
            return None                             # 33 is not 38, and 7095 is not 7094
        return next((entry for other, entry in self.entries.items() if abs(len(other) - len(said)) <= 2 and len(other) >= 5 and not other.isdigit()
                     and SequenceMatcher(None, said, other, autojunk=False).ratio() >= 0.86), None)

    def _kind(self, carrier: Any) -> str:
        """What sort of thing it is: as the scan found it, where that knows better than the first glance. A helicopter is no airplane."""
        if carrier is None:
            return ""
        album = self.hud.research.sightings.album
        with album.lock:
            one = album.of(f"v{carrier.number}")
        return (one.kind_now if one is not None and one.kind_now else carrier.name).lower()

    def _called(self, carrier: Any) -> str:
        if carrier is None:
            return ""
        album = self.hud.research.sightings.album
        with album.lock:
            return next((one.name for one in album.known("vehicle") if f"v{carrier.number}" in one.keys and one.name), "")

    def _beside(self, board: Any, carrier: Any) -> tuple[str, ...]:
        follower = self.hud.research.follower
        out = []
        for other in follower.targeting.targets.boards():
            if other.key == board.key or not other.settled or other.plate:
                continue
            theirs = follower.targeting.carrier(follower, other)
            near = abs(other.box[0] - board.box[0]) < 3 * board.box[2] + 40 and abs(other.box[1] - board.box[1]) < 4 * board.box[3] + 30
            if theirs is not None and carrier is not None and theirs.number == carrier.number or carrier is None and theirs is None and near:
                out.append(other.text)
            elif carrier is not None and carrier.name.lower() == "airplane" and theirs is None:
                out.append(other.text)              # the video's own caption, shown with the plane
        return tuple(out[:8])

    # -- what it is: on a thread of its own, two at a time
    def _tools(self) -> intel.Tools:
        research = self.hud.research
        lookup, online = research.scholar.lookup, research.scholar.online
        return intel.Tools(self._answers.of(lookup._web) if online else None, lookup if online else None, research.sightings.translator, research.nets, online, research.eyes)

    def _ask_again(self, now: float) -> None:
        """What could not be looked up because too much was asked at once: when the pause is over, what promises most first."""
        due = [entry for entry in self.entries.values() if entry.again and now >= entry.again]
        for entry in sorted(due, key=lambda one: (not one.on, -one.piece.score))[:2]:
            entry.again = 0.0
            self._ask_next.append(entry)
        if due:
            self._ask()

    def _ask(self) -> None:
        while self._busy < AT_ONCE and self._ask_next:
            entry, tools, run = self._ask_next.popleft(), self._tools(), self._run
            earlier = [other for other in self.entries.values() if other is not entry and other.found is not None]
            self._busy += 1
            self.work(lambda entry=entry, tools=tools, earlier=earlier: self._find_out(entry, tools, earlier), lambda found, entry=entry, run=run: self._known(entry, found, run))

    @staticmethod
    def _find_out(entry: Entry, tools: intel.Tools, earlier: list[Entry]) -> Any:
        from ...mind.fetch import Quiet
        shut, web = [0.0], tools.web

        def asks(*what: Any, **more: Any) -> Any:
            try:
                try:
                    return web(*what, **more)       # type: ignore[misc]
                except Quiet as short:
                    if short.seconds > SHORT_S:
                        raise
                    time.sleep(short.seconds + 0.2)         # a breath, and not worth a second round
                    return web(*what, **more)       # type: ignore[misc]
            except Quiet as wait:
                shut[0] = max(shut[0], wait.seconds)
                raise
        if web is not None:
            tools = replace(tools, web=asks)
        found = intel.look(entry.piece, tools)
        thin = found is None or found.kept and not found.site and not found.line
        if 0 < shut[0] < WORTH_WAITING_S and thin and entry.tries < 3:
            entry.tries += 1
            entry.again = time.monotonic() + shut[0] + 1.0
        if found is None:
            return None, []
        return found, [*found.ties, *ties(found, [Seen(other.found, on=other.piece.carrier_is or other.on) for other in earlier])]

    def _known(self, entry: Entry, answer: Any, run: int) -> None:
        self._busy -= 1
        if run == self._run:
            entry.found, entry.ties = answer or (None, [])
            found = entry.found
            if entry.borne:
                if found is None or not found.kept or not (found.site or found.line or found.spots):
                    self._ask()
                    return                          # it stands on the vehicle's card, and there is no more to tell
                said, before = flat(entry.text), self._same(flat(entry.text))
                if before is not None:              # the same words have a line already, with less in it
                    self.entries = {words: one for words, one in self.entries.items() if one is not before}
                    entry.seen += before.seen
                    self._by_key = {key: entry if one is before else one for key, one in self._by_key.items()}
                self.entries[said] = entry
            if found is not None and not found.kept:
                self.entries = {said: one for said, one in self.entries.items() if one is not entry}
            else:
                self._mark(entry)
                if found is not None and found.what == "Tail number" and entry.track is not None and entry.piece.score >= TAIL_READ:
                    self.hud.research.sightings.numbered(entry.track, found.name)
                self.hud.research.record.add("logged", text=entry.text[:120], what=found.what if found else "", name=found.name[:80] if found else "", english=found.english[:120] if found else "",
                                             site=found.site if found else "", ties=entry.ties[:3], on=entry.on)
                if fetch.barred(time.monotonic()) and not self._told_barred:
                    self._told_barred = True
                    self.hud.remark("The encyclopedia refuses my questions from this computer, so I show what I read and cannot say what is behind every name.")
                if found is not None and not entry.again and not self._says_nothing(entry):
                    self._waiting.append(entry)
                    while len(self._waiting) > MOST_WAITING:        # what says least goes by without a window: it stands in the log
                        self._waiting.remove(min(self._waiting, key=self._worth))
        self._ask()

    @staticmethod
    def _says_nothing(entry: Entry) -> bool:
        """Small print of which nothing is known, "of passing" or "mins": it has its box and its line in the log, and no window comes up for it."""
        found = entry.found
        return found is not None and entry.text.islower() and not (found.site or found.spots or found.line or found.english or entry.ties or set(found.rows) - {"Language"})

    @staticmethod
    def _worth(entry: Entry) -> tuple:
        found = entry.found
        assert found is not None
        return (bool(found.site or found.spots), bool(entry.ties), bool(found.line), len(found.rows), entry.piece.score)

    def _mark(self, entry: Entry) -> None:
        targeting = self.hud.research.follower.targeting
        found = entry.found
        board = next((one for one in targeting.targets.boards() if entry.key in one.members), None)
        targeting.targets.mark(board.members if board is not None else [entry.key], LINKED if entry.ties or found is not None and (found.site or found.spots) else LOGGED)
        if found is not None and found.english:
            targeting.words[entry.key] = found.english

    # -- its window
    def _look(self) -> None:
        now, follower = time.monotonic(), self.hud.research.follower
        if follower.area is None or self.hud.ignoring:
            self._drop()
            return
        self._ask_again(now)
        self._stood(follower, now)
        self._names_on_vehicles(now)
        under = self._under_pointer(follower)
        if under != self._rests_on:
            self._rests_on, self._rests_from = under, now
        pointed = self._by_key.get(under) if under else None
        if pointed is not None and pointed.found is not None and now - self._rests_from >= POINTED_S:
            if pointed is not self._card:
                self._put(pointed, now)
            self._card_until = now + 2.0
            return
        if self._card is not None and now < self._card_until:
            return
        if self._waiting and self.hud.research.ambient.on is None:
            self._put(self._waiting.popleft(), now)
        elif self._card is not None and now > self._card_until + 2.0:
            self._drop()

    def _under_pointer(self, follower: Any) -> str:
        if follower._pointer is None or follower.covered(*follower._pointer()[:2]):
            return ""
        px, py = follower._pointer()[:2]
        x, y = (px - follower.area[0]) * follower._scale, (py - follower.area[1]) * follower._scale
        on = min((one for one in follower.targeting.targets.boards() if one.box[0] - 6 <= x <= one.box[0] + one.box[2] + 6 and one.box[1] - 6 <= y <= one.box[1] + one.box[3] + 6),
                 key=lambda one: one.box[2] * one.box[3], default=None)
        return next((key for key in on.members if key in self._by_key), "") if on is not None else ""

    def _put(self, entry: Entry, now: float) -> None:
        found = entry.found
        assert found is not None
        rows = {"It says": entry.text[:80]} if flat(entry.text) != flat(found.name) else {}
        if found.english:
            rows["In English"] = found.english[:110]
        rows |= {label: str(value)[:120] for label, value in list(found.rows.items())[:4]}
        if found.line:
            rows["Known of it"] = found.line[:220]
        if entry.on:
            rows["Stands on"] = entry.piece.carrier_is or entry.on
        if entry.ties:
            rows["Ties"] = ". ".join(tie.rstrip(".") for tie in entry.ties[:2])[:200]
        rows["Log"] = f"{list(self.entries.values()).index(entry) + 1 if entry in self.entries.values() else len(self.entries)} · {time.strftime('%H:%M:%S')}"
        story = Story(self.story_id(), f"{found.what}: {found.name}"[:110], ttl_seconds=60)
        picture = self._jpeg(entry.view if entry.view is not None else entry.piece.picture)
        if picture:
            story.image("seen", found.what.upper()[:60], entry.text[:110], picture, kind="jpeg", slot="secondary_right")
        story.entity("facts", found.name[:110], "generic", found.name[:110], rows, subtitle=found.what if found.sure else f"{found.what}, not certain")
        if found.spots and found.sure:
            story.map("map", "ON THE MAP", [{"id": f"p{n}", "lat": spot["lat"], "lon": spot["lon"], "label": str(spot.get("label", ""))[:40], "severity": "info"} for n, spot in enumerate(found.spots[:4])],
                      slot="secondary_right")
        self._links = {**({"site": ("Its website", found.site)} if found.site.startswith("https://") else {}),
                       **{f"l{n}": one for n, one in enumerate(found.links[:3]) if one[1].startswith("https://") and one[1] != found.site}}
        if self._links:
            story.actions("do", "GO FURTHER", {key: label for key, (label, _) in self._links.items()}, slot="secondary_right")
        for source in found.sources[:3]:
            story.source(source)
        self._card, entry.shown = entry, True
        self._card_until = now + (LONG_S if found.line or found.spots else CARD_S)
        self.show(story)

    @staticmethod
    def _jpeg(picture: Any) -> bytes:
        if picture is None or not getattr(picture, "size", 0):
            return b""
        import cv2
        small = min(1.0, 480 / max(picture.shape[:2]))
        larger = max(small, min(3.0, 220 / max(picture.shape[:2])))
        return cv2.imencode(".jpg", cv2.resize(picture, None, fx=larger, fy=larger, interpolation=cv2.INTER_AREA if larger < 1 else cv2.INTER_CUBIC), [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()

    def _drop(self) -> None:
        if self._card is not None:
            self._card = None
            self.take_back()

    def pressed(self, message: dict) -> bool:
        link = self._links.get(str(message.get("action_id", "")))
        if message.get("type") == "USER_ACTION" and link is not None:
            self._card_until = time.monotonic() + LONG_S
            self.hud.guide._open([link[1]])
        return True

    # -- the log
    def rows(self, but: set[str], most: int) -> list[Row]:
        """For the list at the left: the latest first, without what stands there already."""
        out = []
        if self.hud.research.follower.run != self._run:
            return out                              # all of it was written in the video before this one
        for entry in reversed(list(self.entries.values())):
            if len(out) >= most:
                break
            if flat(entry.text) in but or flat(entry.title) in but or entry.found is None and len(flat(entry.text)) <= SMALL_WORD:
                continue
            out.append(Row(MARKS.get(entry.found.what if entry.found else "", "≡"), entry.title, entry.line or "read, and looked into", None, "read"))
        return out

    def minds(self, order: Command) -> bool:
        return True

    def obey(self, order: Command, typed: bool) -> bool:
        entries = list(self.entries.values())
        if not entries:
            self.say("Nothing is in the log yet. Play a video, and I lock on to what is written in it.")
            return True
        story = Story(self.story_id("log"), f"Intelligence log: {len(entries)} pieces", ttl_seconds=600)
        for n in range(0, min(len(entries), 48), 16):
            story.entity(f"log{n // 16}", f"LOG {n + 1} to {min(len(entries), n + 16)}", "generic", f"{len(entries)} pieces of lettering",
                         {f"{n + m + 1} {entry.title}"[:60]: entry.line[:200] or "read" for m, entry in enumerate(entries[n:n + 16])})
        self.show(story)
        known, tied = sum(entry.found is not None for entry in entries), sum(bool(entry.ties) for entry in entries)
        self.say(f"{len(entries)} pieces of lettering are in the log. I know what {known} of them are" + (f", and {tied} tie in with something else." if tied else "."))
        return True
