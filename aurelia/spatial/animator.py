"""How a window comes, and how it goes.

    line sweep     a leader line runs out from the anchor to where the window will be
    box expand     the window opens: its title across, then down over what is inside, which arrives
                   with it, a chart drawing its line and a list row by row. It is never an empty box

A window leaves the same way backwards, toward the dock, so the person sees where it went.
With motion off (the person's setting, or the system's reduce-motion) each phase jumps to its end.
"""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QEasingCurve, QObject, QPointF, QRect, QVariantAnimation

from .link_overlay import LinkOverlay, Sweep
from .widgets import BaseFrame

SWEEP_MS = 130
POPULATE_MS = 220               # open, with all its lines, within a quarter of a second
RETRACT_MS = 140
GLIDE_MS = 170


class Animator(QObject):
    def __init__(self, overlay: LinkOverlay, *, motion: bool = True, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.overlay = overlay
        self.motion = motion
        self._running: dict[str, QVariantAnimation] = {}

    def _run(self, key: str, duration: int, step: Callable[[float], None], done: Optional[Callable[[], None]] = None,
             easing=QEasingCurve.Type.OutCubic) -> None:
        self._halt(key)
        if not self.motion or duration <= 0:
            step(1.0)
            if done:
                done()
            return
        animation = QVariantAnimation(self)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setDuration(duration)
        animation.setEasingCurve(easing)

        def stepped(value) -> None:
            try:
                step(float(value))
            except RuntimeError:                # the window was taken away while it moved: there is nothing left to move
                animation.valueChanged.disconnect()
                animation.stop()
                if self._running.get(key) is animation:
                    del self._running[key]
                animation.deleteLater()

        animation.valueChanged.connect(stepped)

        def finished() -> None:
            if self._running.get(key) is animation:
                del self._running[key]
            animation.valueChanged.disconnect()         # see _halt
            animation.deleteLater()
            if done:
                try:
                    done()
                except RuntimeError:            # as above: its window is gone
                    pass

        animation.finished.connect(finished)
        self._running[key] = animation
        animation.start()

    def cancel(self, key: str) -> None:
        """Breaks it off for good. The line that was running out goes too: nothing else would take it away."""
        self._halt(key)
        self.overlay.set_sweep(key, None)

    def _halt(self, key: str) -> None:
        animation = self._running.pop(key, None)
        if animation:
            animation.finished.disconnect()
            # Let go of here and now. Held until Qt deletes the animation, it could be the last to hold this object, the
            # animation's own parent, which would then be deleted in the middle of that.
            animation.valueChanged.disconnect()
            animation.stop()
            animation.deleteLater()

    def busy(self, key: str) -> bool:
        return key in self._running

    def reveal(self, key: str, frame: BaseFrame, origin: QPointF, done: Optional[Callable[[], None]] = None) -> None:
        """Sweep, then open with what it holds. ``key`` names the window so a second call replaces the first."""
        frame.set_expand(0.0)
        frame.content.set_populate(0.0)
        target = QRect(frame.geometry())

        def opened(amount: float) -> None:
            # Both at once. The box is never further down than its lines: where the computer stands still for a second in the
            # middle of this, and it does when a video plays, there is a small window with something in it.
            frame.content.set_populate(amount)
            frame.set_expand(amount)

        def expand() -> None:
            self.overlay.set_sweep(key, None)
            frame.show()
            self._run(key, POPULATE_MS, opened, done)

        def sweep(amount: float) -> None:
            self.overlay.set_sweep(key, Sweep(origin, target, amount))

        self._run(key, SWEEP_MS, sweep, expand, QEasingCurve.Type.InOutSine)

    def glide(self, key: str, frame: BaseFrame, before: QRect, after: QRect) -> None:
        """To its new place, straight and quickly. Only the window moves; what it holds is laid out once, for the new size."""
        def step(amount: float) -> None:
            mix = lambda a, b: round(a + (b - a) * amount)
            frame.setGeometry(mix(before.x(), after.x()), mix(before.y(), after.y()), mix(before.width(), after.width()), mix(before.height(), after.height()))
        self._run(key, GLIDE_MS, step, lambda: frame.setGeometry(after))

    def retract(self, key: str, frame: BaseFrame, toward: QPointF, done: Optional[Callable[[], None]] = None) -> None:
        """The window folds back to a line and the line runs home to ``toward`` (the dock)."""
        target = QRect(frame.geometry())

        def gone() -> None:
            self.overlay.set_sweep(key, None)
            frame.hide()
            if done:
                done()

        def line() -> None:
            frame.hide()
            self._run(key, SWEEP_MS, lambda amount: self.overlay.set_sweep(key, Sweep(toward, target, 1.0 - amount)), gone,
                      QEasingCurve.Type.InOutSine)

        self._run(key, RETRACT_MS, lambda amount: frame.set_expand(1.0 - amount), line, QEasingCurve.Type.InCubic)
