"""Lists free videos and photos the film could use, with a small sheet of each in the log. Shows nothing to Aurelia.

Runs on GitHub for a commit that says "[scout] [where] [media]"."""

import base64
import json
import re
import sys
import time
import urllib.parse
import urllib.request

import cv2
import numpy as np

AGENT = {"User-Agent": "Aurelia-HUD/0.5 (desktop assistant)"}
API = "https://commons.wikimedia.org/w/api.php"
VIDEOS = ("Hong Kong tram street", "Seoul street walking Myeongdong", "Tokyo street Shinjuku walk", "Akihabara street", "Wien Straßenbahn Ring", "Melbourne tram Swanston Street", "San Francisco cable car street",
          "Amsterdam tram street", "Warszawa tramwaj", "Zürich Tram", "Dublin street walk", "Edinburgh Royal Mile street", "Rome street walking", "Bangkok street tuk tuk", "Singapore street walk",
          "Sydney harbour ferry", "helicopter landing registration", "airliner landing runway spotting", "aircraft taxiing airport apron", "aerobatic plane airshow", "container ship passing port",
          "Shinkansen arriving station platform", "steam locomotive train departing", "vintage car race track", "New Orleans street", "Las Vegas strip street")
PHOTOS = ()


def get(url, params=None, most=70_000_000):
    time.sleep(1.2)
    if params:
        url += "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=40) as reply:
        return reply.read(most)


def pages(words, kind, props):
    for wait in (0, 25, 50, 80):                # the search is often too busy; it is asked again, a little later each time
        time.sleep(wait)
        got = json.loads(get(API, {"action": "query", "format": "json", "formatversion": 2, "generator": "search", "gsrnamespace": 6, "gsrlimit": 40, "gsrsearch": f"filetype:{kind} {words}", **props}))
        if "busy" not in str(got.get("error") or ""):
            break
    print("MEDIA found", words, len((got.get("query") or {}).get("pages") or []), str(got.get("error") or got.get("warnings") or "")[:160], flush=True)
    return sorted((got.get("query") or {}).get("pages") or [], key=lambda p: p.get("index", 99))


def show(name, picture):
    data = base64.b64encode(cv2.imencode(".jpg", picture, [1, 62])[1].tobytes()).decode()
    print("\n".join(f"PIC {name} {data[i:i + 16000]}" for i in range(0, len(data), 16000)), flush=True)


#: Pieces of films without anything of hers over them: how many of the signs in them are found is counted on these.
CLIPS = (("melbourne", "Microflite Helicopter Services (VH-JBY) Eurocopter EC-120B Colibri landing on the North Wharf helipad.webm", 0, 49),
         ("brno", "Brno, přehlídka 150 let MHD.webm", 0, 100),
         ("ljubljana", "Busse in Ljubljana, SLO (2020) - LPP Ljubljana.webm", 20, 90),
         ("gmunden", "GM 8, Straßenbahn Gmunden, 08.07.2018-jH79 Z- z6g.webm", 0, 24),
         ("helsingborg", "026 Bilar kör av färja i Hör, 28 sek .webm", 0, 29),
         ("brighton", "B&H Buses, Western Road, Brighton 2010.webm", 0, 72),
         ("portland", "Sequence- UPS A300, Capital 757 and Southwest 737 Portland Airport (PDX).ogv", 30, 100),
         ("coastguard", "PCG Bo-105 Helicopter Capability Demonstration - Take Off and Landing.webm", 0, 84),
         ("madrid", "Calle preciados.ogv", 0, 19))


def clips():
    import subprocess

    import imageio_ffmpeg
    for name, title, start, long in CLIPS:
        got = json.loads(get(API, {"action": "query", "format": "json", "formatversion": 2, "titles": f"File:{title}", "prop": "videoinfo", "viprop": "url|size|derivatives"}))
        info = (got["query"]["pages"][0].get("videoinfo") or [{}])[0]
        sizes = [d for d in info.get("derivatives") or [] if (d.get("height") or 0) in (1080, 1440)]
        src = min(sizes, key=lambda d: d["height"])["src"] if sizes else info.get("url")
        if not src:
            print("MEDIA no clip", title, flush=True)
            continue
        open("whole", "wb").write(get(src, most=400_000_000))      # all of it: it is not served from the middle
        done = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-ss", str(start), "-i", "whole", "-t", str(long), "-an",
                               "-vf", "scale=1920:-2,fps=25", "-c:v", "libx264", "-crf", "28", "-preset", "medium", f"{name}.mp4"], capture_output=True, text=True, timeout=400)
        print("MEDIA clip", name, src, info.get("width"), info.get("height"), done.stderr[-300:], flush=True)
        if done.returncode == 0:
            data = base64.b64encode(open(f"{name}.mp4", "rb").read()).decode()
            print("\n".join(f"PIC {name}.mp4 {data[i:i + 16000]}" for i in range(0, len(data), 16000)), flush=True)
        time.sleep(5)


try:
    clips()
except Exception as error:
    print("MEDIA clips failed", repr(error)[:300], flush=True)
if CLIPS:
    raise SystemExit
n = 0
seen = set()
for words in VIDEOS:
    taken = 0
    for page in pages(words, "video", {"prop": "videoinfo", "viprop": "url|size|derivatives|extmetadata", "viextmetadatafilter": "LicenseShortName|Artist"}):
        info = (page.get("videoinfo") or [{}])[0]
        sizes = [d for d in info.get("derivatives") or [] if "webm" in d.get("type", "") and 400 <= (d.get("height") or 0) <= 800]
        long = info.get("duration") or 0
        if page["title"] in seen or not sizes or not 20 <= long <= 1500 or taken >= 2:
            continue
        seen.add(page["title"])
        try:
            time.sleep(5)                           # files are asked for slowly
            body = get(max(sizes, key=lambda d: d["height"])["src"])
            open("one.webm", "wb").write(body)
            film, tiles = cv2.VideoCapture("one.webm"), []
            rate, whole = film.get(5) or 30, []
            for k in range(8):
                film.set(1, int(min(long, 600) * rate * (k + 0.5) / 8))
                ok, frame = film.read()
                if ok:
                    tiles.append(cv2.resize(frame, (400, 225)))
            if len(tiles) == 8:
                n += 1
                taken += 1
                show(f"v{n:02}.jpg", np.vstack([np.hstack(tiles[:4]), np.hstack(tiles[4:])]))
                extra = info.get("extmetadata") or {}
                print(f"MEDIA v{n:02} {page['title']} {long:.0f}s {len(body) // 1000}kB {(extra.get('LicenseShortName') or {}).get('value')} {re.sub('<[^>]+>', '', (extra.get('Artist') or {}).get('value', ''))[:60]!r}", flush=True)
        except Exception as error:
            print("MEDIA failed", page["title"], repr(error)[:90], flush=True)
            if "429" in repr(error):                # asked too much: a long breath, and on to the next search
                time.sleep(90)
                break
for words in PHOTOS:
    taken = 0
    for page in pages(words, "bitmap", {"prop": "imageinfo", "iiprop": "url|size|extmetadata", "iiurlwidth": 1920, "iiextmetadatafilter": "LicenseShortName|Artist"}):
        info = (page.get("imageinfo") or [{}])[0]
        if page["title"] in seen or info.get("width", 0) < 2000 or not 1.3 <= info["width"] / info["height"] <= 1.9 or taken >= 3:
            continue
        seen.add(page["title"])
        try:
            picture = cv2.imdecode(np.frombuffer(get(info["thumburl"]), np.uint8), 1)
            n += 1
            taken += 1
            show(f"p{n:02}.jpg", cv2.resize(picture, (640, 360)))
            extra = info.get("extmetadata") or {}
            print(f"MEDIA p{n:02} {page['title']} {info['width']}x{info['height']} {(extra.get('LicenseShortName') or {}).get('value')} {re.sub('<[^>]+>', '', (extra.get('Artist') or {}).get('value', ''))[:60]!r}", flush=True)
        except Exception as error:
            print("MEDIA failed", page["title"], repr(error)[:90], flush=True)
sys.exit(0)
