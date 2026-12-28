"""Looks at pages and clips the film wants to use, on the computer it is filmed on, and sends back what they look like:
python tests/windows/film/scout.py OUT

Nothing of Aurelia's HUD runs here. It tells whether a page comes at all there, what its pixels are, and what her
reading makes of today's news."""

import itertools
import json
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent)]
import take  # noqa: E402
from take import OUT, browse, click, drag, fetch, keys, mark, move, send, shut, wheel  # noqa: E402

take.KEYS.update({"plus": 0xBB, "minus": 0xBD, "0": 0x30})
FEEDS = {"BBC": "https://feeds.bbci.co.uk/news/world/rss.xml", "The Guardian": "https://www.theguardian.com/world/rss", "NPR": "https://feeds.npr.org/1004/rss.xml", "Al Jazeera": "https://www.aljazeera.com/xml/rss/all.xml",
         "DW": "https://rss.dw.com/rdf/rss-en-world", "ABC Australia": "https://www.abc.net.au/news/feed/51120/rss.xml", "Sky News": "https://feeds.skynews.com/feeds/rss/world.xml", "France 24": "https://www.france24.com/en/rss",
         "BBC Science": "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml", "Guardian Science": "https://www.theguardian.com/science/rss", "NPR Science": "https://feeds.npr.org/1007/rss.xml"}
CLIPS = ("dog catches frisbee", "horse gallop", "juggling balls", "kite flying", "airplane landing runway", "football kick ball", "sailing boat", "skateboard trick", "traffic intersection timelapse", "birds flock flying",
         "hot air balloon launch", "basketball shot", "tennis rally", "train passing", "cyclist road race", "sheep dog herding")


def see(name, box=None):
    import mss
    from PIL import Image
    with mss.mss() as eye:
        raw = eye.grab(eye.monitors[1])
    whole = Image.frombytes("RGB", raw.size, raw.rgb)
    whole.save(OUT / f"{name}.jpg", quality=85)
    send(OUT / f"{name}.jpg", f"{name}.jpg")
    if box:
        whole.crop(box).save(OUT / f"{name}.png")
        send(OUT / f"{name}.png", f"{name}.png")


def address():
    for t in take.around(700, 62):
        if t.kind == "field":
            return t.text or t.label
    return ""


def news():
    from aurelia.mind import articles, pages
    from aurelia.mind.lookup import Lookup, same_story
    look, items = Lookup(), []
    for site, feed in FEEDS.items():
        try:
            root = ET.fromstring(fetch(feed))
        except Exception as error:
            print("FEED", site, "fails", type(error).__name__, error, flush=True)
            continue
        got = [(site, (item.findtext("title") or item.findtext("{http://purl.org/rss/1.0/}title") or "").strip(), (item.findtext("link") or item.findtext("{http://purl.org/rss/1.0/}link") or "").strip()) for item in root.iter() if item.tag.endswith("item")][:30]
        print("FEED", site, len(got), [t for _, t, _ in got[:3]], flush=True)
        items += got
    stems = lambda title: {re.sub(r"(?:'s|’s|ies|es|s|ing|ed)$", "", w)[:7] for w in re.findall(r"[^\W\d_][\w'’-]{3,}", title.lower())} - {"with", "from", "that", "after", "over", "says", "said", "what", "will", "have", "about", "into", "their", "this", "amid", "live", "news", "world", "year", "more"}
    pairs = sorted(((len(stems(a[1]) & stems(b[1])), a, b) for a, b in itertools.combinations(items, 2) if a[0].split()[0] != b[0].split()[0] and a[0].split()[-1] != b[0].split()[-1] and same_story(a[1], b[1])), key=lambda p: -p[0])
    print("PAIRS", len(pairs), flush=True)
    done, read = 0, {}
    for score, a, b in pairs[:14]:
        if score < 2 or done >= 7:
            break
        both = []
        for site, title, link in (a, b):
            if link not in read:
                try:
                    read[link] = pages.read_page(link, look.raw)
                except Exception as error:
                    print("READ fails", site, link, type(error).__name__, str(error)[:100], flush=True)
                    read[link] = None
            both.append(read[link])
        print("PAIR", score, "|", a[0], ":", a[1], "|", b[0], ":", b[1], "|", [(p.kind, len(p.text), p.at, p.site) if p else None for p in both], pages.public(a[2]) != "", pages.public(b[2]) != "", flush=True)
        if all(both) and all(len(p.text) > 400 for p in both):
            done += 1
            found = articles.compare(*[articles.Article(p.title, p.site, p.at, p.by, p.text, p.address) for p in both])
            print("SAID", found.alike, found.words(), flush=True)
            for row in found.rows():
                print("ROW", json.dumps(row, ensure_ascii=False), flush=True)
            print("LINKS", a[2], b[2], flush=True)


def clips():
    import imageio_ffmpeg
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    for number, words in enumerate(CLIPS):
        time.sleep(2)
        got = json.loads(fetch("https://commons.wikimedia.org/w/api.php", {"action": "query", "format": "json", "formatversion": 2, "generator": "search", "gsrsearch": f"filetype:video {words}", "gsrnamespace": 6, "gsrlimit": 8,
                                                                              "prop": "videoinfo", "viprop": "url|size|derivatives|extmetadata", "viextmetadatafilter": "LicenseShortName|Artist"}) or b"{}")
        found = []
        for page in (got.get("query") or {}).get("pages") or []:
            info = (page.get("videoinfo") or [{}])[0]
            extra = info.get("extmetadata") or {}
            sizes = [d for d in info.get("derivatives") or [] if "webm" in d.get("type", "") and 300 <= (d.get("height") or 0) <= 500]
            found.append((page.get("index", 99), page["title"], info.get("duration"), info.get("width"), info.get("height"), (extra.get("LicenseShortName") or {}).get("value", ""), sizes[0]["src"] if sizes else ""))
        found.sort()
        print("CLIPS", words, json.dumps([f[:6] for f in found], ensure_ascii=False), flush=True)
        sent = 0
        for index, title, long, width, height, licence, source in found:
            if sent >= 2 or not source or not long or not 6 <= long <= 400 or (height or 0) < 480 or not re.search(r"CC|Public|PD", licence):
                continue
            try:
                body = fetch(source)
            except Exception as error:
                print("CLIP fails", title, error, flush=True)
                continue
            raw = OUT / f"clip{number}{sent}.webm"
            raw.write_bytes(body)
            small = OUT / f"clip{number}{sent}.mp4"
            subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-ss", str(min(long / 3, 20)), "-t", "9", "-i", str(raw), "-an", "-vf", "scale=480:-2,fps=15", "-c:v", "libx264", "-preset", "veryfast", "-crf", "32", str(small)], check=False)
            if small.is_file() and small.stat().st_size > 20_000:
                print("CLIP", f"clip{number}{sent}", json.dumps([words, title, long, width, height, licence], ensure_ascii=False), flush=True)
                send(small, small.name)
                sent += 1


def main():
    import stage
    try:
        news()
    except Exception:
        import traceback
        traceback.print_exc()
    try:
        clips()
    except Exception:
        import traceback
        traceback.print_exc()
    stage.ready()
    time.sleep(2)
    browse("https://www.chiark.greenend.org.uk/~sgtatham/puzzles/js/mines.html", 12)
    for _ in range(5):
        keys("ctrl", "plus")
        time.sleep(0.5)
    time.sleep(1.5)
    see("mines3")
    move(960, 520)
    click()
    time.sleep(2)
    see("mines4", (0, 100, 1920, 1030))
    wheel(-2)
    time.sleep(1)
    see("mines5", (0, 100, 1920, 1030))
    keys("ctrl", "0")
    shut()
    browse("https://earth.google.com/web/@-13.1631,-72.5450,2400a,3000d,35y,0h,45t,0r", 4)
    move(960, 1052)
    time.sleep(22)
    move(1628, 114)
    click()
    time.sleep(18)
    for _ in range(2):
        keys("esc")
        time.sleep(1.2)
    see("earth2")
    print("ADDRESS earth2", address(), flush=True)
    move(960, 600)
    drag(700, 450, 1.4)
    time.sleep(7)
    see("earth3")
    print("ADDRESS earth3", address(), flush=True)
    wheel(3, 0.4)
    time.sleep(7)
    see("earth4")
    print("ADDRESS earth4", address(), flush=True)
    shut()
    browse("https://earth.google.com/web/search/Machu+Picchu", 4)
    move(960, 1052)
    time.sleep(30)
    see("earth5")
    print("ADDRESS earth5", address(), flush=True)
    shut()
    mark("end")


if __name__ == "__main__":
    main()
