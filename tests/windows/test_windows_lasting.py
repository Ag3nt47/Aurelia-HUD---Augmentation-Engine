"""Does she last? The real program: an admin prompt comes up, she gets stuck, she falls over, she runs for a while."""

import ctypes
import json
import os
import subprocess
import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("needs a Windows desktop", allow_module_level=True)

from ctypes import wintypes  # noqa: E402

from test_windows_staying import owner, shown  # noqa: E402

user, gdi = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32")
kernel, nt = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("ntdll")
for name in ("CreateDesktopW", "OpenInputDesktop", "GetThreadDesktop", "LoadCursorW", "GetDC", "CreateCompatibleDC"):
    getattr(user if name != "CreateCompatibleDC" else gdi, name).restype = ctypes.c_void_p
kernel.OpenProcess.restype = ctypes.c_void_p
gdi.CreateDIBSection.restype = gdi.SelectObject.restype = ctypes.c_void_p
P = ctypes.c_void_p
WORDS = ["--profile", "balanced", "--brain", "none", "--listen", "off", "--no-updates", "--no-research", "--voice", "system"]


def pointer_shows() -> bool:
    """Whether the arrow has a picture: drawn on black and on white, something of it is there."""
    arrow = P(user.LoadCursorW(None, P(32512)))
    head = (ctypes.c_int32 * 10)(40, 64, -64, 1 | 32 << 16, 0, 0, 0, 0, 0, 0)
    dc, bits = P(gdi.CreateCompatibleDC(None)), P()
    bitmap = P(gdi.CreateDIBSection(dc, head, 0, ctypes.byref(bits), None, 0))
    before = P(gdi.SelectObject(dc, bitmap))
    changed = False
    for ground in (0, 255):
        ctypes.memset(bits, ground, 64 * 64 * 4)
        user.DrawIconEx(dc, 0, 0, arrow, 0, 0, 0, None, 3)
        gdi.GdiFlush()
        got = ctypes.string_at(bits, 64 * 64 * 4)
        changed |= any(value != ground for index, value in enumerate(got) if index % 4 != 3)
    gdi.SelectObject(dc, before)
    gdi.DeleteObject(bitmap)
    gdi.DeleteDC(dc)
    return changed


def until(check, seconds: float):
    """How long it took, or None."""
    began = time.monotonic()
    while time.monotonic() - began < seconds:
        if check():
            return round(time.monotonic() - began, 2)
        time.sleep(0.02)
    return None


class Her:
    def __init__(self, home, keeper=False, *more):
        self.home, module = home, "aurelia.keeper" if keeper else "aurelia.spatial"
        self.log = open(home / "test.log", "ab")
        began = time.monotonic()
        self.top = subprocess.Popen([sys.executable, "-m", module, *([] if keeper else ["--assistant"]), *WORDS, *more],
                                    env={**os.environ, "LOCALAPPDATA": str(home), "AURELIA_HOME": str(home), "AURELIA_NOTE_MEMORY": "1"}, stdout=self.log, stderr=self.log)
        self.pid = self.top.pid
        if keeper:
            assert until(lambda: self.inner(), 60) is not None, self.words()
            self.pid = self.inner()
        assert until(lambda: shown(self.pid) >= 5, 90) is not None, self.words()
        print(f"lasting: she was up {time.monotonic() - began:.1f} s after being started{' through her keeper' if keeper else ''}")
        assert until(lambda: not pointer_shows(), 10) is not None, "the pointer was never hidden"

    def inner(self) -> int:
        """She herself, below the one that keeps her."""
        found = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | ForEach-Object { \"$($_.ProcessId)|$($_.ParentProcessId)|$($_.CommandLine)\" }"], capture_output=True, text=True).stdout
        rows = [line.split("|", 2) for line in found.splitlines() if line.count("|") >= 2]
        return next((int(pid) for pid, parent, line in rows if "aurelia.spatial" in line and int(parent) == self.top.pid), 0)

    def words(self) -> str:
        self.log.flush()
        return "".join(path.read_text(errors="replace")[-6000:] for path in (self.home / "test.log", self.home / "last-run.log") if path.exists())

    def alive(self, pid=0) -> bool:
        handle = kernel.OpenProcess(0x00100000, False, pid or self.pid)
        if not handle:
            return False
        try:
            return kernel.WaitForSingleObject(P(handle), 0) == 0x102
        finally:
            kernel.CloseHandle(P(handle))

    def end(self):
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.top.pid)], capture_output=True)
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.pid)], capture_output=True)
        until(pointer_shows, 5)
        print(self.words())


@pytest.fixture(scope="module")
def her(tmp_path_factory):
    one = Her(tmp_path_factory.mktemp("home"), False, "--demo", "story")
    yield one
    one.end()


@pytest.fixture
def other_desktop():
    """What Windows does for an admin prompt: another desktop comes to the front."""
    ours = P(user.GetThreadDesktop(kernel.GetCurrentThreadId()))
    theirs = P(user.CreateDesktopW("prompt", None, None, 0, 0x10000000, None))
    assert theirs.value, ctypes.get_last_error()
    yield lambda on: user.SwitchDesktop(theirs if on else ours)
    user.SwitchDesktop(ours)
    user.CloseDesktop(theirs)


def test_a_prompt_gives_the_pointer_back_at_once_and_she_goes_on_after_it(her, other_desktop):
    time.sleep(4)
    before = shown(her.pid)
    assert not pointer_shows()
    assert other_desktop(True)
    back = until(pointer_shows, 5)
    gone = until(lambda: shown(her.pid) == 0, 5)
    print(f"lasting: the pointer was back after {back} s and her windows gone after {gone} s")
    time.sleep(2)
    still = pointer_shows()
    assert other_desktop(False)
    hidden = until(lambda: not pointer_shows(), 5)
    here = until(lambda: shown(her.pid) >= 5, 10)
    print(f"lasting: after it the reticle had the pointer again after {hidden} s; her windows {before} before, {shown(her.pid)} after {here} s")
    assert back is not None and back < 0.5 and gone is not None and still
    assert hidden is not None and here is not None and her.alive()


def test_many_prompts_do_not_make_her_fall_over(her, other_desktop):
    for turn in range(30):
        other_desktop(True)
        time.sleep(0.05 + turn % 5 * 0.12)
        other_desktop(False)
        time.sleep(0.05 + turn % 4 * 0.15)
        assert her.alive(), her.words()
    assert until(lambda: not pointer_shows(), 5) is not None
    assert until(lambda: shown(her.pid) >= 5, 10) is not None


def test_a_real_admin_prompt(her):
    """Only where this computer asks at all."""
    import winreg
    place = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, place, 0, winreg.KEY_ALL_ACCESS) as key:
        had = {}
        for name in ("EnableLUA", "ConsentPromptBehaviorAdmin", "ConsentPromptBehaviorUser", "PromptOnSecureDesktop"):
            try:
                had[name] = winreg.QueryValueEx(key, name)[0]
            except OSError:
                pass
        print("lasting: how Windows asks here:", had)
        if not had.get("EnableLUA"):
            pytest.skip("Windows never asks on this computer")
        for name, value in (("ConsentPromptBehaviorAdmin", 2), ("ConsentPromptBehaviorUser", 1), ("PromptOnSecureDesktop", 1)):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, value)
        try:
            # A program without admin rights asks for them. A task may be told to run without.
            for words in (["/create", "/f", "/tn", "ask", "/sc", "once", "/st", "00:00", "/it", "/rl", "LIMITED", "/tr", "powershell -NoProfile -WindowStyle Hidden -Command Start-Process cmd -Verb RunAs"], ["/run", "/tn", "ask"]):
                done = subprocess.run(["schtasks", *words], capture_output=True, text=True, timeout=30)
                print("lasting:", (done.stdout + done.stderr).strip())
            asked = until(lambda: "consent.exe" in subprocess.run(["tasklist"], capture_output=True, text=True).stdout.lower(), 25)
            if asked is None:
                pytest.skip("it would not ask")
            back = until(pointer_shows, 8)
            print(f"lasting: a real prompt; the pointer was back after {back} s; her windows {shown(her.pid)}")
            time.sleep(1)
            still = pointer_shows()
        finally:
            subprocess.run(["taskkill", "/F", "/IM", "consent.exe"], capture_output=True)
            for name, value in had.items():
                winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, value)
    assert back is not None and still
    print("lasting: the reticle came back after", until(lambda: not pointer_shows(), 15))
    assert her.alive()


def test_stuck_she_does_not_keep_the_pointer(her):
    handle = P(kernel.OpenProcess(0x1F0FFF, False, her.pid))
    nt.NtSuspendProcess(handle)
    back = until(pointer_shows, 12)
    nt.NtResumeProcess(handle)
    again = until(lambda: not pointer_shows(), 8)
    kernel.CloseHandle(handle)
    print(f"lasting: stuck, the pointer was back after {back} s, and hidden {again} s after she went on")
    assert back is not None and again is not None and her.alive()


def test_she_does_not_grow(her):
    """Windows ends a program that holds ten thousand drawing objects."""
    handle = P(kernel.OpenProcess(0x1F0FFF, False, her.pid))
    size = (ctypes.c_size_t * 10)()
    ctypes.WinDLL("psapi").GetProcessMemoryInfo.argtypes = [P, P, wintypes.DWORD]

    def now() -> dict:
        count = wintypes.DWORD()
        kernel.GetProcessHandleCount(handle, ctypes.byref(count))
        ctypes.WinDLL("psapi").GetProcessMemoryInfo(handle, size, ctypes.sizeof(size))
        return {"drawing": user.GetGuiResources(handle, 0), "windows": user.GetGuiResources(handle, 1), "handles": count.value, "MB": size[2] >> 20, "her own MB": size[9] >> 20}
    apps = []
    for name in ("notepad", "mspaint", "charmap", "taskmgr"):
        try:
            apps.append(subprocess.Popen([name]))
        except OSError as error:
            print("lasting:", name, error)
    seen, began, turn = [], time.monotonic(), 0
    while time.monotonic() - began < 330:
        for step in range(60):
            user.SetCursorPos(100 + (turn * 173 + step * 11) % 1400, 80 + (turn * 97 + step * 5) % 850)
            time.sleep(0.03)
        turn += 1
        time.sleep(1.2)
        assert her.alive(), her.words()
        if turn % 12 == 0:
            seen.append(now())
            print("lasting:", round(time.monotonic() - began), "s", json.dumps(seen[-1]))
    largest = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {her.pid}).Modules | Sort-Object ModuleMemorySize -Descending | Select-Object -First 14 | "
                              "ForEach-Object { \"$([int]($_.ModuleMemorySize / 1MB)) MB $($_.ModuleName)\" }"], capture_output=True, text=True, timeout=60).stdout.split("\n")
    print("lasting: the largest parts loaded into her:", "; ".join(line.strip() for line in largest if line.strip()))
    child = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*aurelia.*' } | "
                            "ForEach-Object { \"$([int]($_.WorkingSetSize / 1MB)) MB $($_.CommandLine.Substring([Math]::Max(0, $_.CommandLine.IndexOf('aurelia.'))).Split(' ')[0])\" }"], capture_output=True, text=True, timeout=60).stdout.split("\n")
    print("lasting: each of her programs:", "; ".join(line.strip() for line in child if line.strip()))
    her.log.flush()
    notes = [line.strip() for line in (her.home / "test.log").read_text(errors="replace").splitlines() if line.startswith("memory:")]
    print("lasting: what her memory went to as she started:", " | ".join(note[8:] for note in notes[:40]))
    words = her.words()
    print("lasting: refused calls written down in this run:", words.count("code 0x8001010d"), "; real faults:", words.count("access violation"))
    for app in apps:
        app.kill()
    kernel.CloseHandle(handle)
    first, last = seen[len(seen) // 3], seen[-1]
    assert last["drawing"] < first["drawing"] + 150 and last["windows"] < first["windows"] + 150 and last["handles"] < first["handles"] + 400
    # Her picture model comes when she looks at a picture and is let go again: some 470 MB that are there at one reading
    # and gone at the next. What grows for good raises the lowest reading, so the lowest of the last third is held
    # against the lowest before it.
    early, late = seen[:2 * len(seen) // 3], seen[2 * len(seen) // 3:]
    assert min(one["MB"] for one in late) < min(one["MB"] for one in early) + 250, seen


def test_when_she_falls_over_she_is_back_and_it_is_written_down(tmp_path):
    subprocess.run(["taskkill", "/F", "/IM", "notepad.exe"], capture_output=True)
    one = Her(tmp_path, True)
    try:
        env = {**os.environ, "LOCALAPPDATA": str(tmp_path), "AURELIA_HOME": str(tmp_path)}
        second = subprocess.run([sys.executable, "-c", "import sys; from aurelia.keeper import launch; sys.exit(launch([]))"], env=env, capture_output=True, text=True, timeout=60)
        print("lasting: started twice:", second.stdout.split("\n")[1:2])
        assert "already running" in second.stdout
        kernel.TerminateProcess(P(kernel.OpenProcess(1, False, one.pid)), 0xC0000005)
        back = until(pointer_shows, 5)
        came = until(lambda: one.inner() not in (0, one.pid), 30)
        first, one.pid = one.pid, one.inner()
        up = until(lambda: shown(one.pid) >= 5, 60)
        print(f"lasting: fallen over, the pointer was back after {back} s, she herself after {came} s, up after {up} s")
        assert back is not None and came is not None and up is not None and first != one.pid
        note = next((tmp_path / "crashes").glob("*.txt")).read_text(encoding="utf-8")
        assert "memory that was not its own" in note
    finally:
        one.end()


def test_the_command_does_not_hold_the_terminal(tmp_path):
    env = {**os.environ, "LOCALAPPDATA": str(tmp_path), "AURELIA_HOME": str(tmp_path)}
    done = subprocess.run(["aurelia", *WORDS], env=env, capture_output=True, text=True, timeout=60)
    print("lasting:", done.stdout, done.stderr)
    assert done.returncode == 0 and "You can close this window" in done.stdout
    pids = [int(line) for line in subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*aurelia.spatial --assistant*' -and $_.Name -like 'python*' }).ProcessId"], capture_output=True, text=True).stdout.split()]
    assert any(until(lambda pid=pid: shown(pid) >= 5, 60) is not None for pid in pids[:2])
    wrong = subprocess.run(["aurelia", "--no-such-thing"], env={**env, "AURELIA_HOME": str(tmp_path / "b")}, capture_output=True, text=True, timeout=60)
    print("lasting: wrong words:", wrong.returncode, wrong.stderr[-300:])
    assert wrong.returncode == 2 and "--no-such-thing" in wrong.stderr
    for pid in pids:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)
    assert owner is not None and until(pointer_shows, 5) is not None


def test_on_the_real_lock_screen_the_pointer_is_there(tmp_path):
    """The last one: nobody can unlock this computer again. Windows shows it where it shows admin prompts."""
    one = Her(tmp_path)
    try:
        assert user.LockWorkStation()

        def locked() -> bool:
            desktop = user.OpenInputDesktop(0, False, 1)
            if desktop:
                user.CloseDesktop(P(desktop))
            return not desktop
        took = until(locked, 15)
        if took is None:
            pytest.skip("it would not lock")
        back = until(pointer_shows, 5)
        gone = until(lambda: shown(one.pid) == 0, 5)
        time.sleep(3)
        print(f"lasting: really locked after {took} s; the pointer was back {back} s later and her windows gone after {gone} s; still there: {pointer_shows()}")
        assert back is not None and back < 1.0 and gone is not None and pointer_shows() and one.alive()
    finally:
        one.end()


RACE = '''
import ctypes, sys, threading
from aurelia import faults
if sys.argv[1] == "all":
    import faulthandler
    faulthandler.enable(all_threads=True)
else:
    faults.watch()

def busy(depth=0):
    return busy(depth + 1) + 1 if depth < 60 else 0

def spin():
    while True:
        busy()

for _ in range(3):
    threading.Thread(target=spin, daemon=True).start()
refused = 0
for _ in range(int(sys.argv[2])):
    try:
        ctypes.windll.kernel32.RaiseException(0x8001010D, 0, 0, None)      # what a refused call to another program raises
    except OSError:
        refused += 1
print("refused", refused)
'''


def test_a_refused_call_is_no_fall(tmp_path):
    """Windows raises an exception for a call that is merely refused. Writing every thread's stack down for each of
    those is what made her fall over; with her own setting she lives through hundreds in a row."""
    script = tmp_path / "race.py"
    script.write_text(RACE)
    hers = subprocess.run([sys.executable, str(script), "hers", "500"], capture_output=True, text=True, timeout=240)
    print("lasting: her setting:", hers.returncode, hers.stdout.strip(), hers.stderr.count("fatal exception"), "written down")
    assert hers.returncode == 0 and "refused 500" in hers.stdout, hers.stderr[-2000:]
    try:
        every = subprocess.run([sys.executable, str(script), "all", "500"], capture_output=True, text=True, timeout=120)
        print("lasting: with every thread written down, as it was:", every.returncode, every.stdout.strip() or "fell over")
    except subprocess.TimeoutExpired:
        print("lasting: with every thread written down, as it was: did not come to an end")


EYES = r"""
import ctypes, gc, sys, time
from pathlib import Path
import numpy as np
import psutil
from aurelia.mind import eyes as module
from aurelia.mind import fetch
home = Path(sys.argv[1])
own = lambda: psutil.Process().memory_info().private >> 20
for form, files in (("the first form", module.PICTURE), ("the quicker form", module.QUICK)):
    began = time.monotonic()
    try:
        fetch.fetch(home, files, module.SOURCE)
    except (OSError, ValueError) as error:
        print("eyes:", form, "could not be fetched here:", error)
        continue
    fetched = time.monotonic() - began
    eyes = module.Eyes(2, home)
    eyes._load()
    picture = (np.random.default_rng(3).random((600, 800, 3)) * 255).astype(np.uint8)
    before = own()
    began = time.perf_counter(); eyes.see(picture); first = (time.perf_counter() - began) * 1000
    took = []
    for _ in range(8):
        began = time.perf_counter(); eyes.see(picture); took.append((time.perf_counter() - began) * 1000)
    held = own() - before
    eyes.REST_S = 0
    eyes.rest()
    time.sleep(0.5)
    left = own() - before
    ctypes.CDLL("ucrtbase")._heapmin()
    print(f"eyes: {form} ({eyes._net_of}, fetched in {fetched:.0f} s): the first look {first:.0f} ms, later ones {sorted(took)[4]:.0f} ms; "
          f"holds {held} MB; after letting go {left} MB; after the heap was pressed {own() - before} MB", flush=True)
"""


def test_what_her_eyes_hold_and_give_back(tmp_path):
    """The model that names pictures is the largest thing she holds. Measured here with both of its forms, on Windows:
    how long a look takes, what it holds, and what is left when she lets go of it."""
    script = tmp_path / "eyes.py"
    script.write_text(EYES)
    home = tmp_path / "eyes"
    home.mkdir()
    done = subprocess.run([sys.executable, str(script), str(home)], capture_output=True, text=True, timeout=600)
    print()
    print(done.stdout.strip() or "eyes: nothing was measured")
    assert done.returncode == 0, done.stderr[-3000:]
    for line in done.stdout.splitlines():
        if "after letting go" in line:
            left = int(line.split("after letting go ")[1].split(" MB")[0])
            held = int(line.split("holds ")[1].split(" MB")[0])
            # She really lets go of it. How much Windows takes back at once differs from one computer to the next:
            # 54, 57 and 151 MB were left of 485 to 582 MB in three runs. Two thirds at least, on any of them.
            assert left < max(150, held // 3), line


def test_the_light_finder_of_lettering_is_the_quicker_one_on_this_processor(tmp_path):
    """It is chosen for the processor because it took half the time on one with instructions for 8 bits. Many computers have none."""
    import platform

    import cv2
    import numpy as np

    from aurelia.mind import apart, fetch, nets
    from aurelia.mind.abilities import CATALOGUE
    files = next(one for one in CATALOGUE if one.key == "reader").files
    try:
        fetch.fetch(tmp_path, {nets.WHERE: files[nets.WHERE]}, "")
    except Exception as error:                  # noqa: BLE001 - no network says nothing about the finder
        pytest.skip(f"the whole finder could not be fetched: {error}")
    picture = np.full((540, 960, 3), 200, np.uint8)
    for n in range(12):
        cv2.putText(picture, "BAKERY 24", (40 + 300 * (n % 3), 90 + 120 * (n // 3)), cv2.FONT_HERSHEY_DUPLEX, 1.2, (30, 30, 30), 2, cv2.LINE_AA)
    given = {"x": cv2.resize(picture, (960, 544)).astype(np.float32).transpose(2, 0, 1)[None] / 127.5 - 1}
    both = {"whole": apart.load(str(tmp_path / nets.WHERE), 2, False), "light": apart.load(str(nets.LIGHT), 2, False)}
    took = {name: [] for name in both}
    for turn in range(21):                      # by turns, so that a busy moment meets both
        for name, network in both.items():
            began = time.perf_counter()
            network.run(None, given)
            took[name].append(1000 * (time.perf_counter() - began))
    half = {name: sorted(all_[1:])[10] for name, all_ in took.items()}
    print(f"finder of lettering on {platform.processor()}: whole {half['whole']:.0f} ms, light {half['light']:.0f} ms")
    assert half["light"] < half["whole"]
