"""What Aurelia has learned about things, and what she knows she lacks.

A note is made for each thing she looked into. One that was only passed by is dropped after some days; one that
came up again, belongs to something on the schedule or the storyboard, or that the person asked to keep, stays.

A need is something she could not do or did not know. Some she can meet herself, by looking it up or by getting a
list of names. What needs new code is written down as a request, for the person to agree to.
"""

from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable, Optional

from ..spatial.paths import store_dir

PASSING_DAYS = 7.0


@dataclass
class Note:
    name: str
    sort: str = ""
    text: str = ""
    seen: int = 0
    first: float = 0.0
    last: float = 0.0
    where: list[str] = field(default_factory=list)      # the documents and pages it was met in
    keep: str = ""                                      # why it stays: asked, project
    told: list[str] = field(default_factory=list)       # what an adviser or the person said about it


@dataclass
class Need:
    what: str
    why: str
    kind: str = "know"                                  # know, names, build
    state: str = "open"                                 # open, met, approved, refused
    at: float = 0.0
    times: int = 1


class Knowledge:
    def __init__(self, folder: Optional[Path] = None) -> None:
        self._folder, self._lock = folder, threading.RLock()
        self.notes: dict[str, Note] = {}
        self.needs: list[Need] = []
        try:
            held = json.loads(self.path.read_text(encoding="utf-8"))
            self.notes = {key: Note(**note) for key, note in held.get("notes", {}).items()}
            self.needs = [Need(**need) for need in held.get("needs", [])]
        except (OSError, ValueError, TypeError):
            pass

    @property
    def path(self) -> Path:
        return (self._folder or store_dir() / "knowledge") / "notes.json"

    def save(self) -> None:
        with self._lock:
            text = json.dumps({"notes": {k: asdict(n) for k, n in self.notes.items()}, "needs": [asdict(n) for n in self.needs]}, ensure_ascii=False)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            part = self.path.with_suffix(".part")
            part.write_text(text, encoding="utf-8")
            part.replace(self.path)
        except OSError:
            pass

    # -- notes
    def get(self, name: str) -> Optional[Note]:
        return self.notes.get(name.casefold())

    def met(self, name: str, sort: str = "", text: str = "", where: str = "") -> Note:
        with self._lock:
            note = self.notes.setdefault(name.casefold(), Note(name[:80], first=time.time()))
            note.seen, note.last = note.seen + 1, time.time()
            note.sort, note.text = sort or note.sort, text[:600] or note.text
            if where and where not in note.where:
                note.where = [*note.where, where[:120]][-6:]
        self.save()
        return note

    def told(self, name: str, what: str, by: str) -> None:
        with self._lock:
            note = self.notes.setdefault(name.casefold(), Note(name[:80], first=time.time(), last=time.time()))
            note.told = [*note.told, f"{by}: {what[:800]}"][-5:]
            note.keep = note.keep or "asked"
        self.save()

    def about(self, words: str, most: int = 3) -> list[Note]:
        """The notes these words name."""
        low = f" {re.sub(r'[^a-z0-9]+', ' ', words.lower())} "
        hits = [n for n in self.notes.values() if f" {re.sub(r'[^a-z0-9]+', ' ', n.name.lower()).strip()} " in low]
        return sorted(hits, key=lambda n: -n.last)[:most]

    def tidy(self, projects: Iterable[str] = (), now: Optional[float] = None) -> list[str]:
        """Drops what was only passed by. ``projects`` are words that matter now: subjects, tasks and their names."""
        now, matter = now or time.time(), {p.casefold() for p in projects if len(p) > 2}
        gone = []
        with self._lock:
            for key, note in list(self.notes.items()):
                if any(key in p or p in key or any(p in w.casefold() for w in note.where) for p in matter):
                    note.keep = note.keep or "project"
                if not note.keep and note.seen < 3 and now - note.last > PASSING_DAYS * 86400:
                    del self.notes[key]
                    gone.append(note.name)
        if gone:
            self.save()
        found = self.path.parent / "found"
        if found.is_dir():
            kept = {re.sub(r"[^a-z0-9]+", "-", n.name.lower()).strip("-")[:30] for n in self.notes.values()}
            for file in found.glob("*.json"):
                try:
                    if now - file.stat().st_mtime > PASSING_DAYS * 86400 and not any(k and k in file.name for k in kept):
                        file.unlink()
                except OSError:
                    continue
        return gone

    # -- needs
    def need(self, what: str, why: str, kind: str = "know") -> tuple[Need, bool]:
        """Something is missing. True when it is new."""
        with self._lock:
            known = next((n for n in self.needs if n.what.casefold() == what.casefold() and n.kind == kind), None)
            if known:
                known.times += 1
                known.at = time.time()
                fresh = False
            else:
                known, fresh = Need(what[:200], why[:400], kind, at=time.time()), True
                self.needs = [*self.needs, known][-200:]
        self.save()
        return known, fresh

    def settle(self, what: str, state: str = "met") -> None:
        with self._lock:
            for need in self.needs:
                if need.what.casefold() == what.casefold():
                    need.state = state
        self.save()

    def open(self, kind: str = "") -> list[Need]:
        return sorted((n for n in self.needs if n.state == "open" and kind in ("", n.kind)), key=lambda n: (-n.times, -n.at))
