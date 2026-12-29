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
from take import OUT, browse, click, fetch, keys, move, send, shut  # noqa: E402

take.KEYS.update({"plus": 0xBB, "minus": 0xBD, "0": 0x30, "/": 0xBF, "z": 0x5A})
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


DOCX = {"[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                               '<Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" '
                       'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'}
LINES = ((1, "Machu Picchu in May: research notes"), (0, "Mateo lands in Lima on 14 May 2027 at 06:40. The flight on to Cusco takes 85 minutes and costs about $120."),
         (0, "The train from Ollantaytambo leaves at 07:45. Is the 09:15 one still running in May?"), (1, "Money"), (0, "Budget for the hostel: $350. Entry to the site costs $62 a person."),
         (0, "TODO: book the tickets for Huayna Picchu, only 400 people a day are let in."))


def docx(path):
    import zipfile
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p>{'<w:pPr><w:pStyle w:val=\"Heading1\"/></w:pPr>' if head else ''}<w:r>{'<w:rPr><w:b/><w:sz w:val=\"36\"/></w:rPr>' if head else '<w:rPr><w:sz w:val=\"28\"/></w:rPr>'}<w:t xml:space=\"preserve\">{text}</w:t></w:r></w:p>" for head, text in LINES)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as file:
        for name, text in DOCX.items():
            file.writestr(name, text)
        file.writestr("word/document.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="{w}"><w:body>{body}</w:body></w:document>')


def told(name, points):
    for x, y in points:
        print("AT", name, (x, y), json.dumps([(t.kind, t.label[:50], t.text[:90], t.role, [round(v) for v in t.rect]) for t in take.around(x, y)][:7]), flush=True)


def run(*command, most=600):
    began = time.time()
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=most)
        print("RAN", command[:3], done.returncode, round(time.time() - began), (done.stdout or "")[-300:].replace("\n", " | "), (done.stderr or "")[-200:].replace("\n", " | "), flush=True)
        return done.returncode == 0
    except Exception as error:
        print("RAN", command[:3], "fails", type(error).__name__, error, flush=True)
        return False


def main():
    import os
    import stage
    stage.ready()
    time.sleep(2)
    path = OUT / "Peru notes.docx"
    docx(path)
    from aurelia.mind.document import text_of
    print("DOCX reads", repr(text_of(path)[:120]), flush=True)
    have = {name: [str(p) for p in Path(root).glob(pattern)][:2] for name, root, pattern in (("word", r"C:\Program Files\Microsoft Office", "**/WINWORD.EXE"), ("word86", r"C:\Program Files (x86)\Microsoft Office", "**/WINWORD.EXE"),
                                                                                           ("wordpad", r"C:\Program Files\Windows NT\Accessories", "wordpad.exe"), ("writer", r"C:\Program Files\LibreOffice\program", "swriter.exe")) if Path(root).is_dir()}
    print("HAVE", json.dumps(have), flush=True)
    if not have.get("writer"):
        run("choco", "install", "libreoffice-fresh", "-y", "--no-progress", "--limit-output", most=700)
    writer = Path(r"C:\Program Files\LibreOffice\program\swriter.exe")
    print("WRITER", writer.is_file(), flush=True)
    if writer.is_file():
        subprocess.Popen([str(writer), "--norestore", "--nologo", "--nofirststartwizard", str(path)])
        time.sleep(30)
        take.front("SALFRAME", 20)
        time.sleep(3)
        see("writer1")
        told("writer", ((700, 330), (620, 400), (900, 430), (640, 520), (640, 600), (300, 60), (960, 20)))
        move(700, 400)
        time.sleep(0.5)
        click()
        click()
        time.sleep(1)
        see("writer2")
        take.write("Cusco")
        time.sleep(1)
        see("writer3")
        keys("ctrl", "z")
        time.sleep(1)
        try:
            from aurelia.control.operator import Operator
            from aurelia.control.policy import Policy
            print("OPERATOR", [n for n in dir(Operator) if not n.startswith("_")][:30], Policy.__name__, flush=True)
        except Exception as error:
            print("OPERATOR import", type(error).__name__, error, flush=True)
        subprocess.run(["taskkill", "/im", "soffice.bin", "/f"], capture_output=True)
        time.sleep(2)
    (OUT / "note.txt").write_text("Budget for the hostel: $350.\nThe train leaves at 07:45.\n", encoding="utf-8")
    subprocess.Popen(["notepad.exe", str(OUT / "note.txt")])
    time.sleep(6)
    see("notepad1")
    told("notepad", ((300, 200), (400, 230), (200, 60)))
    subprocess.run(["taskkill", "/im", "notepad.exe", "/f"], capture_output=True)
    browse("https://www.google.com/maps/@-13.1631,-72.5450,15z", 16)
    see("maps1")
    told("maps", ((200, 135), (160, 140), (300, 130), (960, 600)))
    keys("/")
    time.sleep(1)
    take.write("Cusco, Peru")
    keys("enter")
    time.sleep(9)
    see("maps2")
    print("ADDRESS maps2", address(), flush=True)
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
    told("earth", ((120, 136), (960, 600), (400, 136)))
    keys("/")
    time.sleep(1.5)
    take.write("Lima, Peru")
    time.sleep(1)
    keys("enter")
    time.sleep(14)
    see("earth6")
    print("ADDRESS earth6", address(), flush=True)
    shut()
    print("ENV", os.environ.get("ImageOS"), os.environ.get("ImageVersion"), flush=True)

if __name__ == "__main__":
    main()
