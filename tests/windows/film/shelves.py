"""Lists free videos by their categories on Wikimedia Commons, with one small picture of each in the log. The search is often too
busy, and a whole film is a lot to fetch only to look at it once.

Runs on GitHub for a commit that says "[scout] [where] [media] [shelves]"."""

import base64
import json
import re
import time
import urllib.parse
import urllib.request

import cv2
import numpy as np

AGENT = {"User-Agent": "Aurelia-HUD/0.7 (desktop assistant)"}
API = "https://commons.wikimedia.org/w/api.php"
SHELVES = ("Videos of trams", "Videos of trams by country", "Videos of buses", "Videos of streets", "Videos of airports", "Videos of aircraft", "Videos of aircraft landing", "Videos of aircraft taking off", "Videos of helicopters",
           "Videos of ships", "Videos of ferries", "Videos of Tokyo", "Videos of Japan", "Videos of Hong Kong", "Videos of Seoul", "Videos of South Korea", "Videos of Vienna", "Videos of Melbourne", "Videos of Sydney",
           "Videos of Amsterdam", "Videos of Rome", "Videos of Bangkok", "Videos of Singapore", "Videos of San Francisco", "Videos of Zürich", "Videos of Warsaw", "Videos of Dublin", "Videos of Edinburgh", "Videos of Chicago",
           "Videos of New Orleans", "Videos of Las Vegas", "Videos of Madrid", "Videos of Barcelona", "Videos of Stockholm", "Videos of Oslo", "Videos of Copenhagen", "Videos of Milan", "Videos of Delhi", "Videos of Mumbai",
           "Videos of automobile racing", "Videos of motorsport", "Videos of trains", "Videos of steam locomotives", "Videos of Shinkansen", "Videos of road traffic", "Videos of markets", "Videos of walking tours", "Videos by Walking China")
MOST_S = 20 * 60
began = time.time()


def get(url, params=None):
    time.sleep(0.5)
    if params:
        url += "?" + urllib.parse.urlencode({"format": "json", "formatversion": 2, "action": "query", **params})
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=30) as reply:
        return reply.read()


def inside(shelf):
    """What stands on a shelf: its files, with a picture, and the shelves below it."""
    below = [m["title"] for m in json.loads(get(API, {"list": "categorymembers", "cmtitle": f"Category:{shelf}", "cmtype": "subcat", "cmlimit": 60}))["query"]["categorymembers"]]
    got = json.loads(get(API, {"generator": "categorymembers", "gcmtitle": f"Category:{shelf}", "gcmtype": "file", "gcmlimit": 50, "prop": "videoinfo", "viprop": "url|size|extmetadata", "viurlwidth": 320,
                               "viextmetadatafilter": "LicenseShortName|Artist"}))
    return below, (got.get("query") or {}).get("pages") or []


seen, n, todo = set(), 0, [(name, 0) for name in SHELVES]
while todo and time.time() - began < MOST_S:
    shelf, deep = todo.pop(0)
    try:
        below, files = inside(shelf)
    except Exception as error:
        print("SHELF failed", shelf, repr(error)[:100], flush=True)
        time.sleep(20 if "429" in repr(error) else 1)
        continue
    print("SHELF", shelf, len(files), "files", len(below), "below", flush=True)
    if deep < 1:
        todo += [(one.removeprefix("Category:"), deep + 1) for one in below[:12]]
    taken = 0
    for page in files:
        info = (page.get("videoinfo") or [{}])[0]
        long = info.get("duration") or 0
        if page["title"] in seen or not 18 <= long <= 1500 or (info.get("height") or 0) < 700 or taken >= 8 or not info.get("thumburl"):
            continue
        seen.add(page["title"])
        try:
            picture = cv2.imdecode(np.frombuffer(get(info["thumburl"]), np.uint8), 1)
            n, taken = n + 1, taken + 1
            data = base64.b64encode(cv2.imencode(".jpg", cv2.resize(picture, (320, 180)), [1, 60])[1].tobytes()).decode()
            print("\n".join(f"PIC s{n:03}.jpg {data[i:i + 16000]}" for i in range(0, len(data), 16000)), flush=True)
            extra = info.get("extmetadata") or {}
            who = re.sub("<[^>]+>", "", (extra.get("Artist") or {}).get("value", "")).strip()[:50]
            print(f"MEDIA s{n:03} [{shelf}] {page['title']} {long:.0f}s {info['width']}x{info['height']} {(extra.get('LicenseShortName') or {}).get('value')} {who!r}", flush=True)
        except Exception as error:
            print("MEDIA failed", page["title"], repr(error)[:90], flush=True)
            if "429" in repr(error):
                time.sleep(30)
