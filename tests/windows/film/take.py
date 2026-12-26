"""Films Aurelia at work on this Windows desktop: python tests/windows/film/take.py OUT [scene ...]

The pointer is moved and the pages are opened by this script. What she sees, says and shows is her own, but for the
few lines that lead from one part to the next, which are handed to her voice (LINES)."""

import base64
import ctypes
import functools
import http.server
import json
import math
import os
import random
import re
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
from ctypes import wintypes
from pathlib import Path

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE)]
import stage  # noqa: E402

OUT = Path(sys.argv[1]).resolve()
OUT.mkdir(parents=True, exist_ok=True)
HOME, SITE = OUT / "home", OUT / "site"
SITE.mkdir(exist_ok=True)
HOME.mkdir(exist_ok=True)
PORT = 8123
AGENT = {"User-Agent": "Aurelia-HUD/0.3 (desktop assistant)"}
user = ctypes.windll.user32
BEGAN = time.time()
LOG = open(OUT / "marks.jsonl", "a", buffering=1, encoding="utf-8")


def mark(kind, **what):
    LOG.write(json.dumps({"t": time.time(), "kind": kind, **what}, ensure_ascii=False) + "\n")
    print(f"MARK {time.time() - BEGAN:6.1f} {kind} {what}", flush=True)


def fetch(url, params=None):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    for wait in (4, 12, 30, 0):
        try:
            time.sleep(0.7)
            with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=25) as reply:
                return reply.read()
        except OSError as error:
            asked = str((getattr(error, "headers", None) or {}).get("Retry-After", ""))
            print("again", urllib.parse.unquote(url)[60:260], error, asked)
            time.sleep(min(60, int(asked)) if asked.isdigit() and wait else wait)
    return b""


# -- pictures, from Wikimedia Commons. She is given pixels only: neutral names, no captions.
CREDITS = []


def commons(search, most=1, order="relevance", kind="bitmap", least=1000):
    got = json.loads(fetch("https://commons.wikimedia.org/w/api.php", {
        "action": "query", "format": "json", "formatversion": 2, "generator": "search", "gsrnamespace": 6, "gsrsearch": f"filetype:{kind} {search}", "gsrlimit": 12 if order == "relevance" else 6,
        "gsrsort": order, "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1280, "iiextmetadatafilter": "LicenseShortName|Artist"}) or b"{}")
    out = []
    for page in sorted((got.get("query") or {}).get("pages") or [], key=lambda p: p.get("index", 99)):
        info = page["imageinfo"][0]
        if (kind == "bitmap" and info["mime"] != "image/jpeg") or info["width"] < least or info["width"] < info["height"]:
            continue
        extra = info.get("extmetadata") or {}
        by = re.sub(r"<[^>]+>", "", (extra.get("Artist") or {}).get("value", "")).strip()[:80]
        out.append((info.get("thumburl") or info["url"], page["title"][5:].rsplit(".", 1)[0], f"{by}, {(extra.get('LicenseShortName') or {}).get('value', '')}", info["url"]))
        if len(out) >= most:
            break
    return out


THINGS = (("lion", 'incategory:"Quality images of Panthera leo" OR "male lion Serengeti"'), ("cyclist", '"cyclist" helmet road race portrait'), ("plane", '"G-XWBA" OR "G-XWBB" British Airways A350'),
          ("helicopter", '"Airbus Helicopters H145"'), ("beetle", "Coccinella septempunctata"), ("car", '"Ferrari F40"'), ("dog", '"Golden Retriever" dog'))
BLIND = ('incategory:"Quality images of animals"', 'incategory:"Quality images of mammals"', 'incategory:"Quality images of birds"', 'incategory:"Quality images of aircraft"', 'incategory:"Quality images of insects"',
         'incategory:"Quality images of food"', 'incategory:"Quality images of automobiles"', 'incategory:"Quality images of flowers"', 'incategory:"Quality images of bridges"', 'incategory:"Quality images of ships"', 'incategory:"Quality images of fruits"', 'incategory:"Quality images of dogs"')


def pictures():
    key = {}
    for name, search in THINGS:
        for thumb, title, credit, _ in commons(search):
            (SITE / f"{name}.jpg").write_bytes(fetch(thumb))
            CREDITS.append(f"{title} ({credit})")
    number = 0
    for search in random.sample(BLIND, len(BLIND)):
        for thumb, title, credit, _ in commons(search, order="random", least=900):
            body = fetch(thumb)
            if len(body) > 20000 and number < 8:
                number += 1
                (SITE / f"{number}.jpg").write_bytes(body)
                key[number] = title
                CREDITS.append(f"{title} ({credit})")
        time.sleep(0.4)
    clip = commons("lion Serengeti", kind="video", least=600)
    for _, title, credit, url in clip[:1]:
        body = fetch(url)
        if 100_000 < len(body) < 90_000_000:
            (SITE / "clip.webm").write_bytes(body)
            CREDITS.append(f"{title} ({credit})")
    print("CREDITS", json.dumps(CREDITS, ensure_ascii=False))
    print("KEY", json.dumps(key, ensure_ascii=False))
    return key


DARK = "margin:0;background:#0e1116;color:#e8eaed;font-family:'Segoe UI',sans-serif"
MAIL = f"""<!doctype html><html><head><meta charset=utf-8><title>Inbox - Demo Mail</title></head><body style="margin:0;background:#f6f8fc;color:#202124;font:17px 'Segoe UI'">
<div style="display:flex"><div style="width:300px;padding:28px"><b style="font-size:24px">Demo Mail</b><p style="background:#d3e3fd;border-radius:20px;padding:10px 18px">Inbox</p><p style="padding:0 18px">Sent</p><p style="padding:0 18px">Drafts</p></div>
<div style="background:#fff;margin:18px;padding:34px 44px;border-radius:18px;width:1000px;line-height:1.7"><h1 style="font-weight:500;font-size:28px">Our safari in January</h1>
<p style="color:#5f6368"><b style="color:#202124">Priya</b> to me</p>
<p>Our flight lands in <span id=arusha>Arusha</span>, Tanzania on 5 January 2027 at 14:20.</p>
<p>The camp is in <span id=serengeti>Serengeti</span> National Park, from 6 to 11 January.</p>
<p>Everybody hopes to see a <span id=lion>lion</span>. Bring the long lens.</p>
<p>On the way home we could stop in Nairobi for a night.</p><p>Priya</p></div></div>SPOTS</body></html>"""
#: The page tells this script where its things are on the screen, so that the pointer finds them. She is not told.
SPOTS = """<script>setInterval(()=>{if(document.hidden)return;const at={},bx=screenX+(outerWidth-innerWidth)/2,by=screenY+outerHeight-innerHeight;for(const e of document.querySelectorAll('[id]')){const r=e.getBoundingClientRect();if(r.width)at[e.id]=[bx+r.x+r.width/2,by+r.y+r.height/2,r.width,r.height]}
fetch('/spots',{method:'POST',body:JSON.stringify(at)})},400)</script>"""
AT = {}


def pages(key):
    (SITE / "mail.html").write_text(MAIL.replace("SPOTS", SPOTS), encoding="utf-8")
    cells = "".join(f'<img id="{n}" src="{n}.jpg" style="height:430px;margin:9px;border-radius:10px">' for n, _ in THINGS if (SITE / f"{n}.jpg").is_file())
    (SITE / "album.html").write_text(f'<!doctype html><html><head><meta charset=utf-8><title>Photos</title></head><body style="{DARK};padding:30px 60px">{cells}<div style="height:700px"></div>{SPOTS}</body></html>', encoding="utf-8")
    (SITE / "test.html").write_text(f"""<!doctype html><html><head><meta charset=utf-8><title>Photos</title></head><body style="{DARK};overflow:hidden">
<img id=p style="position:absolute;left:0;top:0;width:100vw;height:100vh;object-fit:contain"><div id=t style="position:absolute;left:0;right:0;bottom:70px;text-align:center;font-size:30px;text-shadow:0 0 9px #000,0 0 5px #000"></div>
<script>const key={json.dumps(key)};let n=1;const p=document.getElementById('p'),t=document.getElementById('t');const go=()=>{{p.src=n+'.jpg';t.textContent=''}};go();
addEventListener('keydown',e=>{{if(e.key=='r')t.textContent='The file was called: '+key[n];if(e.key=='n'){{n++;go()}}}})</script></body></html>""", encoding="utf-8")
    (SITE / "clip.html").write_text(f"""<!doctype html><html><head><meta charset=utf-8><title>Video</title></head><body style="{DARK};overflow:hidden"><video src=clip.webm autoplay muted loop style="width:100vw;height:100vh;object-fit:cover"></video></body></html>""", encoding="utf-8")

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            got = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            AT.clear()
            AT.update(got)
            self.send_response(204)
            self.end_headers()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Quiet, directory=str(SITE)))
    threading.Thread(target=server.serve_forever, daemon=True).start()


# -- the hand on the mouse
def at():
    p = wintypes.POINT()
    user.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def move(x, y, s=None, bend=0.1):
    x0, y0 = at()
    far = math.hypot(x - x0, y - y0)
    s = s or min(1.5, 0.35 + far / 1300)
    bx, by, began = (y - y0) * bend, (x0 - x) * bend, time.time()
    while True:
        f = min(1.0, (time.time() - began) / s)
        e = f * f * f * (f * (6 * f - 15) + 10)
        k = math.sin(math.pi * e)
        user.SetCursorPos(round(x0 + (x - x0) * e + bx * k), round(y0 + (y - y0) * e + by * k))
        if f >= 1:
            return
        time.sleep(1 / 90)


def click():
    user.mouse_event(2, 0, 0, 0, 0)
    time.sleep(0.07)
    user.mouse_event(4, 0, 0, 0, 0)


def drag(x, y, s=1.2):
    user.mouse_event(2, 0, 0, 0, 0)
    time.sleep(0.12)
    move(x, y, s)
    time.sleep(0.12)
    user.mouse_event(4, 0, 0, 0, 0)


def wheel(n, gap=0.12):
    for _ in range(abs(n)):
        user.mouse_event(0x800, 0, 0, ctypes.c_ulong((120 if n > 0 else -120) & 0xFFFFFFFF), 0)
        time.sleep(gap)


KEYS = {"win": 0x5B, "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "esc": 0x1B, "enter": 0x0D, "f11": 0x7A, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28}


def keys(*names):
    codes = [KEYS.get(n) or ord(n.upper()) for n in names]
    far = {0x25, 0x26, 0x27, 0x28, 0x5B}
    for code in codes:
        user.keybd_event(code, 0, 1 if code in far else 0, 0)
    time.sleep(0.05)
    for code in reversed(codes):
        user.keybd_event(code, 0, 3 if code in far else 2, 0)


# -- what she is doing
def where():
    try:
        return json.loads((OUT / "where.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def busy():
    state = False
    for line in (OUT / "voice.jsonl").read_text(encoding="utf-8").splitlines():
        kind = json.loads(line)["kind"]
        state = True if kind in ("wanted", "clip") else False if kind in ("free", "cut") else state
    return state


def hush(most=20, first=2.5, still=0.6):
    """Until she has said what she has to say."""
    began, quiet, spoke = time.time(), None, False
    while time.time() - began < most:
        now = busy()
        spoke = spoke or now
        if now or not spoke and time.time() - began < first:
            quiet = None
        else:
            quiet = quiet or time.time()
            if time.time() - quiet > still:
                return
        time.sleep(0.1)


def under(x, y):
    """Which of her windows are over this spot."""
    return [k for k, v in where().items() if "/" in k and "#" not in k and v[0] - 12 <= x <= v[0] + v[2] + 12 and v[1] - 12 <= y <= v[1] + v[3] + 12]


def rest(name, x, y, most=9, want="ready", then=0.0, s=None):
    """Goes there, stays until she is ready, and notes what her box said. Waits for a window of hers that is in the way:
    those about a thing go by themselves once it is left."""
    x, y = round(x), round(y)
    if under(x, y):
        free = next(((a, b) for a, b in ((1000, 980), (1500, 980), (400, 980), (1500, 120), (400, 120)) if not under(a, b)), (960, 1000))
        move(*free)
        ends = time.time() + 11
        while time.time() < ends and under(x, y):
            time.sleep(0.2)
    move(x, y, s)
    began, best, first = time.time(), [], None
    while time.time() - began < most:
        now = where()
        if now.get("box"):
            best = now["box"]
            first = first or round(time.time() - began, 1)
        if now.get("state") in (want, "nothing") and time.time() - began > 1.6:
            break
        time.sleep(0.15)
    time.sleep(then)
    hush(16, 0.6)
    mark("rest", name=name, at=[x, y], state=where().get("state"), first=first, took=round(time.time() - began, 1), box=[r[:2] for r in best][:7], up=[k for k in where() if "/" in k and "#" not in k])


def say(text, wait=True):
    (OUT / "say.new").write_text(text, encoding="utf-8")
    os.replace(OUT / "say.new", OUT / "say.txt")
    if wait:
        hush(20, 6)


CHROME = next((p for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe") if os.path.exists(p)), "chrome")


def browse(address, wait=5.0):
    subprocess.Popen([CHROME, f"--user-data-dir={OUT / 'chrome'}", "--no-first-run", "--no-default-browser-check", "--start-maximized", "--disable-search-engine-choice-screen", "--lang=en-US", "--test-type",
                      "--enable-unsafe-swiftshader", "--hide-crash-restore-bubble", "--disable-features=Translate", address], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(wait)


def shut():
    keys("ctrl", "shift", "w")
    time.sleep(1.2)


FINDER = []


def around(x, y):
    from aurelia.sense.elements import open_finder
    if not FINDER:
        FINDER.append(open_finder())
    try:
        return FINDER[0].at(x, y)
    except Exception:
        return []


def link(boxes, least=28):
    """The first link with a long name, looked for where links are."""
    for x, y in boxes:
        for t in around(x, y):
            if t.kind == "link" and len(t.label) >= least and t.rect[3] < 400:
                return round(t.rect[0] + min(t.rect[2] / 2, 160)), round(t.rect[1] + t.rect[3] / 2), t.label
    return None


def center(name):
    got = next((v for k, v in where().items() if k.endswith(name)), None)
    return got


def seek(box, name="", kind="", least=0, step=(70, 46)):
    """The first thing in a part of the screen that is called so or is of that kind, asked of Windows itself."""
    left, top, right, bottom = box
    for y in range(top, bottom, step[1]):
        for x in range(left, right, step[0]):
            for t in around(x, y):
                if t.kind != "window" and (not name or name.lower() in t.label.lower()) and (not kind or t.kind == kind) and least <= t.rect[2] * t.rect[3] < 500_000 and t.rect[2] < 900 and (t.label or kind):
                    return round(t.rect[0] + t.rect[2] / 2), round(t.rect[1] + t.rect[3] / 2), t.label
    return None


# -- the scenes
def desktop():
    say("Hello. I am Aurelia. Point at anything, and I will tell you what I see.")
    rest("bin", 47, 55, 5)
    rest("chrome", 47, 237, 9, then=2.0)
    rest("moon", 1344, 252, 14, then=5.0)
    rest("gate", 1240, 640, 12, then=3.0)
    rest("words", 800, 862, 9, then=3.0)
    rest("clock", 1840, 1052, 6, then=0.8)


def start_menu():
    keys("win")
    time.sleep(2.5)
    for name in ("Microsoft Edge", "Terminal"):
        spot = seek((680, 400, 1300, 640), name)
        mark("in the start menu", name=name, at=spot)
        if spot:
            rest(name, spot[0], spot[1] - 8, 12, then=3.0)
    move(900, 600, 0.6)
    keys("esc")
    time.sleep(0.8)


def mail():
    browse(f"http://127.0.0.1:{PORT}/mail.html", 6)
    say("A message from Priya. Let me read it with you.", wait=False)
    for name in ("arusha", "serengeti", "lion"):
        if name in AT:
            rest(name, *AT[name][:2], 11, then=3.5)
            hush(14)


def album():
    browse(f"http://127.0.0.1:{PORT}/album.html", 4)
    say("Pictures next. No captions, and no names in the files.", wait=False)
    for name in [n for n, _ in THINGS if (SITE / f"{n}.jpg").is_file()]:
        for _ in range(30):                 # until the picture is well in view
            if name in AT and 330 < AT[name][1] < 640:
                break
            wheel(-1 if name not in AT or AT[name][1] >= 640 else 1, 0.05)
            time.sleep(0.45)
        if name in AT:
            deep = name in ("lion", "cyclist", "plane")
            rest(name, AT[name][0], AT[name][1] + (0.1 * AT[name][3] if name != "cyclist" else 0), 15, then=8.0 if deep else 3.5)
            hush(22 if deep else 10)


def search():
    """Google asks computers in a data centre to prove that they are people, so this is another search engine."""
    for words in ("sports car", "dog breeds", "beetle macro"):
        browse(f"https://www.bing.com/images/search?q={urllib.parse.quote_plus(words)}&setlang=en&cc=us", 5)
        shot("search-" + words.split()[0])
        wheel(-3)
        time.sleep(1.2)
        for n in range(2):
            spot = seek(((260, 420, 900, 900), (1000, 380, 1700, 900))[n], kind="image", least=16000, step=(110, 90))
            mark("found", words=words, at=spot)
            if spot:
                rest(f"{words} {n + 1}", *spot[:2], 11, then=2.5)


def news():
    browse("https://www.bbc.com/news", 7)
    shot("news")
    wheel(-3)
    time.sleep(0.8)
    found = link([(x, y) for y in range(330, 900, 70) for x in (480, 760, 1100)])
    mark("link", found=found)
    if found:
        rest("headline", *found[:2], 7, then=1.0)
        click()
        time.sleep(5)
    wheel(-4)
    rest("article", 760, 560, 14, then=8.0)
    hush(20)
    wheel(-5)
    rest("further", 760, 520, 6, then=1.0)


def earth():
    browse("https://earth.google.com/web/@-2.3333,34.8333,1500a,60000d,35y,0h,0t,0r", 24)
    for _ in range(3):                      # what Google wants to tell first
        spot = seek((1100, 200, 1280, 420), "close", step=(20, 14)) or seek((1100, 200, 1280, 420), "dismiss", step=(20, 14))
        if spot:
            move(*spot[:2])
            click()
            time.sleep(1.5)
            break
        keys("esc")
        time.sleep(1.2)
    shot("earth")
    rest("earth", 960, 620, 14, then=6.0)
    hush(20)
    drag(700, 420, 1.4)
    time.sleep(3)
    rest("earth 2", 1000, 600, 12, then=4.0)
    hush(14)
    shot("earth2")


def game():
    browse("https://gabrielecirulli.github.io/2048/", 5)
    keys("f11")
    time.sleep(2)
    shot("game")
    say("A game. I will read the board, and find you the best move.", wait=False)
    rest("game", 960, 700, 8, then=2.0)
    last, moves = None, 0
    until = time.time() + 28
    while time.time() < until:
        best = next((r[1] for r in where().get("box") or [] if r[0] == "Best move"), "")
        way = best.split(":")[0].lower()
        if way in KEYS and best != last or way in KEYS and random.random() < 0.12:
            keys(way)
            moves, last = moves + 1, best
            time.sleep(0.45)
        time.sleep(0.1)
    mark("moves", n=moves, box=where().get("box"))
    keys("f11")


def video():
    if not (SITE / "clip.webm").is_file():
        return mark("no clip")
    browse(f"http://127.0.0.1:{PORT}/clip.html", 3)
    keys("f11")
    time.sleep(2)
    say("Full screen is no problem. I stay above it, and I keep watching.", wait=False)
    rest("video", 960, 560, 12, then=9.0)
    shot("video")
    keys("f11")


def blind():
    browse(f"http://127.0.0.1:{PORT}/test.html", 3)
    keys("f11")
    time.sleep(1.5)
    say("Now a blind test. Random photos, without a word of text. I answer first, then you see the name of the file.")
    for n in range(1, 9):
        if not (SITE / f"{n}.jpg").is_file():
            break
        rest(f"blind {n}", 960 + random.randint(-30, 30), 540 + random.randint(-30, 30), 5, want="named", then=1.2, s=0.6)
        keys("r")
        time.sleep(1.8)
        keys("n")
        move(960 + (300 if n % 2 else -300), 940, 0.5)
        time.sleep(0.4)
    keys("f11")


def scan():
    keys("win", "d")
    time.sleep(1.5)
    keys("ctrl", "alt", "s")
    time.sleep(6)
    keys("esc")
    say("Everything you saw is in my record, so that a second program can check my work. That was me. Shall we begin?")


def shot(name):
    import mss
    from PIL import Image
    with mss.mss() as eye:
        raw = eye.grab(eye.monitors[1])
    Image.frombytes("RGB", raw.size, raw.rgb).resize((960, 540)).save(OUT / f"shot-{name}.jpg", quality=70)


SCENES = [desktop, start_menu, mail, album, search, news, earth, game, video, blind, scan]


def send(path, name):
    text = base64.b64encode(Path(path).read_bytes()).decode()
    print(f"SEND {name} {len(text)}")
    print("\n".join(f"PIC {name} {text[i:i + 16000]}" for i in range(0, len(text), 16000)), flush=True)


def main():
    import imageio_ffmpeg
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    env = {**os.environ, "FILM_OUT": str(OUT), "AURELIA_HOME": str(HOME), "LOCALAPPDATA": str(HOME), "PYTHONUTF8": "1"}
    (HOME / "welcomed").touch()
    (OUT / "voice.jsonl").touch()
    get = subprocess.Popen([sys.executable, "-c", "from aurelia.mind import natural, eyes; natural.fetch(); eyes.fetch_eyes(); print('fetched', natural.ready(), eyes.ready())"], env=env)
    moon = json.loads(fetch("https://commons.wikimedia.org/w/api.php", {"action": "query", "format": "json", "formatversion": 2, "titles": "File:FullMoon2010.jpg|File:Moon nearside LRO.jpg", "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 800}) or b"{}")
    for page in (moon.get("query") or {}).get("pages") or []:
        if page.get("imageinfo"):
            Path(os.environ["TEMP"], "moon.jpg").write_bytes(fetch(page["imageinfo"][0]["thumburl"]))
            CREDITS.append(page["title"][5:] + " (" + re.sub(r"<[^>]+>", "", str({k: v.get("value") for k, v in page["imageinfo"][0]["extmetadata"].items() if k in ("Artist", "LicenseShortName")}))[:160] + ")")
    key = pictures()
    pages(key)
    get.wait(240)
    stage.ready()
    time.sleep(2)
    errors = open(OUT / "app.log", "w", encoding="utf-8")
    app = subprocess.Popen([sys.executable, str(HERE / "app.py"), "--profile", "balanced", "--brain", "none", "--listen", "off", "--no-updates", "--voice", "natural", "--verbose"], env=env, stdout=errors, stderr=errors)
    move(960, 640, 0.2)
    ends = time.time() + 90
    while time.time() < ends and not (OUT / "where.json").is_file():
        time.sleep(0.5)
    time.sleep(6)
    told = open(OUT / "ffmpeg.log", "w")
    camera = subprocess.Popen([ffmpeg, "-y", "-f", "gdigrab", "-framerate", "30", "-draw_mouse", "1", "-i", "desktop", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", "-pix_fmt", "yuv420p", str(OUT / "take.mkv")],
                              stdin=subprocess.PIPE, stdout=told, stderr=told)
    time.sleep(2)
    wanted = sys.argv[2:]
    for scene in SCENES:
        if wanted and scene.__name__ not in wanted:
            continue
        if time.time() - BEGAN > 1500:
            mark("no time left")
            break
        mark("scene", name=scene.__name__)
        try:
            scene()
        except Exception:
            traceback.print_exc()
        hush(12, 0.5)
        shut() if scene.__name__ in ("search", "news", "earth", "game", "video", "blind") else None
        if app.poll() is not None:
            mark("she stopped", code=app.poll())
            break
    mark("end")
    camera.communicate(b"q", timeout=60)
    app.kill()
    log = (OUT / "app.log").read_text(encoding="utf-8", errors="replace")
    print("APPLOG", log[-9000:])
    print("FFMPEG", re.findall(r"start: [\d.]+", (OUT / "ffmpeg.log").read_text(errors="replace")), (OUT / "ffmpeg.log").read_text(errors="replace")[-300:])
    subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-i", str(OUT / "take.mkv"), "-c:v", "libx264", "-preset", "veryfast", "-crf", os.environ.get("FILM_CRF", "27"), "-g", "60", "-pix_fmt", "yuv420p", str(OUT / "take.mp4")])
    import zipfile
    with zipfile.ZipFile(OUT / "voice.zip", "w", zipfile.ZIP_DEFLATED) as box:
        for path in [*OUT.glob("*.pcm"), *OUT.glob("*.jsonl"), *OUT.glob("shot-*.jpg"), OUT / "ffmpeg.log", OUT / "app.log", *SITE.glob("*.jpg"), *(HOME.rglob("record/**/*.jsonl"))]:
            box.write(path, path.relative_to(OUT))
    (OUT / "credits.json").write_text(json.dumps({"credits": CREDITS, "key": key}, ensure_ascii=False), encoding="utf-8")
    send(OUT / "credits.json", "credits.json")
    send(OUT / "voice.zip", "voice.zip")
    send(OUT / "take.mp4", "take.mp4")


if __name__ == "__main__":
    main()
