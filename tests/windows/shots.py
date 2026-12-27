"""Runs the real Aurelia on this Windows desktop, rests the pointer on things, and photographs it.

    python tests/windows/shots.py FOLDER [--print]

``--print`` also writes small copies into the log, for whoever can read the log but not the files.
"""

import base64
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).parent
# Her windows stay out of every capture on Windows, so only here they are let in.
APP = """
import sys
import aurelia.reticle.window as window
window.keep_out_of_captures = lambda widget: None
import aurelia.reticle.annotate, aurelia.hud.visor, aurelia.hud.sweep
for module in (aurelia.reticle.annotate, aurelia.hud.visor, aurelia.hud.sweep):
    module.keep_out_of_captures = window.keep_out_of_captures
from aurelia.spatial.__main__ import main
sys.exit(main(["--assistant", *sys.argv[1:]]))
"""


def main(folder: Path) -> None:
    import mss
    import mss.tools
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    folder.mkdir(parents=True, exist_ok=True)
    home = tempfile.mkdtemp()
    places = Path(home) / "places.json"
    form = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(HERE / "form.ps1"), "-Out", str(places)])
    while not places.exists():
        time.sleep(0.2)
    # The runner has animations off, which gives the still reticle; most people have them on.
    ctypes.windll.user32.SystemParametersInfoW(0x1043, 0, ctypes.c_void_p(1), 0)
    (Path(home) / "welcomed").touch()       # its list of keys would lie over what is looked at
    log = open(folder / "aurelia.log", "w")
    app = subprocess.Popen([sys.executable, "-c", APP, "--profile", "balanced", "--brain", "none", "--listen", "off", "--no-updates", "--verbose", "--foresight", "off"],
                           env={**os.environ, "LOCALAPPDATA": home, "AURELIA_HOME": home}, stdout=log, stderr=log)
    time.sleep(14)
    at = json.loads(places.read_text(encoding="ascii"))
    move, camera = ctypes.windll.user32.SetCursorPos, mss.mss()

    def shoot(name: str) -> None:
        shot = camera.grab(camera.monitors[1])
        mss.tools.to_png(shot.rgb, shot.size, output=str(folder / f"{name}.png"))

    def keys(*codes: int) -> None:
        for code in codes:
            ctypes.windll.user32.keybd_event(code, 0, 0, 0)
        for code in reversed(codes):
            ctypes.windll.user32.keybd_event(code, 0, 2, 0)

    shoot("start")
    for name in ("save", "check", "name", "secret", "link", "canvas"):
        x, y, w, h = at[name]
        aim = (x + 385, y + 80) if name == "canvas" else (x + min(w // 2, 50), y + h // 2)
        for step in range(12):
            move(aim[0] - 110 + 10 * step, aim[1] + 11 - step)
            time.sleep(0.015)
        time.sleep(2.0)
        shoot(name)
    x, y, w, h = at["name"]
    move(x + 50, y + h // 2)
    time.sleep(1.2)
    keys(0x11, 0x12, 0x4C)              # Ctrl+Alt+L
    time.sleep(1.0)
    shoot("held")
    keys(0x11, 0x12, 0x4C)
    move(300, 738)
    time.sleep(2.0)
    shoot("taskbar")
    keys(0x11, 0x12, 0x53)              # Ctrl+Alt+S
    time.sleep(1.5)
    shoot("scan_soon")
    time.sleep(4)
    shoot("scan")
    print("Aurelia is", "running" if app.poll() is None else f"gone ({app.returncode})")
    app.kill()
    print((folder / "aurelia.log").read_text(errors="replace"))
    form.kill()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
    if "--print" in sys.argv:
        from io import BytesIO
        from PIL import Image
        for path in sorted(Path(sys.argv[1]).glob("*.png")):
            small = BytesIO()
            Image.open(path).convert("RGB").save(small, "JPEG", quality=62)
            text = base64.b64encode(small.getvalue()).decode()
            for at in range(0, len(text), 4000):
                print("PIC", path.stem, text[at:at + 4000])
