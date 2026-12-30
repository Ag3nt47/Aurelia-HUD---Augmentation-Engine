"""The scene bus: one local socket that providers and the HUD plug into.

    provider (Consilium, a script)  ──SCENE_SPAWN / SYNC_FOCUS / SCENE_RESOLVE──▶  HUD
    provider  ◀──SYNC_FOCUS / USER_ACTION / WINDOW_CLOSED / SCENE_RESOLVE──────────  HUD

The bus listens on this computer only, takes nothing before a greeting that carries the token
from the bus file (``paths.write_bus_file``), checks every message against the contract, and
passes on only what that side may send. A storyline belongs to the provider that opened it:
nobody else may change it, and what the person does in it goes back to that provider alone.
A click that comes back is a report. Nothing on this bus approves or runs anything.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import re
import secrets
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from websockets.asyncio.client import connect as _connect
from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from . import paths, widget_call
from .schema import (
    HUD_SENDS, MAX_MESSAGE_BYTES, PROTOCOL, PROVIDER_SENDS, SceneError, SceneResolve, SceneSpawn, accept, to_wire,
)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
#: A page in an ordinary browser sends its address as Origin and is turned away. A program
#: sends none. These are the desktop shells that do send one and are allowed to plug in.
ALLOWED_ORIGINS = ("tauri://localhost", "http://tauri.localhost", "https://tauri.localhost")
MAX_STORYLINES = 32
MAX_PEERS = 16
HELLO_SECONDS = 5.0
#: A peer may send a burst of this many messages, refilled at RATE_PER_SECOND.
RATE_BURST = 80
RATE_PER_SECOND = 40.0
_CLIENT_ID = re.compile(r"^[a-z][a-z0-9-]{1,63}$")


def new_token() -> str:
    return secrets.token_urlsafe(32)


@dataclass(eq=False)
class _Peer:
    socket: ServerConnection
    role: str
    client_id: str
    allowance: float = RATE_BURST
    refilled: float = field(default_factory=time.monotonic)

    def spend(self) -> bool:
        now = time.monotonic()
        self.allowance = min(RATE_BURST, self.allowance + (now - self.refilled) * RATE_PER_SECOND)
        self.refilled = now
        if self.allowance < 1:
            return False
        self.allowance -= 1
        return True


#: How long past its time the bus leaves a storyline to a connected HUD before ending it itself.
HUD_HOLD_SECONDS = 3600


@dataclass
class _Storyline:
    owner: str
    scene: SceneSpawn
    expires: Optional[float]


class SceneBus:
    """The relay. ``await start()`` opens it; ``await stop()`` closes it and removes its bus file."""

    def __init__(self, *, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT, token: Optional[str] = None,
                 origins: tuple[str, ...] = ALLOWED_ORIGINS, announce: bool = True,
                 clock: Callable[[], float] = time.monotonic) -> None:
        if host not in ("127.0.0.1", "::1", "localhost"):
            # Reaching the HUD from another computer is a separate, deliberate feature with its
            # own authentication. This bus is for programs on this one.
            raise ValueError("The scene bus listens on this computer only.")
        self.host, self.port, self.token = host, port, token or new_token()
        self._origins = origins
        self._announce = announce
        self._clock = clock
        self._peers: set[_Peer] = set()
        self._storylines: dict[str, _Storyline] = {}
        self._server = None

    @property
    def url(self) -> str:
        return f"ws://{self.host}:{self.port}"

    @property
    def hud_online(self) -> bool:
        return any(peer.role == "hud" for peer in self._peers)

    async def start(self) -> "SceneBus":
        self._server = await serve(
            self._serve_peer, self.host, self.port, origins=[None, *self._origins],
            max_size=MAX_MESSAGE_BYTES, max_queue=32, ping_interval=20, ping_timeout=20,
        )
        self.port = self._server.sockets[0].getsockname()[1]
        if self._announce:
            paths.write_bus_file(self.url, self.token)
        return self

    async def stop(self) -> None:
        if self._announce:
            paths.remove_bus_file(self.token)
        if self._server:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    # -----------------------------------------------------------------------------------------

    async def _send(self, peer: _Peer, frame: dict[str, Any]) -> None:
        try:
            await peer.socket.send(json.dumps(frame, ensure_ascii=False, separators=(",", ":")))
        except ConnectionClosed:
            pass

    async def _to(self, role: str, frame: dict[str, Any], client_id: Optional[str] = None) -> None:
        for peer in [p for p in self._peers if p.role == role and (client_id is None or p.client_id == client_id)]:
            await self._send(peer, frame)

    async def _refuse(self, peer: _Peer, code: str, message: str, storyline_id: str = "") -> None:
        frame = {"type": "ERROR", "code": code, "message": message[:300]}
        if storyline_id:
            frame["storyline_id"] = storyline_id[:64]
        await self._send(peer, frame)

    async def _expire(self) -> None:
        """Drops the storylines whose time is up, and says so to whoever is still listening.

        While a HUD is connected it decides when a storyline folds: it will not close one under
        the pointer or in the middle of a briefing, and its own SCENE_RESOLVE is what tells the
        app. Its timer also runs a moment behind this clock. So with a HUD here the bus only
        steps in after ``HUD_HOLD_SECONDS`` more, as the backstop for a HUD that never folds one.
        """
        now = self._clock()
        hold = HUD_HOLD_SECONDS if self.hud_online else 0
        for storyline_id, entry in [(key, entry) for key, entry in self._storylines.items()
                                    if entry.expires is not None and entry.expires + hold <= now]:
            del self._storylines[storyline_id]
            gone = to_wire(SceneResolve(storyline_id=storyline_id, resolved_by="ttl"))
            await self._to("provider", gone, client_id=entry.owner)
            await self._to("hud", gone)

    async def _greet(self, socket: ServerConnection) -> Optional[_Peer]:
        async def refuse(code: str, message: str) -> None:
            try:
                await socket.send(json.dumps({"type": "ERROR", "code": code, "message": message}))
            except ConnectionClosed:
                pass
            await socket.close(1008, code)

        try:
            hello = json.loads(await asyncio.wait_for(socket.recv(), HELLO_SECONDS))
        except (asyncio.TimeoutError, ValueError, ConnectionClosed):
            await refuse("bad_hello", "The first message must be a HELLO.")
            return None
        if (not isinstance(hello, dict) or hello.get("type") != "HELLO" or hello.get("protocol") != PROTOCOL
                or hello.get("role") not in ("provider", "hud") or not isinstance(hello.get("client_id"), str)
                or not _CLIENT_ID.match(hello["client_id"]) or not isinstance(hello.get("token"), str)):
            await refuse("bad_hello", f"The first message must be a HELLO for {PROTOCOL} with a role, a client_id and the token.")
            return None
        if not hmac.compare_digest(hello["token"].encode(), self.token.encode()):
            await refuse("bad_token", "That is not this bus's token. Read the bus file again.")
            return None
        if len(self._peers) >= MAX_PEERS:
            await refuse("not_allowed", "Too many programs are plugged in.")
            return None
        return _Peer(socket, hello["role"], hello["client_id"])

    async def _serve_peer(self, socket: ServerConnection) -> None:
        peer = await self._greet(socket)
        if not peer:
            return
        was_online = self.hud_online
        if peer.role == "hud":
            # Before this HUD counts as here: a storyline whose time ran out while no HUD was
            # holding it is over, and is not among those a late HUD is shown below.
            await self._expire()
        self._peers.add(peer)
        try:
            await self._send(peer, {"type": "WELCOME", "protocol": PROTOCOL, "hud_online": self.hud_online})
            if peer.role == "hud":
                if not was_online:
                    await self._to("provider", {"type": "PRESENCE", "hud_online": True})
                # A HUD that starts late, or restarts, is shown every storyline still open.
                for entry in list(self._storylines.values()):
                    await self._send(peer, to_wire(entry.scene))
            async for frame in socket:
                await self._handle(peer, frame)
        except ConnectionClosed:
            pass
        finally:
            self._peers.discard(peer)
            if peer.role == "hud" and not self.hud_online:
                await self._to("provider", {"type": "PRESENCE", "hud_online": False})

    async def _handle(self, peer: _Peer, frame: Any) -> None:
        if not peer.spend():
            await self._refuse(peer, "rate_limited", "Too many messages at once. Slow down.")
            return
        if not isinstance(frame, str):
            await self._refuse(peer, "invalid_message", "Messages are JSON text.")
            return
        try:
            raw = json.loads(frame)
        except ValueError:
            await self._refuse(peer, "invalid_message", "The message is not valid JSON.")
            return
        if peer.role == "provider" and widget_call.is_call(raw):        # one window by one call: from here on it is a scene message like any other
            await self._expire()
            try:
                raw = widget_call.from_outside(raw, peer.client_id, lambda name: self._storylines[name].scene if name in self._storylines else None)
            except ValueError as error:
                await self._refuse(peer, "invalid_message", str(error))
                return
        kind = raw.get("type") if isinstance(raw, dict) else None
        storyline_id = raw.get("storyline_id") if isinstance(raw, dict) and isinstance(raw.get("storyline_id"), str) else ""
        if kind not in (PROVIDER_SENDS if peer.role == "provider" else HUD_SENDS):
            await self._refuse(peer, "not_allowed", f"A {peer.role} may not send {kind if isinstance(kind, str) else 'that'}.", storyline_id)
            return
        await self._expire()
        entry = self._storylines.get(storyline_id)
        if peer.role == "provider" and entry and entry.owner != peer.client_id:
            await self._refuse(peer, "not_owner", "Another app opened this storyline.", storyline_id)
            return
        if kind != "SCENE_SPAWN" and not entry:
            await self._refuse(peer, "unknown_storyline", "No such storyline is open.", storyline_id)
            return
        try:
            accepted = accept(raw, onto=entry.scene if entry else None)
        except SceneError as error:
            await self._refuse(peer, "invalid_message", str(error), storyline_id)
            return
        message = accepted.message
        if isinstance(message, SceneSpawn):
            if not entry and len(self._storylines) >= MAX_STORYLINES:
                await self._refuse(peer, "too_many_storylines", "Too many storylines are open. Resolve one first.", storyline_id)
                return
            message = message.model_copy(update={"provider": peer.client_id})
            expires = None if message.ttl_seconds is None else self._clock() + message.ttl_seconds
            self._storylines[storyline_id] = _Storyline(peer.client_id, message, expires)
            await self._to("hud", to_wire(message))
            return
        if isinstance(message, SceneResolve):
            del self._storylines[storyline_id]
        if peer.role == "provider":
            await self._to("hud", to_wire(message))
        else:
            await self._to("provider", to_wire(message), client_id=entry.owner)


# ---------------------------------------------------------------------------------------------
# A peer's side, for a provider written in Python and for the HUD's own connection.


class BusRefused(ConnectionError):
    """The bus would not take this peer. ``code`` is the bus's own word for why."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class Peer:
    """An open, greeted connection. ``send`` a message; iterate to receive frames as dicts."""

    def __init__(self, socket: Any, hud_online: bool) -> None:
        self._socket = socket
        self.hud_online = hud_online

    async def send(self, message: dict[str, Any]) -> None:
        await self._socket.send(json.dumps(message, ensure_ascii=False, separators=(",", ":")))

    async def receive(self, timeout: Optional[float] = None) -> dict[str, Any]:
        frame = json.loads(await asyncio.wait_for(self._socket.recv(), timeout))
        if frame.get("type") == "PRESENCE":
            self.hud_online = bool(frame.get("hud_online"))
        return frame

    def __aiter__(self) -> "Peer":
        return self

    async def __anext__(self) -> dict[str, Any]:
        try:
            return await self.receive()
        except ConnectionClosed:
            raise StopAsyncIteration from None

    async def close(self) -> None:
        await self._socket.close()


async def open_peer(role: str, client_id: str, *, url: Optional[str] = None, token: Optional[str] = None,
                    timeout: float = 5.0) -> Peer:
    """Plugs into the running bus. With no ``url`` and ``token`` the bus file says where it is."""
    if url is None or token is None:
        found = paths.read_bus_file()
        if not found:
            raise BusRefused("offline", "Aurelia's scene bus is not running.")
        url, token = found["url"], found["token"]
    try:
        socket = await asyncio.wait_for(_connect(url, max_size=MAX_MESSAGE_BYTES, open_timeout=timeout), timeout + 1)
    except (OSError, asyncio.TimeoutError) as error:
        raise BusRefused("offline", f"Aurelia's scene bus did not answer at {url}.") from error
    try:
        await socket.send(json.dumps({"type": "HELLO", "protocol": PROTOCOL, "role": role, "client_id": client_id, "token": token}))
        answer = json.loads(await asyncio.wait_for(socket.recv(), timeout))
    except (ConnectionClosed, asyncio.TimeoutError, ValueError) as error:
        await socket.close()
        raise BusRefused("bad_hello", "The bus closed the connection during the greeting.") from error
    if answer.get("type") != "WELCOME":
        await socket.close()
        raise BusRefused(str(answer.get("code", "bad_hello")), str(answer.get("message", "The bus refused the greeting.")))
    return Peer(socket, bool(answer.get("hud_online")))

