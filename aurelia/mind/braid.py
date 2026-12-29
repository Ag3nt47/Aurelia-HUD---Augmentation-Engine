"""The live storyboard: everything looked at and said, woven into one picture.

Each document, page or subject is a *thread*, and grows a *bead* for each moment that adds
something. Threads *cross* where they share a name, a file or a stated fact, and a crossing says
what it found: the same thing in both places, a value that changed, or two values that cannot
both be right. That last kind is what a person is told about.

All of it is worked out here. A model can add threads and beads of its own, such as an idea, a
question or a plan, and gets the whole braid in words when it is asked something.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable, Optional

from ..sense.privacy import redact
from .understanding import DATE, HAPPENS, Attention, FILE, Fact, facts, names, tells_nothing

MAX_THREADS, MAX_BEADS = 12, 40
KINDS = ("seen", "said", "did", "idea", "question", "decision", "plan")


@dataclass
class Bead:
    id: str
    at: float
    text: str
    kind: str = "seen"


@dataclass
class Thread:
    id: str
    name: str
    app: str = ""
    beads: list[Bead] = field(default_factory=list)
    names: dict[str, int] = field(default_factory=dict)
    facts: dict[str, Fact] = field(default_factory=dict)
    looked: float = 0.0           # seconds of attention
    last: float = 0.0
    #: Words with a capital that may only be there because a sentence starts: "Aiko books the rooms."
    maybe: list[str] = field(default_factory=list)
    exact: bool = False                 # its text came from the file itself: a glance at the screen does not correct it

    @property
    def key(self) -> str:
        return self.name.casefold()


@dataclass(frozen=True)
class Crossing:
    """Where two threads meet. For a ``change`` both ends are one thread, then and now."""

    kind: str                     # shared, agree, conflict, change
    a: str
    b: str
    about: str
    key: str = ""
    left: str = ""
    right: str = ""
    at: float = 0.0

    def slot(self) -> tuple:
        return (self.kind, *sorted((self.a, self.b)), self.about.casefold(), self.key, *sorted((self.left, self.right)))


_COST = re.compile(r"\b(?:budget|cost|costs|price|fee|total|estimate|for|the|of|in|at|on|a|an|our|my|per|to)\b", re.IGNORECASE)


def _same_cost(fact: Fact, other: Thread) -> Optional[Fact]:
    """"Budget for the camp" and "Camp in the Serengeti" are one cost under two names, where only one of them can be meant."""
    mine = set(_COST.sub(" ", f"{fact.about} {fact.key}".lower()).split())
    if not mine:
        return None
    found = [f for f in other.facts.values() if f.kind == "money" and (theirs := set(_COST.sub(" ", f"{f.about} {f.key}".lower()).split())) and (mine <= theirs or theirs <= mine)]
    return found[0] if len(found) == 1 else None


_FILLER = frozenset("the and for with from into that this our your his her their its are was were will have has had not but all may can could would should about after before until then than there here when where which who whom what".split())


def _same_event(one: Fact, other: Fact) -> bool:
    """Two dates beside one name differ only when they are dates of one thing: dinner with Priya is not when Priya checks the numbers."""
    if one.kind != "date" or one.key.lower() != "date":
        return True
    said = [{w[:5] for w in re.findall(r"[a-z]{3,}", DATE.sub(" ", f.text).lower()) if w not in _FILLER} - {w[:5] for w in re.findall(r"[a-z]{3,}", one.about.lower())} for f in (one, other)]
    return bool(said[0] & said[1]) or not (said[0] and said[1])


def _written(fact: "Fact") -> str:
    """The name of a fact the way it stood there: Tromsø, not tromsø."""
    found = re.search(re.escape(fact.key), fact.text or "", re.IGNORECASE)
    return found.group() if found else fact.key


class Braid:
    """Safe to use from any thread. ``version`` goes up with each change worth drawing."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self._lock = threading.RLock()
        self.path = path
        self.threads: dict[str, Thread] = {}
        self.texts: dict[str, str] = {}             # what was read of each thing, at its longest. Kept while she runs, and written nowhere.
        self.crossings: list[Crossing] = []
        self.version = 0
        self.focus: Optional[str] = None
        self._number = 0
        self._saved = 0
        if path:
            self._load()

    # -- weaving --------------------------------------------------------------------------------------
    def thread(self, name: str, app: str = "", at: Optional[float] = None) -> Thread:
        with self._lock:
            key = name.casefold()
            found = next((t for t in self.threads.values() if t.key == key), None)
            if found is None:
                self._number += 1
                found = Thread(f"t{self._number}", name[:120], app)
                self.threads[found.id] = found
                self.version += 1
                self._make_room(found.id)
            found.last = max(found.last, at or time.time())
            return found

    def _make_room(self, but: str) -> None:
        while len(self.threads) > MAX_THREADS:
            idle = min((t for t in self.threads.values() if t.id != but), key=lambda t: (t.last, t.looked))
            del self.threads[idle.id]
            self.crossings = [c for c in self.crossings if idle.id not in (c.a, c.b)]

    def add(self, name: str, text: str, *, kind: str = "seen", app: str = "", more: str = "", at: Optional[float] = None, exact: bool = False) -> list[Crossing]:
        """A bead on a thread. ``more`` is the text around it, read for facts but not shown. ``exact`` says that it is the
        thing's own text, from its file: what was read of it off the screen before, misreadings included, gives way.
        Returns the crossings it made."""
        now = at or time.time()
        text, more = redact(" ".join(text.split()))[:300], redact(more)[:20000]
        with self._lock:
            thread = self.thread(name, app, now)
            have = self.texts.pop(thread.name, "")
            if exact and more.strip():
                have = ""
                thread.facts.clear()
                thread.exact = True
                self.crossings = [c for c in self.crossings if thread.id not in (c.a, c.b)]
            elif thread.exact:
                more = ""                       # the file has said what stands in it
            if more.strip() and " ".join(more.split()) not in " ".join(have.split()):       # read piece by piece, it adds up in the order it was read
                have = more if " ".join(have.split()) in " ".join(more.split()) else f"{have}\n{more}"
            if have:
                self.texts[thread.name] = have[-12000:]
            for old in list(self.texts)[:-MAX_THREADS]:
                del self.texts[old]
            if kind == "seen" or self.focus is None:  # where the person is, not what was done or said elsewhere
                self.focus = thread.id
            if text and not any(bead.text == text for bead in thread.beads[-6:]):
                self._number += 1
                thread.beads.append(Bead(f"b{self._number}", now, text, kind if kind in KINDS else "seen"))
                del thread.beads[:-MAX_BEADS]
                self.version += 1
            # The same words with their line breaks lost add nothing, and would run two lines into one.
            if thread.exact and not exact:
                return []
            return self._read(thread, more if " ".join(text.split()) in " ".join(more.split()) else f"{more}\n{text}", now)

    def look(self, attention: Attention, seconds: float, at: Optional[float] = None) -> list[Crossing]:
        """The person rested on something for this long."""
        if not attention.subject or tells_nothing(attention.subject):
            return []
        shown = attention.sentence or ("" if attention.kind in ("shape", "panel", "window") else attention.thing)  # "rectangle" tells no story
        made = self.add(attention.subject, shown if len(shown) > 3 else "", app=attention.app, more=attention.text, at=at)
        with self._lock:
            self.thread(attention.subject).looked += seconds
        return made

    def _read(self, thread: Thread, text: str, now: float) -> list[Crossing]:
        made: list[Crossing] = []
        for name in [*names(text), *(match.group() for match in FILE.finditer(text))]:
            if name.casefold() != thread.key:
                thread.names[name] = thread.names.get(name, 0) + 1
        thread.maybe = list(dict.fromkeys([*re.findall(r"\b[A-Z][a-z]{2,}\b", text), *thread.maybe]))[:80]
        if len(thread.names) > 80:
            thread.names = dict(sorted(thread.names.items(), key=lambda item: -item[1])[:60])
        for fact in facts(text):
            key = "|".join(fact.slot)
            before = thread.facts.get(key)
            if before is not None and not before.same_value(fact) and before.kind == fact.kind and _same_event(before, fact):
                made.append(Crossing("change", thread.id, thread.id, fact.about, fact.key, before.value, fact.value, now))
            thread.facts[key] = fact
        if len(thread.facts) > 120:
            thread.facts = dict(list(thread.facts.items())[-100:])
        for other in self.threads.values():
            if other.id != thread.id:
                made += self._cross(thread, other, now)
        known = {c.slot() for c in self.crossings}
        fresh = [c for c in made if c.slot() not in known]
        if fresh:
            # What a thread says now replaces what it said before about the same thing.
            for crossing in fresh:
                self.crossings = [c for c in self.crossings if not (c.kind in ("agree", "conflict") and crossing.kind in ("agree", "conflict")
                                  and {c.a, c.b} == {crossing.a, crossing.b} and (c.about.casefold(), c.key) == (crossing.about.casefold(), crossing.key))]
            self.crossings = [*self.crossings, *fresh][-60:]
            self.version += 1
        return fresh

    def _cross(self, thread: Thread, other: Thread, now: float) -> list[Crossing]:
        out = []
        theirs = {name.casefold(): name for name in other.names}
        common = [name for name in thread.names if name.casefold() in theirs]
        # What one of them surely names, the other names too when it only begins a sentence with it.
        common += [name for one, two in ((thread, other), (other, thread)) for name in one.names if name in two.maybe and name not in two.names]
        # One shared name can be chance; it is drawn, but only a stated fact is compared.
        if common:
            about = max(common, key=lambda name: thread.names.get(name, 0) + other.names.get(theirs.get(name.casefold(), name), 0))
            if not any(c.kind == "shared" and {c.a, c.b} == {thread.id, other.id} for c in self.crossings):
                out.append(Crossing("shared", other.id, thread.id, about, at=now))
        for key, fact in thread.facts.items():
            twin = other.facts.get(key) or (_same_cost(fact, other) if common and fact.kind == "money" else None)
            if twin is None or twin.kind != fact.kind:
                continue
            if not fact.about and not common:
                continue  # "Owner" in two papers that share nothing else is two owners
            about = fact.about or (common[0] if common and fact.kind != "money" else "")       # what costs so much is in the words themselves
            if fact.same_value(twin):
                if fact.kind != "text" or fact.about:
                    out.append(Crossing("agree", other.id, thread.id, about, fact.key, twin.value, fact.value, now))
            elif _same_event(fact, twin):
                out.append(Crossing("conflict", other.id, thread.id, about, fact.key, twin.value, fact.value, now))
        return out

    # -- telling --------------------------------------------------------------------------------------------
    def name(self, thread_id: str) -> str:
        found = self.threads.get(thread_id)
        return found.name if found else "something closed"

    def known(self, name: str, sentence: str, thing: str, most: int = 5) -> list[tuple[str, str, str]]:
        """What the storyboard has on one thing: rows of what, its value, and whether other places
        ``agree`` with it, ``conflict``, or it ``change``d. The rows that matter most come first."""
        rows: list[tuple[int, tuple[str, str, str]]] = []
        with self._lock:
            here = next((t for t in self.threads.values() if t.key == name.casefold()), None)
            for fact in facts(sentence):
                told = [c for c in self.crossings if here and here.id in (c.a, c.b) and c.kind != "shared"
                        and c.key.casefold() == fact.key.casefold() and (not fact.about or c.about.casefold() in (fact.about.casefold(), ""))]
                state = "conflict" if any(c.kind == "conflict" for c in told) else ""
                rows.append((1 if state else 3, (fact.key.capitalize(), fact.value, state)))
                for c in told:
                    if c.kind == "change":
                        rows.append((2, ("Before", c.left, "change")))
                    else:
                        other, value = (c.b, c.right) if c.a == here.id else (c.a, c.left)
                        rows.append((0, (self.name(other), value, c.kind)) if c.kind == "conflict" else (4, (self.name(other), "says the same", "agree")))
            word = thing.strip(" .,:;“”\"'()").casefold()
            if len(word) > 2:
                for other in sorted(self.threads.values(), key=lambda t: -t.last):
                    if other is not here and any(word == n.casefold() or word in n.casefold().split() for n in other.names):
                        rows.append((5, ("Also in", other.name, "")))
        rows.sort(key=lambda row: row[0])
        return list(dict.fromkeys(row for _, row in rows))[:most]

    def say(self, crossing: Crossing) -> str:
        """A crossing as one spoken sentence."""
        a, b = self.name(crossing.a), self.name(crossing.b)
        what = f"{crossing.about}’s {crossing.key}" if crossing.about and crossing.key else f"the {crossing.key}" if " " in crossing.key else crossing.key or crossing.about
        if crossing.about and crossing.key and re.search(rf"\b{re.escape(crossing.about.lower())}\b", crossing.key.lower()):
            what = "the " + re.sub(rf"\b{re.escape(crossing.about)}\b", crossing.about, crossing.key, flags=re.IGNORECASE)     # it names whose it is
        if crossing.key in HAPPENS:             # a town does not depart
            what = f"the {crossing.key}"
        written = next((found.group() for t in (crossing.b, crossing.a) if t in self.threads for f in self.threads[t].facts.values() if f.key == crossing.key and (found := re.search(re.escape(f.key), f.text, re.IGNORECASE))), "")
        if written:                             # names keep their capitals
            what = what.replace(crossing.key, written[:1].lower() + written[1:])
        if crossing.kind == "change":
            return f"In {a}, {what} changed from {crossing.left} to {crossing.right}."
        if crossing.kind == "conflict":
            return f"{a} says {what} is {crossing.left}, but {b} says {crossing.right}."
        if crossing.kind == "agree":
            return f"{a} and {b} agree on {what}: {crossing.right}."
        return f"{a} and {b} both mention {crossing.about}."

    def notable(self, since: float = 0.0) -> list[Crossing]:
        order = {"conflict": 0, "change": 1, "agree": 2, "shared": 3}
        with self._lock:
            return sorted((c for c in self.crossings if c.at >= since), key=lambda c: (order[c.kind], -c.at))

    def words(self, most: int = 6, beads: int = 6) -> str:
        """The braid for a model: threads by how recent they are, their facts, and the crossings."""
        with self._lock:
            lines = []
            for thread in sorted(self.threads.values(), key=lambda t: -t.last)[:most]:
                mark = " (in view now)" if thread.id == self.focus else ""
                lines.append(f"Thread “{thread.name}”{f' in {thread.app}' if thread.app else ''}{mark}, {round(thread.looked)} s of attention")
                lines += [f"  {time.strftime('%H:%M', time.localtime(bead.at))} {bead.kind}: {bead.text}" for bead in thread.beads[-beads:]]
                stated = [f"{fact.about + ' ' if fact.about else ''}{fact.key} = {fact.value}" for fact in list(thread.facts.values())[-8:]]
                if stated:
                    lines.append("  states: " + "; ".join(stated))
            lines += [f"Crossing: {self.say(c)}" for c in self.notable()[:10]]
            return "\n".join(lines) or "Nothing has been woven yet."

    def brief(self, since: float = 0.0, most: int = 5) -> list[str]:
        """The story so far in a few sentences, most useful first, with no model at all."""
        with self._lock:
            threads = sorted((t for t in self.threads.values() if t.last >= since), key=lambda t: -t.last)
            if not threads:
                return ["Nothing has caught your eye yet, so there is no story to tell."]
            now = threads[0]
            out = [f"You are on {now.name}{f', and before that {_list([t.name for t in threads[1:4]])}' if len(threads) > 1 else ''}."]
            loud = self.notable(since)
            out += [self.say(c) for c in loud if c.kind in ("conflict", "change")][:3]
            key = [f for f in now.facts.values() if f.kind != "text" and f.key != "date"][-3:]
            if key and len(out) < 4:
                out.append(f"{now.name} says {_list([f'{(f.about + chr(8217) + chr(115) + chr(32)) if f.about else str()}{_written(f)} is {f.value}' for f in key])}.")
            out += [self.say(c) for c in loud if c.kind in ("agree", "shared")][:1]
            open_ends = [bead.text for t in threads for bead in t.beads if bead.kind == "question"][-1:]
            out += [f"Still open: {text}" for text in open_ends]
            return out[:most]

    # -- keeping ------------------------------------------------------------------------------------------------
    def snapshot(self) -> dict:
        """Plain data for drawing."""
        with self._lock:
            return {"version": self.version, "focus": self.focus, "crossings": list(self.crossings),
                    "threads": [Thread(t.id, t.name, t.app, list(t.beads), dict(t.names), dict(t.facts), t.looked, t.last, list(t.maybe)) for t in self.threads.values()]}

    def clear(self) -> None:
        with self._lock:
            self.threads.clear()
            self.crossings.clear()
            self.focus = None
            self.version += 1
            self._saved = self.version
            if self.path:
                self.path.unlink(missing_ok=True)

    def save(self) -> None:
        with self._lock:
            if not self.path or self._saved == self.version:
                return
            whole = {"v": 1, "number": self._number, "threads": [asdict(t) for t in self.threads.values()], "crossings": [asdict(c) for c in self.crossings]}
            self._saved = self.version
        self.path.parent.mkdir(parents=True, exist_ok=True)
        draft = self.path.with_suffix(".new")
        handle = os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(whole, out, ensure_ascii=False)
        os.replace(draft, self.path)

    def _load(self) -> None:
        try:
            whole = json.loads(self.path.read_text(encoding="utf-8"))
            if whole.get("v") != 1:
                return
            for raw in whole["threads"]:
                raw["beads"] = [Bead(**bead) for bead in raw["beads"]]
                raw["facts"] = {key: Fact(**fact) for key, fact in raw["facts"].items()}
                thread = Thread(**raw)
                self.threads[thread.id] = thread
            self.crossings = [Crossing(**raw) for raw in whole["crossings"]]
            self._number = int(whole["number"])
        except (OSError, ValueError, KeyError, TypeError):
            self.threads, self.crossings = {}, []


def _list(items: Iterable[str]) -> str:
    items = list(items)
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}" if items else ""


def topic(text: str) -> str:
    """A short name for a thread started from something said."""
    who = names(f". {text}")
    return who[0] if who else re.sub(r"\s+", " ", text).strip()[:40]
