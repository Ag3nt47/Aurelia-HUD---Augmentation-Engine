"""God's Eye View: a live 3D globe of public data, with tools an assistant can ask. By Bilawal Sidhu and its contributors,
MIT, github.com/bilawalsidhu/gods-eye-view. It is not part of Aurelia and none of it is in this repository.

It is a program of its own, and the one thing she fetches that is one: the person asked for that. When it is wanted and
not on this computer, she gets it from its own source, at the one version that was tried with her, together with what it
needs: the Node.js it runs on (from nodejs.org, checked against a fixed digest) and the packages its lock file names
(npm checks each against the digest in that file; no package's install script is run). Everything goes into her folder
for large things, about 0.8 GB, and can be taken away again. Some of the data that comes with it is for non-commercial
use only (its LICENSE says which).

It runs on this computer alone (it listens on localhost) and answers over its own tool server, at ``/mcp``. All its
tools only read: flights, ships, satellites, earthquakes, fires, terrain, what the map names at a spot, and a link that
opens the globe at a view. What they answer comes from other people's services: it is shown as theirs and never obeyed.

``python -m aurelia.mind.globe mcp`` serves the same tools to another program over its standard input and output:
that is how Consilium uses them (``consilium_entry``).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, Optional, Sequence

from ..spatial.paths import data_dir, store_dir
from . import fetch

log = logging.getLogger("aurelia.mind")
NAME = "God's Eye View"
REPO = "bilawalsidhu/gods-eye-view"
COMMIT = "2da6ae033fabaa9191b1c928574e8e93feeed806"         # 29 December 2026, version 0.4.0: the one tried with her
SOURCE = f"https://codeload.github.com/{REPO}/zip/{COMMIT}"
LOCK = "da268cea6b047218a44d9dbce9f14ea986085ebc2e051064884c29b4c0eb5bd9"      # SHA-256 of its package-lock.json
SOURCE_MOST = 400_000_000
NODE = "24.24.0"                                            # it asks for Node 24.14 or later, below 25
NODE_SOURCE = f"https://nodejs.org/dist/v{NODE}/"
#: The Node.js for each kind of computer: its file, size and SHA-256, as nodejs.org publishes them.
NODES = {
    ("win32", "amd64"): (f"node-v{NODE}-win-x64.zip", 37858374, "97cde0e6f2bfc44422cdb37ea507ca06f257b8bd70852ee532d44684e46561fc"),
    ("win32", "arm64"): (f"node-v{NODE}-win-arm64.zip", 33985219, "e182bd1026a6811c5ef22d8380dcc0bbb78006f752ee911f830f9b418e0da22f"),
    ("linux", "x86_64"): (f"node-v{NODE}-linux-x64.tar.xz", 32331820, "e18f625c59096773a08eabc889e41a9b44a265478ca3ad36441b66f8216dde17"),
    ("linux", "aarch64"): (f"node-v{NODE}-linux-arm64.tar.xz", 31173808, "1d72b6c0f94bed300f455af7a57c373b1b899cf6768c51176b336a200db5de31"),
    ("darwin", "arm64"): (f"node-v{NODE}-darwin-arm64.tar.gz", 53188409, "a729e07b7a04780eaf657544ab0a6d6c25a64a06f835cbc4caf50d9fe4126e14"),
    ("darwin", "x86_64"): (f"node-v{NODE}-darwin-x64.tar.gz", 54598457, "584e8ea7a28ae61bd74d550c23883026b6febf7c0def35588a0ff62128875272"),
}
PORTS = range(4173, 4180)                                   # its own first; the next ones when another program has it
MEGABYTES = 800                                             # all of it, about
STARTS_S, INSTALL_S, ANSWER_S = 180.0, 1200.0, 25.0     # on a slow disk its first start took 33 s, its packages 3 minutes
#: Not for an assistant: only its own panel calls this one.
NOT_OFFERED = frozenset({"panel_request"})
_LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))       # this computer is not reached through a proxy


class GlobeError(OSError):
    """It is not here, did not start, or a tool of it failed. The words are fit to be said."""


def folder() -> Path:
    return store_dir() / "globe"


def _app(home: Optional[Path] = None) -> Path:
    return (home or folder()) / "app"


def own_copy() -> Optional[Path]:
    """A copy the person installed themselves: named in GODS_EYE_VIEW_HOME, or cloned into the home folder as its guide says."""
    for told in (os.environ.get("GODS_EYE_VIEW_HOME"), str(Path.home() / "gods-eye-view")):
        if told and (Path(told) / "server" / "mcp" / "stdio.js").is_file() and (Path(told) / "node_modules" / "vite").is_dir():
            return Path(told)
    return None


def installed(home: Optional[Path] = None) -> bool:
    return own_copy() is not None and home is None or (_app(home) / ".ready").is_file()


def where(home: Optional[Path] = None) -> Path:
    """The folder of the program that is used: the person's own before hers."""
    return own_copy() if home is None and own_copy() is not None else _app(home)


# -- the Node.js it runs on
def _version(node: str) -> tuple[int, ...]:
    try:
        said = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return tuple(int(part) for part in said.strip().lstrip("v").split(".")[:3])
    except (OSError, ValueError, subprocess.SubprocessError):
        return ()


def fits(version: tuple[int, ...]) -> bool:
    return (24, 14, 0) <= version < (25,)


def _npm(node: Path) -> Optional[Path]:
    """npm's own program beside a Node.js: it is run with that Node.js, never through a shell."""
    for place in (node.parent / "node_modules", node.parent.parent / "lib" / "node_modules"):
        if (place / "npm" / "bin" / "npm-cli.js").is_file():
            return place / "npm" / "bin" / "npm-cli.js"
    return None


def node(home: Optional[Path] = None) -> Optional[Path]:
    """A Node.js that will do: the computer's own when it is the right one, else the one she fetched."""
    mine = (home or folder()) / "node"
    found = [Path(p) for p in (shutil.which("node"),) if p] + sorted(mine.glob("node-v*/node.exe")) + sorted(mine.glob("node-v*/bin/node"))
    return next((path for path in found if fits(_version(str(path))) and _npm(path) is not None), None)


def _kind() -> tuple[str, str]:
    return ("win32" if sys.platform == "win32" else "darwin" if sys.platform == "darwin" else "linux"), platform.machine().lower()


def _unpack(archive: Path, into: Path) -> None:
    """Every file stays inside the folder it is unpacked into."""
    into.mkdir(parents=True, exist_ok=True)
    root = into.resolve()
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as box:
            for item in box.infolist():
                target = (into / item.filename).resolve()
                if root != target and root not in target.parents:
                    raise ValueError(f"{archive.name} holds a file that would land outside its folder")
            box.extractall(into)
            for item in box.infolist():             # a zip made on Unix says which files may be run
                mode = item.external_attr >> 16
                if mode & 0o111 and not item.is_dir() and os.name != "nt":
                    (into / item.filename).chmod(mode & 0o755)
    else:
        with tarfile.open(archive) as box:
            box.extractall(into, filter="data")


def _get_node(home: Path, told: Callable[[str], None]) -> Path:
    have = node(home)
    if have is not None:
        return have
    if _kind() not in NODES:
        raise GlobeError(f"There is no Node.js {NODE} ready for this kind of computer. Install Node.js 24 yourself, and ask again.")
    name, size, digest = NODES[_kind()]
    told(f"Node.js {NODE}, which it runs on")
    fetch.fetch(home / "node", {name: (name, size, digest)}, NODE_SOURCE)
    _unpack(home / "node" / name, home / "node")
    (home / "node" / name).unlink(missing_ok=True)
    have = node(home)
    if have is None:
        raise GlobeError("The Node.js I fetched does not run on this computer.")
    return have


def _get_source(home: Path, told: Callable[[str], None]) -> None:
    told("the program itself")
    fetch.may_ask()
    part, got, seen = home / "source.zip", 0, None
    home.mkdir(parents=True, exist_ok=True)
    try:
        with urllib.request.urlopen(urllib.request.Request(SOURCE, headers={"User-Agent": "Aurelia"}), timeout=60) as reply, open(part, "wb") as out:
            while block := reply.read(1 << 18):
                fetch.may_ask()
                got += len(block)
                if got > SOURCE_MOST:
                    raise GlobeError("What came is far larger than the program is.")
                out.write(block)
        fresh = home / "unpacked"
        shutil.rmtree(fresh, ignore_errors=True)
        _unpack(part, fresh)
        inner = fresh / f"gods-eye-view-{COMMIT}"
        seen = hashlib.sha256((inner / "package-lock.json").read_bytes()).hexdigest() if (inner / "package-lock.json").is_file() else ""
        if seen != LOCK:
            raise GlobeError("What came is not the version of the program that I know. I left it alone.")
        shutil.rmtree(_app(home), ignore_errors=True)
        inner.replace(_app(home))
    except (urllib.error.URLError, zipfile.BadZipFile) as error:
        raise GlobeError(f"The program could not be fetched: {error}") from error
    finally:
        part.unlink(missing_ok=True)
        shutil.rmtree(home / "unpacked", ignore_errors=True)


def _clean(extra: Optional[dict[str, str]] = None) -> dict[str, str]:
    """What the program is started with: her environment without anything that looks like a key."""
    from ..child import safe_environment
    return {**safe_environment(), "PUPPETEER_SKIP_DOWNLOAD": "1", "npm_config_update_notifier": "false", "npm_config_fund": "false", "npm_config_audit": "false", **(extra or {})}


def install(told: Callable[[str], None] = lambda step: None, home: Optional[Path] = None) -> Path:
    """Gets what is missing: Node.js, the program, its packages. ``told`` hears each step. Returns the program's folder."""
    home = home or folder()
    if installed(home):
        return _app(home)
    if shutil.disk_usage(home.parent if home.parent.is_dir() else data_dir()).free < (MEGABYTES + 700) * 1_000_000:
        raise GlobeError(f"{NAME} needs about {MEGABYTES} MB, and there is too little room where I keep large things.")
    runs = _get_node(home, told)
    if not (_app(home) / "package-lock.json").is_file() or hashlib.sha256((_app(home) / "package-lock.json").read_bytes()).hexdigest() != LOCK:
        _get_source(home, told)
    fetch.may_ask()
    told("the packages its lock file names")
    env = _clean({"PATH": str(runs.parent) + os.pathsep + os.environ.get("PATH", "")})
    try:        # "ci" installs what the lock file names and nothing else; no package gets to run a script of its own
        done = subprocess.run([str(runs), str(_npm(runs)), "ci", "--ignore-scripts", "--no-audit", "--no-fund"], cwd=_app(home), env=env, capture_output=True, text=True,
                              timeout=INSTALL_S, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.SubprocessError as error:
        raise GlobeError(f"Its packages could not be installed: {error}") from error
    if done.returncode != 0 or not (_app(home) / "node_modules" / "vite" / "bin" / "vite.js").is_file():
        log.warning("npm ci for the globe failed: %s", (done.stderr or done.stdout)[-1500:])
        raise GlobeError("Its packages could not be installed. The reason is in my log.")
    (_app(home) / ".ready").write_text(f"{COMMIT}\n", encoding="utf-8")
    return _app(home)


def remove(home: Optional[Path] = None) -> bool:
    """Takes away what she fetched. A copy of the person's own is never touched."""
    there = (home or folder()).is_dir()
    shutil.rmtree(home or folder(), ignore_errors=True)
    return there


# -- talking to it
def _post(port: int, body: dict, timeout: float) -> dict:
    request = urllib.request.Request(f"http://localhost:{port}/mcp", json.dumps(body).encode(), {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    with _LOCAL.open(request, timeout=timeout) as reply:
        return json.loads(reply.read(8_000_000))


def answers(port: int) -> bool:
    """Whether God's Eye View, and nothing else, listens there."""
    try:
        said = _post(port, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "aurelia", "version": "1"}}}, 3.0)
        return ((said.get("result") or {}).get("serverInfo") or {}).get("name") == "gods-eye-view"
    except (OSError, ValueError):
        return False


def _free(port: int) -> bool:
    with socket.socket() as probe:
        probe.settimeout(0.3)
        return probe.connect_ex(("127.0.0.1", port)) != 0


class Globe:
    """The running program and its tools. Safe to use from any thread."""

    def __init__(self, home: Optional[Path] = None) -> None:
        self.home = home
        self.port = 0
        self._process: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self._tools: list[dict] = []
        self._number = 1

    # -- being there
    @property
    def ready(self) -> bool:
        return installed(self.home)

    @property
    def running(self) -> bool:
        return bool(self.port) and answers(self.port)

    def start(self) -> int:
        """Makes sure it runs, and returns its port. One that runs already, the person's own included, is used as it is."""
        with self._lock:
            if self.port and answers(self.port):
                return self.port
            for port in PORTS:
                if answers(port):
                    self.port = port
                    return port
            if not self.ready:
                raise GlobeError(f"{NAME} is not on this computer yet.")
            app, runs = where(self.home), node(self.home)
            if runs is None:
                raise GlobeError(f"{NAME} needs Node.js 24, and there is none here.")
            port = next((p for p in PORTS if _free(p)), 0)
            if not port:
                raise GlobeError("Every port it could use is taken.")
            out = open(folder() / "globe.log", "ab") if folder().is_dir() else subprocess.DEVNULL
            self._process = subprocess.Popen([str(runs), str(app / "node_modules" / "vite" / "bin" / "vite.js"), "--host", "localhost", "--port", str(port), "--strictPort"], cwd=app,
                                             env=_clean({"PATH": str(runs.parent) + os.pathsep + os.environ.get("PATH", "")}), stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            ends = time.monotonic() + STARTS_S
            while time.monotonic() < ends and self._process.poll() is None:
                if answers(port):
                    self.port = port
                    return port
                time.sleep(0.4)
            self.stop()
            raise GlobeError(f"{NAME} did not start.")

    def warm(self, most: int = 400, long: float = 90.0) -> int:
        """Has it ready before it is asked for. It is served piece by piece, and each piece is put together the first time a
        browser asks for it: asking for them ahead makes the page open at once later. Returns how many pieces were fetched."""
        port = self.start()
        seen: set[str] = set()
        waiting, ends = ["/"], time.monotonic() + long
        while waiting and len(seen) < most and time.monotonic() < ends:
            path = waiting.pop(0)
            if path in seen:
                continue
            seen.add(path)
            try:
                with _LOCAL.open(urllib.request.Request(f"http://localhost:{port}{path}", headers={"Accept": "*/*"}), timeout=30) as reply:
                    body = reply.read(3_000_000).decode("utf-8", "replace")
            except (OSError, ValueError):
                continue
            waiting += [found for found in re.findall(r"""(?:src=|from\s*|import\s*\(?\s*)["'](/(?!/)[^"'#\s]+)["']""", body) if found not in seen]
        return len(seen)

    def stop(self) -> None:
        """Ends the one she started. One that ran before her is left running."""
        process, self._process, self.port, self._tools = self._process, None, 0, []
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()

    # -- its tools
    def _ask(self, method: str, params: Optional[dict] = None, timeout: float = ANSWER_S) -> dict:
        port = self.start()
        self._number += 1
        try:
            said = _post(port, {"jsonrpc": "2.0", "id": self._number, "method": method, **({"params": params} if params is not None else {})}, timeout)
        except (OSError, ValueError) as error:
            raise GlobeError(f"{NAME} did not answer: {error}") from error
        if "error" in said:
            raise GlobeError(str((said["error"] or {}).get("message", "it refused"))[:300])
        return said.get("result") or {}

    def tools(self) -> list[dict]:
        """What it offers: each with its name, what it is for and what it takes. All of them only read."""
        if not self._tools:
            self._tools = [{"name": t["name"], "title": (t.get("annotations") or {}).get("title") or t["name"], "about": str(t.get("description", ""))[:600], "takes": t.get("inputSchema") or {}}
                           for t in self._ask("tools/list").get("tools", []) if t.get("name") not in NOT_OFFERED and (t.get("annotations") or {}).get("readOnlyHint")]
        return self._tools

    def call(self, tool: str, arguments: Optional[dict] = None) -> tuple[str, dict]:
        """One tool: its sentence for people, and its data. What comes back is somebody else's text."""
        if tool in NOT_OFFERED or tool not in {t["name"] for t in self.tools()}:
            raise GlobeError(f"{NAME} has no tool called {tool}.")
        said = self._ask("tools/call", {"name": tool, "arguments": arguments or {}}, 60.0)
        data = said.get("structuredContent") or {}
        words = " ".join(str(part.get("text", "")) for part in said.get("content") or [] if part.get("type") == "text")
        if said.get("isError"):
            raise GlobeError(f"{NAME}: {words[:300] or data.get('error') or 'the tool failed'}")
        return str(data.get("summary") or words)[:1200], data

    # -- for places
    def view(self, lat: float, lon: float, heading: Optional[float] = None, label: str = "", height: float = 450.0, street: bool = False, layers: Sequence[str] = ()) -> str:
        """The address that opens the globe over a spot, looking the way a camera looked, with a pin on it. ``layers``: what it shows there live.

        The globe flies to a pin by itself and stays 826 m above it, whatever height and direction were asked for (tried). So there is
        none where either matters: from there no aircraft can be seen, and nobody looks the way the camera did."""
        camera = {"lat": lat, "lon": lon, "altitude_m": height, "pitch_deg": -90 if heading is None else -28, **({"heading_deg": heading % 360} if heading is not None else {})}
        marks = [{"type": "pin", "latitude": lat, "longitude": lon, "label": label[:120] or "Here", "color": "cyan"}]
        _, data = self.call("show_in_gods_eye_view", {"camera": camera, **({} if layers or heading is not None else {"annotations": marks}), **({"layers": list(layers)} if layers else {}), **({"street_level": {"provider": "panoramax", "lat": lat, "lon": lon}} if street else {})})
        return str(data.get("url", ""))

    def aircraft(self, code: str, at: Optional[tuple[float, float]] = None) -> tuple[str, Optional[tuple[float, float]], str]:
        """Where the aircraft with this transponder code is by the globe's own source: in words, the spot, and the address that follows
        it. It knows civil aircraft by that code only, and not by the number painted on them. ``at``: where another tracker hears it,
        for when this one does not: over the sea each has receivers the other has not."""
        words, data = self.call("find_aircraft", {"icao24": code.lower()})
        row = next((r for r in data.get("aircraft") or data.get("rows") or data.get("results") or next((v for v in data.values() if isinstance(v, list) and v and isinstance(v[0], dict) and "lat" in v[0]), [])
                    if str(r.get("id", "")).lower() == code.lower()), None)
        if row is None and at is not None:
            _, shown = self.call("show_in_gods_eye_view", {"camera": {"lat": at[0], "lon": at[1], "altitude_m": 40000, "pitch_deg": -90}, "layers": ["flights"]})
            return "not heard by its own source; shown where the other tracker hears it", at, str(shown.get("url", ""))
        if row is None:
            return "not in the air, or not heard there", None, ""
        spot = (float(row["lat"]), float(row["lon"])) if isinstance(row.get("lat"), (int, float)) and isinstance(row.get("lon"), (int, float)) else None
        said = ["on the ground"] if row.get("on_ground") else [f"{row['altitude_m']:,.0f} m up"] if isinstance(row.get("altitude_m"), (int, float)) else []
        if isinstance(row.get("speed_mps"), (int, float)) and not row.get("on_ground"):
            said.append(f"{row['speed_mps'] * 3.6:,.0f} km/h")
        if spot:
            said.append(f"at {spot[0]:.2f}, {spot[1]:.2f}")
            # One that only its military source hears is followed as that, and on that layer: it says itself which it is.
            kind = str(((data.get("view") or {}).get("follow") or {}).get("kind") or "aircraft")
            _, shown = self.call("show_in_gods_eye_view", {"camera": {"lat": spot[0], "lon": spot[1], "altitude_m": 40000, "pitch_deg": -60}, "layers": ["military" if kind == "military_aircraft" else "flights"], "follow": {"kind": kind, "id": code.lower()}})
            return ", ".join(said), spot, str(shown.get("url", ""))
        return ", ".join(said) or words[:100], None, ""

    def around(self, lat: float, lon: float) -> dict[str, str]:
        """What the globe's sources say of a spot: how high it lies, what it belongs to, and what is named nearby.
        Whatever is not answered is left out: the two map questions are answered only where the person has set up a map
        server of their own for it (OVERPASS_UPSTREAMS in its environment), which is that project's rule."""
        out: dict[str, str] = {}
        for label, tool, arguments in (("Height", "get_terrain_height", {"points": [{"lat": lat, "lon": lon}]}),
                                       ("Belongs to", "get_map_features", {"location": {"lat": lat, "lon": lon}, "kind": "administrative_areas", "limit": 8}),
                                       ("Named nearby", "get_map_features", {"location": {"lat": lat, "lon": lon}, "kind": "named_places", "limit": 8})):
            try:
                words, data = self.call(tool, arguments)
            except GlobeError as error:
                log.info("The globe has nothing on %s: %s", label, error)
                continue
            said = _said(label, words, data)
            if said:
                out[label] = said
        return out


def _said(label: str, words: str, data: dict) -> str:
    """A tool's answer as a few words for a table."""
    if label == "Height":
        rows = data.get("points") or data.get("heights") or data.get("results") or []
        first = rows[0] if rows and isinstance(rows[0], dict) else {}
        metres = next((first[k] for k in ("height_m", "elevation_m", "orthometric_m", "msl_m", "height") if isinstance(first.get(k), (int, float))), None)
        return f"{round(metres):,} m above the sea" if metres is not None else ""
    rows = next((v for v in data.values() if isinstance(v, list) and v and isinstance(v[0], dict)), [])
    names = list(dict.fromkeys(str(r.get("name") or r.get("title") or "").strip() for r in rows))
    return ", ".join(n for n in names if n)[:160]


# -- for another program: Consilium
def consilium_file() -> Path:
    """Where Consilium keeps its list of tool servers (its docs/MCP.md)."""
    name = "io.github.ag3nt47.consilium"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / name / "mcp.json"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / name / "mcp.json"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / name / "mcp.json"


def consilium_entry() -> dict:
    """The entry for Consilium's file. It starts this module, which serves the tools and starts the globe when it must."""
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe" and (python.parent / "python.exe").is_file():
        python = python.parent / "python.exe"       # it talks over its output, which the windowless one has none of
    env = {name: os.environ[name] for name in ("AURELIA_HOME", "AURELIA_STORE") if os.environ.get(name)}
    return {"command": str(python), "args": ["-m", "aurelia.mind.globe", "mcp"], **({"env": env} if env else {})}


def add_to_consilium(path: Optional[Path] = None) -> Path:
    """Writes the entry into Consilium's file, beside what is there. Consilium keeps a new server switched off until the
    person switches it on in its settings, and asks before every call."""
    path = path or consilium_file()
    held: dict = {}
    if path.is_file():
        try:
            held = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as error:
            raise GlobeError("Consilium's servers file cannot be read as it is, so I did not touch it.") from error
        if not isinstance(held, dict) or not isinstance(held.get("mcpServers", {}), dict):
            raise GlobeError("Consilium's servers file is not built as I expect, so I did not touch it.")
        shutil.copyfile(path, path.with_name("mcp.json.before-aurelia"))
    held.setdefault("mcpServers", {})["gods-eye-view"] = consilium_entry()
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name("mcp.json.part")
    part.write_text(json.dumps(held, indent=2) + "\n", encoding="utf-8")
    if os.name != "nt":
        part.chmod(0o600)
    part.replace(path)
    return path


def serve() -> int:
    """Its tool server on this program's input and output, with the globe started if it is not running."""
    if not installed():
        print(f"{NAME} is not installed. Ask Aurelia to get it: \"get the globe\".", file=sys.stderr)
        return 1
    globe = Globe()
    try:
        port = globe.start()
        runs = node()
        return subprocess.call([str(runs), str(where() / "server" / "mcp" / "stdio.js"), "--api-base", f"http://localhost:{port}"], cwd=where(), env=_clean())
    except GlobeError as error:
        print(str(error), file=sys.stderr)
        return 1
    finally:
        globe.stop()


if __name__ == "__main__":
    if sys.argv[1:] == ["mcp"]:
        sys.exit(serve())
    if sys.argv[1:] == ["install"]:
        print(install(lambda step: print("Getting", step, flush=True)))
        sys.exit(0)
    print("usage: python -m aurelia.mind.globe mcp|install", file=sys.stderr)
    sys.exit(2)
