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


def clip():
    """A short video of animals, in a size that a browser without a graphics card can play."""
    for search in ("lion Serengeti", "lions walking", "cheetah", "elephants savanna", "giraffe"):
        time.sleep(4)
        got = json.loads(fetch("https://commons.wikimedia.org/w/api.php", {
            "action": "query", "format": "json", "formatversion": 2, "generator": "search", "gsrnamespace": 6, "gsrsearch": f"filetype:video {search}", "gsrlimit": 15,
            "prop": "videoinfo", "viprop": "url|size|mime|derivatives|extmetadata", "viextmetadatafilter": "LicenseShortName|Artist"}) or b"{}")
        found = sorted((got.get("query") or {}).get("pages") or [], key=lambda p: p.get("index", 99))
        print("CLIPS", search, [(p["title"][5:60], (p.get("videoinfo") or [{}])[0].get("duration")) for p in found], str(got)[:200] if not found else "", flush=True)
        for page in found:
            info = (page.get("videoinfo") or [{}])[0]
            sizes = [d for d in info.get("derivatives") or [] if "webm" in d.get("type", "") and 400 <= (d.get("height") or 0) <= 800]
            if not 8 <= (info.get("duration") or 0) <= 180 or not sizes:
                continue
            body = fetch(max(sizes, key=lambda d: d["height"])["src"])
            print("CLIP", page["title"], len(body), flush=True)
            if 200_000 < len(body) < 90_000_000:
                extra = info.get("extmetadata") or {}
                (SITE / "clip.webm").write_bytes(body)
                CREDITS.append(page["title"][5:] + " (" + re.sub(r"<[^>]+>", "", (extra.get("Artist") or {}).get("value", "")).strip()[:80] + ", " + (extra.get("LicenseShortName") or {}).get("value", "") + ")")
                return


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


#: From Open Images (CC BY 2.0). The album was chosen for this film; the eight of the blind test were drawn by chance by a
#: program, which left out photos with words in them.
PHOTOS = json.loads((HERE / "photos.json").read_text(encoding="utf-8"))
THINGS = ("lion", "car", "cyclist", "plane", "helicopter", "beetle", "dog")
ALONE = ("moon", "hazy")           # on a page of their own


def photo(number):
    return fetch(f"https://s3.amazonaws.com/open-images-dataset/{number if '/' in number else 'validation/' + number}.jpg")


def hazy(body):
    """As from far away or a poor camera: made small, then large again."""
    import cv2
    import numpy
    picture = cv2.resize(cv2.imdecode(numpy.frombuffer(body, numpy.uint8), cv2.IMREAD_COLOR), (1024, 765), interpolation=cv2.INTER_AREA)
    small = cv2.resize(picture, None, fx=0.15, fy=0.15, interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", cv2.resize(small, (1024, 765), interpolation=cv2.INTER_CUBIC), [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()


def plane():
    """One whose number can be read off the picture, and that the register knows."""
    import cv2
    import numpy
    from aurelia.mind.lookup import TAIL, Lookup
    from aurelia.sense.shapes import WordReader
    reader, look, began, first = WordReader(), Lookup(), time.time(), None
    for number, credit in PHOTOS["planes"]:
        if time.time() - began > 100:
            break
        body = photo(number)
        first = first or (body, credit)
        picture = cv2.imdecode(numpy.frombuffer(body, numpy.uint8), cv2.IMREAD_COLOR) if body else None
        if picture is None or picture.shape[1] < 1.2 * picture.shape[0]:
            continue
        words = [t.label.upper().strip(" .,:;|'\"") for t in reader.read(picture[..., ::-1].copy(), (0, 0)) if t.kind == "word"]
        tail = next((w for w in words if TAIL.fullmatch(w)), None)
        if tail:
            found = look.aircraft(tail)
            print("PLANE", number, tail, found.title, found.facts, flush=True)
            if found.facts.get("Type"):
                return body, credit
    return first


def pictures():
    key = {}
    for name in THINGS:
        body, credit = plane() if name == "plane" else (photo(PHOTOS["album"][name][0]), PHOTOS["album"][name][1])
        if body:
            (SITE / f"{name}.jpg").write_bytes(body)
            CREDITS.append(credit)
    for name in ALONE:
        space = Path(os.environ["TEMP"], "moon.jpg")
        if name == "moon" and space.is_file():
            (SITE / "moon.jpg").write_bytes(space.read_bytes())
            continue
        body = photo(PHOTOS["album"][name][0])
        if body:
            (SITE / f"{name}.jpg").write_bytes(hazy(body) if name == "hazy" else body)
            CREDITS.append(PHOTOS["album"][name][1])
    for number, (photo_id, label, credit) in enumerate(PHOTOS["blind"], 1):
        (SITE / f"{number}.jpg").write_bytes(photo(photo_id))
        key[number] = label
        CREDITS.append(credit)
    if not sys.argv[2:] or "c" in sys.argv[2:] or "video" in sys.argv[2:]:
        clip()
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
    cells = "".join(f'<div style="margin:0 0 240px 90px"><img id="{n}" src="{n}.jpg" style="height:600px;border-radius:10px"></div>' for n in THINGS if (SITE / f"{n}.jpg").is_file())
    (SITE / "album.html").write_text(f'<!doctype html><html><head><meta charset=utf-8><title>Photos</title></head><body style="{DARK};padding:30px 60px">{cells}<div style="height:700px"></div>{SPOTS}</body></html>', encoding="utf-8")
    (SITE / "test.html").write_text(f"""<!doctype html><html><head><meta charset=utf-8><title>Photos</title></head><body style="{DARK};overflow:hidden">
<img id=p style="position:absolute;left:0;top:0;width:100vw;height:100vh;object-fit:contain"><div id=t style="position:absolute;left:0;right:0;bottom:70px;text-align:center;font-size:30px;text-shadow:0 0 9px #000,0 0 5px #000"></div>
<script>const key={json.dumps(key)};let n=1;const p=document.getElementById('p'),t=document.getElementById('t');const go=()=>{{p.src=n+'.jpg';t.textContent=''}};go();
addEventListener('keydown',e=>{{if(e.key=='r')t.textContent='The answer key says: '+key[n];if(e.key=='n'){{n++;go()}}}})</script></body></html>""", encoding="utf-8")
    for name in ALONE:
        (SITE / f"{name}.html").write_text(f'<!doctype html><html><head><meta charset=utf-8><title>Photo</title></head><body style="{DARK};background:#000;overflow:hidden"><img id=p src="{name}.jpg" style="position:absolute;left:180px;top:20px;height:calc(100vh - 70px)">{SPOTS}</body></html>', encoding="utf-8")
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


def write(text, gap=0.055):
    """On the keyboard, a letter at a time."""
    for letter in text:
        code = user.VkKeyScanW(ord(letter))
        shift = code >> 8 & 1
        if shift:
            user.keybd_event(0x10, 0, 0, 0)
        user.keybd_event(code & 0xFF, 0, 0, 0)
        user.keybd_event(code & 0xFF, 0, 2, 0)
        if shift:
            user.keybd_event(0x10, 0, 2, 0)
        time.sleep(gap * random.uniform(0.6, 1.5))


def tell(text, stay=4.0, most=25):
    """Typed to her, on the bar that Ctrl+Alt+Space opens."""
    mark("told", text=text)
    keys("ctrl", "alt", "space")
    time.sleep(0.9)
    write(text)
    time.sleep(0.5)
    keys("enter")
    hush(most, 4)
    time.sleep(stay)


KEYS = {"space": 0x20, "win": 0x5B, "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "esc": 0x1B, "enter": 0x0D, "f11": 0x7A, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28}


def keys(*names):
    codes = [KEYS.get(n) or ord(n.upper()) for n in names]
    far = {0x25, 0x26, 0x27, 0x28, 0x5B}
    press = lambda code, how: user.keybd_event(code, user.MapVirtualKeyW(code, 0), how, 0)     # games go by the key's place
    for code in codes:
        press(code, 1 if code in far else 0)
    time.sleep(0.05)
    for code in reversed(codes):
        press(code, 3 if code in far else 2)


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
        if now.get("state") in (want, "nothing") and time.time() - began > (1.6 if now.get("state") == want else 5.0):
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
    rest("gate", 1240, 640, 18, then=4.0)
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
    ends = time.time() + 25                 # a browser that starts for the first time takes its time
    while time.time() < ends and "lion" not in AT:
        time.sleep(0.3)
    time.sleep(1)
    say("A message from Priya. Let me read it with you.", wait=False)
    for name in ("arusha", "serengeti", "lion"):
        if name in AT:
            rest(name, *AT[name][:2], 11, then=3.5)
            hush(14)


def notes():
    """Two notes on the desktop that do not agree. She reads both, and says so."""
    for name, words in (("Safari", "Two notes about the same trip."), ("Trip budget", "")):
        keys("win", "d")
        time.sleep(1.8)
        spot = seek((20, 20, 700, 980), name, step=(44, 34))
        mark("note", name=name, at=spot)
        if not spot:
            continue
        move(spot[0], spot[1] - 14)
        time.sleep(0.6)
        click()
        time.sleep(0.09)
        click()
        time.sleep(4)
        if words:
            say(words, wait=False)
        text = next(((x, y) for y in range(140, 900, 24) for x in (300, 500, 760) for t in around(x, y) if t.kind in ("word", "line") and re.search("budget for|serengeti", t.label, re.I)), (420, 330))
        rest("note " + name, *text, 9, then=4.0)
        tell("read the metadata", 5) if name == "Trip budget" else None
        hush(16)
        shot("note-" + name.split()[0])


def trip():
    """What she read in the mail and in the notes is enough to plan with."""
    tell("plan the safari trip", 7, 40)
    shot("trip")
    for name, spot in list(where().items()):
        if "#" not in name and "trip" in name:
            move(spot[0] + spot[2] / 2, spot[1] + min(120, spot[3] / 2))
            time.sleep(2.2)
    tell("which budget is right", 4)
    tell("what is my schedule", 5)
    tell("brief me", 5, 45)
    shot("brief")
    keys("ctrl", "alt", "b")
    time.sleep(4)
    keys("ctrl", "alt", "b")


def one_photo(name, wait=4.0):
    AT.clear()
    browse(f"http://127.0.0.1:{PORT}/{name}.html", wait)
    ends = time.time() + 15
    while time.time() < ends and "p" not in AT:
        time.sleep(0.3)
    return AT.get("p")


def moon():
    """The longer she looks, the deeper she goes."""
    p = one_photo("moon")
    if not p:
        return
    side = p[3] / 754                       # of the photo as it was measured: the disc's middle is at (0.55, 0.49) of it
    say("The Moon. Watch what happens when I keep looking.", wait=False)
    rest("moon photo", p[0] - 0.02 * p[2], p[1] - 0.06 * p[3], 26, then=10.0)
    shot("moon")
    for name in ("Mare Crisium", "Tycho", "Copernicus"):
        spot = where().get("details", {}).get(name)
        mark("place", name=name, at=spot, side=round(side, 2))
        if spot:
            rest(name, *spot, 12, then=4.5)
    shot("moon2")


def haze():
    p = one_photo("hazy")
    if not p:
        return
    say("This photo was made hazy on purpose. Let me see what I can still read.", wait=False)
    rest("hazy", p[0] - 0.24 * p[2], p[1] - 0.06 * p[3], 30, then=14.0)
    shot("hazy")
    hush(25, 5)


def album():
    AT.clear()
    browse(f"http://127.0.0.1:{PORT}/album.html", 4)
    ends = time.time() + 15
    while time.time() < ends and "car" not in AT:
        time.sleep(0.3)
    say("Pictures next. No captions, and no names in the files.", wait=False)
    for name in [n for n in THINGS if (SITE / f"{n}.jpg").is_file()]:
        for _ in range(30):                 # until the picture is well in view
            if name in AT and 430 < AT[name][1] < 720:
                break
            wheel(-1 if name not in AT or AT[name][1] >= 720 else 1, 0.05)
            time.sleep(0.45)
        if name in AT:
            deep = name in ("lion", "cyclist", "plane", "car")
            rest(name, AT[name][0], AT[name][1] + (0.1 * AT[name][3] if name != "cyclist" else 0), 15, then=12.0 if deep else 3.5)
            hush(22 if deep else 10)
            if deep:
                shot(name)
            # And what exactly is under the pointer: the helmet of the cyclist, the wheel of the car.
            for part, across, down in {"cyclist": [("helmet", 0.17, -0.39), ("handlebar", -0.02, 0.34)], "car": [("wheel", 0.05, 0.22), ("headlight", -0.11, 0.06)]}.get(name, []):
                rest(f"{name}: {part}", AT[name][0] + across * AT[name][2], AT[name][1] + down * AT[name][3], 12, then=4.5)
                shot(f"{name}-{part}")


def search():
    """Google asks computers in a data centre to prove that they are people, so this is another search engine."""
    for words in ("Lamborghini car", "Dalmatian dog", "stag beetle"):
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
        rest("headline", *found[:2], 9, then=3.0)
        click()
        time.sleep(5)
    wheel(-3)
    time.sleep(0.6)
    text = next((spot for y in range(400, 900, 40) for t in around(700, y) if t.kind in ("word", "line") and re.search(r"\w{4}", t.label) and (spot := (700, y))), (700, 640))
    rest("article", *text, 20, then=10.0)
    hush(24)
    wheel(-5)
    rest("further", 700, 520, 9, then=2.0)


def earth():
    browse("https://earth.google.com/web/@-2.3333,34.8333,1500a,60000d,35y,0h,0t,0r", 24)
    for spot in ((1162, 318), (67, 235)):   # what Google wants to tell first
        move(*spot)
        click()
        time.sleep(1.5)
    shot("earth")
    rest("earth", 900, 560, 16, then=8.0)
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
    move(960, 640)
    keys("esc")                             # its welcome, over the upper edge
    click()
    rest("game", 960, 640, 10, then=2.0)
    last, moves = None, 0
    until = time.time() + 34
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


def ignore():
    """Nothing of her is left on the screen, until she is called back."""
    say("Watching a film, or doing homework? Press Control, Alt and I, and I am gone.")
    keys("ctrl", "alt", "i")
    mark("ignoring", on=True)
    time.sleep(3.2)
    move(700, 700)
    time.sleep(2)
    move(1200, 500)
    time.sleep(1.5)
    shot("ignore")
    keys("ctrl", "alt", "i")
    mark("ignoring", on=False)
    hush(12, 5)
    time.sleep(1)


def abilities():
    """One was left out on purpose: she knows of it, and gets it when asked."""
    tell("what can you add", 6)
    shot("abilities")
    tell("get clearing pictures", 8, 30)
    shot("abilities2")
    tell("how is the computer", 4)
    tell("what is my schedule", 5)


def blind():
    browse(f"http://127.0.0.1:{PORT}/test.html", 3)
    keys("f11")
    time.sleep(1.5)
    tell("eyes only", 3)
    say("Now a blind test. Random photos, without a word of text. I answer first, then you see what the answer key says.")
    for n in range(1, 9):
        if not (SITE / f"{n}.jpg").is_file():
            break
        rest(f"blind {n}", 960 + random.randint(-30, 30), 540 + random.randint(-30, 30), 14, want="named", then=1.6, s=0.6)
        keys("r")
        time.sleep(1.8)
        keys("n")
        move(1700 if n % 2 else 130, 1010, 0.5)
        ends = time.time() + 7
        while time.time() < ends and any("aurelia-found" in k and "#" not in k for k in where()):
            time.sleep(0.2)
    keys("f11")


def scan():
    keys("win", "d")
    time.sleep(1.5)
    keys("ctrl", "alt", "s")
    time.sleep(5)
    shot("scan")
    tell("lock on to 5", 4)
    keys("esc")
    hush(12, 4)
    move(1000, 640)
    time.sleep(1)
    say("Everything you saw is in my record, so that a second program can check my work. That was me. Shall we begin?")
    time.sleep(1.5)


def shot(name):
    import mss
    from PIL import Image
    with mss.mss() as eye:
        raw = eye.grab(eye.monitors[1])
    Image.frombytes("RGB", raw.size, raw.rgb).resize((960, 540)).save(OUT / f"shot-{name}.jpg", quality=70)


PARTS = {"a": [desktop, start_menu, mail, notes, trip, earth], "b": [moon, album, haze, search], "c": [news, game, video, ignore, blind, abilities, scan]}
SCENES = [scene for part in PARTS.values() for scene in part]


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
    get = subprocess.Popen([sys.executable, "-c", "import os\nfrom aurelia.mind import natural, eyes; natural.fetch(); eyes.fetch_eyes(); print('fetched', natural.ready(), eyes.ready())\nfrom aurelia.mind.abilities import Abilities, CATALOGUE\na = Abilities()\nfor one in CATALOGUE:\n    if one.key != os.environ.get('FILM_WITHOUT') and not a.has(one.key): a.fetch(one.key)\nprint('abilities', [one.key for one in CATALOGUE if a.has(one.key)])"], env=env)
    moon = json.loads(fetch("https://commons.wikimedia.org/w/api.php", {"action": "query", "format": "json", "formatversion": 2, "titles": "File:Moon nearside LRO.jpg", "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 1280}) or b"{}")
    for page in (moon.get("query") or {}).get("pages") or []:
        if page.get("imageinfo"):
            Path(os.environ["TEMP"], "moon.jpg").write_bytes(fetch(page["imageinfo"][0]["thumburl"]))
            CREDITS.append(page["title"][5:] + " (" + re.sub(r"<[^>]+>", "", str({k: v.get("value") for k, v in page["imageinfo"][0]["extmetadata"].items() if k in ("Artist", "LicenseShortName")}))[:160] + ")")
    key = pictures()
    pages(key)
    get.wait(400)
    stage.ready()
    time.sleep(2)
    errors = open(OUT / "app.log", "w", encoding="utf-8")
    move(960, 640, 0.2)
    told = open(OUT / "ffmpeg.log", "w")
    camera = subprocess.Popen([ffmpeg, "-y", "-f", "gdigrab", "-framerate", "30", "-draw_mouse", "1", "-i", "desktop", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", "-pix_fmt", "yuv420p", str(OUT / "take.mkv")],
                              stdin=subprocess.PIPE, stdout=told, stderr=told)
    def tidy():                             # Windows wants to talk about its paging file
        while camera.poll() is None:
            subprocess.run(["taskkill", "/F", "/IM", "SystemPropertiesPerformance.exe"], capture_output=True)
            time.sleep(4)
    threading.Thread(target=tidy, daemon=True).start()
    time.sleep(3)                           # how she wakes is part of it
    mark("scene", name="wakes")
    app = subprocess.Popen([sys.executable, str(HERE / "app.py"), "--profile", "balanced", "--brain", "none", "--listen", "off", "--no-updates", "--voice", "natural", "--verbose"], env=env, stdout=errors, stderr=errors)
    ends = time.time() + 90
    while time.time() < ends and not (OUT / "where.json").is_file():
        time.sleep(0.5)
    hush(25, 12)
    time.sleep(1.5)
    wanted = [scene.__name__ for name in sys.argv[2:] for scene in PARTS.get(name, [])] or sys.argv[2:]
    for scene in SCENES:
        if wanted and scene.__name__ not in wanted:
            continue
        if time.time() - BEGAN > 1620:
            mark("no time left")
            break
        mark("scene", name=scene.__name__)
        try:
            scene()
        except Exception:
            traceback.print_exc()
        hush(12, 0.5)
        keys("f11") if scene.__name__ == "ignore" else None
        shut() if scene.__name__ in ("moon", "haze", "search", "news", "earth", "game", "blind", "ignore") else None
        if app.poll() is not None:
            mark("she stopped", code=app.poll())
            break
    mark("end")
    camera.communicate(b"q", timeout=60)
    app.kill()
    log = (OUT / "app.log").read_text(encoding="utf-8", errors="replace")
    print("APPLOG", log[-9000:])
    print("FFMPEG", re.findall(r"start: [\d.]+", (OUT / "ffmpeg.log").read_text(errors="replace")), (OUT / "ffmpeg.log").read_text(errors="replace")[-300:])
    subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-i", str(OUT / "take.mkv"), "-c:v", "libx264", "-preset", "veryfast", "-crf", os.environ.get("FILM_CRF", "23"), "-g", "60", "-pix_fmt", "yuv420p", str(OUT / "take.mp4")])
    import zipfile
    with zipfile.ZipFile(OUT / "voice.zip", "w", zipfile.ZIP_DEFLATED) as box:
        for path in [*OUT.glob("*.pcm"), *OUT.glob("*.jsonl"), *OUT.glob("shot-*.jpg"), OUT / "ffmpeg.log", OUT / "app.log", *SITE.glob("*.jpg"), *(HOME.rglob("record*/**/*.jsonl"))]:
            box.write(path, path.relative_to(OUT))
    (OUT / "credits.json").write_text(json.dumps({"credits": CREDITS, "key": key}, ensure_ascii=False), encoding="utf-8")
    send(OUT / "credits.json", "credits.json")
    send(OUT / "voice.zip", "voice.zip")
    send(OUT / "take.mp4", "take.mp4")


if __name__ == "__main__":
    main()
