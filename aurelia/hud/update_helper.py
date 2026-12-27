"""Puts a new version in the place of the old one, once the old one has ended.

This file is copied out of Aurelia and run by itself, so it uses nothing but Python. It is given one
file that says what to do, and leaves behind how it went. Order: wait for the old version to end; put
the new one in place; start it; wait until it says that it runs. If it does not, everything goes
back as it was and the old version is started again.
"""

import json
import os
import subprocess
import sys
import time

QUIET = {"creationflags": 0x08000000} if sys.platform == "win32" else {}                         # no console window
APART = {"creationflags": 0x08000000 | 0x00000200} if sys.platform == "win32" else {"start_new_session": True}


def alive(pid):
    if sys.platform == "win32":
        import ctypes
        kernel = ctypes.windll.kernel32
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return False
        waiting = kernel.WaitForSingleObject(ctypes.c_void_p(handle), 0) == 0x102
        kernel.CloseHandle(ctypes.c_void_p(handle))
        return waiting
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:  # one that has ended but was not yet collected by its parent has ended
        with open("/proc/%d/stat" % pid) as stat:
            return stat.read().rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, IndexError):
        return True


def git(plan, *words):
    done = subprocess.run(["git", "-C", plan["repo"], *words], capture_output=True, text=True, timeout=120, **QUIET)
    if done.returncode:
        raise RuntimeError("git %s: %s" % (words[0], done.stderr.strip()[-300:]))
    return done.stdout.strip()


def move(old, new):
    """Renames a folder. Windows may still hold a file of it for a moment."""
    for attempt in range(20):
        try:
            os.rename(old, new)
            return
        except OSError:
            if attempt == 19:
                raise
            time.sleep(0.5)


def put_in(plan):
    if plan["needs"]:
        done = subprocess.run([plan["python"], "-m", "pip", "install", "--disable-pip-version-check", "-q", *plan["needs"]], capture_output=True, text=True, timeout=1800, **QUIET)
        if done.returncode:
            raise RuntimeError("pip: " + done.stderr.strip()[-300:])
    if plan["kind"] == "git":
        if git(plan, "rev-parse", "HEAD") != plan["old"]:
            raise RuntimeError("the folder has moved on by itself")
        git(plan, "merge", "--ff-only", "--quiet", plan["new"])
    else:
        move(plan["package"], plan["previous"])
        try:
            move(plan["next"], plan["package"])
        except OSError:
            move(plan["previous"], plan["package"])
            raise


def take_out(plan):
    if plan["kind"] == "git":
        if git(plan, "rev-parse", "HEAD") == plan["new"]:
            git(plan, "reset", "--keep", "--quiet", plan["old"])   # never touches changes of the person's own
    elif os.path.isdir(plan["previous"]):
        if os.path.isdir(plan["package"]):
            move(plan["package"], plan["next"])
        move(plan["previous"], plan["package"])


def start(plan, receipt=""):
    env = dict(os.environ)
    env.pop("AURELIA_RECEIPT", None)
    if receipt:
        env["AURELIA_RECEIPT"] = receipt
    with open(plan["log"], "ab") as log:
        return subprocess.Popen(plan["start"], cwd=plan["folder"], env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, **APART)


def end(child):
    """Ends it with all it started: on Windows that is one that keeps her running, and she herself."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(child.pid)], capture_output=True, timeout=20, **QUIET)
    if child.poll() is None:
        child.terminate()


def report(plan, went, why=""):
    draft = plan["result"] + ".new"
    with open(draft, "w", encoding="utf-8") as out:
        json.dump({"version": plan["version"], "went": went, "why": why, "news": plan["news"]}, out)
    os.replace(draft, plan["result"])


def main(path):
    with open(path, encoding="utf-8") as given:
        plan = json.load(given)
    ends = time.monotonic() + plan["patience"]
    while alive(plan["pid"]):
        if time.monotonic() > ends:
            report(plan, "waiting", "the old version did not end")
            return 1
        time.sleep(0.2)
    receipt = plan["result"] + ".receipt"
    if os.path.exists(receipt):
        os.remove(receipt)
    placed = False
    try:
        put_in(plan)
        placed = True
        report(plan, "installed")          # read by the new version when it has started
        child = start(plan, receipt)
        ends = time.monotonic() + plan["patience"]
        while not os.path.exists(receipt):
            if child.poll() is not None:
                raise RuntimeError("the new version ended at once")
            if time.monotonic() > ends:
                end(child)
                try:
                    child.wait(15)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(15)
                raise RuntimeError("the new version did not get going")
            time.sleep(0.2)
        os.remove(receipt)
        return 0
    except Exception as error:
        why = str(error)
        try:
            if placed:
                take_out(plan)
        except Exception as worse:
            why += "; and it could not be undone: %s" % worse
        report(plan, "undone", why)
        start(plan)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
