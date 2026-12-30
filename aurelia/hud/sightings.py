"""Every sign, vehicle and aircraft number that comes into a playing video gets a quick snapshot, and is looked into from
that in the background: also when it has long gone out of the picture.

Two threads do the work, one for what is written and one for what drives, so that neither waits for the other. What came out
stands in one list at the left, each with its snapshot. The signs' windows at the right are ``ambient``'s, which asks here.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any, Iterable, Optional

from PySide6.QtCore import QObject, QPointF, Signal
from PySide6.QtGui import QImage

from ..mind import premises, signs
from ..mind import eyes as sight
from ..mind.eyes import BODIES, PEOPLE, crop, fitting
from ..mind.nets import SURE
from ..mind.sightings import CALLSIGN, SIGN, VEHICLE, Album, Sighting, alike, everyday, flat
from ..mind.tongues import READER, SPOKEN, Translator
from .scan import Row, ScanPanel

log = logging.getLogger("aurelia.hud")
TITLE = "Seen on the way"
VEHICLES = {"car", "truck", "bus", "train", "motorcycle", "boat", "airplane", "van", "tram", "helicopter"}
LEAST_SIDE = 44                 # a vehicle smaller than this in the video's own pixels tells nothing
#: An aircraft's number as it is painted on: a state's letters, a dash and more, or an American one.
TAIL = re.compile(r"\b(?:(?:C[FG]?|G|D|F|I|EC|EI|EJ|PH|OO|OY|SE|LN|OH|HB|OE|SP|OK|OM|HA|YR|LZ|SX|TC|4X|A6|A7|A9C|HZ|SU|CN|7T|TS|ET|5Y|ZS|VT|HS|9M|9V|PK|RP|VN|B|JA|HL|VH|ZK|PP|PR|PT|LV|CC|CP|HK|HC|OB|YV|XA|XB|TF|ES|YL|LY|UR|EW|RA|4K|UK|UP|CS|LX|9H|5B|T7|YU|9A|S5|E7|Z3|3A|2|M|P4|VP|VQ)-[A-Z0-9]{2,5}|N[1-9]\d{0,4}[A-HJ-NP-Z]{0,2})\b")


class Sightings(QObject):
    changed = Signal()
    ready = Signal(object)              # one is looked into: on whichever thread it was

    def __init__(self, research: Any) -> None:
        super().__init__(research)
        self.research, self.host = research, research.host
        self.album = Album()
        self.translator = Translator(research.abilities, max(1, min(2, research.nets.threads)))
        self.first = ""                 # the one she or the person is on now: it goes before all others
        self.panel = ScanPanel(self.host.manager.tokens, self.host.manager.tidy)
        self.panel.place, self.panel.foot = "left", 1
        self.host.manager.guests.append(self.panel)
        self._wake = threading.Condition()
        self._run = 0
        self._about: dict[str, Any] = {}        # what is known of a make of car: asked for once
        self._pictures: dict[int, tuple[float, QImage]] = {}
        self.changed.connect(self.list_them)

    # -- from the follower's and the reader's side
    def begin(self, title: str, same: bool) -> None:
        if not same:
            self.album.clear()
            self._pictures.clear()
        self._run += 1
        for able in ((SIGN, CALLSIGN), (VEHICLE,)):
            threading.Thread(target=self._work, args=(self._run, able), name=f"aurelia-look-into-{able[0]}", daemon=True).start()

    def end(self) -> None:
        self._run += 1
        with self._wake:
            self._wake.notify_all()
        self.panel.clear()

    def letters(self) -> str:
        """The other reader for the letters of the country the video is in, fetched when it is first of use. "" for none."""
        spoken = SPOKEN.get(self.land(), "").split()
        reader = READER.get(spoken[0], "") if spoken else ""
        return reader if reader and self.research.abilities.want(f"reader_{reader}") else ""

    def land(self) -> str:
        ambient = self.research.ambient
        return (ambient.where.country if ambient.where is not None else "") or ambient.land

    def read(self, written: list[Any], keys: dict[int, str], picture: Any, at: float) -> None:
        """On the reader's thread: all lettering in one picture that is of the street, and what each piece is followed by."""
        height, width = picture.shape[:2]
        flying = [box for name, box in self._followed() if name.lower() in ("airplane", "helicopter")]
        for board in signs.whole(written):
            pieces = [one for row in board for one in row]
            lines = [" ".join(one.text for one in row) for row in board]
            left, top = min(p.box[0] for p in pieces), min(p.box[1] for p in pieces)
            right, bottom = max(p.box[0] + p.box[2] for p in pieces), max(p.box[1] + p.box[3] for p in pieces)
            score, tall = sum(p.score for p in pieces) / len(pieces), max(p.size[1] for p in pieces)
            tail = TAIL.search(" ".join(lines).upper()) if any(x <= (left + right) / 2 <= x + w and y <= (top + bottom) / 2 <= y + h for x, y, w, h in flying) else None
            if tail is None and not any(signs.read(line) for line in [*lines, " ".join(lines)]) and not any(self.translator_knows(line) or everyday(line) for line in lines):
                continue
            room = 0.35 * tall
            view = picture[max(0, int(top - room)):min(height, int(bottom + room)), max(0, int(left - room)):min(width, int(right + room)), ::-1].copy()
            self.album.sign([tail[0]] if tail else lines, [keys.get(id(p), "") for p in pieces], view, at, score,
                            tall * (0.45 if left < 4 or top < 4 or right > width - 4 or bottom > height - 4 else 1.0), CALLSIGN if tail else SIGN)     # cut off by the edge: not the view to keep
        with self._wake:
            self._wake.notify_all()

    def translator_knows(self, line: str) -> bool:
        from ..mind.tongues import by_table
        return bool(by_table(line))

    def _followed(self) -> list[tuple[str, tuple]]:
        follower = self.research.follower
        up = 1 / max(1e-6, follower._scale)
        return [(t.name, tuple(v * up for v in t.box)) for t in list(follower.tracker.shown) if not t.lost]

    def passes(self, track: Any, full: Any, scale: float, at: float, words: str) -> None:
        """On the finder's thread: a vehicle is in this picture. The view is cut out only when it is among the best of it so far."""
        if track.name.lower() not in VEHICLES:
            return
        x, y, w, h = (v / scale for v in track.box)
        if min(w, h) < LEAST_SIDE or not self.album.wants_view(track.number, w * h):
            return
        height, width = full.shape[:2]
        whole = x > 2 and y > 2 and x + w < width - 2 and y + h < height - 2
        side = 0.04 * max(w, h)
        view = full[max(0, int(y - side)):min(height, int(y + h + side)), max(0, int(x - side)):min(width, int(x + w + side)), ::-1].copy()
        if min(view.shape[:2]) >= 24:
            self.album.vehicle(track.number, words, track.colour, view, at, w * h, whole)

    # -- looking into them
    def _work(self, run: int, able: tuple[str, ...]) -> None:
        while run == self._run:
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
        self.research.record.add("snapshot", sort=one.kind, text=one.text, name=one.title, english=one.english, chance=one.chance, tries=one.tries,
                                 found=getattr(one.found, "kind", "") if one.found is not None else "")
        self.changed.emit()
        if one.done:
            self.ready.emit(one)

    def _sign(self, one: Sighting) -> bool:
        """Read once more from its best views, larger than it stood in the picture; then translated; then looked for on the map."""
        research, letters = self.research, self.letters()
        doubtful = not one.fixed and max((good for lines, (_, good) in one.said.items() if lines == one.lines), default=0.0) < SURE
        fine = doubtful and research.abilities.want("reader_fine")
        board = closely(research.nets, one, letters, fine)
        if board is not None:
            self.album.sign(board[0], one.keys, None, one.last, board[1], 0.0, one.kind, one if fine or board[1] >= SURE else None)
        land, wait = self.land(), doubtful and not fine and "reader_fine" in research.abilities.getting
        if one.text:
            said = self.translator.english(one.text, land)
            if said is None and len(one.lines) > 1:
                each = [self.translator.english(line, land) for line in one.lines]
                if any(each):
                    said = next(s for s in each if s)._replace(english=" · ".join(s.english if s else line for s, line in zip(each, one.lines)))
            if said is not None:
                one.english, one.language = said.english, said.language
            else:
                wait = wait or any(key.startswith("translate_") for key in list(research.abilities.getting))
        if one.found is None and research.scholar.online and not everyday(one.text):
            where = research.ambient.where
            near = (where.lat, where.lon) if where is not None else None
            names = [one.text, *one.lines] if len(one.lines) > 1 else [one.text]
            for name in list(dict.fromkeys(names))[:3]:
                sort = signs.read(name)
                if sort is None or sort.kind not in (signs.BUILDING, signs.STREET):
                    continue
                one.found = premises.find(name.title() if name.isupper() else name, near, land, ask=research.scholar.lookup._web)
                if one.found is not None:
                    break
        return wait

    def _callsign(self, one: Sighting) -> bool:
        """What the open networks and lists tell of an aircraft. One that belongs to a person is told by its type alone: that is seen to there."""
        if self.research.scholar.online:
            found = self.research.scholar.lookup.aircraft(one.text)
            one.name = found.title if found.title and flat(found.title) != flat(one.text) else ""
            one.rows = dict(list(found.facts.items())[:6])
        return False

    def _vehicle(self, one: Sighting) -> bool:
        """What it is, from its best views together. Which model only when that clearly leads: rather a true "estate car" than a guess."""
        import numpy as np
        if not sight.ready():
            return False
        research = self.research
        numbers = np.mean([research.eyes.numbers(crop(view, (0, 0, view.shape[1], view.shape[0]), 0.0)) for _, view in list(one.views)], axis=0)
        kind = one.text.split()[-1] if one.text else "car"
        seen = fitting(research.eyes.judge(numbers / max(float(np.linalg.norm(numbers)), 1e-6), 24), kind)
        from .research import _as_found, _leads
        seen = _as_found(seen, kind)
        best = seen.best
        one.chance = seen.chance
        if best is None or best.name.lower() in PEOPLE or seen.sure == "no" or not _leads(seen):
            return False
        name = best.name
        if best.sort == "car" and name.lower() not in BODIES and seen.chance < 60:
            name = next((g.name for g in seen.guesses if g.name.lower() in BODIES), "")
        one.name = name
        if name and name.lower() not in BODIES and best.sort in ("car", "vehicle") and research.scholar.online:
            if name not in self._about:
                self._about[name] = research.scholar.lookup.about(name, best.sort, news=False)
            about = self._about[name]
            one.rows = {**({"What it is": about.line[:110]} if about.line else {}), **dict(list(about.facts.items())[:4])}
        return False

    # -- the list at the left
    def list_them(self) -> None:
        """On the window's thread. The latest first; signs and vehicles by turns, so that neither pushes the other out."""
        if not self.research.follower.on or self.host.ignoring or self.host._away:
            return self.panel.clear()
        screen = self.host.manager._screen_for(QPointF(self.host.manager._pointer()))
        room = 4 if screen.height() < 1000 else 6 if screen.height() < 1300 else 8
        written = [one for one in (*self.album.known(SIGN), *self.album.known(CALLSIGN)) if one.done and one.sure and (one.told or everyday(one.text) or len(flat(one.text)) >= 4)]
        driven = self._apart(one for one in self.album.known(VEHICLE) if one.done or one.views)
        written.sort(key=lambda one: (one.told, one.first))
        chosen = (written[-max(room - 3, room - len(driven)):] + driven[-max(3, room - len(written)):])[-room:] if driven else written[-room:]
        chosen.sort(key=lambda one: -one.first)
        rows = [self._row(one) for one in chosen]
        sheet = self.research.follower.sheet
        self.panel.show_rows(TITLE, rows, QPointF(sheet.geometry().center()) if sheet is not None else QPointF())

    @staticmethod
    def _apart(vehicles: Iterable[Sighting]) -> list[Sighting]:
        """One of each sort: ten grey cars are one line."""
        out: dict[str, Sighting] = {}
        for one in vehicles:
            out[one.title.lower()] = one
        return list(out.values())

    def _row(self, one: Sighting) -> Row:
        if one.kind == VEHICLE:
            line = one.rows.get("What it is", "") or ("" if one.done else "looking closer")
            title = one.title
        else:
            title = one.title
            found = one.found
            what = " · ".join(filter(None, (getattr(found, "kind", ""), getattr(found, "serves", "")))) if found is not None else one.name or everyday(one.text) or signs_kind(one.text)
            line = " · ".join(dict.fromkeys(filter(None, (f"“{one.english}”" if one.english else "", what))))
        return Row({VEHICLE: "▣", CALLSIGN: "✈"}.get(one.kind, "≡"), title[:1].upper() + title[1:80], line[:110], self._picture(one), "" if one.kind == VEHICLE else "read")

    def _picture(self, one: Sighting) -> Optional[QImage]:
        if not one.views:
            return None
        good, view = one.views[0]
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
        boards = signs.whole(nets.writing(view[..., ::-1], 0.6, longest=large, letters=letters, fine=fine))
        if not boards:
            continue
        board = max(boards, key=lambda board: sum(len(p.text) for row in board for p in row))
        pieces, lines = [p for row in board for p in row], [" ".join(p.text for p in row) for row in board]
        score = sum(p.score for p in pieces) / len(pieces)
        if not any(alike(a, b) for a in lines for b in one.lines) and len(flat("".join(lines))) < (0.6 if fine else 1.0) * len(flat(one.text)) or len(flat("".join(lines))) < 0.9 * read_well:
            continue                    # a corner of it only
        if best is None or score * len(flat("".join(lines))) > best[1] * len(flat("".join(best[0]))):
            best = (lines, score)
        if score >= (0.8 if fine else SURE):
            break
    return best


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

