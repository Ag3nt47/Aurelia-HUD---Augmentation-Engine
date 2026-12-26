"""A helper process Aurelia talks to over a private pipe.

Reading other apps and driving the computer both go through system libraries that can stall or
crash with the app at the other end. Each does so in a process of its own: the HUD keeps moving,
and a helper that dies is started again. A helper also never holds a key: anything in the
environment that looks like a secret is left out of it.
"""

from __future__ import annotations

import logging
import os
import pickle
import re
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Optional

log = logging.getLogger("aurelia.child")
_SECRET = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|COOKIE|AUTH(?!ORITY)", re.IGNORECASE)
RESTARTS, WITHIN = 4, 60.0


def safe_environment() -> dict[str, str]:
    return {name: value for name, value in os.environ.items() if not _SECRET.search(name)}


class Child:
    """``on_message`` is called on a reader thread with each object the helper sends."""

    def __init__(self, module: str, args: tuple[str, ...], on_message: Callable[[Any], None], on_restart: Callable[[], None] = lambda: None,
                 on_lost: Callable[[], None] = lambda: None) -> None:
        self.module, self.args, self._on_message, self._on_restart, self._on_lost = module, args, on_message, on_restart, on_lost
        self._process: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self._closing = False
        self._starts: list[float] = []

    @property
    def alive(self) -> bool:
        return self._process is not None and self._process.poll() is None

    @property
    def pid(self) -> int:
        return self._process.pid if self._process else 0

    def start(self) -> None:
        self._starts.append(time.monotonic())
        self._process = subprocess.Popen([sys.executable, "-m", self.module, *self.args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         env=safe_environment(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        threading.Thread(target=self._read, args=(self._process,), name=f"read {self.module}", daemon=True).start()

    def send(self, message: Any) -> bool:
        with self._lock:
            process = self._process
            if process is None or process.poll() is not None:
                return False
            try:
                pickle.dump(message, process.stdin, pickle.HIGHEST_PROTOCOL)
                process.stdin.flush()
                return True
            except (OSError, ValueError):
                return False

    def _read(self, process: subprocess.Popen) -> None:
        while True:
            try:
                message = pickle.load(process.stdout)
            except (EOFError, OSError, ValueError, pickle.UnpicklingError):
                break
            try:
                self._on_message(message)
            except Exception:
                log.exception("A message from %s was not handled", self.module)
        code = process.wait()
        if self._closing:
            return
        self._starts = [at for at in self._starts if time.monotonic() - at < WITHIN]
        if len(self._starts) > RESTARTS:
            log.error("%s keeps stopping (code %s). It stays off until Aurelia is started again.", self.module, code)
            self._on_lost()
            return
        log.warning("%s stopped (code %s) and is started again.", self.module, code)
        self.start()
        self._on_restart()

    def close(self, at_once: bool = False) -> None:
        self._closing = True
        process = self._process
        if process is None:
            return
        if at_once:
            end_tree(process)
            return
        try:
            process.stdin.close()  # the helper ends when its pipe does
            process.wait(timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            end_tree(process)


def end_tree(process: subprocess.Popen) -> None:
    """Ends a helper and all it started. Windows leaves the children of a killed process running."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, creationflags=0x08000000, timeout=10)
    if process.poll() is None:
        process.kill()


class Pipe:
    """The helper's end. Made before anything else runs, so that nothing a library prints can get
    into the stream of messages."""

    def __init__(self) -> None:
        self._in = os.fdopen(os.dup(0), "rb")
        self._out = os.fdopen(os.dup(1), "wb")
        os.dup2(2, 1)
        sys.stdout = sys.stderr
        self._lock = threading.Lock()

    def send(self, message: Any) -> None:
        with self._lock:
            try:
                pickle.dump(message, self._out, pickle.HIGHEST_PROTOCOL)
                self._out.flush()
            except OSError:
                os._exit(0)  # the HUD is gone

    def receive(self) -> Any:
        """The next message, or None when the HUD has gone."""
        try:
            return pickle.load(self._in)
        except (EOFError, OSError):
            return None
