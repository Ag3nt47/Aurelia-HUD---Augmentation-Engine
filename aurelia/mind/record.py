"""The flight record: what Aurelia saw, named, looked up, said and did, so that it can be checked later.

One line of JSON for each step, in a folder for each day, on this computer only. A small picture is kept with
each thing she named from its looks, because that is what a check needs. What is private is never written,
passwords and card numbers are painted over, and the oldest days go first when the record grows too large.

``python -m aurelia.review`` reads it back: it finds what looks wrong and can ask a stronger AI.
"""

from __future__ import annotations

import json
import queue
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Iterator, Optional

from ..sense.privacy import redact
from ..spatial.paths import store_dir

MOST_BYTES = 400_000_000
KEEP_DAYS = 30


def folder() -> Path:
    return store_dir() / "record"


class Record:
    """Safe from any thread, and never in the way: a thread of its own writes. ``on`` turns it off."""

    def __init__(self, where: Optional[Path] = None, on: bool = True) -> None:
        self._where, self.on = where, on
        self._line: "queue.Queue[Optional[tuple[dict, Optional[bytes]]]]" = queue.Queue(maxsize=2000)
        self._thread: Optional[threading.Thread] = None
        self._lock, self._number = threading.Lock(), 0
        self.lost = 0

    @property
    def folder(self) -> Path:
        return self._where or folder()

    def add(self, kind: str, *, picture: Optional[bytes] = None, **more: Any) -> str:
        """Notes one step. Returns its id, for what comes of it (``of=``)."""
        with self._lock:
            self._number += 1
            step = f"{int(time.time() * 1000):x}-{self._number}"
            if not self.on:
                return step
            if self._thread is None:
                self._thread = threading.Thread(target=self._write, name="aurelia-record", daemon=True)
                self._thread.start()
        clean = {key: _clean(value) for key, value in more.items() if value not in (None, "", (), [], {})}
        try:
            self._line.put_nowait(({**clean, "id": step, "at": round(time.time(), 2), "kind": kind}, picture))
        except queue.Full:
            self.lost += 1
        return step

    def _write(self) -> None:
        self.tidy()
        while (item := self._line.get()) is not None:
            line, picture = item
            try:
                day = self.folder / time.strftime("%Y-%m-%d", time.localtime(line["at"]))
                day.mkdir(parents=True, exist_ok=True)
                if picture:
                    (day / f"{line['id']}.jpg").write_bytes(picture)
                    line["picture"] = f"{line['id']}.jpg"
                with open(day / "record.jsonl", "a", encoding="utf-8") as out:
                    out.write(json.dumps(line, ensure_ascii=False) + "\n")
            except (OSError, TypeError, ValueError):    # one line that cannot be written does not end the record
                self.lost += 1
            finally:
                self._line.task_done()

    def close(self) -> None:
        with self._lock:                    # another thread may be starting it this very moment
            writer, self._thread = self._thread, None
        if writer:
            self._line.put(None)
            writer.join(3)

    def tidy(self) -> None:
        """Old days go, and the oldest first when there is too much."""
        try:
            days = sorted(d for d in self.folder.iterdir() if d.is_dir() and len(d.name) == 10)
        except OSError:
            return
        sizes = {day: sum(f.stat().st_size for f in day.iterdir() if f.is_file()) for day in days}
        oldest = time.strftime("%Y-%m-%d", time.localtime(time.time() - KEEP_DAYS * 86400))
        for day in days[:-1]:
            if day.name < oldest or sum(sizes.values()) > MOST_BYTES:
                shutil.rmtree(day, ignore_errors=True)
                sizes.pop(day)


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        return redact(value)[:2000]
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in list(value)[:60]]
    return value if isinstance(value, (int, float, bool)) or value is None else str(value)[:200]


def read(where: Optional[Path] = None, days: int = 1) -> Iterator[dict[str, Any]]:
    """The steps of the last days, oldest first, each with its ``day`` folder."""
    top = where or folder()
    try:
        found = sorted(d for d in top.iterdir() if (d / "record.jsonl").is_file())[-days:]
    except OSError:
        return
    for day in found:
        with open(day / "record.jsonl", encoding="utf-8", errors="replace") as lines:
            for line in lines:
                try:
                    step = json.loads(line)
                except ValueError:
                    continue            # cut off when the computer went down
                yield {**step, "day": str(day)}
