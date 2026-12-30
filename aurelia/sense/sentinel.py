"""The edges of this computer: who goes out to the internet, what is open to the network, who has the microphone or the camera,
sign-ins from outside that failed, and what starts with the computer. It only looks. What is new is told as a fact, with what
it rests on and what is not known; nothing is judged, blocked or changed.

New means new to this computer: which programs go out and to which ports is learned over the first days and kept in one small
file. No page, name or content is seen, only which program holds a line to which address."""

from __future__ import annotations

import glob
import hashlib
import ipaddress
import json
import logging
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from ..mind.habits import DAYS_NEEDED, write_whole
from . import calls
from .privacy import redact
from .programs import plain

log = logging.getLogger("aurelia.sense")

#: Where programs commonly go: the web, names, time, mail, chat, remote desktops, calls, updates, git and version control.
COMMON = {21, 22, 25, 43, 53, 80, 110, 123, 143, 443, 465, 587, 853, 873, 989, 990, 993, 995, 1883, 1935, 3389, 3478, 3479, 4070, 5222, 5223, 5228, 5229, 5230, 5349, 5938, 8080, 8443, 8883, 9418, 27017, 27018, 27019, 27020}
SERVES = {21: "file transfer", 22: "SSH", 80: "a web server", 135: "Windows' own calls", 139: "file sharing", 443: "a web server", 445: "file sharing", 631: "printing", 1433: "a database", 3000: "a web server",
          3306: "a database", 3389: "remote desktop", 5000: "a web server", 5357: "device discovery", 5432: "a database", 5900: "a shared screen", 6379: "a database", 8000: "a web server", 8080: "a web server", 11434: "a language model"}
CHANCE = 32768              # above it systems hand out ports by chance: the number says nothing
MANY_PORTS = 8              # a program that used so many odd ports uses any: games, calls, file sharing between people
KEPT = 400                  # programs remembered
LOGINS_S, LOGINS_MANY = 600.0, 3
_HIDDEN = {"creationflags": 0x08000000} if sys.platform == "win32" else {}


@dataclass(frozen=True)
class Finding:
    """One thing that is new or unusual, as it is told."""
    key: str
    what: str                               # the sentence
    evidence: tuple[tuple[str, str], ...] = ()
    unknown: str = ""                       # what cannot be told from here
    raised: bool = False                    # worth more than a glance
    at: float = 0.0
    step: tuple[str, str] = ("", "")        # an order that helps, and what it is about
    ask: str = ""                           # the question that offers it
    lasts: bool = False                     # it goes on, and is over by itself; otherwise it happened once
    more: bool = False                      # more of what was told already today: it takes the place of that, without a new line


@dataclass
class State:
    """What stands at the edges now."""
    out: dict[str, set[str]] = field(default_factory=dict)          # program -> the addresses it holds a line to, on the internet
    near: int = 0                                                   # lines within the person's own network
    listening: list[tuple[str, int]] = field(default_factory=list)  # (program, port), open to the network
    nameless: bool = False                                          # some lines belong to programs that cannot be named without more rights
    microphone: Optional[list[str]] = None                          # None: cannot be known here
    camera: Optional[list[str]] = None
    failed: int = 0                                                 # sign-ins from outside that failed, since the last day began
    logins: str = "not looked at yet"                               # why it is not known, or empty
    starts: Optional[list[tuple[str, str]]] = None                  # (its name, where it is entered)


# -- lines ---------------------------------------------------------------------------------------------------------

def where(address: str) -> str:
    """``here``, ``near`` (the person's own network) or ``out``."""
    try:
        ip: Any = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return "here"
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return "here" if ip.is_loopback else "out" if ip.is_global else "near"


#: Folders that get another name at every start or build: AppImages, unpacked one-file programs, Nix and Guix, long sums, and random identifiers.
_PASSING = re.compile(r"(?<=[\\/]\.mount_)(?P<mount>[^\\/]*?)[A-Za-z0-9]{6}(?=[\\/]|$)|(?<=[\\/]_MEI)[A-Za-z0-9]+(?=[\\/]|$)|(?<=/store/)[a-z0-9]{32}(?=-)|"
                      r"(?<=[\\/])\{?[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}?(?=[\\/]|$)|(?<=[\\/])[0-9a-f]{32,64}(?=[\\/]|$)")


def _steady(path: str) -> str:
    """A path without what is made up anew each time."""
    return _PASSING.sub(lambda found: found["mount"] or "", path)


def fold(path: str) -> str:
    """A program's folder without its version and without a name by chance, so that an update or another start is no other program."""
    return re.sub(r"\d+(?:[._]\d+)*", "#", _steady(re.sub(r"[\\/][^\\/]*$", "", path))).lower()


def _known_as(name: str, path: str) -> str:
    return f"{name.lower()}|{hashlib.sha256(fold(path).encode()).hexdigest()[:8] if path else ''}"


class Lines:
    """The connections there are, with the program that holds each."""

    def __init__(self, system: Any, own: Callable[[], Iterable[int]] = tuple) -> None:
        self.system, self.own = system, own
        self._who: dict[int, tuple[str, str]] = {}

    def who(self, pid: Optional[int]) -> tuple[str, str]:
        """Its name and its file; empty where the system does not say."""
        if not pid:
            return "", ""
        if pid not in self._who:
            try:
                process = self.system.Process(pid)
                name = plain(process.name())
                try:
                    path = str(process.exe() or "")
                except (self.system.Error, OSError):
                    path = ""
                self._who[pid] = name, path
            except (self.system.Error, OSError):
                return "", ""
        return self._who[pid]

    def read(self) -> tuple[list[tuple[int, str, int]], list[tuple[int, str, int]]]:
        """(process, address, port) of what goes out, and of what listens to more than this computer."""
        held = self.system.net_connections("tcp")
        serving = {one.laddr.port for one in held if one.status == "LISTEN" and one.laddr}
        mine = set(self.own())
        out, listens = [], []
        for one in held:
            if one.pid in mine or not one.laddr:
                continue
            if one.status == "LISTEN":
                if where(one.laddr.ip) != "here":
                    listens.append((one.pid or 0, one.laddr.ip, one.laddr.port))
            elif one.status in ("ESTABLISHED", "SYN_SENT") and one.raddr and one.laddr.port not in serving and where(one.raddr.ip) != "here":
                out.append((one.pid or 0, one.raddr.ip, one.raddr.port))
        there = {one.pid for one in held}
        self._who = {pid: known for pid, known in self._who.items() if pid in there}
        return out, listens


# -- microphone and camera -----------------------------------------------------------------------------------------------

class Devices:
    """Which programs have the microphone and the camera. Neither is ever opened here."""

    def __init__(self, own: Callable[[], Iterable[int]] = tuple, sound: Path = Path("/proc/asound"), dev: Path = Path("/dev"), proc: Path = Path("/proc"),
                 module: Path = Path("/sys/module/uvcvideo/refcnt"), ask: Optional[Callable[[list[str]], str]] = None) -> None:
        self.own, self.sound, self.dev, self.proc, self.module = own, sound, dev, proc, module
        self._ask = ask or _asked

    def read(self) -> tuple[Optional[list[str]], Optional[list[str]]]:
        if sys.platform == "win32":
            return calls.using(calls._entries(), talk=False), calls.using(calls._entries(calls.CAMERA), talk=False)
        if sys.platform.startswith("linux"):
            return self.microphone(), self.camera()
        return None, None

    def microphone(self) -> Optional[list[str]]:
        """Linux: the sound card says whether it records, at no cost. Only when it does, the sound server is asked for whom."""
        if not self.sound.exists():
            return None
        holder = 0
        for status in self.sound.glob("card*/pcm*c/sub*/status"):
            try:
                said = status.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if "RUNNING" in said:
                holder = int(found.group(1)) if (found := re.search(r"owner_pid\s*:\s*(\d+)", said)) else -1
                break
        if not holder:
            return []
        listed = self._ask(["pactl", "list", "source-outputs"])
        if listed:
            inner = {line.split("\t")[0] for line in self._ask(["pactl", "list", "short", "sources"]).splitlines() if ".monitor" in line}     # what the computer plays, not what it hears
            names, mine = [], {str(pid) for pid in self.own()}
            for block in re.split(r"\n(?=\S)", listed):
                told = {key: found.group(1) if (found := re.search(rf"{key} = \"([^\"]*)\"", block)) else "" for key in (r"application\.name", r"application\.process\.id", r"application\.process\.binary")}
                source = found.group(1) if (found := re.search(r"^\s*Source: (\d+)", block, re.MULTILINE)) else ""
                name = plain(told[r"application\.name"] or told[r"application\.process\.binary"])
                if source and source not in inner and "Corked: yes" not in block and told[r"application\.process\.id"] not in mine and name not in names:
                    names.append(name or "A program without a name")
            return names
        if holder in set(self.own()):
            return []
        return [_name_of(self.proc, holder) or "A program I cannot name"]

    def camera(self) -> Optional[list[str]]:
        """Linux: who has a video device open. Only this user's own programs can be named."""
        if not any(self.dev.glob("video*")):
            return []
        try:
            if int(self.module.read_text()) == 0:       # the camera's driver is in use by nobody
                return []
        except (OSError, ValueError):
            pass
        names, mine, video = [], set(self.own()), f"{self.dev}/video"
        for entry in self.proc.glob("[0-9]*"):
            if int(entry.name) in mine:
                continue
            try:
                held = any(os.readlink(one.path).startswith(video) for one in os.scandir(entry / "fd"))
            except OSError:
                continue
            if held and (name := _name_of(self.proc, int(entry.name))) and name not in names:
                names.append(name)
        return names


def _name_of(proc: Path, pid: int) -> str:
    try:
        return plain((proc / str(pid) / "comm").read_text(encoding="utf-8", errors="replace").strip())
    except OSError:
        return ""


def _asked(command: list[str], seconds: float = 8.0) -> str:
    """What a command that only looks answers; nothing where there is no such command."""
    return _run(command, seconds)[1]


def _run(command: list[str], seconds: float = 8.0) -> tuple[int, str]:
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=seconds, env={**os.environ, "LC_ALL": "C"}, **_HIDDEN)
    except (OSError, subprocess.SubprocessError):
        return -1, ""
    return done.returncode, done.stdout.decode("utf-8", "replace")


# -- sign-ins that failed --------------------------------------------------------------------------------------------------

#: The address is the last one of the line: whoever tries chooses the name before it, and may write anything there.
_FAILED = re.compile(r"Failed (?:password|publickey|keyboard-interactive\S*|none) for .* from (\S+) port \d+(?: ssh2)?(?::.*)?\]?$")


def failed_in(text: str) -> list[str]:
    """The addresses of the failed sign-ins in a log. Not the names that were tried: people type a password there by mistake."""
    out = []
    for line in text.splitlines():
        if ("sshd" in line or line.startswith("Failed")) and (found := _FAILED.search(line.rstrip())) is not None:
            again = re.search(r"message repeated (\d{1,3}) times", line)
            out += [found.group(1)[:60]] * (int(again.group(1)) if again else 1)
    return out


def failed_in_windows(xml: str) -> list[str]:
    """From the security log: sign-ins over the network or a remote desktop. A slip at the person's own keyboard is no news."""
    out = []
    for event in re.findall(r"<Event\b.*?</Event>", xml, re.DOTALL):
        told = dict(re.findall(r"<Data Name=['\"](\w+)['\"]>([^<]*)</Data>", event))
        if told.get("LogonType") in ("3", "10"):
            out.append(told.get("IpAddress", "").strip("- ")[:60] or "an address that is not given")
    return out


class Logins:
    """New failures since it was last asked, or why they cannot be known."""

    FILES = ("/var/log/auth.log", "/var/log/secure")

    def __init__(self, run: Callable[[list[str]], tuple[int, str]] = _run, files: Iterable[str] = FILES, platform: str = sys.platform, journals: Optional[Callable[[], bool]] = None) -> None:
        self._run, self.files, self.platform = run, tuple(files), platform
        self._journals = journals or (lambda: any(os.access(path, os.R_OK) for path in glob.glob("/var/log/journal/*/system.journal") + glob.glob("/run/log/journal/*/system.journal")))
        self._never: dict[str, str] = {}        # what is not readable is not asked for again until the next start
        self.place: dict[str, list[int]] = {}   # file -> its number, and how far it was read

    def read(self, since: float, now: float) -> tuple[list[str], str]:
        """(the addresses, one for each failure; why it is not known, or empty)."""
        since = max(since, now - 86400)
        if self.platform == "win32":
            return self._windows(max(1, int((now - since) * 1000)))
        if not self.platform.startswith("linux"):
            return [], "I cannot read this system's log"
        for path in self.files:
            if os.path.exists(path):
                if os.access(path, os.R_OK):
                    return failed_in(self._tail(path)), ""
                return [], "the log of sign-ins is for administrators"
        if not self._journals():
            return [], "the log of sign-ins is for administrators"
        code, text = self._run(["journalctl", "-q", "--no-pager", "-o", "cat", f"--since=@{int(since)}", "-n", "500", "-t", "sshd", "-t", "sshd-session"])
        return (failed_in(text), "") if code == 0 else ([], "the log of sign-ins did not open")

    def _tail(self, path: str) -> str:
        """What was written since the last time; the first time, nothing: what is old is no news."""
        try:
            with open(path, "rb") as handle:
                info = os.fstat(handle.fileno())
                number, read = self.place.get(path, [info.st_ino, info.st_size])
                if number != info.st_ino or read > info.st_size:        # a new file was begun
                    read = 0
                handle.seek(max(read, info.st_size - 262_144))
                raw = handle.read(262_144)
                whole = raw.rfind(b"\n") + 1
                self.place[path] = [info.st_ino, handle.tell() - len(raw) + whole]
                return raw[:whole].decode("utf-8", "replace")
        except OSError:
            return ""

    def _windows(self, past_ms: int) -> tuple[list[str], str]:
        found, reasons = [], []
        within = f"TimeCreated[timediff(@SystemTime) <= {past_ms}]"
        for channel, query, read in (("Security", f"*[System[(EventID=4625) and {within}]]", failed_in_windows),
                                     ("OpenSSH/Operational", f"*[System[{within}]]", lambda xml: failed_in("\n".join(re.findall(r"(Failed [^<\n]*)", xml))))):
            if channel in self._never:
                reasons.append(self._never[channel])
                continue
            code, text = self._run(["wevtutil", "qe", channel, f"/q:{query}", "/f:xml", "/c:200", "/rd:true"])
            if code != 0:
                self._never[channel] = "Windows lets only an administrator read the log of sign-ins" if channel == "Security" else ""
                reasons.append(self._never[channel])
                continue
            found += read(text)
        return found, next((reason for reason in reasons if reason), "")


# -- what starts with the computer --------------------------------------------------------------------------------------------

def starts_here(home: Optional[Path] = None, etc: Path = Path("/etc")) -> Optional[dict[str, tuple[str, str]]]:
    """Every entry: where it stands and its name -> (name, its command). None where it is not known how."""
    if sys.platform == "win32":
        return _starts_windows()
    if not sys.platform.startswith("linux"):
        return None
    config = Path(os.environ.get("XDG_CONFIG_HOME") or (home or Path.home()) / ".config") if home is None else home / ".config"
    found: dict[str, tuple[str, str]] = {}
    for folder, called in ((config / "autostart", "your autostart folder"), (etc / "xdg" / "autostart", "the autostart folder of this computer")):
        for entry in _listed(folder, "*.desktop"):
            try:
                text = entry.read_text(encoding="utf-8", errors="replace")[:8000]
            except OSError:
                continue
            if re.search(r"^(Hidden\s*=\s*true|X-GNOME-Autostart-enabled\s*=\s*false)", text, re.IGNORECASE | re.MULTILINE):
                continue
            name = found_name.group(1) if (found_name := re.search(r"^Name\s*=\s*(.+)$", text, re.MULTILINE)) else entry.stem
            does = found_does.group(1) if (found_does := re.search(r"^Exec\s*=\s*(.+)$", text, re.MULTILINE)) else ""
            found[f"{called}: {entry.name}"] = plain(name), does.strip()
    for folder, called in ((config / "systemd" / "user", "your own services"), (etc / "systemd" / "system", "the services of this computer")):
        for entry in _listed(folder, "*.wants/*"):
            found[f"{called}: {entry.name}"] = plain(entry.name), str(entry)
    return found


def _listed(folder: Path, pattern: str) -> list[Path]:
    try:
        return sorted(folder.glob(pattern))[:300]
    except OSError:
        return []


def _starts_windows() -> dict[str, tuple[str, str]]:
    import winreg
    found: dict[str, tuple[str, str]] = {}
    run = r"Software\Microsoft\Windows\CurrentVersion\Run"
    for root, whose in ((winreg.HKEY_CURRENT_USER, "your entries in the registry"), (winreg.HKEY_LOCAL_MACHINE, "this computer's entries in the registry")):
        for path in (run, run.replace("Software", r"Software\WOW6432Node")):
            try:
                with winreg.OpenKey(root, path) as key:
                    for index in range(winreg.QueryInfoKey(key)[1]):
                        name, value, _ = winreg.EnumValue(key, index)
                        found[f"{whose}: {name}"] = plain(name), str(value)
            except OSError:
                continue
    menu = r"Microsoft\Windows\Start Menu\Programs\Startup"
    for base, called in (("APPDATA", "your startup folder"), ("PROGRAMDATA", "the startup folder of this computer")):
        if os.environ.get(base):
            for entry in _listed(Path(os.environ[base]) / menu, "*"):
                if entry.name.lower() != "desktop.ini":
                    found[f"{called}: {entry.name}"] = plain(entry.stem), str(entry)
    return found


# -- all of it -----------------------------------------------------------------------------------------------------------------

class Sentinel:
    """``look`` does what is due and gives what is new. Each thing has its own pace; one that turns out to take long is asked more seldom."""

    EVERY = {"devices": 6.0, "lines": 15.0, "logins": 300.0, "starts": 300.0}
    SHARE = 0.001           # of the time, at the most, that any one of them may take

    def __init__(self, path: Optional[Path] = None, system: Any = None, own: Callable[[], Iterable[int]] = tuple, logins: Optional[Logins] = None,
                 devices: Optional[Devices] = None, starts: Callable[[], Optional[dict[str, tuple[str, str]]]] = starts_here) -> None:
        if system is None:
            try:
                import psutil as system
            except ImportError:
                system = None
        self.path, self.state = path, State()
        self.lines = Lines(system, own) if system is not None else None
        self.logins, self.devices, self._list_starts = logins or Logins(), devices or Devices(own), starts
        self.cost: dict[str, float] = {}        # what each took the last time, in seconds
        self._due = {name: 0.0 for name in self.EVERY}
        self._failures: list[tuple[float, str]] = []
        self._told_failures = -1e9
        self._odd: dict[str, tuple[int, dict[int, str]]] = {}       # program -> the day, and the ports new for it that were told on it, with an address for each
        self.changed = False
        self._fresh()
        self._read()

    def _fresh(self) -> None:
        self.days: list[int] = []               # on which she watched
        self.goes: dict[str, dict[str, Any]] = {}       # program -> {"ports": [...], "last": day}
        self.serves: dict[str, int] = {}
        self.uses: dict[str, int] = {}          # "microphone zoom" -> the last day
        self.begins: Optional[dict[str, str]] = None    # an entry -> what it does, as a short sum
        self.asked = 0.0                        # when the logs were last read

    @property
    def learning(self) -> bool:
        """The first days: everything is new, so nothing is told."""
        return len(self.days) < DAYS_NEEDED

    def look(self, now: Optional[float] = None, wall: Optional[float] = None, asked: Iterable[str] = ()) -> list[Finding]:
        """``asked``: what is due whatever its pace, since somebody waits for it."""
        now, wall = time.monotonic() if now is None else now, time.time() if wall is None else wall
        today, told = datetime.fromtimestamp(wall).toordinal(), []
        if today not in self.days:
            self.days, self.changed = [*self.days, today][-DAYS_NEEDED:], True
        for name, every in self.EVERY.items():
            if now < self._due[name] and name not in asked:
                continue
            began = time.perf_counter()
            try:
                told += getattr(self, f"_{name}")(wall, today)
            except Exception as error:          # one that cannot be read here must not stop the others
                log.info("The %s could not be read: %s", name, error)
            self.cost[name] = time.perf_counter() - began
            self._due[name] = now + max(every, self.cost[name] / self.SHARE)
        return told

    # -- each of them
    def _lines(self, wall: float, today: int) -> list[Finding]:
        if self.lines is None:
            return []
        out, listens = self.lines.read()
        state, told = State(), []
        new_ports: dict[str, tuple[str, str, dict[int, str]]] = {}
        for pid, address, port in out:
            name, path = self.lines.who(pid)
            if where(address) == "near":
                state.near += 1
                continue
            if not name:
                state.nameless = True
                continue
            state.out.setdefault(name, set()).add(address)
            key = _known_as(name, path)
            known = self.goes.get(key)
            if known is None:
                self.goes[key] = known = {"ports": [], "last": today}
                self.changed = True
                if not self.learning:
                    told.append(Finding(f"out {key}", f"{name} went out to the internet. I had not seen it do that before.", (("Program", name), ("Its file", _short(path)), ("To", f"{address}, port {port}"), ("Seen", _clock(wall))),
                                        "what it sends, and whose address that is", at=wall))
            elif known["last"] != today:
                known["last"], self.changed = today, True
            if port not in COMMON and port not in known["ports"] and len(known["ports"]) < MANY_PORTS:
                known["ports"].append(port)
                self.changed = True
                if not self.learning and not any(one.key == f"out {key}" for one in told):
                    new_ports.setdefault(key, (name, path, {}))[2][port] = address
        self._odd = {key: one for key, one in self._odd.items() if one[0] == today}
        for key, (name, path, fresh) in new_ports.items():          # one finding for a program, however many ports it uses
            before = self._odd.get(key, (today, {}))[1]
            ports = {**before, **fresh}
            self._odd[key] = today, ports
            went = f"port {next(iter(ports))}, which is not a common one and new for it" if len(ports) == 1 else "several ports that are not common ones and new for it"
            told.append(Finding(f"ports {key}", f"{name} went out to {went}.", (("Program", name), ("Its file", _short(path)), ("To", "; ".join(f"{address}, port {port}" for port, address in ports.items())[:300]), ("Seen", _clock(wall))),
                                "what it sends. Games, calls and file sharing use such ports too", at=wall, more=bool(before)))
        for pid, address, port in listens:
            name, path = self.lines.who(pid)
            state.nameless = state.nameless or not name
            if (name, port) not in state.listening:
                state.listening.append((name, port))
            key = f"{_known_as(name, path) if name else '?'} {port if port < CHANCE else 'any'}"
            if key not in self.serves and not self.learning:
                what = f" ({SERVES[port]})" if port in SERVES else ""
                told.append(Finding(f"open {key}", f"{name or 'A program I cannot name'} now listens on port {port}{what}, open to the network.",
                                    (("Program", name or "not visible to me"), ("Its file", _short(path)), ("Listens on", f"{'every address of this computer' if address in ('0.0.0.0', '::') else address}, port {port}"), ("Seen", _clock(wall))),
                                    "whether the firewall lets anybody reach it", at=wall))
            if self.serves.get(key) != today:
                self.serves[key], self.changed = today, True
        state.listening.sort(key=lambda one: one[1])
        self.state.out, self.state.near, self.state.listening, self.state.nameless = state.out, state.near, state.listening, state.nameless
        for kept, last in ((self.goes, lambda key: self.goes[key]["last"]), (self.serves, self.serves.get)):
            while len(kept) > KEPT:
                del kept[min(kept, key=last)]
        return told

    def _devices(self, wall: float, today: int) -> list[Finding]:
        told = []
        self.state.microphone, self.state.camera = self.devices.read()
        for what, names in (("microphone", self.state.microphone), ("camera", self.state.camera)):
            for name in names or ():
                key = f"{what} {name.lower()}"
                if key not in self.uses and not self.learning:
                    told.append(Finding(key, f"{name} is using the {what}. I had not seen it do that before.", (("Program", name), ("Has", f"the {what}"), ("Seen", _clock(wall))), "whether it keeps or sends what it gets", at=wall))
                if self.uses.get(key) != today:
                    self.uses[key], self.changed = today, True
        while len(self.uses) > KEPT:
            del self.uses[min(self.uses, key=self.uses.get)]
        return told

    def _logins(self, wall: float, today: int) -> list[Finding]:
        before = self.asked or wall
        addresses, why = self.logins.read(before, wall)
        self.asked, self.changed = wall, True
        self._failures = [one for one in self._failures if wall - one[0] < 86400] + [(wall, address) for address in addresses][-1000:]
        self.state.failed, self.state.logins = len(self._failures), why
        recent = [address for at, address in self._failures if wall - at < LOGINS_S]
        if not addresses or len(recent) < LOGINS_MANY or wall - self._told_failures < 3600:
            return []
        self._told_failures = wall
        places = list(dict.fromkeys(recent))
        shown = ", ".join(places[:4]) + (f" and {len(places) - 4} more" if len(places) > 4 else "")
        return [Finding("logins", f"{len(recent)} sign-ins from outside failed {'in the last few minutes' if wall - before < 1200 else 'since I last looked'}, from {'one address' if len(places) == 1 else f'{len(places)} addresses'}.",
                        (("Failed", str(len(recent))), ("From", shown), ("In all, within a day", str(len(self._failures))), ("Read at", _clock(wall))), "who it was. Somebody who mistypes, or a script with an old password, looks the same", raised=True, at=wall)]

    def _starts(self, wall: float, today: int) -> list[Finding]:
        found = self._list_starts()
        if found is None:
            return []
        self.state.starts = sorted((name, entry.split(":")[0]) for entry, (name, _) in found.items())
        # Without the numbers, so that an update of a program is no other entry; as a sum, since a command may hold what is nobody's business.
        sums = {entry: hashlib.sha256(re.sub(r"\d+", "#", _steady(does)).encode()).hexdigest()[:8] for entry, (_, does) in found.items()}
        before, self.begins = self.begins, sums
        self.changed = self.changed or before != sums
        if before is None:                      # the first look ever: this is how it is here
            return []
        new = [entry for entry in sums if entry not in before]
        if len(new) > 3:
            return [Finding("starts many", f"{len(new)} new things start with the computer.", tuple((found[entry][0][:60], entry.split(":")[0]) for entry in new[:8]) + (("Seen", _clock(wall)),), "what added them. A larger update does that", at=wall)]
        return [Finding(f"starts {entry}", f"{found[entry][0]} {'now starts with the computer' if entry in new else 'still starts with the computer, but with another command than before'}.",
                        (("Entry", redact(entry)[:150]), ("It runs", redact(found[entry][1])[:150] or "not given"), ("Seen", _clock(wall))), "what added or changed it", at=wall)
                for entry in sums if before.get(entry) != sums[entry]]

    # -- the file
    def _read(self) -> None:
        if self.path is None:
            return
        try:
            kept = json.loads(self.path.read_text(encoding="utf-8"))
            self.days = [int(day) for day in kept["days"]][-DAYS_NEEDED:]
            self.goes = {str(key): {"ports": [int(p) for p in one["ports"]][:MANY_PORTS], "last": int(one["last"])} for key, one in kept["goes"].items()}
            self.serves, self.uses = {str(k): int(v) for k, v in kept["serves"].items()}, {str(k): int(v) for k, v in kept["uses"].items()}
            self.begins = {str(k): str(v) for k, v in kept["begins"].items()} if kept.get("begins") is not None else None
            self.asked = float(kept.get("asked", 0.0))
            self.logins.place = {str(k): [int(v[0]), int(v[1])] for k, v in kept.get("place", {}).items()}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
            log.info("What is usual at the edges could not be read, so it is learned anew: %s", error)
            self._fresh()

    def save(self) -> None:
        if self.path is None or not self.changed:
            return
        self.changed = False
        write_whole(self.path, json.dumps({"days": self.days, "goes": self.goes, "serves": self.serves, "uses": self.uses, "begins": self.begins, "asked": self.asked, "place": self.logins.place}, separators=(",", ":")))

    def forget(self) -> None:
        self._fresh()
        self._failures, self.logins.place, self._odd, self.changed = [], {}, {}, False
        if self.path is not None:
            self.path.unlink(missing_ok=True)


def _short(path: str) -> str:
    return redact(path)[-150:] if path else "not visible to me"


def _clock(wall: float) -> str:
    return time.strftime("%H:%M", time.localtime(wall))
