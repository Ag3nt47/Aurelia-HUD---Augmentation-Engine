import base64, ctypes, io, os, subprocess, sys, tempfile, time
from ctypes import wintypes
from pathlib import Path
HERE = Path(__file__).parent; sys.path[:0] = [str(HERE), str(HERE.parent)]
import stage, shots
folder = stage.ready(); time.sleep(3)
import mss
from PIL import Image
from aurelia.sense.elements import open_finder
home = tempfile.mkdtemp(); (Path(home) / "welcomed").touch(); log = open(Path(home) / "log", "w")
app = subprocess.Popen([sys.executable, "-c", shots.APP, "--profile", "balanced", "--brain", "none", "--listen", "off", "--no-updates", "--verbose"], env={**os.environ, "LOCALAPPDATA": home, "AURELIA_HOME": home}, stdout=log, stderr=log)
time.sleep(14)
user = ctypes.windll.user32; cam = mss.mss(); finder = open_finder()
def pic(name):
    s = cam.grab(cam.monitors[1]); b = io.BytesIO(); Image.frombytes("RGB", s.size, s.rgb).save(b, "JPEG", quality=60); t = base64.b64encode(b.getvalue()).decode()
    for i in range(0, len(t), 4000): print("PIC", name, t[i:i+4000])
def glide(x, y):
    p = wintypes.POINT(); user.GetCursorPos(ctypes.byref(p))
    for i in range(1, 31): user.SetCursorPos(round(p.x + (x - p.x) * i / 30), round(p.y + (y - p.y) * i / 30)); time.sleep(.012)
def key(*c):
    for k in c: user.keybd_event(k, 0, 0, 0)
    for k in reversed(c): user.keybd_event(k, 0, 2, 0)
def say(what, x, y):
    print("SCOUT", what, (x, y), [(t.kind, t.role, t.label[:40], tuple(map(round, t.rect)), t.source) for t in finder.at(x, y)][:7])
def band(h):
    b = wintypes.DWORD(); ok = user.GetWindowBand(wintypes.HWND(h), ctypes.byref(b)); return b.value if ok else None
def names(h):
    c = ctypes.create_unicode_buffer(128); user.GetClassNameW(wintypes.HWND(h), c, 128); return c.value
user.WindowFromPoint.argtypes = [wintypes.POINT]; user.WindowFromPoint.restype = wintypes.HWND; user.GetForegroundWindow.restype = wintypes.HWND
for name, (x, y) in {"icon": (40, 45), "icon2": (40, 145), "icon3": (40, 245), "moon": (1120, 210), "gate": (1022, 620), "peak": (770, 380), "words": (650, 716), "coords": (640, 758)}.items():
    glide(x, y); time.sleep(2.6); say(name, x, y); pic(name)
for win in finder.windows(): print("SCOUT window", win.title, win.app, win.rect)
key(0x5B); time.sleep(2.5); h = user.GetForegroundWindow(); print("SCOUT start", names(h), band(h)); pic("start0")
for x, y in ((800, 400), (700, 300), (900, 500), (600, 250)): glide(x, y); time.sleep(1.6); say("start", x, y); print("SCOUT under", names(user.WindowFromPoint(wintypes.POINT(x, y))), band(user.WindowFromPoint(wintypes.POINT(x, y))))
pic("start1"); user.mouse_event(0x800, 0, 0, ctypes.c_ulong(-360 & 0xffffffff), 0); time.sleep(1.5); pic("start2"); key(0x1B); time.sleep(1)
os.startfile(folder / "Kyoto trip.txt"); time.sleep(4); pic("note"); r = wintypes.RECT(); user.GetWindowRect(wintypes.HWND(user.GetForegroundWindow()), ctypes.byref(r)); print("SCOUT note", names(user.GetForegroundWindow()), (r.left, r.top, r.right, r.bottom))
glide(r.left + 60, r.top + 130); time.sleep(3); say("note", r.left + 60, r.top + 130); pic("note1")
FULL = "import sys;from PySide6.QtWidgets import *;from PySide6.QtCore import Qt;a=QApplication([]);w=QLabel('<h1>A film, full screen</h1>Tokyo, Japan');w.setStyleSheet('background:#123;color:white;font-size:40px');w.setAlignment(Qt.AlignCenter);w.setWindowFlag(Qt.WindowStaysOnTopHint);w.showFullScreen();a.exec()"
full = subprocess.Popen([sys.executable, "-c", FULL]); time.sleep(4); glide(800, 480); time.sleep(2.5); pic("full"); full.kill()
print("SCOUT app", app.poll()); app.kill(); log.close(); print((Path(home) / "log").read_text(errors="replace")[-3000:])
