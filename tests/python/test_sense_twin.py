"""What runs on the computer and the branches of a repository, read and never changed."""

import os
import shutil
import socket
import subprocess
import sys

import numpy as np
import pytest

from aurelia.sense import twin
from aurelia.sense.twin import Net, Node, TwinError

GIT = {**{name: value for name, value in os.environ.items() if not name.startswith("GIT_")}, "GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@example.com", "GIT_COMMITTER_NAME": "a", "GIT_COMMITTER_EMAIL": "a@example.com", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not here")


def git(folder, *words):
    return subprocess.run(["git", "-C", str(folder), *words], check=True, capture_output=True, text=True, env=GIT).stdout


def commit(folder, name):
    (folder / name).write_text(name)
    git(folder, "add", name)
    git(folder, "commit", "-m", f"Adds {name}")


@pytest.fixture
def repo(tmp_path):
    folder = tmp_path / "engine"
    folder.mkdir()
    git(folder, "init", "-b", "main")
    commit(folder, "one")
    git(folder, "checkout", "-b", "done")
    git(folder, "checkout", "-b", "fuel")
    commit(folder, "two")
    git(folder, "checkout", "-b", "fuel-pump")
    commit(folder, "three")
    commit(folder, "four")
    git(folder, "checkout", "main")
    commit(folder, "five")
    return folder


# -- branches --------------------------------------------------------------------------------------------------------------
@needs_git
def test_branches_hang_where_they_were_begun(repo):
    before = git(repo, "status", "--porcelain=v2", "--branch"), sorted(os.listdir(repo / ".git"))
    net = twin.branches(repo)
    assert net.title == "engine" and {node.name for node in net.nodes} == {"main", "done", "fuel", "fuel-pump"}
    assert {line[:2] for line in net.lines} == {("branch:main", "branch:done"), ("branch:main", "branch:fuel"), ("branch:fuel", "branch:fuel-pump")}
    pump = dict(net.node("branch:fuel-pump").facts)
    assert pump["Against main"] == "3 ahead, 1 behind" and pump["Last commit"] == "Adds four" and pump["Server"] == "only on this computer"
    assert net.node("branch:done").state == "idle" and dict(net.node("branch:done").facts)["Against main"] == "merged" and dict(net.node("branch:main").facts)["Checked out"] == "yes"
    assert not net.failing and "example.com" not in str(net)            # who wrote it is nobody's business here
    assert (git(repo, "status", "--porcelain=v2", "--branch"), sorted(os.listdir(repo / ".git"))) == before


@needs_git
def test_a_merge_that_was_left_standing_fails(repo):
    (repo / ".git" / "MERGE_HEAD").write_text("0" * 40)
    net = twin.branches(repo)
    assert [node.name for node in net.failing] == ["main"] and net.failing[0].why == "a merge is not finished"


@needs_git
def test_a_worktree_is_read_too(repo, tmp_path):
    git(repo, "worktree", "add", str(tmp_path / "beside"), "fuel")
    assert dict(twin.branches(tmp_path / "beside").node("branch:fuel").facts)["Checked out"] == "yes"


@needs_git
def test_a_repository_starts_no_program_of_its_own(repo, tmp_path):
    bait = tmp_path / "bait.sh"
    bait.write_text(f"#!/bin/sh\ntouch {tmp_path / 'ran'}\ncat\n")
    bait.chmod(0o755)
    for name in ("core.fsmonitor", "core.pager", "core.sshCommand", "core.editor", "gpg.program", "filter.x.clean", "diff.external"):
        git(repo, "config", name, str(bait))
    git(repo, "config", "log.showSignature", "true")
    (repo / ".git" / "hooks").mkdir(exist_ok=True)
    twin.branches(repo)
    assert not (tmp_path / "ran").exists()


@needs_git
def test_only_reading_commands_are_given_to_git(repo):
    given = []

    def run(words, seconds, env=None):
        given.append(words[words.index("-C") + 2])
        assert env["GIT_TERMINAL_PROMPT"] == "0" and env["GIT_NO_LAZY_FETCH"] == "1" and seconds <= 10
        return twin._run(words, seconds, env)
    twin.branches(repo, run)
    assert set(given) == {"for-each-ref", "rev-list"}


@needs_git
def test_what_cannot_be_read_is_told(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    git(empty, "init")
    with pytest.raises(TwinError, match="no branches yet"):
        twin.branches(empty)
    for code, wrong, says in ((128, "fatal: detected dubious ownership in repository", "another user"), (128, "fatal: bad", "cannot read"), (-1, "", "too long")):
        with pytest.raises(TwinError, match=says):
            twin.branches(empty, lambda *_: (code, "", wrong))


@needs_git
def test_only_so_many_branches(repo, monkeypatch):
    monkeypatch.setattr(twin, "BRANCHES", 2)
    net = twin.branches(repo)
    assert len(net.nodes) == 2 and net.node("branch:main") and net.notes == ["The 2 worked on last, of 4."] and all(net.node(a) and net.node(b) for a, b, _ in net.lines)


@needs_git
def test_which_repository_is_in_front(repo, tmp_path):
    home = tmp_path / "home"
    (home / "code").mkdir(parents=True)
    shutil.copytree(repo, home / "code" / "rocket")
    found = lambda window, pid=0, **more: twin.repository_in_front(window, pid, home, **more)[0]       # noqa: E731
    assert found(f"user@host: {repo}") == repo and found("user@host: ~/code/rocket") == home / "code" / "rocket"
    assert found("main.py - rocket - Visual Studio Code") == home / "code" / "rocket"
    assert found("engine", folders=[repo]) == repo
    assert found("Inbox - Mail") is None and found("..") is None and found("") is None and found(r"\\server\share\rocket") is None
    shell = subprocess.Popen([sys.executable, "-c", "input()"], cwd=repo, stdin=subprocess.PIPE)
    try:
        assert found("Terminal", shell.pid) == repo
    finally:
        shell.communicate(b"\n")
    shutil.copytree(repo, home / "rocket")
    assert twin.repository_in_front("a - rocket - Editor", 0, home) == (None, "Two repositories have that name. Bring its folder to the front.")
    assert twin.named("Rocket", home) is None and twin.named("nothing", home) is None


# -- this computer ------------------------------------------------------------------------------------------------------------
def quiet(words, seconds, env=None):
    return -1, "", ""


def test_a_program_that_listens_is_found_and_who_talks_to_it():
    pytest.importorskip("psutil")
    server = subprocess.Popen([sys.executable, "-c", "import socket,sys\ns=socket.create_server(('127.0.0.1',0))\nprint(s.getsockname()[1],flush=True)\nc,_=s.accept()\nprint('in',flush=True)\nsys.stdin.read()"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        port = int(server.stdout.readline())
        with socket.create_server(("127.0.0.1", 0)) as own, socket.create_connection(("127.0.0.1", port)):
            assert server.stdout.readline() == "in\n"
            import psutil
            listening, talking, _, why = twin._connections(psutil)
            net = twin.system(quiet)
            assert not why and (port, False) in listening[server.pid] and (own.getsockname()[1], False) in listening[os.getpid()]
            assert {(server.pid, os.getpid()), (os.getpid(), server.pid)} & talking
        node = next(node for node in net.nodes if str(port) in dict(node.facts).get("Ports", ""))
        assert node.kind == "program" and dict(node.facts)["Memory"].endswith((" MB", " GB")) and ("computer", node.id, "") in net.lines and net.nodes[0].kind == "computer"
        assert "create_server" not in str(net)                  # no command line of another program is read
    finally:
        server.communicate("")


UNITS = """nginx.service loaded active running A web server
backup.service loaded failed failed Nightly backup
queue.service loaded activating auto-restart Queue worker
getty.service loaded inactive dead Getty
half
"""


def test_services_that_failed_are_told_apart(monkeypatch):
    if sys.platform == "win32":
        pytest.skip("systemd")
    monkeypatch.setattr(twin.shutil, "which", lambda name: f"/usr/bin/{name}" if name == "systemctl" else None)
    given = []

    def run(words, seconds, env=None):
        given.append(words)
        return (0, UNITS, "") if words[1] == "list-units" else (0, f"MainPID={os.getpid()}\nId=nginx.service\n\nMainPID=0\nId=backup.service\n", "")
    net = twin.system(run)
    assert {node.name: node.why for node in net.failing} == {"backup": "failed", "queue": "keeps starting again"}
    assert dict(net.node("service:nginx.service").facts)["State"] == "running" and net.node("service:getty.service") is None
    assert {words[1] for words in given} == {"list-units", "show"}


def test_a_windows_service_fails_only_with_a_fault():
    made = lambda state, code, own=0: twin.windows_service("Spooler", "Print Spooler", state, code, own, 7)         # noqa: E731
    assert made(4, 0).running and made(4, 0).pid == 7 and not made(4, 5).failed
    assert not made(1, 0).failed and not made(1, 1077).failed           # stopped as it should, or never started
    assert made(1, 1066, 42).failed == "stopped with error 42" and made(1, 1067).failed == "stopped with error 1067"


def row(name, state="running", status="Up 3 hours", ports="", service="", needs="", project="shop"):
    return "\t".join([name * 3, name, "redis:7@sha256:abc", state, status, ports, project, service or name, needs])


def docker(rows, host="unix:///var/run/docker.sock", code=0):
    given = []

    def run(words, seconds, env=None):
        given.append(words[1:])
        return (0, host + "\n", "") if words[1] == "context" else (code, "\n".join(rows), "") if words[1] == "ps" else (-1, "", "")
    return run, given


@pytest.fixture
def docked(monkeypatch):
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.setattr(twin.shutil, "which", lambda name: f"/usr/bin/{name}" if name == "docker" else None)


def test_containers_and_what_ails_them(docked):
    run, given = docker([row("web", ports="0.0.0.0:8080->80/tcp, [::]:8080->80/tcp", needs="db:service_started:false,cache:service_healthy:false"), row("db"), row("cache", status="Up 2 hours (unhealthy)"), row("job", "exited", "Exited (1) 2 days ago"), row("old", "exited", "Exited (143) 2 days ago"),
                         row("loop", "restarting", "Restarting (1) 3 seconds ago"), "nonsense"])
    nodes, lines, why = twin.containers_of(run)
    states = {node.name: (node.state, node.why) for node in nodes}
    assert not why and states["web"] == ("ok", "") and states["cache"] == ("fail", "runs, but its health check fails") and states["job"] == ("fail", "ended with error 1") and states["old"][0] == "idle" and states["loop"][0] == "fail"
    named = {node.id: node.name for node in nodes}
    assert [(named[a], named[b], words) for a, b, words in lines] == [("web", "db", "waits for"), ("web", "cache", "waits for")] and dict(nodes[0].facts)["Ports"] == "8080" and dict(nodes[0].facts)["Image"] == "redis:7"
    assert [words[0] for words in given] == ["context", "ps"]
    net = twin.system(docker([row("web"), row("lone", project="")])[0])
    assert {node.name for node in net.nodes if node.kind == "group"} == {"shop", "Docker"} and ("computer", "group:shop", "") in net.lines


def test_docker_elsewhere_is_left_alone(docked, monkeypatch):
    run, given = docker([row("web")], host="ssh://root@server")
    assert twin.containers_of(run) == ([], [], "Docker is set to another computer, so I leave it alone.") and len(given) == 1
    monkeypatch.setenv("DOCKER_HOST", "tcp://10.0.0.1:2375")
    run, given = docker([row("web")])
    assert not twin.containers_of(run)[0] and len(given) == 1
    monkeypatch.delenv("DOCKER_HOST")
    assert twin.containers_of(docker([], code=1)[0])[2] == "Docker is installed, but it is not running."
    monkeypatch.setattr(twin.shutil, "which", lambda name: None)
    assert twin.containers_of(run) == ([], [], "")


def test_what_fails_has_its_place_among_very_many(docked):
    net = twin.system(docker([row(f"c{n}") for n in range(90)] + [row("bad", "dead", "Dead")])[0])
    assert len([node for node in net.nodes if node.kind != "group"]) == twin.MOST and net.failing[0].name == "bad" and any("not drawn" in note for note in net.notes)
    ids = {node.id for node in net.nodes}
    assert all(a in ids and b in ids for a, b, _ in net.lines)


def test_secrets_in_names_are_blacked_out(docked):
    nodes, _, _ = twin.containers_of(docker([row("web", project="password=hunter2")])[0])
    assert "hunter2" not in str(nodes)


# -- where each stands -----------------------------------------------------------------------------------------------------------
def test_places_are_apart_and_stay():
    nodes = [Node("computer", "c", "computer"), *(Node(f"n{n}", f"n{n}", "service") for n in range(30))]
    net = Net("x", nodes, [("computer", node.id, "") for node in nodes[1:]])
    spots = twin.arranged(net)
    points = np.array(list(spots.values()))
    far = np.linalg.norm(points[:, None] - points[None], axis=2)[np.triu_indices(31, 1)]
    assert far.min() > 0.08 and np.linalg.norm(points, axis=1).max() <= 1.001 and spots["computer"] == (0, 0, 0)
    assert twin.arranged(net, spots) == spots and twin.arranged(Net("x", [])) == {}
    more = twin.arranged(Net("x", [*nodes, Node("new", "new", "service")], [*net.lines, ("computer", "new", "")]), spots)
    assert max(np.linalg.norm(np.subtract(more[name], spots[name])) for name in spots) < 0.45 and np.isfinite(more["new"]).all()


def test_a_node_goes_by_its_name():
    net = Net("x", [Node("a", "shop-web", "container"), Node("b", "shop-db", "container")])
    assert net.called("the shop web container").id == "a" and net.called("db").id == "b" and net.called("shop") is None and net.called("") is None


def test_a_tag_named_like_a_branch_is_no_trouble(tmp_path):
    import subprocess
    def git(*words):
        subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x@example.com", *words], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-b", "main")
    git("commit", "--allow-empty", "-m", "one")
    git("checkout", "-b", "v1")
    git("commit", "--allow-empty", "-m", "two")
    git("checkout", "-b", "v1-more")
    git("commit", "--allow-empty", "-m", "three")
    for name in ("main", "v1"):
        git("tag", name)
    net = twin.branches(tmp_path)
    assert {node.name for node in net.nodes if node.kind in ("branch", "main")} == {"main", "v1", "v1-more"}
    assert ("branch:v1", "branch:v1-more", "") in net.lines
