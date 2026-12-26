"""Gets a Windows desktop ready to be filmed: its size, its picture, and a few files on it."""

import ctypes
import math
import os
import random
import subprocess
from ctypes import wintypes
from pathlib import Path

W, H = 1600, 900                    # what the picture is drawn in
SCREEN_W, SCREEN_H = 1920, 1080
NOTE = """Safari

Fly from Boston to Arusha, Tanzania on 5 January 2027.
Camp: Serengeti National Park, 6 to 11 January.
Budget for the camp: $900
Dinner with Priya in Arusha, 5 January 2027 at 19:00.
"""
BUDGET = """Trip budget

Flight: $1,140
Camp in the Serengeti: $1,200
Jeep: $160
Priya checks the numbers by 2 January 2027.
"""


class DEVMODE(ctypes.Structure):
    _fields_ = [("dmDeviceName", wintypes.WCHAR * 32), ("dmSpecVersion", wintypes.WORD), ("dmDriverVersion", wintypes.WORD), ("dmSize", wintypes.WORD),
                ("dmDriverExtra", wintypes.WORD), ("dmFields", wintypes.DWORD), ("dmPosition", wintypes.LONG * 2), ("dmDisplayOrientation", wintypes.DWORD),
                ("dmDisplayFixedOutput", wintypes.DWORD), ("dmColor", wintypes.SHORT), ("dmDuplex", wintypes.SHORT), ("dmYResolution", wintypes.SHORT),
                ("dmTTOption", wintypes.SHORT), ("dmCollate", wintypes.SHORT), ("dmFormName", wintypes.WCHAR * 32), ("dmLogPixels", wintypes.WORD),
                ("dmBitsPerPel", wintypes.DWORD), ("dmPelsWidth", wintypes.DWORD), ("dmPelsHeight", wintypes.DWORD), ("dmDisplayFlags", wintypes.DWORD),
                ("dmDisplayFrequency", wintypes.DWORD), ("rest", wintypes.DWORD * 8)]


def resize() -> None:
    user, mode, sizes, n = ctypes.windll.user32, DEVMODE(), set(), 0
    mode.dmSize = ctypes.sizeof(DEVMODE)
    while user.EnumDisplaySettingsW(None, n, ctypes.byref(mode)):
        sizes.add((mode.dmPelsWidth, mode.dmPelsHeight))
        n += 1
    mode.dmPelsWidth, mode.dmPelsHeight, mode.dmFields = SCREEN_W, SCREEN_H, 0x80000 | 0x100000
    print("screen sizes", sorted(sizes), "->", user.ChangeDisplaySettingsW(ctypes.byref(mode), 0))


def wallpaper(path: Path) -> None:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    rng = random.Random(7)
    sky = Image.new("RGB", (W, H))
    paint = ImageDraw.Draw(sky)
    for y in range(H):
        f = y / H
        paint.line((0, y, W, y), fill=(int(10 + 60 * f * f), int(16 + 30 * f), int(44 + 52 * f)))
    for _ in range(240):
        x, y, s = rng.randrange(W), rng.randrange(int(H * .55)), rng.choice((1, 1, 1, 2))
        paint.ellipse((x, y, x + s, y + s), fill=(170, 190, 225))
    glow = Image.new("RGB", (W, H))
    ImageDraw.Draw(glow).ellipse((1000, 90, 1240, 330), fill=(120, 96, 70))
    sky = Image.blend(sky, Image.composite(glow, sky, Image.new("L", (W, H), 90)).filter(ImageFilter.GaussianBlur(46)), .45)
    paint = ImageDraw.Draw(sky)
    paint.ellipse((1050, 140, 1190, 280), fill=(250, 226, 178))
    for base, tone, tall in ((600, (38, 46, 86), 170), (690, (24, 30, 60), 130)):
        points = [(x, base - tall * (.5 + .5 * math.sin(x / 210 + base)) * (.7 + .3 * math.sin(x / 67))) for x in range(0, W + 8, 8)]
        paint.polygon([(0, H), *points, (W, H)], fill=tone)
    paint.polygon([(620, 610), (770, 330), (920, 610)], fill=(58, 66, 112))
    paint.polygon([(727, 410), (770, 330), (813, 410), (790, 398), (770, 414), (750, 398)], fill=(232, 238, 250))
    red = (214, 62, 44)                 # a torii gate
    for box in ((1010, 470, 1034, 760), (1206, 470, 1230, 760), (984, 520, 1256, 540)):
        paint.rectangle(box, fill=red)
    paint.polygon([(950, 436), (1290, 436), (1272, 470), (968, 470)], fill=red)
    paint.rectangle((0, 760, W, H), fill=(12, 16, 34))
    big, small = ImageFont.truetype("segoeui.ttf", 40), ImageFont.truetype("segoeui.ttf", 24)
    paint.text((560, 690), "Kyoto, Japan", font=big, fill=(240, 244, 252))
    paint.text((562, 742), "35.0116, 135.7681", font=small, fill=(190, 204, 232))
    sky = sky.resize((SCREEN_W, SCREEN_H), Image.LANCZOS)
    moon = path.parent / "moon.jpg"
    if moon.is_file():                  # NASA's photo of the Moon in place of the drawn one
        size = round(180 * SCREEN_W / W)
        photo = Image.open(moon).convert("RGB")
        side = min(photo.size)
        photo = photo.crop(((photo.width - side) // 2, (photo.height - side) // 2, (photo.width + side) // 2, (photo.height + side) // 2)).resize((size, size), Image.LANCZOS)
        mask = Image.new("L", (4 * size, 4 * size))
        ImageDraw.Draw(mask).ellipse((8, 8, 4 * size - 8, 4 * size - 8), fill=255)
        middle = (round(1120 * SCREEN_W / W), round(210 * SCREEN_H / H))
        sky.paste(photo, (middle[0] - size // 2, middle[1] - size // 2), mask.resize((size, size), Image.LANCZOS))
    sky.save(path)
    print("wallpaper", ctypes.windll.user32.SystemParametersInfoW(20, 0, str(path), 3))


def desktop() -> Path:
    folder = Path(os.path.expandvars("%USERPROFILE%")) / "Desktop"
    folder.mkdir(exist_ok=True)
    (folder / "Safari.txt").write_text(NOTE, encoding="utf-8")
    (folder / "Trip budget.txt").write_text(BUDGET, encoding="utf-8")
    (folder / "Photos").mkdir(exist_ok=True)
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x1000, None, None)
    print("desktop", [p.name for p in folder.iterdir()], [p.name for p in Path(os.environ["PUBLIC"], "Desktop").iterdir()])
    return folder


def no_adverts() -> None:
    """An advert over the whole page, as one take had it, is nobody's news. For this throwaway computer alone."""
    hosts = Path(os.environ["SystemRoot"], "System32", "drivers", "etc", "hosts")
    names = ("pagead2.googlesyndication.com", "securepubads.g.doubleclick.net", "googleads.g.doubleclick.net", "tpc.googlesyndication.com", "www.googletagservices.com", "ad.doubleclick.net", "c.amazon-adsystem.com")
    try:
        with hosts.open("a", encoding="ascii") as out:
            out.write("\n" + "".join(f"0.0.0.0 {name}\n" for name in names))
    except OSError as error:
        print("adverts stay:", error)


def quiet_browser() -> None:
    """Edge greets whoever starts it first with three pages about itself."""
    import winreg
    with winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Policies\Microsoft\Edge") as key:
        for name in ("HideFirstRunExperience",):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)


def ready() -> Path:
    resize()
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    wallpaper(Path(os.environ["TEMP"]) / "aurelia-wallpaper.bmp")
    quiet_browser()
    folder = desktop()
    user = ctypes.windll.user32
    console = ctypes.windll.kernel32.GetConsoleWindow()
    print("build", subprocess.run("ver", shell=True, capture_output=True, text=True).stdout.strip(), "console", console)
    user.SystemParametersInfoW(0x1043, 0, ctypes.c_void_p(1), 0)        # animations on, as most people have them
    for a in (0x5B, 0x44):                                               # Win+D
        user.keybd_event(a, 0, 0, 0)
    for a in (0x44, 0x5B):
        user.keybd_event(a, 0, 2, 0)
    return folder
