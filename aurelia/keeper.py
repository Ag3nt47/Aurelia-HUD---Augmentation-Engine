"""Keeps Aurelia running, on Windows.

The ``aurelia`` command starts this and is done, so that closing the terminal does not end her. This starts her,
waits, and looks at how she ended. When she was told to end, or was ended by someone, that is that. When she fell
over, what she wrote last is kept in ``crashes`` in her folder and she is started again, up to three times in ten
minutes; after that a box says where to read about it. Nothing of it leaves the computer.

It uses nothing but Python, so that whatever made her fall cannot make this fall.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path

from .spatial.paths import data_dir

KEPT, FELL, RECEIPT = "AURELIA_KEPT", "AURELIA_FELL", "AURELIA_RECEIPT"
TIMES, WITHIN_S, KEEP = 3, 600.0, 10
RUNNING = 3                                     # how it ends when there already is one
#: Ended on purpose: by herself, for wrong words, with Ctrl+C or its window, and when the person signs out.
MEANT = {0, 2, 0xC000013A, 0x40010004, 0x40010005}
#: In words, what Windows says of a program that fell.
WHY = {0xC0000005: "it touched memory that was not its own", 0xC0000409: "one of its libraries gave up", 0xC00000FD: "it ran out of stack", 0xC0000374: "its memory was damaged",
       0xC0000017: "there was no memory left", 0x80000003: "one of its libraries gave up", 0xC0000135: "a file it needs is missing", 0xC0000142: "a library did not start"}
ALONE = {"creationflags": 0x00000008 | 0x00000200} if sys.platform == "win32" else {"start_new_session": True}     # detached
UNSEEN = {"creationflags": 0x08000000} if sys.platform == "win32" else {}


def fell(code: int, tail: str) -> bool:
    """Whether she fell over. 1 is what the Task Manager gives a program it ends, and Python one with an error."""
    code &= 0xFFFFFFFF
    return code not in MEANT and (code != 1 or "Traceback" in tail)


def reason(code: int) -> str:
    code &= 0xFFFFFFFF
    return WHY.get(code, "an error in her own code" if code == 1 else f"Windows code 0x{code:08X}")


def last_lines(log: Path, most: int = 200_000) -> str:
    try:
        with open(log, "rb") as file:
            file.seek(max(0, log.stat().st_size - most))
            return file.read().decode("utf-8", "replace")
    except OSError:
        return ""


def note(home: Path, code: int, ran: float, tail: str) -> Path:
    folder = home / "crashes"
    folder.mkdir(parents=True, exist_ok=True)
    from . import __version__
    name = folder / time.strftime("%Y-%m-%d %H-%M-%S.txt")
    name.write_text(f"Aurelia {__version__} stopped without meaning to: {reason(code)} (code 0x{code & 0xFFFFFFFF:08X}), after {ran:.0f} seconds.\n"
                    f"Python {sys.version.split()[0]}, {sys.platform} {'.'.join(map(str, sys.getwindowsversion()[:3])) if sys.platform == 'win32' else ''}\n\nWhat she wrote last:\n\n{tail}", encoding="utf-8")
    for old in sorted(folder.glob("*.txt"))[:-KEEP]:
        old.unlink(missing_ok=True)
    return name


def only_one(home: Path, wait_s: float = 12.0) -> bool:
    """Whether this is the only one. One that is just ending, to be replaced by this, is waited for."""
    if sys.platform != "win32":
        return True
    import ctypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype, kernel.CreateMutexW.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    mutex = kernel.CreateMutexW(None, False, "Local\\Aurelia-" + hashlib.sha256(str(home).lower().encode()).hexdigest()[:16])
    return not mutex or kernel.WaitForSingleObject(mutex, int(wait_s * 1000)) in (0, 0x80)     # ours now, or left by one that was killed


def keep(argv: list[str], home: Path, start=None, now=time.monotonic, tell=None) -> int:
    log = home / "last-run.log"
    env, first, falls = {**os.environ, KEPT: "1", "PYTHONIOENCODING": "utf-8"}, True, []
    env.pop(FELL, None)
    while True:
        try:
            os.replace(log, home / "run-before.log")
        except OSError:
            pass
        began = now()
        with open(log, "ab") as out:
            code = (start or _start)(argv, env, out)
        _pointer_back()
        tail = last_lines(log)
        if not fell(code, tail):
            return code
        written = note(home, code, now() - began, tail)
        if first and env.get(RECEIPT) and os.path.dirname(env[RECEIPT]) and not os.path.exists(env[RECEIPT]) and now() - began < 90:
            return code or 1                    # a new version that does not come up: the update takes it back
        env.pop(RECEIPT, None)
        first, env[FELL] = False, str(written)
        falls = [at for at in falls if now() - at < WITHIN_S] + [now()]
        if len(falls) >= TIMES:
            (tell or _tell)(f"Aurelia stopped {len(falls)} times in a short while, so I leave her off.\n\nWhat happened is written in\n{written}")
            return code
        time.sleep(1.0 if start is None else 0)


def _start(argv: list[str], env: dict, out) -> int:
    return subprocess.Popen([sys.executable, "-X", "faulthandler", "-m", "aurelia.spatial", "--assistant", *argv], env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=out, **UNSEEN).wait()


def _pointer_back() -> None:
    """The one that watches over the pointer may have been ended together with her."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.SystemParametersInfoW(0x57, 0, None, 0)


def _tell(words: str) -> None:
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, words, "Aurelia", 0x30 | 0x10000)       # a warning, in front


def launch(argv: list[str], wait_s: float = 10.0) -> int:
    """The ``aurelia`` command: starts her apart from this terminal, and says so."""
    home = data_dir()
    home.mkdir(parents=True, exist_ok=True)
    keeper = subprocess.Popen([sys.executable, "-m", "aurelia.keeper", *argv], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **ALONE)
    print("Aurelia is starting. You can close this window; end her from her icon by the clock.")
    try:
        code = keeper.wait(wait_s)
    except subprocess.TimeoutExpired:
        return 0
    if code == RUNNING:
        print("She is already running: look for her icon by the clock.")
        return 0
    if code:
        print(last_lines(home / "last-run.log", 6000), file=sys.stderr)
    return code


def main(argv: list[str]) -> int:
    home = data_dir()
    home.mkdir(parents=True, exist_ok=True)
    if not only_one(home, 12.0 if os.environ.get(RECEIPT) else 1.0):
        return RUNNING
    return keep(argv, home)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
