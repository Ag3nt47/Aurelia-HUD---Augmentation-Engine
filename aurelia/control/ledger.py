"""Every action, written down before it is taken.

If Aurelia or the computer stops in the middle, the ledger shows an action with no result. It may
or may not have happened, so it is never repeated: the screen is looked at again, or a person is
asked. Secrets are taken out before anything is written.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Optional

from ..sense.privacy import redact

KEEP_BYTES = 4_000_000


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        return redact(value)[:2000]
    if isinstance(value, dict):
        return {str(key): _clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(item) for item in value]
    return value


class Ledger:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        entries = self.entries()
        self._number = max((entry["n"] for entry in entries), default=0)
        ended = {entry["n"] for entry in entries if entry["is"] == "end"}
        #: Actions begun earlier whose result was never written.
        self.unfinished = [entry for entry in entries if entry["is"] == "begin" and entry["n"] not in ended]
        for entry in self.unfinished:
            self.end(entry["n"], "unknown", "Aurelia stopped before the result was known.")
        if path.exists() and path.stat().st_size > KEEP_BYTES:
            path.replace(path.with_suffix(".old.jsonl"))

    def entries(self) -> list[dict]:
        out = []
        try:
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    entry = json.loads(line)
                    if isinstance(entry, dict) and isinstance(entry.get("n"), int) and entry.get("is") in ("begin", "end"):
                        out.append(entry)
                except ValueError:
                    continue  # the line being written when the power went
        except OSError:
            pass
        return out

    def _write(self, entry: dict) -> None:
        # One line, forced to the disk: the point of it is to be there after a crash.
        handle = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(handle, (json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8"))
            os.fsync(handle)
        finally:
            os.close(handle)

    def begin(self, kind: str, args: dict, *, risk: str, window: str = "", target: str = "", approved: Optional[str] = None) -> int:
        with self._lock:
            self._number += 1
            self._write(_clean({"is": "begin", "n": self._number, "at": round(time.time(), 3), "kind": kind, "args": args, "risk": risk,
                                "window": window, "target": target, "approved": approved or "by its own rules"}))
            return self._number

    def end(self, number: int, result: str, note: str = "") -> None:
        """``result`` is done, refused, failed or unknown."""
        with self._lock:
            self._write(_clean({"is": "end", "n": number, "at": round(time.time(), 3), "result": result, "note": note}))
