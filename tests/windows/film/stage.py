"""Gets a Windows desktop ready to be filmed: its size, its picture, and the files that lie on it."""

import ctypes
import math
import os
import random
import subprocess
from ctypes import wintypes
from pathlib import Path

W, H = 1600, 900                    # what the picture is drawn in
SCREEN_W, SCREEN_H = 1920, 1080
NOTE = """Trip to Peru

Fly from Denver to Lima, Peru on 14 May 2027.
Hostel: Cusco, 15 to 19 May.
Budget for the hostel: $350
Dinner with Mateo in Lima, 14 May 2027 at 19:30.
"""
BUDGET = """Peru costs

Flight: $780
Hostel in Cusco: $520
Train to Machu Picchu: $140
Mateo checks the numbers by 1 May 2027.
"""
DOCX = {"[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                               '<Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" '
                       'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'}
LINES = ((1, "Machu Picchu in May: research notes"), (0, "Mateo lands in Lima on 14 May 2027 at 06:40. The flight on to Cusco takes 85 minutes and costs about $120."),
         (0, "The train from Ollantaytambo leaves at 07:45. Is the 09:15 one still running in May?"), (1, "Altitude"), (0, "Cusco is at 3,400 m. Plan two easy days before the climb."),
         (1, "Money"), (0, "Budget for the hostel: $350. Entry to the site costs $62 a person."),
         (0, "TODO: book the tickets for Huayna Picchu, only 400 people a day are let in."))


def docx(path):
    import zipfile
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p>{'<w:pPr><w:pStyle w:val=\"Heading1\"/></w:pPr>' if head else ''}<w:r>{'<w:rPr><w:b/><w:sz w:val=\"36\"/></w:rPr>' if head else '<w:rPr><w:sz w:val=\"28\"/></w:rPr>'}<w:t xml:space=\"preserve\">{text}</w:t></w:r></w:p>" for head, text in LINES)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as file:
        for name, text in DOCX.items():
            file.writestr(name, text)
        file.writestr("word/document.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="{w}"><w:body>{body}</w:body></w:document>')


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
    """Morning over the Andes: a sun, a steep peak, and terraces of stone. Drawn here, so that it is nobody's photo."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    sky = Image.new("RGB", (W, H))
    paint = ImageDraw.Draw(sky)
    for y in range(H):
        f = y / H
        paint.line((0, y, W, y), fill=(int(36 + 190 * f * f), int(58 + 96 * f), int(112 + 30 * f)))
    glow = Image.new("RGB", (W, H))
    ImageDraw.Draw(glow).ellipse((1000, 90, 1240, 330), fill=(255, 190, 110))
    sky = Image.blend(sky, Image.composite(glow, sky, Image.new("L", (W, H), 120)).filter(ImageFilter.GaussianBlur(50)), .5)
    paint = ImageDraw.Draw(sky)
    paint.ellipse((1050, 140, 1190, 280), fill=(255, 232, 170))           # the sun
    for base, tone, tall in ((600, (60, 92, 96), 170), (690, (38, 70, 64), 130)):
        points = [(x, base - tall * (.5 + .5 * math.sin(x / 210 + base)) * (.7 + .3 * math.sin(x / 67))) for x in range(0, W + 8, 8)]
        paint.polygon([(0, H), *points, (W, H)], fill=tone)
    paint.polygon([(640, 620), (735, 400), (770, 318), (800, 392), (900, 620)], fill=(44, 84, 60))      # the steep peak behind the old city
    paint.polygon([(735, 400), (770, 318), (800, 392), (778, 380), (764, 396)], fill=(96, 132, 92))
    stone, grass = (150, 142, 126), (74, 128, 70)
    for step in range(6):                                                   # terraces: a wall of stone, and green on it
        left, top = 984 + 16 * step, 470 + 48 * step
        paint.rectangle((left, top, 1256 + 6 * step, top + 20), fill=grass)
        paint.rectangle((left, top + 20, 1256 + 6 * step, top + 48), fill=stone)
        for x in range(left + 14, 1250, 34):
            paint.line((x, top + 22, x, top + 46), fill=(120, 112, 98))
    paint.rectangle((0, 760, W, H), fill=(22, 40, 34))
    big, small = ImageFont.truetype("segoeui.ttf", 40), ImageFont.truetype("segoeui.ttf", 24)
    paint.text((520, 690), "Machu Picchu, Peru", font=big, fill=(248, 244, 232))
    paint.text((522, 742), "-13.1631, -72.5450", font=small, fill=(214, 222, 204))
    sky.resize((SCREEN_W, SCREEN_H), Image.LANCZOS).save(path)
    print("wallpaper", ctypes.windll.user32.SystemParametersInfoW(20, 0, str(path), 3))


def desktop() -> Path:
    folder = Path(os.path.expandvars("%USERPROFILE%")) / "Desktop"
    folder.mkdir(exist_ok=True)
    (folder / "Trip to Peru.txt").write_text(NOTE, encoding="utf-8")
    (folder / "Peru costs.txt").write_text(BUDGET, encoding="utf-8")
    docx(folder / "Peru notes.docx")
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
