"""How the reticle moves, worked out in numbers only: nothing here draws, waits or knows of Qt.

Every constant of the design is in ``Timing``. Time is passed in, so a test can walk through a lock
frame by frame, and nothing depends on how many frames a computer manages: the follower's 0.14 is
its step at 60 frames a second, and it covers the same ground in the same time at 30 or at 144.
"""

from __future__ import annotations

import math
import zlib
from collections import deque
from dataclasses import dataclass
from enum import Enum
from typing import Optional

Point = tuple[float, float]


@dataclass(frozen=True)
class Timing:
    # the follower and what trails behind it
    lerp: float = 0.14              # the part of the way the ring covers in one frame, at 60 frames a second
    ghosts: int = 7                 # 6 to 8 look right
    ghost_lag_ms: float = 20.0      # each ghost is where the ring was this much earlier than the one before
    ghost_alpha: float = 0.42       # of the nearest one; the last has all but faded
    # colour fringes in a fast sweep
    fringe_from: float = 1400.0     # pointer speed at which they start, in pixels a second
    fringe_full: float = 4200.0     # and at which they are widest
    fringe_px: int = 3
    # closing in on a target
    flash_frames: int = 2
    flash_px: int = 4
    flash_gap_ms: float = 400.0     # never more than three flashes in a second, however fast the targets change
    acquire_ms: float = 160.0
    outset: tuple[float, float] = (14.0, 44.0)  # how far outside the target the brackets start: a third of its size, within these
    hold_gap: float = 6.0           # where they wait, amber, until it is clear the target is meant
    # locking on
    lock_ms: float = 120.0
    sweep: str = "down"             # the scanline runs "down" the target, or "across" it
    # while what it is on is being analysed, the line goes over it again and again
    scan_ms: float = 1000.0
    scan_rest_ms: float = 450.0
    # the telemetry tag
    decrypt_step_ms: float = 40.0   # the glyphs change this often
    decrypt_steps: int = 9          # and a label of any length has settled after this many changes
    veil: int = 3                   # scrambled glyphs running ahead of the settled ones
    # reading under it: a while after the lock the ring and the tether step back
    calm_after_ms: float = 900.0
    calm_ms: float = 240.0
    calm: float = 0.25              # how much of them is left; 1 leaves them as they are
    touch_poll_ms: int = 50         # with a finger nothing follows; this only notices the next tap
    away_ms: float = 60_000.0       # nothing has moved for so long: the pointer is looked for this seldom too

    def __post_init__(self) -> None:
        if not 0 < self.lerp <= 1 or not 0 <= self.ghosts <= 16 or self.sweep not in ("down", "across"):
            raise ValueError("lerp is above 0 and at most 1, ghosts 0 to 16, and sweep is down or across.")


def ease_out(t: float) -> float:
    return 1.0 - (1.0 - min(1.0, max(0.0, t))) ** 3


class Follower:
    """The ring that chases the pointer, the ghosts behind it, and how fast the pointer is going."""

    def __init__(self, timing: Timing) -> None:
        self.timing = timing
        self.at: Point = (0.0, 0.0)
        self.speed = 0.0
        self.heading = (1.0, 0.0)
        self.still = True
        self._aim: Optional[Point] = None
        self._past: deque[tuple[float, float, float]] = deque(maxlen=128)

    def jump(self, to: Point, now_ms: float) -> None:
        self.at, self._aim, self.speed, self.still = to, to, 0.0, True
        self._past.clear()
        self._past.append((now_ms, *to))

    def step(self, aim: Point, now_ms: float) -> None:
        if self._aim is None:
            self.jump(aim, now_ms)
            return
        gone = max(0.1, now_ms - self._past[-1][0])
        dx, dy = aim[0] - self._aim[0], aim[1] - self._aim[1]
        far = math.hypot(dx, dy)
        # Smoothed over about 40 ms: one uneven report from a mouse is not a sweep.
        self.speed += (far / gone * 1000 - self.speed) * (1 - math.exp(-gone / 40))
        if far > 1:
            self.heading = (dx / far, dy / far)
        self._aim = aim
        part = 1 - (1 - self.timing.lerp) ** (gone * 60 / 1000)
        x, y = self.at[0] + (aim[0] - self.at[0]) * part, self.at[1] + (aim[1] - self.at[1]) * part
        if math.hypot(aim[0] - x, aim[1] - y) < 0.4:
            x, y = aim
        self.at = (x, y)
        self._past.append((now_ms, x, y))
        oldest = self._where(now_ms - self.timing.ghosts * self.timing.ghost_lag_ms)
        self.still = self.at == aim and math.hypot(oldest[0] - x, oldest[1] - y) < 0.5
        if self.still:
            self.speed = 0.0

    def _where(self, when: float) -> Point:
        after = self._past[-1]
        for before in reversed(self._past):
            if before[0] <= when:
                span = after[0] - before[0]
                part = (when - before[0]) / span if span else 0.0
                return before[1] + (after[1] - before[1]) * part, before[2] + (after[2] - before[2]) * part
            after = before
        return after[1], after[2]

    def ghosts(self) -> list[Optional[Point]]:
        """Where each ghost is, nearest first, or None for one that has caught up with the ring."""
        if self.still or not self._past:
            return [None] * self.timing.ghosts
        now = self._past[-1][0]
        spots = [self._where(now - (index + 1) * self.timing.ghost_lag_ms) for index in range(self.timing.ghosts)]
        return [spot if math.hypot(spot[0] - self.at[0], spot[1] - self.at[1]) > 2 else None for spot in spots]

    def fringe(self) -> tuple[int, int]:
        """How far red and blue part, along the sweep, in whole pixels: it is only drawn anew when it changes."""
        timing = self.timing
        width = timing.fringe_px * min(1.0, max(0.0, (self.speed - timing.fringe_from) / (timing.fringe_full - timing.fringe_from)))
        if width <= 0:
            return 0, 0
        # One of eight ways, so that a curving sweep is not painted anew in every frame.
        turn = round(math.atan2(self.heading[1], self.heading[0]) / (math.pi / 4)) * math.pi / 4
        width = round(max(1.0, width))
        return round(math.cos(turn) * width), round(math.sin(turn) * width)


class Phase(Enum):
    IDLE = "idle"           # cyan, roaming
    FLASH = "flash"         # the glitch, counted in frames
    ACQUIRE = "acquire"     # amber, closing in
    LOCK = "lock"           # brackets snap flush, one scanline, the tether runs out
    LOCKED = "locked"       # high contrast, telemetry


class Sequence:
    """From seeing a target to being locked on it. ``step`` is called once for each frame drawn."""

    def __init__(self, timing: Timing, still: bool = False) -> None:
        self.timing, self.still = timing, still
        self.phase = Phase.IDLE
        self.sure = False           # it is clear that this target is meant
        self.frames = 0
        self._since = 0.0
        self._flashed = -1e9

    def enter(self, sure: bool, now_ms: float) -> None:
        """A new target."""
        self.sure, self._since, self.frames = sure, now_ms, 0
        if self.still:
            self.phase = Phase.LOCKED if sure else Phase.ACQUIRE
        elif self.timing.flash_frames and now_ms - self._flashed >= self.timing.flash_gap_ms:
            self.phase, self._flashed = Phase.FLASH, now_ms
        else:
            self.phase = Phase.ACQUIRE

    def confirm(self, sure: bool) -> None:
        """The same target again. Once locked it stays locked until it is left."""
        self.sure = self.sure or sure
        if self.still and self.sure:
            self.phase = Phase.LOCKED

    def leave(self) -> None:
        self.phase, self.sure = Phase.IDLE, False

    def step(self, now_ms: float) -> None:
        if self.still or self.phase in (Phase.IDLE, Phase.LOCKED):
            return
        if self.phase is Phase.FLASH:
            self.frames += 1
            if self.frames > self.timing.flash_frames:
                self.phase, self._since = Phase.ACQUIRE, now_ms
        if self.phase is Phase.ACQUIRE and self.sure and now_ms - self._since >= self.timing.acquire_ms:
            self.phase, self._since = Phase.LOCK, now_ms
        elif self.phase is Phase.LOCK and now_ms - self._since >= self.timing.lock_ms:
            self.phase, self._since = Phase.LOCKED, now_ms

    def progress(self, now_ms: float) -> float:
        """How far the closing in, or the locking, has come: 0 to 1."""
        length = {Phase.ACQUIRE: self.timing.acquire_ms, Phase.LOCK: self.timing.lock_ms}.get(self.phase)
        if length is None or self.still:
            return 0.0 if self.phase in (Phase.IDLE, Phase.FLASH) else 1.0
        return min(1.0, max(0.0, (now_ms - self._since) / length)) if length else 1.0

    def gap(self, now_ms: float, size: float) -> float:
        """How far outside the target the brackets stand. ``size`` is its shorter side."""
        low, high = self.timing.outset
        start, hold = min(high, max(low, size / 3)), self.timing.hold_gap
        if self.phase is Phase.LOCKED:
            return 0.0
        if self.phase is Phase.LOCK:
            return hold * (1 - ease_out(self.progress(now_ms)))
        return start + (hold - start) * ease_out(self.progress(now_ms))

    def told(self, now_ms: float) -> float:
        """How long the telemetry has been up, in milliseconds. Without motion it is simply there."""
        if self.phase is not Phase.LOCKED:
            return 0.0
        return math.inf if self.still else now_ms - self._since

    def busy(self, now_ms: float) -> bool:
        """Whether the next frame will look different."""
        if self.phase in (Phase.FLASH, Phase.LOCK):
            return True
        if self.phase is Phase.ACQUIRE:
            return not self.still and (self.sure or self.progress(now_ms) < 1)
        return self.phase is Phase.LOCKED and self.told(now_ms) <= self.timing.decrypt_step_ms * (self.timing.decrypt_steps + 1)


GLYPHS = "#%&@$*+=<>/\\|?!0123456789ABCDEFX"


def decipher(text: str, told_ms: float, timing: Timing = Timing()) -> str:
    """The label as it looks after so long: settled at the front, scrambled just ahead, nothing yet beyond."""
    step = len(text) if math.isinf(told_ms) else int(told_ms // timing.decrypt_step_ms)
    settled = step * math.ceil(len(text) / max(1, timing.decrypt_steps))
    if settled >= len(text):
        return text
    veil = "".join(char if char == " " else GLYPHS[zlib.crc32(f"{step}:{index}".encode()) % len(GLYPHS)]
                   for index, char in enumerate(text[settled:settled + timing.veil], settled))
    return text[:settled] + veil


def trace(start: Point, end: Point, cut: float = 10.0) -> list[Point]:
    """A line as on a circuit board: straight up or down, one corner cut at 45 degrees, straight across."""
    (x, y), (to_x, to_y) = start, end
    cut = min(cut, abs(to_x - x), abs(to_y - y))
    if cut < 0.5:
        # In line with each other already, or near enough for one bend.
        return [start, end] if abs(to_x - x) < 0.5 or abs(to_y - y) < 0.5 else [start, (x, to_y), end]
    across, down = math.copysign(cut, to_x - x), math.copysign(cut, to_y - y)
    points = [start, (x, to_y - down), (x + across, to_y), end]
    return [point for index, point in enumerate(points) if index == 0 or point != points[index - 1]]


def calmed(rested_ms: float, timing: Timing = Timing()) -> float:
    """How much of the ring and the tether shows after resting on a locked target for so long, in tenths."""
    part = min(1.0, max(0.0, (rested_ms - timing.calm_after_ms) / timing.calm_ms)) if timing.calm_ms else float(rested_ms >= timing.calm_after_ms)
    return round(1 - (1 - timing.calm) * part, 1 if part < 1 else 3)


def along(points: list[Point], part: float) -> list[Point]:
    """The first part (0 to 1) of a line, by length."""
    lengths = [math.dist(a, b) for a, b in zip(points, points[1:])]
    left = sum(lengths) * min(1.0, max(0.0, part))
    out = [points[0]]
    for (a, b), length in zip(zip(points, points[1:]), lengths):
        if left >= length:
            out.append(b)
            left -= length
            continue
        if left > 0:
            out.append((a[0] + (b[0] - a[0]) * left / length, a[1] + (b[1] - a[1]) * left / length))
        break
    return out
