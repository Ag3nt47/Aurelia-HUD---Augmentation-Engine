"""What is usual on this computer: for each reading, the middle and the spread of what it was at this time of day on the last
days. From that, whether something is unusual now, and has been for long enough to be worth a word.

One number is kept a day for each reading and part of the day, and only the last two weeks of them: the file stays small.
Nothing here measures anything, and nothing is said before enough days were seen."""

from __future__ import annotations

import json
import logging
import os
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Any, Optional

log = logging.getLogger("aurelia.hud")

DAYS_KEPT, DAYS_NEEDED = 14, 3      # a habit is what was so on three days at least
NAMES_KEPT = 60                     # readings kept: the computer's own, and the programs that weigh something
LEAST = 20                          # readings before a part of a day says anything
HELD = 120                          # readings of the part of the day that runs; then every second one is dropped


@dataclass(frozen=True)
class Usual:
    middle: float
    spread: float                   # one standard deviation, from the median of the distances, so that one odd day does not stretch it
    days: int

    def limit(self, times: float, least: float, sigmas: float = 4.0) -> float:
        """Above this it is unusual: far outside the spread, and also a good deal more in plain numbers."""
        return self.middle + max(sigmas * self.spread, self.middle * (times - 1), least)


class Habits:
    """``add`` readings, ask ``usual``. Every name has 24 parts of the day, or fewer (``parts``) for what is seen seldom."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path
        self._lock = threading.Lock()
        #: name -> part of the day -> [[day, value, readings], ...], the oldest first
        self._kept: dict[str, dict[int, list[list[float]]]] = {}
        #: name -> (day, part), what was read in it so far, every how manyth is kept, and how many came
        self._running: dict[str, list[Any]] = {}
        self.changed = False
        self._read()

    # -- learning
    def add(self, name: str, value: float, now: datetime, parts: int = 24) -> None:
        with self._lock:
            when = (now.toordinal(), now.hour * parts // 24)
            run = self._running.get(name)
            if run is None or run[0] != when:
                if run is not None:
                    self._close(name, run)
                run = self._running[name] = [when, [], 1, 0]
            run[3] += 1
            if run[3] % run[2] == 0:
                run[1].append(value)
                if len(run[1]) >= HELD:
                    run[1], run[2] = run[1][::2], run[2] * 2

    def _close(self, name: str, run: list) -> None:
        (day, part), values, every, _ = run
        if len(values) * every < LEAST:
            return
        days = self._kept.setdefault(name, {}).setdefault(part, [])
        value, weight = median(values), len(values) * every
        if days and days[-1][0] == day:                 # the same hour in two pieces: she was started again in between
            before = days[-1]
            days[-1] = [day, round((before[1] * before[2] + value * weight) / (before[2] + weight), 2), before[2] + weight]
        else:
            days.append([day, round(value, 2), weight])
            del days[:-DAYS_KEPT]
        self.changed = True
        if len(self._kept) > NAMES_KEPT:                # what was not seen for weeks goes first, then what is hardly known: a newcomer does not drive out a habit
            def worth(other: str) -> tuple[bool, int, int]:
                seen = [entry[0] for entries in self._kept[other].values() for entry in entries]
                return max(seen) > day - 3 * DAYS_KEPT // 2, len(seen), max(seen)
            del self._kept[min(reversed(list(self._kept)), key=worth)]

    # -- asking
    def usual(self, name: str, now: datetime, parts: int = 24) -> Optional[Usual]:
        """What it is at this time of day. Too few days at this very hour: the hours beside it, then the whole day. None: not known yet."""
        with self._lock:
            kept, here, today = self._kept.get(name, {}), now.hour * parts // 24, now.toordinal()
            for near in ([here], [(here - 1) % parts, here, (here + 1) % parts], list(kept)):
                seen = [entry for part in near for entry in kept.get(part, ())]
                days = {entry[0] for entry in seen if entry[0] <= today}
                if len(days) >= DAYS_NEEDED:
                    values = [entry[1] for entry in seen]
                    middle = median(values)
                    return Usual(middle, 1.4826 * median(abs(v - middle) for v in values), len(days))
        return None

    def days(self) -> int:
        """On how many days she has watched so far."""
        with self._lock:
            return len({entry[0] for parts in self._kept.values() for days in parts.values() for entry in days} | {run[0][0] for run in self._running.values()})

    # -- the file
    def _read(self) -> None:
        if self.path is None:
            return
        try:
            for name, parts in json.loads(self.path.read_text(encoding="utf-8"))["usual"].items():
                self._kept[str(name)[:80]] = {int(part): [[int(d), float(v), int(n)] for d, v, n in days][-DAYS_KEPT:] for part, days in parts.items() if days}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            log.info("What is usual here could not be read, so it is learned anew: %s", error)
            self._kept = {}
        self._kept = {name: parts for name, parts in list(self._kept.items())[:NAMES_KEPT] if parts}

    def save(self) -> None:
        """Also what the running part of the day has so far: she may be closed before it is over."""
        with self._lock:
            for name, run in self._running.items():
                if len(run[1]) * run[2] >= LEAST:           # what is too little to say anything goes on being gathered
                    self._close(name, run)
                    run[1], run[2], run[3] = [], 1, 0
            newest = max((run[0][0] for run in self._running.values()), default=0)
            self._running = {name: run for name, run in self._running.items() if run[0][0] == newest}       # programs come and go
            if self.path is None or not self.changed:
                return
            body, self.changed = json.dumps({"usual": self._kept}, separators=(",", ":")), False
        write_whole(self.path, body)

    def forget(self) -> None:
        with self._lock:
            self._kept, self._running, self.changed = {}, {}, False
        if self.path is not None:
            self.path.unlink(missing_ok=True)


def write_whole(path: Path, body: str) -> None:
    """The file as it was, or the new one, never half of one. Readable by this user only."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        draft = path.with_name(f".{path.name}.{os.getpid()}")
        handle = os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(body)
        os.replace(draft, path)
    except OSError as error:
        log.warning("%s could not be written: %s", path.name, error)


class Lasting:
    """Whether something has been so for a while. It is told once, and again only after it was well for as long."""

    def __init__(self, lasts_s: float, gap_s: float = 90.0) -> None:
        self.lasts_s, self.gap_s = lasts_s, gap_s
        self._since: dict[str, float] = {}
        self._well: dict[str, float] = {}
        self._seen: dict[str, float] = {}
        self.told: set[str] = set()

    def over(self, name: str) -> None:
        """It has ended for certain: nothing to wait for."""
        for kept in (self._since, self._well, self._seen):
            kept.pop(name, None)
        self.told.discard(name)

    def look(self, name: str, bad: bool, now: float) -> bool:
        """True at the moment it is worth telling."""
        if now - self._seen.get(name, now) > self.gap_s:        # not watched in between: it starts over
            self._since.pop(name, None)
            self._well.pop(name, None)
        self._seen[name] = now
        if bad:
            self._well.pop(name, None)
            if now - self._since.setdefault(name, now) >= self.lasts_s and name not in self.told:
                self.told.add(name)
                return True
            return False
        self._since.pop(name, None)
        if name in self.told:
            if now - self._well.setdefault(name, now) >= self.lasts_s:
                self.told.discard(name)
                self._well.pop(name, None)
        else:
            self._seen.pop(name, None)                          # nothing to keep about what is well
        return False
