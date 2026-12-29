"""What a file says about itself: who made it, when, where, with what. Any kind of file.

This is no way of seeing. What a file says can be wrong or made up, so it is kept apart from what Aurelia saw, and she reads
it only when looking did not settle the matter, when she is asked, or when a task needs it (Scholar.read_file).

Only the parts that describe the file are read, a few hundred kilobytes at most, and nothing leaves the computer. Files that
hold keys, files on other computers, and files that would first have to come down from the cloud are not opened.
"""

from __future__ import annotations

import csv
import hashlib
import io
import os
import re
import struct
import sys
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, BinaryIO, Callable, Iterable, Optional
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

from .privacy import redact

PIECE = 512 * 1024                      # as much of either end as is searched
SECRET = re.compile(r"(?:\.(?:pem|key|pfx|p12|kdbx?|ppk|asc|gpg|jks|keystore|ovpn|wallet)$|^id_(?:rsa|dsa|ecdsa|ed25519)|^\.env|^\.netrc$|passwords?|credentials?|secrets?)", re.IGNORECASE)
#: A file's name with its ending, as window titles and icons show it.
NAME = re.compile(r"[^\\/:*?\"<>|\r\n]{1,180}?\.[A-Za-z0-9]{1,8}(?=$|[\s\]\)•*—–|-])")
_STARTS = ((b"\xff\xd8\xff", "JPEG picture"), (b"\x89PNG", "PNG picture"), (b"GIF8", "GIF picture"), (b"BM", "BMP picture"), (b"II*\0", "TIFF picture"), (b"MM\0*", "TIFF picture"), (b"%PDF", "PDF document"),
           (b"PK\x03\x04", "ZIP archive"), (b"Rar!", "RAR archive"), (b"7z\xbc\xaf", "7-Zip archive"), (b"\x1f\x8b", "GZip archive"), (b"MZ", "Windows program"), (b"\x7fELF", "Linux program"), (b"ID3", "MP3 sound"),
           (b"fLaC", "FLAC sound"), (b"OggS", "Ogg media"), (b"\x1aE\xdf\xa3", "Matroska or WebM video"), (b"SQLite format 3", "SQLite database"), (b"{\\rtf", "Rich text"), (b"\xd0\xcf\x11\xe0", "Old Office document"),
           (b"wOFF", "Web font"), (b"\0\1\0\0", "Font"), (b"OTTO", "Font"), (b"glTF", "3D model"), (b"8BPS", "Photoshop picture"), (b"L\0\0\0\x01\x14\x02", "Windows shortcut"))
#: Files that are an archive inside, and something else to whoever opens them.
_PACKED = {"docx": "Word document", "docm": "Word document", "xlsx": "Excel workbook", "pptx": "PowerPoint presentation", "odt": "OpenDocument text", "ods": "OpenDocument spreadsheet",
           "odp": "OpenDocument presentation", "epub": "EPUB book", "jar": "Java archive", "apk": "Android app", "kmz": "Google Earth places", "3mf": "3D print file"}
_ENDINGS = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "gif": "GIF", "bmp": "BMP", "pdf": "PDF", "mp3": "MP3", "txt": "", "docx": "ZIP", "xlsx": "ZIP", "pptx": "ZIP", "zip": "ZIP", "exe": "Windows program", "dll": "Windows program"}


def _tidy(value: Any, most: int = 150) -> str:
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    return redact(" ".join(re.sub(r"[\0-\x1f\ufffd]+", " ", str(value)).split()))[:most]


def _size(n: float) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1000 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "bytes" or n >= 100 else f"{n:.1f} {unit}"
        n /= 1000
    return ""


def _long(seconds: float) -> str:
    whole = int(round(seconds))
    return f"{whole // 3600}:{whole % 3600 // 60:02}:{whole % 60:02}" if whole >= 3600 else f"{whole // 60}:{whole % 60:02}"


# -- which file it is
def _folders() -> list[Path]:
    home, out = Path.home(), []
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                for name in ("Desktop", "{374DE290-123F-4565-9164-39C4925E467B}", "Personal", "My Pictures", "My Video", "My Music"):
                    try:
                        out.append(Path(os.path.expandvars(winreg.QueryValueEx(key, name)[0])))
                    except OSError:
                        pass
        except OSError:
            pass
        out.append(Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "Desktop")
    out += [home / name for name in ("Desktop", "Downloads", "Documents", "Pictures", "Videos", "Music")]
    return [folder for folder in dict.fromkeys(out) if folder.is_dir() and _near(folder)]


def open_folders() -> list[Path]:
    """The folders that are open in Explorer."""
    if sys.platform != "win32":
        return []
    try:
        import comtypes
        import comtypes.client
        comtypes.CoInitialize()
        out = []
        for window in comtypes.client.CreateObject("Shell.Application", dynamic=True).Windows():
            address = str(window.LocationURL or "")
            if address.startswith("file:///"):
                out.append(Path(unquote(address[8:])))
        return [folder for folder in out if _near(folder) and folder.is_dir()]
    except Exception:                       # Explorer went away, or there is none
        return []


def _recent(name: str) -> list[Path]:
    """Where a file with this name was that was opened lately: Windows keeps a shortcut to each."""
    link = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Recent" / f"{name}.lnk"
    if sys.platform != "win32" or not link.is_file():
        return []
    try:
        import comtypes.client
        comtypes.CoInitialize()
        return [Path(comtypes.client.CreateObject("WScript.Shell", dynamic=True).CreateShortcut(str(link)).TargetPath)]
    except Exception:
        return []


def _near(path: Path) -> bool:
    """On this computer, and not on another one that would be asked with the person's name."""
    return not str(path).startswith(("\\\\", "//"))


def find(label: str, window: str = "", address: str = "", folders: Optional[Iterable[Path]] = None) -> Optional[Path]:
    """The file behind an icon, a window or a browser's address. None when there is none, or more than one it could be."""
    if address.lower().startswith("file:"):
        parts = urlsplit(address)
        path = unquote(parts.path)
        path = path[1:] if re.match(r"/[A-Za-z]:", path) else path
        return Path(path) if parts.netloc in ("", "localhost") and _near(Path(path)) and os.path.isfile(path) else None
    label = label.strip()
    named = [m.group().strip(" *") for text in (label, window) for m in [NAME.search(text)] if m]
    if not named and not label and " - " in window and not re.search(r"(?:Chrome|Edge|Firefox|Brave|Opera|Vivaldi|Chromium)$", window):
        label = window.split(" - ")[0].strip(" *")          # a program that leaves the ending out of its title
    listed = bool(label) and len(label) < 180 and not re.search(r"[\\/:*?\"<>|\n]", label)
    if not named and not listed:
        return None
    where = list(folders) if folders is not None else [*open_folders(), *_folders()]
    here = [folder for folder in where if folder.name and folder.name.lower() == re.split(r" - (?:File )?Explorer$", window)[0].strip().lower()]
    for group in ([here] if here else []) + [where]:
        for name in dict.fromkeys([*([label] if listed else []), *named]):
            hits = {path.resolve() for folder in group for path in _named(folder, name, exact=name in named and name != label)}
            if len(hits) == 1:
                return hits.pop()
            if hits:
                return None                 # two of that name: it would be a guess
    for name in named:
        if folders is None and (hits := [p for p in _recent(name) if _near(p) and p.is_file()]):
            return hits[0]
    return None


def _named(folder: Path, name: str, exact: bool) -> list[Path]:
    path = folder / name
    try:
        if path.is_file():
            return [path]
        if exact:
            return []
        with os.scandir(folder) as entries:         # Explorer hides the endings it knows
            return [Path(e.path) for n, e in enumerate(entries) if n < 5000 and os.path.splitext(e.name)[0].lower() == name.lower() and not e.name.lower().endswith((".lnk", ".url", ".ini")) and e.is_file()]
    except OSError:
        return []


# -- what it says
def read(path: Path, full: bool = False) -> dict[str, str]:
    """The rows for one file. ``full`` also works out its fingerprint, which means reading all of it."""
    try:
        about = path.stat()
    except OSError:
        return {}
    rows = {"File": path.name[:150], "Size": _size(about.st_size), "Changed": time.strftime("%Y-%m-%d %H:%M", time.localtime(about.st_mtime))}
    if sys.platform == "win32":
        rows["Made"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(getattr(about, "st_birthtime", about.st_ctime)))
    if SECRET.search(path.name):
        return {**rows, "Note": "It looks like it holds keys or passwords, so I did not open it."}
    if getattr(about, "st_file_attributes", 0) & (0x1000 | 0x40000 | 0x400000):
        return {**rows, "Note": "It is in the cloud, and reading it would download it."}
    ending = path.suffix.lower().lstrip(".")
    try:
        with open(path, "rb") as file:
            start = file.read(64)
            sort = next((name for sign, name in _STARTS if start.startswith(sign)), "")
            sort = "MP4 or QuickTime media" if start[4:8] in (b"ftyp", b"moov", b"wide", b"mdat") else {b"WAVE": "WAV sound", b"AVI ": "AVI video", b"WEBP": "WebP picture"}.get(start[8:12], "RIFF file") if start[:4] == b"RIFF" else sort
            rows["Kind"] = sort.startswith("ZIP") and _PACKED.get(ending) or sort or (f"{ending.upper()} file" if ending else "File")
            expected = _ENDINGS.get(ending)
            if sort and expected is not None and (not expected or not sort.startswith(expected)):
                rows["Careful"] = f"The name ends in .{ending}, but inside it is a {sort}."
            more: dict[str, str] = {}
            for fits, reader in _READERS:
                if fits(sort, ending):
                    file.seek(0)
                    try:
                        more = reader(file, about.st_size)
                    except Exception as error:      # a damaged file says what it can
                        more = {"Note": f"Part of it could not be read ({type(error).__name__})."}
                    break
            rows.update({key: _tidy(value) for key, value in more.items() if str(value or "").strip()})
            if full:
                file.seek(0)
                rows["SHA-256"] = hashlib.file_digest(file, "sha256").hexdigest()
    except OSError as error:
        rows["Note"] = f"I may not read it ({type(error).__name__})."
        return rows
    if origin := _came_from(path):
        rows["Downloaded from"] = origin
    return rows


def _came_from(path: Path) -> str:
    """The site a download came from, which Windows writes beside the file."""
    if sys.platform != "win32":
        return ""
    try:
        with open(f"{path}:Zone.Identifier", encoding="utf-8", errors="replace") as file:
            said = file.read(4000)
        found = re.search(r"^(?:HostUrl|ReferrerUrl)=(\S+)", said, re.MULTILINE)
        return (urlsplit(found[1]).hostname or "") if found else "the internet" if "ZoneId=3" in said else ""
    except OSError:
        return ""


def _ends(file: BinaryIO, size: int) -> bytes:
    file.seek(0)
    out = file.read(PIECE)
    if size > PIECE:
        file.seek(max(PIECE, size - PIECE))
        out += file.read(PIECE)
    return out


def _xmp(data: bytes) -> dict[str, str]:
    """The description that Adobe's and others' programs write into pictures, PDFs and videos."""
    found = re.search(rb"<x:xmpmeta.*?</x:xmpmeta>", data, re.DOTALL)
    text = found.group().decode("utf-8", "replace") if found else ""
    out = {}
    for key, tag in (("Title", "dc:title"), ("Description", "dc:description"), ("By", "dc:creator"), ("Rights", "dc:rights"), ("Made with", "xmp:CreatorTool"), ("Taken", "xmp:CreateDate"), ("Subjects", "dc:subject")):
        if hit := re.search(rf"<{tag}[^>]*>(.*?)</{tag}>|\b{tag}=\"([^\"]*)\"", text, re.DOTALL):
            out[key] = ", ".join(filter(None, (part.strip() for part in re.split(r"<[^>]+>", hit[1] or hit[2] or ""))))
    return {k: v for k, v in out.items() if v}


def _made_by_ai(data: bytes) -> str:
    if b"trainedAlgorithmicMedia" in data:
        return "yes, says the file"
    if b"c2pa" in data and b"jumb" in data:
        return "it carries a signed history (Content Credentials)"
    return ""


def spot_of(rows: dict[str, str]) -> Optional[tuple[float, float]]:
    found = re.fullmatch(r"(-?\d+\.\d+), (-?\d+\.\d+)", rows.get("Taken at", ""))
    return (float(found[1]), float(found[2])) if found else None


def _picture(file: BinaryIO, size: int) -> dict[str, str]:
    from PIL import ExifTags, Image
    data = _ends(file, size)
    said, out = _xmp(data), {}
    file.seek(0)
    with Image.open(file) as image:         # only its head: the pixels stay unread
        out["Measures"] = f"{image.width} × {image.height}"
        if getattr(image, "n_frames", 1) > 1:
            out["Pictures in it"] = str(image.n_frames)
        exif = image.getexif()
        shot, gps = exif.get_ifd(ExifTags.IFD.Exif), exif.get_ifd(ExifTags.IFD.GPSInfo)
        if when := shot.get(36867) or shot.get(36868):
            out["Taken"] = re.sub(r"^(\d{4}):(\d\d):(\d\d)", r"\1-\2-\3", str(when))
        make, model = _tidy(exif.get(271, "")), _tidy(exif.get(272, ""))
        out["Camera"] = model if model.lower().startswith(make.lower().split(" ")[0] or "\0") else f"{make} {model}".strip()
        out["Lens"] = shot.get(42036, "")
        settings = [f"1/{round(1 / float(t))} s" if (t := shot.get(33434)) and 0 < float(t) < 1 else f"{float(t):g} s" if t else "", f"f/{float(shot[33437]):g}" if shot.get(33437) else "",
                    f"ISO {shot[34855]}" if shot.get(34855) else "", f"{float(shot[37386]):g} mm" if shot.get(37386) else ""]
        out["Settings"] = ", ".join(filter(None, settings))
        if gps.get(2) and gps.get(4):
            lat, lon = (sum(float(part) / 60 ** n for n, part in enumerate(gps[key])) for key in (2, 4))
            lat, lon = -lat if str(gps.get(1, "N")).startswith("S") else lat, -lon if str(gps.get(3, "E")).startswith("W") else lon
            if abs(lat) <= 90 and abs(lon) <= 180 and (lat or lon):
                out["Taken at"] = f"{lat:.5f}, {lon:.5f}"
        out["Description"], out["By"], out["Rights"], out["Made with"] = exif.get(270, ""), exif.get(315, ""), exif.get(33432, ""), exif.get(305, "")
        notes = {str(k).lower(): v for k, v in image.info.items() if isinstance(v, str)}
        for key, name in (("title", "Title"), ("description", "Description"), ("author", "By"), ("software", "Made with"), ("copyright", "Rights"), ("comment", "Comment")):
            out[name] = out.get(name) or notes.get(key, "")
        if "parameters" in notes or "prompt" in notes:
            out["Made by AI"], out["Asked for"] = "yes, says the file", notes.get("parameters") or notes["prompt"]
    out = {**said, **{k: v for k, v in out.items() if _tidy(v)}}
    if "Made by AI" not in out and (made := _made_by_ai(data)):
        out["Made by AI"] = made
    return out


def _boxes(file: BinaryIO, start: int, end: int) -> Iterable[tuple[bytes, int, int]]:
    """The parts of an MP4, by jumping from one to the next."""
    at = start
    for _ in range(2000):
        if at + 8 > end:
            return
        file.seek(at)
        head = file.read(16)
        if len(head) < 8:
            return
        long, name = struct.unpack(">I4s", head[:8])
        skip = 8
        if long == 1 and len(head) == 16:
            long, skip = struct.unpack(">Q", head[8:16])[0], 16
        long = long or end - at
        if long < skip:
            return
        yield name, at + skip, min(end, at + long)
        at += long


_M4 = {b"\xa9nam": "Title", b"\xa9ART": "By", b"\xa9alb": "Album", b"\xa9day": "Taken", b"\xa9too": "Made with", b"\xa9cmt": "Comment", b"desc": "Description", b"\xa9gen": "Style", b"\xa9mak": "Camera", b"\xa9mod": "Model", b"\xa9swr": "Made with", b"\xa9xyz": "xyz"}


def _mp4(file: BinaryIO, size: int) -> dict[str, str]:
    out: dict[str, str] = {}
    keys: list[str] = []

    def walk(start: int, end: int, deep: int) -> None:
        for name, a, b in _boxes(file, start, end):
            file.seek(a)
            if name == b"meta" and deep < 7:
                walk(a if file.read(8)[4:8] in (b"hdlr", b"keys") else a + 4, b, deep + 1)
            elif name in (b"moov", b"udta", b"trak", b"mdia", b"minf", b"stbl", b"ilst") and deep < 7:
                walk(a, b, deep + 1)
            elif name == b"mvhd":
                body = file.read(32)
                made, scale, span = struct.unpack(">Q8xIQ", body[4:32]) if body[0] else struct.unpack(">I4xII", body[4:20])
                out["Length"] = _long(span / scale) if scale else ""
                if made > 2082844800:
                    out["Recorded"] = (datetime(1904, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=made)).strftime("%Y-%m-%d %H:%M UTC")
            elif name == b"tkhd":
                body = file.read(min(b - a, 104))
                wide, high = (n >> 16 for n in struct.unpack(">II", body[-8:]))
                if wide and high:
                    out["Measures"] = f"{wide} × {high}"
            elif name == b"stsd":
                out["Coded as"] = ", ".join(filter(None, (out.get("Coded as", ""), file.read(16)[12:16].decode("latin-1").strip())))
            elif name == b"keys":
                file.read(8)
                for _ in range(64):
                    head = file.read(8)
                    if len(head) < 8 or file.tell() >= b + 8 or not 8 < struct.unpack(">I", head[:4])[0] < 400:
                        break
                    keys.append(file.read(struct.unpack(">I", head[:4])[0] - 8).decode("utf-8", "replace"))
            elif name in _M4 or deep and name[:2] == b"\0\0" and 0 < int.from_bytes(name, "big") <= len(keys):
                body = file.read(min(b - a, 600))
                value = body[16:] if body[4:8] == b"data" else body[4:]
                key = _M4.get(name) or {"location.ISO6709": "xyz", "make": "Camera", "model": "Model", "software": "Made with", "creationdate": "Taken", "title": "Title", "description": "Description", "artist": "By"}.get(keys[int.from_bytes(name, "big") - 1].removeprefix("com.apple.quicktime."), "")
                if key:
                    out[key] = _tidy(value)
    walk(0, size, 0)
    if spot := re.match(r"([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)", out.pop("xyz", "")):
        out["Taken at"] = f"{float(spot[1]):.5f}, {float(spot[2]):.5f}"
    if model := out.pop("Model", ""):
        out["Camera"] = f"{out.get('Camera', '')} {model}".strip()
    return out


def _film(file: BinaryIO, size: int) -> dict[str, str]:
    """Any other video: what the video library makes of its head."""
    import cv2
    film = cv2.VideoCapture(file.name)
    try:
        rate, count = film.get(cv2.CAP_PROP_FPS), film.get(cv2.CAP_PROP_FRAME_COUNT)
        wide, high = int(film.get(cv2.CAP_PROP_FRAME_WIDTH)), int(film.get(cv2.CAP_PROP_FRAME_HEIGHT))
        return {**({"Measures": f"{wide} × {high}"} if wide else {}), **({"Length": _long(count / rate), "Pictures a second": f"{rate:.3g}"} if rate and count > 0 else {})}
    finally:
        film.release()


_ID3 = {"TIT2": "Title", "TPE1": "By", "TALB": "Album", "TDRC": "Year", "TYER": "Year", "TCON": "Style", "TCOP": "Rights", "TSSE": "Made with", "TRCK": "Track"}


def _mp3(file: BinaryIO, size: int) -> dict[str, str]:
    head, out = file.read(10), {}
    if head[:3] != b"ID3":
        file.seek(max(0, size - 128))
        tag = file.read(128)
        return {k: tag[a:b].decode("latin-1") for k, a, b in (("Title", 3, 33), ("By", 33, 63), ("Album", 63, 93), ("Year", 93, 97))} if tag[:3] == b"TAG" else {}
    whole = head[6] << 21 | head[7] << 14 | head[8] << 7 | head[9]
    body, at = file.read(min(whole, PIECE)), 0
    while at + 10 < len(body) and body[at:at + 4].strip(b"\0"):
        name, raw = body[at:at + 4].decode("latin-1"), body[at + 4:at + 8]
        long = raw[0] << 21 | raw[1] << 14 | raw[2] << 7 | raw[3] if head[3] == 4 else int.from_bytes(raw, "big")
        text = body[at + 10:at + 10 + long]
        if name in _ID3 and text:
            out[_ID3[name]] = text[1:].decode({0: "latin-1", 1: "utf-16", 2: "utf-16-be", 3: "utf-8"}.get(text[0], "latin-1"), "replace").strip("\0")
        at += 10 + long
    return out


def _flac(file: BinaryIO, size: int) -> dict[str, str]:
    data = file.read(PIECE)
    names = {"TITLE": "Title", "ARTIST": "By", "ALBUM": "Album", "DATE": "Year", "GENRE": "Style"}
    out = {names[m[1].decode().upper()]: m[2] for m in re.finditer(rb"(?i)\b(TITLE|ARTIST|ALBUM|DATE|GENRE)=([^\0-\x1f]{1,150})", data)}
    if data[:4] == b"fLaC" and (rate := int.from_bytes(data[18:21], "big") >> 4):
        out["Length"] = _long((int.from_bytes(data[21:26], "big") & 0xFFFFFFFFF) / rate)
    return out


def _wav(file: BinaryIO, size: int) -> dict[str, str]:
    import wave
    with wave.open(file) as sound:
        return {"Length": _long(sound.getnframes() / sound.getframerate()), "Sound": f"{sound.getframerate():,} Hz, {'stereo' if sound.getnchannels() == 2 else 'mono' if sound.getnchannels() == 1 else f'{sound.getnchannels()} channels'}"}


def _pdf(file: BinaryIO, size: int) -> dict[str, str]:
    data = _ends(file, size)
    out = {}
    for key, name in ((b"Title", "Title"), (b"Author", "By"), (b"Subject", "Description"), (b"Creator", "Made with"), (b"CreationDate", "Written")):
        if hit := re.search(rb"/" + key + rb"\s*(?:\(((?:\\.|[^\\()]){1,400})\)|<([0-9A-Fa-f\s]{4,1600})>)", data):
            raw = bytes.fromhex(re.sub(rb"\s", b"", hit[2]).decode()) if hit[2] and len(re.sub(rb"\s", b"", hit[2])) % 2 == 0 else re.sub(rb"\\([()\\])", rb"\1", hit[1] or b"")
            out[name] = raw.decode("utf-16", "replace") if raw[:2] in (b"\xfe\xff", b"\xff\xfe") else raw.decode("latin-1")
    if when := re.match(r"D:(\d{4})(\d\d)(\d\d)", out.get("Written", "")):
        out["Written"] = "-".join(when.groups())
    counts = [int(n) for n in re.findall(rb"/Type\s*/Pages\b[^>]{0,300}?/Count\s+(\d+)|/Count\s+(\d+)[^>]{0,300}?/Type\s*/Pages\b", data) for n in n if n]
    if counts:
        out["Pages"] = str(max(counts))
    if b"/Encrypt" in data:
        out["Locked"] = "yes, with a password or limits"
    return {**_xmp(data), **out}


def _zip(file: BinaryIO, size: int) -> dict[str, str]:
    """Office and OpenDocument files, e-books and plain archives: all of them are zip files."""
    with zipfile.ZipFile(file) as box:
        parts = {i.filename: i for i in box.infolist()[:20000]}

        def tree(name: str) -> Any:
            part = parts.get(name)
            return ElementTree.fromstring(box.read(part)) if part and part.file_size < 2_000_000 else None
        out: dict[str, str] = {}
        opf = next((n for n in parts if n.endswith(".opf")), "") if "META-INF/container.xml" in parts else ""
        names = {"title": "Title", "creator": "By", "initial-creator": "By", "lastModifiedBy": "Last changed by", "created": "Written", "creation-date": "Written", "modified": "Edited", "subject": "Subjects", "description": "Description",
                 "publisher": "Publisher", "language": "Language", "Pages": "Pages", "Words": "Words", "Slides": "Slides", "Application": "Made with", "Company": "Company", "generator": "Made with"}
        for source in ("docProps/core.xml", "docProps/app.xml", "meta.xml", opf):
            root = tree(source) if source else None
            for node in root.iter() if root is not None else ():
                if (name := names.get(node.tag.rsplit("}", 1)[-1])) and (node.text or "").strip():
                    out.setdefault(name, node.text.strip()[:10] if name in ("Written", "Edited") else node.text)
        if (book := tree("xl/workbook.xml")) is not None:
            out["Sheets"] = ", ".join(node.get("name", "") for node in book.iter() if node.tag.endswith("}sheet"))
        if out:
            if any(n.endswith("vbaProject.bin") for n in parts):
                out["Careful"] = "It holds macros: small programs that can run when it is opened."
            return out
        out["Holds"] = f"{sum(not n.endswith('/') for n in parts):,} files, {_size(sum(i.file_size for i in parts.values()))} unpacked"
        out["Such as"] = ", ".join(n.rsplit("/", 1)[-1] for n in parts if not n.endswith("/"))[:140]
        if any(i.flag_bits & 1 for i in parts.values()):
            out["Locked"] = "yes, with a password"
        return out


def _mail(file: BinaryIO, size: int) -> dict[str, str]:
    from email import message_from_binary_file, policy
    mail = message_from_binary_file(io.BytesIO(file.read(4_000_000)), policy=policy.default)
    return {"Title": mail["subject"], "By": mail["from"], "Written": mail["date"], "Holds": ", ".join(filter(None, (part.get_filename() for part in mail.iter_attachments())))}


def _database(file: BinaryIO, size: int) -> dict[str, str]:
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(f"{Path(file.name).resolve().as_uri()}?mode=ro&immutable=1", uri=True, timeout=1)) as base:
        tables = [row[0] for row in base.execute("select name from sqlite_master where type='table' limit 200")]
    return {"Tables": f"{len(tables)}: {', '.join(tables[:8])}"}


def _program(file: BinaryIO, size: int) -> dict[str, str]:
    from . import apps
    said = apps.about(Path(file.name).stem, file.name) or {}
    return {k: v for k, v in said.items() if k in ("App", "Made by", "Version", "Verified", "Installed")}


def _text(file: BinaryIO, size: int) -> dict[str, str]:
    data = file.read(PIECE)
    if b"\0" in data[:4000] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return {}
    text = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "replace")
    lines = len(text.splitlines())
    out = {"Lines": f"{lines:,}" if size <= PIECE else f"about {round(lines * size / PIECE, -2):,}", **({"Words": f"{len(text.split()):,}"} if size <= PIECE else {})}
    ending = Path(file.name).suffix.lower()
    if ending in (".csv", ".tsv"):
        head = next(csv.reader(io.StringIO(text), delimiter="\t" if ending == ".tsv" else max(",;", key=text.split("\n", 1)[0].count)), [])
        out = {"Rows": out["Lines"], "Columns": f"{len(head)}: {', '.join(head)}"}
    return out


_Fits = Callable[[str, str], bool]
_READERS: tuple[tuple[_Fits, Callable[[BinaryIO, int], dict[str, str]]], ...] = (
    (lambda sort, ending: "picture" in sort, _picture),
    (lambda sort, ending: sort.startswith("MP4") and ending in ("heic", "heif", "avif"), lambda file, size: {**_xmp(d := _ends(file, size)), "Made by AI": _made_by_ai(d)}),
    (lambda sort, ending: sort.startswith("MP4"), _mp4),
    (lambda sort, ending: sort == "WAV sound", _wav),
    (lambda sort, ending: "MP3" in sort or ending == "mp3", _mp3),
    (lambda sort, ending: "FLAC" in sort or sort == "Ogg media", _flac),
    (lambda sort, ending: "video" in sort or ending in ("wmv", "mpg", "mpeg", "ts", "flv"), _film),
    (lambda sort, ending: sort.startswith("PDF"), _pdf),
    (lambda sort, ending: sort.startswith("ZIP"), _zip),
    (lambda sort, ending: ending == "eml", _mail),
    (lambda sort, ending: sort.startswith("SQLite"), _database),
    (lambda sort, ending: sort == "Windows program", _program),
    (lambda sort, ending: not sort, _text),
)
