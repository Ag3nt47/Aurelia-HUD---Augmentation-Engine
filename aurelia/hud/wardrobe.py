"""What somebody wears and carries, once the pointer rests on them: in a video that plays, or on a photo.

Only the one person who is pointed at is looked at, one at a time, and only their clothes and what else is plain to see. The
picture of them is kept in memory for as long as the window stands, and nowhere else. ``aurelia.mind.clothes`` does the looking, on
one thread of its own; the last one pointed at is the only one that is looked at.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Optional

from PySide6.QtCore import QObject, QTimer, Signal

from ..mind import clothes, eyes as sight
from ..mind.abilities import BY_KEY, megabytes
from ..mind.tracks import Track
from ..spatial.storyteller import Story, fresh

log = logging.getLogger("aurelia.hud")
STORY = "aurelia-video-person"
READ_S = 12.0                   # a window is there to be read, and its buttons to be reached, for so long after the pointer has left the person
LONGEST_S = 60.0                # and for so long it waits for an answer
PHOTO_REST_S = 1.0              # a photo is looked through for people when the pointer has rested on it for so long
FETCH_S = 900.0                 # so long a download is waited for
LARGEST = 1400                  # a picture of somebody is looked at no larger than this
LOOKING = "Looking at what they wear and carry…"
NOTHING = "Nothing I can make out for certain"
WIDTH, HEIGHT, GAP, TAB = 920, 560, 10, 34     # of the sheet, in pixels, shaped like the window it stands in; what is between two pieces, and the room for a name


@dataclass
class _Person:
    """The one she is on."""

    picture: Any = field(repr=False)
    body: tuple[float, float, float, float]         # where they are in it
    number: Optional[int] = None                    # in a video
    spot: Optional[tuple[float, float, float, float]] = None        # on the screen, in a photo
    turn: int = 0                                   # which picture was on the screen: another one, and this is over
    story: str = field(default_factory=lambda: f"{STORY}-{fresh()}")
    began: float = field(default_factory=time.monotonic)
    left: float = 0.0                               # when the pointer left them, or they left the picture
    known: float = 0.0                              # when all that was found stood in the window
    line: str = LOOKING
    worn: Optional[clothes.Worn] = None
    better: Any = field(default=None, repr=False)                              # a larger view of them that came while she looked


def body_in(picture: Any) -> tuple[float, float, float, float]:
    """Where somebody is in a picture that the follower cut out of the video: it leaves a little room on every side, and
    less where they stood at the edge."""
    height, width = picture.shape[:2]
    side = 0.035 * max(height, width)
    return side, side, max(1.0, width - 2 * side), max(1.0, height - 2 * side)


def _fitted(piece: Any, width: int, height: int) -> Any:
    import cv2
    scale = min(width / piece.shape[1], height / piece.shape[0])
    return cv2.resize(piece, (max(1, round(piece.shape[1] * scale)), max(1, round(piece.shape[0] * scale))), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)


def sheet(picture: Any, pieces: list[clothes.Piece]) -> tuple[bytes, list[dict[str, Any]]]:
    """One picture of it all: the person at the left, every piece beside them. The picture file, and where on it each piece is."""
    import cv2
    import numpy as np
    person = _fitted(picture, 330 if pieces else WIDTH, HEIGHT)
    if not pieces:
        return cv2.imencode(".jpg", person, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes(), []
    across = 1 if len(pieces) <= 3 else 2
    down = -(-len(pieces) // across)
    left = person.shape[1] + 2 * GAP
    wide, tall = (WIDTH - left) // across - GAP, (HEIGHT - (down - 1) * GAP) // down
    whole = np.full((HEIGHT, WIDTH, 3), (24, 18, 14), np.uint8)
    whole[(HEIGHT - person.shape[0]) // 2:][:person.shape[0], :person.shape[1]] = person
    marks = []
    for n, piece in enumerate(pieces):
        x, y = left + n % across * (wide + GAP), n // across * (tall + GAP) + TAB
        crop = _fitted(piece.picture, wide - 8, tall - TAB - 8)
        a, b = x + (wide - crop.shape[1]) // 2, y + (tall - TAB - crop.shape[0]) // 2
        whole[b:b + crop.shape[0], a:a + crop.shape[1]] = crop
        marks.append({"id": f"piece{n}", "label": piece.name[:48], "x": x / whole.shape[1], "y": y / HEIGHT, "w": wide / whole.shape[1], "h": (tall - TAB) / HEIGHT})
    return cv2.imencode(".jpg", whole, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes(), marks


class Wardrobe(QObject):
    _told = Signal(object)                          # more is known about this one
    _people = Signal(object, object, object)        # of which picture, what was seen of it, and where people are in that

    def __init__(self, research: Any) -> None:
        super().__init__(research)
        self.research, self.host = research, research.host
        self.on: Optional[_Person] = None
        self.links: dict[str, str] = {}             # what the buttons open
        self._photo: tuple[Any, Any, list] = (None, None, [])       # the photo that was looked through, and who is on it
        self._wake, self._open = threading.Condition(), True
        self._next: Any = None                      # a person, or a photo to look through. One place only: who is no longer pointed at drops out
        self._thread: Optional[threading.Thread] = None
        self._told.connect(self._show)
        self._people.connect(self._looked_through)
        self._timer = QTimer(self, interval=300)
        self._timer.timeout.connect(self.tick)
        self._timer.start()

    def close(self) -> None:
        self._timer.stop()
        self.on = None
        with self._wake:
            self._open, self._next = False, None
            self._wake.notify_all()

    # -- who is pointed at, on the window's thread
    def rests_on(self, track: Track) -> None:
        """The pointer came to rest on somebody in the video."""
        if self.on is not None and self.on.number == track.number:
            self.on.left = 0.0
            return
        picture = self.research.follower.cut(track, LARGEST)
        self.leave()
        if picture is None:                         # no picture of them: nothing is said
            self.research.follower.lets_go(track.number)
            return
        self._begin(_Person(picture, body_in(picture), number=track.number))
        self.research.follower.called("ANALYZING")

    def sees(self, number: int, pictures: list) -> bool:
        """On a thread of its own: the best views of the one who is followed. Whether it is who she is on."""
        one = self.on
        if one is None or one.number != number or not pictures:
            return False
        if pictures[0].shape[0] * pictures[0].shape[1] > 1.4 * one.picture.shape[0] * one.picture.shape[1]:
            one.better = pictures[0]
        return True

    def _begin(self, one: _Person) -> None:
        research = self.research
        if research.pointed is not None:            # the window about the car the pointer was on before
            standing = research.scholar.standing
            if standing is not None and standing.track == research.pointed:
                self.host._back.emit(standing.story)
            research.pointed = None
        one.turn = research._turns
        self.on = one
        self.host.manager.afresh.add(one.story)     # each is somebody else: none goes on from the one before
        self.host.sounds.play("lock")
        self._show(one)
        self._ask(one)

    def leave(self) -> None:
        """On to somebody or something else: the window about this one goes."""
        one, self.on, self.links = self.on, None, {}
        if one is None:
            return
        if one.number is not None:
            self.research.follower.lets_go(one.number)
        self.host._back.emit(one.story)

    def tick(self) -> None:
        now, one = time.monotonic(), self.on
        if self.host.ignoring or self.host._away:
            return self.leave()
        if one is not None:
            story = self.host.manager.stories.get(one.story)
            if story is None or story.state != "open" or len(story.closed) >= len(story.frames) > 0:
                self.on, self.links = None, {}      # closed by hand: it does not come again for the same one by itself
                if one.number is not None and self.research.follower.tracker.locked == one.number:
                    self.research.follower.unlock()
                return
            if one.number is None and one.turn != self.research._turns:
                return self.leave()                 # another picture is there now
            if self._held(one, story):
                one.left = 0.0
            else:
                one.left = one.left or now
                if now - one.left > LONGEST_S or one.known and min(now - one.left, now - one.known) > READ_S:
                    return self.leave()
        self._on_a_photo(now)

    def _held(self, one: _Person, story: Any) -> bool:
        """Whether the pointer is on them still, or on the window about them."""
        if story.under_pointer or any(frame.by_hand for frame in story.frames.values()) or self.host.manager._focus.get("lock", ("",))[0] == one.story:
            return True
        x, y, _ = self.research.scholar.point
        if self.host._covered((x, y)):
            return False
        if one.spot is not None:
            return one.spot[0] <= x <= one.spot[0] + one.spot[2] and one.spot[1] <= y <= one.spot[1] + one.spot[3]
        follower = self.research.follower
        track = follower.tracker.track(one.number) if follower.on else None
        if track is None:                           # out of the picture: the pointer may take somebody else now
            follower.lets_go(one.number)
            return False
        return not track.lost and follower.tracker.locked == one.number and follower._is_on(track)

    # -- on a photo
    def _on_a_photo(self, now: float) -> None:
        research = self.research
        look = research.scholar.look
        look = look.whole or look if look is not None else None
        x, y, since = research.scholar.point
        if research.follower.on or look is None or look.about != "picture" or look.moving or look.picture is None or now - since < PHOTO_REST_S or self.host._covered((x, y)):
            return
        left, top, width, height = look.area
        if not (left <= x < left + width and top <= y < top + height):
            return
        if self._photo[0] is not look:
            self._photo = (look, None, [])
            if research.abilities.has("finder"):    # it comes with her own look at the photo: until then she cannot tell who is on it
                self._ask(look)
            else:
                self._photo = (None, None, [])
            return
        _, view, boxes = self._photo
        if view is None:
            return
        px, py = (x - view.left) / view.scale, (y - view.top) / view.scale
        under = [box for box in boxes if box[0] <= px < box[0] + box[2] and box[1] <= py < box[1] + box[3]]
        if not under:
            return
        box = min(under, key=lambda b: b[2] * b[3])
        spot = view.on_screen(box)
        if self.on is not None and self.on.spot == spot:
            return
        side = 0.08 * max(box[2:])
        a, b = max(0, int(box[0] - side)), max(0, int(box[1] - side))
        picture = view.picture[b:int(box[1] + box[3] + side), a:int(box[0] + box[2] + side)].copy()
        if min(picture.shape[:2]) < 24:
            return
        self.leave()
        self._begin(_Person(picture, (box[0] - a, box[1] - b, box[2], box[3]), spot=spot))

    def _looked_through(self, look: Any, view: Any, boxes: list) -> None:
        if self._photo[0] is look:
            self._photo = (look, view, boxes)

    # -- the window
    def _show(self, one: _Person) -> None:
        if one is not self.on:                      # no longer the one who is pointed at
            return
        worn = one.worn or clothes.Worn()
        jpeg, marks = sheet(one.picture, worn.pieces)
        story = Story(one.story, "What they wear and carry", ttl_seconds=900)
        beside = worn.said()
        caption = f"{beside}. Looking on…" if beside and one.line == LOOKING else one.line or beside or ("As seen, with what I can make out" if worn.pieces else NOTHING)
        story.image("seen", "WHAT THEY WEAR AND CARRY", "Somebody in the picture, and what they wear and carry", jpeg, kind="jpeg", caption=caption, regions=marks, slot="secondary_right")
        wanted = sorted(sorted((p for p in worn.pieces if p.shop), key=lambda p: -p.score)[:6], key=worn.pieces.index)      # so many buttons a window holds
        self.links = {f"link{n}": piece.shop for n, piece in enumerate(wanted)}
        if wanted:
            story.actions("do", "FIND ONE LIKE IT", {f"link{n}": piece.name[:1].upper() + piece.name[1:48] for n, piece in enumerate(wanted)}, slot="secondary_right")
        self.host._on_scene(story.build())
        self.host.manager.open_all(one.story)
        if not one.line:
            one.known = time.monotonic()
            self.host.sounds.play("found")
            if one.number is not None and self.research.follower.tracker.locked == one.number:
                self.research.follower.called("")
            if not worn.pieces and not beside and one.number is not None:      # in a video, and nothing was to be seen: its window has nothing to say
                QTimer.singleShot(2500, self.host, lambda: self.host._back.emit(one.story))
            self.research.record.add("clothes", pieces=len(worn.pieces), ms=round((one.known - one.began) * 1000))      # how many, and nothing about whom

    def outbound(self, message: dict) -> bool:
        if not str(message.get("storyline_id", "")).startswith(STORY):
            return False
        address = self.links.get(message.get("action_id", "")) if message.get("type") == "USER_ACTION" and self.on is not None and message["storyline_id"] == self.on.story else None
        if address:
            self.research.record.add("opened", what="something like a piece of clothing", address=address)
            self.host.guide._open([address])
        return True

    # -- the looking, on its own thread
    def _ask(self, wanted: Any) -> None:
        with self._wake:
            if not self._open:
                return
            self._next = wanted
            if self._thread is None:
                self._thread = threading.Thread(target=self._work, name="aurelia-wardrobe", daemon=True)
                self._thread.start()
            self._wake.notify_all()

    def _work(self) -> None:
        while True:
            with self._wake:
                self._wake.wait_for(lambda: not self._open or self._next is not None)
                if not self._open:
                    return
                wanted, self._next = self._next, None
            try:
                if isinstance(wanted, _Person):
                    self._study(wanted)
                else:
                    self._look_through(wanted)
            except RuntimeError:                    # she is being closed
                return
            except Exception:
                log.exception("Looking at clothes failed")
                if isinstance(wanted, _Person):
                    wanted.line, wanted.worn = "", clothes.Worn()
                    self._told.emit(wanted)

    def _look_through(self, look: Any) -> None:
        """Who is on a photo, and where: only so far as to know whom the pointer is on."""
        view = look.sharp or self.research._view(look.area, 1600)
        if view is not None:
            self._people.emit(look, view, [seen.box for seen in self.research.nets.things(view.picture, 0.45, soon=True) if seen.name == "Person" and seen.box[3] > 60])

    def _quick(self, picture: Any) -> list:
        nets = self.research.nets
        find = nets.things if self.research.abilities.has("finder") else nets.moving if self.research.abilities.has("tracker") else None
        return find(picture, 0.3) if find is not None else []

    def _study(self, one: _Person) -> None:
        still = lambda: self.on is one and self._open
        if not self._able(one, still):
            return
        numbers = self.research.eyes.numbers if sight.ready() else None
        while still():
            if one.better is not None:              # seen better since: that is the picture that is looked at
                one.picture, one.better = one.better, None
                one.body = body_in(one.picture)
            worn = clothes.look(one.picture, one.body, self.research.nets.seek, self._quick(one.picture), numbers, still, lambda some: self._some(one, some),
                                lambda: self._lines(one.picture, one.body), self._country())
            if not still():
                return
            if one.better is not None and not worn.pieces:
                continue
            one.worn, one.line = worn, ""
            self._told.emit(one)
            return

    def _country(self) -> str:
        ambient = getattr(self.research, "ambient", None)
        where = getattr(ambient, "where", None)
        return (where.country if where is not None else "") or getattr(ambient, "land", "") or ""

    def _lines(self, picture: Any, body: tuple[float, float, float, float]) -> list[str]:
        """What stands on their clothes. ``outfit.told`` picks out of it what may be told, and the rest is dropped there."""
        if not self.research.abilities.has("reader"):
            return []
        found = self.research.nets.writing(picture, 0.7, longest=960, soon=True)
        return [one.text for one in found if body[0] <= one.box[0] + one.box[2] / 2 <= body[0] + body[2] and body[1] <= one.box[1] + one.box[3] / 2 <= body[1] + body[3]]

    def _some(self, one: _Person, some: clothes.Worn) -> None:
        """The first of it, while she looks on."""
        one.worn = some
        self._told.emit(one)

    def _able(self, one: _Person, still: Any) -> bool:
        """Whether she can find things by their names. If not yet, it is fetched, and the window says so meanwhile."""
        abilities, until = self.research.abilities, time.monotonic() + FETCH_S
        while still():
            if abilities.want("seeker", "to make out clothes"):
                if one.line != LOOKING:
                    one.line = LOOKING
                    self._told.emit(one)
                return True
            share = abilities.getting.get("seeker")
            line = f"I am fetching what I need to make out clothes: {share} %" if share is not None else f"I cannot make out clothes yet: I need {megabytes(BY_KEY['seeker'].size)} for that"
            if line != one.line:
                one.line = line
                self._told.emit(one)
            if time.monotonic() > until:
                return False
            time.sleep(0.5)
        return False
