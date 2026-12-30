"""Her windows by hand, in the air: pinch and drag, flick to the next screen, a raised palm for "stay" and "away", two hands to
open one wide or fold it.

Off until it is switched on, by the menu or in writing. While the camera is on a mark says so at the top left of the screen,
from the moment it is asked for until it has been let go. The pictures stay in a process of their own (sense/camera.py) and
are gone as soon as they are looked at. What comes from there is what a hand did, and all it can do is move, hold, open and
put away windows of hers: it cannot click, press a button, answer a question, or reach another program.
"""

from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ...mind.commands import Command
from ...mind.gestures import AWAY_S, HOLD_S, Event, State
from ...reticle.window import glass, keep_out_of_captures
from ...sense.camera import Watching
from ...spatial.schema import WHOLE_WINDOW
from ...spatial.storyteller import Story
from ...spatial.widgets import paint
from ..carry import Carry
from . import Feature

VIEW = (0.14, 0.12, 0.86, 0.62)         # the part of the camera's picture that is the whole screen, in its widths: nobody has to reach for its edge
EASE_MS = 16
HELD_MS = 15 * 60_000                   # windows that were told to stay are let go by themselves after this long
KNOWN = (("Thumb and index finger together", "takes hold of a window of mine; it follows your hand"),
         ("Apart again", "lets it go; at the edge it takes its place in the column"),
         ("A flick", "throws it to the next screen, or to that edge"),
         ("An open palm, held still", "all my windows stay as they are; once more lets them go"),
         ("The palm kept up a second longer", "all my windows go away"),
         ("Two hands drawn apart", "opens a window wide, with all it holds"),
         ("Two hands brought together", "folds it again; once more, to its title"))


class Mark(QWidget):
    """Stands for as long as the camera is on. In the strip above her columns, where no window of hers goes."""

    def __init__(self, tokens: dict[str, Any]) -> None:
        super().__init__()
        glass(self)
        self.tokens, self.says = tokens, "CAMERA ON"

    def tell(self, says: str) -> None:
        if says != self.says:
            self.says = says
            self.update()

    def up(self, on: bool) -> None:
        if on == self.isVisible():
            return
        if on:
            screen = QGuiApplication.primaryScreen()
            if screen is not None:
                self.setGeometry(QRect(screen.geometry().left(), screen.geometry().top(), 168, 14))
            self.show()
            self.raise_()
            keep_out_of_captures(self)
        else:
            self.hide()

    @paint.safely
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        amber = paint.color(self.tokens["severity"]["warning"])
        painter.fillRect(self.rect(), paint.color(self.tokens["panel"], 0.9))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(amber)
        painter.drawEllipse(QPointF(9, 7), 3.2, 3.2)
        painter.setFont(paint.font(self.tokens, -3, bold=True))
        painter.setPen(amber)
        paint.text(painter, QRectF(18, 0, self.width() - 20, 14), self.says)
        painter.end()


class Ring(QWidget):
    """Where her hand on the screen is: it closes as the fingers do, and fills while a palm is held up."""

    SIDE = 60

    def __init__(self, tokens: dict[str, Any]) -> None:
        super().__init__()
        glass(self)
        self.resize(self.SIDE, self.SIDE)
        self.tokens, self.looks = tokens, State()

    def tell(self, state: State) -> None:
        if (state.pinch, state.hold, state.holds) != (self.looks.pinch, self.looks.hold, self.looks.holds):
            self.looks = state
            self.update()

    def up(self, on: bool) -> None:
        if on != self.isVisible():
            self.setVisible(on)
            if on:
                keep_out_of_captures(self)

    @paint.safely
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        middle, look = QPointF(self.SIDE / 2, self.SIDE / 2), self.looks
        tone = paint.color(self.tokens["severity"]["warning"] if look.holds or look.hold else self.tokens["accent"])
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if look.hold:
            box = QRectF(6, 6, self.SIDE - 12, self.SIDE - 12)
            painter.setPen(QPen(paint.color(self.tokens["text_dim"], 0.5), 3))
            painter.drawEllipse(box)
            painter.setPen(QPen(tone, 3))
            painter.drawArc(box, 90 * 16, round(-360 * 16 * look.hold))
            painter.save()                      # where "stay" ends and "away" begins
            painter.translate(middle)
            painter.rotate(360 * HOLD_S / AWAY_S)
            painter.drawLine(QPointF(0, -28), QPointF(0, -20))
            painter.restore()
        else:
            wide = 9 + 15 * (1 - look.pinch)
            painter.setPen(QPen(tone, 3 if look.holds else 1.8))
            painter.drawEllipse(middle, wide, wide)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(tone)
            painter.drawEllipse(middle, 2.4, 2.4)
        painter.end()


class HandGestures(Feature):
    key, title, names, on_by_default = "gestures", "Hand gestures (camera)", ("hand gestures", "gestures", "air gestures", "mid-air gestures", "hand tracking"), False
    orders = (("help", r"(?:what|which) (?:hand |air )?gestures (?:are there|can i (?:make|use|do)|do you (?:know|understand|take))|(?:show me |explain )(?:the |your )?(?:hand |air )?gestures"),
              ("stay", r"(?:freeze|hold) (?:the |your |all (?:the |your )?)(?:windows|cards)|(?:windows|cards) stay"),
              ("on", r"unfreeze(?: (?:the |your |all (?:the |your )?)?(?:windows|cards))?|let (?:the |your )(?:windows|cards) go(?: on)?"))
    prompts = ("I look for your hands now. A mark at the top left stands for as long as the camera is on. Ask me “what gestures are there?”", "The camera is off.")
    always = True

    _from_camera = Signal(int, object)

    def setup(self) -> None:
        self.watching: Optional[Watching] = None
        self.watches = Watching                 # how the camera is watched; a test puts its own here
        self.carry = Carry(self.hud.manager)
        self.state = State()
        self.seen = ""                          # what was last heard of the camera
        self._run = 0                           # which time it was started: what an earlier one still says does not count
        self._told: set[str] = set()
        self._mark: Optional[Mark] = None
        self._ring: Optional[Ring] = None
        self._lit: Optional[tuple] = None
        self._target: Optional[QPointF] = None
        self._at: Optional[QPointF] = None
        self._screen = QRect()
        self._from_camera.connect(self._heard)
        self._easing = QTimer(self, interval=EASE_MS)
        self._easing.setTimerType(Qt.TimerType.PreciseTimer)
        self._easing.timeout.connect(self._ease)
        self._thaw = QTimer(self, singleShot=True, interval=HELD_MS)
        self._thaw.timeout.connect(lambda: self.hud.manager.freeze(False))

    # -- on and off
    def start(self) -> None:
        self._told, self.seen = set(), ""
        if self._mark is None:
            self._mark, self._ring = Mark(self.hud.manager.tokens), Ring(self.hud.manager.tokens)
        self.hud.changed.connect(self._look)
        self._look()

    def stop(self) -> None:
        try:
            self.hud.changed.disconnect(self._look)
        except (RuntimeError, TypeError):
            pass
        self._thaw.stop()
        self.hud.manager.freeze(False)
        self._end()

    def _end(self) -> None:
        self._leave()
        if self.watching is not None:
            watching, self.watching = self.watching, None
            watching.stop()                     # says when the camera has been let go: the mark stands until then

    def _resting(self) -> bool:
        """She is not to look, or the camera belongs to a call now."""
        hud = self.hud
        return bool(hud.aside or hud.ignoring or hud.prompted or hud.looks_away or hud.on_call)

    def tick(self, now: float) -> None:
        self._look()

    def quieted(self, quiet: bool) -> None:
        self._look()

    def _look(self) -> None:
        """Starts the camera when it may be on, and lets go of it when it may not."""
        if not self.on:
            return
        if self._resting():
            self._end()                         # the whole process: a game wants its memory too
            return
        if self.watching is not None or self.seen in ("lost", "unready"):
            return
        abilities = self.hud.research.abilities
        if not abilities.has("hands"):
            if not abilities.want("hands") and "hands" not in abilities.getting:
                self._once("needs", "To follow your hands I need a small download of 8 MB, and I may not fetch it now. Say “get the hand tracker” when I may.")
            return
        self._run += 1
        self._mark_up(True)                     # before the camera is, not after
        self.watching = self.watches(abilities.folder("hands"), lambda message, run=self._run: self._tell(run, message))
        self.watching.start()

    def _tell(self, run: int, message: tuple) -> None:
        try:
            self._from_camera.emit(run, message)
        except RuntimeError:                    # she was closed meanwhile
            pass

    def _once(self, what: str, sentence: str) -> None:
        if what not in self._told:
            self._told.add(what)
            self.note(sentence, "HAND GESTURES")

    # -- what comes from the camera
    def _heard(self, run: int, message: tuple) -> None:
        if run != self._run:
            return
        if message[0] == "camera":
            self.seen = message[1]
            if message[1] != "on":
                self._leave()
            self._mark_up(message[1] in ("trying", "on"))
            if not self.on:
                return
            if message[1] == "on":
                self._told.discard("none")
            elif message[1] == "none":
                self._once("none", "I get no picture from a camera: there is none, or another program has it. I will go on trying.")
            elif message[1] in ("lost", "unready"):
                self._once("lost", "Following hands does not work on this computer just now, so I leave it. The rest of me is fine.")
                self._end()
            return
        if not self.on or self._resting():      # it was on its way when she was told not to look
            return
        _, state, did = message
        for event in did:
            self._do(event)
        self._show(state)

    def _place(self, x: float, y: float) -> QPointF:
        """From the camera's picture to the screen her windows stand on."""
        left, top, right, bottom = VIEW
        part = lambda value, low, high: min(1.0, max(0.0, (value - low) / (high - low)))        # noqa: E731
        return QPointF(self._screen.left() + part(x, left, right) * self._screen.width(), self._screen.top() + part(y, top, bottom) * self._screen.height())

    def _do(self, event: Event) -> None:
        carry, manager = self.carry, self.hud.manager
        if carry.held is None:
            self._screen = carry.screen()
        at = self._place(event.x, event.y)
        if event.kind == "grab":
            key = carry.near(at)
            if key is not None and carry.take(key, at):
                self._at = self._target = at
                self.sound("click")
        elif event.kind == "drag":
            if carry.held is not None:
                self._target = at
                self._run_on()
        elif event.kind in ("drop", "throw"):
            if (key := carry.held) is None:
                return
            if event.kind == "throw":
                if carry.throw(key, event.way):
                    self._snaps(key)
            else:
                carry.move(at)
                if carry.let_go():
                    self._snaps(key)
            self._light(None)
        elif event.kind == "held":
            self._stay(not manager.frozen)
        elif event.kind == "away":
            if carry.windows():
                self._stay(False, told=False)
                self.hud.clear_windows()
        elif event.kind in ("apart", "together"):
            key = carry.near(at, 0) or carry.meant()
            if (carry.widen if event.kind == "apart" else carry.fold)(key):
                self.sound("open" if event.kind == "apart" else "close")

    def _snaps(self, key: tuple[str, str]) -> None:
        """A window took its place: heard from there."""
        frame = self.carry.frame(key)
        self.hud.sounds.play("snap", float(frame.geometry().center().x()) if frame is not None else None)

    def _stay(self, on: bool, told: bool = True) -> None:
        """A raised palm also means: say no more. It is silent, and says in a line what it did."""
        manager = self.hud.manager
        if on:
            talks = self.hud.speaker.current is not None or manager.director.active
            if talks:
                self.hud.stop_everything(quiet=True)
            if not self.carry.windows():
                return
            manager.freeze(True)
            self._thaw.start()
        elif manager.frozen:
            manager.freeze(False)
            self._thaw.stop()
        else:
            return
        if told:
            manager.caption.say("My windows stay as they are. A raised palm lets them go again." if on else "They go on as before.", tag="HELD" if on else "GO ON", controls=False, linger_ms=2600)

    # -- what is drawn
    def _show(self, state: State) -> None:
        self.state = state
        if self.carry.held is None:
            self._screen = self.carry.screen()
        at = self._place(state.x, state.y)
        near = self.carry.held or (self.carry.near(at) if state.pinch > 0.35 and state.hands == 1 else None)
        self._light(near if state.pinch > 0.6 else None)
        shows = near is not None or state.hold > 0.12
        if self._mark is not None:
            self._mark.tell("CAMERA ON · HOLDING" if self.carry.held else f"CAMERA ON · {'HAND' if state.hands == 1 else 'HANDS'}" if state.hands else "CAMERA ON")
        if not shows:
            self._ring_away()
            return
        self._target = at
        if self._at is None:
            self._at = at
        self._ring.tell(state)
        self._run_on()
        self._put()
        self._ring.up(True)

    def _run_on(self) -> None:
        """The hand is seen fifteen times a second; what follows it is drawn sixty times, so that it glides."""
        if not self.hud.manager.motion:
            self._at = self._target
            self._put()
        elif not self._easing.isActive():
            self._easing.start()

    def _ease(self) -> None:
        if self._target is None or self._at is None:
            self._easing.stop()
            return
        off = self._target - self._at
        near = abs(off.x()) + abs(off.y()) < 0.7
        self._at = QPointF(self._target) if near else self._at + off * 0.3
        self._put()
        if near:
            self._easing.stop()

    def _put(self) -> None:
        if self.carry.held is not None and self._at is not None:
            self.carry.move(self._at)
        if self._ring is not None and self._at is not None:
            self._ring.move(round(self._at.x() - Ring.SIDE / 2), round(self._at.y() - Ring.SIDE / 2))
            if self._ring.isVisible() and not getattr(self._ring, "kept_out", False):
                self.hud._redraw()

    def _light(self, key: Optional[tuple]) -> None:
        if key == self._lit:
            return
        self._lit = key
        self.hud.manager._render_focus()        # the frame that was lit is as it was
        if (frame := self.carry.frame(key)) is not None:
            frame.set_marks({WHOLE_WINDOW: "source"})

    def _ring_away(self) -> None:
        self._target = self._at = None
        self._easing.stop()
        if self._ring is not None and self._ring.isVisible():
            self._ring.up(False)
            self.hud._redraw()

    def _leave(self) -> None:
        """No hand any more: what was held stays where it is."""
        if self.carry.held is not None:
            self.carry.let_go()
        self._light(None)
        self._ring_away()
        self.state = State()

    def _mark_up(self, on: bool) -> None:
        if self._mark is None or on == self._mark.isVisible():
            return
        self._mark.tell("CAMERA ON")
        self._mark.up(on)
        self.hud._redraw()

    def pieces(self) -> list[Any]:
        return [piece for piece in (self._mark, self._ring) if piece is not None and piece.isVisible()]

    # -- by word
    def heard(self, text: str) -> None:
        """Told to close something, she lets go of what was to stay."""
        if self.hud.manager.frozen and any(word in text.lower().split() for word in ("close", "clear", "hide", "dismiss", "remove")):
            self._stay(False, told=False)

    def obey(self, order: Command, typed: bool) -> bool:
        if order.name == "help":
            self.show(Story(self.story_id("help"), "Hand gestures", ttl_seconds=120).entity(
                "win_gestures", "Hand gestures", "generic", "By hand, in the air", dict(KNOWN), subtitle="Only windows of mine; I never click for you"))
            return True
        if order.name == "stay" and not self.carry.windows():
            self.say("None of my windows is up.")
            return True
        self._stay(order.name == "stay")
        return True

    def context(self) -> str:
        if self.seen != "on":
            return ""
        return "The person moves your windows with hand gestures. The camera is on only for that: you get no picture from it, and cannot see them"


