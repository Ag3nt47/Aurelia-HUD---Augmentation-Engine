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


def titled(name, title):
    """A photo from Wikimedia Commons that was chosen before, by its title: no search is asked for."""
    got = json.loads(fetch("https://commons.wikimedia.org/w/api.php", {"action": "query", "format": "json", "formatversion": 2, "titles": "|".join(f"File:{title}{end}" for end in (".jpg", ".JPG", ".png", ".jpeg")),
                                                                          "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 1280, "iiextmetadatafilter": "LicenseShortName|Artist"}) or b"{}")
    for page in (got.get("query") or {}).get("pages") or []:
        for info in page.get("imageinfo") or []:
            body = fetch(info.get("thumburl") or info["url"])
            if len(body) > 40_000:
                extra = info.get("extmetadata") or {}
                (SITE / f"{name}.jpg").write_bytes(body)
                CREDITS.append(f"{title} (" + re.sub(r"<[^>]+>", "", (extra.get("Artist") or {}).get("value", "")).strip()[:80] + ", " + (extra.get("LicenseShortName") or {}).get("value", "") + ")")
                print("TITLED", name, title, len(body), flush=True)
                return True
    print("TITLED has nothing for", name, str(got)[:200], flush=True)
    return False


def film(name, titles):
    """Videos from Wikimedia Commons by their titles, in a size that a browser without a graphics card can play."""
    out = []
    for title in titles:
        time.sleep(3)
        got = json.loads(fetch("https://commons.wikimedia.org/w/api.php", {"action": "query", "format": "json", "formatversion": 2, "titles": f"File:{title}",
                                                                              "prop": "videoinfo", "viprop": "url|size|derivatives|extmetadata", "viextmetadatafilter": "LicenseShortName|Artist"}) or b"{}")
        for page in (got.get("query") or {}).get("pages") or []:
            info = (page.get("videoinfo") or [{}])[0]
            sizes = [d for d in info.get("derivatives") or [] if "webm" in d.get("type", "") and 400 <= (d.get("height") or 0) <= 800]
            if not sizes:
                continue
            body = fetch(max(sizes, key=lambda d: d["height"])["src"])
            print("FILM", name, title, len(body), flush=True)
            if len(body) > 200_000:
                extra = info.get("extmetadata") or {}
                path = SITE / f"{name}{len(out)}.webm"
                path.write_bytes(body)
                out.append((path, f"{title} (" + re.sub(r"<[^>]+>", "", (extra.get("Artist") or {}).get("value", "")).strip()[:80] + ", " + (extra.get("LicenseShortName") or {}).get("value", "") + ")"))
    return out


#: What flies, and how to look for a video of it. How much of it her own finder sees in flight decides which are shown, and from where.
MORE = (("ball", "basketball shooting"), ("ball", "juggling balls"), ("frisbee", "frisbee dog"), ("ball", "football freestyle juggling"), ("ball", "tennis serve"), ("ball", "basketball free throw"),
        ("ball", "ball throw catch"), ("ball", "volleyball serve"), ("ball", "contact juggling"), ("frisbee", "ultimate frisbee"))


def titles(search, most=2):
    """Short videos on Wikimedia Commons that a search gives."""
    got = json.loads(fetch("https://commons.wikimedia.org/w/api.php", {"action": "query", "format": "json", "formatversion": 2, "generator": "search", "gsrnamespace": 6, "gsrlimit": 15,
                                                                        "gsrsearch": f"filetype:video {search}", "prop": "videoinfo", "viprop": "size"}) or b"{}")
    out = []
    for page in sorted((got.get("query") or {}).get("pages") or [], key=lambda p: p.get("index", 99)):
        info = (page.get("videoinfo") or [{}])[0]
        if 6 <= (info.get("duration") or 0) <= 150 and (info.get("height") or 0) >= 480 and (info.get("width") or 0) > (info.get("height") or 0):
            out.append(page["title"][5:])
    return out[:most]


def flights(path, most=45):
    """When something is seen to fly in a video: a second at a time."""
    import cv2
    from aurelia.mind.abilities import Abilities
    from aurelia.mind.flight import Flights
    from aurelia.mind.nets import Nets
    nets, sky, seen, n, turn, still = Nets(Abilities(), 4), Flights(), [], 0, 0, []
    video = cv2.VideoCapture(str(path))
    rate, began = video.get(cv2.CAP_PROP_FPS) or 30, time.time()
    while time.time() - began < most:
        for _ in range(max(1, round(rate / 15))):
            ok, picture = video.read()
            n += 1
        if not ok:
            break
        small = cv2.resize(picture, (1280, 720), interpolation=cv2.INTER_AREA)
        sky.next(small, n / rate, still)
        turn += 1
        if turn % 4 == 0:                       # just as she does: the whole picture and the close look in turns
            all_there = nets.moving(small, 0.15)
            still = [t.box for t in all_there if t.name == "Person" and t.score > 0.35]
            sky.told([(t.name, t.score, t.box) for t in all_there])
        elif turn % 4 == 2:
            sheet, parts = sky.closer()
            if sheet is not None:
                sky.answered(parts, [(t.name, t.score, t.box) for t in nets.moving(sheet, 0.15)])
        if sky.best is not None and sky.seen(sky.best) and sky.best.known >= 0.3 and sky.best.size >= 9:      # surely one, and large enough to be seen in a film
            seen.append(n / rate)
    return seen, n / rate


def cut(source, name, start, long):
    """The seconds that are shown, as a file of their own, so that the page can play them round and round."""
    import imageio_ffmpeg
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-ss", str(start), "-t", str(long), "-i", str(source), "-an", "-vf", "scale=1280:-2", "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(SITE / f"{name}.mp4")], check=False)


def videos():
    drive = fetch("https://raw.githubusercontent.com/udacity/CarND-Vehicle-Detection/master/project_video.mp4")
    if len(drive) > 1_000_000:
        (OUT / "drive.mp4").write_bytes(drive)
        cut(OUT / "drive.mp4", "street", 17, 32)
        CREDITS.append("project_video.mp4 (Udacity, Self-Driving Car Engineer, MIT licence)")
    old = film("old", ["(4k, 60 fps) San Francisco, a Trip down Market Street, April 14, 1906.webm"])
    if old:
        cut(old[0][0], "old", 210, 40)
        CREDITS.append(old[0][1])
    if not sys.argv[2:] or {"f", "ball", "ball1", "ball2"} & set(sys.argv[2:]):
        balls()


#: What flies, by the file it is shown from.
FLYING = {}


def balls():
    """Three videos in which something small flies, the ones with the most of it that she can see."""
    found, began, had = [], time.time(), set()
    for n, (what, search) in enumerate(MORE):
        if time.time() - began > 900:
            break
        for path, credit in film(f"flies{n}-", [t for t in titles(search, 3) if t not in had]):
            had.add(credit.split(" (")[0])
            if (one := _flies(path, credit, what)) is not None:
                found.append(one)
    for name, (much, path, credit, start, what) in zip(("ball", "ball1", "ball2"), sorted(found, key=lambda one: -one[0])):
        if much < 20:
            break
        cut(path, name, start, 20)
        CREDITS.append(credit)
        FLYING[name] = what
        print("SHOWN", name, what, much, credit, flush=True)


def _flies(path, credit, what):
    try:
        seen, long = flights(path)
    except Exception:
        traceback.print_exc()
        return None
    # The twenty seconds with the most flight in them.
    start = max(range(0, max(1, int(long) - 8), 2), key=lambda a: sum(a <= t < a + 20 for t in seen))
    much = sum(start <= t < start + 20 for t in seen)
    print("FLIES", path.name, credit, "for", much, "pictures from", start, "of", round(long), flush=True)
    return much, path, credit, start, what


def commons(search, most=1, order="relevance", kind="bitmap", least=1000):
    got = json.loads(fetch("https://commons.wikimedia.org/w/api.php", {
        "action": "query", "format": "json", "formatversion": 2, "generator": "search", "gsrnamespace": 6, "gsrsearch": f"filetype:{kind} {search}", "gsrlimit": 12 if order == "relevance" else 6,
        "gsrsort": order, "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1280, "iiextmetadatafilter": "LicenseShortName|Artist"}) or b"{}")
    if not got.get("query"):
        print("COMMONS has nothing for", search, str(got)[:200], flush=True)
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
#: program, which left out photos with words in them, and two that show somebody's face were left out by hand.
PHOTOS = json.loads((HERE / "photos.json").read_text(encoding="utf-8"))
THINGS = ("puffin", "lion", "car", "cyclist", "plane", "helicopter", "dog")
ALONE = ("moon", "hazy", "car", "second", "beetle", "edited", "made", "fjord", "airliner", "road", "corner", "british")           # on a page of their own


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


def chosen(name, fits, *searches, most=7, long=150):
    """The first photo on Commons that shows what is wanted, by her own reading of it: ``fits(picture)`` gives a note of it, or nothing."""
    import cv2
    import numpy
    began = time.time()
    for search in searches:
        for url, title, credit, _ in commons(search, most):
            if time.time() - began > long:
                return None
            body = fetch(url)
            picture = cv2.imdecode(numpy.frombuffer(body, numpy.uint8), cv2.IMREAD_COLOR) if len(body) > 40_000 else None
            if picture is None:
                continue
            try:
                note = fits(picture)
            except Exception as error:
                print("CHOSEN", name, title, type(error).__name__, error, flush=True)
                continue
            print("CHOSEN", name, title, note, flush=True)
            if note:
                (SITE / f"{name}.jpg").write_bytes(body)
                CREDITS.append(f"{title} ({credit})")
                return note
    return None


def outside():
    """An airliner whose number can be read, a sign over a motorway, a street with its name on it, and a car from Britain."""
    from aurelia.mind import signs
    from aurelia.mind.abilities import Abilities
    from aurelia.mind.lookup import COMPANY, PRIVATE, TAIL, Lookup
    from aurelia.mind.nets import Nets
    nets, look, spare = Nets(Abilities(), 4), Lookup(), []

    def airliner(picture):
        for one in nets.writing(picture, 0.7, 1600):
            if tail := TAIL.fullmatch(one.text.upper().strip()):
                found = look.aircraft(tail.group())
                if found.facts.get("Owner") not in (None, PRIVATE, COMPANY):
                    spare.append(tail.group())
                    return {"tail": tail.group(), "facts": found.facts} if "feet" in found.facts["Now"] or len(spare) > 2 else None
        return None

    def says(kind, *needs):
        def fits(picture):
            read = [(o, signs.read(o.text, on_road_sign=kind == signs.ROAD)) for o in nets.writing(picture, 0.88)]
            read = [(o, s) for o, s in read if s and s.kind == kind and o.size[1] > 26]
            return [s.text for _, s in read] if read and {k for _, s in read for k in s.rows} >= set(needs) else None
        return fits

    def british(picture):
        return next((o.text for o in nets.writing(picture, 0.88) if o.size[1] > 20 and "First registered" in signs.plate(o.text).rows), None)

    if titled("airliner", "United Airlines Boeing 777-200ER (N78008) landing at Milan Malpensa Airport"):
        TOLD["airliner"] = {"tail": "N78008", "facts": look.aircraft("N78008").facts}
    for name, title in (("corner", "Interesting old street name sign for Knoll Drive - geograph.org.uk - 3670009"),
                        ("british", "Vauxhall Corsa 23082019 152956 Front")):
        if titled(name, title):
            TOLD[name] = title
    TOLD["airliner"] = TOLD.get("airliner") or chosen("airliner", airliner, "Boeing 787 British Airways landing Heathrow", "Airbus A350 landing registration", "Boeing 777 United landing", "Airbus A320 easyJet landing")
    if body := photo("dae81f70ddcef155"):
        (SITE / "road.jpg").write_bytes(body)
        CREDITS.append("Southbound I-215 at 3900 South (Garrett, CC BY 2.0)")
        TOLD["road"] = "I-215"
    TOLD["road"] = TOLD.get("road") or chosen("road", says(signs.ROAD, "Leads to"), "motorway direction sign exit", "Autobahn Ausfahrt sign", "interstate guide sign exit", "highway sign distance km")
    TOLD["corner"] = TOLD.get("corner") or chosen("corner", says(signs.STREET), "street name sign London", "street sign Paris rue plaque", "street sign New York avenue")
    TOLD["british"] = TOLD.get("british") or chosen("british", british, "car United Kingdom registration plate front 2015", "Mini hatch UK front", "Vauxhall Corsa front")
    print("OUTSIDE", TOLD, flush=True)


TOLD = {}


def edited(body):
    """One spot too many: a piece of the ladybird, put in a second time."""
    import cv2
    import numpy
    picture = cv2.imdecode(numpy.frombuffer(body, numpy.uint8), cv2.IMREAD_COLOR)
    (x, y, w, h), (a, b) = (335, 235, 85, 110), (292, 365)
    edge = numpy.zeros((h, w), numpy.float32)
    cv2.ellipse(edge, (w // 2, h // 2), (int(w * 0.44), int(h * 0.44)), 0, 0, 360, 1, -1)
    edge = cv2.GaussianBlur(edge, (0, 0), 4)[..., None]
    picture[b:b + h, a:a + w] = (picture[b:b + h, a:a + w] * (1 - edge) + picture[y:y + h, x:x + w] * edge).astype(numpy.uint8)
    return cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, 94])[1].tobytes()


def from_commons(name, *searches):
    """The first photo that a search on Wikimedia Commons gives."""
    for turn, search in enumerate([*searches, *searches, *searches]):
        time.sleep(0 if turn < len(searches) else 12)               # five parts of the film ask at once, and it wants quiet between
        for url, title, credit, _ in commons(search):
            body = fetch(url)
            if len(body) > 40_000:
                (SITE / f"{name}.jpg").write_bytes(body)
                CREDITS.append(f"{title} ({credit})")
                return print("COMMONS", name, title, flush=True)


def pictures():
    key = {}
    wanted = set(sys.argv[2:]) or set(PARTS)
    # Only what this part of the film shows: Commons answers those who ask for much more and more slowly.
    if wanted & {"b", "album"} and not titled("puffin", "Puffin (Fratercula arctica)"):
        from_commons("puffin", "Atlantic puffin Fratercula arctica", "puffin")
    if wanted & {"d", "place"} and not titled("fjord", "Geirangerfjord from Ørnesvingen, 2013 June"):
        from_commons("fjord", "Norway road fjord village", "Geirangerfjord Norway")
    for name in THINGS[1:]:
        body, credit = plane() if name == "plane" else (photo(PHOTOS["album"][name][0]), PHOTOS["album"][name][1])
        if body:
            (SITE / f"{name}.jpg").write_bytes(body)
            CREDITS.append(credit)
    for name in ALONE:
        space = Path(os.environ["TEMP"], "moon.jpg")
        if name == "moon" and space.is_file():
            (SITE / "moon.jpg").write_bytes(space.read_bytes())
            continue
        body = photo(PHOTOS["album"]["beetle" if name == "edited" else name][0]) if name in (*PHOTOS["album"], "edited") and not (SITE / f"{name}.jpg").is_file() else b""
        if body:
            (SITE / f"{name}.jpg").write_bytes(hazy(body) if name == "hazy" else edited(body) if name == "edited" else body)
            CREDITS.append(PHOTOS["album"][name][1] if name != "edited" else "The ladybird with one spot too many was edited for this film")
    for number, (photo_id, label, credit) in enumerate(PHOTOS["blind"], 1):
        (SITE / f"{number}.jpg").write_bytes(photo(photo_id))
        key[number] = label
        CREDITS.append(credit)
    print("CREDITS", json.dumps(CREDITS, ensure_ascii=False))
    print("KEY", json.dumps(key, ensure_ascii=False))
    return key


DARK = "margin:0;background:#0e1116;color:#e8eaed;font-family:'Segoe UI',sans-serif"
MAIL = """<!doctype html><html><head><meta charset=utf-8><title>Inbox - Demo Mail</title></head><body style="margin:0;background:#f6f8fc;color:#202124;font:17px 'Segoe UI'">
<div style="display:flex"><div style="width:300px;padding:28px"><b style="font-size:24px">Demo Mail</b><p style="background:#d3e3fd;border-radius:20px;padding:10px 18px">Inbox</p><p style="padding:0 18px">Sent</p><p style="padding:0 18px">Drafts</p></div>
<div style="background:#fff;margin:18px;padding:34px 44px;border-radius:18px;width:1000px;line-height:1.7"><h1 id=subject style="font-weight:500;font-size:28px">Our road trip in Norway</h1>
<p style="color:#5f6368"><b id=sender style="color:#202124">Priya</b> to me</p>
<p>Our flight lands in <span id=bergen>Bergen</span>, Norway on <span id=when>5 March 2027</span> at 14:20.</p>
<p>The cabin is in <span id=tromso>Tromsø</span>, from 6 to 11 March.</p>
<p>Everybody hopes to see a <span id=puffin>puffin</span>. Bring the long lens.</p>
<p>On the way home we could stop in <span id=copenhagen>Copenhagen</span> for a night.</p><p>Priya</p></div></div>SPOTS</body></html>"""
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
        (SITE / f"{name}.html").write_text(f'<!doctype html><html><head><meta charset=utf-8><title>Photo</title></head><body style="{DARK};background:#000;overflow:hidden"><img id=p src="{name}.jpg" style="position:absolute;left:40px;top:20px;max-height:calc(100vh - 70px);max-width:1120px">{SPOTS}</body></html>', encoding="utf-8")
    for name in ("street", "ball", "ball1", "ball2", "old"):
        (SITE / f"{name}.html").write_text(f"""<!doctype html><html><head><meta charset=utf-8><title>Video</title></head><body style="{DARK};background:#000;overflow:hidden"><video src="{name}.mp4" autoplay muted loop style="width:100vw;height:100vh;object-fit:cover"></video></body></html>""", encoding="utf-8")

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


def note(kind, **what):
    LOG.write(json.dumps({"t": time.time(), "kind": kind, **what}) + "\n")


def _reach(x0, y0, x, y, s, bend):
    """One movement of the arm: quick in the middle, on a slight curve, and never quite steady."""
    began, dx, dy = time.time(), x - x0, y - y0
    a, b = random.uniform(0, 6), random.uniform(0, 6)
    tremble = min(1.4, math.hypot(dx, dy) / 160)
    peak = random.uniform(0.9, 1.15)        # some reach their highest speed early
    while True:
        f = min(1.0, (time.time() - began) / s)
        g = f ** peak
        e = g * g * g * (g * (6 * g - 15) + 10)
        k = math.sin(math.pi * e)
        t = time.time() - began
        user.SetCursorPos(round(x0 + dx * e - dy * bend * k + tremble * k * math.sin(a + 23 * t)), round(y0 + dy * e + dx * bend * k + tremble * k * math.sin(b + 19 * t)))
        if f >= 1:
            return
        time.sleep(1 / 90)


def move(x, y, s=None, bend=None):
    """As a hand moves a mouse: a fast reach that ends a little off, a short stop, and a small correction."""
    x0, y0 = at()
    far = math.hypot(x - x0, y - y0)
    if far < 2:
        return
    note("hand", on=True)
    bend = random.choice((-1, 1)) * random.uniform(0.02, 0.09) if bend is None else bend
    s = s or min(1.45, 0.22 + 0.17 * math.log2(far / 16 + 1)) * random.uniform(0.9, 1.15)
    if far > 170:
        over, side = random.uniform(-0.05, 0.035), random.uniform(-0.02, 0.02)
        off = min(1.0, 420 / far)
        x1, y1 = x + (over * (x - x0) - side * (y - y0)) * off, y + (over * (y - y0) + side * (x - x0)) * off
        _reach(x0, y0, x1, y1, s, bend)
        time.sleep(random.uniform(0.04, 0.1))
        _reach(*at(), x, y, random.uniform(0.18, 0.3), 0.0)
    else:
        _reach(x0, y0, x, y, max(0.25, s), bend / 2)
    user.SetCursorPos(round(x), round(y))
    note("hand", on=False)


def stroll(*spots, pause=(0.45, 0.9)):
    """Over one thing after the other, a moment on each, so that the reticle snaps to every one of them."""
    note("hand", on=True)
    for spot in spots:
        if spot:
            move(*spot[:2])
            note("hand", on=True)
            time.sleep(random.uniform(*pause))
    note("hand", on=False)


def on_and_off(*things, empty=((640, 330), (1010, 300), (690, 420))):
    """On to a thing, so that the reticle snaps to it, and off it again, so that it lets go."""
    note("hand", on=True)
    for number, spot in enumerate(things):
        move(*spot[:2])
        note("hand", on=True)
        time.sleep(random.uniform(0.9, 1.3))
        move(*empty[number % len(empty)])
        note("hand", on=True)
        time.sleep(random.uniform(0.45, 0.7))
    note("hand", on=False)


def chase(wanted, long=3.2):
    """Goes along with something that moves in a video, as a hand would, and then off it into the sky."""
    begins = time.time()
    while time.time() - begins < 8:
        near = [t for t in where().get("things") or [] if re.search(wanted, t[0], re.I) and t[3] > 60]
        if near:
            break
        time.sleep(0.2)
    else:
        return mark("nothing to chase", wanted=wanted)
    it = max(near, key=lambda t: t[3])
    mark("chase", it=it)
    move(it[1], it[2], 0.7)
    note("hand", on=True)
    ends = time.time() + long
    while time.time() < ends:
        now = [t for t in where().get("things") or [] if re.search(wanted, t[0], re.I) and math.hypot(t[1] - it[1], t[2] - it[2]) < 1.4 * max(80, t[3])]
        if now:
            it = min(now, key=lambda t: math.hypot(t[1] - it[1], t[2] - it[2]))
            x, y = at()
            if math.hypot(it[1] - x, it[2] - y) > 14:
                _reach(x, y, it[1], it[2], 0.28, 0.0)
        time.sleep(0.12)
    move(760, 210)
    note("hand", on=True)
    time.sleep(0.9)
    note("hand", on=False)


def click():
    user.mouse_event(2, 0, 0, 0, 0)
    time.sleep(0.07)
    user.mouse_event(4, 0, 0, 0, 0)
    note("click")


def drag(x, y, s=1.2):
    user.mouse_event(2, 0, 0, 0, 0)
    time.sleep(0.12)
    move(x, y, s)
    time.sleep(0.12)
    user.mouse_event(4, 0, 0, 0, 0)


def wheel(n, gap=0.12):
    note("hand", on=True)
    for _ in range(abs(n)):
        user.mouse_event(0x800, 0, 0, ctypes.c_ulong((120 if n > 0 else -120) & 0xFFFFFFFF), 0)
        time.sleep(gap * random.uniform(0.7, 1.4))
    note("hand", on=False)


def write(text, gap=0.055):
    """On the keyboard, a letter at a time."""
    note("hand", on=True)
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
    note("hand", on=False)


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


def front(cls="Chrome_WidgetWin_1", most=45):
    """Sees to it that the browser is there to be seen: Windows starts some programs behind the others."""
    ends, turns = time.time() + most, 0
    while time.time() < ends:
        found, name = [], ctypes.create_unicode_buffer(80)

        @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        def each(handle, _):
            user.GetClassNameW(handle, name, 80)
            if name.value == cls and user.IsWindowVisible(handle) and user.GetWindowTextLengthW(handle):
                found.append(handle)
            return True
        user.EnumWindows(each, 0)
        if found:
            if user.GetForegroundWindow() in found and not user.IsIconic(user.GetForegroundWindow()):
                return True
            user.keybd_event(0x87, 0, 0, 0)         # a key that means nothing: only who had the last one may come to the front
            user.keybd_event(0x87, 0, 2, 0)
            turns += 1
            if turns % 4 == 0:                      # Windows only lets it blink on the taskbar: away and back is always allowed
                user.ShowWindow(found[0], 6)
                time.sleep(0.3)
            user.ShowWindow(found[0], 3)
            user.SetForegroundWindow(found[0])
        time.sleep(0.4)
    mark("not in front", cls=cls)
    return False


def browse(address, wait=5.0):
    subprocess.Popen([CHROME, f"--user-data-dir={OUT / 'chrome'}", "--no-first-run", "--no-default-browser-check", "--start-maximized", "--disable-search-engine-choice-screen", "--lang=en-US", "--test-type",
                      "--enable-unsafe-swiftshader", "--hide-crash-restore-bubble", "--disable-features=Translate", address], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(min(wait, 2.0))
    front()
    time.sleep(max(0.0, wait - 2.0))


def shut():
    keys("ctrl", "shift", "w")
    say("clear", wait=False)                # hers, too: the next scene begins with nothing over it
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
    say("Hi, I'm Aurelia! Point at anything, and I'll tell you what it is.", wait=False)
    stroll((47, 55), (47, 146), (47, 237), (47, 328), (47, 420), (47, 237))
    rest("chrome", 47, 237, 9, then=1.5)
    say("Watch the reticle. It snaps on, and it lets go.", wait=False)
    on_and_off((1344, 252), (1240, 640), (930, 720), (47, 146), (47, 420), empty=((640, 330), (1010, 300), (560, 560)))
    rest("moon", 1344, 252, 14, then=5.0)
    rest("gate", 1240, 640, 18, then=3.0)
    rest("words", 800, 862, 9, then=3.0)
    stroll(*[(x, 1055) for x in range(735, 1190, 48)], pause=(0.25, 0.5))
    rest("clock", 1840, 1052, 6, then=0.8)


def start_menu():
    keys("win")
    time.sleep(2.2)
    stroll(*[(x, y) for y in (470, 560) for x in (735, 830, 925, 1020, 1115)], pause=(0.25, 0.5))
    for name in ("Microsoft Edge", "Terminal"):
        spot = seek((680, 400, 1300, 640), name)
        mark("in the start menu", name=name, at=spot)
        if spot:
            rest(name, spot[0], spot[1] - 8, 12, then=2.5)
    move(900, 600)
    keys("esc")
    time.sleep(0.8)


def mail():
    browse(f"http://127.0.0.1:{PORT}/mail.html", 6)
    ends = time.time() + 25                 # a browser that starts for the first time takes its time
    while time.time() < ends and "puffin" not in AT:
        time.sleep(0.3)
    time.sleep(1)
    say("A mail from Priya. Let's read it together.", wait=False)
    stroll(*[AT.get(name) for name in ("sender", "subject", "when")])
    for name in ("bergen", "tromso", "puffin"):
        if name in AT:
            rest(name, *AT[name][:2], 11, then=3.0)
            hush(14)


def notes():
    """Two notes on the desktop that do not agree. She reads both, and says so."""
    for name, words in (("Norway", "Two notes about the same trip."), ("Trip budget", "")):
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
        lines = [(x, y) for y in range(140, 900, 24) for x in (300, 500, 760) for t in around(x, y)[:1] if t.kind in ("word", "line") and t.label.strip()]
        text = next(((x, y) for x, y in lines for t in around(x, y) if re.search("budget for|cabin in", t.label, re.I)), (420, 330))
        stroll(*lines[:6:2])
        rest("note " + name, *text, 9, then=4.0)
        hush(16)
        shot("note-" + name.split()[0])


def trip():
    """What she read in the mail and in the notes is enough to plan with."""
    tell("my home is Boston", 2)
    tell("plan the Norway trip", 6, 40)
    shot("trip")
    for name, spot in list(where().items()):
        if "#" not in name and "trip" in name and isinstance(spot, list) and len(spot) > 3:
            move(spot[0] + spot[2] / 2, spot[1] + min(120, spot[3] / 2))
            time.sleep(1.8)
    tell("which budget is right", 3)
    tell("what is my schedule", 4)
    tell("brief me", 4, 45)
    shot("brief")
    keys("ctrl", "alt", "b")
    time.sleep(4)
    keys("ctrl", "alt", "b")


def one_photo(name, wait=4.0):
    AT.clear()
    move(1560, 980)                         # off the last one, so that she lets go of it
    if not (SITE / f"{name}.jpg").is_file():
        return mark("no picture", name=name)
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
    say("The Moon! Watch what happens when I keep looking.", wait=False)
    rest("moon photo", p[0] - 0.02 * p[2], p[1] - 0.06 * p[3], 26, then=10.0)
    shot("moon")
    found = where().get("details") or {}
    for name in sorted(found, key=lambda n: n not in ("Mare Crisium", "Tycho", "Copernicus", "Mare Tranquillitatis"))[:3]:
        spot = found[name]
        mark("place", name=name, at=spot, side=round(side, 2))
        if spot:
            rest(name, *spot, 12, then=4.5)
    shot("moon2")
    tell("where else does this picture appear", 6, 40)
    shot("elsewhere")
    tell("who says so", 5)
    shot("sources")


def haze():
    p = one_photo("hazy")
    if not p:
        return
    say("Somebody made this photo hazy on purpose. Let's see what I can still read.", wait=False)
    rest("hazy", p[0] - 0.24 * p[2], p[1] - 0.06 * p[3], 30, then=14.0)
    shot("hazy")
    hush(25, 5)


def album():
    AT.clear()
    browse(f"http://127.0.0.1:{PORT}/album.html", 4)
    ends = time.time() + 15
    while time.time() < ends and "car" not in AT:
        time.sleep(0.3)
    say("Pictures next! No captions, and no names in the files.", wait=False)
    for name in [n for n in THINGS if (SITE / f"{n}.jpg").is_file()]:
        for _ in range(30):                 # until the picture is well in view
            if name in AT and 430 < AT[name][1] < 720:
                break
            wheel(-1 if name not in AT or AT[name][1] >= 720 else 1, 0.05)
            time.sleep(0.45)
        if name in AT and name in ("puffin", "helicopter", "dog"):
            stroll(*[(AT[name][0] + a * AT[name][2], AT[name][1] + b * AT[name][3]) for a, b in ((-0.3, -0.25), (0.28, 0.2))], pause=(0.2, 0.4))
        if name in AT:
            deep = name in ("lion", "cyclist", "plane", "car")
            rest(name, AT[name][0], AT[name][1] + (0.1 * AT[name][3] if name != "cyclist" else 0), 15, then=12.0 if deep else 3.5)
            hush(22 if deep else 10)
            if deep:
                shot(name)
            # And what exactly is under the pointer: the helmet of the cyclist, the wheel of the car.
            for part, across, down in {"cyclist": [("helmet", 0.17, -0.39), ("handlebar", -0.02, 0.34)], "lion": [("mane", 0.02, -0.12)], "car": [("wheel", 0.05, 0.22), ("headlight", -0.11, 0.06)]}.get(name, []):
                rest(f"{name}: {part}", AT[name][0] + across * AT[name][2], AT[name][1] + down * AT[name][3], 12, then=4.5)
                shot(f"{name}-{part}")


def search():
    """Google asks computers in a data centre to prove that they are people, so this is another search engine."""
    for words in ("Porsche 911 car", "Border Collie dog", "monarch butterfly insect"):
        browse(f"https://www.bing.com/images/search?q={urllib.parse.quote_plus(words)}&setlang=en&cc=us", 5)
        shot("search-" + words.split()[0])
        wheel(-3)
        time.sleep(1.2)
        stroll(*[(x, random.randint(380, 760)) for x in (330, 700, 1080, 1480)])
        for n in range(2):
            spot = seek(((260, 420, 900, 900), (1000, 380, 1700, 900))[n], kind="image", least=16000, step=(110, 90))
            mark("found", words=words, at=spot)
            if spot:
                rest(f"{words} {n + 1}", *spot[:2], 11, then=2.5)


def news():
    browse("https://www.bbc.com/news/science_and_environment", 7)
    shot("news")
    stroll((480, 420), (900, 470), (1350, 430))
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
    browse("https://earth.google.com/web/@60.3930,5.3242,40a,38000d,35y,0h,0t,0r", 4)
    move(960, 1052)                         # out of the way until it has loaded
    time.sleep(20)
    for _ in range(3):                      # what Google wants to tell first
        keys("esc")
        time.sleep(1.2)
    for spot in ((1174, 330), (43, 234)):
        move(*spot)
        click()
        time.sleep(1.2)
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
    say("A game! I'll read the board, and find you the best move.", wait=False)
    move(960, 760)
    click()                                 # the keys belong to the board from here on
    time.sleep(3)
    rest("game", 960, 640, 14, then=2.0)
    shot("board")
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


def playing(name, words, wait=3):
    """A video over the whole screen."""
    if not (SITE / f"{name}.mp4").is_file():
        mark("no video", name=name)
        return False
    browse(f"http://127.0.0.1:{PORT}/{name}.html", wait)
    for _ in range(3):
        keys("f11")
        box, ends = wintypes.RECT(), time.time() + 6
        while time.time() < ends:
            time.sleep(0.3)
            user.GetWindowRect(user.GetForegroundWindow(), ctypes.byref(box))
            if box.top == 0 and box.bottom == user.GetSystemMetrics(1):
                break
        if box.top == 0 and box.bottom == user.GetSystemMetrics(1):
            time.sleep(1.2)
            break
        front()                                 # it was busy, or something lay over it
        time.sleep(1.5)
    say(words, wait=False)
    return True


def followed(most=30):
    """Waits until she goes along with what plays."""
    ends = time.time() + most
    while time.time() < ends and not where().get("following"):
        time.sleep(0.3)


def street():
    """Everything on the road at once, then the one that was asked for."""
    if not playing("street", "A video! I'll follow everything that moves."):
        return
    rest("street", 960, 600, 12, then=9.0)
    shot("street")
    chase("car|sedan|suv|truck")
    chase("black|white|grey")
    tell("unlock", 3)
    tell("lock onto the black car", 7)
    tell("unlock", 3)
    tell("lock onto the white car", 9)
    shot("white")
    tell("find one for sale", 8, 30)
    stroll((420, 420), (520, 640))
    shot("sale")
    time.sleep(1.5)
    subprocess.run(["taskkill", "/IM", "msedge.exe"], capture_output=True)      # that page has been seen: back to the road
    time.sleep(2)
    front()
    move(960, 600)
    time.sleep(3)
    tell("how many cars went by", 4)
    tell("where was this taken", 5, 30)
    shot("street-where")
    tell("is this video real", 5, 30)
    shot("street-real")
    keys("f11")
    shut()


def ball(name="ball", words="Now something small and fast."):
    if not playing(name, words):
        return
    what = FLYING.get(name, "ball")
    rest(name, 420, 860, 20, then=1.0)
    followed()
    mark("following", what=what, number=where().get("following"))
    tell(f"lock onto the {what}", 16)
    shot(name)
    time.sleep(4)
    shot(f"{name}-later")
    keys("f11")
    shut()


def ball1():
    ball("ball1", "Another one. I stay on it.")


def ball2():
    ball("ball2", "And this one, too.")


def old():
    """San Francisco in 1906: people, horses, trams and the first cars."""
    if not playing("old", "And this street was filmed in 1906."):
        return
    rest("old", 960, 640, 12, then=5.0)
    followed()
    time.sleep(3)
    shot("old")
    tell("lock onto a horse", 30)
    shot("horse")
    keys("f11")
    shut()


def ignore():
    """Nothing of her is left on the screen, until she is called back."""
    if not playing("street", "Watching a film, or doing homework? Press Control, Alt and I, and I'm gone!"):
        return
    hush(12, 5)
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
    keys("f11")
    shut()


def abilities():
    """One was left out on purpose: she knows of it, and gets it when asked."""
    tell("what can you add", 6)
    shot("abilities")
    tell("get clearing pictures", 8, 30)
    shot("abilities2")
    tell("how is the computer", 4)


def compare():
    """Two cars, and a guess of hers that is put right."""
    p = one_photo("car")
    if not p:
        return
    say("Two cars, side by side. First this one.", wait=False)
    rest("first car", p[0] - 0.02 * p[2], p[1] - 0.06 * p[3], 14, then=7.0)
    hush(18)
    p = one_photo("second", 2.5)
    if not p:
        return
    rest("second car", p[0] - 0.02 * p[2], p[1] + 0.14 * p[3], 14, then=5.0)
    hush(18)
    tell("no, that is a BMW M6", 5)
    shot("wrong")
    tell("compare this with the last one", 8, 30)
    shot("compare")
    shut()


def real():
    """One photo as it was taken, and the same with something put in."""
    p = one_photo("beetle")
    if not p:
        return
    say("Here is a ladybird, as it was photographed.", wait=False)
    rest("ladybird", p[0], p[1], 12, then=3.0)
    hush(14)
    p = one_photo("edited", 2.5)
    say("And here is the same photo, after somebody changed it. Do you see where?", wait=False)
    rest("edited", p[0], p[1], 12, then=2.0)
    hush(14)
    shot("edited")
    tell("compare this with the last one", 7, 30)
    shot("differs")
    shut()


def place():
    p = one_photo("fjord")
    if not p:
        return
    say("Where in the world is this? I'll go by what I see.", wait=False)
    stroll(*[(p[0] + a * p[2], p[1] + b * p[3]) for a, b in ((-0.3, 0.2), (0.25, -0.2))])
    rest("fjord", p[0], p[1], 12, then=2.0)
    tell("where was this taken", 8, 30)
    shot("where")
    shut()


def skies():
    """From the number on a photo to where that very aircraft is now, then all that flies over a town, and one flight as it goes."""
    from aurelia.mind.lookup import Lookup
    from aurelia.mind.skies import AIRLINE
    p = one_photo("airliner")
    if p:
        say("A plane! Let's see whose it is, and where it is right now.", wait=False)
        rest("airliner", p[0], p[1], 60, then=40.0)
        shot("airliner")
        tell(f"where is {TOLD['airliner']['tail']}", 9, 40)
        shot("airliner-now")
        shut()
    tell("what is flying over London", 10, 40)
    shot("overhead")
    look, call = Lookup(), ""
    for one in look.skies.near(51.47, -0.45):
        if AIRLINE.fullmatch(one.call) and not one.ground and (one.feet or 0) > 4000:
            found = look.flight(one.call)
            if "From" in found.facts and "Now" in found.facts:
                call = one.call
                break
    shut()
    mark("flight", call=call)
    if call:
        tell(f"track flight {call}", 30, 40)            # long enough to see it move on twice
        shot("flight")
        shut()


def signposts():
    """What stands on signs and plates: where a road leads, a street on the map, where a car comes from. Never whose it is."""
    for name, words, spot, (dx, dy) in (("road", "Road signs. I read where they lead.", 26, (-0.013, 0.02)), ("corner", "And this corner has a name.", 24, (0, -0.16)),
                                       ("british", "A number plate tells a country, and sometimes a year. Whose car it is stays private.", 24, (0, 0))):
        p = one_photo(name)
        if not p:
            continue
        say(words, wait=False)
        rest(name, p[0] + dx * p[2], p[1] + dy * p[3], spot, then=18.0)
        for label, at_ in list((where().get("details") or {}).items())[:12]:
            if at_ and re.search(r"sign|plate", label, re.I):
                rest(f"{name}: {label}", *at_, 9, then=3.5)
                break
        shot(name)
        shut()


def blind():
    browse(f"http://127.0.0.1:{PORT}/test.html", 3)
    keys("f11")
    time.sleep(1.5)
    tell("eyes only", 3)
    say("Now a blind test. Eight random photos. I answer first, then you see what the answer key says.")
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
    say("Everything you saw is in my record, so a second program can check my work. That was me! Shall we begin?")
    time.sleep(1.5)


def shot(name):
    import mss
    from PIL import Image
    with mss.mss() as eye:
        raw = eye.grab(eye.monitors[1])
    Image.frombytes("RGB", raw.size, raw.rgb).resize((960, 540)).save(OUT / f"shot-{name}.jpg", quality=70)


PARTS = {"a": [desktop, start_menu, mail, notes, trip, earth], "b": [moon, album, haze, search], "c": [street, game, ignore], "d": [news, compare, real, place, blind, abilities, scan], "e": [skies, signposts], "f": [ball, ball1, ball2, old]}
SCENES = [scene for part in PARTS.values() for scene in part]


def send(path, name):
    text = base64.b64encode(Path(path).read_bytes()).decode()
    print(f"SEND {name} {len(text)}")
    print("\n".join(f"PIC {name} {text[i:i + 16000]}" for i in range(0, len(text), 16000)), flush=True)


SENDING = threading.Event()


def load():
    """Who uses the processor, every five seconds: told in the log."""
    import psutil
    before, at_ = {}, 0.0
    while not SENDING.is_set():                 # a line of it within a file that is sent would spoil the file
        now, used = time.time(), {}
        for one in psutil.process_iter(["pid", "name", "cpu_times"]):
            if one.info["cpu_times"] and one.info["pid"]:
                used[one.info["pid"], one.info["name"]] = sum(one.info["cpu_times"][:2])
        if before:
            most = sorted(((used[k] - before[k]) / max(0.1, now - at_), k[1], k[0]) for k in used if k in before)[::-1][:6]
            print(f"BUSY {now - BEGAN:6.1f}", *(f"{name}:{pid} {100 * share:.0f}%" for share, name, pid in most), flush=True)
        before, at_ = used, now
        SENDING.wait(5)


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
    get.wait(400)
    os.environ.update(env)
    if {"e", "skies", "signposts"} & set(sys.argv[2:]) or not sys.argv[2:]:
        outside()
    if not sys.argv[2:] or {"c", "f", "street", "ball", "ball1", "ball2", "old"} & set(sys.argv[2:]):
        videos()
    print("ALL", json.dumps(CREDITS, ensure_ascii=False), sorted(f.name for f in SITE.iterdir()))
    pages(key)
    stage.ready()
    time.sleep(2)
    errors = open(OUT / "app.log", "w", encoding="utf-8")
    move(960, 640, 0.2)
    print("DIGITIZER", user.GetSystemMetrics(94), "MOUSE", user.GetSystemMetrics(19), flush=True)
    told = open(OUT / "ffmpeg.log", "w")
    camera = subprocess.Popen([ffmpeg, "-y", "-f", "gdigrab", "-framerate", "30", "-draw_mouse", "1", "-i", "desktop", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", "-pix_fmt", "yuv420p", str(OUT / "take.mkv")],
                              creationflags=subprocess.HIGH_PRIORITY_CLASS,         # what is filmed may wait, the camera may not
                              stdin=subprocess.PIPE, stdout=told, stderr=told)
    def tidy():                             # Windows wants to talk about its paging file
        while camera.poll() is None:
            subprocess.run(["taskkill", "/F", "/IM", "SystemPropertiesPerformance.exe"], capture_output=True)
            time.sleep(4)
    threading.Thread(target=tidy, daemon=True).start()
    threading.Thread(target=load, daemon=True).start()
    time.sleep(3)                           # how she wakes is part of it
    mark("scene", name="wakes")
    app = subprocess.Popen([sys.executable, str(HERE / "app.py"), "--profile", "balanced", "--brain", "none", "--listen", "off", "--no-updates", "--voice", "natural", "--touch", "off", "--verbose"], env=env, stdout=errors, stderr=errors)
    ends = time.time() + 90
    while time.time() < ends and not (OUT / "where.json").is_file():
        time.sleep(0.5)
    hush(25, 12)
    time.sleep(1.5)
    wanted = [scene.__name__ for name in sys.argv[2:] for scene in PARTS.get(name, [])] or sys.argv[2:]
    for scene in SCENES:
        if wanted and scene.__name__ not in wanted:
            continue
        if time.time() - BEGAN > 2000:
            mark("no time left")
            break
        mark("scene", name=scene.__name__)
        try:
            scene()
        except Exception:
            traceback.print_exc()
        hush(12, 0.5)
        mark("up", name=scene.__name__, windows=sorted({k.split("/")[0] for k in where() if "/" in k and "#" not in k}))
        shut() if scene.__name__ in ("moon", "haze", "search", "news", "earth", "game", "blind") else None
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
    SENDING.set()
    time.sleep(6)
    send(OUT / "credits.json", "credits.json")
    send(OUT / "voice.zip", "voice.zip")
    send(OUT / "take.mp4", "take.mp4")


if __name__ == "__main__":
    main()
