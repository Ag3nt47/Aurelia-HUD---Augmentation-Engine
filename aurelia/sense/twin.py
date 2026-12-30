"""What runs on this computer and how it hangs together, read and never changed: services, the programs that wait for
connections, Docker's containers, and the branches of a Git repository. Each comes as a ``Net``: nodes with their facts,
and the lines between them.

Only names, states and figures are read. No command line of another program is looked at, as it can hold a key, and no
name of a person who wrote a commit. Docker is asked only where its own program is there and speaks to this computer, and
Git only with commands that read, with a repository's own settings kept from starting anything.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from .privacy import redact

MOST = 40                       # nodes in one picture; what fails always has its place
BRANCHES = 28
_HIDDEN = {"creationflags": 0x08000000} if sys.platform == "win32" else {}


class TwinError(ValueError):
    """Why there is nothing to show, in a sentence for the person."""


@dataclass
class Node:
    id: str
    name: str
    kind: str                           # computer, service, program, container, group, branch, main
    state: str = "ok"                   # ok, idle (there, and not running), fail
    facts: list[tuple[str, str]] = field(default_factory=list)
    weight: float = 0.0                 # 0 to 1: how large it is drawn
    why: str = ""                       # what is wrong with it


@dataclass
class Net:
    title: str
    nodes: list[Node]
    lines: list[tuple[str, str, str]] = field(default_factory=list)         # from, to, and what it says
    notes: list[str] = field(default_factory=list)                          # what could not be read, and what was left out

    @property
    def failing(self) -> list[Node]:
        return [node for node in self.nodes if node.state == "fail"]

    def node(self, name: str) -> Optional[Node]:
        return next((node for node in self.nodes if node.id == name), None)

    def called(self, words: str) -> Optional[Node]:
        plain = lambda text: " ".join(re.findall(r"[^\W_]+", text.casefold()))      # noqa: E731
        asked = re.sub(r"^(?:the|my) |(?: (?:service|container|branch|program|process|node))$", "", plain(words))
        same = [node for node in self.nodes if plain(node.name) == asked]
        near = same or [node for node in self.nodes if asked and set(asked.split()) <= set(plain(node.name).split())]
        return near[0] if len(near) == 1 or same else None


def _tidy(text: Any, most: int = 60) -> str:
    return redact(" ".join("".join(c if c.isprintable() else " " for c in str(text)).split()))[:most]


def _run(words: list[str], seconds: float, env: Optional[dict[str, str]] = None) -> tuple[int, str, str]:
    """A program that only reads. (its exit code, what it wrote, what it complained of); -1 when it did not come to an end."""
    try:
        done = subprocess.run(words, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=seconds, stdin=subprocess.DEVNULL, env=env, **_HIDDEN)
    except (OSError, subprocess.TimeoutExpired):
        return -1, "", ""
    return done.returncode, done.stdout[:2_000_000], done.stderr[:2000]


def _bytes(count: float) -> str:
    return f"{count / 1024 ** 3:.1f} GB" if count >= 1024 ** 3 else f"{count / 1024 ** 2:.0f} MB"


# -- this computer -------------------------------------------------------------------------------------------------
@dataclass
class _Service:
    name: str
    title: str
    running: bool
    failed: str = ""
    pid: int = 0


def system(run: Callable[..., tuple[int, str, str]] = _run) -> Net:
    """The computer in the middle, round it what runs in the background, who waits for connections, and who talks to whom."""
    import psutil
    notes: list[str] = []
    nodes = {"computer": Node("computer", "This computer", "computer", facts=_machine(psutil), weight=1.0)}
    lines: list[tuple[str, str, str]] = []
    services, why = _services(run)
    if why:
        notes.append(why)
    listening, talking, unknown, why = _connections(psutil)
    if why:
        notes.append(why)
    of_service = {one.pid: one for one in services if one.pid and one.running}

    known: dict[int, str] = {}                      # which node a process is
    memory: dict[int, float] = {}
    for pid, ports in sorted(listening.items()):
        name, holds, begun = _process(psutil, pid)
        if not name:
            continue
        service = of_service.get(pid)
        id_ = f"service:{service.name}" if service else f"program:{name.casefold()}"
        known[pid], memory[pid] = id_, holds
        outside = sorted({port for port, where in ports if where})
        node = nodes.get(id_)
        if node is None:
            node = nodes[id_] = Node(id_, service.title if service else name, "service" if service else "program")
            node.facts = [("Program", name)] if service else []
            node.facts += [("Memory", _bytes(holds))] + ([("Running for", _long(time.time() - begun))] if begun else [])
        ports_told = dict(node.facts).get("Ports", "")
        told = list(dict.fromkeys([*filter(None, ports_told.split(", ")), *(str(port) for port in sorted({port for port, _ in ports}))]))
        node.facts = [row for row in node.facts if row[0] not in ("Ports", "Reachable")]
        reach = "from other computers too" if outside or "other" in dict(node.facts).get("Reachable", "") else "from this computer only"
        node.facts = [("Ports", ", ".join(told[:8])), ("Reachable", reach), *node.facts]
    for name, ports in sorted(unknown.items()):
        nodes[f"port:{name}"] = Node(f"port:{name}", f"Port {name}", "program", facts=[("Reachable", "from other computers too" if ports else "from this computer only"), ("Program", "belongs to another user, so I am not told")])
    for service in services:
        id_ = f"service:{service.name}"
        if service.failed:
            nodes[id_] = Node(id_, service.title, "service", "fail", [("State", service.failed), *(nodes[id_].facts if id_ in nodes else [])], why=service.failed)
        elif id_ in nodes:
            nodes[id_].facts.insert(0, ("State", "running"))
        elif service.running:
            name, holds, begun = _process(psutil, service.pid) if service.pid else ("", 0.0, 0.0)
            memory[-len(nodes)] = holds
            nodes[id_] = Node(id_, service.title, "service", facts=[("State", "running")] + ([("Memory", _bytes(holds))] if holds else []) + ([("Running for", _long(time.time() - begun))] if begun else []), weight=holds)

    containers, dependent, why = containers_of(run)
    if why:
        notes.append(why)
    for node in containers:
        nodes[node.id] = node
    for one, other in talking:                      # who talks to whom, on this computer
        if (a := known.get(one)) and (b := known.get(other)) and a != b and (a, b, "talks to") not in lines and (b, a, "talks to") not in lines:
            lines.append((a, b, "talks to"))
    lines += dependent

    # The heaviest have their place, and all that fail; the rest is counted.
    most = max([1.0, *memory.values()])
    for pid, id_ in known.items():
        nodes[id_].weight = max(nodes[id_].weight if nodes[id_].weight <= 1 else 0.0, memory[pid])
    for node in nodes.values():
        if node.kind in ("service", "program") and node.weight > 1:
            node.weight = (node.weight / most) ** 0.5
    linked = {end for line in lines for end in line[:2]}
    rank = lambda node: (node.kind != "computer", node.state != "fail", node.id not in linked, node.kind != "container", "Ports" not in dict(node.facts), -node.weight, node.name)      # noqa: E731
    order = sorted(nodes.values(), key=rank)
    kept = order[:MOST]
    left = len(order) - len(kept)
    if left:
        notes.append(f"{left} smaller one{'s' if left > 1 else ''} not drawn.")
    ids = {node.id for node in kept}
    lines = [line for line in lines if line[0] in ids and line[1] in ids]
    groups = _grouped(kept, lines, ids)
    return Net("This computer", [*kept, *groups], lines, notes)


def _grouped(kept: list[Node], lines: list[tuple[str, str, str]], ids: set[str]) -> list[Node]:
    """Everything hangs on the computer: containers by their project, the rest straight away."""
    groups: dict[str, Node] = {}
    for node in kept:
        if node.kind == "computer":
            continue
        project = dict(node.facts).get("Project", "") if node.kind == "container" else ""
        if node.kind == "container":
            id_ = f"group:{project or 'docker'}"
            if id_ not in groups:
                groups[id_] = Node(id_, project or "Docker", "group", weight=0.4)
                lines.append(("computer", id_, ""))
            lines.append((id_, node.id, ""))
        else:
            lines.append(("computer", node.id, ""))
    for id_, group in groups.items():
        inside = [node for node in kept if (id_, node.id, "") in lines]
        group.facts = [("Containers", str(len(inside))), ("Running", str(sum(node.state == "ok" for node in inside)))]
    return list(groups.values())


def _machine(psutil: Any) -> list[tuple[str, str]]:
    memory = psutil.virtual_memory()
    return [("Processor", f"{psutil.cpu_percent(None):.0f}% in use"), ("Memory", f"{_bytes(memory.total - memory.available)} of {_bytes(memory.total)}"), ("Running for", _long(time.time() - psutil.boot_time()))]


def _long(seconds: float) -> str:
    minutes = max(0, int(seconds // 60))
    return f"{minutes // 1440} d {minutes % 1440 // 60} h" if minutes >= 1440 else f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"


def _process(psutil: Any, pid: int) -> tuple[str, float, float]:
    try:
        one = psutil.Process(pid)
        with one.oneshot():
            return _tidy(re.sub(r"\.exe$", "", one.name(), flags=re.IGNORECASE)), float(one.memory_info().rss), one.create_time()
    except psutil.Error:
        return "", 0.0, 0.0


def _connections(psutil: Any) -> tuple[dict[int, set[tuple[int, bool]]], set[tuple[int, int]], dict[int, bool], str]:
    """Who listens where (and whether other computers can reach it), which two programs here talk to each other, and the ports nobody is known for."""
    try:
        found = psutil.net_connections(kind="tcp")
    except (psutil.Error, OSError):
        return {}, set(), {}, "The system does not tell me who listens."
    listening: dict[int, set[tuple[int, bool]]] = {}
    unknown: dict[int, bool] = {}
    ends = {}
    for one in found:
        if one.status == psutil.CONN_LISTEN:
            outside = not re.match(r"127\.|::1$|::ffff:127\.", one.laddr.ip)
            if one.pid:
                listening.setdefault(one.pid, set()).add((one.laddr.port, outside))
            else:
                unknown[one.laddr.port] = unknown.get(one.laddr.port, False) or outside
        elif one.status == psutil.CONN_ESTABLISHED and one.pid and one.raddr:
            ends[(one.laddr.ip, one.laddr.port, one.raddr.ip, one.raddr.port)] = one.pid
    talking = {(pid, other) for (ip, port, to, at), pid in ends.items() if (other := ends.get((to, at, ip, port))) and other != pid and pid in listening and other in listening}
    return listening, talking, dict(sorted(unknown.items())[:12]), ""


def _services(run: Callable[..., tuple[int, str, str]]) -> tuple[list[_Service], str]:
    if sys.platform == "win32":
        try:
            return _windows_services(), ""
        except (OSError, AttributeError):
            return [], "Windows does not tell me of its services."
    if not shutil.which("systemctl"):
        return [], "There is no systemd here, so services are not shown."
    code, out, _ = run(["systemctl", "list-units", "--type=service", "--all", "--plain", "--no-legend", "--no-pager"], 5.0)
    if code != 0:
        return [], "systemd does not answer, so services are not shown."
    found = _systemd(out)
    if found:                                       # which process is whose, so that one that listens is not shown twice
        _, out, _ = run(["systemctl", "show", "--no-pager", "--property=Id", "--property=MainPID", "--", *(one.name for one in found[:300])], 5.0)
        pids = {rows["Id"]: int(rows["MainPID"]) for block in out.split("\n\n") if (rows := dict(line.split("=", 1) for line in block.splitlines() if "=" in line)) and rows.get("MainPID", "").isdigit() and "Id" in rows}
        for one in found:
            one.pid = pids.get(one.name, 0)
    return found, ""


def _systemd(out: str) -> list[_Service]:
    found = []
    for line in out.splitlines()[:2000]:
        words = line.split(None, 4)
        if len(words) < 4 or not words[0].endswith(".service"):
            continue
        name, loaded, active, sub = words[:4]
        if active == "failed" or active == "active" and sub == "running" or sub == "auto-restart":
            failed = "failed" if active == "failed" else "keeps starting again" if sub == "auto-restart" else ""
            found.append(_Service(name[:200], _tidy(name[:-8], 40), not failed, failed))
    return found


def _windows_services() -> list[_Service]:
    """All services in one call, with the code each ended with. psutil asks for them one by one, and does not give the code."""
    import ctypes
    from ctypes import wintypes

    class Status(ctypes.Structure):
        _fields_ = [(name, wintypes.DWORD) for name in ("type", "state", "controls", "win32", "own", "check", "hint", "pid", "flags")]

    class Entry(ctypes.Structure):
        _fields_ = [("name", wintypes.LPWSTR), ("title", wintypes.LPWSTR), ("status", Status)]

    api = ctypes.WinDLL("advapi32", use_last_error=True)
    api.OpenSCManagerW.restype, api.OpenSCManagerW.argtypes = wintypes.HANDLE, [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
    api.CloseServiceHandle.argtypes = [wintypes.HANDLE]
    api.EnumServicesStatusExW.restype = wintypes.BOOL
    api.EnumServicesStatusExW.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
                                          ctypes.POINTER(wintypes.DWORD), wintypes.LPCWSTR]
    manager = api.OpenSCManagerW(None, None, 0x0004)            # may list them, and nothing else
    if not manager:
        raise OSError(ctypes.get_last_error())
    try:
        needed, count, on = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
        found = []
        buffer = ctypes.create_string_buffer(256 * 1024)        # the most the call takes
        for _ in range(8):
            good = api.EnumServicesStatusExW(manager, 0, 0x30, 3, buffer, len(buffer), ctypes.byref(needed), ctypes.byref(count), ctypes.byref(on), None)
            if not good and ctypes.get_last_error() != 234:     # 234: there is more
                raise OSError(ctypes.get_last_error())
            for entry in ctypes.cast(buffer, ctypes.POINTER(Entry * count.value)).contents if count.value else ():
                status = entry.status
                found.append(windows_service(entry.name or "", entry.title or "", status.state, status.win32, status.own, status.pid))
            if good:
                break
        return [one for one in found if one.running or one.failed]
    finally:
        api.CloseServiceHandle(manager)


def windows_service(name: str, title: str, state: int, code: int, own: int, pid: int) -> _Service:
    """One line of what Windows says. A service that stopped with a fault has failed; one that was never started (1077), or
    stopped as it should, has not. So "set to start by itself and not running" is no fault: with Windows that is usual."""
    fault = state == 1 and code not in (0, 1077)
    return _Service(_tidy(name, 80), _tidy(title or name, 40), state == 4, f"stopped with error {own if code == 1066 else code}" if fault else "", pid if state == 4 else 0)


# -- Docker ---------------------------------------------------------------------------------------------------------------
_ASKED = "\t".join(["{{.ID}}", "{{.Names}}", "{{.Image}}", "{{.State}}", "{{.Status}}", "{{.Ports}}", '{{.Label "com.docker.compose.project"}}', '{{.Label "com.docker.compose.service"}}',
                    '{{.Label "com.docker.compose.depends_on"}}'])


def containers_of(run: Callable[..., tuple[int, str, str]] = _run) -> tuple[list[Node], list[tuple[str, str, str]], str]:
    """The containers, which waits for which, and a sentence where they cannot be read. Nothing is said where there is no Docker."""
    docker = shutil.which("docker")
    if not docker:
        return [], [], ""
    code, where, _ = run([docker, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], 4.0)
    host = os.environ.get("DOCKER_HOST") or where.strip()
    if code != 0 or not re.match(r"(?:unix|npipe)://", host):
        return [], [], "Docker is set to another computer, so I leave it alone." if host else "Docker does not say where it runs."
    code, out, _ = run([docker, "ps", "--all", "--no-trunc", "--format", _ASKED], 6.0)
    if code != 0:
        return [], [], "Docker is installed, but it is not running."
    nodes, lines, names, wants = [], [], {}, []
    for row in out.splitlines()[:200]:
        cells = [_tidy(cell, 400) for cell in row.split("\t")]
        if len(cells) != 9:
            continue
        id_, name, image, state, status, ports, project, service, needs = cells
        id_ = f"container:{id_[:12]}"
        wrong = _trouble(state, status)
        node = Node(id_, name[:40] or id_, "container", "fail" if wrong else "ok" if state == "running" else "idle", weight=0.35, why=wrong)
        node.facts = [("State", (wrong or status or state)[:60]), ("Image", re.sub(r"@sha256:.*", "", image)[:60])]
        if open_ := sorted(set(re.findall(r":(\d+)->", ports)), key=int):
            node.facts.append(("Ports", ", ".join(open_[:8])))
        if project:
            node.facts.append(("Project", project[:40]))
        nodes.append(node)
        names[(project, service)] = id_
        wants += [(id_, (project, one.split(":")[0])) for one in needs.split(",") if one]
    lines = [(id_, names[need], "waits for") for id_, need in wants if need in names and names[need] != id_]
    return nodes, lines, ""


def _trouble(state: str, status: str) -> str:
    """What is wrong with a container, if anything is. One that was stopped by hand ends with 0, 137 or 143."""
    if state == "restarting":
        return "keeps starting again"
    if state == "dead":
        return "dead"
    if "(unhealthy)" in status:
        return "runs, but its health check fails"
    ended = re.match(r"Exited \((\d+)\)", status)
    return f"ended with error {ended[1]}" if ended and ended[1] not in ("0", "137", "143") else ""


# -- the branches of a repository -----------------------------------------------------------------------------------------------
class _Git:
    """Reads one repository. Its own settings may name programs to run, for hooks, for watching files, for asking a password:
    none of them is let start, and nothing is fetched."""

    def __init__(self, folder: Path, run: Callable[..., tuple[int, str, str]]) -> None:
        self.git, self.run, self.folder = shutil.which("git"), run, folder
        self.env = {**{name: value for name, value in os.environ.items() if not name.startswith("GIT_")}, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0", "GIT_NO_LAZY_FETCH": "1", "LC_ALL": "C"}
        if not self.git:
            raise TwinError("Git is not installed here.")

    def __call__(self, *words: str) -> str:
        code, out, wrong = self.run([self.git, "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}", "-c", "log.showSignature=false", "--no-pager", "-C", str(self.folder), *words], 8.0, self.env)
        if code == 0:
            return out
        if "dubious ownership" in wrong:
            raise TwinError("Git does not read that repository: it belongs to another user.")
        raise TwinError("Git cannot read that repository." if code > 0 else "Git took too long.")


def repository(folder: Path) -> Optional[Path]:
    """The repository a folder or file lies in."""
    if str(folder).startswith(("\\\\", "//")):
        return None
    try:
        folder = Path(folder).resolve()
        return next((one for one in (folder, *folder.parents) if (one / ".git").exists()), None)
    except (OSError, ValueError):
        return None


def branches(folder: Path, run: Callable[..., tuple[int, str, str]] = _run) -> Net:
    git = _Git(folder, run)
    name = _tidy(folder.name, 40) or "Repository"
    split = "%09"
    rows = [line.split("\t") for line in git("for-each-ref", "--sort=-committerdate", "--format=" + split.join(["%(refname:lstrip=2)", "%(objectname)", "%(HEAD)", "%(upstream:short)", "%(upstream:track)", "%(committerdate:unix)", "%(contents:subject)"]),
                                             "refs/heads").splitlines()]
    rows = [[*row[:6], " ".join(row[6:])] for row in rows if len(row) >= 7]
    if not rows:
        raise TwinError(f"{name} has no branches yet.")
    here = [row[0] for row in rows]
    main = next((one for one in ("main", "master", "trunk", "develop") if one in here), next((row[0] for row in rows if row[2] == "*"), here[0]))
    notes = []
    if len(rows) > BRANCHES:
        notes.append(f"The {BRANCHES} worked on last, of {len(rows)}.")
        always = [row for row in rows if row[0] == main or row[2] == "*"]
        rows = always + [row for row in rows if row not in always][:BRANCHES - len(always)]
    stopped = _halted(folder)
    kept = {row[0] for row in rows}
    apart: dict[str, tuple[int, int]] = {}
    nodes, lines = [], []
    for branch, *_ in rows:
        behind, ahead = (int(n) for n in git("rev-list", "--left-right", "--count", f"refs/heads/{main}...refs/heads/{branch}").split()) if branch != main else (0, 0)
        apart[branch] = (ahead, behind)
    for branch, commit, head, upstream, track, when, subject in rows:
        ahead, behind = apart[branch]
        old = time.time() - int(when or 0)
        node = Node(f"branch:{branch}", _tidy(branch, 60), "main" if branch == main else "branch", weight=1.0 if branch == main else min(1.0, 0.15 + (ahead ** 0.5) / 8))
        node.facts = [("Last commit", _tidy(subject, 80)), ("When", f"{_long(old)} ago")]
        if branch != main:
            node.facts.insert(0, (f"Against {_tidy(main, 20)}", "merged" if not ahead else f"{ahead} ahead" + (f", {behind} behind" if behind else "")))
            node.state = "ok" if ahead else "idle"
        if upstream:
            node.facts.append(("Server", "its branch there is gone" if "gone" in track else {"": "the same"}.get(track, track.strip("[]"))))
        else:
            node.facts.append(("Server", "only on this computer"))
        if head == "*":
            node.facts.insert(0, ("Checked out", "yes"))
            if stopped:
                node.state, node.why = "fail", stopped
                node.facts.insert(0, ("State", stopped))
        nodes.append(node)
        if branch == main:
            continue
        parent = main
        if ahead:                                   # built on another branch that is not merged either: the nearest of them
            inside = [one for one in git("for-each-ref", f"--merged={commit}", "--format=%(refname:lstrip=2)", "refs/heads").split("\n") if one in kept and one not in (branch, main) and 0 < apart[one][0] < ahead]
            parent = max(inside, key=lambda one: apart[one][0], default=main)
        lines.append((f"branch:{parent}", f"branch:{branch}", ""))
    return Net(name, nodes, lines, notes)


def _halted(folder: Path) -> str:
    """Whether a merge or the like was begun there and not brought to an end."""
    inside = folder / ".git"
    try:
        if inside.is_file():                        # a worktree of another: the file says where its own things are
            inside = (folder / inside.read_text(encoding="utf-8", errors="replace")[:4000].partition("gitdir:")[2].strip()).resolve()
        for name, words in (("MERGE_HEAD", "a merge is not finished"), ("rebase-merge", "a rebase is not finished"), ("rebase-apply", "a rebase is not finished"), ("CHERRY_PICK_HEAD", "a cherry-pick is not finished"), ("REVERT_HEAD", "a revert is not finished")):
            if (inside / name).exists():
                return words
    except (OSError, ValueError):
        pass
    return ""


def repository_in_front(window: str, pid: int, home: Optional[Path] = None, folders: Iterable[Path] = ()) -> tuple[Optional[Path], str]:
    """The repository the front window is about: a path in its title, a folder open in it, where its program or what runs in
    it stands, or a folder its title names, as an editor's does. A sentence when it cannot be told."""
    home = home or Path.home()
    for found in re.findall(r"(?:~|[A-Za-z]:)?[\\/][^\s:*?\"<>|]+(?:[\\/][^\s:*?\"<>|]+)*|~", window):
        path = Path(found.replace("~", str(home), 1)) if found.startswith("~") else Path(found)
        if (got := repository(path)) is not None:
            return got, ""
    names = [part.strip(" *●•") for part in re.split(r" [-–—|•] | \[|\]|\(|\)|: ", window) if 1 < len(part.strip(" *●•")) < 80]
    for folder in folders:
        if folder.name in names and (got := repository(folder)) is not None:
            return got, ""
    for folder in _stands_in(pid):
        if folder != home and (got := repository(folder)) is not None and got != home:
            return got, ""
    named = [got for name in names if not re.search(r"[\\/]", name) and name not in (".", "..") for place in _roots(home) if (place / name / ".git").exists() and (got := place / name)]
    named = list(dict.fromkeys(path.resolve() for path in named))
    return (named[0], "") if len(named) == 1 else (None, "Two repositories have that name. Bring its folder to the front." if named else "")


def named(words: str, home: Optional[Path] = None) -> Optional[Path]:
    """The repository that goes by a name, where repositories usually are."""
    asked = re.sub(r"[\W_]+", "", words.casefold())
    found = []
    for place in _roots(home or Path.home()):
        try:
            with os.scandir(place) as entries:
                found += [Path(entry.path) for n, entry in enumerate(entries) if n < 2000 and asked and asked == re.sub(r"[\W_]+", "", entry.name.casefold()) and os.path.exists(os.path.join(entry.path, ".git"))]
        except OSError:
            pass
    return found[0] if len(found) == 1 else None


def _roots(home: Path) -> list[Path]:
    names = ("", "Projects", "projects", "src", "code", "Code", "dev", "git", "repos", "source/repos", "workspace", "Desktop", "Documents", "Documents/GitHub", "GitHub", "github")
    return list(dict.fromkeys(place for name in names if (place := home / name).is_dir()))


def _stands_in(pid: int) -> list[Path]:
    """The folders the front window's program and those it started work in, the last started first: in a terminal that is the shell."""
    if not pid:
        return []
    import psutil
    out = []
    try:
        one = psutil.Process(pid)
        for each in [*reversed(one.children(recursive=True)[-30:]), one]:
            try:
                out.append(Path(each.cwd()))
            except (psutil.Error, OSError):
                pass
    except (psutil.Error, OSError):
        pass
    return list(dict.fromkeys(out))


# -- where each stands in space ---------------------------------------------------------------------------------------------------
def arranged(net: Net, before: Optional[dict[str, tuple[float, float, float]]] = None) -> dict[str, tuple[float, float, float]]:
    """A place for each node in a ball of radius one, linked ones near each other. What stood somewhere stays about there."""
    import numpy as np
    before = before or {}
    ids = [node.id for node in net.nodes]
    at = {id_: n for n, id_ in enumerate(ids)}
    many = len(ids)
    if not many:
        return {}
    turn = np.arange(many) * 2.399963               # evenly over a ball, as seeds in a sunflower
    high = 1 - 2 * (np.arange(many) + 0.5) / many
    spots = np.stack([np.cos(turn) * np.sqrt(1 - high ** 2), np.sin(turn) * np.sqrt(1 - high ** 2), high], 1) * 0.8
    known = np.array([id_ in before for id_ in ids])
    ends = np.array([(at[a], at[b]) for a, b, _ in net.lines if a in at and b in at and a != b], dtype=np.int64).reshape(-1, 2)
    for n in np.flatnonzero(known):
        spots[n] = before[ids[n]]
    for a, b in ends:                               # a new one begins beside what it hangs on
        for new, old in ((a, b), (b, a)):
            if not known[new] and known[old]:
                spots[new] = spots[old] + spots[new] * 0.3
    middle = next((n for n, node in enumerate(net.nodes) if node.kind in ("computer", "main")), None)
    if known.all():
        return {id_: before[id_] for id_ in ids}
    close = 0.95 * (4.0 / many) ** (1 / 3)
    for step in range(160):
        gap = spots[:, None] - spots[None]
        far = np.sqrt((gap ** 2).sum(2)) + 1e-3
        push = (gap / far[..., None] * (close / far ** 2 * 0.012)[..., None]).sum(1)
        if len(ends):
            pull = spots[ends[:, 1]] - spots[ends[:, 0]]
            apart = np.sqrt((pull ** 2).sum(1))[:, None]
            pull *= 0.10 * (1 - 0.5 / np.maximum(apart, 0.25))      # a line wants to be half a radius long
            share = np.bincount(ends.reshape(-1), minlength=many)
            np.add.at(push, ends[:, 0], pull / share[ends[:, 0]][:, None])
            np.add.at(push, ends[:, 1], -pull / share[ends[:, 1]][:, None])
        push -= spots * 0.01
        length = np.sqrt((push ** 2).sum(1))[:, None]
        push *= np.minimum(1.0, 0.12 * (1 - step / 200) / np.maximum(length, 1e-9))
        push[known] *= 0.1
        spots += push
        if middle is not None:
            spots[middle] = 0.0
    reach = float(np.sqrt((spots ** 2).sum(1)).max())
    if reach > 0 and not known.any():
        spots /= reach
    elif reach > 1.15:
        spots *= 1.15 / reach
    return {id_: tuple(float(x) for x in spots[n]) for n, id_ in enumerate(ids)}
