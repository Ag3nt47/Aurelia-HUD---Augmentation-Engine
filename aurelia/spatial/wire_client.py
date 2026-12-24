"""The HUD's connection to the scene bus, kept off the drawing thread.

The socket lives on its own thread with its own event loop. What arrives is handed to the Qt
thread through signals, which Qt queues across threads, so the scene manager only ever runs
where the windows are. When the HUD is the one hosting the bus (the default), the bus runs on
this same thread and the HUD plugs into it like any other peer.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any, Optional

from PySide6.QtCore import QObject, Signal

from . import paths
from .wire_bus import DEFAULT_PORT, BusRefused, SceneBus, open_peer

log = logging.getLogger("aurelia.spatial")
RETRY_SECONDS = (0.5, 1, 2, 4, 8)


class WireClient(QObject):
    """``message`` carries each scene message; ``online`` says whether the bus is reachable."""

    message = Signal(dict)
    online = Signal(bool)
    refused = Signal(str)

    def __init__(self, *, host_bus: bool = True, port: int = DEFAULT_PORT, client_id: str = "aurelia-hud",
                 parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._host_bus, self._port, self._client_id = host_bus, port, client_id
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._outgoing: Optional[asyncio.Queue] = None
        self._stopping: Optional[asyncio.Event] = None
        self.bus: Optional[SceneBus] = None

    def start(self) -> None:
        if self._thread:
            return
        self._thread = threading.Thread(target=self._run, name="aurelia-scene-bus", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._loop and self._stopping:
            self._loop.call_soon_threadsafe(self._stopping.set)
        if self._thread:
            self._thread.join(timeout=3)
            self._thread = None

    def send(self, message: dict[str, Any]) -> None:
        """Queues one message for the bus. Safe to call from the Qt thread; dropped while offline."""
        if self._loop and self._outgoing is not None:
            self._loop.call_soon_threadsafe(self._offer, message)

    def _offer(self, message: dict[str, Any]) -> None:
        if self._outgoing.qsize() < 256:
            self._outgoing.put_nowait(message)

    def _run(self) -> None:
        try:
            asyncio.run(self._main())
        except Exception:  # the HUD keeps working alone if its bus thread dies
            log.exception("The scene bus thread stopped.")
            self.online.emit(False)

    async def _main(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._outgoing = asyncio.Queue()
        self._stopping = asyncio.Event()
        if self._host_bus:
            try:
                self.bus = await SceneBus(port=self._port).start()
            except OSError as error:
                # Something already listens there: most likely another Aurelia. Plug into it.
                log.info("Not hosting the scene bus (%s); joining the one that is running.", error)
                self.bus = None
        attempt = 0
        try:
            while not self._stopping.is_set():
                try:
                    found = {"url": self.bus.url, "token": self.bus.token} if self.bus else (paths.read_bus_file() or {})
                    peer = await open_peer("hud", self._client_id, url=found.get("url"), token=found.get("token"))
                except BusRefused as error:
                    if error.code != "offline":
                        self.refused.emit(str(error))
                    await self._wait(RETRY_SECONDS[min(attempt, len(RETRY_SECONDS) - 1)])
                    attempt += 1
                    continue
                attempt = 0
                self.online.emit(True)
                try:
                    await self._serve(peer)
                finally:
                    self.online.emit(False)
                    await peer.close()
        finally:
            if self.bus:
                await self.bus.stop()

    async def _wait(self, seconds: float) -> None:
        try:
            await asyncio.wait_for(self._stopping.wait(), seconds)
        except asyncio.TimeoutError:
            pass

    async def _serve(self, peer) -> None:
        async def pump_out() -> None:
            while True:
                await peer.send(await self._outgoing.get())

        async def pump_in() -> None:
            async for frame in peer:
                kind = frame.get("type")
                if kind == "ERROR":
                    log.warning("The bus refused a message: %s (%s)", frame.get("message"), frame.get("code"))
                elif kind not in ("WELCOME", "PRESENCE"):
                    self.message.emit(frame)

        tasks = [asyncio.ensure_future(pump_out()), asyncio.ensure_future(pump_in()), asyncio.ensure_future(self._stopping.wait())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
