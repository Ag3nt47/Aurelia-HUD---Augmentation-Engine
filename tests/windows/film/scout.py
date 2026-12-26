"""Looks through Wikimedia Commons for clips to film with, and prints a sheet of each: python scout.py WORDS ..."""

import base64
import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

AGENT = "Aurelia-HUD/0.3 (desktop assistant)"
seen = 0
for words in sys.argv[1:]:
    time.sleep(3)
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "format": "json", "formatversion": 2, "generator": "search", "gsrnamespace": 6, "gsrsearch": f"filetype:video {words}", "gsrlimit": 14,
        "prop": "videoinfo", "viprop": "url|size|mime|derivatives|extmetadata", "viextmetadatafilter": "LicenseShortName|Artist"})
    got = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=30).read())
    for page in sorted((got.get("query") or {}).get("pages") or [], key=lambda p: p.get("index", 99)):
        info = (page.get("videoinfo") or [{}])[0]
        long = info.get("duration") or 0
        sizes = sorted((d for d in info.get("derivatives") or [] if "webm" in d.get("type", "") and 400 <= (d.get("height") or 0) <= 720), key=lambda d: d["height"])
        if not 6 <= long <= 1500 or not sizes or info.get("height", 0) < 700 or info.get("width", 0) < info.get("height", 1):
            continue
        extra = info.get("extmetadata") or {}
        seen += 1
        by = re.sub(r"<[^>]+>", "", (extra.get("Artist") or {}).get("value", "")).strip()[:60]
        print(f"CLIP {seen} | {words} | {page['title'][5:]} | {long:.0f}s | {info['width']}x{info['height']} | {by} | {(extra.get('LicenseShortName') or {}).get('value')} | {sizes[-1]['src']}", flush=True)
        shots = []
        for n in range(8):
            out = f"/tmp/s{seen}_{n}.jpg"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-nostdin", "-y", "-user_agent", AGENT, "-ss", str(long * (n + 0.5) / 8), "-i", sizes[0]["src"], "-frames:v", "1", "-vf", "scale=320:180:force_original_aspect_ratio=decrease,pad=320:180", out], timeout=60, check=False)
            if Path(out).is_file():
                shots.append(out)
        if len(shots) >= 4:
            inputs = [a for s in shots for a in ("-i", s)]
            subprocess.run(["ffmpeg", "-loglevel", "error", "-nostdin", "-y", *inputs, "-filter_complex", f"hstack=inputs={len(shots)}", "-q:v", "5", f"/tmp/sheet{seen}.jpg"], check=False)
            if Path(f"/tmp/sheet{seen}.jpg").is_file():
                text = base64.b64encode(Path(f"/tmp/sheet{seen}.jpg").read_bytes()).decode()
                print("\n".join(f"PIC {seen}.jpg {text[i:i + 16000]}" for i in range(0, len(text), 16000)), flush=True)
