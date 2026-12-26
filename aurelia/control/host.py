"""Runs one of NOCA's controllers in a process of its own, with nothing listening on any port.

NOCA's controllers are web services. Aurelia needs no network to reach them: the helper process
loads the service and hands it requests directly, over the pipe it shares with the HUD. The rules
inside NOCA are kept whole, such as refusing an action whose picture of the screen is out of date.
The helper has no keys in its environment, and nothing but the HUD can reach it.
"""

from __future__ import annotations

import itertools
import logging
import os
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from ..child import Child, Pipe

log = logging.getLogger("aurelia.control")
VENDOR = Path(__file__).resolve().parents[1] / "_vendor" / "noca"
CONTROLLERS = ("computer", "terminal", "browser")


@dataclass(frozen=True)
class Reply:
    """``status`` 0 means no answer came. ``sent`` then tells whether the request may have been
    carried out: a click that may have happened is never sent again."""

    status: int
    body: Any = None
    sent: bool = True

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300 and not (isinstance(self.body, dict) and self.body.get("ok") is False)

    @property
    def data(self) -> dict:
        return (self.body or {}).get("data") or {} if isinstance(self.body, dict) else {}

    @property
    def error(self) -> str:
        if self.status == 0:
            return "no answer"
        body = self.body if isinstance(self.body, dict) else {}
        error = body.get("error") or body.get("detail") or ""
        return str(error.get("code") or error.get("message") or error) if isinstance(error, dict) else str(error)

    @property
    def message(self) -> str:
        body = self.body if isinstance(self.body, dict) else {}
        error = body.get("error")
        return str(error.get("message") or "") if isinstance(error, dict) else str(error or body.get("detail") or "")


class Host:
    """Starts with its first request, so a tool that is not used costs nothing."""

    def __init__(self, controller: str) -> None:
        if controller not in CONTROLLERS:
            raise ValueError(f"A controller is one of {', '.join(CONTROLLERS)}.")
        self.controller = controller
        self._child = Child("aurelia.control.host", (controller, str(os.getpid())), self._message, self._release, self._release)
        self._numbers = itertools.count(1)
        self._waiting: dict[int, tuple[threading.Event, list]] = {}
        self._ready = threading.Event()
        self._start = threading.Lock()
        self.problem: Optional[str] = None

    @property
    def pid(self) -> int:
        return self._child.pid

    def _ensure(self, timeout: float) -> bool:
        with self._start:
            if not self._child.pid:
                self._child.start()
        return self._ready.wait(timeout) and self.problem is None

    def call(self, method: str, path: str, *, params: Optional[dict] = None, json: Any = None, timeout: float = 40.0) -> Reply:
        """Waits for the answer, so call it off the drawing thread."""
        if not self._ensure(max(timeout, 30)):
            return Reply(0, {"error": self.problem or f"The {self.controller} controller did not start."}, sent=False)
        number, event, answer = next(self._numbers), threading.Event(), []
        self._waiting[number] = (event, answer)
        try:
            if not self._child.send((number, method, path, params, json, timeout)):
                return Reply(0, sent=False)
            event.wait(timeout + 5)
            return answer[0] if answer else Reply(0)
        finally:
            self._waiting.pop(number, None)

    def _message(self, message: tuple) -> None:
        number, status, body = message
        if number == 0:
            self.problem = body
            self._ready.set()
            return
        event, answer = self._waiting.get(number, (None, None))
        if event is not None:
            answer.append(Reply(status, body))
            event.set()

    def _release(self) -> None:
        """The helper is gone: whoever waits hears that no answer came."""
        self._ready.clear() if self._child.alive else self._ready.set()
        for event, _ in list(self._waiting.values()):
            event.set()

    def close(self, at_once: bool = False) -> None:
        """``at_once`` also ends whatever it started, without waiting for it."""
        if self._child.pid:
            self._child.close(at_once)
        self._ready.set()
        for event, _ in list(self._waiting.values()):
            event.set()             # no answer will come any more


def _load(controller: str):
    sys.path.insert(0, str(VENDOR))
    if controller == "computer":
        from computer_controller.main import app
        return app
    # These two keep their modules at the top level, under names they share. One process holds one.
    sys.path.insert(0, str(VENDOR / f"{controller}_controller"))
    import importlib
    return importlib.import_module("main").app


async def _serve(pipe: Pipe, controller: str, token: str) -> None:
    import asyncio

    import httpx

    app = _load(controller)
    loop = asyncio.get_running_loop()
    inbox: asyncio.Queue = asyncio.Queue()

    def read() -> None:
        while True:
            message = pipe.receive()
            loop.call_soon_threadsafe(inbox.put_nowait, message)
            if message is None:
                return

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://aurelia", headers={"Authorization": f"Bearer {token}"}) as client:

            async def answer(number: int, method: str, path: str, params, json, timeout: float) -> None:
                try:
                    reply = await client.request(method, path, params=params, json=json, timeout=timeout)
                    body = reply.json() if "json" in reply.headers.get("content-type", "") else reply.content
                    pipe.send((number, reply.status_code, body))
                except Exception as error:
                    pipe.send((number, 599, {"ok": False, "error": {"code": "helper_failed", "message": str(error)[:300]}}))

            threading.Thread(target=read, daemon=True).start()
            pipe.send((0, 200, None))
            tasks = set()
            while (message := await inbox.get()) is not None:
                task = asyncio.create_task(answer(*message))
                tasks.add(task)
                task.add_done_callback(tasks.discard)


def main(argv: list[str]) -> None:
    import asyncio
    import secrets
    import tempfile

    pipe = Pipe()
    logging.basicConfig(level=logging.WARNING, format=f"aurelia-{argv[0]}: %(message)s")
    # NOCA asks every caller for a token. Only this process ever has this one.
    token = secrets.token_urlsafe(32)
    with tempfile.TemporaryDirectory(prefix="aurelia-") as folder:
        file = Path(folder) / "token"
        file.touch(mode=0o600)
        file.write_text(token, encoding="utf-8")
        os.environ["NOCA_SERVICE_AUTH_TOKEN_FILE"] = str(file)
        os.environ["NOCA_SERVICE_AUTH_PUBLIC_DOCS"] = "false"
        try:
            asyncio.run(_serve(pipe, argv[0], token))
        except ImportError as error:
            pipe.send((0, 500, f"The {argv[0]} controller needs a package that is not installed: {error.name or error}."))
        except Exception as error:
            logging.exception("The controller stopped")
            pipe.send((0, 500, f"The {argv[0]} controller could not start: {error}"))
    os._exit(0)


if __name__ == "__main__":
    main(sys.argv[1:])
