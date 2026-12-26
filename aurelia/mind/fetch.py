"""Gets the files Aurelia needs from the internet: models once, facts as they are wanted.

A model comes from a fixed version, is checked against a fixed digest, and is only put in its place
once it is whole. Nothing about the person goes along with any request.
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Optional

AGENT = {"User-Agent": "Aurelia-HUD/0.3 (desktop assistant)"}
KEEP_FREE = 2_000_000_000
log = logging.getLogger("aurelia.mind")
_turn = threading.Lock()
_last: dict[str, float] = {}
_shut: dict[str, float] = {}


def here(folder: Path, files: dict[str, tuple[str, int, str]]) -> bool:
    return all((folder / name).is_file() and (folder / name).stat().st_size == size for name, (_, size, _) in files.items())


def fetch(folder: Path, files: dict[str, tuple[str, int, str]], source: str, told: Callable[[int], None] = lambda percent: None) -> None:
    """``files``: name -> (path at the source, size, SHA-256). Gets what is missing."""
    folder.mkdir(parents=True, exist_ok=True)
    whole, had, last = sum(size for _, size, _ in files.values()), 0, -1
    missing = sum(size for name, (_, size, _) in files.items() if not here(folder, {name: ("", size, "")}))
    if missing and shutil.disk_usage(folder).free < missing + KEEP_FREE:
        raise OSError(f"There is too little room in {folder}")
    for name, (path, size, digest) in files.items():
        target = folder / name
        if target.is_file() and target.stat().st_size == size:
            had += size
            continue
        part, seen, got = target.with_suffix(".part"), hashlib.sha256(), 0
        try:
            with urllib.request.urlopen(urllib.request.Request(source + path, headers={"User-Agent": "Aurelia"}), timeout=30) as reply, open(part, "wb") as out:
                while block := reply.read(1 << 18):
                    got += len(block)
                    if got > size:
                        break
                    seen.update(block)
                    out.write(block)
                    if (percent := 100 * (had + got) // whole) != last:
                        last = percent
                        told(percent)
            if got != size or seen.hexdigest() != digest:
                raise ValueError(f"{name} is not the file that was expected")
            part.replace(target)
        finally:
            part.unlink(missing_ok=True)
        had += size


def get(url: str, params: Optional[dict[str, Any]] = None, *, most: int = 3_000_000, timeout: float = 12.0, pause: float = 0.0) -> bytes:
    """One small answer from the web. ``pause``: at least so long between two requests to the same host."""
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    if not url.startswith("https://"):
        raise ValueError("only https")
    host = urllib.parse.urlsplit(url).hostname or ""
    if (left := _shut.get(host, 0.0) - time.monotonic()) > 0:
        raise OSError(f"{host} asked for {left:.0f} s of quiet")
    if pause:
        with _turn:
            wait = _last.get(host, 0.0) + pause - time.monotonic()
            _last[host] = time.monotonic() + max(0.0, wait)
        if wait > 0:
            time.sleep(wait)
    for left in (1, 0):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=timeout) as reply:
                body = reply.read(most + 1)
            break
        except urllib.error.HTTPError as error:
            wait = str(error.headers.get("Retry-After") or "2")
            quiet = min(int(wait), 600) if wait.isdigit() else 30
            if error.code not in (429, 503) or not left or quiet > 4:
                if error.code in (429, 503):
                    _shut[host] = time.monotonic() + quiet          # asking again meanwhile would only make it longer
                log.info("%s answered %s", host, error.code)
                raise
            time.sleep(quiet + 0.5)         # asked too often: once more, when it says so
    if len(body) > most:
        raise ValueError("the answer is too large")
    return body


def get_json(url: str, params: Optional[dict[str, Any]] = None, **more: Any) -> Any:
    return json.loads(get(url, params, **more).decode("utf-8", "replace"))
