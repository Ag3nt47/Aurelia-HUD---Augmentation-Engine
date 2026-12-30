"""Which program holds how much of the memory and works how hard, looked at a few processes at a time.

Asking every process at once takes long on a full computer, on Windows above all, where the system's own ones answer slowly.
So a look goes on where the last one stopped and ends after a few milliseconds; once all were asked there is a new table.
Programs of one name are counted together, as a browser's are."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, Iterator, Optional

ROUND_S = 30.0          # no new round sooner than this
SLOW_S, SELDOM = 0.002, 10      # a process that takes longer to answer is asked in every tenth round only


@dataclass
class Program:
    name: str
    memory: float = 0.0         # bytes
    cores: float = 0.0          # of the processor's, kept busy
    pids: list[int] = field(default_factory=list)


@dataclass
class _Seen:
    process: Any
    name: str
    at: float = 0.0
    spent: float = 0.0          # seconds of the processor, so far
    memory: float = 0.0
    cores: float = 0.0
    slow: bool = False
    empty: bool = False         # a thread of the system's own: it holds nothing, ever


def plain(name: Any) -> str:
    """A program's name as shown: without its ending, and with nothing in it that is not a letter one can print."""
    return " ".join("".join(c if c.isprintable() else " " for c in re.sub(r"\.exe$", "", str(name or ""), flags=re.IGNORECASE)).split())[:60]


class Programs:
    def __init__(self, system: Any = None) -> None:
        if system is None:
            try:
                import psutil as system
            except ImportError:
                system = None
        self.system = system
        self.table: dict[str, Program] = {}     # of the last whole round
        self.rounds = 0
        self._seen: dict[int, _Seen] = {}
        self._walk: Optional[Iterator[None]] = None
        self._began = -1e9

    def step(self, budget_s: float = 0.004) -> bool:
        """Goes on for so long. True when a round has just been finished: ``table`` is new."""
        if self.system is None:
            return False
        began = time.monotonic()
        if self._walk is None:
            if began - self._began < ROUND_S:
                return False
            self._began, self._walk = began, self._round()
        for _ in self._walk:
            if time.monotonic() - began >= budget_s:
                return False
        self._walk = None
        return True

    def whole(self) -> dict[str, Program]:
        """All of them now, for somebody who asked. Takes a while: only on a thread."""
        if self.system is not None:
            self._walk = None
            self._began = time.monotonic()
            for _ in self._round():
                pass
        return self.table

    def _round(self) -> Iterator[None]:
        table: dict[str, Program] = {}
        pids = self.system.pids()
        for gone in set(self._seen).difference(pids):
            del self._seen[gone]
        for pid in pids:
            seen = self._ask(pid)
            if seen is not None and seen.name:
                one = table.setdefault(seen.name, Program(seen.name))
                one.memory += seen.memory
                one.cores += seen.cores
                one.pids.append(pid)
            yield
        self.table, self.rounds = table, self.rounds + 1

    def _ask(self, pid: int) -> Optional[_Seen]:
        seen = self._seen.get(pid)
        if seen is not None and (seen.empty or seen.slow and (self.rounds + pid) % SELDOM):
            return seen if not seen.empty else None
        began = time.perf_counter()
        try:
            if seen is None or not seen.at:
                process = self.system.Process(pid)
                seen = _Seen(process, plain(process.name()))
                if pid == 0 or seen.name.lower() in ("system idle process", "idle"):
                    seen.empty = True
                self._seen[pid] = seen
            if seen.empty:
                return None
            with seen.process.oneshot():
                seen.memory = float(seen.process.memory_info().rss)
                spent = seen.process.cpu_times()
        except (self.system.Error, OSError):
            if seen is not None:
                seen.at = 1.0                   # it does not say: what was known of it stays, and it is not made anew each time
                seen.slow = True
            return seen
        now, total = time.monotonic(), float(spent.user + spent.system)
        if total < seen.spent:                  # its time ran backwards: the number belongs to another process by now
            del self._seen[pid]
            return self._ask(pid)
        seen.cores = max(0.0, total - seen.spent) / max(0.5, now - seen.at) if seen.at > 1.0 else 0.0
        seen.at, seen.spent = now, total
        seen.empty = not seen.memory
        seen.slow = time.perf_counter() - began > SLOW_S
        return seen

    # -- for one question
    def busiest_disk(self, seconds: float = 2.0) -> tuple[str, float]:
        """Which program reads and writes the most just now, and how many bytes a second. Only on a thread; empty when it does not show."""
        def read() -> dict[int, tuple[str, float]]:
            found = {}
            for pid, seen in list(self._seen.items()):
                try:
                    io = seen.process.io_counters()
                    found[pid] = (seen.name, float(io.read_bytes + io.write_bytes))
                except (AttributeError, self.system.Error, OSError):
                    continue
            return found
        if self.system is None:
            return "", 0.0
        first = read()
        time.sleep(seconds)
        moved: dict[str, float] = {}
        for pid, (name, total) in read().items():
            if pid in first:
                moved[name] = moved.get(name, 0.0) + max(0.0, total - first[pid][1])
        name, much = max(moved.items(), key=lambda item: item[1], default=("", 0.0))
        return (name, much / max(0.1, seconds)) if much > 0 else ("", 0.0)

    def roots(self, name: str) -> list[int]:
        """The processes of a program that were not started by another one of it: ending those ends it."""
        pids = set(self.table[name].pids) if name in self.table else set()
        out = []
        for pid in sorted(pids):
            try:
                process = self.system.Process(pid)
                if plain(process.name()) == name and process.ppid() not in pids:
                    out.append(pid)
            except (self.system.Error, OSError):
                continue
        return out
