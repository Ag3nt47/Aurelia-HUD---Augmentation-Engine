"""The seventh film, what she gathers and how she ties it together: nobody speaks to her and nobody types. Videos and photos are on the screen, a hand moves the mouse
over them, and what Aurelia marks, looks up, opens and takes down again is her own doing.

    python tests/windows/film/silent.py OUT [a|b|c|scene ...]

The hand is written here: where it rests, and which of her buttons it presses. Which signs she reads in a street, what
the map knows of them and what is in the news about the town is whatever it is on the day of the film."""

import ctypes
import math
import os
import random
import re
import time
from ctypes import wintypes

import take
from take import AT, CREDITS, PORT, SITE, _reach, at, browse, click, front, hush, keys, mark, move, note, rest, tell, shot, stroll, under, user, where

# name -> the file on Wikimedia Commons, where the piece that is shown begins, how long it is, and the title of the page it
# plays on. The town is in the title, as it is in the title of a video on any site: she is given nothing else.
LYON = "20200319 - Patrice Pierart - Confinement Lyon – De Bellecour à Hôtel de Ville en trottinette.webm"
LUKLA = "Lukla Airport Nepal Take-off and Landing in HD.ogv"
VIDEOS = {
    "berlin": ("Strassenbahn in Berlin - Villamos - trams- street car - light rail - VBB - Tramway.webm", 0, 64, "Trams in Berlin, Germany - Video"),
    "crossing": ("Strassenbahn in Berlin - Villamos - trams- street car - light rail - VBB - Tramway.webm", 62, 60, "Trams in Berlin, Germany - Video"),
    "lyon": (LYON, 20, 125, "By scooter through Lyon, France - Video"),
    "hanoi": ("Train street 20220807 120538.webm", 0, 72, "Train street in Hanoi, Vietnam - Video"),
    "vancouver": ("Walking in Downtown, Vancouver during coronavirus pandemic.webm", 0, 126, "Walking downtown Vancouver, Canada - Video"),
    "lukla": (LUKLA, 20, 200, "Lukla airport, Nepal - Video"),
    "prague": ("Praha, Zvonařka, tram č. 22 couvá.ogv", 0, 48, "Trams in Prague, Czechia - Video"),
    "ferry": ("Viking XPRS Helsinki Harbor 5 May 2016.webm", 0, 33, "Ferry in Helsinki harbour, Finland - Video"),
    "steam": ("Locomotiva chegando na Estação ferroviária-Locomotive arriving at Station train in Brazil.webm", 30, 66, "Steam locomotive arriving at a station, Brazil - Video"),
    "rally": ("The Statesman Vintage & Classic Car Rally - Eastern Command Sports Stadium - Fort William - Kolkata 2013-01-13 3157.ogv", 0, 66, "Vintage car rally in Kolkata, India - Video"),
    "motorway": ("Motorway A40 - on bridge above the traffic.webm", 0, 25, "Motorway A40 from a bridge - Video"),
    "rotor": (LUKLA, 370, 50, "Helicopter at Lukla airport, Nepal - Video"),
    "cargo": ("Plane Spotting China airlines Cargo 747-400 B-2425 CK262 takeoff and landing (Typhoon delayed).webm", 3, 91, "Cargo plane at Taoyuan airport, Taiwan - Video"),
    "taxi": ("Wikipedia Times Square Billboard 17.webm", 0, 30, "Times Square, New York - Video"),
    "times": ("Wikipedia Times Square Billboard 22.webm", 0, 22, "Broadway, New York - Video"),
    "london": ("Bus Street View London 3 2013-07-02.ogv", 0, 60, "From the top of a bus in London, England - Video"),
    "budapest": ("Urbos 3 in Budapest (video with trip).webm", 150, 54, "Trams in Budapest, Hungary - Video"),
}
#: The tenth film: places that were in none before.
VIDEOS |= {
    "brighton": ("B&H Buses, Western Road, Brighton 2010.webm", 0, 72, "Buses in Brighton, England - Video"),
    "brno": ("Brno, přehlídka 150 let MHD.webm", 0, 100, "Tram parade in Brno, Czechia - Video"),
    "coastguard": ("PCG Bo-105 Helicopter Capability Demonstration - Take Off and Landing.webm", 0, 66, "Coast guard helicopter, Philippines - Video"),
    "helsingborg": ("026 Bilar kör av färja i Hör, 28 sek .webm", 0, 28, "Ferry in Helsingborg, Sweden - Video"),
    "ljubljana": ("Busse in Ljubljana, SLO (2020) - LPP Ljubljana.webm", 20, 88, "City buses in Ljubljana, Slovenia - Video"),
    "madrid": ("Calle preciados.ogv", 0, 19, "Shopping street in Madrid, Spain - Video"),
}
#: Taken as large as there is, for the small print; and the piece of a tall picture that is shown.
FINE = {"cargo": "fps=24,scale=1920:-2", "taxi": "fps=24,crop=iw:iw*1360/1080:0:iw*500/1080,scale=-2:1080", "times": "fps=24,crop=iw:iw*1360/1080:0:iw*500/1080,scale=-2:1080"}
FINE |= {name: "fps=24,scale=1920:-2" for name in ("brno", "coastguard", "helsingborg", "ljubljana")}
TALL = {"taxi", "times"}
#: The computer that films has no graphics card and draws, records and plays the video on four cores besides: there a street goes by
#: at half its speed, and the film is cut at twice that. Whoever shows the film has to say so.
#: Where a video is halted for her to catch up: seconds into the clip, with the vehicle well in view.
HALTS = {"prague": (29.0,), "ferry": (25.7,), "steam": (37.0, 43.5), "rally": (31.5, 58.0), "motorway": (14.6, 22.4),
         "cargo": (2.4, 85.5), "taxi": (10.0, 24.6), "times": (4.0,), "london": (31.0,), "budapest": (43.0,)}
HALF = {"prague", "ferry", "steam", "rally", "motorway", "berlin", "crossing", "lyon", "hanoi", "vancouver", "cargo", "taxi", "times", "london", "budapest"}
HALTS |= {"brighton": (22.0, 42.0), "brno": (12.0, 69.0), "coastguard": (7.0, 15.5), "helsingborg": (12.2,), "ljubljana": (29.8, 78.5), "madrid": (7.0,)}
HALF |= {"brighton", "brno", "coastguard", "helsingborg", "ljubljana", "madrid"}
# Photos, by their titles on Commons. On the page each is "p1.jpg" under the title "Photo": pixels only.
PHOTOS = {"apron": "Ural Airbus A321 VQ-BKG Ben Gurion 2019 (01)", "stairs": "QantasLink Boeing 717 Port Hedland 2012 (1)"}
NUMBER = {name: n for n, name in enumerate(PHOTOS, 1)}
GLOBE = []                                      # the globe that was started before the camera ran
TOWNS = {"g": ("Berlin",), "v": ("Taoyuan",), "z": ("Helsingborg",)}           # the globe has a take of its own
SPOT = {"Lukla": (27.6869, 86.7298), "Taoyuan": (25.0777, 121.2328)}   # no town in her own table: in the film she asks the map for it
#: Which translators and readers a take needs: on anybody's computer she fetches them when the first such sign comes by.
ALSO = {"a": "translate_de reader_latin", "b": "translate_romance translate_vi reader_latin", "q": "translate_ru translate_romance reader_latin", "r": "translate_hu translate_romance reader_latin", "u": "translate_zh reader_latin", "v": "reader_latin", "n": "reader_latin", "k": "reader_latin", "m": "reader_latin", "c": "reader_latin", "d": "reader_latin", "e": "reader_latin", "g": "reader_latin", "h": "translate_de reader_latin"}
ALSO |= {"w": "reader_latin", "x": "translate_cs reader_latin", "y": "reader_latin", "z": "reader_latin", "s": "reader_latin", "t": "translate_romance reader_latin"}


def pictures():
    for name, title in PHOTOS.items():
        take.titled(f"p{NUMBER[name]}", title)
    return {}


IN = {"n": ("prague",), "k": ("ferry", "steam"), "m": ("rally", "motorway"), "a": ("berlin",), "b": ("hanoi",), "d": ("vancouver",), "e": ("lukla",), "g": ("rotor", "crossing"), "h": ("crossing",),
      "q": ("taxi", "times"), "r": ("london", "budapest"), "u": ("cargo",), "v": ("cargo",),
      "w": ("brighton",), "x": ("brno",), "y": ("coastguard",), "z": ("helsingborg",), "s": ("ljubljana",), "t": ("madrid",)}


def videos():
    import sys
    wanted = [name for part, names in IN.items() for name in names if not sys.argv[2:] or part in sys.argv[2:]]
    for name, (title, start, long, _) in VIDEOS.items():
        if name not in wanted:
            continue
        found = []
        for attempt in range(4):                # seven takes ask the same archive at once: one that is turned away asks again
            found = take.film(name, [title], 2000 if name in FINE else 800)
            if found:
                break
            print("FILM none", name, attempt, flush=True)
            time.sleep(25 + 20 * attempt)
        if found:
            take.cut(found[0][0], name, start, long, FINE.get(name, "scale=1280:-2"))
            CREDITS.append(found[0][1])
            found[0][0].unlink()                # the whole of it is not needed again


def pages(key):
    for name, (_, _, _, title) in VIDEOS.items():
        (SITE / f"{name}.html").write_text(f"""<!doctype html><html><head><meta charset=utf-8><title>{title}</title></head><body style="{take.DARK};background:#000;overflow:hidden">
<video src="{name}.mp4" autoplay muted loop onplaying="this.playbackRate={0.5 if name in HALF else 1}" style="width:100vw;height:100vh;object-fit:{"contain" if name in TALL else "cover"}"></video><script>addEventListener("keydown",e=>{{if(e.key==" "){{if(v.paused)v.play();else if(at.length)want=true;else v.pause()}}}});const v=document.querySelector("video"),at={list(HALTS.get(name, ()))};let want=false;setInterval(()=>{{const n=at.findIndex(t=>Math.abs(v.currentTime-t)<.15);if(want&&n>=0){{want=false;at.splice(n,1);v.pause()}}}},40)</script></body></html>""", encoding="utf-8")
    take.MAIL, take.SHEETS, take.THINGS, take.ALONE = "<title>-</title>", {}, (), tuple(f"p{n}" for n in NUMBER.values())
    served(key)                                 # starts the server, and writes a page for each photo


served = take.pages


def before():
    """The globe is on this computer and has been looked at once, as it would be on anybody's after the first time."""
    from aurelia.mind import globe
    from aurelia.mind.places import look_up
    import sys
    if sys.argv[2:] and not {"g", "v", "z"} & set(sys.argv[2:]):
        return                                  # the globe is in one take only: drawn without a graphics card it is all a test computer can carry
    take.stage.resize()
    take.stage.quiet_browser()
    global TOWNS
    TOWNS = [town for part, towns in TOWNS.items() for town in towns if not sys.argv[2:] or part in sys.argv[2:]]
    began = time.time()
    try:
        globe.install(lambda step: print(f"GLOBE {time.time() - began:5.0f} s getting {step}", flush=True))
        mine = globe.Globe()
        port = mine.start()
        GLOBE.append(mine)
        print(f"GLOBE on port {port} after {time.time() - began:.0f} s; {mine.warm()} pieces of its page asked for", flush=True)
        for town in TOWNS:
            from aurelia.mind.places import Place
            place = Place(town, "", lat=SPOT[town][0], lon=SPOT[town][1]) if town in SPOT else look_up(town)
            if place is None:
                continue
            os.startfile(mine.view(place.lat, place.lon, None, place.name, 9000.0))     # the way she opens it: in the browser this computer uses
            time.sleep(12)
            for _ in range(3):                  # shown larger, the globe draws fewer points: 150 percent is less than half the work,
                keys("ctrl", "plus")            # and the browser keeps that for this address
                time.sleep(0.6)
            time.sleep(70)                      # drawn without a graphics card, the first time
            click_at(358, 726)                  # "Not now" on the notice about its stories, which a first visit brings up
            time.sleep(2)
            shot(f"globe-before-{town.lower()}")
            keys("ctrl", "w")
            time.sleep(2)
    except Exception as error:                  # no globe: the film goes on without that scene
        print("GLOBE failed", repr(error)[:300], flush=True)


# -- the hand
def play(name, wait=4):
    """A video over the whole screen."""
    if not (SITE / f"{name}.mp4").is_file():
        mark("no video", name=name)
        return False
    move(1500, 880, 0.4)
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
            time.sleep(1.0)
            return True
        front()
        time.sleep(1.5)
    return True


def until(test, most, each=0.25):
    ends = time.time() + most
    while time.time() < ends:
        got = test()
        if got:
            return got
        time.sleep(each)
    return test()


def up(story, part=""):
    """Whether a window of hers is up: by its story, and its part if one is named."""
    return [k for k in where() if "/" in k and "#" not in k and k.startswith(story) and (not part or k.endswith("/" + part))]


def watched(name, most=30):
    """The hand comes to rest on the video, and she takes it up: brackets on what moves, and the first signs read."""
    move(960 + random.randint(-60, 60), 620 + random.randint(-30, 30))
    began = time.time()
    got = until(lambda: where().get("following") or where().get("signs"), most)
    mark("watched", name=name, after=round(time.time() - began, 1), following=where().get("following"), signs=[s[1] for s in where().get("signs") or []])
    return bool(got)


def things(wanted, least=50):
    return [t for t in where().get("things") or [] if re.search(wanted, t[0], re.I) and t[3] > least and 80 < t[1] < 1840 and 80 < t[2] < 1000]


def along(wanted, long=3.0, least=50, most=9.0, read=2.5):
    """On to something that moves, along with it for a while, and off it again: the reticle locks on, holds and lets go.
    While it is still in the picture the hand stays for what she brings up about it, and for that to be read."""
    near = until(lambda: things(wanted, least), 8)
    if not near:
        return mark("nothing to go along with", wanted=wanted, there=[t[0] for t in where().get("things") or []][:8])
    it = max(near, key=lambda t: t[3])
    mark("along", it=it[:4])
    move(it[1], it[2], 0.6)
    note("hand", on=True)
    began = seen = time.time()
    ends, told = began + long, None
    while time.time() < ends:
        now = [t for t in things(wanted, 30) if math.hypot(t[1] - it[1], t[2] - it[2]) < 1.4 * max(80, t[3])]
        if now:
            it, seen = min(now, key=lambda t: math.hypot(t[1] - it[1], t[2] - it[2])), time.time()
            x, y = at()
            if math.hypot(it[1] - x, it[2] - y) > 14:
                _reach(x, y, it[1], it[2], 0.28, 0.0)
        about = [k for k in where() if "/" in k and "#" not in k and "track" in k]
        if about and told is None:
            told, ends = time.time() - began, max(ends, time.time() + read)
        elif told is None and time.time() - seen < 1.2 and time.time() - began < most:
            ends = max(ends, time.time() + 0.3)             # it is still there, and she is still on it
        time.sleep(0.12)
    mark("along over", it=it[0], named=bool(told), after=told and round(told, 1), stayed=round(time.time() - began, 1))
    note("hand", on=False)
    return it


def off(spots=((1180, 150), (760, 170), (1420, 210))):
    """Off whatever it was on, into the sky, where nothing is."""
    free = [s for s in spots if not take.under(*s)] or list(spots)
    move(*random.choice(free))
    time.sleep(random.uniform(0.6, 1.0))


def sign(most=14.0, stay=9.0):
    """On to a sign she has read, and stays: she takes that one, looks it up, shows what stands behind it and reads down
    the card. Then off it, and what was up about it goes."""
    def readable():
        return [s for s in where().get("signs") or [] if s[0] == "sign" and 120 < s[2] < 1800 and 90 < s[3] < 990 and s[4] * s[5] > 900]
    found = until(readable, most)
    if not found:
        return mark("no sign to rest on", read=[s[1] for s in where().get("signs") or []])
    it = max(found, key=lambda s: s[4] * s[5])
    name = it[1]
    began = time.time()
    while time.time() - began < stay + 8:
        now = next((s for s in where().get("signs") or [] if s[1] == name), None)
        if now is None:
            break
        x, y = now[2] + now[4] / 2, now[3] + now[5] / 2
        px, py = at()
        if math.hypot(x - px, y - py) > 10:
            move(x, y, 0.45) if time.time() - began < 0.8 else _reach(px, py, x, y, 0.25, 0.0)
        if time.time() - began > stay and up("aurelia-video-sign"):
            break
        time.sleep(0.15)
    if not up("aurelia-video-sign"):            # the camera walked past it: what she asked about it still comes
        until(lambda: up("aurelia-video-sign"), 9)
    mark("sign", text=name, held=[s[1] for s in where().get("signs") or [] if s[6]], card=up("aurelia-video-sign"), after=round(time.time() - began, 1))
    shot(f"sign-{re.sub(r'[^a-z0-9]', '', name.lower())[:16]}")
    time.sleep(4.0 if up("aurelia-video-sign") else 0.5)        # the card is read down
    off()
    gone = until(lambda: not up("aurelia-video-sign"), 20)
    mark("sign let go", text=name, gone=bool(gone))
    return name


def press(story, part, action, wait=1.2):
    """One of her buttons, pressed with the mouse."""
    key = f"{story}/{part}"
    if not until(lambda: where().get(f"{key}#{action}"), 10):
        return mark("no button", story=story, action=action, up=[k for k in where() if "/" in k][:12])
    for attempt in range(3):
        frame = where().get(key)
        if not frame:
            break
        if frame[3] <= 40:                      # rolled up to its title line: a click on that opens it, as for anybody
            move(frame[0] + frame[2] * 0.4, frame[1] + frame[3] / 2)
            time.sleep(0.35)
            click()
            until(lambda: (where().get(key) or [0, 0, 0, 0])[3] > 40, 4)
        last, ends = None, time.time() + 4      # her windows settle into their column first: the button is pressed where it stands
        while time.time() < ends:
            now = where().get(f"{key}#{action}")
            if now and now == last:
                break
            last = now
            time.sleep(0.35)
        if not last:
            continue
        move(last[0], last[1])
        time.sleep(0.45)
        now, frame = where().get(f"{key}#{action}"), where().get(key) or [0, 0, 0, 0]
        if not now or abs(now[0] - last[0]) > 4 or abs(now[1] - last[1]) > 4 or frame[3] <= 40:
            continue                            # it moved while the hand was on its way
        click()
        if until(lambda: (where().get("chosen") or {}).get(key) == action, 2.5):
            mark("pressed", story=story, action=action, tries=attempt + 1)
            time.sleep(wait)
            return True
        mark("press missed", story=story, action=action, at=now, frame=frame, over=under(*now))
    return mark("button not pressed", story=story, action=action)


def place(name, most=40):
    """Where the street is: her map of it, what she knows of it, the news from there, and the globe over it."""
    got = until(lambda: up("aurelia-video-place", "map") or up("aurelia-video-place"), most)
    mark("place", name=name, up=up("aurelia-video-place"))
    if not got:
        return False
    time.sleep(3.0)
    for part in ("map", "place", "news", "sky"):
        box = next((where()[k] for k in up("aurelia-video-place", part)), None)
        if box:
            move(box[0] + box[2] * random.uniform(0.35, 0.65), box[1] + box[3] * random.uniform(0.35, 0.6))
            time.sleep(2.2 if part in ("map", "news") else 1.4)
    shot(f"place-{name}")
    return True


def globe_window():
    """The globe's own window, in front or not: she sets it beside the video without taking the keys away from it."""
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def each(handle, _):
        if user.IsWindowVisible(handle) and user.GetWindowTextLengthW(handle):
            title = ctypes.create_unicode_buffer(200)
            user.GetWindowTextW(handle, title, 200)
            if "god's eye view" in title.value.lower().replace("\u2019", "'"):
                found.append(handle)
        return True
    user.EnumWindows(each, 0)
    return found[0] if found else None


def globe_drawn():
    """Whether the globe's window shows land and not its dark start screen or the plain disc before the pictures come:
    a good part of it is lit, and what is lit is not all one shade."""
    import mss
    import numpy
    window = globe_window()
    if window is None:
        return False
    box = wintypes.RECT()
    user.GetWindowRect(window, ctypes.byref(box))
    left, top, wide, tall = max(0, box.left) + 20, max(0, box.top) + 110, box.right - max(0, box.left) - 40, box.bottom - max(0, box.top) - 160
    if wide < 200 or tall < 200:
        return False
    with mss.mss() as eye:
        seen = numpy.asarray(eye.grab({"left": left, "top": top, "width": wide, "height": tall}))[::4, ::4, :3]
    grey = seen.max(axis=2).astype(numpy.int16)
    lit = grey > 70
    return float(lit.mean()) > 0.3 and float(grey[lit].std()) > 22


def globe(name, long=22.0, story="aurelia-video-place", part="go"):
    """The button under her map: the globe, over where the video is. Or the one under a plane's trace: the globe, following that plane."""
    if not GLOBE:
        return mark("no globe")
    if not press(story, part, "globe"):
        return False
    # Each time it opens, the globe loads afresh. Drawn without a graphics card that takes a test computer over a minute:
    # the film waits until land shows where the dark start screen was, and runs the wait fast.
    time.sleep(8.0)
    began = time.time()
    drew = until(globe_drawn, 200)
    mark("globe drawn", drew=bool(drew), after=round(time.time() - began, 1), window=bool(globe_window()))
    if not drew:
        time.sleep(2.0)
        shot(f"globe-{name}")
        return True
    time.sleep(3.0)
    shot(f"globe-{name}")
    # The hand goes over the globe as a person's would: she takes up what it rests on there, as on any picture
    window = globe_window()
    if window is None:
        return True
    box = wintypes.RECT()
    user.GetWindowRect(window, ctypes.byref(box))
    middle = ((box.left + box.right) / 2, (box.top + box.bottom) / 2)
    stroll((middle[0] - 180, middle[1] - 120), (middle[0] + 120, middle[1] + 40), pause=(0.2, 0.4))
    rest(f"globe {name}", middle[0] + 60, middle[1] + 30, 10, then=max(4.0, long - 8.0))
    shot(f"globe-{name}-near")
    off(((1300, 860), (1500, 900)))
    time.sleep(3.0)
    return True


def leave():
    """Out of the video: the browser's window is closed, and all she had up about it goes with it."""
    keys("f11")
    time.sleep(0.8)
    keys("ctrl", "shift", "w")
    time.sleep(1.0)
    move(1300, 700)
    gone = until(lambda: not [k for k in where() if "/" in k and "#" not in k and k.startswith("aurelia-video")], 25)
    mark("left", gone=bool(gone), up=[k for k in where() if "/" in k and "#" not in k][:8])
    time.sleep(1.0)


# -- the scenes
def person(wanted="person|pedestrian|man|woman", least=70, most=45.0, shop=False):
    """On to one person, along with them until she has a snapshot, and then to the window with what they wear: each piece by
    name, and a button for each that finds one like it."""
    near = until(lambda: things(wanted, least), 10)
    if not near:
        return mark("nobody to rest on", there=[t[0] for t in where().get("things") or []][:8])
    it, began = max(near, key=lambda t: t[3]), time.time()
    mark("person", it=it[:4])
    move(it[1], it[2] + 0.2 * it[3], 0.6)
    note("hand", on=True)
    while time.time() - began < 6 and not up("aurelia-video-person"):
        now = [t for t in things(wanted, 30) if math.hypot(t[1] - it[1], t[2] - it[2]) < 1.4 * max(80, t[3])]
        if now:
            it = min(now, key=lambda t: math.hypot(t[1] - it[1], t[2] - it[2]))
            x, y = at()
            if math.hypot(it[1] - x, it[2] + 0.2 * it[3] - y) > 12:
                _reach(x, y, it[1], it[2] + 0.2 * it[3], 0.25, 0.0)
        time.sleep(0.12)
    note("hand", on=False)
    if not up("aurelia-video-person"):
        return mark("person not taken up", things=[t[0] for t in where().get("things") or []][:8])
    mark("person window", after=round(time.time() - began, 1))
    dressed(began, most, shop)
    return True


def dressed(began, most, shop):
    done = until(lambda: up("aurelia-video-person", "do"), most)
    names = [k for k in where() if k.startswith("aurelia-video-person") and "/do#" in k]
    mark("clothes", found=bool(done), after=round(time.time() - began, 1), buttons=len(names))
    time.sleep(1.0)
    shot("clothes")
    box = next((where()[k] for k in up("aurelia-video-person", "seen")), None)
    if box:
        move(box[0] + box[2] * 0.6, box[1] + box[3] * 0.4)
        time.sleep(1.6)
        move(box[0] + box[2] * 0.62, box[1] + box[3] * 0.75, 0.8)
        time.sleep(1.8)
    if shop and names:
        press(names[0].split("/")[0], "do", names[0].split("#")[1], 7.0)
        shot("clothes-shop")
        keys("ctrl", "w")                       # out of the shop, back to the street
        time.sleep(1.5)
    off()


def click_at(x, y):
    move(x, y)
    time.sleep(0.4)
    click()


def hands_off():
    """Nobody at the mouse. A video plays in a window, the pointer is parked on the taskbar, and she takes the video up by
    herself: brackets on what moves, the signs in turn, and one car after another with its window."""
    if not (SITE / "crossing.mp4").is_file():
        mark("no video", name="crossing")
        return
    move(1500, 880, 0.4)
    browse(f"http://127.0.0.1:{PORT}/crossing.html", 4)
    move(300, 1064)                             # on an empty stretch of the taskbar, away from the video, and left there
    mark("parked", at=[300, 1064])
    began = time.time()
    got = until(lambda: where().get("hands_off") and where().get("following"), 45)
    mark("hands off", found=bool(got), after=round(time.time() - began, 1), following=where().get("following"))
    shot("hands-off")
    seen, ends, shots = [], time.time() + 70, 0         # at half speed the clip is 120 s long: it is left before it starts over
    while time.time() < ends:
        time.sleep(0.4)
        at = where()
        thing = at.get("thing")
        held = next((t[0] for t in at.get("things") or [] if t[4]), "")
        up = sorted({k.split("/")[0] for k in at if "/" in k and "#" not in k and "track" in k})
        now = (thing, held, bool(up))
        if not seen or seen[-1] != now:
            seen.append(now)
            mark("by herself", thing=thing, held=held, windows=up, signs=[s[1] for s in at.get("signs") or [] if s[6]][:3])
            if thing is not None and up and shots < 3:
                time.sleep(1.2)
                shots += 1
                shot(f"hands-off-{shots}")
    mark("hands off over", things=len({t for t, _, _ in seen if t is not None}), with_windows=len({t for t, _, w in seen if t is not None and w}))
    move(1300, 600)                             # somebody is at the mouse again: on the video, and it goes on as ever
    time.sleep(4.0)
    keys("ctrl", "shift", "w")
    time.sleep(1.0)
    move(1300, 700)
    gone = until(lambda: not [k for k in where() if "/" in k and "#" not in k and k.startswith("aurelia-video")], 25)
    mark("left", gone=bool(gone), up=[k for k in where() if "/" in k and "#" not in k][:8])


def report(name, long=7.0):
    """The button under her map: all she gathered from this video on one board, and what ties it together. Before that the video is
    halted for a while: she goes through the pictures she kept of what went by too fast."""
    keys(" ")
    began, ends = time.time(), time.time() + 200
    time.sleep(4.0)
    while time.time() < ends and where().get("to_read"):
        time.sleep(0.5)
    mark("caught up", name=name, after=round(time.time() - began, 1), left=where().get("to_read"))      # and how long each picture took stands in her log
    keys(" ")
    time.sleep(1.5)
    if not press("aurelia-video-place", "go", "report", 0.6):
        return False
    began = time.time()
    if not until(lambda: up("aurelia-report", "known"), 10):
        return mark("no report", name=name)
    mark("report", name=name, after=round(time.time() - began, 1), up=up("aurelia-report"), board=where().get("board"))
    time.sleep(3.0)
    shot(f"report-{name}")
    for box in (where().get("board"), next((where()[k] for k in up("aurelia-report", "known")), None)):
        if box:
            move(box[0] + box[2] * 0.4, box[1] + box[3] * 0.35)
            time.sleep(long / 3)
            move(box[0] + box[2] * 0.45, box[1] + box[3] * 0.75, 0.8)
            time.sleep(long / 3)
    shot(f"report-{name}-late")
    off()
    return True


TENTH = ("brighton", "brno", "coastguard", "helsingborg", "ljubljana", "madrid")


def all_she_read(name):
    """Everything written that she took down, in one table: to be held against what a person can read in the take."""
    if name in TENTH:                   # nobody asks anything in this film: what she took down is in her record
        return time.sleep(4.0)
    tell("what signs did you see", 1.0)
    if until(lambda: up("aurelia-signs"), 8):
        time.sleep(2.0)
        shot(f"read-{name}")
    time.sleep(5.0)
    if name == "lukla":                 # the plane trace: from the aircraft in the video to where it is now
        mark("trace", up=up("aurelia-trace"))
        shot(f"trace-{name}")
        tell("where is that plane right now", 6.0)
        shot(f"trace-asked-{name}")
    if name != "motorway":
        return
    keys("ctrl", "alt", "m")            # the quick menu: her version, the update button, every setting
    time.sleep(2.5)
    shot(f"menu-{name}")
    time.sleep(2.5)
    shot(f"menu-later-{name}")          # still above her windows, which came up meanwhile
    keys("ctrl", "alt", "m")
    time.sleep(1.0)


def berlin():
    """Trams, cars and shops at a crossing: who drives by, what the signs say in English, and the first report."""
    if not play("berlin"):
        return
    watched("berlin")
    time.sleep(4.0)
    shot("berlin")
    along("tram|streetcar|train|bus", 3.0, 60)
    until(lambda: up("aurelia-vehicle"), 8)
    shot("scan-berlin-0")
    sign()
    place("berlin")
    along("car|van|truck|suv|taxi", 3.0, 40)
    sign(8.0)
    person(least=60)
    along("tram|streetcar|train|bus", 3.0, 60)
    report("berlin", 9.0)
    mark("scan", name="berlin", card=up("aurelia-vehicle"))
    all_she_read("berlin")
    leave()


def lyon():
    """Through the city by scooter: shop after shop, each looked up on the map while the camera is long past it."""
    if not play("lyon"):
        return
    watched("lyon")
    time.sleep(4.0)
    shot("lyon")
    place("lyon")
    for turn in range(3):
        sign(9.0)
        along("car|van|truck|suv|taxi|bus|motorcycle|bicycle", 2.6, 40, 6.0)
        mark("plates", marked=where().get("plates"))
        off()
    report("lyon", 9.0)
    leave()


def hanoi():
    if not play("hanoi"):
        return
    watched("hanoi")
    time.sleep(3.0)
    shot("hanoi")
    along("train|tram|bus", 3.0, 60)
    person(least=110)
    sign(8.0)
    place("hanoi", 25)
    leave()


def vancouver():
    """On foot past the shops: a name on a wall, and what stands behind it."""
    if not play("vancouver"):
        return
    watched("vancouver")
    time.sleep(4.0)
    shot("vancouver")
    sign()
    place("vancouver")
    along("car|van|truck|suv|taxi|bus", 3.0, 45)
    sign(9.0)
    person(least=60)
    sign(9.0)
    report("vancouver", 12.0)
    leave()


def scanned(name, wanted, turns=2, long=6.0):
    """Each vehicle gets its scan at the side: the hand goes on to it, along with it, and reads the card."""
    if not play(name):
        return
    watched(name)
    time.sleep(3.0)
    shot(name)
    for turn in range(turns):
        along(wanted, long, 60, 16.0, 5.0)
        until(lambda: up("aurelia-vehicle"), 6)
        mark("scan", name=name, turn=turn, card=up("aurelia-vehicle"), windows=[k for k in where() if "/" in k and "#" not in k][:20])
        shot(f"scan-{name}-{turn}")
        box = next((where()[k] for k in up("aurelia-vehicle", "steps")), None)
        if box:
            move(box[0] + box[2] * 0.45, box[1] + box[3] * 0.5, 0.7)
            time.sleep(5.0)
            shot(f"scan-{name}-{turn}-later")
        off()
        time.sleep(4.0)
    caught_up(name, wanted)
    all_she_read(name)
    leave()


def stands():
    """Whether the picture in the middle of the screen stands still."""
    import mss
    from PIL import Image, ImageChops, ImageStat
    with mss.mss() as eye:
        seen = []
        for _ in range(5):                      # a quiet corner of a street stands still for a moment as well
            raw = eye.grab({"left": 420, "top": 260, "width": 1050, "height": 560})
            seen.append(Image.frombytes("RGB", raw.size, raw.rgb).resize((210, 112)).convert("L"))
            time.sleep(0.5)
    return all(ImageStat.Stat(ImageChops.difference(seen[0], other)).mean[0] < 0.5 for other in seen[1:])


def caught_up(name, wanted, long=40.0):
    """The video is halted where a person would halt it, with the vehicle well in view, so that she can go through what she kept."""
    for turn in range(max(1, len(HALTS.get(name, ())))):
        keys(" ")
        until(stands, 150)
        mark("halted", name=name, turn=turn)
        time.sleep(1.5)
        near = max(things(wanted, 60), key=lambda t: t[3], default=None)
        if near:
            move(near[1], near[2], 0.9)
        time.sleep(long * 0.6)
        if not up("aurelia-vehicle", "steps"):          # on a busy computer its card can take a while longer
            until(lambda: up("aurelia-vehicle", "steps"), 15)
            time.sleep(4)
        shot(f"halted-{name}-{turn}")
        box = next((where()[k] for k in up("aurelia-vehicle", "steps")), None)
        if box:
            move(box[0] + box[2] * 0.45, box[1] + box[3] * 0.5, 0.7)
        time.sleep(long * 0.4)
        mark("caught up", name=name, turn=turn, card=up("aurelia-vehicle"))
        shot(f"halted-{name}-{turn}-later")
        off()
        keys(" ")
        time.sleep(3.0)


def ferry():
    scanned("ferry", "boat|ship|ferry")


def steam():
    scanned("steam", "train|locomotive|tram|truck", 1)


def rally():
    scanned("rally", "car|truck|vehicle", 2)


def prague():
    scanned("prague", "tram|streetcar|train|bus", 2)


def motorway():
    scanned("motorway", "truck|car|van|bus", 2)


FLIES = "aircraft|airliner|plane|jet|helicopter|glider"


def lukla():
    """The airport in the mountains: each aircraft, its number, whose it is, and where it is now."""
    if not play("lukla"):
        return
    watched("lukla")
    for turn in range(4):
        along(FLIES, 5.0, 70, 14.0, 5.0)
        shot(f"lukla-{turn}")
        off(((300, 860), (1300, 900)))
        time.sleep(3.0)
        if turn == 0:
            place("lukla")
    report("lukla", 8.0)
    all_she_read("lukla")
    leave()


def over_lukla():
    """A helicopter at the same field, and its report."""
    if not play("rotor"):
        return
    watched("rotor")
    time.sleep(4.0)
    shot("rotor")
    along(FLIES, 5.0, 70, 14.0, 5.0)
    off()
    place("rotor")
    report("rotor", 6.0)
    leave()


def city():
    """From the street to the globe, by the button under her map."""
    if not play("crossing"):
        return
    watched("crossing")
    time.sleep(4.0)
    along("tram|train|bus", 3.0, 30)
    off()
    place("crossing")
    globe("berlin", 18.0)
    leave()


def taxi():
    """Times Square: adverts in several languages, taxis, and a bus that carries one more."""
    scanned("taxi", "car|taxi|van|bus|truck|suv", 1)


def times():
    scanned("times", "bus|truck|car|van", 1, 4.0)


def london():
    """A street of small restaurants: each name that hangs there, and what stands behind it."""
    if not play("london"):
        return
    watched("london")
    time.sleep(4.0)
    shot("london")
    sign(20.0)
    place("london")
    sign(10.0)
    caught_up("london", "person")
    person(least=60)
    all_she_read("london")
    leave()


def budapest():
    scanned("budapest", "tram|streetcar|train|bus", 1)


def cargo():
    """A freighter at a distant airport: its number, whose it is, and where it is at this moment."""
    if not play("cargo"):
        return
    watched("cargo")
    time.sleep(2.0)
    caught_up("cargo", FLIES, 85.0)
    shot("trace-cargo")
    along(FLIES, 5.0, 70, 14.0, 5.0)
    off(((300, 860), (1300, 900)))
    place("cargo")
    report("cargo", 8.0)
    all_she_read("cargo")
    leave()


def over_taoyuan():
    """From the freighter to the globe: on to the plane itself where it is in the air just now, else over its airport."""
    if not play("cargo"):
        return
    watched("cargo")
    time.sleep(3.0)
    place("cargo")

    def button():
        return next((key.split("/")[0] for key in where() if key.startswith("aurelia-trace") and key.endswith("/do#globe")), None)
    traced = until(button, 240)
    mark("plane to globe", story=traced, live=bool(up("aurelia-trace", "spot")))
    if not (traced and globe("plane", 20.0, traced, "do")):
        globe("taoyuan", 20.0)
    mark("plane on globe", up=up("aurelia-trace"))
    leave()


def brighton():
    """A shopping street full of buses: each is named after somebody, and carries an advert besides."""
    if not play("brighton"):
        return
    watched("brighton")
    time.sleep(3.0)
    shot("brighton")
    along("bus", 5.0, 60, 14.0, 5.0)
    off()
    place("brighton")
    caught_up("brighton", "bus", 60.0)
    sign(12.0)
    person(least=60)
    all_she_read("brighton")
    leave()


def brno():
    """A hundred and fifty years of trams in one parade: horses, steam, and a number on each."""
    scanned("brno", "tram|streetcar|train|bus|locomotive", 2)


def coastguard():
    """A helicopter: what is written on it, whose it is, and what type."""
    if not play("coastguard"):
        return
    watched("coastguard")
    time.sleep(2.0)
    along(FLIES, 5.0, 70, 14.0, 5.0)
    off(((300, 860), (1300, 900)))
    place("coastguard")
    caught_up("coastguard", FLIES, 60.0)
    shot("coastguard-known")
    report("coastguard", 8.0)
    all_she_read("coastguard")
    leave()


def helsingborg():
    """A ferry: its line, its name, the town behind it, and the globe over the sound it crosses."""
    if not play("helsingborg"):
        return
    watched("helsingborg")
    time.sleep(3.0)
    along("boat|ship|ferry", 5.0, 70, 14.0, 5.0)
    off()
    caught_up("helsingborg", "boat|ship|ferry", 70.0)
    place("helsingborg")
    report("helsingborg", 8.0)
    globe("helsingborg", 20.0)
    leave()


def ljubljana():
    scanned("ljubljana", "bus", 2)


def madrid():
    """People in a shopping street: nobody has a box until the hand rests on one, and then what that one wears."""
    if not play("madrid"):
        return
    watched("madrid")
    time.sleep(3.0)
    shot("madrid")
    person(least=70)
    time.sleep(2.0)
    caught_up("madrid", "person", 30.0)
    person(least=70)
    leave()


def photo(name, wait=4.0):
    move(1560, 980)
    number = NUMBER[name]
    if not (SITE / f"p{number}.jpg").is_file():
        mark("no picture", name=name)
        return None
    AT.clear()
    browse(f"http://127.0.0.1:{PORT}/p{number}.html", wait)
    return until(lambda: AT.get("p"), 15)


def looked(name, box, spots=(), long=11.0, where_taken=False):
    """The hand strolls over a photo and rests on it; then on a few things in it. Her card's own button asks where it was taken."""
    x, y, w, h = box
    stroll((x - 0.3 * w, y - 0.25 * h), (x + 0.28 * w, y + 0.2 * h), pause=(0.2, 0.4))
    rest(name, x, y + 0.04 * h, 15, then=long)
    shot(name)
    for part, across, down in spots:
        rest(f"{name}: {part}", x + across * w, y + down * h, 12, then=4.5)
        shot(f"{name}-{part}")
    if where_taken:
        rest(f"{name} again", x, y + 0.04 * h, 8, then=2.0)
        until(lambda: [k for k in where() if k.startswith("aurelia-found") and k.endswith("/do#where_taken")], 25)
        story = next((k.split("/")[0] for k in where() if k.startswith("aurelia-found") and k.endswith("/do#where_taken")), "")     # the one that has the button
        if story and press(story, "do", "where_taken", 2.0):
            move(x + 0.1 * w, y - 0.1 * h)
            until(lambda: [k for k in where() if "/" in k and ("steps" in k or "clues" in k or "where" in k.split("/")[0])], 60)
            hush(40, 3)
            time.sleep(6.0)
            shot(f"{name}-where")
            for key in [k for k in where() if "/" in k and "#" not in k and any(part in k for part in ("steps", "clues", "map"))][:3]:
                spot = where()[key]
                move(spot[0] + spot[2] * 0.5, spot[1] + spot[3] * 0.45)
                time.sleep(2.2)
        else:
            mark("no where button", name=name, up=[k for k in where() if "/" in k and "#" not in k][:10])


def rested(name, box, across, down, most=45.0, shop=False):
    """On to one person in a photo, and what they wear."""
    x, y, w, h = box
    began = time.time()
    move(x + across * w, y + down * h, 0.8)
    until(lambda: up("aurelia-video-person"), 15)
    mark("person in a photo", name=name, up=up("aurelia-video-person"))
    if up("aurelia-video-person"):
        dressed(began, most, shop)


def apron():
    """An airliner at a gate, with nothing said about where: she reads what is painted and written there, and works out the place."""
    box = photo("apron")
    if box:
        looked("apron", box, (("the airline", 0.0, 0.0), ("the tail", -0.32, -0.12), ("a sign", -0.2, -0.09)), long=9.0, where_taken=True)
    take.shut()


def stairs():
    box = photo("stairs")
    if box:
        looked("stairs", box, (("the airline", 0.0, -0.05), ("the engine", 0.3, 0.04)), long=8.0, where_taken=True)
        rested("stairs", box, 0.19, 0.2)
    take.shut()


# One street to a take: the globe drawn without a graphics card is all the test computer can carry beside the camera.
take.PARTS = {"n": [prague], "k": [ferry, steam], "m": [rally, motorway], "a": [berlin], "b": [hanoi], "c": [apron, stairs], "d": [vancouver], "e": [lukla], "g": [over_lukla, city], "h": [hands_off],
              "q": [taxi, times], "r": [london, budapest], "u": [cargo], "v": [over_taoyuan],
              "w": [brighton], "x": [brno], "y": [coastguard], "z": [helsingborg], "s": [ljubljana], "t": [madrid]}
take.SCENES = [scene for part in take.PARTS.values() for scene in part]
take.pictures, take.videos, take.pages, take.before = pictures, videos, pages, before
take.shut = lambda: (keys("ctrl", "shift", "w"), move(1560, 980), time.sleep(2.5))      # the hand closes the browser; what she had up about it goes by itself
take.NEEDS_VIDEO, take.NEEDS_WRITER = {"n", "prague", "k", "m", "ferry", "steam", "rally", "motorway", "a", "b", "d", "e", "g", "h", "berlin", "lyon", "hanoi", "vancouver", "lukla", "over_lukla", "city", "hands_off",
                                            "q", "r", "u", "v", "taxi", "times", "london", "budapest", "cargo", "over_taoyuan",
                                            "w", "x", "y", "z", "s", "t", "brighton", "brno", "coastguard", "helsingborg", "ljubljana", "madrid"}, set()
take.SHUT = set()
take.EXTRA = ["--streets", "--mute"]            # street maps under her pins; and she says nothing aloud in this one

def how_fast():
    """How quick this computer is, as two takes may be made on very different ones."""
    import platform
    import time
    import numpy as np
    one = np.random.default_rng(1).random((1500, 1500), np.float32)
    began, rounds = time.perf_counter(), 0
    while time.perf_counter() - began < 5:
        one @ one
        rounds += 1
    print(f"SPEED {rounds / (time.perf_counter() - began):.1f} rounds/s on {os.cpu_count()} cores of {platform.processor()}", flush=True)


if __name__ == "__main__":
    import sys
    if any(one.startswith("before") for one in sys.argv[2:]):
        os.environ["FILM_BEFORE"] = "1"
    how_fast()
    os.environ["FILM_ALSO"] = " ".join(also for part, also in ALSO.items() if not sys.argv[2:] or part in sys.argv[2:]) + " reader_fine"
    os.environ.setdefault("FILM_FPS", "24")      # its videos play at half their speed and are shown at the whole: 48 pictures a second are left of 24
    take.main()
