"""The edges of the computer: what is new there is told as a fact with its evidence. No network is used and nothing is changed."""

import os
import sys
import time
from collections import namedtuple

import pytest

from aurelia.sense import containers
from aurelia.sense.calls import using
from aurelia.sense.programs import Programs
from aurelia.sense.sentinel import Devices, Lines, Logins, Sentinel, failed_in, failed_in_windows, starts_here, where

Addr, Conn = namedtuple("Addr", "ip port"), namedtuple("Conn", "laddr raddr status pid")
OUT = "93.184.216.34"
DAY = 86400.0
T0 = 1_772_000_000.0


class System:
    """A psutil with these programs and lines."""
    class Error(Exception):
        pass

    def __init__(self):
        self.names, self.held = {10: ("chrome.exe", r"C:\Apps\Chrome\121.0.1\chrome.exe"), 11: ("tool", "/tmp/x/tool")}, []

    def net_connections(self, kind):
        assert kind == "tcp"
        return self.held

    def Process(self, pid):
        if pid not in self.names:
            raise self.Error()
        name, path = self.names[pid]
        return type("P", (), {"name": lambda s: name, "exe": lambda s: path})()

    def out(self, pid, ip=OUT, port=443, mine=50000, status="ESTABLISHED"):
        self.held.append(Conn(Addr("192.168.1.5", mine), Addr(ip, port), status, pid))

    def listen(self, pid, port, ip="0.0.0.0"):
        self.held.append(Conn(Addr(ip, port), (), "LISTEN", pid))


class Quiet:
    place: dict = {}
    def read(self, since, now):
        return [], ""


class NoDevices:
    held = ([], [])
    def read(self):
        return self.held


def watched(system, tmp_path=None, starts=lambda: {}, **more):
    """A sentinel that has seen the three days it learns in."""
    made = Sentinel(tmp_path / "edges.json" if tmp_path else None, system, logins=more.pop("logins", Quiet()), devices=more.pop("devices", NoDevices()), starts=starts, **more)
    for day in range(3):
        assert made.look(day * DAY, T0 + day * DAY) == [] or day == 2
    assert not made.learning
    return made


def look(made, n=1):
    return made.look(3 * DAY + n * 1000, T0 + 2 * DAY + n * 1000)


def test_where_an_address_is():
    assert [where(a) for a in ("127.0.0.1", "::1", "192.168.1.9", "fe80::1%eth0", "8.8.8.8", "::ffff:8.8.8.8", "0.0.0.0", "rubbish")] == ["here", "here", "near", "near", "out", "out", "near", "here"]


def test_a_program_that_never_went_out_is_told_once_with_its_evidence_and_an_update_is_no_other():
    system = System()
    system.out(10)
    made = watched(system)
    system.out(11, port=443)
    found = look(made)
    assert [one.what for one in found] == ["tool went out to the internet. I had not seen it do that before."]
    assert ("To", f"{OUT}, port 443") in found[0].evidence and ("Its file", "/tmp/x/tool") in found[0].evidence and found[0].unknown and not found[0].raised
    assert look(made, 2) == [] and made.state.out == {"chrome": {OUT}, "tool": {OUT}}
    system.names[12] = ("chrome.exe", r"C:\Apps\Chrome\122.0.7\chrome.exe")
    system.out(12)
    assert look(made, 3) == []
    system.names[13] = ("chrome.exe", r"C:\Users\me\Temp\chrome.exe")               # the same name from another place is another program
    system.out(13)
    assert len(look(made, 4)) == 1


def test_an_odd_port_is_told_and_a_program_that_uses_any_port_soon_is_not():
    system = System()
    system.out(10)
    made = watched(system)
    system.out(10, port=6667)
    assert [one.what for one in look(made)] == ["chrome went out to port 6667, which is not a common one and new for it."]
    told = []
    for n in range(20):
        system.out(10, port=20000 + n)
        told += look(made, n + 2)
    assert told and len(told) < 8 and all(one.more for one in told)          # no second line about it that day


def test_many_odd_ports_at_once_are_one_finding():
    system = System()
    system.out(10)
    made = watched(system)
    for n in range(30):
        system.out(10, port=20000 + 977 * n % 12000, mine=50000 + n)
    found = look(made)
    assert [one.what for one in found] == ["chrome went out to several ports that are not common ones and new for it."] and not found[0].more
    assert "port 20000" in dict(found[0].evidence)["To"] and "port 20977" in dict(found[0].evidence)["To"]
    assert look(made, 2) == []


@pytest.mark.parametrize("first, then, same", [
    ("/tmp/.mount_ObsidiAaBbCc/obsidian", "/tmp/.mount_ObsidiXy12Qq/obsidian", True),
    ("/tmp/.mount_ObsidiAaBbCc/obsidian", "/tmp/.mount_OtherAXy12Qq/obsidian", False),
    ("/tmp/_MEI1a2b3c/tool", "/tmp/_MEIzYxWvU/tool", True),
    ("/nix/store/" + "a1b2" * 8 + "-firefox-121.0/bin/firefox", "/nix/store/" + "z9y8" * 8 + "-firefox-122.0/bin/firefox", True),
    ("/nix/store/" + "a1b2" * 8 + "-firefox-121.0/bin/x", "/nix/store/" + "z9y8" * 8 + "-other-122.0/bin/x", False),
    (r"C:\\T\{0a1b2c3d-1111-2222-3333-444455556666}\x.exe", r"C:\\T\{ffffffff-1111-2222-3333-444455556666}\x.exe", True),
    ("/opt/one/tool", "/opt/two/tool", False)])
def test_a_folder_named_by_chance_makes_no_other_program(first, then, same):
    system = System()
    system.names = {10: ("tool", first), 11: ("tool", then)}
    system.out(10)
    made = watched(system)
    system.out(11, mine=50001)
    assert bool(look(made)) is not same


def test_her_own_the_near_ones_and_what_comes_in_are_not_outgoing():
    system = System()
    system.listen(11, 8000)
    system.out(11, port=51000, mine=8000)               # somebody else came to its port
    system.out(11, ip="192.168.1.20", port=9999)
    system.out(11, ip="127.0.0.1", port=9999)
    system.out(10)
    lines = Lines(system, own=lambda: [10])
    out, listens = lines.read()
    assert out == [(11, "192.168.1.20", 9999)] and listens == [(11, "0.0.0.0", 8000)]


def test_a_new_open_port_is_told_loopback_is_not_and_ports_by_chance_count_as_one():
    system = System()
    made = watched(system)
    system.listen(11, 5432)
    system.listen(11, 7777, "127.0.0.1")
    found = look(made)
    assert [one.what for one in found] == ["tool now listens on port 5432 (a database), open to the network."] and "firewall" in found[0].unknown
    system.listen(11, 50001)
    system.listen(11, 50002)
    assert len(look(made, 2)) == 1
    system.listen(None, 2222)
    nameless = look(made, 3)
    assert nameless[0].what.startswith("A program I cannot name now listens on port 2222") and made.state.nameless


def test_the_first_days_are_silent_and_what_was_learned_survives_a_restart(tmp_path):
    system = System()
    system.out(10)
    system.listen(11, 8000)
    first = Sentinel(tmp_path / "edges.json", system, logins=Quiet(), devices=NoDevices(), starts=lambda: {})
    assert first.look(0, T0) == [] and first.learning
    made = watched(system, tmp_path)
    made.save()
    again = Sentinel(tmp_path / "edges.json", system, logins=Quiet(), devices=NoDevices(), starts=lambda: {})
    assert not again.learning and again.look(1e6, T0 + 2 * DAY + 10) == []
    assert "93.184" not in (tmp_path / "edges.json").read_text()                    # where to is not kept
    if os.name == "posix":
        assert (tmp_path / "edges.json").stat().st_mode & 0o077 == 0
    (tmp_path / "edges.json").write_text("{broken")
    assert Sentinel(tmp_path / "edges.json", system).learning
    again.forget()
    assert again.learning and not (tmp_path / "edges.json").exists()


def test_one_part_that_fails_does_not_stop_the_others_and_what_is_slow_is_asked_seldom():
    system = System()
    made = watched(system)
    system.net_connections = lambda kind: 1 / 0
    class Slow:
        def read(self):
            time.sleep(0.03)
            return ["Zoom"], []
    made.devices = Slow()
    assert [one.key for one in look(made)] == ["microphone zoom"]
    assert made._due["devices"] - (3 * DAY + 1000) >= 25


# -- microphone and camera

def test_windows_says_who_has_a_device_dictation_too():
    store = {"C:#Program Files#Zoom#bin#Zoom.exe": 0, "Microsoft.Windows.Search_cw5n1h2txyewy": 0, "C:#Old#old.exe": 5}
    assert using(store, "x") == ["Zoom"] and using(store, "x", talk=False) == ["Zoom", "Search"]


PACTL = '''Source Output #41
\tSource: 3
\tCorked: no
\tProperties:
\t\tapplication.name = "Firefox"
\t\tapplication.process.id = "900"
Source Output #42
\tSource: 7
\tCorked: no
\tProperties:
\t\tapplication.name = "Desktop recorder"
\t\tapplication.process.id = "901"
Source Output #43
\tSource: 3
\tCorked: no
\tProperties:
\t\tapplication.name = "Aurelia"
\t\tapplication.process.id = "77"
'''


def test_linux_microphone_the_sound_card_first_and_the_sound_server_only_then(tmp_path):
    status = tmp_path / "card0" / "pcm0c" / "sub0" / "status"
    status.parent.mkdir(parents=True)
    status.write_text("closed\n")
    asked = []
    def ask(command):
        asked.append(command)
        return "3\tmic\n7\tspeakers.monitor\n" if "short" in command else PACTL
    devices = Devices(own=lambda: [77], sound=tmp_path, ask=ask)
    assert devices.microphone() == [] and not asked
    status.write_text("state: RUNNING\nowner_pid   : 1234\n")
    assert devices.microphone() == ["Firefox"]          # not what records the speakers, and not her own ear
    proc = tmp_path / "proc" / "1234"
    proc.mkdir(parents=True)
    (proc / "comm").write_text("arecord\n")
    bare = Devices(own=lambda: [77], sound=tmp_path, proc=tmp_path / "proc", ask=lambda command: "")
    assert bare.microphone() == ["arecord"]             # no sound server: whoever opened the card
    assert Devices(sound=tmp_path / "none").microphone() is None


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="/proc")
def test_linux_camera_who_has_the_device_open(tmp_path):
    dev, proc, module = tmp_path / "dev", tmp_path / "proc", tmp_path / "refcnt"
    dev.mkdir()
    for pid, name in (("50", "cheese"), ("51", "quiet"), ("52", "aurelia")):
        (proc / pid / "fd").mkdir(parents=True)
        (proc / pid / "comm").write_text(name + "\n")
    os.symlink(dev / "video0", proc / "50" / "fd" / "3")
    os.symlink(dev / "video0", proc / "52" / "fd" / "3")
    os.symlink("/dev/null", proc / "51" / "fd" / "0")
    devices = Devices(own=lambda: [52], dev=dev, proc=proc, module=module)
    assert devices.camera() == []                       # no camera there
    (dev / "video0").touch()
    assert devices.camera() == ["cheese"]
    module.write_text("0\n")
    assert devices.camera() == []


def test_a_program_that_never_used_the_camera_is_told_and_one_that_does_is_not_again():
    devices = NoDevices()
    made = watched(System(), devices=devices)
    devices.held = (None, ["Zoom"])
    assert [one.what for one in look(made)] == ["Zoom is using the camera. I had not seen it do that before."]
    devices.held = (None, [])
    look(made, 2)
    devices.held = (None, ["Zoom"])
    assert look(made, 3) == [] and made.state.camera == ["Zoom"] and made.state.microphone is None


# -- sign-ins

LOG = """Mar  2 10:00:01 box sshd[1]: Failed password for root from 203.0.113.7 port 4000 ssh2
Mar  2 10:00:02 box sshd[1]: Failed password for invalid user hunter2 from 9.9.9.9 port 1 ssh2 from 203.0.113.8 port 4001 ssh2
Mar  2 10:00:03 box sshd[1]: message repeated 3 times: [ Failed password for root from 203.0.113.7 port 4002 ssh2]
Mar  2 10:00:04 box sshd[1]: Accepted password for me from 192.168.1.4 port 4003 ssh2
Mar  2 10:00:05 box sudo: pam_unix(sudo:auth): authentication failure; Failed password for x from 1.1.1.1 port 1 ssh2
"""


def test_failed_sign_ins_are_counted_by_the_address_the_system_wrote_not_the_one_in_a_name():
    assert failed_in(LOG) == ["203.0.113.7", "203.0.113.8", "203.0.113.7", "203.0.113.7", "203.0.113.7"]


def test_the_log_is_read_on_from_where_it_was_and_from_the_start_when_a_new_one_was_begun(tmp_path):
    log = tmp_path / "auth.log"
    log.write_text(LOG)
    logins = Logins(files=[str(log)], platform="linux")
    assert logins.read(0, 100) == ([], "")              # what is old is no news
    with log.open("a") as out:
        out.write(LOG[:LOG.index("\n") + 1] + "Mar  2 10:01 box sshd[1]: Failed passw")
    assert logins.read(100, 200)[0] == ["203.0.113.7"]
    with log.open("a") as out:
        out.write("ord for x from 203.0.113.9 port 2 ssh2\n")
    assert logins.read(200, 300)[0] == ["203.0.113.9"]
    log.write_text(LOG[:LOG.index("\n") + 1])
    assert logins.read(300, 400)[0] == ["203.0.113.7"]


def test_a_log_that_is_not_readable_is_said_so_and_no_command_is_started(tmp_path):
    ran = []
    run = lambda command: (ran.append(command), (0, ""))[1]
    assert "administrators" in Logins(run, files=[], platform="linux", journals=lambda: False).read(0, 10)[1] and not ran
    found, why = Logins(lambda c: (0, "Failed password for me from 10.0.0.9 port 22 ssh2\n"), files=[], platform="linux", journals=lambda: True).read(0, 10)
    assert found == ["10.0.0.9"] and why == ""


EVENT = "<Event xmlns='x'><System><EventID>4625</EventID></System><EventData><Data Name='TargetUserName'>secret</Data><Data Name='LogonType'>{}</Data><Data Name='IpAddress'>{}</Data></EventData></Event>"


def test_windows_counts_only_what_came_over_the_network_and_does_not_ask_a_closed_log_twice():
    assert failed_in_windows(EVENT.format(2, "127.0.0.1") + EVENT.format(10, "203.0.113.7") + EVENT.format(3, "-")) == ["203.0.113.7", "an address that is not given"]
    ran = []
    def run(command):
        ran.append(command[2])
        return (5, "") if command[2] == "Security" else (0, "<Event><EventData><Data Name='payload'>Failed password for bob from 203.0.113.5 port 50 ssh2</Data></EventData></Event>")
    logins = Logins(run, platform="win32")
    for _ in range(2):
        found, why = logins.read(0, 10)
        assert found == ["203.0.113.5"] and "administrator" in why
    assert ran == ["Security", "OpenSSH/Operational", "OpenSSH/Operational"]


def test_several_failures_are_one_sober_line_without_the_names_that_were_tried():
    logins = Quiet()
    made = watched(System(), logins=logins)
    logins.read = lambda since, now: (["203.0.113.7", "203.0.113.7"], "")
    assert look(made) == []                             # two is somebody who mistypes
    logins.read = lambda since, now: (["203.0.113.7", "203.0.113.8", "203.0.113.7"], "")
    found = made.look(3 * DAY + 2000, T0 + 2 * DAY + 2000)
    assert len(found) == 1 and found[0].raised and "from 2 addresses" in found[0].what and "mistypes" in found[0].unknown
    assert not any(word in str(found[0]).lower() for word in ("attack", "hacker", "intruder", "threat"))
    assert look(made, 3) == [] and made.state.failed == 8       # told, and not again within the hour


# -- what starts with the computer

@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="XDG folders")
def test_a_new_entry_and_a_changed_one_are_told_a_newer_version_and_the_first_look_are_not(tmp_path):
    auto = tmp_path / "home" / ".config" / "autostart"
    auto.mkdir(parents=True)
    entry = lambda name, does, more="": (auto / f"{name}.desktop").write_text(f"[Desktop Entry]\nName={name.title()}\nExec={does}\n{more}")
    entry("chat", "/opt/chat-1.2/chat")
    entry("old", "/opt/old", "Hidden=true\n")
    listed = lambda: starts_here(tmp_path / "home", tmp_path / "etc")
    assert list(listed().values()) == [("Chat", "/opt/chat-1.2/chat")]
    made = Sentinel(None, System(), logins=Quiet(), devices=NoDevices(), starts=listed)
    assert made.look(0, T0) == []
    entry("chat", "/opt/chat-1.3/chat")
    assert made.look(400, T0 + 400) == []
    entry("helper", "/tmp/helper --token=ghp_abcdefghijklmnopqrstuvwxyz0123456789")
    entry("chat", "/tmp/chat")
    found = {one.what: one for one in made.look(800, T0 + 800)}
    assert set(found) == {"Helper now starts with the computer.", "Chat still starts with the computer, but with another command than before."}
    assert "ghp_abc" not in str(found)
    for n in "abcde":
        entry(f"part{n}", "/x")
    assert [one.what for one in made.look(1200, T0 + 1200)] == ["5 new things start with the computer."]


# -- programs and containers

def test_programs_are_walked_a_little_at_a_time_and_counted_by_name():
    psutil = pytest.importorskip("psutil")
    walk = Programs()
    steps = 1
    while not walk.step(0.0005):
        steps += 1
        assert steps < 5000
    me = walk.table[psutil.Process().name().removesuffix(".exe")]
    assert os.getpid() in me.pids and me.memory > 1e7
    assert not walk.step()                              # a new round only after a while
    end = time.monotonic() + 0.7
    while time.monotonic() < end:
        pass
    assert walk.whole()[me.name].cores > 0.3


def test_a_process_that_does_not_answer_counts_for_nothing_and_stops_nobody():
    class Shut:
        def __getattr__(self, name):
            raise System.Error()
        def name(self):
            return "svchost.exe"
    class Shy(System):
        def pids(self):
            return [1, 99]
        def Process(self, pid):
            if pid == 1:
                return Shut()
            raise self.Error()
    walk = Programs(Shy())
    assert walk.whole()["svchost"].memory == 0 and list(walk.whole()) == ["svchost"]


def test_containers_come_with_what_they_hold_and_a_silent_docker_is_none():
    def run(command, seconds):
        return 0, "db\t512MiB / 8GiB\nweb\t1.5GiB / 8GiB\n" if command[1] == "stats" else "db\tpostgres\trunning\tUp 2 hours\nold\talpine\texited\tExited (0)\nweb\tnginx\trunning\tUp\nbroken line\n"
    assert [one.name for one in containers.read(run)] == ["web", "db", "old"]
    assert containers.read(lambda command, seconds: (1, "")) is None
    assert not containers.PLAIN.fullmatch("web; rm -rf /") and not containers.PLAIN.fullmatch("-f")


def test_a_look_at_this_very_computer_works_and_costs_little():
    pytest.importorskip("psutil")
    made = Sentinel(None)
    assert made.look() == [] and set(made.cost) == set(Sentinel.EVERY)
    assert made.cost["devices"] < 0.5 and made.cost["lines"] < 1.0
    assert made.look() == []                            # nothing is due: nothing is read
