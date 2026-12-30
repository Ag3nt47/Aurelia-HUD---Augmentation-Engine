"""Whether she may interrupt. Whatever finds something worth a word hands in a ``Candidate``; this alone decides whether it
is dropped, has to wait for a better moment, comes as one silent line, or is said aloud.

The rules are cheap, so they can be asked every few seconds: one word per subject in a while, a budget for the hour, silence
while the person types, is in a call or is away, and what they waved off today stays off. What they take up or wave off is
remembered as one number per kind of thing. Every decision is kept for a while with its reason, so "why did you tell me
that?" has a true answer. No model has a part in any of it.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections import deque
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any, Callable, Optional

log = logging.getLogger("aurelia.hud")
DROP, WAIT, LINE, ALOUD = "drop", "wait", "line", "aloud"

SURE = 0.6                  # below this she is guessing, and says nothing
WORTH = 0.38                # relevance and urgency together, times how sure she is and what the person made of such things before
URGENT = 0.9                # this cannot wait: it passes the budget and the typing
PRESSING = 0.6              # this is worth a line over a film or a game
PER_HOUR = 4                # silent lines in one hour
APART_S = 180.0             # between two of them
LEAST, MOST = 0.4, 1.25     # how little and how much the person's answers can make a kind of thing count
_BACK_A_DAY = 0.1           # of the way back to 1 for each day that passes


@dataclass(frozen=True)
class Candidate:
    """Something that could be said. All three numbers run from 0 to 1."""
    subject: str                    # what exactly it is about: "meeting:standup at ten". What stands before the colon is its kind
    sentence: str                   # one line, with the offer as its last question if there is one
    why: str                        # what made her think of it, as the end of "because …"
    relevance: float = 0.5          # how much it has to do with what the person does
    urgency: float = 0.3            # how much is lost by telling it later
    confidence: float = 0.9         # how sure it is that it is so
    offer: Any = None               # what a plain yes does
    again_s: float = 3600.0         # the same subject not before this
    tag: str = "NOTICED"

    @property
    def kind(self) -> str:
        return self.subject.partition(":")[0]


@dataclass(frozen=True)
class Moment:
    """What the person is doing now, as far as it matters here."""
    state: str = ""                 # one of those of mind/situation.py
    typing: bool = False
    call: bool = False
    engaged: bool = False           # she is speaking, thinking or waiting for an answer
    quiet: bool = False             # asked to be left alone, or a full-screen app is in front


@dataclass(frozen=True)
class Verdict:
    what: str
    because: str


@dataclass(frozen=True)
class Entry:
    at: float
    candidate: Candidate
    verdict: Verdict


class Gate:
    def __init__(self, path: Optional[Path] = None, *, today: Callable[[], date] = date.today) -> None:
        self.path, self._today = path, today
        self.record: deque[Entry] = deque(maxlen=80)
        self._told: dict[str, float] = {}               # subject -> when it was last told
        self._lines: deque[float] = deque(maxlen=PER_HOUR * 4)
        self._weights: dict[str, float] = {}            # kind -> what the person made of it; 1 is the start
        self._off: dict[str, str] = {}                  # kind -> the day on which it was waved off
        self._day = ""
        self._load()

    # -- deciding ------------------------------------------------------------------------------------------------
    def decide(self, one: Candidate, moment: Moment, now: Optional[float] = None) -> Verdict:
        """What becomes of it. ``line`` and ``aloud`` count as told from here on; ``wait`` may be asked again at any time."""
        now = time.monotonic() if now is None else now
        verdict = self._judge(one, moment, now)
        if verdict.what in (LINE, ALOUD):
            self._told[one.subject] = now
            self._lines.append(now)
            if len(self._told) > 200:
                self._told = dict(sorted(self._told.items(), key=lambda item: item[1])[-100:])
        last = next((e for e in reversed(self.record) if e.candidate.subject == one.subject), None)
        if last is None or last.verdict != verdict or verdict.what in (LINE, ALOUD):         # the same waiting, asked every few seconds, is one entry
            if not (last is not None and last.verdict.what in (LINE, ALOUD) and verdict.what == DROP):      # it has been told: that it is not told again is no news
                self.record.append(Entry(now, one, verdict))
        return verdict

    def _judge(self, one: Candidate, moment: Moment, now: float) -> Verdict:
        if one.confidence < SURE:
            return Verdict(DROP, "I was not sure enough of it")
        if one.subject in self._told and now - self._told[one.subject] < one.again_s:
            return Verdict(DROP, "I had told you already")
        urgent = one.urgency >= URGENT and one.confidence >= 0.8
        if moment.quiet:
            return Verdict(WAIT, "you wanted to be left alone, or something filled the screen")
        if urgent:
            return Verdict(LINE, "it could not wait, and you were in a call") if moment.call else Verdict(ALOUD, "it could not wait")
        if self.is_off(one.kind):
            return Verdict(DROP, "you waved such things off today")
        if one.confidence * (0.6 * one.relevance + 0.4 * one.urgency) * self.weight(one.kind) < WORTH:
            return Verdict(DROP, "it was not worth an interruption")
        for bad, because in ((moment.state == "away", "you were away"), (moment.call, "you were in a call"), (moment.typing, "you were typing"), (moment.engaged, "we were talking"),
                             (moment.state in ("watching", "playing") and one.urgency < PRESSING, f"you were {moment.state}")):
            if bad:
                return Verdict(WAIT, because)
        if self._lines and now - self._lines[-1] < APART_S and one.urgency < PRESSING:
            return Verdict(WAIT, "I had just told you something else")
        if sum(now - at < 3600 for at in self._lines) >= PER_HOUR:
            return Verdict(WAIT, "I had said enough for one hour")
        return Verdict(LINE, "it was worth a line and could be read later")

    # -- what others of her said by themselves ------------------------------------------------------------------------
    def was_aloud(self, because: str) -> None:
        """What was just told as a line was spoken after all: the record says what happened, and not what was meant."""
        if self.record and self.record[-1].verdict.what == LINE:
            self.record[-1] = replace(self.record[-1], verdict=Verdict(ALOUD, because))

    def was_said(self, sentence: str, why: str, *, aloud: bool = False, because: str = "", now: Optional[float] = None) -> None:
        """A part of her that does not ask here said something unasked: it uses up the hour's budget, and can be asked about."""
        now = time.monotonic() if now is None else now
        self._lines.append(now)
        self.record.append(Entry(now, Candidate(f"other:{sentence}", sentence, why), Verdict(ALOUD if aloud else LINE, because or "it could not wait" if aloud else "it was worth a line and could be read later")))

    # -- being answered ------------------------------------------------------------------------------------------------
    def last(self, within: float = 900.0, now: Optional[float] = None) -> Optional[Entry]:
        """What was told last, if that was not long ago."""
        now = time.monotonic() if now is None else now
        return next((e for e in reversed(self.record) if e.verdict.what in (LINE, ALOUD) and now - e.at <= within), None)

    def taken_up(self, kind: str) -> None:
        self._learn(kind, 1.15)

    def waved_off(self, kind: str) -> None:
        """"Not now": nothing more of the kind today unless it is urgent, and it has to be worth more from then on."""
        self._off[kind] = self._today().isoformat()
        self._learn(kind, 0.8)

    def declined(self, kind: str) -> None:
        """A plain no to the offer: the line itself may still have been welcome."""
        self._learn(kind, 0.92)

    def is_off(self, kind: str) -> bool:
        return self._off.get(kind) == self._today().isoformat()

    def weight(self, kind: str) -> float:
        self._new_day()
        return self._weights.get(kind, 1.0)

    def why(self, entry: Entry) -> str:
        how = "I said it aloud because" if entry.verdict.what == ALOUD else "I kept it to one silent line because"
        return f"Because {entry.candidate.why}. {how} {entry.verdict.because}."

    def held(self, within: float = 3600.0, now: Optional[float] = None) -> list[Entry]:
        """What she kept to herself of late, the last word on each subject, and still so."""
        now = time.monotonic() if now is None else now
        last: dict[str, Entry] = {}
        for entry in self.record:
            last.pop(entry.candidate.subject, None)
            last[entry.candidate.subject] = entry
        return [e for e in last.values() if e.verdict.what in (DROP, WAIT) and now - e.at <= within]

    def forget(self) -> None:
        """All she learned from the person's answers, and the record."""
        self.record.clear()
        self._weights.clear()
        self._off.clear()
        self._save()

    # -- keeping: a number and a day per kind of thing, and nothing of what was said -----------------------------------
    def _learn(self, kind: str, by: float) -> None:
        self._weights[kind] = max(LEAST, min(MOST, self.weight(kind) * by))
        self._save()

    def _new_day(self) -> None:
        """What was learned fades: a kind of thing waved off in a bad week gets another chance."""
        today = self._today()
        if self._day == today.isoformat():
            return
        try:
            days = max(0, (today - date.fromisoformat(self._day)).days) if self._day else 0
        except ValueError:
            days = 0
        self._day = today.isoformat()
        left = (1 - _BACK_A_DAY) ** min(days, 365)
        self._weights = {kind: 1 + (weight - 1) * left for kind, weight in self._weights.items()}

    def _load(self) -> None:
        try:
            kept = json.loads(self.path.read_text(encoding="utf-8")) if self.path else {}
            self._weights = {str(k)[:40]: max(LEAST, min(MOST, float(v))) for k, v in list(kept.get("weights", {}).items())[:60]}
            self._off = {str(k)[:40]: str(v) for k, v in list(kept.get("off", {}).items())[:60]}
            self._day = str(kept.get("day", ""))
        except (OSError, ValueError, TypeError, AttributeError):
            self._weights, self._off, self._day = {}, {}, ""

    def _save(self) -> None:
        if not self.path:
            return
        self._new_day()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            draft = self.path.with_suffix(".new")
            draft.write_text(json.dumps({"day": self._day, "weights": {k: round(v, 3) for k, v in self._weights.items()}, "off": {k: v for k, v in self._off.items() if self.is_off(k)}}), encoding="utf-8")
            os.replace(draft, self.path)
        except OSError as error:
            log.warning("What was learned about interruptions could not be kept: %s", error)
