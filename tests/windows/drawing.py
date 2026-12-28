"""What drawing her HUD costs on this computer: the real assistant, the pointer moved as a hand would, and where her
main program's time goes. Not a test: it prints, and the numbers go into the guide.

    python tests/windows/drawing.py [seconds]
"""

import cProfile
import io
import os
import pstats
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
home = tempfile.mkdtemp(prefix="aurelia-drawing-")
os.environ.update(AURELIA_HOME=home, LOCALAPPDATA=home)
Path(home, "welcomed").touch()

import psutil  # noqa: E402
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from aurelia.hud.assistant import Assistant  # noqa: E402
from aurelia.spatial.journal import Journal  # noqa: E402
from aurelia.spatial.scene_manager import SceneManager  # noqa: E402

SECONDS = float(sys.argv[1]) if len(sys.argv) > 1 else 8.0
app = QApplication(["drawing"])
app.setQuitOnLastWindowClosed(False)
manager = SceneManager("aurelia", journal=Journal(enabled=False))
her = Assistant(manager, profile="balanced", brain="none", listen="off", research=False, updates="off", record=False, sounds=False, hotkeys=False)
her.speaker.say = lambda sentence: None
me = psutil.Process()

if sys.platform == "win32":
    import ctypes
    put = ctypes.WinDLL("user32").SetCursorPos
else:
    from Xlib import display
    screen = display.Display()

    def put(x: int, y: int) -> None:
        screen.screen().root.warp_pointer(x, y)
        screen.sync()


def used(seconds: float, moving: bool) -> tuple[float, float, int]:
    """Her main program's own time, and Windows' time on her behalf, as shares of one core; and how often the pointer moved."""
    before, began, step = me.cpu_times(), time.perf_counter(), 0
    while time.perf_counter() - began < seconds:
        if moving:              # a sweep, a pause on something, a sweep: sixty steps a second, as a mouse reports
            step += 1
            if step % 150 < 110:
                put(200 + (step * 9) % 1100, 160 + (step * 5) % 560)
        time.sleep(1 / 60 if moving else 0.1)
    after, took = me.cpu_times(), time.perf_counter() - began
    return 100 * (after.user - before.user) / took, 100 * (after.system - before.system) / took, step


frames: list[float] = []
tick = her.reticle._tick


def timed_tick() -> None:
    frames.append(time.perf_counter())
    tick()


def smooth(what: str) -> None:
    """How evenly the reticle's frames came: a late one is a stutter the eye sees."""
    gaps = sorted((b - a) * 1000 for a, b in zip(frames, frames[1:]) if b - a < 1.0)
    frames.clear()
    if len(gaps) < 20:
        print(f"drawing: frames {what}: too few to tell ({len(gaps)})", flush=True)
        return
    at = lambda share: gaps[min(len(gaps) - 1, int(len(gaps) * share))]
    late, very = sum(g > 25 for g in gaps), sum(g > 50 for g in gaps)
    print(f"drawing: frames {what}: {len(gaps)} frames, typical gap {at(0.5):.1f} ms, 95 in 100 within {at(0.95):.1f} ms, 99 in 100 within {at(0.99):.1f} ms, "
          f"longest {gaps[-1]:.0f} ms; {late} later than 25 ms ({100 * late / len(gaps):.1f}%), {very} later than 50 ms", flush=True)


def say(what: str, cost: tuple[float, float, int]) -> None:
    print(f"drawing: {what}: {cost[0] + cost[1]:.1f}% of a core ({cost[0]:.1f}% her own, {cost[1]:.1f}% the system's for her)", flush=True)


def ui(work) -> None:
    QTimer.singleShot(0, app, work)


def script() -> None:
    try:
        time.sleep(6)
        put(1300, 700)
        time.sleep(2)
        say("at rest, nothing up", used(5, False))
        her.reticle._timer.timeout.disconnect()
        her.reticle._timer.timeout.connect(timed_tick)
        frames.clear()
        say("the pointer moving, nothing up", used(SECONDS, True))
        smooth("while the pointer moves, nothing up")
        profile = cProfile.Profile()
        ui(profile.enable)
        time.sleep(0.2)
        used(SECONDS, True)
        ui(profile.disable)
        time.sleep(0.3)
        out = io.StringIO()
        pstats.Stats(profile, stream=out).sort_stats("cumulative").print_stats(r"aurelia|PySide6|built-in", 34)
        print("drawing: where the time goes while the pointer moves (profiled, so slower):", flush=True)
        print("\n".join(line[:170] for line in out.getvalue().splitlines() if line.strip())[:7000], flush=True)
        ui(lambda: her.hear("show the storyboard", typed=True))
        ui(her.help)
        time.sleep(3)
        print("drawing: windows up:", sum(len(story.frames) for story in manager.stories.values()), flush=True)
        say("at rest, windows up", used(5, False))
        frames.clear()
        say("the pointer moving, windows up", used(SECONDS, True))
        smooth("while the pointer moves, windows up")
        mine = {t.native_id: t.name for t in threading.enumerate()}
        before = {t.id: t.user_time + t.system_time for t in me.threads()}
        used(SECONDS, True)
        spent = sorted(((t.user_time + t.system_time - before.get(t.id, 0.0), mine.get(t.id, f"a thread of the system's ({t.id})")) for t in me.threads()), reverse=True)[:7]
        print("drawing: her threads while the pointer moves, as shares of a core:", "; ".join(f"{name} {100 * seconds / SECONDS:.1f}%" for seconds, name in spent if seconds > 0.01), flush=True)
        pieces = [piece for piece in her.reticle.pieces()]
        print(f"drawing: the reticle is {len(pieces)} small windows; its timer runs every {her.reticle._timer.interval()} ms", flush=True)
    except Exception:
        import traceback
        traceback.print_exc()
    finally:
        ui(app.quit)


her.start()
threading.Thread(target=script, daemon=True).start()
app.exec()
her.close()
manager.shutdown()
os._exit(0)
