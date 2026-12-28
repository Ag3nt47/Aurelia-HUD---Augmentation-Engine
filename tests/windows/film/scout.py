"""Looks at pages the film wants to use, on the computer it is filmed on, and sends back what they look like:
python tests/windows/film/scout.py OUT

Nothing of Aurelia runs here. It tells whether a page comes at all there, and what its pixels are."""

import sys
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent)]
import take  # noqa: E402
from take import OUT, browse, click, drag, keys, mark, move, send, shut, wheel  # noqa: E402


def see(name, box=None):
    import mss
    from PIL import Image
    with mss.mss() as eye:
        raw = eye.grab(eye.monitors[1])
    whole = Image.frombytes("RGB", raw.size, raw.rgb)
    whole.save(OUT / f"{name}.jpg", quality=88)
    send(OUT / f"{name}.jpg", f"{name}.jpg")
    if box:
        whole.crop(box).save(OUT / f"{name}.png")
        send(OUT / f"{name}.png", f"{name}.png")
    spots = [(x, y) for y in range(200, 1000, 160) for x in range(200, 1800, 200)]
    told = []
    for x, y in spots:
        for t in take.around(x, y)[:3]:
            told.append((t.kind, t.label[:40], [round(v) for v in t.rect]))
    print("SEEN", name, sorted(set(map(str, told)))[:40], flush=True)


def address():
    for t in take.around(700, 62):
        if t.kind == "field":
            return t.text or t.label
    return ""


def main():
    import stage
    stage.ready()
    time.sleep(2)
    browse("https://www.chiark.greenend.org.uk/~sgtatham/puzzles/js/mines.html", 12)
    see("mines0", (300, 100, 1620, 1000))
    for spot in ((960, 420), (900, 380)):
        move(*spot)
        click()
        time.sleep(1.5)
    see("mines1", (300, 100, 1620, 1000))
    wheel(-3)
    time.sleep(1)
    see("mines2")
    shut()
    for name, url in (("maps0", "https://www.google.com/maps/@-13.1631,-72.5450,15z?hl=en"), ("maps1", "https://www.google.com/maps/@48.8584,2.2945,17z/data=!3m1!1e3?hl=en")):
        browse(url, 16)
        see(name)
        print("ADDRESS", name, address(), flush=True)
        move(960, 600)
        drag(700, 450, 1.2)
        time.sleep(4)
        wheel(2, 0.4)
        time.sleep(5)
        see(name + "b")
        print("ADDRESS", name + "b", address(), flush=True)
        shut()
    browse("https://earth.google.com/web/@-13.1631,-72.5450,2400a,3000d,35y,0h,45t,0r", 4)
    move(960, 1052)
    time.sleep(24)
    for _ in range(3):
        keys("esc")
        time.sleep(1.2)
    see("earth0")
    print("ADDRESS earth0", address(), flush=True)
    move(960, 600)
    drag(700, 450, 1.4)
    time.sleep(6)
    see("earth1")
    print("ADDRESS earth1", address(), flush=True)
    shut()
    browse("https://www.openstreetmap.org/#map=15/-13.1631/-72.5450", 12)
    see("osm0")
    print("ADDRESS osm0", address(), flush=True)
    shut()
    mark("end")


if __name__ == "__main__":
    main()
