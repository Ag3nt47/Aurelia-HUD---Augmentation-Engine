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

from . import themes
from .animator import Animator
from .briefing import BriefingPolicy, recap, script_for
from .dock import CaptionBar, EdgeDock, Pill
from .journal import Journal
from .layout import card_size, place, size_for
from .link_overlay import Leader, LinkOverlay
from .narrator import BriefingDirector
from .schema import (
    WHOLE_WINDOW, Beat, SceneError, SceneResolve, SceneSpawn, SyncFocus, accept, focus_targets, window_keys,
)
from .widgets import BaseFrame, build
from .widgets.action_deck import ActionDeckView

log = logging.getLogger("aurelia.spatial")

MAX_OPEN = 6
MAX_REMEMBERED = 12
RECAP = "aurelia:recap"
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
        #: What new windows should stay off, the most wished for first: lists of rectangles, in the units windows are placed in.
        self.keep_clear: Callable[[], list[list[tuple[int, int, int, int]]]] = list
        #: What must stay free though, and what should as far as it goes: (box, how much it matters). For when a picture is looked at.
        self.keep_off: Callable[[], Optional[tuple[list, list]]] = lambda: None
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
        crowded = sum(1 for other in self.stories.values() if other.state == "open") > MAX_OPEN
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

    def _taken(self, but: Optional[_Story] = None) -> list[tuple[int, int, int, int]]:
        # A window that is placed but not yet revealed (its beat has not come) still holds its place.
        return [frame.geometry().getRect() for story in self.stories.values() if story is not but
                for window_id, frame in story.frames.items() if window_id not in story.closed]

    def _make_frames(self, story: _Story, window_ids: list[str]) -> None:
        scene = story.scene
        specs = [scene.window(window_id) for window_id in window_ids]
        screen = self._screen_for(story.anchor)
        taken = self._taken(but=story) + [frame.geometry().getRect() for frame in story.frames.values()]
        sizes = [(spec.id, spec.slot, card_size(spec.component, spec.data()) or size_for(spec.component, len(window_keys(spec)))) for spec in specs]
        rects: dict = {}
        # Beside what the person is reading where there is room for it, else at least off the line they are on.
        told = [self.caption.place(screen).getRect()] if scene.briefing else []   # the words come there
        levels = [([*told, *clear], None) for clear in self.keep_clear()]
        off = self.keep_off()
        if off:
            levels.insert(max(0, len(levels) - 1), ([*told, *off[0]], off[1]))
        for clear, soft in [*levels, (told, None), ([], None)]:
            used = taken + list(clear)
            rects = place(screen.getRect(), (int(story.anchor.x()), int(story.anchor.y())), sizes, used, soft)
            if soft or not any(QRect(*rect).intersects(QRect(*other)) for rect in rects.values() for other in used):       # soft is as good as it gets
                break
        for spec in specs:
            frame = build(spec, self.tokens, scene.provider or "")
            frame.place(QRect(*rects[spec.id]))
            self._connect(story, frame)
            story.frames[spec.id] = frame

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
        frame.acknowledged.connect(lambda _window_id: self.acknowledge(storyline_id))
        frame.moved.connect(lambda _window_id: self._render_focus())
        frame.entered.connect(lambda window_id, inside: (story.under_pointer.add if inside else story.under_pointer.discard)(window_id))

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
            rect, was_shown = old.geometry(), window_id in story.revealed
            self.animator.cancel(f"{scene.storyline_id}/{window_id}")
            old.hide()
            old.deleteLater()
            frame = build(scene.window(window_id), self.tokens, scene.provider or "")
            frame.place(rect)
            self._connect(story, frame)
            story.frames[window_id] = frame
            if was_shown:
                frame.show()
                self.animator._run(f"{scene.storyline_id}/{window_id}", 420, frame.content.set_populate)
        if fresh:
            self._make_frames(story, fresh)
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

        self.animator.reveal(f"{story.scene.storyline_id}/{window_id}", frame, story.anchor, arrived)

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

    def close_window(self, storyline_id: str, window_id: str) -> None:
        story = self.stories.get(storyline_id)
        frame = story.frames.get(window_id) if story else None
        if not frame or window_id in story.closed:
            return
        story.closed.add(window_id)
        story.revealed.discard(window_id)
        story.under_pointer.discard(window_id)
        self.animator.retract(f"{storyline_id}/{window_id}", frame, story.anchor)
        self._drop_focus(storyline_id, window_id)
        if not story.local_only:
            self.outbound.emit({"type": "WINDOW_CLOSED", "storyline_id": storyline_id, "window_id": window_id, "reason": "user"})
        if all(window.id in story.closed for window in story.scene.windows):
            # Every window put away by hand: the storyline is over, with no pill left behind.
            self._resolve(storyline_id, "", "user", pill=False, tell=not story.local_only)
        self.changed.emit()

    def acknowledge(self, storyline_id: str) -> None:
        story = self.stories.get(storyline_id)
        if story and story.state == "open":
            self._resolve(storyline_id, "", "user", pill=True, tell=not story.local_only)
            self.changed.emit()

    def take_back(self, storyline_id: str) -> None:
        """The app that showed this takes it away again, with no pill left and nobody told."""
        if storyline_id in self.stories:
            if self.stories[storyline_id].state == "resolved":
                self.dock.remove(storyline_id)
                self._forget(self.stories[storyline_id])
            else:
                self._resolve(storyline_id, "", "agent", pill=False, tell=False)
            self.changed.emit()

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
        if story.under_pointer or self.director.storyline == story.scene.storyline_id or locked:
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
