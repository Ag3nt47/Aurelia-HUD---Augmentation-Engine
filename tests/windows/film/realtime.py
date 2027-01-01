"""Does a playing video stay smooth while she looks at it? The browser itself counts which pictures it could not show in time.

    python tests/windows/film/realtime.py OUT [video]

First the video alone, then with her, then with her and a camera, which is how the films are made. Also: whether the finder runs
through DirectML on this computer, and whether it then sees the same."""

import http.server
import json
import os
import re
import subprocess
import sys
import threading
import time

VIDEO = sys.argv[2] if len(sys.argv) > 2 else "lukla"
sys.argv = [sys.argv[0], sys.argv[1], "d"]
import silent  # noqa: E402
import take  # noqa: E402
from take import HOME, OUT, SITE  # noqa: E402

COUNT = """<script>{const v=document.querySelector('video');const page=Math.random();let shown=0,late=[],last=0;
const step=(now,m)=>{shown++;if(last)late.push(now-last);last=now;v.requestVideoFrameCallback(step)};v.requestVideoFrameCallback(step);
setInterval(()=>{const q=v.getVideoPlaybackQuality();fetch('http://127.0.0.1:PORT/',{method:'POST',mode:'no-cors',body:JSON.stringify({page,at:v.currentTime,total:q.totalVideoFrames,dropped:q.droppedVideoFrames,shown,gap:Math.max(0,...late)})});late=[]},1000)}</script>"""
GOT = []


class Counter(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        GOT.append((time.time(), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *a):
        pass


def busy():
    """The processor's time so far: idle, and all of it."""
    import ctypes
    idle, kernel, user = (ctypes.c_ulonglong() for _ in range(3))
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
    return idle.value, kernel.value + user.value


def told(name, since, until, before):
    idle, whole = (b - a for a, b in zip(before, busy()))
    rows = [(at, row) for at, row in GOT if since <= at <= until]
    pages = [row.get("page") for _, row in rows]
    if len(set(pages)) > 1:                 # opened twice: each counts for itself
        print("REAL", name, "pages that told:", {page: pages.count(page) for page in set(pages)}, flush=True)
        rows = [(at, row) for at, row in rows if row.get("page") == pages[-1]]
    if len(rows) < 5:
        print("REAL", name, "too little was told:", len(rows), flush=True)
        return
    (a, first), (b, last) = rows[0], rows[-1]
    gaps = sorted(row["gap"] for _, row in rows[1:])
    total, dropped = last["total"] - first["total"], last["dropped"] - first["dropped"]
    print("REAL", json.dumps({"with": name, "seconds": round(b - a, 1), "shown_a_second": round((last["shown"] - first["shown"]) / (b - a), 1), "dropped_percent": round(100 * dropped / max(1, total), 1),
                              "processor_percent": round(100 * (1 - idle / max(1, whole))), "longest_gap_ms": round(gaps[-1]), "usual_longest_gap_ms": round(gaps[len(gaps) // 2])}), flush=True)


def on_the_card():
    """The build for the graphics card as she fetches it. A test computer has no such card: this tells whether she works with that
    build and stays on the processor, not how quick a card is."""
    code = """import time,numpy as np,logging
logging.basicConfig(level=10)
from aurelia.mind import card
from aurelia.mind.abilities import Abilities
from aurelia.mind.nets import Nets
a=Abilities(); print('CARD worth it', card.worth_it(), 'fetched', a.want('card', wait=True))
print('CARD prepared', card.prepare(a.folder('card')))
import onnxruntime as ort
print('CARD', ort.__version__, ort.__file__, ort.get_available_providers())
nets=Nets(a); picture=np.random.default_rng(1).integers(0,255,(720,1280,3),np.uint8)
for _ in range(4):
    t=time.time(); nets.moving(picture); print('CARD a look', round(time.time()-t,3))
print('CARD runs as', type(nets._net('tracker','following.onnx',True)).__name__, 'left', sorted(p.name for p in a.folder('card').iterdir()))
"""
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=200)
    print(done.stdout, done.stderr[-900:], flush=True)


def with_her(name, env, ffmpeg):
    errors = open(OUT / "app.log", "w", encoding="utf-8")
    app = subprocess.Popen([sys.executable, str(take.HERE / "app.py"), "--profile", "balanced", "--brain", "none", "--no-updates", "--voice", "system", "--no-sounds", "--touch", "off", "--verbose"], env=env, stdout=errors, stderr=errors)
    try:
        ends = time.time() + 60
        while time.time() < ends and not (OUT / "where.json").is_file():
            time.sleep(0.5)
        take.move(900, 500, 0.5)
        time.sleep(25)                          # she wakes, finds the video and makes her networks
        began, before = time.time(), busy()
        for n in range(5):
            take.move(700 + 120 * n, 480 + 30 * (n % 2), 0.6)
            time.sleep(6)
        told(name, began, time.time(), before)
        log = (OUT / "app.log").read_text(encoding="utf-8", errors="replace")
        print("REAL", name, "read", log.count("a kept picture took"), "looks", log.count("a look took"), "looks for lettering", max((int(n) for n in re.findall(r"look (\d+) for lettering", log)), default=0), "stood still", log.count("STOOD STILL"), flush=True)
        if not ffmpeg:
            return
        camera = subprocess.Popen([ffmpeg, "-y", "-f", "gdigrab", "-framerate", "30", "-i", "desktop", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", "-pix_fmt", "yuv420p", str(OUT / "camera.mkv")],
                                  creationflags=subprocess.HIGH_PRIORITY_CLASS, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(4)
        began, before = time.time(), busy()
        time.sleep(20)
        told(name + " and a camera", began, time.time(), before)
        camera.communicate(b"q", timeout=30)
        print("REAL she is", "running" if app.poll() is None else f"gone: {app.poll()}", flush=True)
    finally:
        app.kill()
        app.wait()
        (OUT / "where.json").unlink(missing_ok=True)
        time.sleep(4)


def main():
    import imageio_ffmpeg
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    env = {**os.environ, "FILM_OUT": str(OUT), "AURELIA_HOME": str(HOME), "LOCALAPPDATA": str(HOME), "PYTHONUTF8": "1"}
    (HOME / "welcomed").touch()
    (OUT / "voice.jsonl").touch()
    subprocess.run([sys.executable, "-c", "from aurelia.mind import eyes; eyes.fetch_eyes()\nfrom aurelia.mind.abilities import Abilities\na=Abilities()\nfor n in ('tracker','finder','reader','reader_fine','translate_zh'): print('HAS',n,a.want(n,wait=True),flush=True)"], env=env, timeout=400)
    os.environ.update(env)
    try:
        on_the_card()
    except Exception as error:
        print("CARD failed", repr(error)[:300], flush=True)
    silent.IN = {"d": (VIDEO,)}
    silent.videos()
    silent.pages({})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Counter)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    page = SITE / f"{VIDEO}.html"
    page.write_text(page.read_text(encoding="utf-8").replace("</body>", COUNT.replace("PORT", str(server.server_port)) + "</body>"), encoding="utf-8")
    take.stage.ready()
    time.sleep(2)
    silent.play(VIDEO)
    time.sleep(8)
    began, before = time.time(), busy()
    time.sleep(25)
    told("the video alone", began, time.time(), before)
    # Each way twice, by turns: the computer itself is not always as fast.
    for turn, levels in enumerate(("0,0", "0,-1", "0,0")):
        with_her(f"her {levels}", {**env, "FILM_LEVELS": levels}, ffmpeg if turn in (0, 1) else "")
    log = (OUT / "app.log").read_text(encoding="utf-8", errors="replace")
    if "Traceback" in log:                  # what went wrong, the first time
        lines = log[log.index("Traceback"):].splitlines()
        ends = next((n for n, line in enumerate(lines[1:], 1) if line and not line.startswith(" ")), len(lines) - 1)
        print("LOG first", *lines[max(0, ends - 5):ends + 3], sep="\n   ", flush=True)
    for what in ("a picture took", "signs so far", "a look took", "a reading took", "a kept picture took", "found and drawn", "Traceback"):
        lines = [line for line in log.splitlines() if what in line]
        print("LOG", what, len(lines), *(re.sub(r"^\S+ \S+ ", "", line)[:170] for line in lines[-8:]), sep="\n   ", flush=True)


if __name__ == "__main__":
    main()
