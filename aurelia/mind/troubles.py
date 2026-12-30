"""Trouble that lasts, told from the text of the person's own terminal or editor: the same error for five minutes, or a build
that failed twice in a row. And a computer that is flat out for long.

Of what is read only the error's kind, its line without secrets and a few numbers are held, in memory, until it is gone."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Hashable, Optional

from ..sense.privacy import redact

LASTS_S = 300.0             # the same error this long, and one may be stuck
UNSEEN_S = 150.0            # not seen for this long: nobody knows whether it is still there, and the count starts again
LONG_S = 300.0              # a processor or a graphics card flat out for this long

#: How runs end, each at the start of a line: a file of code that merely mentions one has it in quotes.
_FAILED = re.compile(r"^[ \t]*(?:=+ .*?\b[1-9]\d* (?:failed|errors?)\b.*?=+|(?:Tests|Test Suites):\s+[1-9]\d* failed\b.*|FAILED \((?:failures|errors)=\d+.*\)|test result: FAILED\..*|BUILD FAILED\b.*|Build FAILED\b.*|Build failed\b.*|FAILURE: Build failed.*|error: could not compile\b.*|"
                     r"make(?:\[\d+\])?: \*\*\* .*|ninja: build stopped.*|npm (?:ERR!|error) (?:Test failed|code ELIFECYCLE).*|Process finished with exit code [1-9]\d*|=+ Build: .*?\b[1-9]\d* failed.*|Found [1-9]\d* errors?\b.*|[1-9]\d* failing\b.*|FAIL\s+[\w./-]+\s+[\d.]+m?s|"
                     r"(?:Process|Command|Job|The (?:terminal )?process) .{0,120}exited with (?:exit )?code:? [1-9]\d*)", re.MULTILINE)
_WORKED = re.compile(r"^[ \t]*(?:=+ (?!.*\b(?:failed|errors?)\b).*?\b\d+ passed\b.*?=+|(?:Tests|Test Suites):\s+(?!.*failed)\d+ passed\b.*|Ran \d+ tests? in .*\n+OK\b.*|test result: ok\..*|BUILD SUCCESS(?:FUL)?\b.*|Build succeeded\b.*|Process finished with exit code 0\b|=+ Build: \d+ succeeded, 0 failed.*|"
                     r"Finished `?(?:dev|release|test)\b.*|Found 0 errors\b.*|ok\s+[\w./-]+\s+[\d.]+m?s|webpack .*compiled successfully.*|✓ built in .*)", re.MULTILINE)
_TOOK = re.compile(r"\d+\.\d+ ?m?s\b|\d\d:\d\d")          # a run that says how long it took is told from the next one by that
#: An error as a program prints it: its name begins the line, or the file and the line number do.
_RAISED = re.compile(r"^(?:E[ \t]+)?(?:Uncaught |Unhandled |Exception in thread \"[^\"\n]*\" |fatal )?(?:[\w$]+\.)*([A-Z]\w*(?:Error|Exception)|panic|Segmentation fault|npm ERR!|error(?:\[[A-Z]\d+\])?)(?::[ \t]*|[ \t]+(?=\S)|[ \t]*$)([^\n]{0,200})", re.MULTILINE)
_COMPILED = re.compile(r"^(\S[^\n:(]{0,160}?(?::\d+(?::\d+)?|\(\d+(?:,\d+)?\)))\s?:? (?:fatal )?error(?: ([A-Z]{1,4}\d{3,5}))?: ([^\n]{3,200})", re.MULTILINE)


def outcomes(text: str) -> list[tuple[bool, str]]:
    """How each build or test run that can be read in this text ended, in turn: whether it went well, and its line."""
    text = text[-20_000:]
    found = [(m.start(), m.end(), good, " ".join(m.group().split())) for pattern, good in ((_FAILED, False), (_WORKED, True)) for m in pattern.finditer(text)]
    out: list[tuple[int, bool, str]] = []
    for start, end, good, line in sorted(found):
        # One run often says so more than once: "error: could not compile", and "make: *** Error 1" right below it.
        if out and start - out[-1][0] < 200 and not _a_run_between(text[out[-1][0]:start]):
            out[-1] = (end, good and out[-1][1], line if not good or out[-1][1] else out[-1][2])
        else:
            out.append((end, good, line))
    return [(good, line) for _, good, line in out]


def _a_run_between(text: str) -> bool:
    """A prompt with a command between two results makes them the results of two runs."""
    return bool(re.search(r"^(?:\S*[$#%>❯➜]\s*\S|PS [^>\n]*>\s*\S|.*?[\w~/\\)\]][$#%>]\s+\S)|test session starts", text, re.MULTILINE))


def signature(text: str) -> Optional[tuple[str, str]]:
    """The name of the last error a program printed into this text, and what it says."""
    text = text[-12_000:]
    found = [(m.start(), m[1], m[2]) for m in _RAISED.finditer(text)] + [(m.start(), f"error {m[2]}" if m[2] else "error", m[3]) for m in _COMPILED.finditer(text)]
    if not found:
        return None
    _, name, says = max(found)
    if name.startswith("error") and len(says) < 3:
        return None                 # a heading, and no error
    return name, redact(" ".join(says.split()))[:160]


def _alike(a: tuple[str, str], b: tuple[str, str]) -> bool:
    plain = lambda one: re.sub(r"0x[0-9a-f]+|\d+", "#", one[1])
    return a[0] == b[0] and plain(a) == plain(b)


@dataclass
class _Error:
    what: tuple[str, str]
    since: float
    seen: float
    there: bool = True


@dataclass
class _Runs:
    last: list[tuple[bool, str]] = field(default_factory=list)
    known: list[str] = field(default_factory=list)      # the lines of runs that say how long they took: scrolled back to, they are no new ones
    long: int = 0                   # how long the text was
    failed: int = 0                 # runs that failed, one after the other
    seen: float = 0.0


@dataclass(frozen=True)
class Trouble:
    kind: str                       # "error" or "build"
    name: str                       # "TypeError", or the line that says it failed
    says: str
    lasts: float = 0.0
    times: int = 0


class Troubles:
    """Fed with what can be read in a tool of the person's, ``where`` being that window or a part of it. Holds the last few windows only."""

    def __init__(self) -> None:
        self._errors: dict[Hashable, _Error] = {}
        self._runs: dict[Hashable, _Runs] = {}

    def forget(self) -> None:
        self._errors.clear()
        self._runs.clear()

    def see(self, where: Hashable, text: str, now: float) -> None:
        what, held = signature(text), self._errors.get(where)
        if what is None:
            if held is not None:
                held.there = False      # gone for now. Back after another try, it is the same trouble still
        elif held is not None and _alike(held.what, what) and now - held.seen <= UNSEEN_S:
            held.seen, held.there = now, True
        else:
            self._errors[where] = _Error(what, now, now)
        self._count(self._runs.setdefault(where, _Runs()), outcomes(text), len(text), now)
        for kept in (self._errors, self._runs):
            while len(kept) > 6:
                kept.pop(min(kept, key=lambda key: kept[key].seen))

    @staticmethod
    def _count(runs: _Runs, found: list[tuple[bool, str]], long: int, now: float) -> None:
        """How many failed since the last that went well. The same result seen again is no new run, so only what was
        added since the last look counts; a screen that was cleared in between holds a new one."""
        runs.seen, was, runs.long = now, runs.long, long
        if found == runs.last or not found and long >= was / 2:
            return                          # as before; or only scrolled to where no result is seen
        # What is still there of the last look: the longest end of the old that the new begins with.
        same = next((n for n in range(min(len(runs.last), len(found)), 0, -1) if runs.last[-n:] == found[:n]), 0)
        for good, line in found[same:]:
            timed = bool(_TOOK.search(line))
            if timed and line in runs.known:
                continue
            runs.known = [*runs.known, line][-20:] if timed else runs.known
            runs.failed = 0 if good else runs.failed + 1
        runs.last = found[-12:]

    def now(self, now: float) -> list[Trouble]:
        """What is wrong at this moment and has been for long enough."""
        out = [Trouble("build", (r.last[-1][1] if r.last else "")[:120], (r.last[-1][1] if r.last else "")[:200], times=r.failed) for r in self._runs.values() if r.failed >= 2 and r.last and now - r.seen <= UNSEEN_S]
        return out or [Trouble("error", e.what[0], e.what[1], lasts=now - e.since) for e in self._errors.values() if e.there and now - e.since >= LASTS_S and now - e.seen <= UNSEEN_S / 2]


class FlatOut:
    """Whether a reading stays at the top for long. A short dip does not end it, a real one does."""

    def __init__(self, high: float = 95.0, low: float = 80.0, lasts: float = LONG_S) -> None:
        self.high, self.low, self.lasts = high, low, lasts
        self._since: Optional[float] = None
        self._seen = 0.0
        self._short = 0.0               # how much of the time it was below the mark

    def add(self, value: Optional[float], now: float) -> bool:
        if value is None or value < self.low or self._since is not None and now - self._seen > 30:
            self._since = None
        if value is not None and value >= self.high and self._since is None:
            self._since, self._short = now, 0.0
        elif self._since is not None and value is not None and value < self.high:
            self._short += now - self._seen
        self._seen = now
        return self._since is not None and now - self._since >= self.lasts and self._short <= 0.15 * (now - self._since)
