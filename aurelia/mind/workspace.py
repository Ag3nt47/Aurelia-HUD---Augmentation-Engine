"""What to have open for a task: the person's own sets, and what they read about it lately.

A workspace is a name, the words that call for it, and what to open. The person makes one by saying
"save this as my coding workspace"; it is a plain file they can edit. Nothing here opens anything:
it only says what could be, and the person is shown every item before one is.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

from .agenda import Event
from .braid import Braid
from .understanding import URL

KINDS = {
    "coding": r"\b(?:cod(?:e|ing)|programming|debug\w*|bugs?|repo(?:sitory)?|deploy\w*|refactor\w*|feature|pull request|commit|sprint|leetcode|software)\b",
    "homework": r"\b(?:homework|assignment|essay|coursework|exam|study\w*|revision|lecture|class|quiz|test|maths?|physics|chemistry|biology|history|lab report)\b",
    "meeting": r"\b(?:meeting|call|standup|sync|interview|review|1:1|one on one|webinar|demo|kick-?off)\b",
    "travel": r"\b(?:flight|train|trip|travel|hotel|airport|offsite|visit|holiday)\b",
    "writing": r"\b(?:writ(?:e|ing)|report|article|draft|blog|proposal|presentation|slides)\b",
}
_TITLE_PATH = re.compile(r"^[*●•]?\s*(?P<name>[^()/\\]{1,120}?\.\w{1,6}) \((?P<folder>(?:~|/|[A-Za-z]:\\)[^)]*)\)")
_WHOLE_PATH = re.compile(r"(?<![\w:/.])(?:[A-Za-z]:\\|/|~/)[^\s*?\"<>|:]{2,200}\.\w{1,6}\b")
_STOP = {"with", "from", "that", "this", "your", "about", "meeting", "call", "review", "homework", "assignment", "due", "prepare", "session", "work", "today", "tomorrow", "next"}


def kind_of(words: str) -> str:
    return next((kind for kind, pattern in KINDS.items() if re.search(pattern, words, re.IGNORECASE)), "")


def path_in(title: str) -> str:
    """The file a window has open, where its title says so."""
    found = _TITLE_PATH.match(title)
    if not found:
        return ""
    slash = "\\" if "\\" in found["folder"] else "/"
    return f"{found['folder'].rstrip(slash)}{slash}{found['name']}"


@dataclass(frozen=True)
class Item:
    """One thing to open. ``why`` says where it came from, so that a link out of a mail can be told
    from one of the person's own."""

    what: str
    why: str

    @property
    def name(self) -> str:
        if re.match(r"https?://", self.what, re.IGNORECASE):
            return re.sub(r"^https?://(?:www\.)?", "", self.what).rstrip("/")[:90]  # the site comes first and is never cut off
        return os.path.basename(self.what.rstrip("/\\")) or self.what


@dataclass
class Plan:
    title: str
    kind: str = ""
    workspace: str = ""
    items: list[Item] = field(default_factory=list)
    related: list[str] = field(default_factory=list)      # threads of the storyboard
    event: Optional[Event] = None


class Shelf:
    """Links and files that came by, by the document or page they were in."""

    def __init__(self) -> None:
        self._kept: dict[str, dict[str, None]] = {}

    def put(self, subject: str, text: str, title: str = "") -> None:
        kept = self._kept.setdefault(subject, {})
        for what in [path_in(title), *(found.group().rstrip(".,;:") for found in URL.finditer(text)), *(found.group() for found in _WHOLE_PATH.finditer(text))]:
            if what and len(what) < 500:
                kept[what] = None
        while len(kept) > 12:
            del kept[next(iter(kept))]
        while len(self._kept) > 40:
            del self._kept[next(iter(self._kept))]

    def get(self, subject: str) -> list[str]:
        return list(self._kept.get(subject, ()))


class Workspaces:
    def __init__(self, folder: Optional[Path] = None) -> None:
        self.path = folder / "workspaces.json" if folder else None
        self.sets: dict[str, list[str]] = {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8")) if self.path else {}
            self.sets = {str(name): [str(what) for what in items][:20] for name, items in raw.items()}
        except (OSError, ValueError, AttributeError, TypeError):
            pass

    def save(self, name: str, items: Iterable[str]) -> list[str]:
        kept = list(dict.fromkeys(item for item in items if item))[:20]
        if kept:
            self.sets[name.lower()] = kept
            if self.path:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(self.sets, ensure_ascii=False, indent=2), encoding="utf-8")
        return kept

    def find(self, words: str) -> str:
        """The set these words call for: by its own name, else by the kind of task."""
        low = words.lower()
        named = next((name for name in self.sets if re.search(rf"\b{re.escape(name)}\b", low)), "")
        return named or next((name for name in self.sets if name == kind_of(words)), "")

    def plan(self, words: str, braid: Braid, shelf: Shelf, event: Optional[Event] = None) -> Plan:
        """What to have ready for this."""
        plan = Plan(event.title if event else words[:1].upper() + words[1:], kind_of(words), self.find(words), event=event)
        plan.items = [Item(what, f"your {plan.workspace} workspace") for what in self.sets.get(plan.workspace, ())]
        if event and event.link:
            plan.items.append(Item(event.link, "the calendar"))
        wanted = {word.lower() for word in re.findall(r"\w{4,}", words)} - _STOP
        ranked = []
        with braid._lock:
            for thread in braid.threads.values():
                text = " ".join([thread.name, *thread.names, *(bead.text for bead in thread.beads[-12:])]).lower()
                hits = sum(1 for word in wanted if re.search(rf"\b{re.escape(word)}", text))
                if hits:
                    ranked.append((hits, thread.last, thread.name))
        for _, _, name in sorted(ranked, reverse=True)[:4]:
            plan.related.append(name)
            plan.items += [Item(what, name) for what in shelf.get(name)[-3:]]
        # The start of a longer link that is there too is that link, cut short on the screen.
        plan.items = [item for item in plan.items if not any(other.what != item.what and other.what.startswith(item.what.rstrip("/") + "/") for other in plan.items)]
        plan.items = list({item.what: item for item in reversed(plan.items)}.values())[::-1][:10]
        return plan


def what_is_open(windows: Iterable[dict], own_pid: int) -> list[str]:
    """What would bring these windows back: the file each has open, else its program."""
    out = []
    for window in windows:
        if window.get("private") or window.get("pid") in (0, own_pid):
            continue
        what = path_in(window.get("title", ""))
        if not what:
            try:
                import psutil
                what = psutil.Process(window["pid"]).exe()
            except Exception:
                what = window.get("app", "")
        out.append(what)
    return out
