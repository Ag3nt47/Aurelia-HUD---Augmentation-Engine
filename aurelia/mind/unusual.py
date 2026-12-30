"""What is out of the ordinary on this computer just now: memory, the graphics card's memory, the disk, the battery, and what
single programs hold and do, each against what is usual at this time of day (``habits.py``). A short burst is nothing; only what
lasts is told, once, with the program that is behind it.

What is wrong on any day, memory that is full or a battery that is empty, is the Watchman's to say (``aurelia/hud/startup.py``)."""

from __future__ import annotations

import re
import time
from datetime import datetime
from typing import Any, Callable, Collection, Optional

from ..sense.programs import Program, Programs
from ..sense.sentinel import Finding
from .habits import Habits, Lasting
from .trend import Trend

GB, MB = 1e9, 1e6
LASTS_S, WORKS_S = 300.0, 600.0
WEIGHS, WORKS = 0.3, 0.25           # from so many gigabytes, or cores, on a program's habits are learned
#: What some are called by a person. Shown only; a command names them as the system does.
CALLED = {"com.docker.backend": "Docker", "docker desktop": "Docker", "dockerd": "Docker", "vmmem": "The Linux machine inside Windows", "vmmemwsl": "The Linux machine inside Windows", "msmpeng": "Windows' virus scanner",
          "searchindexer": "Windows' search", "tiworker": "Windows Update", "trustedinstaller": "Windows Update", "dwm": "Windows' desktop", "msedge": "Edge", "chrome": "Chrome", "firefox": "Firefox", "code": "VS Code"}


def called(name: str) -> str:
    return CALLED.get(name.lower(), name[:1].upper() + name[1:])


def holds_containers(name: str) -> bool:
    return bool(re.match(r"(com\.)?docker|vmmem", name, re.IGNORECASE))


class Unusual:
    def __init__(self, habits: Habits, programs: Programs, on_card: Callable[[], list[tuple[int, Optional[int]]]] = list, containers: Callable[[], bool] = lambda: False) -> None:
        self.habits, self.programs, self._on_card, self._containers = habits, programs, on_card, containers
        self.lasting, self.slower = Lasting(LASTS_S), Lasting(WORKS_S, gap_s=1500.0)
        self.now: dict[str, float] = {}             # the last readings: memory and vram in percent, disk in megabytes a second, drain in percent an hour
        self._drain = Trend(1800.0, 600.0)
        self._disk: Optional[tuple[float, float]] = None
        self._tracked: set[str] = set()
        self._told: dict[str, str] = {}             # a program that was named -> the finding it was named in

    @property
    def active(self) -> set[str]:
        """What was told and still goes on."""
        return self.lasting.told | self.slower.told

    def look(self, now: float, wall: float, vitals: dict[str, float], moved: Optional[float] = None, elsewhere: Collection[str] = ()) -> list[Finding]:
        """``moved``: bytes read and written on the disks since the computer started. ``elsewhere``: what the Watchman has told already."""
        at, told = datetime.fromtimestamp(wall), []
        self.now = {name: vitals[name] for name in ("memory", "vram") if name in vitals}
        if moved is not None:
            if self._disk is not None and 0 < now - self._disk[0] < 60 and moved >= self._disk[1]:
                self.now["disk"] = (moved - self._disk[1]) / (now - self._disk[0]) / MB
            self._disk = now, moved
        if "battery" in vitals and not vitals.get("charging"):
            self._drain.add(now, vitals["battery"])
            if (rate := self._drain.per_minute()) is not None and rate < 0:
                self.now["drain"] = -60 * rate
        else:
            self._drain.clear()
            if vitals.get("charging"):
                self.lasting.over("drain")
        fresh = self.programs.step()
        #: name -> how many times the usual, and by how much at least, before it is unusual; from which value on it matters at all; whether the Watchman spoke of it
        rules = {"memory": (1.0, 15.0, 60.0, {"memory", "filling"}), "vram": (1.0, 25.0, 60.0, {"card"}), "disk": (4.0, 25.0, 25.0, set()), "drain": (1.6, 8.0, 0.0, {"draining", "battery", "empty"})}
        for name, value in self.now.items():
            times, least, matters, theirs = rules[name]
            usual = self.habits.usual(name, at)
            bad = usual is not None and value >= matters and value > usual.limit(times, least) and not theirs & set(elsewhere)
            if self.lasting.look(name, bad, now):
                told.append(getattr(self, f"_say_{name}")(value, usual, at, wall))
            self.habits.add(name, value, at)
        for name in self.lasting.told - set(self.now):          # it can no longer be read: what nobody sees is not told as going on
            self.lasting.look(name, False, now)
        if fresh:
            told += self._programs(at, now, wall)
        for key in set(self._told) - self.active:
            del self._told[key]
        return [finding for finding in told if finding is not None]

    # -- single programs
    def _programs(self, at: datetime, now: float, wall: float) -> list[Finding]:
        told = []
        for name, one in self.programs.table.items():
            gigabytes = one.memory / GB
            if name not in self._tracked and (gigabytes >= WEIGHS or one.cores >= WORKS or self.habits.usual(f"memory of {name}", at, 4) is not None):
                self._tracked.add(name)
            if name not in self._tracked:
                continue
            holds, works = self.habits.usual(f"memory of {name}", at, 4), self.habits.usual(f"work of {name}", at, 4)
            if self.slower.look(f"memory of {name}", holds is not None and self.now.get("memory", 0) >= 60 and gigabytes > holds.limit(2.0, 2.0) and name not in self._told.values(), now):
                told.append(self._finding(f"memory of {name}", name, f"{called(name)} holds {_size(gigabytes)} of memory, usually {_size(holds.middle)}.", (("Now", _size(gigabytes)), ("Usual at this time of day", _size(holds.middle))), "why it grew", wall))
            if self.slower.look(f"work of {name}", works is not None and one.cores > works.limit(3.0, 0.9), now):
                told.append(self._finding(f"work of {name}", name, f"{called(name)} has been working hard for more than ten minutes, which it does not usually do.", (("Keeps busy", _cores(one.cores)), ("Usual at this time of day", _cores(works.middle))), "what it is working on", wall))
            self.habits.add(f"memory of {name}", gigabytes, at, 4)
            self.habits.add(f"work of {name}", one.cores, at, 4)
        for gone in self._tracked - set(self.programs.table):       # it was closed: whatever it did is over
            self._tracked.discard(gone)
            self.slower.told -= {f"memory of {gone}", f"work of {gone}"}
        return told

    def _finding(self, key: str, name: str, what: str, evidence: tuple, unknown: str, wall: float) -> Finding:
        """With a step that helps: to look closer at the program that is behind it."""
        step, ask = ("", ""), ""
        if name and holds_containers(name) and self._containers():
            step, ask = ("containers", ""), "Shall I show its containers?"
        elif name:
            step, ask = ("details", name), "Shall I show its processes?"
        if name:
            self._told[key] = name
        return Finding(key, what, (*((("Program", name),) if name else ()), *evidence, ("Seen", time.strftime("%H:%M", time.localtime(wall)))), unknown, True, wall, step, ask, True)

    def _behind_memory(self, at: datetime) -> Optional[tuple[Program, Optional[float]]]:
        """The program that holds the most above what it usually does, and what that is."""
        best, most = None, 0.0
        for name, one in self.programs.table.items():
            usual = self.habits.usual(f"memory of {name}", at, 4)
            above = one.memory / GB - (usual.middle if usual else 0.0)
            if above > most:
                best, most = (one, usual.middle if usual else None), above
        return best if most >= 0.5 else None

    # -- the computer's own readings
    def _say_memory(self, value: float, usual: Any, at: datetime, wall: float) -> Finding:
        numbers = (("Memory in use", f"{value:.0f} %"), ("Usual at this hour", f"{usual.middle:.0f} %"))
        behind = self._behind_memory(at)
        if behind is None:
            return self._finding("memory", "", "Memory has been much fuller than usual for this hour.", numbers, "which program is behind it", wall)
        one, before = behind
        held = one.memory / GB
        most = value and one.memory * 100 / max(1.0, self._total()) > value * 0.5
        what = f"Memory is much fuller than usual at this hour: {called(one.name)} holds {'most of it, ' if most else ''}{_size(held)}{f', usually {_size(before)}' if before is not None and before < held * 0.7 else ''}."
        return self._finding("memory", one.name, what, (("It holds", _size(held)), *numbers), "whether it still needs it", wall)

    def _total(self) -> float:
        try:
            return float(self.programs.system.virtual_memory().total)
        except AttributeError:
            return 0.0

    def _say_vram(self, value: float, usual: Any, at: datetime, wall: float) -> Finding:
        numbers = (("In use", f"{value:.0f} %"), ("Usual at this hour", f"{usual.middle:.0f} %"))
        by_pid = {pid: one.name for one in self.programs.table.values() for pid in one.pids}
        held: dict[str, float] = {}
        for pid, size in self._on_card():
            if pid in by_pid:
                held[by_pid[pid]] = held.get(by_pid[pid], 0.0) + (size or 0.0)
        name = max(held, key=lambda n: held[n]) if any(held.values()) else ""
        there = (("On the card", ", ".join(list(held)[:6])[:150]),) if held else ()
        return self._finding("vram", name, f"The graphics card's memory is much fuller than usual at this hour{f': {called(name)} holds {_size(held[name] / GB)}' if name else ''}.", (*numbers, *there), "whether it is still needed" if name else "how much each program holds: the driver does not say", wall)

    def _say_disk(self, value: float, usual: Any, at: datetime, wall: float) -> Finding:
        name, much = self.programs.busiest_disk()
        named = name if much > 0.3 * value * MB else ""
        return self._finding("disk", named, f"The disk has been much busier than usual for some minutes{f': {called(named)} reads and writes the most' if named else ''}.", (("Read and written", f"{value:.0f} MB a second"), ("Usual at this hour", f"{usual.middle:.0f} MB a second")), "what is being read or written", wall)

    def _say_drain(self, value: float, usual: Any, at: datetime, wall: float) -> Finding:
        works = max(self.programs.table.values(), key=lambda one: one.cores, default=None)
        named = works.name if works is not None and works.cores >= 0.5 else ""
        return self._finding("drain", named, f"The battery is going faster than it usually does{f'. {called(named)} works the hardest' if named else ''}.", (("Loses", f"{value:.0f} % an hour"), ("Usual at this hour", f"{usual.middle:.0f} % an hour")), "how much of it the screen and the radio take", wall)


def _size(gigabytes: float) -> str:
    return f"{gigabytes:.1f} gigabytes" if gigabytes >= 1 else f"{gigabytes * 1000:.0f} megabytes"


def _cores(cores: float) -> str:
    return "next to nothing" if cores < 0.1 else "half a core" if 0.35 <= cores < 0.75 else f"{cores:.1f} cores" if cores < 10 else f"{cores:.0f} cores"
