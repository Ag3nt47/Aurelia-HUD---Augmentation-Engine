"""An airliner that flies at this moment, from the number on its tail to the globe that follows it: with the real register, the
real trackers and the real God's Eye View. Run by the film workflow with "[flying]" in the commit message; it prints what
happened and leaves pictures of the card and the globe. Reading the number off a plane is tried in the Lukla take."""

import base64
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["AURELIA_HOME"] = tempfile.mkdtemp(prefix="aurelia-flying-")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "python")]
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from aurelia.hud.assistant import Assistant  # noqa: E402
from aurelia.mind import globe, lines  # noqa: E402
from aurelia.mind.skies import AIRLINE  # noqa: E402
from aurelia.spatial.journal import Journal  # noqa: E402
from aurelia.spatial.scene_manager import SceneManager  # noqa: E402
from aurelia.spatial.narrator import SilentVoice  # noqa: E402

app = QApplication([])
began = time.time()


def tell(*what):
    print(f"{time.time() - began:6.1f} s ", *what, flush=True)


def until(true, seconds):
    ends = time.time() + seconds
    while time.time() < ends:
        app.processEvents()
        if true():
            return True
        time.sleep(0.02)
    return False


globe.install(lambda step: tell("getting", step))
manager = SceneManager("aurelia", journal=Journal(enabled=False), voice=SilentVoice(), motion=False)
hud = Assistant(manager, profile="lite", make_brain=lambda system, tools: None, listen="off", replace_cursor=False, voice=SilentVoice(), hotkeys=False)
research, trace = hud.research, hud.features["trace"]
research.scholar.online = trace.on = True
type(research.follower).on = property(lambda self: True)
opened, said = [], []
hud.guide._open = opened.extend
speak = hud.speaker.say
hud.speaker.say = lambda text: (said.append(text), tell("SHE SAYS", text), speak(text))
for ref, kind, at in (("M10", "tram", (52.538, 13.41)), ("100", "bus", (52.52, 13.40)), ("T1", "tram", (45.76, 4.85))):      # the vehicle scan's question to the open map
    try:
        line = lines.find(ref, kind, at)
        tell("LINE", ref, kind, line and (line.said, line.operator, line.stops[:1], line.stops[-1:]))
    except Exception as error:
        tell("LINE", ref, "no answer:", type(error).__name__, str(error)[:120])
flying = [one for lat, lon in ((50.0, 8.6), (51.5, -0.4), (40.6, -73.8)) for one in research.scholar.lookup.skies.near(lat, lon, 180)
          if one.shown and one.number and AIRLINE.fullmatch(one.call) and (one.feet or 0) > 15000]
tell(len(flying), "airliners in the air")
one = next((f for f in flying if research.scholar.lookup.aircraft(f.number).spots), None)
if one is None:
    sys.exit("no airliner that could be asked about")
research.sightings.begin("An airport", False)
album, picture = research.sightings.album, np.full((300, 600, 3), 90, np.uint8)
album.vehicle(1, "white airplane", "white", picture, time.monotonic(), 180000.0)
album.of("v1").tail, album.of("v1").done = one.number, True
album.callsign(one.number, f"tail{one.number}", picture, time.monotonic(), 1.0)
tell("ON ITS TAIL", one.number)
trace._timer.start()
tell("register and position:", until(lambda: trace._spot is not None, 60), [(s["title"], s["state"], s.get("output", "")) for s in trace.steps()] if trace.plane else "no card")
first = trace._spot
hud.hear("show that plane in God's Eye View", typed=True)
tell("globe opened:", until(lambda: opened, 90), opened)
until(lambda: False, 40)
tell("40 s later:", first, "->", trace._spot, [s.get("output", "") for s in trace.steps()])
for name, frame in manager.stories[trace.story_id()].frames.items():
    frame.grab().save(str(OUT / f"card-{name}.png"))
if opened:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as play:
        browser = play.chromium.launch(channel="chrome", args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
        page = browser.new_page(viewport={"width": 1120, "height": 630})
        page.goto(opened[0], wait_until="domcontentloaded", timeout=60000)
        for after in (45, 60):
            until(lambda: False, after)
            page.screenshot(path=str(OUT / f"globe-{after}.png"), timeout=90000)
            tell("globe pictured")
        browser.close()
for path in sorted(OUT.glob("*.png")):
    data = base64.b64encode(cv2.imencode(".jpg", cv2.imread(str(path)), [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()).decode()
    for at in range(0, len(data), 4000):
        print(f"PIC {path.stem}.jpg {data[at:at + 4000]}")
hud.close()
manager.shutdown()
