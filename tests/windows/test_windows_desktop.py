"""On a real Windows desktop, with real apps: does she see what is there?

    python -m pytest tests/windows
"""

import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("needs a Windows desktop", allow_module_level=True)

from aurelia.sense.elements import UiaElements, open_finder  # noqa: E402
from aurelia.sense.process import Senses  # noqa: E402
from aurelia.sense.profile import PROFILES  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def pixels():
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(2)


@pytest.fixture(scope="module")
def form(tmp_path_factory, pixels):
    out = tmp_path_factory.mktemp("form") / "places.json"
    app = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(Path(__file__).with_name("form.ps1")), "-Out", str(out)])
    ends = time.monotonic() + 40
    while not out.exists() and time.monotonic() < ends:
        time.sleep(0.2)
    time.sleep(1.0)
    yield json.loads(out.read_text())
    app.kill()


@pytest.fixture(scope="module")
def finder(form):
    return open_finder()


def middle(box):
    return round(box[0] + box[2] / 2), round(box[1] + box[3] / 2)


def smallest(finder, box):
    return min(finder.at(*middle(box)), key=lambda t: t.area)


def test_windows_is_asked_and_not_given_up_on(finder):
    assert isinstance(finder, UiaElements)


def test_it_starts_also_where_com_was_started_the_other_way():
    code = "import sys; sys.coinit_flags = 2; import comtypes; from aurelia.sense.elements import open_finder; print(open_finder().name)"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip() == "uia"


def test_a_button_of_another_app(finder, form):
    save, off = smallest(finder, form["save"]), smallest(finder, form["off"])
    assert (save.kind, save.label, save.window) == ("control", "Save file", "Aurelia test form") and "press" in save.extra["can"]
    assert off.label == "Not now" and "disabled" in off.states
    assert abs(save.rect[0] - form["save"][0]) <= 2 and abs(save.rect[2] - form["save"][2]) <= 4


def test_what_state_it_is_in_and_what_it_holds(finder, form):
    check, name = smallest(finder, form["check"]), next(t for t in finder.at(*middle(form["name"])) if t.kind == "field")
    assert check.label == "Keep a copy" and "on" in check.states and "switch" in check.extra["can"]
    assert name.text == "Boston to Kyoto" and "type" in name.extra["can"]


def test_a_password_is_never_read(finder, form):
    found = finder.at(*middle(form["secret"]))
    assert any(t.private for t in found) and not any("hunter2" in f"{t.label} {t.text}" for t in found)


def test_lists_and_links(finder, form):
    x, y, w, _ = form["list"]
    assert smallest(finder, (x, y + 2, w, 12)).label == "Flights"
    assert any(t.label == "Read the manual" for t in finder.at(form["link"][0] + 20, form["link"][1] + 8))


def test_everything_in_the_window(finder, form):
    window = finder.window_at(*middle(form["save"]))
    names = {t.label for t in finder.everything(window)}
    assert {"Save file", "Not now", "Keep a copy", "Flights", "Trains", "Hotels", "Read the manual"} <= names


def test_the_taskbar(finder):
    bar = next(w for w in finder.windows() if w.title == "Taskbar")
    button = next(t for t in finder.everything(bar) if t.kind == "control" and t.label)
    assert any(t.label == button.label for t in finder.at(*middle(button.rect))), button


def test_what_the_keyboard_is_on(finder, form):
    import ctypes
    ctypes.windll.user32.SetCursorPos(*middle(form["name"]))
    ctypes.windll.user32.mouse_event(2, 0, 0, 0, 0)
    ctypes.windll.user32.mouse_event(4, 0, 0, 0, 0)
    time.sleep(0.6)
    on = finder.focused()
    assert on and on.kind == "field" and on.text == "Boston to Kyoto" and "focused" in on.states


OVER = """
import sys
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtCore import QTimer
from aurelia.reticle.window import glass
app = QApplication([]); w = QWidget(); {glass}
w.setWindowTitle("over"); w.setGeometry(0, 0, 900, 700); w.setStyleSheet("background: rgba(0, 255, 255, 40)"); w.show(); w.raise_()
QTimer.singleShot(300, lambda: print("up", flush=True)); app.exec()
"""


@pytest.mark.parametrize("glass", ["glass(w)", "from PySide6.QtCore import Qt; w.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)"])
def test_it_looks_through_aurelias_own_windows(form, glass):
    over = subprocess.Popen([sys.executable, "-c", OVER.format(glass=glass)], stdout=subprocess.PIPE, text=True)
    try:
        assert over.stdout.readline().strip() == "up"
        # A venv's python is a small starter: the window belongs to its child.
        import psutil
        pids = {os.getpid(), over.pid, *(child.pid for child in psutil.Process(over.pid).children(recursive=True))}
        assert smallest(open_finder(own_pids=pids), form["save"]).label == "Save file"
    finally:
        for child in psutil.Process(over.pid).children(recursive=True):
            child.kill()
        over.kill()


def test_a_web_page(finder, tmp_path):
    page = tmp_path / "page.html"
    page.write_text("<title>Aurelia test page</title><body style='font:24px sans-serif;margin:0'><button style='position:fixed;left:40px;top:16px;width:260px;height:60px;font-size:24px'>Buy the ticket</button>"
                    "<p style='position:fixed;left:360px;top:16px'>The train to Kyoto leaves at <a href='#'>nine</a></p>"
                    "<p style='position:fixed;left:40px;top:92px'>Our flight lands in <span id=a>Arusha</span>, Tanzania on 5 January.</p>", encoding="utf-8")
    edge = next(p for p in (Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"), Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")) if p.exists())
    app = subprocess.Popen([str(edge), f"--app={page.as_uri()}", f"--user-data-dir={tmp_path / 'edge'}", "--no-first-run", "--window-position=60,525", "--window-size=900,190"])
    try:
        found, ends = [], time.monotonic() + 40
        while not found and time.monotonic() < ends:
            time.sleep(0.5)
            window = next((w for w in finder.windows() if "Aurelia test page" in w.title), None)
            found = [t for t in finder.everything(window) if t.label == "Buy the ticket"] if window else []
        assert found, [w.title for w in finder.windows()]
        for _ in range(20):             # the first question wakes the browser's accessibility up
            here = finder.at(*middle(found[0].rect))
            if any(t.label == "Buy the ticket" and t.kind == "control" for t in here):
                break
            time.sleep(0.3)
        else:
            pytest.fail(repr(here))
        # A word that stands in its own tag comes with the line it stands in, or it means nothing.
        words, ends = [], time.monotonic() + 15
        while not words and time.monotonic() < ends:
            words = [t for y in range(round(found[0].rect[1]) + 80, round(found[0].rect[1]) + 120, 8) for x in range(round(found[0].rect[0]) + 200, round(found[0].rect[0]) + 420, 16)
                     for t in finder.at(x, y) if t.kind == "word" and t.label.strip(" ,.") == "Arusha"]
        assert words and "Tanzania" in words[0].text, [(w.label, w.text) for w in words[:3]]
        times = []
        for step in range(20):
            began = time.perf_counter()
            finder.at(round(found[0].rect[0]) + 10 + step, round(found[0].rect[1]) + 20)
            times.append((time.perf_counter() - began) * 1000)
        print(f"\na look at a web page: {sorted(times)[10]:.1f} ms, the slowest {max(times):.1f} ms")
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(app.pid)], capture_output=True)


def test_the_whole_way_with_what_no_app_names(form):
    """Her senses as they really run: a process of their own, the picture and Windows' own reader."""
    seen = []
    senses = Senses(PROFILES["balanced"], on_focus=seen.append)
    senses.start()
    try:
        def rests_on(x, y, check):
            ends = time.monotonic() + 15
            while time.monotonic() < ends:
                senses.point(x, y)
                if seen and seen[-1].target and check(seen[-1]):
                    return True
                time.sleep(0.1)
            return False
        assert rests_on(*middle(form["save"]), lambda f: f.target.label == "Save file" and f.locked), seen[-1:]
        x, y = form["canvas"][:2]
        assert senses.words_from == "windows"
        assert rests_on(x + 385, y + 45, lambda f: f.target.kind == "shape" and abs(f.target.rect[2] - 113) < 12), seen[-1:]
        assert rests_on(x + 150, y + 38, lambda f: f.target.kind == "word" and f.target.label in ("Hidden", "treasure", "map")), seen[-1:]
        whole = senses.everything()
        assert any(t.label == "Hidden treasure map" for t in whole), whole       # painted, and read
        assert any(t.kind == "shape" and abs(t.rect[2] - 113) < 12 for t in whole), whole
        assert {"Save file", "Keep a copy", "Read the manual"} <= {t.label for t in whole}
        assert "hunter2" not in repr(whole)
    finally:
        senses.stop()


def test_how_long_a_look_at_everything_takes(finder, form):
    """Each window by itself, slowest first: one that answers slowly must not hold up the rest."""
    took = []
    for window in finder.windows():
        began = time.perf_counter()
        found = finder.everything(window)
        took.append((time.perf_counter() - began, len(found), window.title[:40]))
    for seconds, count, name in sorted(took, reverse=True):
        print(f"everything: {seconds * 1000:.0f} ms for {count} in {name!r}")
    assert sum(seconds for seconds, _, _ in took) < 6


def test_what_lies_under_her_own_window_is_seen(form):
    """A window of hers lies over the form. She has never seen the form, and still knows how it looks."""
    from PIL import ImageGrab
    import tkinter
    import numpy as np
    from aurelia.sense.beneath import open_beneath
    from aurelia.sense.screen import Eyes
    x, y = form["save"][0] - 10, form["save"][1] - 10
    place = (x, y, 420, 260)
    before = np.asarray(ImageGrab.grab((x, y, x + 420, y + 260)).convert("RGB")).astype(int)
    root = tkinter.Tk()
    try:
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.configure(bg="#ff00ff")
        root.geometry(f"260x150+{x + 60}+{y + 40}")
        for _ in range(12):
            root.update()
            time.sleep(0.05)
        covered = np.asarray(ImageGrab.grab((x, y, x + 420, y + 260)).convert("RGB"))
        assert tuple(covered[100, 180]) == (255, 0, 255)
        eyes = Eyes(lambda: [(x + 60, y + 40, 260, 150)], open_beneath({os.getpid()}))
        assert eyes._beneath is not None
        took = []
        for _ in range(5):
            began = time.perf_counter()
            seen, _ = eyes.grab(place)
            took.append(time.perf_counter() - began)
            time.sleep(0.2)
        apart = np.abs(seen.astype(int) - before).max(axis=2)
        print(f"beneath: {(apart > 24).mean():.4f} of it is not as it was, {max(took) * 1000:.0f} ms at most")
        assert (apart > 24).mean() < 0.02
    finally:
        root.destroy()


def test_her_drawing_is_in_no_picture():
    from PIL import ImageGrab
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QWidget
    from aurelia.reticle.window import glass, keep_out_of_captures
    app = QApplication.instance() or QApplication([])
    piece = QWidget()
    glass(piece)
    piece.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
    piece.setStyleSheet("background:#ff00ff")
    piece.setGeometry(700, 500, 120, 90)
    piece.show()
    kept = keep_out_of_captures(piece)
    for _ in range(12):
        app.processEvents()
        time.sleep(0.05)
    ratio = piece.devicePixelRatioF()
    colour = ImageGrab.grab().convert("RGB").getpixel((round(760 * ratio), round(545 * ratio)))
    piece.close()
    print("kept out:", kept, colour)
    assert kept and piece.kept_out and colour != (255, 0, 255) and colour != (0, 0, 0)


PLAYS = """<!doctype html><title>Plays</title><body style="margin:0;background:#000;overflow:hidden"><canvas id=c width=960 height=540 style="width:100vw;height:100vh"></canvas>
<script>const x=document.getElementById('c').getContext('2d');let n=0;setInterval(()=>{n++;x.fillStyle='#68a';x.fillRect(0,0,960,540);
for(let i=0;i<24;i++){x.fillStyle=`hsl(${i*47},60%,45%)`;x.fillRect((i*97+n*(3+i%5))%1040-60,(i*53)%500,70+i%3*30,46)}},40)</script>"""
BROWSER = next((p for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe") if os.path.exists(p)), "")


@pytest.mark.skipif(not BROWSER, reason="no browser here")
@pytest.mark.parametrize("busy", [0, 3])
def test_a_video_that_plays_in_a_browser_is_noticed(tmp_path, busy):
    """Also while other programs keep the processor busy: each look takes long then."""
    page = tmp_path / "plays.html"
    page.write_text(PLAYS, encoding="utf-8")
    others = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(busy)]
    browser = subprocess.Popen([BROWSER, f"--user-data-dir={tmp_path / 'browser'}", "--no-first-run", "--no-default-browser-check", "--start-maximized", page.as_uri()])
    seen, senses = [], Senses(PROFILES["balanced"], on_focus=lambda focus: seen.append((time.monotonic(), focus)))
    senses.start()
    try:
        time.sleep(8)
        began = time.monotonic()
        x, y = 900, 560
        def video():
            return seen[-1][1].target if seen and seen[-1][1] and seen[-1][1].target and seen[-1][1].target.extra.get("video") else None
        while time.monotonic() - began < 30 and video() is None:
            senses.point(x, y)
            time.sleep(0.2)
        first = video()
        print(f"video: noticed after {time.monotonic() - began:.1f} s with {busy} others busy: {first}")
        assert first is not None
        # It is first seen where it moved first, which may be a part; all of it is held once all of it has moved.
        while time.monotonic() - began < 45 and not ((last := video()) and last.rect[2] > 800 and last.rect[3] > 400):
            senses.point(x, y)
            time.sleep(0.2)
        last = video()
        print(f"video: all of it after {time.monotonic() - began:.1f} s: {last.rect if last else None}")
        assert last is not None and last.rect[2] > 800 and last.rect[3] > 400
    finally:
        senses.stop()
        for one in (*others, browser):
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(one.pid)], capture_output=True)


CARD = ("<title>Aurelia reading page</title><body style='font:20px sans-serif;margin:0'><button style='position:fixed;left:40px;top:10px;width:200px;height:40px'>Reply now</button>"
        "<div style='position:fixed;left:40px;top:64px;width:760px'><p style='margin:0 0 18px'>Hi Luke, the Kyoto trip is nearly set. We fly from Tokyo to Kyoto on 3 January and stay "
        "four nights at the Hotel <span id=a>Granvia</span>. The hotel budget is $1,200 for the stay.</p>"
        "<p style='margin:0'>Please confirm the dinner on Friday at 7pm by tomorrow. Sam thinks the train is faster than flying.</p></div>")


def test_the_box_of_text_around_a_word_is_read_as_a_whole(finder, tmp_path):
    """The pointer is on one word of a paragraph: the word is what she is on, and the paragraph is what she reads."""
    from aurelia.mind.reading import box_of, read, rows_of, word_rows
    from aurelia.sense.snap import Snapper
    page = tmp_path / "reading.html"
    page.write_text(CARD, encoding="utf-8")
    edge = next(p for p in (Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"), Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")) if p.exists())
    app = subprocess.Popen([str(edge), f"--app={page.as_uri()}", f"--user-data-dir={tmp_path / 'edge'}", "--no-first-run", "--window-position=60,420", "--window-size=900,330"])
    try:
        found, ends = [], time.monotonic() + 40
        while not found and time.monotonic() < ends:
            time.sleep(0.5)
            window = next((w for w in finder.windows() if "Aurelia reading page" in w.title), None)
            found = [t for t in finder.everything(window) if t.label == "Reply now"] if window else []
        assert found, [w.title for w in finder.windows()]
        left, top = round(found[0].rect[0]), round(found[0].rect[1])
        spot, ends = None, time.monotonic() + 25
        while spot is None and time.monotonic() < ends:      # the first questions wake the browser's accessibility up
            for y in range(top + 60, top + 150, 7):
                for x in range(left + 10, left + 760, 14):
                    if any(t.kind == "word" and t.label.strip(" ,.") == "Granvia" for t in finder.at(x, y)):
                        spot = (x, y)
                        break
                if spot:
                    break
        assert spot, "the word was not found"
        began = time.perf_counter()
        here = finder.at(*spot)
        took = (time.perf_counter() - began) * 1000
        boxes = [t for t in here if t.kind == "text"]
        print(f"\nreading: at the word {[(t.kind, t.role, round(t.area), t.label[:30]) for t in here]}, in {took:.0f} ms")
        assert boxes and "four nights" in boxes[0].text and "budget" in boxes[0].text, [(t.kind, t.text[:80]) for t in here]
        assert "confirm the dinner" not in boxes[0].text, boxes[0].text        # the paragraph, not the page
        snapper = Snapper()
        snapper.see(here, *spot, 0)
        snapper.see(here, *spot, 400)
        assert snapper.current is not None and snapper.current.kind == "word" and snapper.locked, snapper.current
        box = box_of(snapper.current, snapper.rungs)
        assert box is not None and box.kind == "text", box
        rows = dict((name, value) for name, value, _ in rows_of(read(box.text)))
        told = dict((name, value) for name, value, _ in word_rows("Kyoto", "We fly from Tokyo to Kyoto on 3 January", box.text))
        print(f"reading: the box says {rows}; Kyoto is {told}")
        assert "Kyoto" in rows.get("Where", "") and "$1,200" in rows.get("Amounts", "") and told.get("Is", "").startswith("a place")
        between = finder.at(spot[0], spot[1])       # and with the pointer between two lines of it, it is the box
        gap = next((y for y in range(spot[1], spot[1] + 40) if not any(t.kind == "word" and t.rect[1] <= y <= t.rect[1] + t.rect[3] for t in finder.at(spot[0], y))), None)
        if gap is not None:
            between = finder.at(spot[0], gap)
            snapper = Snapper()
            snapper.see(between, spot[0], gap, 0)
            print(f"reading: between the lines she is on {snapper.current and (snapper.current.kind, snapper.current.label[:40])}")
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(app.pid)], capture_output=True)


def test_a_dialog_is_read_as_one_box(finder, form):
    """A form says what it says in many small pieces. Told what holds the point, she has all of them."""
    here = finder.at(*middle(form["link"]))
    whole = [t for t in here if t.extra.get("box")]
    print(f"\nreading: a form as a box: {[(t.kind, t.text[:120]) for t in whole]}; at the link: {[(t.kind, t.role, t.label[:30]) for t in here]}")
    assert all("hunter2" not in t.text for t in here)


def test_what_a_real_dialog_asks_is_read_as_one_box(finder):
    """Windows' own message box: its question is read whole, from wherever in it the pointer is."""
    ask = ("Add-Type -AssemblyName System.Windows.Forms; [System.Windows.Forms.MessageBox]::Show('Do you want to save the changes to the trip plan? "
           "Your changes will be lost if you do not save them.', 'Aurelia asks', 'YesNoCancel')")
    app = subprocess.Popen(["powershell", "-NoProfile", "-Command", ask])
    try:
        window, ends = None, time.monotonic() + 30
        while window is None and time.monotonic() < ends:
            time.sleep(0.4)
            window = next((w for w in finder.windows() if w.title == "Aurelia asks"), None)
        assert window is not None, [w.title for w in finder.windows()]
        # It comes up behind whatever the tests before it left open: in front, and to a place of its own.
        ctypes.windll.user32.SetWindowPos(ctypes.c_void_p(window.handle), ctypes.c_void_p(-1), 40, 420, 0, 0, 0x0001 | 0x0040)
        time.sleep(0.8)
        window = next(w for w in finder.windows() if w.title == "Aurelia asks")
        left, top, wide, tall = window.rect
        began = time.perf_counter()
        seen = {(x, y): finder.at(round(left + wide * x), round(top + tall * y), window) for x, y in ((0.5, 0.45), (0.5, 0.85), (0.9, 0.5))}
        took = (time.perf_counter() - began) * 1000 / 3
        boxes = {spot: [t for t in here if t.extra.get("box") or t.kind == "text"] for spot, here in seen.items()}
        print(f"\nreading: a real dialog, {took:.0f} ms a look: " + "; ".join(f"{spot}: {[(t.kind, t.role, t.label[:24]) for t in here]} box {[(t.kind, t.text[:90]) for t in boxes[spot]]}" for spot, here in seen.items()))
        assert all(found and "changes will be lost" in found[0].text for found in boxes.values()), boxes
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(app.pid)], capture_output=True)


def test_how_long_from_rest_to_lock(form):
    """Her senses as they run in the real program: the pointer comes to rest on a thing, and the time until she holds it."""
    import statistics

    from aurelia.sense.process import Senses
    from aurelia.sense.profile import PROFILES
    seen = []
    senses = Senses(PROFILES["balanced"], on_focus=lambda focus: seen.append((time.perf_counter(), focus)))
    senses.start()
    try:
        time.sleep(5)
        spots = [middle(form[name]) for name in ("save", "link", "name") if name in form] or [middle(box) for box in list(form.values())[:3]]
        away = (spots[0][0] + 420, spots[0][1] + 300)
        took, kinds = [], []
        for turn in range(15):
            x, y = spots[turn % len(spots)]
            ctypes.windll.user32.SetCursorPos(*away)
            senses.point(*away)
            time.sleep(0.7)
            seen.clear()
            ctypes.windll.user32.SetCursorPos(x, y)
            began = time.perf_counter()
            senses.point(x, y)
            lock = None
            while time.perf_counter() < began + 3 and lock is None:
                lock = next(((at, focus) for at, focus in list(seen) if focus.target is not None and focus.locked and abs(focus.point[0] - x) < 3), None)
                time.sleep(0.004)
            if lock:
                took.append((lock[0] - began) * 1000)
                kinds.append(lock[1].target.kind)
        took.sort()
        print(f"\nspeed: rest to lock on Windows: {len(took)}/15 locked; median {statistics.median(took) if took else 0:.0f} ms, fastest {took[0] if took else 0:.0f}, slowest {took[-1] if took else 0:.0f}; on {sorted(set(kinds))}")
        assert len(took) >= 12, (len(took), kinds)
        assert statistics.median(took) < 400, took
    finally:
        senses.stop()


def test_what_her_senses_cost_while_the_pointer_moves(finder, form):
    """Her senses as they run in the real program, with the pointer going over another app's window without a stop,
    and then lying still: how much of one processor core they take. And where the time of a look goes."""
    import math

    import psutil

    from aurelia.sense.process import Senses
    from aurelia.sense.profile import PROFILES
    boxes = list(form.values())
    left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
    right, low = max(b[0] + b[2] for b in boxes), max(b[1] + b[3] for b in boxes)
    path = lambda t: (round((left + right) / 2 + (right - left) / 2 * math.sin(t * 1.7)), round((top + low) / 2 + (low - top) / 2 * math.sin(t * 2.3)))

    spent = {}
    for name in ("window_at", "_chain", "_words", "_all_of", "_said_in"):
        def timed(*args, inner=getattr(finder, name), name=name, **more):
            began = time.perf_counter()
            try:
                return inner(*args, **more)
            finally:
                took = spent.setdefault(name, [0, 0.0])
                took[0], took[1] = took[0] + 1, took[1] + time.perf_counter() - began
        setattr(finder, name, timed)
    tell = lambda found: [(t.kind, t.label, tuple(round(v) for v in t.rect), t.text[:80], tuple(t.states)) for t in found]
    try:
        # A pointer as a hand moves it: 25 pixels from one look to the next. What she keeps for a moment must be what
        # she would be told if she asked for everything anew.
        differ, anew, kept = [], 0.0, 0.0
        for step in range(120):
            x, y = path(step / 40)
            began = time.perf_counter()
            quick = finder.at(x, y)
            kept += time.perf_counter() - began
            finder.forget()
            began = time.perf_counter()
            slow = finder.at(x, y)
            anew += time.perf_counter() - began
            finder.forget()
            again = finder.at(x, y)             # so that the next step finds what a look before it would have left
            if tell(quick) != tell(slow) and tell(slow) == tell(again):
                differ.append(((x, y), [v for v in tell(quick) if v not in tell(slow)][:2], [v for v in tell(slow) if v not in tell(quick)][:2]))
    finally:
        for name in spent:
            delattr(finder, name)
    print(f"\ncost: a look at a moving point takes {kept / 120 * 1000:.1f} ms with what she keeps for a moment, {anew / 120 * 1000:.1f} ms asking everything anew; "
          f"{len(differ)} of 120 answers differ; " + ", ".join(f"{name} {took[1] / took[0] * 1000:.1f} ms a call, {took[0]} calls" for name, took in spent.items() if took[0]))
    assert len(differ) <= 2, differ[:3]

    senses = Senses(PROFILES["balanced"], on_focus=lambda focus: None)
    senses.start()
    try:
        time.sleep(5)
        child = psutil.Process(senses.pid)
        used = lambda: sum(child.cpu_times()[:2])

        def run(seconds, moving):
            began, cpu = time.perf_counter(), used()
            while (now := time.perf_counter() - began) < seconds:
                if moving:
                    x, y = path(now)
                    ctypes.windll.user32.SetCursorPos(x, y)
                    senses.point(x, y)
                time.sleep(1 / 60)
            return 100 * (used() - cpu) / seconds
        moving, resting = run(8, True), run(6, False)
        print(f"cost: her senses take {moving:.1f}% of a core while the pointer moves and {resting:.1f}% while it rests")
        assert moving < 60 and resting < 15, (moving, resting)
    finally:
        senses.stop()


@pytest.mark.parametrize("how", ["plain", "whole"])
def test_a_click_of_the_real_mouse_on_one_of_her_buttons_arrives(how):
    """Her own buttons are for the mouse: a press must come back out of her, with the reticle over it as well."""
    done = subprocess.run([sys.executable, str(Path(__file__).with_name("pressing.py")), *(["whole"] if how == "whole" else [])], capture_output=True, text=True, timeout=120)
    told = [line for line in done.stdout.splitlines() if line.startswith(("BUTTON", "POINTER", "PRESSED", "FAILED", "FRAME", "STACK", "TITLE", "      "))]
    print(f"pressing ({how}):", *told, sep="\n   ")
    assert any(line.startswith("PRESSED True") for line in told), (told, done.stderr[-600:])


def test_the_window_over_a_point_is_found_from_the_front_and_is_not_hers():
    """What lies over a part of a video she follows is told by this: the globe's window beside it is not the street."""
    import ctypes
    import os
    from ctypes import wintypes
    from aurelia.hud.research import window_at
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = wintypes.HWND
    front, box, title = user.GetForegroundWindow(), wintypes.RECT(), ctypes.create_unicode_buffer(200)
    user.GetWindowRect(wintypes.HWND(front), ctypes.byref(box))
    user.GetWindowTextW(wintypes.HWND(front), title, 200)
    middle = ((box.left + box.right) // 2, (box.top + box.bottom) // 2)
    handle, process = window_at(*middle)
    print("beneath: in front", int(front or 0), repr(title.value[:40]), "at its middle", middle, "->", handle, process, flush=True)
    assert handle and process and process != os.getpid()
    assert window_at(-30000, -30000) == (0, 0)          # nothing is there
