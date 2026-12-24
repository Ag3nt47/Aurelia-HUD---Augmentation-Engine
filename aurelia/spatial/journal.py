"""The story so far: which storylines were opened and how each one ended.

One line per storyline in a file only this user can read. It holds the title and the summary a
provider gave, never a window's contents. A briefing uses it to say what a new storyline follows
on from, and the dock uses it to show today's resolved storylines again after a restart.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

from . import paths

KEEP = 200
FILE = "storylines.jsonl"


@dataclass
class Entry:
    storyline_id: str
    title: str
    provider: str
    opened_at: float
    resolved_at: Optional[float] = None
    summary: str = ""
    resolved_by: str = ""


class Journal:
    def __init__(self, path: Optional[Path] = None, *, enabled: bool = True) -> None:
        self._path = path or paths.data_dir() / FILE
        self._enabled = enabled
        self._entries: list[Entry] = []
        if enabled:
            self._load()

    def _load(self) -> None:
        try:
            rows = self._path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return
        for row in rows[-KEEP:]:
            try:
                raw = json.loads(row)
                self._entries.append(Entry(**{key: raw[key] for key in Entry.__dataclass_fields__ if key in raw}))
            except (ValueError, TypeError):
                continue  # a damaged line loses that line only

    def _save(self) -> None:
        if not self._enabled:
            return
        self._entries = self._entries[-KEEP:]
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            staged = self._path.with_name(f".{self._path.name}.{os.getpid()}")
            handle = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                os.write(handle, "".join(json.dumps(asdict(entry), ensure_ascii=False) + "\n" for entry in self._entries).encode("utf-8"))
            finally:
                os.close(handle)
            os.replace(staged, self._path)
        except OSError:
            pass  # the HUD works without its history

    def _open_entry(self, storyline_id: str) -> Optional[Entry]:
        return next((entry for entry in reversed(self._entries) if entry.storyline_id == storyline_id and entry.resolved_at is None), None)

    def earlier(self, storyline_id: str, title: str = "") -> Optional[Entry]:
        """The last resolved storyline this one continues: the same id, or failing that the same title."""
        resolved = [entry for entry in reversed(self._entries) if entry.resolved_at is not None]
        return (next((entry for entry in resolved if entry.storyline_id == storyline_id), None)
                or (next((entry for entry in resolved if title and entry.title == title), None)))

    def opened(self, storyline_id: str, title: str, provider: str, now: Optional[float] = None) -> None:
        entry = self._open_entry(storyline_id)
        if entry:
            entry.title = title or entry.title
        else:
            self._entries.append(Entry(storyline_id, title, provider, now if now is not None else time.time()))
        self._save()

    def resolved(self, storyline_id: str, summary: str, resolved_by: str, now: Optional[float] = None) -> None:
        entry = self._open_entry(storyline_id)
        if not entry:
            return
        entry.resolved_at = now if now is not None else time.time()
        entry.summary, entry.resolved_by = summary, resolved_by
        self._save()

    def since(self, moment: float) -> list[Entry]:
        return [entry for entry in self._entries if (entry.resolved_at or entry.opened_at) >= moment]

    def clear(self) -> None:
        self._entries = []
        try:
            self._path.unlink()
        except OSError:
            pass
