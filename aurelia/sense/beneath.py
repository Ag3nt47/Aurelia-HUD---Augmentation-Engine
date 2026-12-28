"""What lies under Aurelia's own windows, on Windows.

Her windows may lie over a photo, a game or a page she is reading. Windows can be asked to draw another
program's window by itself, as if nothing were in front of it; the hidden part is taken from there. Asked only
for what is hidden, and never so often that it costs more than a quarter of the time.
"""

from __future__ import annotations

import logging
import sys
import time
from typing import Any, Iterable, Optional

import numpy as np


def rgb(shot: np.ndarray) -> np.ndarray:
    """Blue, green, red and a fourth byte, as screens hand it over, to red, green, blue. By OpenCV where it is there:
    numpy copies backwards byte by byte, which took a ninth of all her senses' time."""
    try:
        import cv2
    except ImportError:
        return shot[:, :, 2::-1].copy()
    return cv2.cvtColor(shot, cv2.COLOR_BGRA2RGB)

log = logging.getLogger("aurelia.sense")

FRESH_S = 0.06      # a drawing this young is as good as a new one
OLD_S = 0.5         # one older than this is not used any more
SHARE = 0.25        # of the time it may take
MOST = 3            # windows, one behind the other, that are asked


def fits(drawn: np.ndarray, fresh: np.ndarray, open_: np.ndarray) -> bool:
    """Whether a window drawn by itself is what one sees where nothing hides it. A protected one comes out black."""
    if not open_.any():
        return bool(drawn.any())
    apart = np.abs(drawn[open_].astype(np.int16) - fresh[open_].astype(np.int16)).max(axis=1)
    return float((apart > 40).mean()) < 0.25


class Beneath:
    """Use it from one thread. ``own``: the processes whose windows are hers."""

    def __init__(self, own: Iterable[int]) -> None:
        import ctypes
        from ctypes import wintypes
        from .elements import _Desktop
        self._c, self._w = ctypes, wintypes
        self.own = set(own)
        self._desktop = _Desktop()
        user, gdi = self._desktop.user, ctypes.WinDLL("gdi32")
        user.PrintWindow.argtypes, user.PrintWindow.restype = (wintypes.HWND, wintypes.HDC, wintypes.UINT), wintypes.BOOL
        user.GetDC.argtypes, user.GetDC.restype = (wintypes.HWND,), wintypes.HDC
        user.ReleaseDC.argtypes = (wintypes.HWND, wintypes.HDC)
        gdi.CreateCompatibleDC.argtypes, gdi.CreateCompatibleDC.restype = (wintypes.HDC,), wintypes.HDC
        gdi.CreateDIBSection.argtypes = (wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD)
        gdi.CreateDIBSection.restype = wintypes.HBITMAP
        gdi.SelectObject.argtypes, gdi.SelectObject.restype = (wintypes.HDC, wintypes.HGDIOBJ), wintypes.HGDIOBJ
        gdi.DeleteObject.argtypes = (wintypes.HGDIOBJ,)
        gdi.DeleteDC.argtypes = (wintypes.HDC,)
        self._user, self._gdi = user, gdi
        self._kept: dict[int, tuple[float, tuple, np.ndarray]] = {}     # window: when, where, its picture
        self._not_before, self._may = 0.0, True

    def windows(self) -> Iterable[int]:
        """Other programs' windows, topmost first."""
        for handle in self._desktop.handles():
            if self._desktop.shown(handle) and self._desktop.pid(handle) not in self.own:
                yield handle

    def pid(self, handle: int) -> int:
        return self._desktop.pid(handle)

    def seen(self, handle: int) -> tuple[int, int, int, int]:
        """Where one sees it."""
        return self._desktop.rect(handle)

    def _rect(self, handle: int) -> tuple[int, int, int, int]:
        """With its invisible border, for that is drawn along."""
        box = self._w.RECT()
        self._user.GetWindowRect(handle, self._c.byref(box))
        return box.left, box.top, box.right - box.left, box.bottom - box.top

    def drawn(self, handle: int, rect: tuple) -> Optional[np.ndarray]:
        """The window by itself (red, green, blue)."""
        now, began = time.monotonic(), time.perf_counter()
        kept = self._kept.get(handle)
        if kept and kept[1] == rect and (now - kept[0] < FRESH_S or not self._may and now - kept[0] < OLD_S):
            return kept[2]
        if not self._may or self._user.IsHungAppWindow(handle):
            return None
        picture = self._draw(handle, rect[2], rect[3])
        self._took += time.perf_counter() - began
        if picture is not None:
            self._kept = {key: value for key, value in self._kept.items() if now - value[0] < OLD_S}
            self._kept[handle] = (time.monotonic(), rect, picture)
        return picture

    def _draw(self, handle: int, width: int, height: int) -> Optional[np.ndarray]:
        import struct
        user, gdi, c = self._user, self._gdi, self._c
        head = struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
        screen = user.GetDC(None)
        memory = gdi.CreateCompatibleDC(screen)
        bits = c.c_void_p()
        bitmap = gdi.CreateDIBSection(screen, head, 0, c.byref(bits), None, 0)
        try:
            if not bitmap or not bits:
                return None
            before = gdi.SelectObject(memory, bitmap)
            ok = user.PrintWindow(handle, memory, 2)        # 2: also what a graphics card drew
            gdi.GdiFlush()
            picture = rgb(np.ctypeslib.as_array(c.cast(bits, c.POINTER(c.c_ubyte)), (height, width, 4))) if ok else None
            gdi.SelectObject(memory, before)
            return picture
        finally:
            if bitmap:
                gdi.DeleteObject(bitmap)
            gdi.DeleteDC(memory)
            user.ReleaseDC(None, screen)

    def fill(self, fresh: np.ndarray, left: int, top: int, hidden: np.ndarray, sure: bool = False) -> np.ndarray:
        """Puts what is really there into the hidden part of a picture that begins at this corner of the screen.
        Returns what stays hidden. ``sure``: this one matters, whatever it costs."""
        self._may, self._took = sure or time.monotonic() >= self._not_before, 0.0
        try:
            return self._fill(fresh, left, top, hidden)
        finally:
            if self._took:
                self._not_before = time.monotonic() + self._took * (1 / SHARE - 1)

    def _fill(self, fresh: np.ndarray, left: int, top: int, hidden: np.ndarray) -> np.ndarray:
        height, width = hidden.shape
        left_over, open_ = hidden.copy(), ~hidden
        free = np.ones_like(hidden)         # where no window further up has been
        asked = 0
        for handle in self.windows():
            rect = self._rect(handle)
            x, y = rect[0] - left, rect[1] - top
            seen = self._desktop.rect(handle)
            a, b, c, d = max(0, seen[0] - left), max(0, seen[1] - top), min(width, seen[0] + seen[2] - left), min(height, seen[1] + seen[3] - top)
            if c <= a or d <= b:
                continue
            piece = (slice(b, d), slice(a, c))
            wanted = left_over[piece] & free[piece]
            if wanted.any():
                asked += 1
                picture = self.drawn(handle, rect)
                if picture is not None:
                    part = picture[b - y:d - y, a - x:c - x]
                    if part.shape[:2] == wanted.shape and fits(part, fresh[piece], open_[piece] & free[piece]):
                        fresh[piece][wanted] = part[wanted]
                        left_over[piece] &= ~wanted
            free[piece] = False
            if asked >= MOST or not (left_over & free).any():
                break
        return left_over


def open_beneath(own: Iterable[int]) -> Optional[Any]:
    if sys.platform != "win32":
        return None
    try:
        return Beneath(own)
    except Exception as error:
        log.warning("What lies under my own windows cannot be asked for (%s).", type(error).__name__)
        return None
