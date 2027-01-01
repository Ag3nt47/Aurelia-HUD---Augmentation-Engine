"""The scene manager: every open storyline, its windows, what is in focus and when it folds away.

It takes messages that have come off the bus (``handle``), checks each one again against the
contract, and turns it into windows, leader lines and a briefing. What the person does comes
back out through ``outbound`` as SYNC_FOCUS, USER_ACTION, WINDOW_CLOSED and SCENE_RESOLVE.
It never runs anything a scene asks for: an action is reported to the app that drew it.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Optional

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication

from . import rails, themes
from .animator import Animator
from .briefing import BriefingPolicy, recap, script_for
from .dock import CaptionBar, EdgeDock, Pill
from .journal import Journal
from .layout import card_size, size_for
from .link_overlay import Leader, LinkOverlay
from .narrator import BriefingDirector
from .schema import (
    WHOLE_WINDOW, Beat, SceneError, SceneResolve, SceneSpawn, SyncFocus, WindowSpec, accept, focus_targets, window_keys,
)
from .widgets import BaseFrame, action_deck, build
from .widgets.base_frame import HEADER
from .widgets.action_deck import ActionDeckView

log = logging.getLogger("aurelia.spatial")

MAX_OPEN = 6
MAX_REMEMBERED = 12
RECAP = "aurelia:recap"
#: Storylines whose place was asked for by name ("top_left"): that counts for more than a tidy share between the columns.
NAMED_SIDE = ("aurelia-widgets-", "widget.")
#: Where things stand, always: what she is looking into this moment to the right; every map at the top left, as in a game; and what
#: is known by now, a task, a note and all the rest to the left under it.
RESEARCH = ("aurelia-report", "aurelia-trace", "aurelia-vehicle", "aurelia-intel", "aurelia-found", "aurelia-video-sign", "aurelia-video-person", "aurelia-video-now", "aurelia-proof", "aurelia-clearing", "aurelia-advice", "aurelia-skin", "news")


def side_of(storyline: str, kind: str) -> str:
    """The column a window belongs in: "left" or "right"."""
    return "right" if kind != "map_pin" and storyline.startswith(RESEARCH) else "left"


FOCUS_SEND_MS = 45
REMOTE_FOCUS_MS = 8000
TTL_RETRY_MS = 10_000
#: Which focus wins when several are live: the person's own pointer first.
LAYERS = ("hover", "lock", "remote", "narration")


@dataclass
class _Story:
    scene: SceneSpawn
    state: str = "open"                      # held | open | resolved
    frames: dict[str, BaseFrame] = field(default_factory=dict)
    revealed: set[str] = field(default_factory=set)
    closed: set[str] = field(default_factory=set)
    under_pointer: set[str] = field(default_factory=set)
    unrolled: set[str] = field(default_factory=set)          # opened by a click on its title
    sizes: dict[str, float] = field(default_factory=dict)   # so many times as tall as by itself
    sides: dict[str, str] = field(default_factory=dict)     # the column each window stands in
    anchor: QPointF = field(default_factory=QPointF)
    summary: str = ""
    local_only: bool = False                 # recalled from the dock: the provider has moved on
    timer: Optional[QTimer] = None
    opened: float = field(default_factory=time.time)

    @property
    def title(self) -> str:
        return self.scene.title or self.scene.hypothesis or (self.scene.windows[0].title if self.scene.windows else self.scene.storyline_id)

    @property
    def severity(self) -> str:
        order = ("critical", "warning", "info", "neutral")
        return min((window.severity for window in self.scene.windows), key=order.index, default="info")


#: The room the box about what the pointer is on keeps at the head of a column that has windows in it.
GUEST_ROOM = 232
#: So near to a column the pointer counts as coming to it, in pixels to either side.
HAND_NEAR = 90
#: So long a window may be in the way of what the pointer passes while it travels: it may be on its way to that window.
HAND_S = 0.7
RESTS_S = 0.15          # it rests when it has not moved for so long: two looks in one instant do not make it rest


class _Away:
    """Holds the place of a guest of a column that is not shown this moment."""

    def __init__(self, key: int, sides: dict) -> None:
        self.key, self.side, self._sides = key, sides.get(key, ""), sides

    def wanted(self) -> int:
        return 0

    def put(self, rect) -> None:
        pass


class SceneManager(QObject):
    outbound = Signal(dict)
    changed = Signal()
    placed = Signal()        # a window came, went or moved; when it comes, before it is on the screen

    def __init__(self, theme: str | dict[str, Any] | None = None, *, policy: Optional[BriefingPolicy] = None,
                 journal: Optional[Journal] = None, voice=None, motion: bool = True, screen: Optional[QRect] = None,
                 pointer: Optional[Callable[[], QPoint]] = None, now: Callable[[], datetime] = datetime.now,
                 parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._followed = ""                     # the storyline that was last named as the one before
        #: Storylines whose scenes each stand alone, so none is told as following on from the last.
        self.afresh: set[str] = set()
        #: What stays free at the edges, and what is looked at: (box, how much it matters). In the units windows are placed in.
        self.room: Callable[[], tuple[list, list]] = lambda: ([], [])
        #: Whether every window stands where it belongs, whatever goes by: over a playing video, where signs and people pass the edges
        #: all the time. A window that had to step aside before goes back.
        self.fixed: Callable[[], bool] = lambda: False
        #: Storylines of her own that a richer view draws than their component has: storyline -> what makes it. No app outside can add one.
        self.makers: dict[str, Callable[[WindowSpec, dict[str, Any]], Any]] = {}
        #: What else stands in the columns: has ``wanted() -> int`` (its height, 0 for nothing), ``put(rect)``, ``side`` and ``rank``.
        #: A list has ``place``, the column it belongs in, ``shorter()``, the lesser heights it may have, and ``foot``, over 0 when it stands under the windows.
        self.guests: list[Any] = []
        self.tokens = themes.resolve(theme)
        self.policy = policy or BriefingPolicy()
        self.journal = journal if journal is not None else Journal()
        self.motion = motion
        self._screen = screen
        self._pointer = pointer or QCursor.pos
        self._now = now
        self.stories: dict[str, _Story] = {}
        self.overlay = LinkOverlay(self.tokens, motion=motion)
        self.animator = Animator(self.overlay, motion=motion, parent=self)
        self.dock = EdgeDock(self.tokens, screen)
        self.caption = CaptionBar(self.tokens, screen, motion=motion)
        self.director = BriefingDirector(voice, self)
        self._focus: dict[str, tuple[str, str, str]] = {}   # layer → (storyline, window, key)
        self._pending_focus: Optional[dict] = None
        self._focus_timer = QTimer(self)
        self._focus_timer.setSingleShot(True)
        self._focus_timer.setInterval(FOCUS_SEND_MS)
        self._focus_timer.timeout.connect(self._send_focus)
        self._remote_timer = QTimer(self)
        self._remote_timer.setSingleShot(True)
        self._remote_timer.timeout.connect(lambda: self._set_focus("remote", None))
        self._widths: dict[tuple, int] = {}                 # how wide the columns of each screen are now
        self._besides: dict[tuple, str] = {}                # and where they stand: both on that side of what is looked at, "" for one at each edge
        self._room: dict[int, tuple] = {}       # the room a guest of a column keeps while windows stand under it, and on which screen
        self._room_side: dict[int, str] = {}
        self._set_out = self._moved = 0.0       # since when the pointer travels, and when it last moved
        self._pointer_was: Optional[tuple] = None       # where the pointer was when the windows were last put in order
        self.frozen = False                     # asked to hold all windows as they are: see ``freeze``
        self._back_later: set[str] = set()
        self.always: set[str] = set()           # stories whose names begin so are never held back for want of room: one stands at a time, about what is looked at
        self._settling = QTimer(self)
        self._settling.setSingleShot(True)
        self._settling.setInterval(260)         # when one has folded away, the others close the gap
        self._settling.timeout.connect(self._settle)
        self.director.beat.connect(self._on_beat)
        self.director.finished.connect(self._on_briefed)
        self.director.changed.connect(self._sync_caption)
        self.caption.control.connect(self._on_control)
        self.dock.pill_clicked.connect(self.open_pill)
        self.dock.pill_dismissed.connect(self.dismiss_pill)

    # -- messages in --------------------------------------------------------------------------
    def handle(self, raw: Any, *, narrate: bool = True) -> bool:
        """Takes one message from the bus. False when it was refused; nothing is shown then.
        Without ``narrate`` a new storyline opens all its windows at once and is not read out."""
        if self._over:                          # an answer from the web that comes when she has been closed opens nothing: nobody would close it
            return False
        storyline_id = raw.get("storyline_id") if isinstance(raw, dict) else None
        story = self.stories.get(storyline_id) if isinstance(storyline_id, str) else None
        try:
            accepted = accept(raw, onto=story.scene if story and story.state != "resolved" else None)
        except SceneError as error:
            log.warning("Refused a scene message: %s", error)
            return False
        for note in accepted.dropped:
            log.info("Dropped from storyline %s: %s", storyline_id, note)
        message = accepted.message
        if isinstance(message, SceneSpawn):
            self._spawn(message, narrate)
        elif isinstance(message, SyncFocus):
            self._remote_focus(message)
        elif isinstance(message, SceneResolve):
            self._resolve(message.storyline_id, message.summary_badge, message.resolved_by or "agent",
                          pill=message.collapse_mode == "retract_to_pill", tell=False)
        else:
            return False  # USER_ACTION and WINDOW_CLOSED are what a HUD sends, not what it is sent
        self.changed.emit()
        return True

    # -- opening and updating -----------------------------------------------------------------
    def _spawn(self, scene: SceneSpawn, narrate: bool = True) -> None:
        story = self.stories.get(scene.storyline_id)
        self._back_later.discard(scene.storyline_id)
        if story and story.state == "open":
            self._update(story, scene)
            return
        if story:
            self._forget(story)
        earlier = None if scene.storyline_id in self.afresh or scene.storyline_id.startswith("aurelia-found") else self.journal.earlier(scene.storyline_id, scene.title)
        story = _Story(scene)
        self.stories[scene.storyline_id] = story
        self.journal.opened(scene.storyline_id, story.title, scene.provider or "")
        wants_voice = not scene.briefing or scene.briefing.voice == "auto"
        mode = self.policy.mode(self._now(), wants_voice)
        crowded = sum(1 for other in self.stories.values() if other.state == "open") > MAX_OPEN and not scene.storyline_id.startswith(tuple(self.always))
        if mode == "held" or crowded:
            story.state = "held"
            self.dock.put(Pill(scene.storyline_id, story.title, "held", story.severity))
            return
        self._open(story, speak=mode == "full", earlier=earlier, narrate=narrate)

    def open_all(self, storyline_id: str) -> None:
        """Every window of a storyline at once, also while it is still being told."""
        story = self.stories.get(storyline_id)
        if story and story.state == "open":
            self._reveal_all(story)

    def _anchor(self, scene: SceneSpawn) -> QPointF:
        anchor = scene.anchor
        if anchor and anchor.mode == "edge_dock":
            return self.dock.home(scene.storyline_id) - QPointF(360, 0)
        if anchor and anchor.screen_coords:
            return QPointF(float(anchor.screen_coords[0]), float(anchor.screen_coords[1]))
        return QPointF(self._pointer())

    def _screen_for(self, point: QPointF) -> QRect:
        if self._screen is not None:
            return self._screen
        screen = QGuiApplication.screenAt(point.toPoint()) or QGuiApplication.primaryScreen()
        return screen.availableGeometry() if screen else QRect(0, 0, 1280, 720)

    def _make_frames(self, story: _Story, window_ids: list[str]) -> None:
        scene = story.scene
        for window_id in window_ids:
            frame = self._build(scene, scene.window(window_id))
            self._connect(story, frame)
            story.frames[window_id] = frame
        self.tidy()

    def _build(self, scene: SceneSpawn, spec: WindowSpec) -> BaseFrame:
        maker = self.makers.get(scene.storyline_id)
        return build(spec, self.tokens, scene.provider or "") if maker is None else BaseFrame(spec, maker(spec, self.tokens), self.tokens, scene.provider or "")

    def _tall(self, story: _Story, spec: WindowSpec, frame: BaseFrame, wide: int) -> int:
        """Its height in a column: what its view says when it has a say, else what it holds; and larger or smaller when that was asked for."""
        own = getattr(frame.content, "wanted_height", None)
        return max(HEADER + 40, round((own(wide) if own is not None else self._height(spec, wide)) * story.sizes.get(spec.id, 1.0)))

    def resize(self, storyline_id: str, times: float) -> bool:
        """The windows of a storyline so many times as tall as they are by themselves. False when it is not open."""
        story = self.stories.get(storyline_id)
        if story is None or story.state != "open":
            return False
        story.sizes = {window.id: max(0.5, min(2.5, times)) for window in story.scene.windows}
        self.tidy(free=True)
        return True

    @staticmethod
    def _height(spec: WindowSpec, wide: int) -> int:
        """How tall it is in a column: what is meant to be wider needs more lines there, up to a limit."""
        width, height = card_size(spec.component, spec.data()) or size_for(spec.component, len(window_keys(spec)))
        if spec.component in ("map_pin", "image_canvas", "chart"):
            return round(min(height, wide * 0.72))
        if spec.component == "action_deck":
            return action_deck.height_for(len(spec.data().actions), bool(spec.data().prompt), wide) + HEADER + 14
        return round(min(460, 40 + (height - 40) * min(1.5, max(1.0, width / wide))))

    def _pointer_on(self, story: _Story, window_id: str, inside: bool) -> None:
        (story.under_pointer.add if inside else story.under_pointer.discard)(window_id)
        if not inside and getattr(self, "_waits", False):
            self._settling.start()              # it was left where it stood for the hand's sake: now it takes its place

    def _settle(self) -> None:
        """The others close the gap that one left. Not while the pointer is on one of them: a button does not slide away
        under the hand that is about to press it. They close up once it has left."""
        if any(story.under_pointer for story in self.stories.values() if story.state == "open"):
            self._settling.start()
            return
        self.tidy()

    def tidy(self, free: bool = False) -> None:
        """Every window into its column at the edge. One that was dragged somewhere stays there, and the others leave it room.
        So does the one the pointer is on: more may be found while a hand is on its way to a button, and the button is
        still there when it arrives. It goes to its place once the pointer has left. ``free``: that one too, because it
        was asked to open."""
        self._settling.stop()
        if self._over:
            return
        self._waits = False
        keep, subject = self.room()
        fixed = self.fixed()
        home = lambda side, wish: side if not fixed or side == wish else ""       # noqa: E731
        columns: dict[tuple, list[tuple[rails.Piece, Any]]] = {}
        widths: dict[tuple, int] = {}

        def across(screen: tuple) -> int:
            """The width of the columns there. While windows stand in them it only shrinks: they do not pump as one looks about."""
            if screen not in widths:
                fits = rails.fitting(screen, subject)
                widths[screen] = min(fits, self._widths.get(screen, fits))
            return widths[screen]

        besides: dict[tuple, str] = {}

        def beside(screen: tuple) -> str:
            """Where the columns stand there: both on one side of a picture that lies against the other edge, or one at
            each edge. It is told anew while the pointer is on what is looked at. On its way to one of her buttons it is
            on nothing, and the columns stay where the buttons are."""
            if screen not in besides:
                found = rails.aside(screen, subject)
                now = found[0] if found is not None and found[1] >= across(screen) else ""
                besides[screen] = now if rails.sure(subject) or screen not in self._besides else self._besides[screen]
            return besides[screen]

        here, strips, near = self._pointer(), {}, False
        moved = self._pointer_was is not None and abs(here.x() - self._pointer_was[0]) + abs(here.y() - self._pointer_was[1]) > 3
        now = time.monotonic()
        if moved:
            self._moved = now
        travels = moved or now - self._moved < RESTS_S
        if not travels:
            self._set_out = 0.0
        elif not self._set_out:
            self._set_out = now
        setting_out = travels and now - self._set_out < HAND_S
        stands: set[tuple] = set()              # the screens where windows are left where they are in this round

        def hand_at(screen: tuple) -> str:
            """The column of that screen the pointer is in or right beside: "left", "right", or neither."""
            if screen not in strips:
                strips[screen] = ""
                for side, (x, y, w, h) in rails.columns(screen, subject, across(screen), beside(screen)).items():
                    if x - HAND_NEAR <= here.x() <= x + w + HAND_NEAR and y <= here.y() <= y + h:
                        strips[screen] = side
            return strips[screen]

        for story in sorted((s for s in self.stories.values() if s.state == "open"), key=lambda s: s.opened):
            screen = self._screen_for(story.anchor).getRect()
            for n, window in enumerate(story.scene.windows):
                frame = story.frames.get(window.id)
                if frame is None or window.id in story.closed:
                    continue
                if frame.by_hand:
                    keep = [*keep, frame.geometry().getRect()]
                    continue
                # Where the pointer is counts, and not only whether Windows has said yet that it is on the window.
                on_it = window.id in story.under_pointer or frame.geometry().contains(here) and not self.animator.busy(f"{story.scene.storyline_id}/{window.id}")
                if not free and (self.frozen or on_it) and frame.isVisible() and frame.height() > 1:
                    keep, self._waits = [*keep, frame.geometry().getRect()], True
                    stands.add(screen)
                    if window.id not in story.under_pointer:
                        near = True             # nobody may tell when it has left: looked at again
                    continue
                # A hand is in this column or coming to it: what stands there stands still, whatever comes or goes
                # meanwhile. What is new finds a place around it, and all close up once the hand is elsewhere.
                if (not free and frame.isVisible() and frame.height() > 1 and story.sides.get(window.id) and story.sides.get(window.id) == hand_at(screen)
                        and not self.animator.busy(f"{story.scene.storyline_id}/{window.id}")):
                    keep, near = [*keep, frame.geometry().getRect()], True
                    stands.add(screen)
                    continue
                # It left a line free that was being read, and the pointer has just gone from there, perhaps to this very window.
                # Where it is in nobody's way it waits until the pointer rests: only then the gap is closed. The room that is kept free
                # about the pointer itself comes along with the hand, and does not push away what the hand is reaching for.
                if (not free and travels and frame.isVisible() and frame.height() > 1 and story.sides.get(window.id) and not frame.rolled
                        and not self.animator.busy(f"{story.scene.storyline_id}/{window.id}") 
                        and (setting_out or not any(frame.geometry().intersects(QRect(*box)) for box in keep))):
                    keep, near = [*keep, frame.geometry().getRect()], True
                    stands.add(screen)
                    continue
                named = story.scene.storyline_id.startswith(NAMED_SIDE)
                wish = {"primary_left": "left", "secondary_right": "right"}.get(window.slot, "") if named else side_of(story.scene.storyline_id, window.component)
                on_top = window.component == "map_pin" and not named
                piece = rails.Piece((story.scene.storyline_id, window.id), self._tall(story, window, frame, across(screen)), home(story.sides.get(window.id, ""), wish), wish,
                                    (on_top, story.opened, -n), window.id in story.unrolled or window.id in story.under_pointer, firm=True, top=on_top)
                columns.setdefault(screen, []).append((piece, (story, window.id, frame)))
        shown = [guest for guest in self.guests if guest.wanted()]
        moving, self._pointer_was = moved, (here.x(), here.y())
        head = next((guest for guest in shown if not hasattr(guest, "place")), None)
        for guest in sorted(shown, key=lambda guest: getattr(guest, "foot", 0)):
            tall, screen = guest.wanted(), self._screen_for(guest.about()).getRect()
            # The box that says what the pointer is on changes with every thing it passes. The windows under it do not go
            # up and down with that: the head of the column keeps a fixed room while they stand there, and gets more only
            # for something the pointer rests on. So a button of theirs is still where it was when the hand gets to it.
            first = guest is head
            room = max(GUEST_ROOM if first else tall, self._room.get(id(guest), (0,))[0] if first else 0, 0 if moving and first else tall) if columns.get(screen) else tall
            # Back after a moment away, it takes the side it had: the columns do not change places with it.
            stack = columns.setdefault(screen, [])
            piece = rails.Piece(id(guest), room, home(guest.side or (self._room_side.get(id(guest), "") if stack else ""), getattr(guest, "place", "right")), getattr(guest, "place", "right"), (guest.rank,), True,
                                firm=hasattr(guest, "place"), shorter=guest.shorter() if hasattr(guest, "shorter") else ())
            stack.insert(len(stack) if getattr(guest, "foot", False) else 0, (piece, guest))
            if first:
                # Also while all the windows under it are held still: a smaller room now would be a slide as soon as they are not.
                held = max(room, GUEST_ROOM, self._room.get(id(guest), (0,))[0]) if screen in stands else room
                self._room, self._room_of = {id(guest): (held, screen)}, id(guest)
        for guest in self.guests:
            if guest in shown:
                continue
            guest.side = ""
            room, screen = self._room.get(id(guest), (0, None))
            if room and head is None and columns.get(screen):     # it is away for a moment, as when the pointer is on one of the windows: its room is kept
                columns[screen].insert(0, (rails.Piece(id(guest), room, self._room_side.get(id(guest), ""), getattr(guest, "place", "right"), (guest.rank,), True), _Away(id(guest), self._room_side)))
            elif head is None and screen not in stands:
                self._room.pop(id(guest), None)
        if self.dock.isVisible():
            keep = [*keep, self.dock.geometry().getRect()]
        if self.caption.isVisible() or self.director.active:
            keep = [*keep, (self.caption.geometry() if self.caption.isVisible() else self.caption.place(self._screen_for(QPointF(self._pointer())))).getRect()]
        crowded = []
        for screen in columns:
            across(screen), beside(screen)
        self._widths, self._besides = widths, besides
        for screen, stack in columns.items():
            spots = rails.arrange(screen, [piece for piece, _ in stack], keep, subject, across(screen), beside(screen))
            for piece, owner in stack:
                spot = spots.get(piece.key)
                if not isinstance(owner, tuple):
                    owner.side = spot.side if spot else ""
                    if spot:
                        self._room_side[piece.key] = spot.side
                    whole = 0 if hasattr(owner, "shorter") else owner.wanted()
                    owner.put(QRect(spot.rect[0], spot.rect[1], spot.rect[2], whole or spot.rect[3]) if spot else None)   # all of it, also when for a moment that is more than its room
                    continue
                story, window_id, frame = owner
                if spot is None:
                    if not near:                    # while a hand holds the others still, one may have to wait for its place: it is not closed for that
                        crowded.append((story, window_id))
                    continue
                story.sides[window_id] = spot.side
                self._move(story, window_id, frame, spot)
        for story, window_id in crowded:            # not even its title fits: it is not left lying over something else
            if window_id not in story.closed:
                story.closed.add(window_id)
                story.revealed.discard(window_id)
                self.animator.cancel(f"{story.scene.storyline_id}/{window_id}")
                story.frames[window_id].hide()
        if near:
            self._settling.start()                  # looked at again shortly: has the hand gone?
        self._render_focus()

    def _move(self, story: _Story, window_id: str, frame: BaseFrame, spot: rails.Spot) -> None:
        rect, key = QRect(*spot.rect), f"{story.scene.storyline_id}/{window_id}"
        if frame.geometry() == rect and frame.rolled == spot.rolled:
            return
        before = QRect(frame.geometry())
        frame.roll(spot.rolled)
        if not (self.motion and frame.isVisible()) or self.animator.busy(key):
            if frame.isVisible() and self.animator.busy(key):
                self.animator.cancel(key)           # it was just opening: it is open now, and where it belongs
                frame.set_expand(1.0)
                frame.content.set_populate(1.0)
            frame.place(rect) if not spot.rolled else frame.setGeometry(rect)
            return
        if not spot.rolled:
            frame.content.setGeometry(1, HEADER, rect.width() - 2, rect.height() - HEADER - 1)
        self.animator.glide(f"{key}/place", frame, before, rect)

    _over = False            # shut down: the windows are being taken apart

    def eventFilter(self, piece, event) -> bool:
        if not self._over and event.type() in (QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.Move, QEvent.Type.Resize):
            self.placed.emit()
        return False

    def _connect(self, story: _Story, frame: BaseFrame) -> None:
        frame.installEventFilter(self)
        storyline_id = story.scene.storyline_id
        frame.key_hovered.connect(lambda window_id, key, active: self._local_hover(storyline_id, window_id, key, active))
        frame.key_clicked.connect(lambda window_id, key: self._local_lock(storyline_id, window_id, key))
        frame.action.connect(lambda window_id, action_id: self._local_action(storyline_id, window_id, action_id))
        frame.answer.connect(lambda window_id, action_id, payload: self._local_action(storyline_id, window_id, action_id, payload))
        frame.closed.connect(lambda window_id: self.close_window(storyline_id, window_id))
        frame.unrolled.connect(lambda window_id: self.unroll(storyline_id, window_id))
        frame.acknowledged.connect(lambda _window_id: self.acknowledge(storyline_id))
        frame.moved.connect(lambda _window_id: self._render_focus())
        frame.entered.connect(lambda window_id, inside: self._pointer_on(story, window_id, inside))

    def _open(self, story: _Story, *, speak: bool, earlier=None, narrate: bool = True) -> None:
        scene = story.scene
        story.state = "open"
        story.anchor = self._anchor(scene)
        self.dock.remove(scene.storyline_id)
        self._make_frames(story, [window.id for window in scene.windows])
        self._arm_ttl(story)
        if not scene.windows:
            # TRIAGE: one line of hypothesis while the provider is still looking.
            self.dock.put(Pill(scene.storyline_id, story.title, "triage", story.severity))
            self.overlay.set_reticle(story.anchor)
            self.caption.say(scene.hypothesis or story.title, "TRIAGE", self._footnote(scene), controls=False, linger_ms=6000)
            QTimer.singleShot(6000, lambda: self.overlay.set_reticle(None) if not self.director.active else None)
            return
        if earlier and (earlier.summary or earlier.title) == self._followed:
            earlier = None                      # said the last time already
        elif earlier and narrate:
            self._followed = earlier.summary or earlier.title
        beats = script_for(scene, earlier) if narrate else []
        if not beats or self.director.active:
            # Another storyline is being told: this one opens at once and is told after it.
            self._reveal_all(story)
        else:
            self.overlay.set_reticle(story.anchor)
        if beats:
            self.director.brief(scene.storyline_id, beats, speak and self.director.speaks)

    def _update(self, story: _Story, scene: SceneSpawn) -> None:
        """A second SCENE_SPAWN for an open storyline: ``scene`` is already the merged whole."""
        before = story.scene
        story.scene = scene
        self.journal.opened(scene.storyline_id, story.title, scene.provider or "")
        fresh = [window.id for window in scene.windows if window.id not in story.frames and window.id not in story.closed]
        changed = [window.id for window in scene.windows if window.id in story.frames and before.window(window.id) != window]
        for window_id in changed:
            # A card takes its newer version where it stands. The person keeps reading the same
            # window; nothing closes, moves or opens again.
            if story.frames[window_id].update_spec(scene.window(window_id)):
                continue
            old = story.frames.pop(window_id)
            rect, was_shown, rolled, by_hand = old.geometry(), window_id in story.revealed, old.rolled, old.by_hand
            self.animator.cancel(f"{scene.storyline_id}/{window_id}")
            frame = self._build(scene, scene.window(window_id))
            frame.roll(rolled)
            frame.by_hand = by_hand
            frame.place(rect)
            self._connect(story, frame)
            story.frames[window_id] = frame
            if was_shown:                       # it is read already: the newer one lies over it with all it holds before the older goes
                frame.show()
                frame.repaint()
            old.hide()
            old.deleteLater()
        if fresh:
            self._make_frames(story, fresh)
        elif changed:
            self.tidy()                         # one that holds more now is taller
        if before.windows == [] and scene.windows:
            self.dock.remove(scene.storyline_id)
        self._arm_ttl(story)
        # Told again when the provider sends new beats, and when a hypothesis gets its first windows.
        retold = (scene.briefing is not None and scene.briefing != before.briefing) or (not before.windows and bool(scene.windows))
        if retold:
            wants_voice = not scene.briefing or scene.briefing.voice == "auto"
            speak = self.policy.mode(self._now(), wants_voice) == "full" and self.director.speaks
            if self.director.active and self.director.storyline != scene.storyline_id:
                self._reveal_all(story)
            else:
                self.overlay.set_reticle(story.anchor)
            self.director.brief(scene.storyline_id, script_for(scene), speak)
        else:
            self._reveal_all(story)
        self._render_focus()

    # -- revealing ----------------------------------------------------------------------------
    def _reveal(self, story: _Story, window_id: str, then: Optional[Callable[[], None]] = None) -> None:
        frame = story.frames.get(window_id)
        if not frame or window_id in story.revealed or window_id in story.closed:
            if then:
                then()
            return
        story.revealed.add(window_id)

        def arrived() -> None:
            self._render_focus()  # a line to this window can be drawn now that it is in place
            if then:
                then()

        self.animator.reveal(f"{story.scene.storyline_id}/{window_id}", frame, self._edge(frame), arrived)

    def _edge(self, frame: BaseFrame) -> QPointF:
        """Where its line comes from: the near edge of the screen. From the pointer it would run across what is looked at."""
        box = frame.geometry()
        screen = self._screen_for(QPointF(box.center()))
        return QPointF(screen.left() if box.center().x() < screen.center().x() else screen.right(), box.center().y())

    def _reveal_all(self, story: _Story) -> None:
        for window in story.scene.windows:
            self._reveal(story, window.id)

    # -- briefing -----------------------------------------------------------------------------
    def _footnote(self, scene: SceneSpawn) -> str:
        parts = []
        if scene.provider:
            parts.append(f"From {scene.provider}")
        for source in (scene.briefing.sources if scene.briefing else []):
            parts.append(source.label + (f" · {source.at[11:16]}" if source.at and len(source.at) >= 16 else ""))
        return "   |   ".join(parts)

    def _on_beat(self, storyline_id: str, index: int, total: int, beat: Beat) -> None:
        if storyline_id == RECAP:
            self.caption.say(beat.say, f"AURELIA  ·  SO FAR  ·  {index + 1}/{total}", "From Aurelia's own storyline journal")
            return
        story = self.stories.get(storyline_id)
        if not story or story.state != "open":
            self.director.stop(storyline_id)
            return
        self.caption.say(beat.say, f"AURELIA  ·  {story.title[:60].upper()}  ·  {index + 1}/{total}", self._footnote(story.scene))
        if not beat.window:
            self._set_focus("narration", None)
            return

        def point() -> None:
            # The window may have been closed, or the briefing moved on, while it was opening.
            if self.director.storyline == storyline_id and self.director.index == index and beat.window in story.revealed:
                self._set_focus("narration", (storyline_id, beat.window, beat.focus_key or WHOLE_WINDOW))

        self._set_focus("narration", None)
        self._reveal(story, beat.window, point)

    def _on_briefed(self, storyline_id: str) -> None:
        self._set_focus("narration", None)
        story = self.stories.get(storyline_id)
        if story and story.state == "open":
            self._reveal_all(story)
        if not self.director.active:
            self.overlay.set_reticle(None)
            self.caption.hide()

    def _sync_caption(self) -> None:
        self.caption.set_state(paused=self.director.paused, muted=self.policy.muted)

    def _on_control(self, name: str) -> None:
        if name == "back":
            self.director.back()
        elif name == "next":
            self.director.next()
        elif name == "pause":
            self.director.toggle_pause()
        elif name == "stop":
            self.director.stop(self.director.storyline)
        elif name == "mute":
            self.set_muted(not self.policy.muted)

    def set_muted(self, muted: bool) -> None:
        """Voice off or on. A briefing that is being spoken goes on in captions."""
        self.policy.muted = muted
        if muted:
            self.director.silence()
        self._sync_caption()

    def snooze(self, minutes: int = 30) -> None:
        self.policy.snooze(self._now(), minutes)
        self.director.stop()

    def brief_me(self) -> None:
        """The story so far, on request: what was resolved today and what is still open."""
        start = self._now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        # What Aurelia looked up by the way is no storyline of anybody's.
        open_titles = [story.title for name, story in self.stories.items() if story.state in ("open", "held") and not name.startswith("aurelia-")]
        entries = [entry for entry in self.journal.since(start) if entry.resolved_at is not None and not entry.storyline_id.startswith("aurelia-")]
        lines = recap(entries, open_titles)
        beats = [Beat(id=f"r{index}", say=line[:400]) for index, line in enumerate(lines)]
        self.director.brief(RECAP, beats, not self.policy.muted and self.director.speaks)

    # -- focus --------------------------------------------------------------------------------
    def _set_focus(self, layer: str, focus: Optional[tuple[str, str, str]]) -> None:
        if focus is None:
            self._focus.pop(layer, None)
        else:
            self._focus[layer] = focus
        self._render_focus()

    def current_focus(self) -> Optional[tuple[str, str, str, str]]:
        """``(layer, storyline, window, key)`` of the focus being shown, if any."""
        for layer in LAYERS:
            focus = self._focus.get(layer)
            story = self.stories.get(focus[0]) if focus else None
            if story and story.state == "open" and focus[1] in story.revealed:
                return (layer, *focus)
        return None

    def _render_focus(self) -> None:
        shown = self.current_focus()
        marks: dict[tuple[str, str], dict[str, str]] = {}
        leaders: list[Leader] = []
        if shown:
            layer, storyline_id, window_id, key = shown
            story = self.stories[storyline_id]
            marks[(storyline_id, window_id)] = {key: "lock" if layer == "lock" else "source"}
            targets = []
            for target_id, target_key, relation in focus_targets(story.scene, window_id, key):
                frame = story.frames.get(target_id)
                if not frame or target_id not in story.revealed or self.animator.busy(f"{storyline_id}/{target_id}"):
                    continue
                marks.setdefault((storyline_id, target_id), {})[target_key] = "target"
                targets.append((frame, target_key, relation))
        for each_id, each in self.stories.items():
            for each_window, frame in each.frames.items():
                frame.set_marks(marks.get((each_id, each_window), {}))
        if shown:
            # Measured after the marks are set: a card scrolls what is pointed at into view first.
            source = story.frames[window_id].key_rect_global(key)
            for frame, target_key, relation in targets:
                target = frame.key_rect_global(target_key)
                if source is not None and target is not None:
                    leaders.append(Leader(source, target, relation, "" if relation in ("SAME_KEY", "CORRELATED") else relation))
        self.overlay.set_leaders(leaders)

    def _local_hover(self, storyline_id: str, window_id: str, key: str, active: bool) -> None:
        if active:
            self._set_focus("hover", (storyline_id, window_id, key))
        elif self._focus.get("hover") == (storyline_id, window_id, key):
            self._set_focus("hover", None)
        if "lock" in self._focus:
            return  # the provider keeps the locked focus; a passing hover is local
        self._queue_focus(storyline_id, window_id, key, active, lock=False)

    def _local_lock(self, storyline_id: str, window_id: str, key: str) -> None:
        if self._focus.get("lock") == (storyline_id, window_id, key):
            self._set_focus("lock", None)
            self._queue_focus(storyline_id, window_id, key, False, lock=False)
        else:
            self._set_focus("lock", (storyline_id, window_id, key))
            self._queue_focus(storyline_id, window_id, key, True, lock=True)

    def _queue_focus(self, storyline_id: str, window_id: str, key: str, active: bool, *, lock: bool) -> None:
        story = self.stories.get(storyline_id)
        if not story or story.local_only:
            return
        # A pointer crossing a chart fires many of these; only where it settles is sent.
        self._pending_focus = {"type": "SYNC_FOCUS", "storyline_id": storyline_id, "source_window": window_id,
                               "focus_key": key, "active": active, "lock": lock}
        self._focus_timer.start()

    def _send_focus(self) -> None:
        pending, self._pending_focus = self._pending_focus, None
        if pending:
            self.outbound.emit(pending)

    def _remote_focus(self, message: SyncFocus) -> None:
        story = self.stories.get(message.storyline_id)
        if not story or story.state != "open":
            return
        if not message.active:
            self._remote_timer.stop()
            self._set_focus("remote", None)
            return
        window = story.scene.window(message.source_window)
        if not window or (message.focus_key != WHOLE_WINDOW and message.focus_key not in window_keys(window)):
            return
        self._reveal(story, message.source_window)
        self._set_focus("remote", (message.storyline_id, message.source_window, message.focus_key))
        # A focus that is not locked fades if the provider never takes it back.
        self._remote_timer.stop() if message.lock else self._remote_timer.start(REMOTE_FOCUS_MS)

    # -- what the person does -----------------------------------------------------------------
    def _local_action(self, storyline_id: str, window_id: str, action_id: str, payload: Optional[dict] = None) -> None:
        """An answer goes to the app that drew the window, and nowhere else. It is a report:
        the HUD does nothing because of it, whatever the window asked."""
        story = self.stories.get(storyline_id)
        if not story or story.local_only:
            return
        message = {"type": "USER_ACTION", "storyline_id": storyline_id, "source_window": window_id, "action_id": action_id}
        window = story.scene.window(window_id)
        if window is not None and window.version is not None:
            message["version"] = window.version  # which version of the window the person answered
        if payload:
            message["payload"] = payload
        try:
            accept(message)
        except SceneError as error:
            log.warning("An answer was not sent: %s", error)
            return
        self.outbound.emit(message)

    def unroll(self, storyline_id: str, window_id: str) -> None:
        """Opens one that is rolled up; what matters less makes room."""
        if story := self.stories.get(storyline_id):
            if (frame := story.frames.get(window_id)) is not None and frame.rolled:
                frame.by_hand = False           # folded where it stood: it opens in its column
            story.unrolled = {window_id}
            for other in self.stories.values():
                if other is not story:
                    other.unrolled = set()
            self.tidy(free=True)

    def close_window(self, storyline_id: str, window_id: str) -> None:
        story = self.stories.get(storyline_id)
        frame = story.frames.get(window_id) if story else None
        if not frame or window_id in story.closed:
            return
        story.closed.add(window_id)
        story.revealed.discard(window_id)
        story.under_pointer.discard(window_id)
        self.animator.retract(f"{storyline_id}/{window_id}", frame, self._edge(frame))
        self._drop_focus(storyline_id, window_id)
        if not story.local_only:
            self.outbound.emit({"type": "WINDOW_CLOSED", "storyline_id": storyline_id, "window_id": window_id, "reason": "user"})
        if all(window.id in story.closed for window in story.scene.windows):
            # Every window put away by hand: the storyline is over, with no pill left behind.
            self._resolve(storyline_id, "", "user", pill=False, tell=not story.local_only)
        self._settling.start()
        self.changed.emit()

    def acknowledge(self, storyline_id: str) -> None:
        story = self.stories.get(storyline_id)
        if story and story.state == "open":
            self._resolve(storyline_id, "", "user", pill=True, tell=not story.local_only)
            self.changed.emit()

    def take_back(self, storyline_id: str) -> None:
        """The app that showed this takes it away again, with no pill left and nobody told."""
        if storyline_id in self.stories:
            if self.frozen and self.stories[storyline_id].state == "open" and not self.stories[storyline_id].under_pointer:
                self._back_later.add(storyline_id)
            elif self.stories[storyline_id].state == "resolved":
                self.dock.remove(storyline_id)
                self._forget(self.stories[storyline_id])
            else:
                self._resolve(storyline_id, "", "agent", pill=False, tell=False)
            self.changed.emit()

    def freeze(self, on: bool) -> None:
        """Every window stays as it is and where it is: none moves up, runs out or is taken back by who showed it. The
        person's own hand still closes them. What was to go meanwhile goes when they are let go again."""
        if on == self.frozen:
            return
        self.frozen = on
        if on:
            return
        waiting, self._back_later = self._back_later, set()
        for storyline_id in waiting:
            self.take_back(storyline_id)
        self.tidy()

    def _drop_focus(self, storyline_id: str, window_id: Optional[str] = None) -> None:
        for layer in [layer for layer, focus in self._focus.items() if focus[0] == storyline_id and window_id in (None, focus[1])]:
            del self._focus[layer]
        self._render_focus()

    # -- folding away -------------------------------------------------------------------------
    def _arm_ttl(self, story: _Story) -> None:
        if story.timer:
            story.timer.stop()
            story.timer.deleteLater()
            story.timer = None
        if story.scene.ttl_seconds is None or story.local_only:
            return
        story.timer = QTimer(self)
        story.timer.setSingleShot(True)
        story.timer.timeout.connect(lambda: self._expire(story))
        story.timer.start(story.scene.ttl_seconds * 1000)

    def _expire(self, story: _Story) -> None:
        if story.state != "open":
            return
        # Not while it is being read or told: a storyline never closes under the pointer.
        locked = self._focus.get("lock", ("",))[0] == story.scene.storyline_id
        if self.frozen or story.under_pointer or self.director.storyline == story.scene.storyline_id or locked:
            story.timer.start(TTL_RETRY_MS)
            return
        self._resolve(story.scene.storyline_id, "", "ttl", pill=True, tell=True)
        self.changed.emit()

    def _resolve(self, storyline_id: str, summary: str, resolved_by: str, *, pill: bool, tell: bool) -> None:
        story = self.stories.get(storyline_id)
        if not story or story.state == "resolved":
            return
        was_open = story.state == "open"
        story.state = "resolved"
        story.summary = summary or story.title
        if story.timer:
            story.timer.stop()
        self.director.stop(storyline_id)
        self._drop_focus(storyline_id)
        if not story.local_only:
            self.journal.resolved(storyline_id, story.summary, resolved_by)
        if pill:
            self.dock.put(Pill(storyline_id, story.summary, "expired" if resolved_by == "ttl" else "resolved", story.severity))
        else:
            self.dock.remove(storyline_id)
        home = self.dock.home(storyline_id)
        for window_id, frame in list(story.frames.items()):
            if window_id in story.revealed:
                # Its own key: the next scene may have a window of the same name, whose opening would
                # otherwise break this off half-way and leave the old window standing.
                self.animator.cancel(f"{storyline_id}/{window_id}")
                self.animator.retract(f"{storyline_id}/{window_id}#{id(frame)}", frame, home, frame.deleteLater)
            else:
                self.animator.cancel(f"{storyline_id}/{window_id}")
                frame.hide()
                frame.deleteLater()
        story.frames, story.revealed, story.under_pointer = {}, set(), set()
        if tell and was_open:
            self.outbound.emit({"type": "SCENE_RESOLVE", "storyline_id": storyline_id, "summary_badge": story.summary[:160],
                                "collapse_mode": "retract_to_pill" if pill else "dismiss", "resolved_by": resolved_by})
        if not pill:
            self._forget(story)
        self._trim()
        self._settling.start()

    def _forget(self, story: _Story) -> None:
        storyline_id = story.scene.storyline_id
        if story.timer:
            story.timer.stop()
            story.timer.deleteLater()
        for window_id, frame in story.frames.items():
            self.animator.cancel(f"{storyline_id}/{window_id}")
            frame.hide()
            frame.deleteLater()
        story.frames = {}
        if self.stories.get(storyline_id) is story:
            del self.stories[storyline_id]

    def _trim(self) -> None:
        resolved = sorted((story for story in self.stories.values() if story.state == "resolved"), key=lambda story: story.opened)
        for story in resolved[:-MAX_REMEMBERED] if len(resolved) > MAX_REMEMBERED else []:
            self.dock.remove(story.scene.storyline_id)
            self._forget(story)

    # -- the dock -----------------------------------------------------------------------------
    def open_pill(self, storyline_id: str) -> None:
        """A click on a pill: a waiting storyline opens; a resolved one is shown again to read."""
        story = self.stories.get(storyline_id)
        if not story or story.state == "open":
            return
        if story.state == "held":
            self._open(story, speak=not self.policy.muted)
        elif story.scene.windows:
            # Shown again from memory. The app that sent it has been told it is over, so nothing
            # done here is reported back and its choices can no longer be answered.
            story.local_only, story.closed = True, set()
            self._open(story, speak=False, narrate=False)
            for frame in story.frames.values():
                if isinstance(frame.content, ActionDeckView):
                    frame.content.chosen = ""
                frame.content.close_answers()  # a vote, a form, a review or an approval, the same
        self.changed.emit()

    def again(self, storyline_id: str, window_id: str) -> None:
        """The buttons of this window can be pressed once more: two things to do, and not one answer to a question."""
        story = self.stories.get(storyline_id)
        frame = story.frames.get(window_id) if story else None
        if frame is not None and isinstance(frame.content, ActionDeckView) and frame.content.chosen:
            frame.content.chosen = None
            frame.content.update()

    def dismiss_pill(self, storyline_id: str) -> None:
        story = self.stories.get(storyline_id)
        self.dock.remove(storyline_id)
        if not story:
            return
        if story.state == "open" and story.scene.windows:
            return  # only its hypothesis pill went; the windows stay
        if story.state == "held":
            self.journal.resolved(storyline_id, story.title, "user")
            self.outbound.emit({"type": "SCENE_RESOLVE", "storyline_id": storyline_id, "summary_badge": story.title[:160],
                                "collapse_mode": "dismiss", "resolved_by": "user"})
        elif story.state == "open":
            self._resolve(storyline_id, "", "user", pill=False, tell=True)
            return
        self._forget(story)
        self.changed.emit()

    # -- the whole HUD ------------------------------------------------------------------------
    def set_theme(self, theme: str | dict[str, Any]) -> None:
        self.tokens = themes.resolve(theme)
        for story in self.stories.values():
            for frame in story.frames.values():
                frame.set_tokens(self.tokens)
        for surface in (self.overlay, self.dock, self.caption):
            surface.set_tokens(self.tokens)

    def surfaces(self) -> list:
        """Every top-level widget in drawing order, lowest first (for a capture of the HUD)."""
        frames = [story.frames[window.id] for story in self.stories.values() for window in story.scene.windows
                  if window.id in story.frames and story.frames[window.id].isVisible()]
        return frames + [surface for surface in (self.dock, self.caption, self.overlay) if surface.isVisible()]

    def tuck(self, away: bool) -> None:
        """Takes everything off the screen, and puts it back. What arrives meanwhile waits in the dock."""
        if away == self.policy.away:
            return
        if away:
            self._tucked = [piece for piece in self.surfaces() if piece is not self.caption or self.director.active]
            self._tour_waits = self.director.active and not self.director.paused
            if self._tour_waits:
                self.director.toggle_pause()
        self.policy.away = self.dock.away = self.caption.away = away
        if away:
            for piece in self.surfaces():
                piece.hide()
            return
        there = {id(frame) for story in self.stories.values() for frame in story.frames.values()} | {id(self.overlay), id(self.caption)}
        for piece in self._tucked:
            if id(piece) in there:  # one that expired meanwhile stays gone
                piece.show()
        self.dock.refresh()
        if self._tour_waits and self.director.active and self.director.paused:
            self.director.toggle_pause()

    def shutdown(self) -> None:
        self._over = True
        self.director.stop()
        for story in list(self.stories.values()):
            self._forget(story)
        for surface in (self.overlay, self.dock, self.caption):
            surface.hide()
