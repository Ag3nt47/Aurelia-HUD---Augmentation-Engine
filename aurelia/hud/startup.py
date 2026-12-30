"""Waking up: each part of her is really checked, says so in a line, and its instruments come alive one after another.

The list stands at the lower left, never in the middle, takes no clicks and goes by itself. What does not work is
said in words. After an update, or with less motion, all is there at once.
"""

from __future__ import annotations

import logging
import re
import shutil
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QRectF, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..mind.trend import Trend, about
from ..reticle.window import glass, keep_out_of_captures
from ..spatial.paths import store_dir
from ..spatial.widgets import paint

log = logging.getLogger("aurelia.hud")
STEP_MS, WAIT_S, STAYS_MS = 330, 6.0, 2600


@dataclass(frozen=True)
class Check:
    name: str
    #: None while it is not known yet, else whether it works and a few words.
    ask: Callable[[], Optional[tuple[bool, str]]]
    missing: str = ""               # what is said when it does not work


def checks(host: Any) -> list[Check]:
    """What she is made of, and how each is told to work. ``host`` is the assistant."""
    from ..mind import eyes
    from ..mind.abilities import CATALOGUE

    def sees() -> Optional[tuple[bool, str]]:
        return None if not host.senses.names_from else (host.senses.names_from != "none", "watching")

    def knows() -> tuple[bool, str]:
        return (True, "ready") if eyes.ready() else (False, "being fetched" if host.research._getting else "not here yet")

    def speaks() -> tuple[bool, str]:
        return (True, "muted") if host.manager.policy.muted else (bool(getattr(host._real_voice, "spoken", False)), "her own" if host.voice_choice == "natural" else "the computer's" if getattr(host._real_voice, "spoken", False) else "captions only")

    def room() -> tuple[bool, str]:
        free = shutil.disk_usage(store_dir()).free / 1e9
        return free > 3, f"{free:,.0f} GB free"

    def power() -> tuple[bool, str]:
        now = host.vitals.read(1.0)
        if "battery" not in now:
            return True, "mains"
        return now["battery"] > 20 or bool(now.get("charging")), f"{now['battery']:.0f} %" + (", charging" if now.get("charging") else "")
    return [Check("Sight", sees, "I cannot see the names of things in other programs"), Check("Reticle", lambda: (host.reticle.on, "holding the pointer" if host.reticle.replace_cursor else "beside the pointer")),
            Check("Recognition", knows, "I cannot name pictures yet"), Check("Voice", speaks), Check("Thinking", lambda: (True, host.talk.brain.name if host.talk.brain else "built-in rules")),
            Check("Abilities", lambda: (True, f"{sum(host.research.abilities.has(a.key) for a in CATALOGUE if a.listed)} of {sum(a.listed for a in CATALOGUE)} here, the rest on call")),
            Check("Storage", room, "The disk is nearly full"), Check("Power", power, "The battery is low")]


class Startup(QWidget):
    def __init__(self, host: QObject, what: list[Check], *, lit: Callable[[int], None] = lambda n: None, tick: Callable[[], None] = lambda: None, done: Callable[[list[str]], None] = lambda missing: None) -> None:
        super().__init__()
        glass(self)
        self.host, self.what, self._lit, self._tick, self._done = host, what, lit, tick, done
        self.lines: list[tuple[str, bool, str]] = []
        self._began, self.over = 0.0, False
        self._timer = QTimer(self)
        self._timer.setInterval(STEP_MS)
        self._timer.timeout.connect(self._next)

    def start(self) -> None:
        self._began = time.monotonic()
        area = QGuiApplication.primaryScreen().availableGeometry()
        tall = 34 + 19 * len(self.what)
        self.setGeometry(area.left() + 24, area.bottom() - tall - 210, 330, tall)
        self.show()
        keep_out_of_captures(self)
        self._next()
        self._timer.start()

    def _next(self) -> None:
        if len(self.lines) >= len(self.what):
            self._timer.stop()
            self.over = True
            missing = [c.missing for c, (_, ok, _) in zip(self.what, self.lines) if not ok and c.missing]
            self._done(missing)
            QTimer.singleShot(STAYS_MS, self, self.close)
            return
        check = self.what[len(self.lines)]
        try:
            found = check.ask()
        except Exception as error:
            log.info("%s could not be checked: %s", check.name, error)
            found = (False, "not checked")
        if found is None:
            if time.monotonic() - self._began < WAIT_S:
                return                              # it is still starting: the list waits for it
            found = (False, "no answer")
        self.lines.append((check.name, *found))
        self._lit(len(self.lines))
        self._tick()
        self.update()

    @paint.safely
    def paintEvent(self, event) -> None:
        t = self.host.manager.tokens
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        whole = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.fillRect(whole, paint.color(t["panel"], 0.86))
        painter.setPen(QPen(paint.color(t["accent"], 0.5), 1))
        painter.drawRect(whole)
        painter.fillRect(QRectF(0, 0, whole.width() * len(self.lines) / max(1, len(self.what)), 2.5), paint.color(t["accent"]))
        painter.setFont(paint.font(t, -2, bold=True))
        painter.setPen(paint.color(t["accent"]))
        paint.text(painter, QRectF(12, 7, 300, 16), "AURELIA  ·  ONLINE" if self.over else "AURELIA  ·  WAKING UP")
        coming = [(self.what[len(self.lines)].name, True, "checking")] if len(self.lines) < len(self.what) else []
        for n, (name, ok, words) in enumerate([*self.lines, *coming]):
            y = 27 + 19 * n
            colour = paint.color(t["link"]["same"] if ok else t["severity"]["warning"])
            painter.setFont(paint.font(t, -2))
            painter.setPen(paint.color(t["text"]))
            paint.text(painter, QRectF(12, y, 110, 17), name.upper())
            painter.setPen(colour)
            paint.text(painter, QRectF(120, y, whole.width() - 132, 17), words.upper(), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        painter.end()


def heaviest(what: str) -> str:
    """The program that holds the most memory (``memory``) or uses the most of the processor: "chrome holds the most, 3.1 gigabytes".
    Nothing when that cannot be told. Programs of one name are counted together, as a browser's are."""
    try:
        import psutil
    except ImportError:
        return ""
    held: dict[str, float] = {}
    for process in psutil.process_iter(["name", "memory_info", "cpu_percent"]):
        try:
            name = re.sub(r"\.exe$", "", str(process.info["name"] or ""), flags=re.IGNORECASE)
            amount = process.info["memory_info"].rss if what == "memory" else float(process.info["cpu_percent"] or 0.0)
        except (AttributeError, TypeError, psutil.Error):
            continue
        if name and name.lower() not in ("system idle process", "idle"):
            held[name] = held.get(name, 0.0) + amount
    if not held:
        return ""
    name, amount = max(held.items(), key=lambda item: item[1])
    if what == "memory":
        return f"{name} holds the most, {amount / 1e9:.1f} gigabytes" if amount >= 3e8 else ""
    return f"{name} is using the most of it" if amount >= 50 else ""


class Watchman:
    """Says what the person would want to know before they ask: once, and again only after it was well for a while."""

    def __init__(self, room: Callable[[], float] = lambda: shutil.disk_usage(store_dir()).free / 1e9, most: Optional[Callable[[str], str]] = None) -> None:
        self._room, self._told, self._since = room, set(), {}
        self._most = most or heaviest          # which program holds the most of the memory, or works the processor hardest
        self.urgent: set[str] = set()           # of what was said last: what cannot wait, and is said aloud whatever her mood
        self._climb = Trend(180.0, 75.0)        # memory, in percent
        self._filled = 0.0                      # how full it was when she warned that it is filling up: well again is ten below that
        self._drain = Trend(1800.0, 480.0)      # the battery moves in whole percents: it takes minutes to see how fast it goes

    def look(self, vitals: dict[str, float], now: Optional[float] = None) -> list[str]:
        now = time.monotonic() if now is None else now
        try:
            free = self._room()
        except OSError:
            free = 1e9
        battery = vitals.get("battery", 100.0) if not vitals.get("charging") else 100.0
        full = empty = None                     # in how many minutes, if it goes on like this
        if "memory" in vitals:
            self._climb.add(now, vitals["memory"])
            full = self._climb.minutes_to(97.0)
        if "battery" in vitals and not vitals.get("charging"):
            self._drain.add(now, vitals["battery"])
            empty = self._drain.minutes_to(3.0)
        else:
            self._drain.clear()
        #: name -> whether it is so, whether it is well again, for how long it must last, what is said
        found = {"empty": (battery <= 7, battery > 15, 0, f"The battery is at {battery:.0f} percent. Plug in now, or save your work."),
                 "battery": (battery <= 18, battery > 30, 0, f"The battery is down to {battery:.0f} percent."),
                 "disk": (free < 4, free > 8, 0, f"The disk is nearly full: {free:.1f} gigabytes are left."),
                 "filling": (full is not None and full <= 8 and 60 <= vitals["memory"] < 94, vitals.get("memory", 0) < self._filled - 10, 9, f"Memory is filling up. At this rate it is full {about(full or 1)}."),
                 "draining": (empty is not None and empty <= 30 and battery > 18, battery > 60, 9, f"The battery is going fast. At this rate it is empty {about(empty or 1)}."),
                 "memory": (vitals.get("memory", 0) >= 94, vitals.get("memory", 0) < 85, 20, "Memory is almost full. Closing a program would help."),
                 "flat out": (vitals.get("cpu", 0) >= 97, vitals.get("cpu", 0) < 80, 90, "The processor has been flat out for a minute and a half."),
                 "heat": (vitals.get("heat", 0) >= 88, vitals.get("heat", 0) < 78, 12, f"The graphics card is at {vitals.get('heat', 0):.0f} degrees. It needs air."),
                 "card": (vitals.get("vram", 0) >= 97, vitals.get("vram", 0) < 88, 30, "The graphics card's memory is full, so things may stutter.")}
        said, urgent = [], set()
        for name, (bad, well, lasts, sentence) in found.items():
            if well:
                self._told.discard(name)
            if not bad:
                self._since.pop(name, None)
                continue
            if now - self._since.setdefault(name, now) >= lasts and name not in self._told:
                self._told.add(name)
                if name == "filling":
                    self._filled = vitals["memory"]
                if name in ("memory", "filling", "flat out") and (which := self._most("memory" if name == "filling" else name)):
                    sentence = f"Memory is almost full: {which}." if name == "memory" else f"{sentence} {which[0].upper()}{which[1:]}." if name == "filling" else f"{sentence[:-1]}: {which}."
                if name in ("empty", "disk"):
                    urgent.add(sentence)
                said.append(sentence)
        if "empty" in self._told and len(said) > 1:
            said = [s for s in said if not s.startswith("The battery is down")]
        self.urgent = urgent
        return said
