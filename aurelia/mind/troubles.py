"""Trouble that lasts, told from the text of the person's own terminal or editor: the same error for five minutes, or a build
that failed twice in a row. And a computer that is flat out for long.

Of what is read only the error's kind, its line without secrets and a few numbers are held, in memory, until it is gone."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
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


#: A prompt with room for a command behind it, in the forms shells give it by themselves. A line of output that merely holds a
#: ">" or a "%" is none: taking one for a prompt would make two runs of one.
_PROMPT = (r"^(?:\([\w. -]{1,40}\) ?)?(?:[$❯»]|➜ +\S+(?: git:\([^)\n]{0,80}\))?(?: ✗)?|[\w.-]{1,40}@[\w.-]{1,60}[^\n$#%>]{0,120}[$#%>]|~?/[^\n$#%❯>]{0,120}(?<!\d)[$#%❯]|~ ?[$#%❯]|\[[^\]\n]{1,80}\][$#%]|(?:ba|z|k)?sh(?:-[\d.]+)?[$#%]|"
           r"[A-Za-z][\w.-]{0,40}[$❯➜]|(?:PS )?[A-Za-z]:\\[^>\n]{0,200}>|PS [~/][^>\n]{0,200}>)")
_COMMAND = re.compile(rf"{_PROMPT}(?:[ \t]+|(?<=>))(?=\S)[^\n]*", re.MULTILINE)
_IDLE = re.compile(rf"{_PROMPT}[ \t]*\Z", re.MULTILINE)


@dataclass(frozen=True)
class Run:
    good: bool
    line: str                       # the line that says how it ended: the failure, where there was one
    lines: tuple[str, ...]          # all that said so, the last of them at most: by these it is known again when its beginning is out of sight
    commanded: bool                 # a command stands above it, below the run before


def _commands(text: str) -> list[re.Match]:
    """The prompts with a command behind them. A bare prompt can look like one: "➜  project git:(main)"."""
    return [m for m in _COMMAND.finditer(text) if not _IDLE.match(m.group())]


def runs_in(text: str) -> list[Run]:
    """The runs whose results can be read here, in turn. One run says how it ended many times over (each file of a parallel
    make, each package of a test), so two results are two runs only with a command between them."""
    found = [(m.start(), good, " ".join(m.group().split())) for pattern, good in ((_FAILED, False), (_WORKED, True)) for m in pattern.finditer(text)]
    if not found:
        return []
    commands = [m.start() for m in _commands(text)]
    out: list[Run] = []
    before = -1
    for start, good, line in sorted(found):
        commanded = any(before < at < start for at in commands)
        if out and not commanded:
            last = out[-1]
            out[-1] = Run(good and last.good, line if last.good and not good else last.line, (*last.lines, line)[-60:], last.commanded)
        else:
            out.append(Run(good, line, (line,), commanded))
        before = start
    return out


def outcomes(text: str) -> list[tuple[bool, str]]:
    """How each build or test run that can be read in this text ended, in turn: whether it went well, and its line."""
    return [(run.good, run.line) for run in runs_in(text[-20_000:])]


def _left_behind(below: str) -> bool:
    """Whether what stands below an error says that the work has gone on: a run that went well, or another command that has printed something."""
    if _WORKED.search(below) and not _FAILED.search(below):
        return True
    command = next(iter(_commands(below)), None)
    return command is not None and any(line.strip() and not _IDLE.match(line) and not _COMMAND.match(line) for line in below[command.end():].splitlines())


def signature(text: str) -> Optional[tuple[str, str]]:
    """The name of the last error a program printed into this text, and what it says. None when the work has gone on since."""
    text = text[-12_000:]
    found = [(m.start(), m.end(), m[1], m[2]) for m in _RAISED.finditer(text)] + [(m.start(), m.end(), f"error {m[2]}" if m[2] else "error", m[3]) for m in _COMPILED.finditer(text)]
    if not found:
        return None
    _, end, name, says = max(found)
    if name.startswith("error") and len(says) < 3 or _left_behind(text[end:]):
        return None                 # a heading, and no error; or one that is over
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
    last: list[Run] = field(default_factory=list)
    before: int = 0                 # what ``failed`` was before the last of them: that one may still be going on, and end otherwise
    over: bool = False              # a prompt waited below it, so what comes next is another run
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
        self._count(self._runs.setdefault(where, _Runs()), text, now)
        for kept in (self._errors, self._runs):
            while len(kept) > 6:
                kept.pop(min(kept, key=lambda key: kept[key].seen))

    @staticmethod
    def _count(runs: _Runs, text: str, now: float) -> None:
        """How many failed since the last that went well. The same result seen again is no new run, so only what was
        added since the last look counts; a screen that was cleared in between holds a new one."""
        text = text[-20_000:]
        found, idle = runs_in(text), _IDLE.search(text) is not None
        runs.seen, was, runs.long = now, runs.long, len(text)
        if not found and len(text) >= was / 2:
            runs.over = runs.over or idle
            return                          # only scrolled to where no result is seen
        # What is still there of the last look: the longest end of the old that the new begins with.
        same = next((n for n in range(min(len(runs.last), len(found)), 0, -1) if all(new.lines[0] in old.lines for old, new in zip(runs.last[-n:], found))), 0)

        def add(run: Run) -> None:
            runs.before, runs.failed = runs.failed, 0 if run.good else runs.failed + 1
        if same:
            last, now_so = runs.last[-1], found[same - 1]
            if last.good and not now_so.good:
                runs.failed = runs.before   # it went on, and has failed after all
                add(now_so)
            # A run that has failed did so, also when only a part of it that went well is still in sight.
            found[same - 1] = replace(now_so, good=last.good and now_so.good, line=now_so.line if last.good else last.line, lines=tuple(dict.fromkeys((*last.lines, *now_so.lines)))[-60:])
        if not same and found and runs.last and not runs.over and not found[0].commanded:
            runs.failed = runs.before       # its beginning went out of sight while it goes on: it is the run of the last look still
        for run in found[same:]:
            timed = bool(_TOOK.search(run.lines[0]))
            if timed and run.lines[0] in runs.known:
                continue
            runs.known = [*runs.known, run.lines[0]][-20:] if timed else runs.known
            add(run)
        runs.last, runs.over = found[-12:], idle

    def now(self, now: float) -> list[Trouble]:
        """What is wrong at this moment and has been for long enough."""
        out = [Trouble("build", (r.last[-1].line if r.last else "")[:120], (r.last[-1].line if r.last else "")[:200], times=r.failed) for r in self._runs.values() if r.failed >= 2 and r.last and now - r.seen <= UNSEEN_S]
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
