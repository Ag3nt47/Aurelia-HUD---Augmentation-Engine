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
    got = json.loads(fetch("https://commons.wikimedia.org/w/api.php", {"action": "query", "format": "json", "formatversion": 2, "titles": "|".join(f"File:{title}{end}" for end in (".jpg", ".JPG", ".png", ".jpeg", ".tif")),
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


def film(name, titles, most=800):
    """Videos from Wikimedia Commons by their titles, in a size that a browser without a graphics card can play."""
    out = []
    for title in titles:
        time.sleep(3)
        got = json.loads(fetch("https://commons.wikimedia.org/w/api.php", {"action": "query", "format": "json", "formatversion": 2, "titles": f"File:{title}",
                                                                              "prop": "videoinfo", "viprop": "url|size|derivatives|extmetadata", "viextmetadatafilter": "LicenseShortName|Artist"}) or b"{}")
        for page in (got.get("query") or {}).get("pages") or []:
            info = (page.get("videoinfo") or [{}])[0]
            sizes = [d for d in info.get("derivatives") or [] if "webm" in d.get("type", "") and 400 <= (d.get("height") or 0) <= most]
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


def cut(source, name, start, long, shape="scale=1280:-2"):
    """The seconds that are shown, as a file of their own, so that the page can play them round and round."""
    import imageio_ffmpeg
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-ss", str(start), "-t", str(long), "-i", str(source), "-an", "-vf", shape, "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(SITE / f"{name}.mp4")], check=False)


def videos():
    boat = film("boat", ["Boat sailing in Alappuzha canal, Kerala.webm"])
    if boat:
        cut(boat[0][0], "boat", 0, 40)
        CREDITS.append(boat[0][1])
    lake = film("lake", ["Motor boat sailing in Vembanad lake.webm"])
    if lake:
        cut(lake[0][0], "lake", 4, 30)        # while the boat is in the picture
        CREDITS.append(lake[0][1])


FLYING = {}


def balls():
    """A ball that is thrown through a picture: the photo of a ball, moved over the photo of a playground. No free video
    of a throw was steady enough. She is told nothing about it: she sees what is on the screen, as with any video."""
    import cv2
    import imageio_ffmpeg
    import numpy as np
    def photo(number):
        return cv2.imdecode(np.frombuffer(fetch(f"https://s3.amazonaws.com/open-images-dataset/validation/{number}.jpg"), np.uint8), 1)
    ball, ground = photo("e4e41dce40d8337a"), photo("02d5304a3856b43e")
    CREDITS.extend(["IMG_0035, the ball (Kevin Gong, CC BY 2.0), cut out and animated for the film", "IMG_0763, the playground (Brad.K, CC BY 2.0), with the ball put into it"])
    high, wide = ball.shape[:2]
    x, y, x2, y2 = (round(a * b) for a, b in zip((0.3245, 0.2854, 0.7552, 0.9027), (wide, high, wide, high)))
    ball = cv2.convertScaleAbs(cv2.resize(ball[y:y2, x:x2], (256, 256), interpolation=cv2.INTER_AREA), alpha=1.08, beta=8)
    mask = np.zeros((256, 256), np.uint8)
    cv2.circle(mask, (128, 128), 122, 255, -1, cv2.LINE_AA)
    times = max(1280 / ground.shape[1], 720 / ground.shape[0])
    ground = cv2.resize(ground, None, fx=times, fy=times, interpolation=cv2.INTER_CUBIC)
    top = (ground.shape[0] - 720) * 2 // 3
    ground, turned = ground[top:top + 720, :1280], 0.0
    to = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", "1280x720", "-r", "30", "-i", "-", "-an", "-c:v", "libx264",
                           "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(SITE / "ball.mp4")], stdin=subprocess.PIPE)
    for start, end, rise, long in ((-60, 1340, 430, 2.9), (1340, -60, 500, 3.2), (-60, 1340, 360, 2.8), (1340, -60, 470, 3.1)):
        steps = round(long * 30)
        for step in range(steps):
            seen = np.zeros((720, 1280, 3))
            for part in (0, 0.17, 0.34):                # what a shutter leaves of something fast
                u = (step + part) / steps
                at_x, at_y = start + (end - start) * u, 540 - rise * 3.6 * u * (1 - u)
                shade = np.zeros((720, 1280))
                cv2.ellipse(shade, (round(at_x), 620), (38, 10), 0, 0, 360, 0.38, -1, cv2.LINE_AA)
                under_it = ground * (1 - cv2.GaussianBlur(shade, (0, 0), 6))[..., None]
                move_ = cv2.getRotationMatrix2D((128, 128), turned, 46 / 128)
                move_[:, 2] += at_x - 128, at_y - 128
                thick = cv2.warpAffine(mask, move_, (1280, 720), flags=cv2.INTER_AREA)[..., None] / 255
                seen += under_it * (1 - thick) + cv2.warpAffine(ball, move_, (1280, 720), flags=cv2.INTER_AREA) * thick
            turned += 6 if start > end else -6
            to.stdin.write((seen / 3).clip(0, 255).astype(np.uint8).tobytes())
        for _ in range(11):
            to.stdin.write(ground.tobytes())
    to.stdin.close()
    to.wait()
    FLYING["ball"] = "ball"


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
THINGS = ("elephant", "van", "lighthouse", "owl", "camera")
ALONE = ("hazy", "van", "second")           # on a page of their own


def photo(number):
    return fetch(f"https://s3.amazonaws.com/open-images-dataset/{number if '/' in number else 'validation/' + number}.jpg")


def hazy(body):
    """As from far away or a poor camera: made small, then large again."""
    import cv2
    import numpy
    picture = cv2.resize(cv2.imdecode(numpy.frombuffer(body, numpy.uint8), cv2.IMREAD_COLOR), (1024, 765), interpolation=cv2.INTER_AREA)
    small = cv2.resize(picture, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", cv2.resize(small, (1024, 765), interpolation=cv2.INTER_CUBIC), [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()


def plane():
    """One whose number can be read off the picture, and that the register knows."""
    import cv2
    import numpy
    from aurelia.mind.lookup import TAIL, Lookup
    from aurelia.sense.shapes import WordReader
    reader, look, began, first = WordReader(), Lookup(), time.time(), None
    for number, credit in PHOTOS.get("planes", []):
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
    if wanted & {"b", "album", "compare", "haze"}:
        for name, (number, credit) in PHOTOS["album"].items():
            body = photo(number)
            if body:
                (SITE / f"{name}.jpg").write_bytes(hazy(body) if name == "hazy" else body)
                CREDITS.append(credit)
    for number, (photo_id, label, credit) in enumerate(PHOTOS["blind"] if wanted & {"b", "blind"} else [], 1):
        (SITE / f"{number}.jpg").write_bytes(photo(photo_id))
        key[number] = label
        CREDITS.append(credit)
    print("CREDITS", json.dumps(CREDITS, ensure_ascii=False))
    print("KEY", json.dumps(key, ensure_ascii=False))
    return key


DARK = "margin:0;background:#0e1116;color:#e8eaed;font-family:'Segoe UI',sans-serif"
MAIL = """<!doctype html><html><head><meta charset=utf-8><title>Inbox - Demo Mail</title></head><body style="margin:0;background:#f6f8fc;color:#202124;font:17px 'Segoe UI'">
<div style="display:flex"><div style="width:300px;padding:28px"><b style="font-size:24px">Demo Mail</b><p style="background:#d3e3fd;border-radius:20px;padding:10px 18px">Inbox</p><p style="padding:0 18px">Sent</p><p style="padding:0 18px">Drafts</p></div>
<div id=body style="background:#fff;margin:18px;padding:34px 44px;border-radius:18px;width:1000px;line-height:1.7"><h1 id=subject style="font-weight:500;font-size:28px">Machu Picchu in May</h1>
<p style="color:#5f6368"><b id=sender style="color:#202124">Mateo</b> to me</p>
<p>Our flight lands in <span id=lima>Lima</span>, Peru on <span id=when>14 May 2027</span> at 06:40.</p>
<p>The hostel is in <span id=cusco>Cusco</span>, from 15 to 19 May.</p>
<p>Everybody hopes to see a <span id=condor>condor</span>. Bring the long lens.</p>
<p>On the way home we could stop in <span id=bogota>Bogotá</span> for a night.</p><p>Mateo</p></div></div>SPOTS</body></html>"""
PAPER = "margin:0;background:#eceff1;color:#1d2226;font:19px 'Segoe UI',sans-serif"
SHEET = "background:#fff;margin:26px auto;padding:30px 48px;border-radius:10px;width:1560px;line-height:1.9;white-space:nowrap"     # a paragraph is one line: she reads it whole
MADE_UP = '<p style="color:#8a5a00;background:#fff4d6;padding:6px 12px;border-radius:6px;display:inline-block">Made up for this film. Nobody in it is real.</p>'
SHEETS = {
    "report": ("Incident report - Harbour Museum", """<h1>Incident report</h1><p id=r1>Harbour Museum, Friday evening. The silver compass was taken from its case between 22:00 and 22:20.</p>
<p id=r2>The glass was not broken: the case was opened with a key. The ferry terminal is 9 km from the museum.</p>"""),
    "statements": ("Witness statements - Harbour Museum", """<h1>Witness statements</h1><p id=s1>Statement of Mara Lind, curator. I locked the gallery and left the museum at 21:40. I was at the ferry terminal by 22:05 and took the 22:15 ferry.</p>
<p id=s2>Statement of Jonas Reed, guard. I started my round at 21:50. I saw Ivo Brandt in the car park at 21:55. The alarm did not go off.</p>
<p id=s3>Statement of Ivo Brandt, restorer. I left at 21:30 and went home. I was at home all evening.</p>"""),
    "doorlog": ("Door log - Harbour Museum", """<h1>Door log</h1><p id=d1>Door log of the museum, back door. 21:31 badge 0562, Ivo Brandt, out. 21:58 badge 0562, Ivo Brandt, in.</p>
<p id=d2>22:14 badge 0417, Mara Lind, out. 22:26 badge 0562, Ivo Brandt, out.</p>"""),
    "notices": ("Notices - Harbour Gazette", """<h1>Harbour Gazette</h1><h2>Storm in the bay</h2><p id=grave>Three people died and dozens were injured when a footbridge collapsed during the storm on Friday night. Rescue teams are still searching for the missing.</p>
<h2>Good news from the harbour</h2><p id=glad>The rescued seal pup was released today, healthy and strong. Children cheered as it swam away, and the shelter celebrated its hundredth rescue.</p>"""),
}
#: The page tells this script where its things are on the screen, so that the pointer finds them. She is not told.
SPOTS = """<script>setInterval(()=>{if(document.hidden)return;const at={},bx=screenX+(outerWidth-innerWidth)/2,by=screenY+outerHeight-innerHeight;for(const e of document.querySelectorAll('[id]')){const r=e.getBoundingClientRect();if(r.width)at[e.id]=[bx+r.x+r.width/2,by+r.y+r.height/2,r.width,r.height]}
fetch('/spots',{method:'POST',body:JSON.stringify(at)})},400)</script>"""
AT = {}


def pages(key):
    (SITE / "mail.html").write_text(MAIL.replace("SPOTS", SPOTS), encoding="utf-8")
    for name, (title, body) in SHEETS.items():
        (SITE / f"{name}.html").write_text(f'<!doctype html><html><head><meta charset=utf-8><title>{title}</title></head><body style="{PAPER}"><div style="{SHEET}">{MADE_UP}{body}</div>{SPOTS}</body></html>', encoding="utf-8")
    cells = "".join(f'<div style="margin:0 0 240px 90px"><img id="{n}" src="{n}.jpg" style="height:600px;border-radius:10px"></div>' for n in THINGS if (SITE / f"{n}.jpg").is_file())
    (SITE / "album.html").write_text(f'<!doctype html><html><head><meta charset=utf-8><title>Photos</title></head><body style="{DARK};padding:30px 60px">{cells}<div style="height:700px"></div>{SPOTS}</body></html>', encoding="utf-8")
    (SITE / "test.html").write_text(f"""<!doctype html><html><head><meta charset=utf-8><title>Photos</title></head><body style="{DARK};overflow:hidden">
<img id=p style="position:absolute;left:0;top:0;width:100vw;height:100vh;object-fit:contain"><div id=t style="position:absolute;left:0;right:0;bottom:70px;text-align:center;font-size:30px;text-shadow:0 0 9px #000,0 0 5px #000"></div>
<script>const key={json.dumps(key)};let n=1;const p=document.getElementById('p'),t=document.getElementById('t');const go=()=>{{p.src=n+'.jpg';t.textContent=''}};go();
addEventListener('keydown',e=>{{if(e.key=='r')t.textContent='The answer key says: '+key[n];if(e.key=='n'){{n++;go()}}}})</script></body></html>""", encoding="utf-8")
    for name in ALONE:
        (SITE / f"{name}.html").write_text(f'<!doctype html><html><head><meta charset=utf-8><title>Photo</title></head><body style="{DARK};background:#000;overflow:hidden"><img id=p src="{name}.jpg" style="position:absolute;left:40px;top:20px;max-height:calc(100vh - 70px);max-width:1120px">{SPOTS}</body></html>', encoding="utf-8")
    for name in ("boat", "lake"):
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


def did(text, most=45, stay=1.5):
    """An order for her hands, and then until they are done: a step is looked at before it is taken, and that takes its time."""
    before = where().get("hands", 0)
    tell(text, 0.5)
    ends = time.time() + most
    while time.time() < ends and where().get("hands", 0) == before:
        time.sleep(0.2)
    went = where().get("hands", 0) != before and bool(where().get("hand went"))
    mark("done", text=text, went=went)
    time.sleep(stay)
    return went


def tell(text, stay=4.0, most=25):
    """Typed to her, on the bar that Ctrl+Alt+Space opens."""
    mark("told", text=text)
    keys("ctrl", "alt", "space")
    time.sleep(0.9)
    began = time.time()
    while where().get("bar") is False and time.time() - began < 8:      # a person looks whether the bar is there before typing
        time.sleep(0.2)
    if time.time() - began > 0.5:
        mark("the bar was late", after=round(time.time() - began + 0.9, 1))
    write(text)
    time.sleep(0.5)
    keys("enter")
    hush(most, 4)
    time.sleep(stay)


KEYS = {"plus": 0xBB, "space": 0x20, "win": 0x5B, "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "esc": 0x1B, "enter": 0x0D, "f11": 0x7A, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28}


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
    rest("icon", 47, 237, 9, then=1.5)
    say("Watch the reticle. It snaps on, and it lets go.", wait=False)
    on_and_off((1344, 252), (1340, 700), (924, 560), (47, 146), (47, 420), empty=((500, 330), (1040, 250), (560, 560)))
    rest("moon", 1344, 252, 14, then=4.0)
    rest("terraces", 1340, 700, 16, then=3.0)
    rest("peak", 924, 560, 12, then=2.5)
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


def page(name, sign, wait=5, most=25):
    """One of the film's own pages, and where its things are."""
    AT.clear()
    browse(f"http://127.0.0.1:{PORT}/{name}.html", wait)
    ends = time.time() + most                # a browser that starts for the first time takes its time
    while time.time() < ends and sign not in AT:
        time.sleep(0.3)
    time.sleep(0.8)
    return sign in AT


def mail():
    page("mail", "condor", 6)
    say("A mail from Mateo. Let's read it together.", wait=False)
    stroll(*[AT.get(name) for name in ("sender", "subject", "when")])
    for name in ("lima", "cusco", "condor"):
        if name in AT:
            rest(name, *AT[name][:2], 11, then=3.0)
            hush(14)
    if "body" in AT:                        # the whole mail, laid out as a card of hers
        text = (AT["lima"][0] - 96, AT["lima"][1]) if "lima" in AT else AT["body"][:2]     # a word of the first sentence: its paragraph is the box
        rest("mail", *text, 8, then=1.0)
        tell("lay this out", 7, 30)
        shot("laid-out")


def notes():
    """Two notes on the desktop that do not agree. She reads both, and says so."""
    for name, words in (("Trip to Peru", "Two notes about the same trip."), ("Peru costs", "")):
        keys("win", "d")
        time.sleep(1.8)
        spot = seek((20, 20, 700, 980), name + ".txt", step=(44, 34)) or seek((20, 20, 700, 980), name, step=(44, 34))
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
        text = next(((x, y) for x, y in lines for t in around(x, y) if re.search("budget for|hostel in", t.label, re.I)), (420, 330))
        stroll(*lines[:6:2])
        rest("note " + name, *text, 9, then=4.0)
        hush(16)
        shot("note-" + name.replace(" ", "-"))


def trip():
    """What she read in the mail and in the notes is enough to plan with."""
    tell("my home is Denver", 2)
    tell("plan the Peru trip", 6, 40)
    shot("trip")
    for name, spot in list(where().items()):
        if "#" not in name and "trip" in name and isinstance(spot, list) and len(spot) > 3:
            move(spot[0] + spot[2] / 2, spot[1] + min(120, spot[3] / 2))
            time.sleep(1.8)
    tell("which budget is right", 3)
    tell("how far is Lima", 3)
    tell("what time is it in Lima", 3)
    tell("brief me", 4, 45)
    shot("brief")
    keys("ctrl", "alt", "b")
    time.sleep(4)
    keys("ctrl", "alt", "b")


def wander(turns, box=(520, 300, 1500, 880)):
    """Over a map as someone who looks around: a pull this way, a turn of the wheel, a pull that way."""
    for turn in range(turns):
        x, y = random.randint(box[0] + 200, box[2] - 200), random.randint(box[1] + 120, box[3] - 120)
        move(x, y)
        time.sleep(0.4)
        if turn % 3 == 1:
            wheel(random.choice((2, 3, -2)), 0.2)
        else:
            drag(max(box[0], min(box[2], x + random.randint(-360, 360))), max(box[1], min(box[3], y + random.randint(-220, 220))), 1.1)
        time.sleep(1.6)


def maps():
    """Google Maps, looked around in by hand, and then steered by word."""
    browse("https://www.google.com/maps/@-13.5320,-71.9675,13z?hl=en", 4)
    move(960, 1052)
    time.sleep(9)
    keys("esc")
    say("A map! Scroll anywhere. I'll tell you where we are.", wait=False)
    wander(4)
    rest("map", 1000, 600, 14, then=6.0)
    hush(16)
    shot("maps")
    tell("clear the windows", 2)
    move(1100, 640)
    did("search the map for Machu Picchu", 150, 6)
    shot("maps-search")
    move(1100, 640)
    did("zoom out", 40, 2)
    move(1100, 640)
    did("pan left", 40, 2)
    wander(3, (620, 300, 1700, 900))
    rest("map 2", 1150, 600, 14, then=6.0)
    hush(16)
    shot("maps2")


# The videos are taken again whenever what she says about them changed: [film c] in the commit message films them alone, [film bc] with the pictures, [film a] the desktop and the trip.
def earth():
    browse("https://earth.google.com/web/@-13.1631,-72.5450,2400a,3000d,35y,0h,45t,0r", 4)
    move(960, 1052)                         # out of the way until it has loaded
    time.sleep(22)
    if any("explore" in f"{t.label} {t.text}".lower() for t in around(1628, 114)):
        move(1628, 114)                     # "Explore Earth", where it asks
        click()
        time.sleep(18)
    for _ in range(2):                      # what Google wants to tell first
        keys("esc")
        time.sleep(1.2)
    shot("earth")
    say("And the same place from above.", wait=False)
    rest("earth", 900, 560, 16, then=8.0)
    hush(20)
    wander(5, (300, 260, 1600, 900))
    rest("earth 2", 1000, 600, 14, then=6.0)
    hush(16)
    shot("earth2")
    tell("clear the windows", 2)
    move(900, 640)                          # steered by word, as the map was: further out, then along the valley
    did("zoom out a lot", 60, 8)
    rest("earth out", 900, 640, 14, then=5.0)
    hush(16)
    tell("clear the windows", 2)
    move(820, 620)
    did("pan left a lot", 60, 8)
    move(700, 640)
    time.sleep(3)
    rest("earth 3", 700, 640, 14, then=6.0)
    hush(16)
    shot("earth3")
    tell("how does this relate to my trip", 5, 30)


READS = ("https://www.theguardian.com/world/peru/rss", "https://feeds.bbci.co.uk/news/world/latin_america/rss.xml", "https://rss.dw.com/rdf/rss-en-world", "https://www.aljazeera.com/xml/rss/all.xml")


def reading():
    """An article about the country of the trip, from today's feeds: what it has to do with the mail and the notes."""
    import xml.etree.ElementTree as ET
    from aurelia.mind import pages
    from aurelia.mind.lookup import Lookup
    look, found, second = Lookup(), None, None
    for feed in READS:                      # one that she can read herself: some sites turn a program away
        try:
            items = [((i.findtext("title") or i.findtext("{http://purl.org/rss/1.0/}title") or ""), (i.findtext("link") or i.findtext("{http://purl.org/rss/1.0/}link") or "").strip())
                     for i in ET.fromstring(fetch(feed)).iter() if i.tag.endswith("item")]
        except Exception as error:
            print("READS", feed, type(error).__name__, flush=True)
            continue
        for title, link in [x for x in items if re.search("Peru|Lima|Cusco|Machu", x[0])][:4] + ([x for x in items if "peru" in feed][:3]):
            try:
                page = pages.read_page(link, look.raw)
            except Exception as error:
                print("READS", link, type(error).__name__, flush=True)
                continue
            print("READS", link, page and (page.kind, len(page.text)), flush=True)
            if page and len(page.text) > 1200 and re.search(r"Cu[sz]co|Machu Picchu|Lima\b", page.text):
                found = link
                break
            if page and len(page.text) > 1200 and "Peru" in page.text:
                second = second or link
        if found:
            break
    found = found or second
    if not found:
        return
    CREDITS.append({"article": found})
    read_article("cusco", found, 6)
    tell("how does this relate to my trip", 7, 30)
    shot("relates")


def one_photo(name, wait=4.0):
    move(1560, 980)                         # off the last one, so that she lets go of it
    if not (SITE / f"{name}.jpg").is_file():
        return mark("no picture", name=name)
    page(name, "p", wait, 15)
    return AT.get("p")


PARTS_OF = {"elephant": [("ear", -0.2, -0.08), ("tusk", 0.12, 0.12)], "van": [("wheel", -0.2, 0.3), ("headlight", 0.2, 0.08)], "lighthouse": [("lantern", 0.0, -0.36)], "camera": [("screen", 0.0, 0.1)]}


def album():
    AT.clear()
    browse(f"http://127.0.0.1:{PORT}/album.html", 4)
    ends = time.time() + 15
    while time.time() < ends and THINGS[0] not in AT:
        time.sleep(0.3)
    say("Pictures next! No captions, and no names in the files.", wait=False)
    for name in [n for n in THINGS if (SITE / f"{n}.jpg").is_file()]:
        for _ in range(30):                 # until the picture is well in view
            if name in AT and 430 < AT[name][1] < 720:
                break
            wheel(-1 if name not in AT or AT[name][1] >= 720 else 1, 0.05)
            time.sleep(0.45)
        if name not in AT:
            continue
        stroll(*[(AT[name][0] + a * AT[name][2], AT[name][1] + b * AT[name][3]) for a, b in ((-0.3, -0.25), (0.28, 0.2))], pause=(0.2, 0.4))
        rest(name, AT[name][0], AT[name][1] + 0.05 * AT[name][3], 15, then=11.0)
        hush(22)
        shot(name)
        # And what exactly is under the pointer: the ear of the elephant, the wheel of the van.
        for part, across, down in PARTS_OF.get(name, []):
            rest(f"{name}: {part}", AT[name][0] + across * AT[name][2], AT[name][1] + down * AT[name][3], 12, then=4.5)
            shot(f"{name}-{part}")
        if name == "van":
            rest(f"{name} again", AT[name][0], AT[name][1] + 0.05 * AT[name][3], 6, then=1.0)       # the van, and not its wheel
            tell("find one for sale", 8, 30)
            shot("sale")
            subprocess.run(["taskkill", "/IM", "msedge.exe"], capture_output=True)
            time.sleep(2)
            front()
        if name == "camera":
            tell("how sure are you", 4)


def compare():
    """Two vans, and a guess of hers that is put right."""
    p = one_photo("van")
    if not p:
        return
    say("Two vans, side by side. First this one.", wait=False)
    rest("first van", p[0] - 0.02 * p[2], p[1] - 0.06 * p[3], 14, then=6.0)
    hush(18)
    p = one_photo("second", 2.5)
    if not p:
        return
    rest("second van", p[0] - 0.02 * p[2], p[1] + 0.1 * p[3], 14, then=5.0)
    hush(18)
    tell("no, that is a Mercedes Sprinter", 5)
    shot("wrong")
    tell("compare this with the last one", 8, 30)
    shot("compare")
    shut()


def haze():
    p = one_photo("hazy")
    if not p:
        return
    say("Somebody made this photo hazy on purpose. Let's see what I can still read.", wait=False)
    rest("hazy", p[0], p[1] - 0.12 * p[3], 20, then=5.0)
    hush(20, 2)
    rest("hazy number", p[0] - 0.086 * p[2], p[1] + 0.003 * p[3], 14, then=8.0)     # the number on the front of the tram
    hush(20, 2)
    tell("read the number for me", 14, 60)
    shot("hazy")
    hush(25, 3)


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


def lake():
    """A second video, and what she is asked about it."""
    if not playing("lake", "Another one. I'll follow everything that moves."):
        return
    rest("lake", 960, 600, 12, then=9.0)
    shot("lake")
    boats = "boat|ship|ferry|canoe|vessel|gondola|barge"
    ends = time.time() + 45                 # the clip plays round: the order is given while the boat is in the picture
    while time.time() < ends and not any(re.search(boats, t[0], re.I) and t[3] > 60 and 200 < t[1] < 1300 for t in where().get("things") or []):
        time.sleep(0.2)
    chase(boats)
    tell("lock onto the boat", 2)
    ends = time.time() + 22                 # what is not there this moment is taken when it comes by
    while time.time() < ends and not any(t[4] for t in where().get("things") or []):
        time.sleep(0.2)
    time.sleep(2.5)
    shot("lake-locked")
    chase(boats, 5.0)
    hush(10, 2)
    tell("how many boats went by", 4)
    tell("is this video real", 5, 30)
    shot("lake-real")
    tell("unlock", 3)
    keys("f11")
    shut()


def boat():
    if not playing("boat", "And a boat on a canal. Watch me hold on to it."):
        return
    rest("boat", 960, 620, 12, then=8.0)
    chase("boat|ship|ferry|canoe|vessel")
    tell("lock onto the boat", 8)
    shot("boat")
    tell("where was this taken", 6, 30)
    shot("boat-where")
    stroll((420, 420), (1500, 380), pause=(1.0, 1.6))      # off the boat, on to the shore, and back: it lets go and takes hold again
    chase("boat|ship|ferry|canoe|vessel")
    tell("unlock", 3)
    keys("f11")
    shut()


def squares(tone="success"):
    return [(s[0] + s[2] / 2, s[1] + s[3] / 2) for s in where().get("squares") or [] if s[4] == tone]


def game():
    """Mines. She reads the board off the screen and proves which squares are safe; the hand only opens those."""
    browse("https://www.chiark.greenend.org.uk/~sgtatham/puzzles/js/mines.html", 12)
    for _ in range(5):                      # the page as someone would set it who wants to see the board
        keys("ctrl", "plus")
        time.sleep(0.5)
    time.sleep(1.5)
    shot("game")
    say("A new game! Nobody told me its rules. Let me look at the board.", wait=False)
    move(955, 655)
    click()                                 # the first square, which can never be a mine in this game
    time.sleep(2)
    move(1300, 640)
    rest("game", 1160, 520, 16, then=3.0)
    hush(16)
    shot("board")
    tell("what is the best move", 5, 30)
    opened, until, idle = 0, time.time() + 75, 0
    while time.time() < until and idle < 14:
        safe = squares()
        if not safe:
            idle += 1
            move(1210 + random.randint(-20, 20), 560 + random.randint(-30, 30))        # beside the board, so that she sees all of it
            time.sleep(1.5)
            continue
        idle = 0
        for x, y in safe[:3]:
            move(x, y)
            time.sleep(0.25)
            click()
            opened += 1
            time.sleep(0.5)
        move(1210, 560)
        time.sleep(2.2)
    mark("opened", n=opened, box=where().get("box"))
    shot("board2")
    tell("figure this out", 6, 30)
    hush(14)
    keys("ctrl", "0")


def ignore():
    """Nothing of her is left on the screen, until she is called back."""
    if not playing("boat", "Watching a film, or doing homework? Press Control, Alt and I, and I'm gone!"):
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


FEEDS = {"BBC": "https://feeds.bbci.co.uk/news/world/rss.xml", "The Guardian": "https://www.theguardian.com/world/rss", "NPR": "https://feeds.npr.org/1004/rss.xml", "Al Jazeera": "https://www.aljazeera.com/xml/rss/all.xml",
         "DW": "https://rss.dw.com/rdf/rss-en-world", "ABC Australia": "https://www.abc.net.au/news/feed/51120/rss.xml", "France 24": "https://www.france24.com/en/rss"}


def same_story():
    """Two articles of today on one story, from two newsrooms: found as she would find them, in their feeds."""
    import itertools
    import xml.etree.ElementTree as ET
    from aurelia.mind import pages
    from aurelia.mind.lookup import Lookup, same_story as alike
    look, items = Lookup(), []
    for site, feed in FEEDS.items():
        try:
            root = ET.fromstring(fetch(feed))
        except Exception as error:
            print("FEED", site, "fails", type(error).__name__, flush=True)
            continue
        items += [(site, (item.findtext("title") or item.findtext("{http://purl.org/rss/1.0/}title") or "").strip(), (item.findtext("link") or item.findtext("{http://purl.org/rss/1.0/}link") or "").strip()) for item in root.iter() if item.tag.endswith("item")][:30]
    stems = lambda title: {re.sub(r"(?:'s|’s|ies|es|s|ing|ed)$", "", w)[:7] for w in re.findall(r"[^\W\d_][\w'’-]{3,}", title.lower())} - {"with", "from", "that", "after", "over", "says", "said", "what", "will", "have", "about", "into", "their", "this", "amid", "live", "news", "world", "year", "more"}
    pairs = sorted(((len(stems(a[1]) & stems(b[1])), a, b) for a, b in itertools.combinations(items, 2) if a[0] != b[0] and alike(a[1], b[1])), key=lambda p: -p[0])
    for score, a, b in pairs[:10]:
        if score < 2 or "live" in (a[2] + b[2]).lower().split("/"):
            continue
        try:
            both = [pages.read_page(link, look.raw) for _, _, link in (a, b)]
        except Exception as error:
            print("READ fails", type(error).__name__, flush=True)
            continue
        if all(both) and all(len(p.text) > 600 for p in both):
            print("STORY", score, a, b, flush=True)
            return a, b
    print("STORY none of", len(pairs), flush=True)
    return None


def read_article(name, address, wait=8):
    browse(address, wait)
    for _ in range(2):                      # what the newsroom asks first
        keys("esc")
        time.sleep(0.6)
    wheel(-3)
    time.sleep(1.0)
    text = next((spot for y in range(380, 900, 40) for x in (700, 560, 860) for t in around(x, y) if t.kind in ("word", "line") and re.search(r"\w{4}", t.label) and (spot := (x, y))), (700, 640))
    rest(name, *text, 22, then=9.0)
    hush(24)
    shot(name)


def news():
    """Two newsrooms on one story of today: what both say, what only one says, and where they differ."""
    found = same_story()
    if not found:
        return mark("no pair of articles today")
    (one, title, first), (two, _, second) = found
    CREDITS.append(f"News shown: {one} and {two}, on “{title[:80]}”, as published on the day of filming")
    say("Now the real news of today. One story, two newsrooms.", wait=False)
    read_article("article", first)
    read_article("article 2", second)
    shot("articles")
    for name, spot in list(where().items()):    # the table she put up by herself: both newsrooms, side by side
        if "#" not in name and "beside" in name and isinstance(spot, list) and len(spot) > 3:
            for part in (0.25, 0.5, 0.75):
                move(spot[0] + spot[2] / 2, spot[1] + part * spot[3])
                time.sleep(2.2)
    shot("articles2")
    shut()
    shut()


def feeling():
    """A grave notice and a glad one, both made up: her voice and her words go with what she reads."""
    if not page("notices", "glad"):
        return
    say("These two notices are made up for this film.", wait=False)
    rest("grave", *AT["grave"][:2], 12, then=7.0)
    hush(16)
    tell("tell me a joke", 4)
    tell("how do you feel about this", 4)
    rest("glad", *AT["glad"][:2], 12, then=7.0)
    hush(16)
    tell("set a timer for 25 seconds for the tea", 3)
    tell("tell me a joke", 5)
    tell("how are you", 4)
    tell("what is 15% of 80", 4)
    hush(20, 6)                             # until the tea is ready
    shut()


def case():
    """A made-up theft: three papers, read one after the other. She lays out who was where, and what does not fit."""
    say("Now a case! It is made up. Three papers: a report, three statements, and a door log.", wait=False)
    for name, signs in (("report", ("r1", "r2")), ("statements", ("s1", "s2", "s3")), ("doorlog", ("d1", "d2"))):
        if not page(name, signs[0], 4):
            continue
        for sign in signs:
            if sign in AT:                  # along the paragraph, as one reads it
                x, y, w, h = AT[sign][:4]
                stroll((x - 0.42 * w, y), (x - 0.12 * w, y), pause=(0.5, 0.8))
                rest(f"{name} {sign}", x - 0.3 * w, y, 6, then=3.0)
                hush(8, 1.0)
        shot(name)
    tell("lay out the case", 10, 60)
    shot("case")
    for name, spot in list(where().items()):
        if "#" not in name and "case" in name and isinstance(spot, list) and len(spot) > 3:
            move(spot[0] + spot[2] / 2, spot[1] + min(160, spot[3] / 2))
            time.sleep(3)
    tell("who did it", 5, 30)
    shot("case2")
    for _ in range(3):
        shut()


WRITER = Path(r"C:\Program Files\LibreOffice\program\swriter.exe")


def document():
    """Research notes in a word processor: gone through, and then changed by word."""
    paper = Path(os.path.expandvars("%USERPROFILE%")) / "Desktop" / "Peru notes.docx"
    if not WRITER.is_file():
        return mark("no word processor")
    subprocess.Popen([str(WRITER), "--norestore", "--nologo", str(paper)])
    time.sleep(14)
    front("SALFRAME", 25)
    keys("esc")
    for _ in range(4):                      # larger, so that it can be read in a film
        user.keybd_event(0x11, 0, 0, 0)
        wheel(1, 0.2)
        user.keybd_event(0x11, 0, 2, 0)
        time.sleep(0.4)
    shot("document")
    say("Research notes, in a word processor. I'll go through them.", wait=False)
    stroll((700, 300), (900, 380), (760, 470))
    rest("document", 800, 420, 12, then=3.0)
    tell("analyse this document", 9, 40)
    shot("document2")
    for name, spot in list(where().items()):
        if "#" not in name and "document" in name and isinstance(spot, list) and len(spot) > 3:
            move(spot[0] + spot[2] / 2, spot[1] + min(160, spot[3] / 2))
            time.sleep(3)
    say("clear", wait=False)
    time.sleep(1.5)
    words = [(x, y, t.label) for y in range(240, 900, 22) for x in range(420, 1300, 60) for t in around(x, y) if t.kind == "word"]
    spot = next(((x, y) for x, y, label in words if label.strip(".,") == "Money"), None)
    mark("word", found=spot, seen=len(words))
    if not spot:                            # where her eyes read the words and Windows does not
        from aurelia.sense.shapes import WordReader
        import mss
        import numpy
        with mss.mss() as eye:
            picture = numpy.asarray(eye.grab(eye.monitors[1]))[:, :, :3]
        read = WordReader().read(numpy.ascontiguousarray(picture[200:920, 400:1500]), (400, 200))
        spot = next(((w.rect[0] + w.rect[2] / 2, w.rect[1] + w.rect[3] / 2) for w in read if w.label.strip(".,") == "Money"), None)
        mark("word by eye", found=spot, seen=len(read))
    if spot:
        say("Now I change it for you. Watch the heading.", wait=False)
        rest("word", *spot, 8, then=1.5)
        did("replace this with Costs", 150)         # the first step in a large program: it takes a while to answer about itself
        shot("replaced")
        move(spot[0] + 300, spot[1] + 90)
        time.sleep(1.5)
        did("undo")
        rest("word 2", *spot, 8, then=1.0)
        did("make this bold")
        shot("bold")
        did("undo")
    subprocess.run(["taskkill", "/im", "soffice.bin", "/f"], capture_output=True)
    time.sleep(1.5)


def hands():
    """Her hands, by word: a program opened, a line typed, keys pressed. Every step goes through her rules and her log."""
    say("And I can do things for you. Just say so.", wait=False)
    did("open notepad", 30, 3)
    did("type Packing list: passport, boots, sun cream, long lens")
    shot("typed")
    time.sleep(1.5)
    line = next(((x, y) for y in range(120, 520, 10) for x in (200, 330, 460, 600, 760) for t in around(x, y) if t.kind in ("word", "line", "text", "field") and "passport" in f"{t.label} {t.text}"), None)
    mark("line", at=line)
    if line:
        rest("line", *line, 6, then=1.0)
        tell("copy the line", 3)
        tell("what did I copy", 5)
    did("press ctrl a")
    tell("what did you do", 6)
    shot("deeds")
    tell("is NOCA there", 6)
    shot("noca")
    subprocess.run(["taskkill", "/im", "notepad.exe", "/f"], capture_output=True)
    time.sleep(1)


def blind():
    browse(f"http://127.0.0.1:{PORT}/test.html", 3)
    keys("f11")
    time.sleep(1.5)
    tell("eyes only", 3)
    say("Now a blind test. Eight new photos, drawn at random. I answer first, then you see what the answer key says.")
    for n in range(1, 9):
        if not (SITE / f"{n}.jpg").is_file():
            break
        rest(f"blind {n}", 960 + random.randint(-30, 30), 540 + random.randint(-30, 30), 18, want="ready", then=2.0, s=0.6)      # until she has said what it is, sure or not
        hush(6, 0.3)
        keys("r")
        time.sleep(1.8)
        keys("n")
        move(1700 if n % 2 else 130, 1010, 0.5)
        ends = time.time() + 7
        while time.time() < ends and any("aurelia-found" in k and "#" not in k for k in where()):
            time.sleep(0.2)
    keys("f11")
    tell("use everything you've got", 3)


def abilities():
    """One was left out on purpose: she knows of it, and gets it when asked."""
    tell("what can you add", 6)
    shot("abilities")
    tell("how is the computer", 4)
    tell("check your work", 6, 30)
    shot("review")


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


PARTS = {"a": [desktop, start_menu, mail, notes, trip, maps, earth, reading], "b": [album, compare, haze, blind], "c": [boat, lake, game, ignore], "d": [news, feeling, case], "e": [document, hands, abilities, scan]}
SCENES = [scene for part in PARTS.values() for scene in part]


def version():
    """Which build was filmed."""
    from importlib import metadata
    try:
        return metadata.version("aurelia-hud")
    except metadata.PackageNotFoundError:
        return ""


def send(path, name):
    text = base64.b64encode(Path(path).read_bytes()).decode()
    print(f"SEND {name} {len(text)}")
    print("\n".join(f"PIC {name} {text[i:i + 16000]}" for i in range(0, len(text), 16000)), flush=True)


SENDING = threading.Event()
LISTEN = "off"                                  # voiced.py talks to her
EXTRA = []                                      # more for her command line: silent.py has her say nothing aloud
NEEDS_VIDEO, NEEDS_WRITER = {"c", "lake", "boat", "ignore"}, {"e", "document"}
SHUT = {"mail", "notes", "maps", "earth", "reading", "album", "haze", "game", "blind"}


def before():
    """What else is to be ready before the camera runs."""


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
    env = {**os.environ, "FILM_OUT": str(OUT), "AURELIA_HOME": str(HOME), "LOCALAPPDATA": str(HOME), "PYTHONUTF8": "1", "AURELIA_SENSE_NOTES": "1"}
    (HOME / "welcomed").touch()
    (OUT / "voice.jsonl").touch()
    get = subprocess.Popen([sys.executable, "-c", "import os\nfrom aurelia.mind import natural, eyes; natural.fetch(); eyes.fetch_eyes(); print('fetched', natural.ready(), eyes.ready())\nfrom aurelia.mind.abilities import Abilities, CATALOGUE\na = Abilities()\nfor one in CATALOGUE:\n    if one.key != os.environ.get('FILM_WITHOUT') and (one.listed or one.key in os.environ.get('FILM_ALSO', '').split()) and not a.has(one.key): a.fetch(one.key)\nprint('abilities', [one.key for one in CATALOGUE if a.has(one.key)])"], env=env)
    key = pictures()
    get.wait(400)
    os.environ.update(env)
    if not sys.argv[2:] or NEEDS_VIDEO & set(sys.argv[2:]):
        videos()
    if (not sys.argv[2:] or NEEDS_WRITER & set(sys.argv[2:])) and not WRITER.is_file():
        # No Word on this computer: the free word processor that opens the same files.
        began = time.time()
        done = subprocess.run(["choco", "install", "libreoffice-fresh", "-y", "--no-progress", "--limit-output"], capture_output=True, text=True, timeout=900)
        print("WRITER", done.returncode, round(time.time() - began), WRITER.is_file(), flush=True)
    print("ALL", json.dumps(CREDITS, ensure_ascii=False), sorted(f.name for f in SITE.iterdir()))
    pages(key)
    before()
    stage.ready()
    time.sleep(2)
    errors = open(OUT / "app.log", "w", encoding="utf-8")
    move(960, 640, 0.2)
    print("DIGITIZER", user.GetSystemMetrics(94), "MOUSE", user.GetSystemMetrics(19), flush=True)
    told = open(OUT / "ffmpeg.log", "w")
    camera = subprocess.Popen([ffmpeg, "-y", "-f", "gdigrab", "-framerate", os.environ.get("FILM_FPS", "30"), "-draw_mouse", "1", "-i", "desktop", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", "-pix_fmt", "yuv420p", str(OUT / "take.mkv")],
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
    app = subprocess.Popen([sys.executable, str(HERE / "app.py"), "--profile", "balanced", "--brain", "none", "--listen", LISTEN, "--no-updates", "--voice", "natural", "--touch", "off", "--verbose", *EXTRA], env=env, stdout=errors, stderr=errors)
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
        shut() if scene.__name__ in SHUT else None
        if app.poll() is not None:
            mark("she stopped", code=app.poll())
            break
    mark("end")
    camera.communicate(b"q", timeout=60)
    app.kill()
    log = (OUT / "app.log").read_text(encoding="utf-8", errors="replace")
    print("APPLOG", log[-9000:])
    print("FFMPEG", re.findall(r"start: [\d.]+", (OUT / "ffmpeg.log").read_text(errors="replace")), (OUT / "ffmpeg.log").read_text(errors="replace")[-300:])
    laid = None
    try:
        import overlay
        from PySide6.QtWidgets import QApplication
        clock, drawing = time.time(), QApplication.instance() or QApplication([])
        laid = overlay.lay_over(ffmpeg, OUT / "take.mkv", overlay.began_at((OUT / "ffmpeg.log").read_text(errors="replace")), OUT / "overlay.bin", OUT / "take.mp4", os.environ.get("FILM_FPS", "30"),
                                crf=os.environ.get("FILM_CRF", "23"))
        print(f"OVERLAY on {laid} pictures, in {time.time() - clock:.0f} s", flush=True)
        del drawing
    except Exception:
        traceback.print_exc()
    laid is None and subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-i", str(OUT / "take.mkv"), "-c:v", "libx264", "-preset", "veryfast", "-crf", os.environ.get("FILM_CRF", "23"), "-g", "60", "-pix_fmt", "yuv420p", str(OUT / "take.mp4")])
    import zipfile
    with zipfile.ZipFile(OUT / "voice.zip", "w", zipfile.ZIP_DEFLATED) as box:
        for path in [*OUT.glob("*.pcm"), *OUT.glob("*.jsonl"), *OUT.glob("shot-*.jpg"), OUT / "ffmpeg.log", OUT / "app.log", *OUT.glob("flight.*"), *SITE.glob("*.jpg"), *(HOME.rglob("record*/**/*.jsonl"))]:
            box.write(path, path.relative_to(OUT))
    (OUT / "credits.json").write_text(json.dumps({"credits": CREDITS, "key": key, "version": version()}, ensure_ascii=False), encoding="utf-8")
    SENDING.set()
    time.sleep(6)
    send(OUT / "credits.json", "credits.json")
    send(OUT / "voice.zip", "voice.zip")
    send(OUT / "take.mp4", "take.mp4")


if __name__ == "__main__":
    main()
