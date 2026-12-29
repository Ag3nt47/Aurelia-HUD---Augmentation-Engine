"""The fourth film: nobody types to her. A second voice talks to her, and what it says goes into her own speech recognition.

    python tests/windows/film/voiced.py OUT [a|b|c|scene ...]

The narrator's lines are written here, and so is where the hand goes. What Aurelia answers, opens and types is her own;
the news is whatever is in the news on the day of the film."""

import json
import os
import random
import time
import urllib.request
from pathlib import Path

import take
from take import AT, HERE, HOME, OUT, PORT, SITE, SPOTS, browse, front, hush, keys, mark, move, note, rest, shot, stroll, user, wheel, where

NARRATOR = ("voices/bf_emma.bin", 522240)
SPEED = 1.08
DESK = Path(os.path.expandvars("%USERPROFILE%")) / "Desktop"
LINES = {}                                      # what was said -> its file


# -- the narrator
def spoken(text):
    """The file of this line. Made before the camera runs; one that was forgotten is made now."""
    if text not in LINES:
        import numpy as np
        engine, voice = ENGINE
        sound, _ = engine.create(text, voice, SPEED, "en-gb")
        name = f"n{len(LINES):03}.pcm"
        (np.clip(sound, -1, 1) * 32767).astype("<i2").tofile(OUT / name)
        LINES[text] = (name, len(sound) / 24000)
    return LINES[text]


ENGINE = None


def before():
    global ENGINE
    import re

    import numpy as np

    from aurelia.mind import natural
    path = HOME / "emma.bin"
    path.write_bytes(urllib.request.urlopen(natural.SOURCE + NARRATOR[0], timeout=60).read())
    assert path.stat().st_size == NARRATOR[1]
    ENGINE = natural.Synth._load()[0], np.fromfile(path, np.float32).reshape(-1, 1, 256)
    began = time.time()
    for text in re.findall(r'\bask\("([^"]+)"', Path(__file__).read_text(encoding="utf-8")):
        spoken(text)
        spoken(named(text))
    print("NARRATOR", len(LINES), "lines in", round(time.time() - began), "s", flush=True)
    office = Path(os.path.expandvars("%APPDATA%")) / "LibreOffice" / "4" / "user" / "registrymodifications.xcu"
    if not office.is_file():                    # a word processor that was started before: no welcome, no tip of the day
        office.parent.mkdir(parents=True, exist_ok=True)
        item = '<item oor:path="/org.openoffice.{}"><prop oor:name="{}" oor:op="fuse"><value>{}</value></prop></item>'
        office.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" '
                          'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n' + "\n".join(item.format(*one) for one in (
                              ("Office.Common/Misc", "FirstRun", "false"), ("Office.Common/Misc", "ShowTipOfTheDay", "false"), ("Setup/Office", "ooSetupInstCompleted", "true"),
                              ("Setup/Product", "ooSetupLastVersion", "26.8"), ("Setup/Product", "LastTimeDonateShown", "1798000000"), ("Setup/Product", "LastTimeGetInvolvedShown", "1798000000"),
                              ("Office.Common/Save/Document", "WarnAlienFormat", "false"))) + "\n</oor:items>\n", encoding="utf-8")
    from aurelia.mind.voice import WhisperEar   # fetched before the camera runs, as anybody's would be after the first time
    WhisperEar("base.en")


def named(text):
    return text if "Aurelia" in text else f"Aurelia, {text[0].lower() + text[1:] if not text.startswith('I ') else text}"


def since(began, kind):
    return [e for e in map(json.loads, (OUT / "voice.jsonl").read_text(encoding="utf-8").splitlines()) if e["kind"] == kind and e["t"] >= began]


PLACED = r"stand by|This is (?:the )?[A-Z]|hemisphere|cannot tell where|Perhaps "


def ask(text, stay=1.5, most=30, hands=False, until=""):
    """Said to her aloud. When she did not hear it, or did not take it as said to her, it is said once more, with her name.
    After a pause in the talk her name comes first, as one would say it. ``hands``: waits until her hands are done, as well.
    ``until``: what her answer has in it; she is given the time to get to it."""
    import re
    was = where().get("hands", 0)
    last = max((e["t"] for e in since(time.time() - 60, "clip")), default=0)
    for words in ((named(text),) if time.time() - last > 9 else (text, named(text))):
        name, long = spoken(words)
        began = time.time()
        (OUT / "ear.new").write_text(f"{name}\t{words}", encoding="utf-8")
        os.replace(OUT / "ear.new", OUT / "ear.txt")
        ends, got = began + long + 11, []
        while time.time() < ends and not got:
            time.sleep(0.1)
            got = since(began, "heard")
        mark("asked", text=words, heard=[e["text"] for e in got], took=round(time.time() - began - long, 1))
        if any(e["addressed"] for e in got):
            break
        note("missed", text=words)
    if until:
        ends = time.time() + most
        while time.time() < ends and not any(re.search(until, e.get("text", "")) for e in since(began, "clip")):
            time.sleep(0.3)
    hush(most, 5)
    if hands:
        ends = time.time() + 40
        while time.time() < ends and where().get("hands", 0) == was:
            time.sleep(0.2)
        mark("hands", went=where().get("hand went"), moved=where().get("hands", 0) != was)
        hush(most, 1)
    time.sleep(stay)


def windows():
    return {k: v for k, v in where().items() if "/" in k and "#" not in k and isinstance(v, list) and len(v) > 3}


def show(*names, stay=1.6):
    """The hand goes to a window of hers, as one does to read it."""
    for key, v in windows().items():
        if any(n in key or n in str(v[4:]) for n in names):
            move(v[0] + v[2] / 2, v[1] + min(150, v[3] / 2))
            time.sleep(stay)
            return True
    return False


# -- what lies on the desk
MADE_UP = take.MADE_UP
BOX = "background:#fff;margin:18px;padding:30px 44px;border-radius:18px;width:1040px;line-height:1.75"
MAIL = f"""<!doctype html><html><head><meta charset=utf-8><title>Relief convoy 14 - Demo Mail</title></head><body style="margin:0;background:#f6f8fc;color:#202124;font:18px 'Segoe UI'">
<div style="display:flex"><div style="width:260px;padding:28px"><b style="font-size:24px">Demo Mail</b><p style="background:#d3e3fd;border-radius:20px;padding:10px 18px">Inbox</p><p style="padding:0 18px">Sent</p><p style="padding:0 18px">Drafts</p></div>
<div id=body style="{BOX}">{MADE_UP}<h1 id=subject style="font-weight:500;font-size:28px">Relief convoy 14</h1><p style="color:#5f6368"><b style="color:#202124">Olena</b> to me</p>
<p id=m1>Twelve trucks with 84 tonnes of food and generators.</p>
<p id=m2>Departure from Krakow on 2 January 2027 at 06:00, and Lviv the same evening.</p>
<p id=m3>Kyiv on 3 January. <span id=zap>Zaporizhzhia</span> on 4 January, before dark.</p>
<p id=m4>The fuel budget is $48,000. Please check the road and the news before we go.</p><p>Olena</p></div></div>{SPOTS}</body></html>"""
SHEET = f"""<!doctype html><html><head><meta charset=utf-8><title>Driver sheet</title></head><body style="{take.PAPER}"><div style="{BOX};margin:26px auto">{MADE_UP}<h1>Driver sheet, convoy 14</h1>
<p id=s1>The convoy leaves Krakow on 2 January 2027 at 07:30, with a full tank.</p><p id=s2>Fuel budget: $52,000 for twelve trucks.</p><p id=s3>Snow chains, two drivers in each truck.</p></div>{SPOTS}</body></html>"""
REPORT = ((1, "Convoy report"), (0, "This report is made up for the film."), (1, "Plan"), (0, "The convoy leaves on Monday with twelve trucks and 84 tonnes."), (0, "Departure from Krakow, then Lviv, Kyiv and Zaporizhzhia."), (1, "The road ahead"))
MYSTERY = ("sign", "italy", "tree", "city", "pass")
BLIND = []                                      # the eight she has never been shown, in an order drawn when the film starts
LANDS = []                                      # the country each of them was taken in
NAMED = {}                                      # every country she could name, and its code


def pages(key):
    (SITE / "mail.html").write_text(MAIL, encoding="utf-8")
    (SITE / "sheet.html").write_text(SHEET, encoding="utf-8")
    truth = json.loads((HERE / "places" / "truth.json").read_text(encoding="utf-8"))
    for n, name in enumerate(MYSTERY, 1):
        (SITE / f"m{n}.jpg").write_bytes((HERE / "places" / f"{name}.jpg").read_bytes())
    told = json.dumps([truth[n]["told"] for n in MYSTERY], ensure_ascii=False)
    (SITE / "where.html").write_text(f"""<!doctype html><html><head><meta charset=utf-8><title>Photos</title></head><body style="{take.DARK};background:#000;overflow:hidden">
<img id=p style="position:absolute;left:50%;top:0;transform:translateX(-50%)"><div id=t style="position:absolute;left:0;right:0;bottom:24px;text-align:center;font-size:30px;color:#7ef0c8"></div>
<script>const told={told};let n=0;const p=document.getElementById('p'),t=document.getElementById('t');p.onload=()=>{{const s=Math.min(1200/p.naturalWidth,(innerHeight-92)/p.naturalHeight);p.style.width=p.naturalWidth*s+'px';p.style.height=p.naturalHeight*s+'px'}};const go=()=>{{p.src='m'+(n+1)+'.jpg';t.textContent=''}};go();
addEventListener('keydown',e=>{{if(e.key=='r')t.textContent='It was taken here: '+told[n];if(e.key=='n'){{n++;go()}}}})</script>{SPOTS}</body></html>""", encoding="utf-8")
    from aurelia.mind.places import country_name
    unseen = json.loads((HERE / "places" / "blind" / "truth.json").read_text(encoding="utf-8"))
    BLIND[:] = random.sample(sorted(unseen), len(unseen))
    LANDS[:] = [unseen[n]["told"].split(", ")[-1] for n in BLIND]
    print("BLIND", BLIND, LANDS, flush=True)
    from aurelia.mind import deduce
    NAMED.update(deduce._codes())           # name -> code
    for n, name in enumerate(BLIND, 1):
        (SITE / f"u{n}.jpg").write_bytes((HERE / "places" / "blind" / f"{name}.jpg").read_bytes())
        take.CREDITS.append(f"Photo {name}: Mapillary {unseen[name]['mapillary']}, CC BY-SA 4.0")
    named_ = [", ".join(unseen[n]["told"].split(", ")[:-1] + [country_name(unseen[n]["told"].split(", ")[-1])]) for n in BLIND]
    score = """<div id=s style="position:absolute;left:24px;bottom:14px;font:17px Consolas;color:#38e8ff;line-height:1.45"></div><script>let c={y:0,x:0,s:0,g:0,h:0};
addEventListener('keydown',e=>{if(e.key in c){c[e.key]++;document.getElementById('s').innerHTML='STOOD BY: '+c.y+' / '+(c.y+c.x)+' RIGHT'+(c.s?' &nbsp;('+c.s+' NOT STOOD BY)':'')+'<br>FIRST GUESS: '+c.g+' / '+(c.g+c.h)+' RIGHT'}})</script>"""
    page = (SITE / "where.html").read_text(encoding="utf-8").replace(told, json.dumps(named_, ensure_ascii=False)).replace("'m'+(n+1)", "'u'+(n+1)").replace("<title>Photos", "<title>Drawn at random")
    (SITE / "blind.html").write_text(page.replace("</body>", score + "</body>"), encoding="utf-8")
    (SITE / "traffic.html").write_text(f"""<!doctype html><html><head><meta charset=utf-8><title>Video</title></head><body style="{take.DARK};background:#000;overflow:hidden"><video src="traffic.mp4" autoplay muted loop style="width:100vw;height:100vh;object-fit:contain"></video></body></html>""", encoding="utf-8")

    old = take.MAIL
    take.MAIL, take.SHEETS, take.THINGS, take.ALONE = MAIL, {}, (), ()
    keep = {name: (SITE / f"{name}.html").read_text(encoding="utf-8") for name in ("mail", "sheet")}
    served(key)                                 # starts the server, and writes its own pages
    for name, text in keep.items():
        (SITE / f"{name}.html").write_text(text, encoding="utf-8")
    take.MAIL = old


served = take.pages


def desk():
    DESK.mkdir(exist_ok=True)
    take.stage.LINES = REPORT
    take.stage.docx(DESK / "Convoy report.docx")
    print("desktop", [p.name for p in DESK.iterdir()], flush=True)
    return DESK


def pictures():
    return {}


def videos():
    found = take.film("traffic", TRAFFIC)
    if found:
        take.cut(found[0][0], "traffic", *CUT)
        take.CREDITS.append(found[0][1])


TRAFFIC, CUT = ["Road traffic on Stritarjeva street.webm", "Road traffic – cobblestone road.webm"], (0, 40)


def paper(path):
    """A winter night with northern lights over a ridge. Drawn here, so that it is nobody's photo."""
    import ctypes
    import math

    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    W, H = take.stage.W, take.stage.H
    sky = Image.new("RGB", (W, H))
    paint = ImageDraw.Draw(sky)
    for y in range(H):
        f = y / H
        paint.line((0, y, W, y), fill=(int(6 + 14 * f), int(12 + 30 * f), int(30 + 44 * f)))
    lights = Image.new("RGB", (W, H))
    glow = ImageDraw.Draw(lights)
    for band, (tone, high) in enumerate((((40, 230, 150), 250), ((60, 200, 220), 330), ((150, 90, 230), 190))):
        points = [(x, high + 60 * math.sin(x / 230 + band * 2) + 26 * math.sin(x / 71 + band)) for x in range(0, W + 12, 12)]
        glow.line(points, fill=tone, width=46 - 10 * band)
        for x, y in points[::3]:
            glow.line((x, y, x + 10, y - 150 + 40 * math.sin(x / 50)), fill=tuple(c // 2 for c in tone), width=7)
    sky = Image.blend(sky, Image.composite(lights.filter(ImageFilter.GaussianBlur(26)), sky, Image.new("L", (W, H), 150)), .7)
    paint = ImageDraw.Draw(sky)
    stars = random.Random(4)
    for _ in range(260):
        x, y, r = stars.randrange(W), stars.randrange(int(H * .62)), stars.choice((1, 1, 1, 2))
        paint.ellipse((x, y, x + r, y + r), fill=(215, 225, 245))
    for base, tone, tall in ((690, (20, 34, 52), 150), (780, (12, 22, 36), 110)):
        points = [(x, base - tall * (.5 + .5 * math.sin(x / 190 + base)) * (.7 + .3 * math.sin(x / 59))) for x in range(0, W + 8, 8)]
        paint.polygon([(0, H), *points, (W, H)], fill=tone)
    paint.rectangle((0, 900, W, H), fill=(8, 14, 24))
    big, small = ImageFont.truetype("segoeui.ttf", 40), ImageFont.truetype("consola.ttf", 22)
    paint.text((120, 930), "Challenge 4", font=big, fill=(120, 240, 200))
    paint.text((122, 986), "NOBODY TYPES  //  SHE IS SPOKEN TO", font=small, fill=(110, 150, 170))
    sky.save(path, "BMP")
    ctypes.windll.user32.SystemParametersInfoW(20, 0, str(path), 3)


def open_page(name, wait=3.5):
    AT.clear()
    browse(f"http://127.0.0.1:{PORT}/{name}.html", wait)
    ends = time.time() + 12
    while time.time() < ends and not AT:
        time.sleep(0.2)


# -- the scenes
def morning():
    stroll((47, 55), (47, 146), (47, 237), pause=(0.5, 0.8))
    ask("Hello, Aurelia. Are you with me?")
    ask("Scan the screen.", 3.0)
    ask("Clear the windows.", 0.8)
    ask("What time is it in Kyiv?", 0.5)
    ask("And what's the weather in Kyiv?", 2.0)


def mail():
    open_page("mail")
    if "m2" not in AT:
        return mark("no mail")
    rest("cargo", *AT["m1"][:2], 8, then=1.0)
    rest("departure", *AT["m2"][:2], 9, then=2.0)
    ask("Aurelia, how far is Zaporizhzhia from Krakow?", 1.0)
    rest("goal", *AT["zap"][:2], 9, then=2.5)
    ask("Show me the route from Krakow to Zaporizhzhia.", 4.0)


def sheet():
    open_page("sheet")
    if "s1" not in AT:
        return mark("no sheet")
    rest("other time", *AT["s1"][:2], 9, then=3.5)
    rest("other money", *AT["s2"][:2], 9, then=3.0)
    ask("Aurelia, which departure is right?", 2.0)
    ask("Clear the windows.", 0.6)


def news():
    ask("Aurelia, what is the news on the war in Ukraine?", 3.0, 40)
    shot("news-list")
    show("news")
    ask("Research the first story further.", 2.0, 100, until=r"outlets? on this|Expected|Likely|nothing else")
    shot("depth")
    for part in ("latest", "sources", "outlook", "map"):
        show(part, stay=2.4)
    ask("How does this affect the convoy?", 2.5, 50)
    shot("affects")
    ask("What is flying over Warsaw?", 4.0, 40)
    ask("Clear the windows.", 0.6)
    ask("Aurelia, open the second story.", 8.0, 40)
    front()
    keys("win", "up")
    time.sleep(2.5)
    shot("story")
    ask("Aurelia, scroll down.", 2.0, 20, hands=True)
    ask("Close this window.", 2.0, 20, hands=True)


def report():
    ask("Aurelia, minimize this.", 1.0, 20, hands=True)
    keys("win", "d")
    time.sleep(1.2)
    ask("Double-click the convoy report.", 1.0, 30, hands=True)
    time.sleep(18)                              # a word processor that starts for the first time takes its time
    front("SALFRAME", 25)
    time.sleep(2)
    keys("esc")
    for _ in range(3):
        user.keybd_event(0x11, 0, 0, 0)
        wheel(1, 0.2)
        user.keybd_event(0x11, 0, 2, 0)
        time.sleep(0.3)
    shot("report")
    move(940, 560)
    time.sleep(1.5)
    ask("Aurelia, replace Monday with Saturday.", 1.5, 40, hands=True)
    shot("replaced")
    ask("Make departure bold.", 1.5, 40, hands=True)
    ask("Go to the end.", 1.0, 30, hands=True)
    ask("Now write that up.", 3.0, 60, hands=True)
    shot("written")
    ask("Take dictation.", 0.5, 20)
    ask("New paragraph. All drivers have confirmed. We leave before dawn.", 1.5, 20, hands=True)
    ask("Stop dictation.", 0.8, 20)
    ask("Save this.", 1.5, 30, hands=True)
    shot("saved")


def goodbye():
    ask("Aurelia, what did you do?", 2.0, 50)
    ask("How do you feel about all this?", 1.0)
    ask("Thank you, Aurelia.", 2.0)


def deduction():
    open_page("where", 4)
    move(960, 520)
    questions = {1: "Where was this taken?", 2: "Where was this one taken?", 3: "And this one?", 4: "What about this one?", 5: "And this one?"}
    for n in range(1, len(MYSTERY) + 1):
        spot = (random.randint(800, 1080), random.randint(380, 560))
        rest(f"photo {n}", *spot, 7, then=0.5)
        ask(questions[n].removeprefix("Aurelia, ").capitalize() if False else questions[n], 2.5, 130 if n == 1 else 90, until=r"The spot|The camera looked" if n == 1 else PLACED)
        shot(f"where{n}")
        show("where", stay=2.5)
        if n == 1:
            reasoning()
        if n == 3:
            ask("How do you know?", 1.5, 40)
        keys("r")
        time.sleep(2.6)
        shot(f"told{n}")
        ask("Clear the windows.", 0.6) if n in (1, 3) else None
        keys("n") if n < len(MYSTERY) else None
        time.sleep(1.2)
    mark("asked about", questions=questions)


def reasoning():
    """Her steps on the picture, and then the place itself, on a globe that she has to get first."""
    ask("Show me your reasoning.", 1.5, 50)
    shot("reasoning")
    show("How I worked", "steps", stay=3.0)
    show("gave it away", "clues", stay=3.0)
    move(1440, 520)                             # to the sign, where her box with a number is
    time.sleep(2.5)
    from aurelia.mind import globe
    began = time.time()
    ask("Aurelia, show it on the globe.", 1.0, 30)
    while time.time() - began < 600 and not any(globe.answers(port) for port in globe.PORTS):
        time.sleep(2)                           # she fetches it, which takes minutes the first time; the film is cut there
    mark("globe", up=any(globe.answers(port) for port in globe.PORTS), after=round(time.time() - began))
    hush(60, 6)
    keys("win", "up")                           # its window comes up small: made as large as the screen, as one would
    time.sleep(30)                              # a globe drawn without a graphics card takes its time
    shot("globe")
    move(900, 500)
    wheel(-2, 0.5)
    time.sleep(6)
    shot("globe-near")
    ask("Aurelia, what does the globe say about this place?", 2.5, 40)
    ask("Add the globe to Consilium.", 1.5, 40)
    ask("Clear the windows.", 0.6)
    keys("ctrl", "w")                           # the globe's tab; the photos are behind it
    time.sleep(1.5)
    front()


def judged(said, truth):
    """What she stood by and what she guessed, read off her own words. Gives (stood by, whether that was right or None when
    she stood by nothing narrower than half the world, country guessed first, whether that was right)."""
    import re

    from aurelia.mind import deduce
    stood, right = "", None
    if (m := re.search(r"([^.]+?): that much I stand by", said)):
        stood = m[1].strip()
        lands = next((set(codes.split()) for name, codes in deduce.PARTS if name.lower() == stood.lower()), None) or {NAMED[n] for n in re.split(r" or ", stood) if n in NAMED} or {NAMED.get(stood.removeprefix("The "), "")}
        right = truth in lands
    elif "I stand by no more than" not in said and (m := next((m for m in re.finditer(r"This is (?:the )?([^,.]+)", said) if m[1].strip() in NAMED or "The " + m[1].strip() in NAMED), None)):
        stood = m[1].strip()
        right = NAMED.get(stood, NAMED.get("The " + stood, "")) == truth
    spots = sorted((said.find(name), name) for name in NAMED if re.search(rf"\b{re.escape(name)}\b", said))
    guess = next((name for at, name in spots if not stood or " or " not in stood or at > said.find("stand by")), spots[0][1] if spots else "")
    return stood, right, guess, bool(guess) and NAMED[guess] == truth


def blind():
    """Eight photos she has never been shown, in an order drawn when the film started. After each answer the page shows where
    it was taken, and keeps two scores: whether what she stood by was true, and whether her first guess of the country was."""
    open_page("blind", 4)
    tally = {"y": 0, "x": 0, "s": 0, "g": 0, "h": 0}
    for n in range(1, len(BLIND) + 1):
        rest(f"unseen {n}", random.randint(800, 1080), random.randint(380, 560), 7, then=0.5)
        asked = time.time()
        ask("Where was this taken?" if n in (1, 5) else "And this one?", 2.0, 100, until=PLACED)
        said = " ".join(e.get("text", "") for e in since(asked, "clip"))
        stood, right, guess, fits = judged(said, LANDS[n - 1])
        mark("blind", n=n, photo=BLIND[n - 1], truth=LANDS[n - 1], stood=stood, right=right, guess=guess, fits=fits, said=said[:400])
        shot(f"blind{n}")
        if n in (1, 4):
            show("How I worked", "steps", stay=2.5)
        keys("r")
        time.sleep(1.2)
        for key in ("s" if right is None else "y" if right else "x", "g" if fits else "h"):
            tally[key] += 1
            keys(key)
            time.sleep(0.4)
        time.sleep(2.0)
        shot(f"blind-told{n}")
        ask("Clear the windows.", 0.5) if n % 2 == 0 else None
        keys("n") if n < len(BLIND) else None
        time.sleep(1.2)
    mark("blind score", **tally)
    if tally["y"] + tally["x"]:
        ask(f"Aurelia, you got {tally['y']} out of {tally['y'] + tally['x']} right.", 1.5, 30)


def traffic():
    AT.clear()
    browse(f"http://127.0.0.1:{PORT}/traffic.html", 4)
    keys("f11")
    time.sleep(2.0)
    move(960, 540)
    rest("video", 960, 540, 12, then=6.0)
    shot("traffic")
    take.chase("car|van|truck|bus")
    ask("Aurelia, lock on to the white van.", 5.0)
    shot("locked")
    ask("Let go.", 1.0)
    ask("How many cars went by?", 2.0)
    ask("Aurelia, scan the screen.", 3.0)
    ask("Clear the windows.", 0.8)
    keys("f11")
    time.sleep(1.0)


take.PARTS = {"a": [morning, mail, sheet, news, report, goodbye], "b": [deduction], "c": [blind, traffic]}
take.SCENES = [scene for part in take.PARTS.values() for scene in part]
take.pictures, take.videos, take.pages, take.before = pictures, videos, pages, before
take.stage.desktop = desk
take.shut = lambda: (keys("ctrl", "shift", "w"), time.sleep(1.5))     # the hand closes the browser; nothing is typed to her
take.stage.wallpaper = paper
take.LISTEN = "open"
take.NEEDS_VIDEO, take.NEEDS_WRITER = {"c", "traffic"}, {"a", "report"}
take.SHUT = {"deduction", "blind", "traffic"}

if __name__ == "__main__":
    os.environ["FILM_EAR"] = "1"
    take.main()
