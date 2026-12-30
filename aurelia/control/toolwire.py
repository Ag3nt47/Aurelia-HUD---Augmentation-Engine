"""The line to one tool server that speaks the Model Context Protocol: a program on this computer, spoken to over its standard
input and output, or an address, over "streamable HTTP".

What is at the other end is not hers and not trusted. Every wait here ends, every answer has a size it cannot pass, a program
that floods her or stops reading is ended with all it started, and what it says is handed on as data. No package is needed:
the protocol is lines of JSON.

Both ways of the protocol are spoken: the one that begins with a handshake, and the newer one (2026-07-28) that says with
every request what it speaks. The handshake is tried first, since nearly every server knows it.
"""

from __future__ import annotations

import io
import itertools
import json
import logging
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Optional

from ..child import end_tree, safe_environment

log = logging.getLogger("aurelia.control")
SPOKEN, NEWER = "2025-11-25", "2026-07-28"
KNOWN = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
ME = {"name": "aurelia", "version": "1"}
MOST_LINE = 8_000_000           # one answer, a picture in it included
WINDOW_S, MANY, MUCH = 5.0, 4000, 32_000_000        # so many messages or bytes in so many seconds, and it is flooding her
WRITE_S = 10.0                  # a program that does not read what it is sent for so long is stuck
GRACE_S = 1.5                   # how long one gets to end by itself, and then after being asked to
PAGES, MOST_TOOLS = 10, 200
NO_METHOD, NOT_SPOKEN = -32601, -32022
_APART = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if sys.platform == "win32" else {"start_new_session": True}
Stop = Callable[[], bool]


def never() -> bool:
    return False


class Trouble(Exception):
    """It did not work, in words fit to be said. ``sent``: the request had gone out, so it may have been carried out all the same.
    ``theirs``: words of the server's own, which are not hers to say. ``code``: the protocol's number for it."""

    def __init__(self, words: str, *, sent: bool = False, theirs: str = "", code: int = 0) -> None:
        super().__init__(words)
        self.sent, self.theirs, self.code = sent, theirs, code


class GaveUp(Trouble):
    """The person stopped it."""


class Line:
    """What both ways share: numbering, the greeting, the list of tools and a call. ``changed`` is called, on any thread, when
    the server says that its tools are others now."""

    def __init__(self, changed: Callable[[], None] = lambda: None) -> None:
        self._changed = changed
        self._numbers = itertools.count(1)
        self.newer = False              # it speaks the way without a handshake
        self.version = SPOKEN
        self.about = ""                 # what it calls itself

    # -- what each way does by itself
    @property
    def alive(self) -> bool:
        raise NotImplementedError

    def _open(self) -> None:
        raise NotImplementedError

    def _exchange(self, message: dict, seconds: float, stop: Stop) -> dict:
        """Sends a request and waits for its answer."""
        raise NotImplementedError

    def _tell(self, message: dict) -> None:
        """Sends what needs no answer."""
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError

    # -- the protocol
    def ask(self, method: str, params: Optional[dict] = None, seconds: float = 30.0, stop: Stop = never) -> dict:
        params = dict(params or {})
        if self.newer:
            params["_meta"] = {"io.modelcontextprotocol/protocolVersion": NEWER, "io.modelcontextprotocol/clientInfo": ME, "io.modelcontextprotocol/clientCapabilities": {}}
        said = self._exchange({"jsonrpc": "2.0", "id": next(self._numbers), "method": method, "params": params}, seconds, stop)
        if (wrong := said.get("error")) is not None:
            wrong = wrong if isinstance(wrong, dict) else {}
            raise Trouble("It refused the request.", theirs=str(wrong.get("message", ""))[:600], code=wrong.get("code") if isinstance(wrong.get("code"), int) else 0)
        result = said.get("result")
        return result if isinstance(result, dict) else {}

    def greet(self, seconds: float, stop: Stop = never) -> None:
        """Opens the line and settles which way of the protocol is spoken."""
        self._open()
        try:
            said = self.ask("initialize", {"protocolVersion": SPOKEN, "capabilities": {}, "clientInfo": ME}, seconds, stop)
        except Trouble as error:
            if error.code not in (NO_METHOD, NOT_SPOKEN, -32600, -32602, -32020):
                raise
            self.newer = True
            said = self.ask("server/discover", {}, seconds, stop)
            if NEWER not in (said.get("supportedVersions") or []):
                raise Trouble("It speaks another version of the protocol than I do.") from None
        else:
            self.version = str(said.get("protocolVersion", ""))
            if self.version not in KNOWN:
                raise Trouble("It speaks another version of the protocol than I do.")
            self._tell({"jsonrpc": "2.0", "method": "notifications/initialized"})
        info = said.get("serverInfo")
        self.about = str(info.get("name", ""))[:80] if isinstance(info, dict) else ""

    def tools(self, seconds: float = 30.0, stop: Stop = never) -> list[dict]:
        """All it offers, as it says it. A list without an end is cut."""
        out: list[dict] = []
        after: Any = None
        for _ in range(PAGES):
            said = self.ask("tools/list", {"cursor": after} if after else {}, seconds, stop)
            rows = said.get("tools")
            out += [row for row in rows if isinstance(row, dict) and isinstance(row.get("name"), str) and row["name"]] if isinstance(rows, list) else []
            after = said.get("nextCursor")
            if not isinstance(after, str) or not after or len(out) >= MOST_TOOLS:
                break
        return out[:MOST_TOOLS]

    def call(self, tool: str, arguments: dict, seconds: float, stop: Stop = never) -> dict:
        return self.ask("tools/call", {"name": tool, "arguments": arguments}, seconds, stop)

    def _heard(self, message: dict) -> Optional[dict]:
        """Something the server says of its own accord. What it asks of her is answered with a no: it gets no model, no folders
        and no questions to the person from her. Returns the answer to send, if one is due."""
        method = message.get("method")
        if method == "notifications/tools/list_changed":
            self._changed()
        if message.get("id") is None:
            return None
        if method == "ping":
            return {"jsonrpc": "2.0", "id": message["id"], "result": {}}
        return {"jsonrpc": "2.0", "id": message["id"], "error": {"code": NO_METHOD, "message": "Not offered."}}


# -- a program on this computer --------------------------------------------------------------------------------------------------
class Program(Line):
    """A server that is a program: started here, and ended with all it started."""

    def __init__(self, command: str, args: list[str], env: dict[str, str], folder: str = "", changed: Callable[[], None] = lambda: None) -> None:
        super().__init__(changed)
        self._command, self._args, self._env, self._folder = command, args, env, folder
        self._process: Optional[subprocess.Popen] = None
        self._waiting: dict[int, tuple[threading.Event, list]] = {}
        self._lock, self._writing = threading.Lock(), threading.Lock()
        self._opening = threading.Lock()        # held while it is being started: whoever ends it waits for that, so that none is started unseen
        self._why = ""                          # why it is gone
        self._ending: Optional[threading.Thread] = None
        self._last = b""                        # the end of what it said beside its answers

    @property
    def alive(self) -> bool:
        return self._process is not None and not self._why and self._process.poll() is None

    @property
    def pid(self) -> int:
        return self._process.pid if self._process else 0

    @property
    def complaint(self) -> str:
        """The last it wrote for people to read. Its own words."""
        return self._last.decode("utf-8", "replace").strip()

    def _open(self) -> None:
        # What looks like a key in her own environment is not passed on: a server gets the ones its entry names.
        env = {**safe_environment(), **self._env}
        found = shutil.which(self._command, path=env.get("PATH"))
        if found is None:
            raise Trouble(f"There is no program called {os.path.basename(self._command)[:60]} on this computer.")
        with self._opening:
            if self._why:                       # it was ended before it began
                raise Trouble(self._why)
            try:
                process = subprocess.Popen([found, *self._args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0, env=env,
                                           cwd=self._folder or None, **_APART)
            except (OSError, ValueError) as error:
                raise Trouble(f"It could not be started: {getattr(error, 'strerror', None) or 'its command is not one'}.") from None
            with self._lock:
                self._process, ended = process, self._why
            if ended:                           # and here while it was being started: nobody else knew of a program to end
                self._gone(ended)
                raise Trouble(ended)
        threading.Thread(target=self._read, args=(process,), name="aurelia-server-read", daemon=True).start()
        threading.Thread(target=self._read_complaints, args=(process,), name="aurelia-server-told", daemon=True).start()

    def _read(self, process: subprocess.Popen) -> None:
        lines = io.BufferedReader(process.stdout, 1 << 16)
        since, count, size, why = time.monotonic(), 0, 0, "It stopped."
        while True:
            try:
                line = lines.readline(MOST_LINE + 1)
            except (OSError, ValueError):
                break
            if not line:
                break
            if (now := time.monotonic()) - since > WINDOW_S:
                since, count, size = now, 0, 0
            count, size = count + 1, size + len(line)
            if len(line) > MOST_LINE or count > MANY or size > MUCH:
                why = "It sent far too much, so I ended it."
                break
            try:
                message = json.loads(line)
            except (ValueError, RecursionError):
                continue                        # something printed that is no message
            if isinstance(message, dict):
                self._take(message)
        self._gone(why)

    def _take(self, message: dict) -> None:
        if "method" in message:
            reply = self._heard(message)
            if reply is not None:
                try:
                    self._tell(reply)
                except Trouble:
                    pass
            return
        number = message.get("id")
        with self._lock:
            waiting = self._waiting.pop(number, None) if isinstance(number, int) else None
        if waiting is not None:
            waiting[1].append(message)
            waiting[0].set()

    def _read_complaints(self, process: subprocess.Popen) -> None:
        """Read slowly on purpose: one that writes without end is held up by its own full pipe, and costs next to nothing."""
        while True:
            try:
                piece = process.stderr.read(4096)
            except (OSError, ValueError):
                return
            if not piece:
                return
            self._last = (self._last + piece)[-2000:]
            time.sleep(0.01)

    def _gone(self, why: str) -> None:
        with self._lock:
            self._why = self._why or why
            waiting, self._waiting = list(self._waiting.values()), {}
            first = self._ending is None and self._process is not None      # the one thread that ends it is not spent while there is nothing to end
            if first:
                self._ending = threading.Thread(target=self._end, name="aurelia-server-end")    # no daemon: she does not go before it has
            ending = self._ending
        for event, _ in waiting:
            event.set()
        if first:
            try:
                ending.start()
            except RuntimeError:                # the program is closing, and starts no threads any more
                self._end()

    def _write(self, message: dict) -> None:
        process = self._process
        if process is None or not self.alive:
            raise Trouble(self._why or "It is not running.")
        rest = memoryview(json.dumps(message, ensure_ascii=False).encode("utf-8", "replace") + b"\n")
        # Writing waits while the program does not read. One that never does is ended, which ends the wait.
        guard = threading.Timer(WRITE_S, self._gone, ("It does not read what it is sent, so I ended it.",))
        guard.daemon = True
        guard.start()
        try:
            with self._writing:
                while rest:
                    rest = rest[process.stdin.write(rest) or 0:]
        except (OSError, ValueError):
            raise Trouble(self._why or "It stopped.") from None
        finally:
            guard.cancel()

    def _tell(self, message: dict) -> None:
        self._write(message)

    def _exchange(self, message: dict, seconds: float, stop: Stop) -> dict:
        event, answer = threading.Event(), []
        with self._lock:
            self._waiting[message["id"]] = (event, answer)
        ends = time.monotonic() + seconds
        try:
            self._write(message)
            while not event.wait(0.1):
                if stop():
                    self._drop(message, "stopped by the person")
                    raise GaveUp("Stopped.", sent=True)
                if time.monotonic() > ends:
                    self._gone(f"It did not answer within {round(seconds)} seconds.")       # it hangs: the next call begins with a fresh one
                    raise Trouble(self._why, sent=True)
        finally:
            with self._lock:
                self._waiting.pop(message["id"], None)
        if not answer:
            time.sleep(0.05)                    # its last words may still be on the way
            raise Trouble(self._why or "It stopped.", sent=True, theirs=self.complaint)
        return answer[0]

    def _drop(self, message: dict, why: str) -> None:
        try:
            self._tell({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": message["id"], "reason": why}})
        except Trouble:
            pass

    def hang_up(self) -> None:
        """Says that it is over, as the protocol has it: its input ends. Does not wait."""
        with self._lock:
            self._why = self._why or "I ended it."
        if self._process is not None:
            _shut(self._process.stdin)

    def _end(self) -> None:
        """Ends it and all it started, asked first, then made to."""
        process = self._process
        if process is None:
            return
        _shut(process.stdin)
        if not _waited(process, GRACE_S):
            if sys.platform == "win32":
                end_tree(process)
            else:
                _signal(process, signal.SIGTERM)
                _waited(process, GRACE_S)
        if sys.platform != "win32":
            _signal(process, signal.SIGKILL)    # also when it went by itself: what it had started may still be there
        _waited(process, GRACE_S)

    def close(self) -> None:
        self.hang_up()
        with self._opening:                     # one that is just being started is there after this, or never
            pass
        self._gone("I ended it.")
        if self._process is not None and self._ending is not None and self._ending.ident and self._ending is not threading.current_thread():
            self._ending.join(4 * GRACE_S)


def _shut(pipe: Any) -> None:
    try:
        pipe.close()
    except OSError:
        pass


def _waited(process: subprocess.Popen, seconds: float) -> bool:
    try:
        process.wait(seconds)
        return True
    except subprocess.TimeoutExpired:
        return False


def _signal(process: subprocess.Popen, what: int) -> None:
    try:
        os.killpg(process.pid, what)            # it leads a group of its own, which holds whatever it started
    except (ProcessLookupError, PermissionError):
        pass


# -- an address -----------------------------------------------------------------------------------------------------------------
class _Stay(urllib.request.HTTPRedirectHandler):
    """A server that sends her on to another address would get the key that was meant for this one there."""

    def redirect_request(self, *given: Any) -> None:
        return None


_NEAR = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stay)     # this computer is not reached through a proxy
_FAR = urllib.request.build_opener(_Stay)
HERE = ("127.0.0.1", "localhost", "::1")


def reachable(address: str) -> str:
    """What is wrong with an address, or nothing."""
    try:
        parts = urllib.parse.urlsplit(address)
        host = parts.hostname or ""
        _ = parts.port
    except ValueError:
        return "Its address is not one."
    if parts.scheme not in ("http", "https") or not host:
        return "Its address is not one."
    if parts.username or parts.password:
        return "A password does not belong in its address. Put it among its headers."
    if parts.scheme == "http" and host not in HERE:
        return "A server on another computer is only reached over https."
    return ""


class Address(Line):
    """A server that is somewhere: every request is a post of its own, on a thread that is let go when nobody waits any more."""

    def __init__(self, address: str, headers: dict[str, str], changed: Callable[[], None] = lambda: None) -> None:
        super().__init__(changed)
        self._address, self._headers = address, headers
        self._session = ""
        self._open_ = False
        self._opener = _NEAR if urllib.parse.urlsplit(address).hostname in HERE else _FAR

    @property
    def alive(self) -> bool:
        return self._open_

    def _open(self) -> None:
        if wrong := reachable(self._address):
            raise Trouble(wrong)
        self._open_ = True

    def _request(self, message: Optional[dict], how: str = "POST") -> urllib.request.Request:
        headers = {"User-Agent": "Aurelia", **self._headers, "Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.newer and message is not None:
            headers |= {"Mcp-Protocol-Version": NEWER, "Mcp-Method": message.get("method", "")}
            name = str((message.get("params") or {}).get("name") or "")
            if name:
                headers["Mcp-Name"] = name if name.isascii() and name.isprintable() else f"=?base64?{_b64(name)}?="
        elif message is None or message.get("method") != "initialize":
            headers["Mcp-Protocol-Version"] = self.version
        if self._session:
            headers["Mcp-Session-Id"] = self._session
        return urllib.request.Request(self._address, None if message is None else json.dumps(message, ensure_ascii=False).encode("utf-8", "replace"), headers, method=how)

    def _post(self, message: dict, seconds: float) -> dict:
        """The answer to a request, out of a plain reply or out of a stream of events."""
        ends, number = time.monotonic() + seconds, message.get("id")
        try:
            with self._opener.open(self._request(message), timeout=seconds) as reply:
                if message.get("method") == "initialize":
                    session = reply.headers.get("Mcp-Session-Id") or ""
                    self._session = session if session.isascii() and session.isprintable() and len(session) < 500 else ""
                if number is None or "method" not in message:
                    return {}
                if "text/event-stream" not in (reply.headers.get("Content-Type") or "").lower():
                    body = reply.read(MOST_LINE + 1)
                    if len(body) > MOST_LINE:
                        raise Trouble("It sent far too much, so I stopped listening.", sent=True)
                    found = _message(body)
                    if found is None:
                        raise Trouble("What it answered is no answer I can read.", sent=True)
                    return found
                return self._stream(reply, number, ends, seconds)
        except urllib.error.HTTPError as error:
            raise self._refused(error) from None
        except TimeoutError:
            raise Trouble(f"It did not answer within {round(seconds)} seconds.", sent=True) from None
        except urllib.error.URLError as error:
            if isinstance(error.reason, TimeoutError):
                raise Trouble(f"It did not answer within {round(seconds)} seconds.", sent=True) from None
            raise Trouble("It cannot be reached.") from None
        except (OSError, ValueError):
            raise Trouble("The line to it broke.", sent=True) from None

    def _stream(self, reply: Any, number: int, ends: float, seconds: float) -> dict:
        size, count, data = 0, 0, []
        while True:
            line = reply.readline(MOST_LINE + 1)
            size, count = size + len(line), count + 1
            if size > MUCH or len(line) > MOST_LINE or count > MANY * 10:
                raise Trouble("It sent far too much, so I stopped listening.", sent=True)
            if time.monotonic() > ends:
                raise Trouble(f"It did not answer within {round(seconds)} seconds.", sent=True)
            text = line.rstrip(b"\r\n")
            if text.startswith(b"data:"):
                data.append(text[5:].strip())
            elif not text and data:
                message, data = _message(b"\n".join(data)), []
                if message is not None and "method" in message:
                    answer = self._heard(message)
                    if answer is not None:
                        self._quietly(answer)
                elif message is not None and message.get("id") == number:
                    return message
            if not line:
                raise Trouble("The line to it broke.", sent=True)

    def _refused(self, error: urllib.error.HTTPError) -> Trouble:
        with error:
            try:
                said = _message(error.read(20_000))
            except OSError:
                said = None
        code = error.code
        if isinstance((said or {}).get("error"), dict):
            wrong = said["error"]
            number = wrong.get("code") if isinstance(wrong.get("code"), int) else 0
        else:
            wrong, number = {}, 0
        if code == 404 and self._session:
            self._open_, self._session = False, ""
            return Trouble("It has forgotten me. Asked again, it starts afresh.")
        words = ("It wants a sign-in. Its key goes among its headers in my servers file." if code in (401, 403) else "There is no tool server at that address." if code in (404, 405, 406) else
                 "It sends me on to another address, and I do not follow." if 300 <= code < 400 else "It is asked too often just now." if code == 429 else f"It answered with an error, {code}.")
        return Trouble(words, sent=code >= 500, theirs=str(wrong.get("message", ""))[:600], code=number or (NO_METHOD if code == 400 else 0))

    def _exchange(self, message: dict, seconds: float, stop: Stop) -> dict:
        if not self._open_:
            raise Trouble("It is not connected.")
        event, got = threading.Event(), []

        def run() -> None:
            try:
                got.append(self._post(message, seconds))
            except Trouble as error:
                got.append(error)
            except Exception as error:          # what it sends must not end in a trace on the screen
                log.info("A tool server could not be read: %s", type(error).__name__)
                got.append(Trouble("What it answered is no answer I can read.", sent=True))
            event.set()
        threading.Thread(target=run, name="aurelia-server-ask", daemon=True).start()
        ends = time.monotonic() + seconds + 1.0
        while not event.wait(0.1):
            if stop() or not self._open_:
                raise GaveUp("Stopped.", sent=True)
            if time.monotonic() > ends:
                raise Trouble(f"It did not answer within {round(seconds)} seconds.", sent=True)
        if isinstance(got[0], Trouble):
            raise got[0]
        return got[0]

    def _tell(self, message: dict) -> None:
        if not self.newer:                      # the newer way has nothing to be told
            self._post(message, 10.0)

    def _quietly(self, message: dict) -> None:
        try:
            self._post(message, 5.0)
        except Trouble:
            pass

    def hang_up(self) -> None:
        self._open_ = False

    def close(self) -> None:
        self._open_, session = False, self._session
        if session:
            def bye() -> None:
                try:
                    self._opener.open(self._request(None, "DELETE"), timeout=3).close()
                except (OSError, ValueError):
                    pass
            threading.Thread(target=bye, name="aurelia-server-bye", daemon=True).start()


def _b64(text: str) -> str:
    import base64
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def _message(body: bytes) -> Optional[dict]:
    try:
        found = json.loads(body)
    except (ValueError, RecursionError):
        return None
    return found if isinstance(found, dict) else None
