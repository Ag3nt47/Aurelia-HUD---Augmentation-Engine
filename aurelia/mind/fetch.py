"""Gets the files Aurelia needs from the internet: models once, facts as they are wanted.

A model comes from a fixed version, is checked against a fixed digest, and is only put in its place
once it is whole. Nothing about the person goes along with any request.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from pathlib import Path
from typing import Any, Callable, Optional

AGENT = {"User-Agent": "Aurelia-HUD/0.5 (desktop assistant)"}
#: Wikipedia and its sister sites ask programs to say where whoever runs them can be found. Only they are told.
CONTACT = {"User-Agent": "Aurelia-HUD/0.7 (https://github.com/Ag3nt47/Aurelia-HUD---Augmentation-Engine; desktop assistant)"}
KEEP_FREE = 2_000_000_000
log = logging.getLogger("aurelia.mind")
_turn = threading.Lock()
_last: dict[str, float] = {}
_shut: dict[str, float] = {}
_http: Any = None
#: The person works offline: nothing here asks the internet for anything until they say so.
held = False
_lost: dict[str, Any] = {"hosts": set(), "at": -1e9, "answered": -1e9, "refused": -1e9}       # who could not be reached since the last time somebody answered
AGAIN_S = 10.0
SECOND = ("https://en.wikipedia.org/w/api.php?action=query&format=json", "https://api.open-meteo.com/")      # asked when one place alone does not answer: the first of another host than that one


class Offline(OSError):
    """The internet is not to be used, or is not there."""


class Quiet(OSError):
    """This place was asked too much: not before ``seconds`` are over."""

    def __init__(self, host: str, seconds: float) -> None:
        super().__init__(f"{host} asked for {seconds:.0f} s of quiet")
        self.seconds = max(1.0, seconds)


#: One house, and one count of how often it is asked, whichever of its doors one knocks at.
_HOUSE = re.compile(r"(?:^|\.)(?:wikipedia|wikidata|wikimedia|wiktionary|wikivoyage)\.org$")
BARRED_S = 1800.0
_barred: dict[str, float] = {}          # who does not want to be asked by this program from here, and until when
_asked: dict[str, deque] = {}           # when each was asked in the last minute
_most: dict[str, tuple[int, float]] = {}        # how often in a minute is too often, learnt from a refusal, and when
LEARNT_S = 900.0


def house(host: str) -> str:
    return "wikimedia" if _HOUSE.search(host) else host


def agent(url: str) -> dict[str, str]:
    """How she introduces herself there."""
    return CONTACT if house(urllib.parse.urlsplit(url).hostname or "") == "wikimedia" else AGENT


def _turn_for(name: str) -> None:
    """Asks no more in a minute than it was found to bear: whoever goes on asking is shut out for longer."""
    now = time.monotonic()
    with _turn:
        if (left := _shut.get(name, 0.0) - now) > 0:
            raise Quiet(name, left)
        times = _asked.setdefault(name, deque())
        while times and now - times[0] > 60:
            times.popleft()
        most, learnt = _most.get(name, (0, 0.0))
        if most and now - learnt < LEARNT_S and len(times) >= most:
            raise Quiet(name, 60 - (now - times[0]))
        times.append(now)


def _refused(name: str, quiet: float) -> None:
    now = time.monotonic()
    with _turn:
        _shut[name] = now + quiet
        if quiet >= 20:
            _most[name] = (max(4, len([at for at in _asked.get(name, ()) if now - at <= 60]) - 2), now)


def _bar(name: str) -> None:
    """A place that points at its rules for programs is left alone for a good while, and not asked the next question at once."""
    with _turn:
        _barred[name] = _shut[name] = time.monotonic() + BARRED_S
    log.warning("%s refuses questions from here, and points at its rules for programs: it is left alone for half an hour", name)


def barred(now: float) -> bool:
    return any(until > now for until in list(_barred.values()))


def may_ask() -> None:
    """Asked before anything here leaves the computer."""
    if held:
        raise Offline("she works offline")


def unreached(since: float) -> bool:
    """Whether the internet is out of reach: held off by the person, or somebody was asked since then (``time.monotonic``) and nobody
    answered. One place alone that is silent may be out by itself, so another one is asked first: not for the window's thread."""
    if held:
        return True
    if not max(_lost["at"], _lost["refused"]) >= since > _lost["answered"]:
        return False
    if len(_lost["hosts"]) < 2:
        try:
            get(next(url for url in SECOND if urllib.parse.urlsplit(url).hostname not in _lost["hosts"]), timeout=4.0)
        except urllib.error.HTTPError:          # a refusal is an answer too
            return False
        except (OSError, ValueError):
            pass
    return held or len(_lost["hosts"]) > 1 and since > _lost["answered"]


def cannot(what: str) -> str:
    """The plain sentence for something that needs the internet when it is out of reach."""
    return f"{'I am working offline' if held else 'The internet is out of reach just now'}, so I cannot {what}."


def _heard_of(host: str, there: bool) -> None:
    now = time.monotonic()
    if there:
        _lost.update(hosts=set(), answered=now)
    else:                                   # what was silent long ago says nothing about now
        _lost.update(hosts=(_lost["hosts"] if now - _lost["at"] < 60 else set()) | {host}, at=now)


def _client() -> Any:
    """One client for all of it, so that a second question to a site goes over the connection the first one opened.
    Opening one anew each time costs more than the question itself. None where httpx is not installed."""
    global _http
    if _http is None:
        with _turn:
            if _http is None:
                try:
                    import httpx
                    _http = httpx.Client(headers=AGENT, follow_redirects=True, timeout=12.0, limits=httpx.Limits(max_connections=16, max_keepalive_connections=12, keepalive_expiry=90.0))
                except Exception as error:           # not installed, or it cannot be set up here: the slower way still works
                    log.debug("Connections are not kept open: %s", error)
                    _http = False
    return _http or None


def _ask(url: str, most: int, timeout: float) -> bytes:
    """The answer's body, at most one byte more than ``most``. Raises what urllib would: an HTTPError for a refusal, an OSError when it cannot be reached."""
    client = _client()
    if client is None:
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=agent(url)), timeout=timeout) as reply:
                return reply.read(most + 1)
        except urllib.error.HTTPError as error:
            error.says = error.read(400).decode(errors="replace") if error.fp else ""       # type: ignore[attr-defined]
            raise
    import httpx
    try:
        with client.stream("GET", url, timeout=timeout, headers=agent(url)) as reply:
            if reply.status_code >= 400:
                says = " ".join(b"".join(reply.iter_bytes())[:400].decode(errors="replace").split())
                log.debug("%s refused: %s", urllib.parse.urlsplit(url).netloc, says)
                refusal = urllib.error.HTTPError(url, reply.status_code, reply.reason_phrase, reply.headers, None)       # type: ignore[arg-type]
                refusal.says = says             # type: ignore[attr-defined]
                raise refusal
            body = bytearray()
            for block in reply.iter_bytes(1 << 16):
                body += block
                if len(body) > most:
                    break
            return bytes(body[:most + 1])
    except httpx.HTTPError as error:
        raise OSError(f"{type(error).__name__}: {error}") from error


def here(folder: Path, files: dict[str, tuple[str, int, str]]) -> bool:
    return all((folder / name).is_file() and (folder / name).stat().st_size == size for name, (_, size, _) in files.items())


def fetch(folder: Path, files: dict[str, tuple[str, int, str]], source: str, told: Callable[[int], None] = lambda percent: None) -> None:
    """``files``: name -> (path at the source, size, SHA-256). Gets what is missing."""
    may_ask()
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
                    may_ask()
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
    may_ask()
    host = urllib.parse.urlsplit(url).hostname or ""
    if len(_lost["hosts"]) > 2 and time.monotonic() - _lost["at"] < AGAIN_S:       # three places in a row did not answer: a fourth would only make the person wait
        _lost["refused"] = time.monotonic()
        raise Offline("the line is down")
    name = house(host)
    _turn_for(name)
    if pause:
        with _turn:
            wait = _last.get(host, 0.0) + pause - time.monotonic()
            _last[host] = time.monotonic() + max(0.0, wait)
        if wait > 0:
            time.sleep(wait)
    for left in (1, 0):
        try:
            body = _ask(url, most, timeout)
            _heard_of(host, True)
            break
        except urllib.error.HTTPError as error:
            _heard_of(host, True)
            wait = str(error.headers.get("Retry-After") or "2")
            quiet = min(int(wait), 600) if wait.isdigit() else 30
            if error.code == 403 and "robot policy" in getattr(error, "says", "").lower():
                _bar(name)
                raise Quiet(name, BARRED_S) from error
            if error.code not in (429, 503) or not left or quiet > 4:
                if error.code in (429, 503):
                    _refused(name, quiet)           # asking again meanwhile would only make it longer
                    log.info("%s answered %s", host, error.code)
                    raise Quiet(name, quiet) from error
                log.info("%s answered %s", host, error.code)
                raise
            time.sleep(quiet + 0.5)         # asked too often: once more, when it says so
        except OSError:
            _heard_of(host, False)
            raise
    if len(body) > most:
        raise ValueError("the answer is too large")
    return body


def get_json(url: str, params: Optional[dict[str, Any]] = None, **more: Any) -> Any:
    return json.loads(get(url, params, **more).decode("utf-8", "replace"))
