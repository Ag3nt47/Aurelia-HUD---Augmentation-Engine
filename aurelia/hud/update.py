"""Aurelia keeps herself up to date, in the way Consilium does.

GitHub is asked now and then whether there is something newer. It is fetched and checked in the
background. When nothing is going on, or when the person says so, it takes the place of the running
version: Aurelia ends, a small helper swaps the two and starts the new one, and puts the old one back
if the new one does not come up (``update_helper``).

There are two ways in, by how she was installed:

- a clone of the repository follows its own branch on GitHub, forward only. Changes the person made
  in the folder are never touched: with any, she only says that there is something newer;
- a package follows the releases. Only a wheel from this project's own releases is taken, and only
  when its SHA-256 is the one GitHub publishes for it.

Nothing is sent but the question itself.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import tomllib
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QTimer, Signal

from .. import __version__, quiet
from ..mind.fetch import Offline, may_ask
from . import update_helper

log = logging.getLogger("aurelia.hud")
REPO = "Ag3nt47/Aurelia-HUD---Augmentation-Engine"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
FILES = f"https://github.com/{REPO}/releases/download/"
MAIN = f"https://raw.githubusercontent.com/{REPO}/main/pyproject.toml"
EVERY_S = 30 * 60
EXPECTED_S = 5 * 60              # while main has a newer version than the newest release, whose files are being made: as Consilium does it
QUIET_S = 30.0                  # nothing going on for this long before she restarts by herself
MOST_BYTES = 200_000_000
PATIENCE_S = 90
PACKAGE = Path(__file__).resolve().parents[1]
_HIDDEN = {"creationflags": 0x08000000} if sys.platform == "win32" else {}


class UpdateError(Exception):
    """In words for the person."""


@dataclass
class Ready:
    """A newer version that has been fetched and checked."""

    version: str
    kind: str                       # git, package
    old: str = ""
    new: str = ""
    staged: str = ""
    needs: list[str] = field(default_factory=list)
    news: list[str] = field(default_factory=list)


def again() -> list[str]:
    """What starts her again with the same words."""
    words = [word for word in sys.argv[1:] if word != "--assistant"]
    if sys.platform == "win32" and "--here" not in words:
        return [sys.executable, "-m", "aurelia.keeper", *words]
    return [sys.executable, "-m", "aurelia.spatial", "--assistant", *words]


def numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version.split("+")[0])[:3])


# -- a clone -----------------------------------------------------------------------------------------------
class Clone:
    def __init__(self, repo: Path) -> None:
        self.repo = repo

    @staticmethod
    def here() -> Optional["Clone"]:
        repo = PACKAGE.parent
        return Clone(repo) if (repo / ".git").exists() and (repo / "pyproject.toml").exists() and shutil.which("git") else None

    def git(self, *words: str, timeout: float = 60) -> str:
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "LC_ALL": "C"}
        try:
            done = subprocess.run(["git", "-C", str(self.repo), *words], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env, stdin=subprocess.DEVNULL, **_HIDDEN)
        except subprocess.TimeoutExpired:
            raise UpdateError("GitHub did not answer in time.") from None
        if done.returncode:
            log.info("git %s: %s", words[0], done.stderr.strip()[-400:])
            raise UpdateError("GitHub could not be asked." if words[0] == "fetch" else "The folder Aurelia runs from could not be read.")
        return done.stdout.strip()

    def version(self) -> str:
        return f"{__version__} ({self.git('rev-parse', '--short', 'HEAD')})"

    def look(self, on_download: Callable[[str], None]) -> Optional[Ready]:
        try:
            remote, branch = self.git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}").split("/", 1)
        except (UpdateError, ValueError):
            raise UpdateError("This folder follows no branch on GitHub, so there is nothing to compare with.") from None
        self.git("fetch", "--quiet", "--no-tags", remote, f"+refs/heads/{branch}:refs/remotes/{remote}/{branch}", timeout=300)
        old, new = self.git("rev-parse", "HEAD"), self.git("rev-parse", f"{remote}/{branch}")
        if old == new or self._within(new, old):
            return None
        text = self.git("show", f"{new}:pyproject.toml")
        version = f"{_project(text).get('version', '?')} ({new[:7]})"
        on_download(version)            # by now it is here: a fetch brings the whole of it, checked by its hashes
        if not self._within(old, new):
            raise UpdateError(f"{version} is on GitHub, but this folder has commits of its own. Bring the two together with git.")
        if self.git("status", "--porcelain", "--untracked-files=no"):
            raise UpdateError(f"{version} is on GitHub, but files here were changed by hand, so I leave them alone.")
        news = self.git("log", "--format=%s", "--no-merges", "-8", f"{old}..{new}").splitlines()
        return Ready(version, "git", old, new, needs=needed(_project(text)), news=news)

    def _within(self, older: str, newer: str) -> bool:
        return subprocess.run(["git", "-C", str(self.repo), "merge-base", "--is-ancestor", older, newer], capture_output=True, timeout=60, **_HIDDEN).returncode == 0


def _project(text: str) -> dict[str, Any]:
    try:
        return tomllib.loads(text).get("project", {})
    except tomllib.TOMLDecodeError:
        raise UpdateError("The newer version cannot be read, so I leave it.") from None


def needed(project: dict[str, Any]) -> list[str]:
    """The packages a version asks for that are not here yet."""
    return _missing([*project.get("dependencies", ()), *project.get("optional-dependencies", {}).get("assistant", ())])


def _missing(wanted: list[str]) -> list[str]:
    try:
        from packaging.requirements import Requirement
    except ImportError:
        try:
            from pip._vendor.packaging.requirements import Requirement
        except ImportError:
            return []
    out = []
    for text in wanted:
        need = Requirement(text)
        if need.marker is not None and not need.marker.evaluate({"extra": "assistant"}):
            continue
        try:
            if need.specifier.contains(importlib.metadata.version(need.name), prereleases=True):
                continue
        except importlib.metadata.PackageNotFoundError:
            pass
        out.append(f"{need.name}{f'[{chr(44).join(sorted(need.extras))}]' if need.extras else ''}{need.specifier}")
    return out


# -- a package ------------------------------------------------------------------------------------------------
class Package:
    def __init__(self, folder: Path, *, api: str = API, files: str = FILES, fetch: Optional[Callable[[str, Path], str]] = None) -> None:
        self.folder, self._api, self._files = folder, api, files
        self._etag, self._last = "", None
        self.expected = ""              # a version that is on main and not released yet
        self.on_stage: Callable[[str, float], None] = lambda state, part: None

    def version(self) -> str:
        return __version__

    def look(self, on_download: Callable[[str], None]) -> Optional[Ready]:
        import httpx
        try:
            with httpx.Client(timeout=15, follow_redirects=True, headers={"User-Agent": "Aurelia-HUD", "Accept": "application/vnd.github+json"}) as web:
                reply = web.get(self._api, headers={"If-None-Match": self._etag} if self._etag else {})
                if reply.status_code == 404:
                    return None        # nothing has been released yet
                if reply.status_code != 304:
                    reply.raise_for_status()
                    self._etag, self._last = reply.headers.get("etag", ""), reply.json()
                found = self._last or {}
                version = str(found.get("tag_name", "")).lstrip("vV")
                self.expected = self._on_main(web, version)
                if not re.fullmatch(r"\d+(\.\d+){1,2}", version) or numbers(version) <= numbers(__version__):
                    return None
                wheel = next((a for a in found.get("assets", ()) if re.fullmatch(r"aurelia_hud-[\w.]+-py3-none-any\.whl", str(a.get("name", "")))), None)
                if wheel is None:
                    return None        # its files are still being made
                url, digest = str(wheel.get("browser_download_url", "")), str(wheel.get("digest") or "")
                rest = url.removeprefix(self._files)
                if rest == url or ".." in rest or rest.count("/") != 1 or "?" in rest or "#" in rest:
                    raise UpdateError("The update's address is not one of Aurelia's own releases, so I leave it.")
                if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
                    raise UpdateError("GitHub gives no checksum for this update, so I leave it.")
                staged = self.folder / "update" / "next"
                stamp = self.folder / "update" / "next.version"
                news = [line.lstrip("-* ").strip() for line in str(found.get("body") or "").splitlines() if line.strip().startswith(("-", "*"))][:8]
                if not (staged.is_dir() and stamp.is_file() and stamp.read_text() == f"{version} {digest}"):
                    on_download(version)
                    self._stage(web, url, digest, staged)
                    stamp.write_text(f"{version} {digest}")
        except (httpx.HTTPError, ValueError) as error:
            log.info("The releases could not be read: %s", error)
            raise UpdateError("GitHub could not be asked.") from None
        return Ready(version, "package", staged=str(staged), needs=self._needs(staged), news=news)

    @staticmethod
    def _on_main(web, released: str) -> str:
        """The version main has, when it is newer than the newest release and than this one: its files are being made just now."""
        try:
            text = web.get(MAIN).raise_for_status().text
            version = str(_project(text).get("version", ""))
        except Exception:
            return ""                   # that is only for knowing it sooner
        ahead = re.fullmatch(r"\d+(\.\d+){1,2}", version) and numbers(version) > max(numbers(__version__), numbers(released) if re.fullmatch(r"\d+(\.\d+){1,2}", released) else (0,))
        return version if ahead else ""

    def _stage(self, web, url: str, digest: str, staged: Path) -> None:
        folder = staged.parent
        folder.mkdir(parents=True, exist_ok=True)
        wheel, seen, size = folder / "next.whl", hashlib.sha256(), 0
        with web.stream("GET", url) as reply, open(wheel, "wb") as out:
            reply.raise_for_status()
            whole = int(reply.headers.get("content-length") or 0)
            for piece in reply.iter_bytes():
                may_ask()
                size += len(piece)
                if size > MOST_BYTES:
                    raise UpdateError("The update is far larger than it should be, so I leave it.")
                seen.update(piece)
                out.write(piece)
                if whole:
                    self.on_stage("downloading", min(1.0, size / whole))
        self.on_stage("verifying", 1.0)
        if f"sha256:{seen.hexdigest()}" != digest:
            wheel.unlink()
            raise UpdateError("The update did not arrive as GitHub published it, so I threw it away.")
        draft = folder / "unpacking"
        shutil.rmtree(draft, ignore_errors=True)
        with zipfile.ZipFile(wheel) as archive:
            names = [n for n in archive.namelist() if not n.endswith("/")]
            if any(n.startswith(("/", "\\")) or ".." in n.replace("\\", "/").split("/") or ":" in n for n in names) or "aurelia/__init__.py" not in names:
                raise UpdateError("The update is not a package of Aurelia, so I leave it.")
            archive.extractall(draft)
        wheel.unlink()
        shutil.rmtree(staged, ignore_errors=True)
        # What it needs is kept beside it: the folder that is swapped in holds the program only.
        info = next(iter(draft.glob("*.dist-info/METADATA")), None)
        (folder / "next.needs").write_text(info.read_text(encoding="utf-8") if info else "", encoding="utf-8")
        os.replace(draft / "aurelia", staged)
        shutil.rmtree(draft, ignore_errors=True)

    @staticmethod
    def _needs(staged: Path) -> list[str]:
        try:
            text = (staged.parent / "next.needs").read_text(encoding="utf-8")
        except OSError:
            return []
        wanted = [line[len("Requires-Dist: "):] for line in text.split("\n\n")[0].splitlines() if line.startswith("Requires-Dist: ")]
        return _missing([w for w in wanted if "extra ==" not in w or re.search(r"extra == ['\"]assistant['\"]", w)])


# -- the whole of it ----------------------------------------------------------------------------------------------
class Updater(QObject):
    """``idle`` says whether nothing is going on, or in words what is. ``quit`` ends Aurelia so that the helper can go to work."""

    changed = Signal()
    told = Signal(str)
    _stage = Signal(str, float)
    _done = Signal(object, str, bool)
    _downloading = Signal(str)

    def __init__(self, parent: QObject, folder: Path, *, idle: Callable[[], Any], quit: Callable[[], None], automatic: bool = True, start: Optional[list[str]] = None,
                 source: Any = None, every_s: float = EVERY_S, quiet_s: float = QUIET_S) -> None:
        super().__init__(parent)
        self.folder, self._idle, self._quit, self.automatic = folder, idle, quit, automatic
        self._start = start or again()
        self._every, self._quiet = every_s, quiet_s
        self.source = source or Clone.here() or Package(folder)
        self.state, self.version, self.why = "idle", "", ""       # idle, checking, downloading, ready, blocked, installing
        self.ready: Optional[Ready] = None
        self._quiet_since: Optional[float] = None
        self._said_busy: Optional[str] = None
        self._told_of = ""
        self._through = False           # the button was pressed: find it, check it, put it in, start again
        self.part, self.looked = 0.0, 0.0       # how much of the download is here; when GitHub last answered
        self.source.on_stage = self._stage.emit
        self._stage.connect(self._on_stage)
        self._done.connect(self._on_done)
        self._downloading.connect(self._on_downloading)     # a method, so that it runs on this object's thread and not the worker's
        self._timer = QTimer(self)
        self._timer.setInterval(int(every_s * 1000))
        self._timer.timeout.connect(self.check)
        self._watch = QTimer(self)
        self._watch.setInterval(int(min(5.0, quiet_s / 3 + 0.05) * 1000))
        self._watch.timeout.connect(self._when_quiet)

    def begin(self, first_s: float = 20.0) -> None:
        self._after()
        self._timer.start()
        self._watch.start()
        QTimer.singleShot(int(first_s * 1000), self, self.check)

    def words(self) -> str:
        """What its line in the menu says."""
        return {"checking": "Checking GitHub…", "downloading": f"Downloading {self.version}…", "verifying": f"Verifying {self.version}…", "ready": f"Update now · {self.version}", "blocked": self.why or "Check for update",
                "installing": "Updating…"}.get(self.state, "Check for update")

    def more(self) -> str:
        """The line under the button."""
        expected = getattr(self.source, "expected", "")
        at = time.strftime("%H:%M", time.localtime(self.looked)) if self.looked else ""
        by_itself = "I put updates in by myself when nothing is going on." if self.automatic else "Updates wait for this button."
        return {"checking": "Asking GitHub for a newer version.", "downloading": f"{self.part:.0%} of version {self.version}." if self.part else f"Version {self.version} is on its way.",
                "verifying": "Comparing it with the checksum GitHub published.", "ready": f"Version {self.version} is here and checked. This puts it in and starts me again.",
                "blocked": self.why, "installing": "I am back in a few seconds."}.get(self.state) or (
                f"Version {expected} is being built. I look again every five minutes." if expected else f"This is the newest version. Checked at {at}. {by_itself}" if at else by_itself)

    def go(self) -> None:
        """The button in the quick menu: all of it in one press, to the restart."""
        self._through = True
        if self.state == "ready":
            self._put_in()
        elif self.state in ("idle", "blocked"):
            self.check(asked=True)

    def _put_in(self) -> None:
        self._through = False
        self.told.emit(f"Updating to {self.version}. Back in a moment.")
        QTimer.singleShot(1200, self, self.install)         # so that it is seen

    def _on_stage(self, state: str, part: float) -> None:
        if self.state in ("checking", "downloading", "verifying") and (state != self.state or int(part * 50) != int(self.part * 50)):
            self.part = part
            self._to(state)

    def _to(self, state: str, version: str = "") -> None:
        self.state, self.version = state, version or self.version
        self.changed.emit()

    def _on_downloading(self, version: str) -> None:
        self._to("downloading", version)

    def press(self) -> None:
        """The one button: looks for an update, or puts in the one that is there."""
        if self.state == "ready":
            self.install()
        elif self.state in ("idle", "blocked"):
            self.check(asked=True)

    # -- looking ----------------------------------------------------------------------------------------
    def check(self, asked: bool = False) -> None:
        if self.state not in ("idle", "blocked", "ready") or self.state == "ready" and asked:
            return
        if self.state != "ready":
            self._to("checking")

        def work() -> None:
            try:
                may_ask()
                found = self.source.look(self._downloading.emit)
                self._done.emit(found, "", asked)
            except Offline:
                self._done.emit(None, "I work offline, so I look for no update.", asked)
            except UpdateError as error:
                self._done.emit(None, str(error), asked)
            except Exception:
                log.exception("Looking for an update failed")
                self._done.emit(None, "Looking for an update failed. It is in the log.", asked)
        quiet.start(threading.Thread(target=work, name="aurelia-update", daemon=True))

    def _on_done(self, found: Optional[Ready], trouble: str, asked: bool) -> None:
        self.why, self.part = trouble, 0.0
        self.looked = self.looked if trouble else time.time()
        self._timer.setInterval(int((min(EXPECTED_S, self._every) if getattr(self.source, "expected", "") else self._every) * 1000))
        if found:
            self.ready = found
            self._to("ready", found.version)
            if self._through:
                self._told_of = found.version
                self._put_in()
            elif found.version != self._told_of:
                self._told_of = found.version
                if asked or not self.automatic or found.version == self._failed():
                    self.told.emit(f"Version {found.version} is here. Say update now, or use the menu.")
        elif self.ready and trouble:
            self._to("ready")           # could not be asked just now; what was fetched is still good
        else:
            self.ready = None
            self._to("blocked" if trouble else "idle")
            asked, self._through = asked or self._through, False
            if asked:
                self.told.emit(trouble or f"This is the newest version, {self.source.version()}.")

    def _busy(self) -> str:
        idle = self._idle()
        return idle if isinstance(idle, str) else "" if idle else "something is going on"

    # -- putting it in --------------------------------------------------------------------------------------
    def _when_quiet(self) -> None:
        if self.state != "ready" or not self.automatic or self.ready.version == self._failed():
            self._quiet_since = None
            return
        now = time.monotonic()
        busy = self._busy()
        if busy != self._said_busy:
            self._said_busy = busy
            log.info("Version %s waits: %s", self.ready.version, busy or "nothing is going on; soon")
        if busy:
            self._quiet_since = None
            return
        self._quiet_since = self._quiet_since or now
        if now - self._quiet_since >= self._quiet:
            self.install()

    def _failed(self) -> str:
        """The version that did not come up last time. It is not tried again by itself."""
        try:
            return (self.folder / "update" / "failed").read_text(encoding="utf-8")
        except OSError:
            return ""

    def install(self) -> bool:
        ready = self.ready
        if ready is None or self.state != "ready":
            return False
        folder = self.folder / "update"
        folder.mkdir(parents=True, exist_ok=True)
        previous = folder / "previous"
        shutil.rmtree(previous, ignore_errors=True)
        plan = {"pid": os.getpid(), "kind": ready.kind, "version": ready.version, "news": ready.news, "needs": ready.needs, "python": sys.executable, "patience": PATIENCE_S,
                "old": ready.old, "new": ready.new, "repo": str(PACKAGE.parent) if not isinstance(self.source, Clone) else str(self.source.repo),
                "package": str(PACKAGE), "next": ready.staged, "previous": str(previous), "start": self._start, "folder": os.getcwd(),
                "log": str(folder / "start.log"), "result": str(folder / "result.json")}
        (folder / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        (folder / "start.log").unlink(missing_ok=True)
        helper = folder / "helper.py"
        shutil.copyfile(update_helper.__file__, helper)
        env = {name: value for name, value in os.environ.items() if name not in ("AURELIA_RECEIPT", "AURELIA_KEPT", "AURELIA_FELL")}
        try:
            subprocess.Popen([sys.executable, "-I", str(helper), str(folder / "plan.json")], cwd=str(folder), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **update_helper.APART)
        except OSError as error:
            log.warning("The update could not begin: %s", error)
            self.why = "The update could not begin."
            self._to("blocked")
            return False
        self._to("installing")
        QTimer.singleShot(400, self, self._quit)
        return True

    # -- afterwards --------------------------------------------------------------------------------------------
    def _after(self) -> None:
        """Tells the helper that this version runs, and the person how it went."""
        receipt = os.environ.pop("AURELIA_RECEIPT", "")
        folder = self.folder / "update"
        if receipt:
            Path(receipt).write_text("running", encoding="utf-8")
        try:
            result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
            (folder / "result.json").unlink()
        except (OSError, ValueError):
            return
        if result.get("went") == "installed":
            (folder / "failed").unlink(missing_ok=True)
            news = [str(line) for line in result.get("news", ()) if line]
            self.told.emit(f"I am up to date: {result['version']}." + (f" New: {news[0].rstrip('.')}." if news else ""))
        elif result.get("went") == "undone":
            log.warning("The update was undone: %s", result.get("why"))
            (folder / "failed").write_text(str(result.get("version", "")), encoding="utf-8")
            self.told.emit(f"Version {result.get('version')} did not start, so I put the old one back. The reason is in the log.")
