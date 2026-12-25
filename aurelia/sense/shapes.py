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
from typing import Optional

import numpy as np

from .snap import Rect, Target

log = logging.getLogger("aurelia.sense")


def set_threads(count: int) -> None:
    try:
        import cv2
        cv2.setNumThreads(count)
    except ImportError:
        pass


def find_shapes(patch: np.ndarray, origin: tuple[int, int], most: int = 60) -> list[Target]:
    """The boxes of closed shapes in an RGB patch. ``origin`` is where the patch sits on the desktop."""
    try:
        import cv2
    except ImportError:
        return []
    grey = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
    height, width = grey.shape
    # Edges that follow the picture's own contrast, so a dark theme is seen as well as a light one.
    middle = float(np.median(grey))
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
        corners = len(cv2.approxPolyDP(contour, 0.03 * cv2.arcLength(contour, True), True))
        area = abs(cv2.contourArea(contour))
        fill = area / float(w * h)
        if fill > 0.85 and corners <= 6:
            name = "rectangle"
        elif corners == 3 and fill > 0.3:
            name = "triangle"
        elif corners >= 6 and 0.68 < fill < 0.86 and 0.8 < w / h < 1.25:
            name = "circle"
        elif corners >= 6 and 0.68 < fill < 0.86:
            name = "ellipse"
        else:
            name = "shape"
        out.append(Target("shape", (origin[0] + x, origin[1] + y, w, h), label=name, role=name, source="vision"))
        if len(out) >= most:
            break
    return out


def lines_of(words: list[tuple[str, Rect, tuple]]) -> list[Target]:
    """Words read off the screen, each also part of its line. A word carries its line as ``text``."""
    groups: dict[tuple, list[tuple[str, Rect]]] = {}
    for word, rect, line in words:
        groups.setdefault(line, []).append((word, rect))
    out: list[Target] = []
    for members in groups.values():
        members.sort(key=lambda item: item[1][0])
        sentence = " ".join(word for word, _ in members)
        out += [Target("word", rect, label=word, role="word", source="ocr", text=sentence) for word, rect in members]
        if len(members) > 1:
            left = min(r[0] for _, r in members)
            top = min(r[1] for _, r in members)
            right = max(r[0] + r[2] for _, r in members)
            bottom = max(r[1] + r[3] for _, r in members)
            out.append(Target("line", (left, top, right - left, bottom - top), label=sentence, role="line", source="ocr", text=sentence))
    return out


class WordReader:
    """Reads text off pixels with what the computer already has: Windows' own reader, which is
    fast and needs no download, or Tesseract. With neither, words come from accessibility only."""

    def __init__(self) -> None:
        self.kind: Optional[str] = None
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
        if not self.kind or patch.size == 0:
            return []
        try:
            words = self._windows(patch) if self.kind == "windows" else self._read_tesseract(patch)
        except Exception as error:  # a reader that fails must not take the reticle with it
            log.info("Reading the screen failed: %s", error)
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
