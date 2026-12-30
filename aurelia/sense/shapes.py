"""Shapes and words found in the picture itself, for what no app will name.

A canvas, a game, a video, a photograph of a page: accessibility says nothing about what is in
them. Here the edges around the pointer are closed into boxes, and text is read off the pixels.
"""

from __future__ import annotations

import csv
import io
import logging
import shutil
import subprocess
import sys
from typing import Iterable, Optional

import numpy as np

from .snap import Rect, Target

log = logging.getLogger("aurelia.sense")


def set_threads(count: int) -> None:
    try:
        import cv2
        cv2.setNumThreads(count)
    except ImportError:
        pass


FLAT = 8                # shades of grey: a patch with less between its darkest and lightest point has no shapes


def find_shapes(patch: np.ndarray, origin: tuple[int, int], most: int = 60) -> list[Target]:
    """The boxes of closed shapes in an RGB patch. ``origin`` is where the patch sits on the desktop."""
    try:
        import cv2
    except ImportError:
        return []
    grey = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
    height, width = grey.shape
    low, high, _, _ = cv2.minMaxLoc(grey)
    if high - low < FLAT:
        return []                       # one colour all over: an empty page, a wallpaper of one tone. Nothing has an edge
    # Edges that follow the picture's own contrast, so a dark theme is seen as well as a light one.
    middle = float(np.median(grey[::3, ::3]))
    low = int(max(8, 0.35 * middle)) if middle > 60 else 14
    edges = cv2.Canny(grey, low, max(low * 2, 40))
    edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    out: list[Target] = []
    seen: set[tuple[int, int, int, int]] = set()
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[: most * 3]:
        x, y, w, h = cv2.boundingRect(contour)
        if w < 14 or h < 14 or w > width * 0.96 or h > height * 0.96:
            continue
        if x <= 1 or y <= 1 or x + w >= width - 1 or y + h >= height - 1:
            continue  # runs off the patch: its true size is not known
        key = (x // 5, y // 5, w // 5, h // 5)
        if key in seen:
            continue
        seen.add(key)
        name = _form(contour, w, h, cv2)
        out.append(Target("shape", (origin[0] + x, origin[1] + y, w, h), label=name, role=name, source="vision"))
        if len(out) >= most:
            break
    return out


#: Hue in degrees, and what people call it.
_HUES = ((14, "red"), (42, "orange"), (68, "yellow"), (160, "green"), (195, "cyan"), (255, "blue"), (290, "purple"), (338, "pink"), (361, "red"))


def colour_name(rgb: tuple[int, int, int]) -> str:
    """What a person would call it: "red", "dark blue", "pale yellow"."""
    import colorsys
    hue, light, full = colorsys.rgb_to_hls(*(value / 255 for value in rgb))
    chroma = (max(rgb) - min(rgb)) / 255
    if light > 0.93:
        return "white"
    if light < 0.07:
        return "black"
    if chroma < 0.09:
        return "light grey" if light > 0.7 else "dark grey" if light < 0.3 else "grey"
    name = next(word for most, word in _HUES if hue * 360 < most)
    if name == "orange" and light < 0.36:
        return "brown"
    return f"pale {name}" if light > 0.78 else f"dark {name}" if light < 0.27 else name


def region_at(patch: np.ndarray, origin: tuple[int, int], x: float, y: float, scale: float = 1.0) -> Optional[Target]:
    """The one thing of one colour the point is on: a moon, a gate, a logo, a bar of a chart. Its edges need
    not be sharp nor its outline simple. ``scale`` is how many screen pixels one of the patch stands for."""
    try:
        import cv2
    except ImportError:
        return None
    height, width = patch.shape[:2]
    px, py = int((x - origin[0]) / scale), int((y - origin[1]) / scale)
    if not (2 <= px < width - 2 and 2 <= py < height - 2):
        return None
    soft = cv2.GaussianBlur(patch, (3, 3), 0)
    mask = np.zeros((height + 2, width + 2), np.uint8)
    _, _, _, (left, top, wide, tall) = cv2.floodFill(np.ascontiguousarray(soft), mask, (px, py), 0, (16,) * 3, (16,) * 3,
                                                     8 | (255 << 8) | cv2.FLOODFILL_MASK_ONLY | cv2.FLOODFILL_FIXED_RANGE)
    if min(wide, tall) * scale < 14 or left <= 1 or top <= 1 or left + wide >= width - 1 or top + tall >= height - 1:
        return None                     # a speck, or it goes on past what was looked at, as a background does
    inside = mask[1:-1, 1:-1]
    contours, _ = cv2.findContours(inside, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    outline = max(contours, key=cv2.contourArea)
    name = _form(outline, wide, tall, cv2)
    tone = tuple(int(v) for v in np.median(patch[inside > 0], axis=0))
    word = f"{colour_name(tone)} {name}"
    return Target("shape", (origin[0] + left * scale, origin[1] + top * scale, wide * scale, tall * scale), label=word, role=name, source="vision",
                  extra={"colour": "#%02x%02x%02x" % tone, "colour_name": colour_name(tone), "full": round(float((inside > 0).sum()) / max(1, wide * tall), 2)})


def like_a_photo(patch: np.ndarray) -> bool:
    """Whether this piece of screen has as many tones as a photo has, or few that flow into each other, as on a moon in
    a black sky. Text, buttons and flat drawings have neither."""
    import cv2
    few = cv2.resize(patch, (64, 64), interpolation=cv2.INTER_NEAREST).astype(np.int32) >> 4
    return len(np.unique(few[..., 0] * 256 + few[..., 1] * 16 + few[..., 2])) >= 130 or _flowing(patch) or _grey_photo(patch)


def _grey_photo(patch: np.ndarray) -> bool:
    """A photo in black and white has few colours, and many tones of grey, none of which is most of it, and it has
    grain: no two neighbours quite alike, across and down. A page of text is mostly its paper; a gradient has no grain."""
    import cv2
    if min(patch.shape[:2]) < 48:
        return False
    scale = max(1.0, max(patch.shape[:2]) / 200)
    small = cv2.resize(patch, (max(8, round(patch.shape[1] / scale)), max(8, round(patch.shape[0] / scale))), interpolation=cv2.INTER_AREA).astype(np.int16)
    if float((small.max(2) - small.min(2)).mean()) > 6:
        return False                        # it has colour: the count of colours has spoken
    tone = small.mean(2)
    shares = np.bincount((tone.astype(np.int32) >> 3).ravel(), minlength=32) / tone.size
    if shares.max() > 0.45 or int((shares >= 0.005).sum()) < 12:
        return False
    across, down = np.abs(np.diff(tone, axis=1)), np.abs(np.diff(tone, axis=0))
    return float(across.mean()) >= 1.5 and float(down.mean()) >= 1.5 and float((across >= 1).mean()) >= 0.6 and float((down >= 1).mean()) >= 0.6


def _flowing(patch: np.ndarray) -> bool:
    """Of what stands out from the ground, how much differs a little from its neighbours. Measured: 0.65 to 0.96 on
    photos of the night sky, at most 0.2 on windows with text, forms, tables, code, drawings and gradients."""
    step = max(1, max(patch.shape[:2]) // 500)
    tone = patch[::step, ::step].max(2).astype(np.int16)
    if min(tone.shape) < 24:
        return False
    out = np.abs(tone - np.bincount(tone.ravel(), minlength=256).argmax()) > 12
    across, down = np.abs(np.diff(tone, axis=1))[:-1], np.abs(np.diff(tone, axis=0))[:, :-1]
    out = out[:-1, :-1]
    many = int(out.sum())
    return many > 0.01 * out.size and bool((((across + down) > 0) & (across <= 14) & (down <= 14) & out).sum() > 0.55 * many)


def thing_at(patch: np.ndarray, origin: tuple[int, int], x: float, y: float) -> Optional[Target]:
    """The thing of many colours the point is on, cut out of the photo around it: a lion, a car, a helmet.
    About a tenth of a second, so only once the pointer rests."""
    try:
        import cv2
    except ImportError:
        return None
    height, width = patch.shape[:2]
    scale = max(height, width) / 200
    if min(height, width) < 60 or not (0 <= x - origin[0] < width and 0 <= y - origin[1] < height):
        return None
    small = cv2.GaussianBlur(cv2.resize(patch, (max(8, round(width / scale)), max(8, round(height / scale))), interpolation=cv2.INTER_AREA), (3, 3), 0)
    tall, wide = small.shape[:2]
    px, py, short = min(wide - 1, int((x - origin[0]) / scale)), min(tall - 1, int((y - origin[1]) / scale)), min(wide, tall)
    edge = max(2, round(0.03 * short))
    mask = np.full((tall, wide), cv2.GC_PR_BGD, np.uint8)
    cv2.circle(mask, (px, py), round(0.3 * short), cv2.GC_PR_FGD, -1)
    mask[:edge] = mask[-edge:] = cv2.GC_BGD
    mask[:, :edge] = mask[:, -edge:] = cv2.GC_BGD
    cv2.circle(mask, (px, py), max(2, round(0.035 * short)), cv2.GC_FGD, -1)
    cv2.setRNGSeed(1)
    try:
        cv2.grabCut(small, mask, None, np.zeros((1, 65)), np.zeros((1, 65)), 3, cv2.GC_INIT_WITH_MASK)
    except cv2.error:
        return None
    inside = cv2.morphologyEx(((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD)).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    _, parts, sizes, _ = cv2.connectedComponentsWithStats(inside)
    part = parts[py, px]
    if not part:
        return None
    left, top, w, h, area = (int(v) for v in sizes[part])
    if area < 0.02 * wide * tall or area > 0.85 * wide * tall:
        return None                     # a scrap of it, or all there is
    return Target("shape", (origin[0] + left * scale, origin[1] + top * scale, w * scale, h * scale), label="Something in the picture", role="thing", source="vision",
                  extra={"cut_out": True})


def photo_at(patch: np.ndarray, origin: tuple[int, int], x: float, y: float, but: Iterable[Rect] = ()) -> Optional[Target]:
    """The whole photo the point is in: as far as the plain ground around it, on each side. ``but`` is drawn over it, and
    tells nothing about where it ends."""
    import cv2
    scale = max(1.0, max(patch.shape[:2]) / 480)
    small = cv2.resize(patch, (max(8, round(patch.shape[1] / scale)), max(8, round(patch.shape[0] / scale))), interpolation=cv2.INTER_AREA).astype(np.int16)
    tall, wide = small.shape[:2]
    px, py = int((x - origin[0]) / scale), int((y - origin[1]) / scale)
    if not (0 <= px < wide and 0 <= py < tall):
        return None
    free = np.ones((tall, wide), bool)
    for a, b, c, d in but:
        free[max(0, int((b - origin[1]) / scale) - 1):max(0, int((b + d - origin[1]) / scale) + 2), max(0, int((a - origin[0]) / scale) - 1):max(0, int((a + c - origin[0]) / scale) + 2)] = False
    left, right, top, bottom = max(0, px - 12), min(wide, px + 13), max(0, py - 12), min(tall, py + 13)

    def plain(a: int, b: int, c: int, d: int) -> bool:
        strip = small[a:b, c:d][free[a:b, c:d]]
        if not strip.size and small[a:b, c:d].size:
            return False                    # all of it is under something: what comes after that tells
        return strip.size == 0 or int((strip.max(axis=0) - strip.min(axis=0)).max()) <= 6
    STEP, moved = 3, True
    while moved:                        # each side goes out until a strip along all of it has one colour
        moved = False
        if left > 0 and not plain(top, bottom, max(0, left - STEP), left):
            left, moved = max(0, left - STEP), True
        if right < wide and not plain(top, bottom, right, right + STEP):
            right, moved = min(wide, right + STEP), True
        if top > 0 and not plain(max(0, top - STEP), top, left, right):
            top, moved = max(0, top - STEP), True
        if bottom < tall and not plain(bottom, bottom + STEP, left, right):
            bottom, moved = min(tall, bottom + STEP), True
    def bare(a: int, b: int, c: int, d: int) -> bool:
        """Nothing of the photo is seen on this line: it is plain ground, or all of it lies under something."""
        line = small[a:b, c:d][free[a:b, c:d]]
        return line.size == 0 or int((line.max(axis=0) - line.min(axis=0)).max()) <= 6
    # Each side comes back to the last line on which something of the photo is seen. A side goes on under what is drawn
    # over the screen, for the photo may go on under it; where nothing of the photo came after, it ended before that:
    # a column of her windows that stands right beside a photo, taller than the photo, is no part of it.
    while right - 1 > px + 12 and bare(top, bottom, right - 1, right):
        right -= 1
    while left < px - 12 and bare(top, bottom, left, left + 1):
        left += 1
    while bottom - 1 > py + 12 and bare(bottom - 1, bottom, left, right):
        bottom -= 1
    while top < py - 12 and bare(top, top + 1, left, right):
        top += 1
    rect = origin[0] + left * scale, origin[1] + top * scale, (right - left) * scale, (bottom - top) * scale
    if min(rect[2:]) < 70 or not like_a_photo(patch[int(top * scale):int(bottom * scale), int(left * scale):int(right * scale)]):
        return None
    return Target("image", rect, label="", role="photo", source="vision")


def _form(contour, w: int, h: int, cv2) -> str:
    """What its outline is called."""
    corners = len(cv2.approxPolyDP(contour, 0.03 * cv2.arcLength(contour, True), True))
    fill = abs(cv2.contourArea(contour)) / float(w * h)
    if fill > 0.85 and corners <= 6:
        return "rectangle"
    if corners == 3 and fill > 0.3:
        return "triangle"
    if corners >= 6 and 0.68 < fill < 0.86:
        return "circle" if 0.8 < w / h < 1.25 else "ellipse"
    return "shape"


def lines_of(words: list[tuple[str, Rect, tuple]]) -> list[Target]:
    """Words read off the screen, each also part of its line. A word carries its line as ``text``."""
    groups: dict[tuple, list[tuple[str, Rect]]] = {}
    for word, rect, line in words:
        groups.setdefault(line, []).append((word, rect))
    rows: list[tuple[Rect, str, list[tuple[str, Rect]]]] = []
    for members in groups.values():
        members.sort(key=lambda item: item[1][0])
        sentence = " ".join(word for word, _ in members)
        left = min(r[0] for _, r in members)
        top = min(r[1] for _, r in members)
        right = max(r[0] + r[2] for _, r in members)
        bottom = max(r[1] + r[3] for _, r in members)
        rows.append(((left, top, right - left, bottom - top), sentence, members))
    out: list[Target] = []
    for block in blocks_of([(rect, sentence) for rect, sentence, _ in rows]):
        boxed = {"boxed": True} if len(block) > 1 else {}
        for index in block:
            rect, sentence, members = rows[index]
            out += [Target("word", box, label=word, role="word", source="ocr", text=sentence, extra=dict(boxed)) for word, box in members]
            if len(members) > 1:
                out.append(Target("line", rect, label=sentence, role="line", source="ocr", text=sentence, extra=dict(boxed)))
        if len(block) > 1:
            boxes = [rows[index][0] for index in block]
            left, top = min(b[0] for b in boxes), min(b[1] for b in boxes)
            whole = "\n".join(rows[index][1] for index in block)
            out.append(Target("text", (left, top, max(b[0] + b[2] for b in boxes) - left, max(b[1] + b[3] for b in boxes) - top), label=rows[block[0]][1][:120],
                              role="paragraph", source="ocr", text=whole))
    return out


def blocks_of(lines: list[tuple[Rect, str]]) -> list[list[int]]:
    """Which lines are one box of text: each under the last, about as high, and no further down than a line is high."""
    order = sorted(range(len(lines)), key=lambda index: (lines[index][0][1], lines[index][0][0]))
    blocks: list[list[int]] = []
    for index in order:
        x, y, w, h = lines[index][0]
        for block in reversed(blocks):
            a, b, c, d = lines[block[-1]][0]
            shared = min(x + w, a + c) - max(x, a)
            if 0 <= y - (b + d) + 0.35 * min(h, d) and y - (b + d) < 0.9 * max(h, d) and shared > 0.3 * min(w, c) and 0.6 < h / max(d, 1) < 1.7 and abs(x - a) < 3 * max(h, d):
                block.append(index)
                break
        else:
            blocks.append([index])
    return blocks


class WordReader:
    """Reads text off pixels with what the computer already has: Windows' own reader, which is
    fast and needs no download, or Tesseract. With neither, words come from accessibility only."""

    def __init__(self) -> None:
        self.kind: Optional[str] = None
        self.failed = False                     # the last reading: that nothing is written there is not the same as not knowing
        self._engine = None
        if sys.platform == "win32":
            try:
                from winrt.windows.media.ocr import OcrEngine
                self._engine = OcrEngine.try_create_from_user_profile_languages()
                self.kind = "windows" if self._engine else None
            except ImportError:
                pass
        self._tesseract = shutil.which("tesseract")
        if not self.kind and self._tesseract:
            self.kind = "tesseract"

    def read(self, patch: np.ndarray, origin: tuple[int, int]) -> list[Target]:
        self.failed = False
        if not self.kind or patch.size == 0:
            return []
        try:
            words = self._windows(patch) if self.kind == "windows" else self._read_tesseract(patch)
        except Exception as error:  # a reader that fails must not take the reticle with it
            log.info("Reading the screen failed: %s", error)
            self.failed = True
            return []
        return lines_of([(word, (rect[0] + origin[0], rect[1] + origin[1], rect[2], rect[3]), line) for word, rect, line in words])

    def _read_tesseract(self, patch: np.ndarray) -> list[tuple[str, Rect, tuple]]:
        import cv2
        grey = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
        if float(np.median(grey)) < 110:
            grey = 255 - grey  # it reads dark on light far better than the other way round
        scale = 2.0 if max(patch.shape[:2]) < 1000 else 1.0
        if scale != 1.0:
            grey = cv2.resize(grey, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        ok, png = cv2.imencode(".png", grey)
        if not ok:
            return []
        run = subprocess.run([self._tesseract, "stdin", "stdout", "--psm", "11", "tsv"], input=png.tobytes(), capture_output=True,
                             timeout=6, env=_one_thread(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        out = []
        for row in csv.DictReader(io.StringIO(run.stdout.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
            word = (row.get("text") or "").strip()
            try:
                sure = float(row.get("conf") or -1)
                rect = tuple(float(row[name]) / scale for name in ("left", "top", "width", "height"))
            except (TypeError, ValueError, KeyError):
                continue
            if word and sure >= 45 and any(char.isalnum() for char in word):
                out.append((word, rect, (row["block_num"], row["par_num"], row["line_num"])))
        return out

    def _windows(self, patch: np.ndarray) -> list[tuple[str, Rect, tuple]]:
        import asyncio
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import DataWriter

        height, width = patch.shape[:2]
        rgba = np.dstack([patch[:, :, ::-1], np.full((height, width), 255, np.uint8)])
        writer = DataWriter()
        writer.write_bytes(rgba.tobytes())
        bitmap = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8, width, height)

        async def recognise():
            return await self._engine.recognize_async(bitmap)

        found = asyncio.run(recognise())
        out = []
        for index, line in enumerate(found.lines):
            for word in line.words:
                box = word.bounding_rect
                out.append((word.text, (box.x, box.y, box.width, box.height), (index,)))
        return out


def _one_thread() -> dict[str, str]:
    import os
    return {**os.environ, "OMP_THREAD_LIMIT": "1"}  # faster on small pictures, and leaves the other cores alone
