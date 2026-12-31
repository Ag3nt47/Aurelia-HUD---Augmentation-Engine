"""Street maps, once the person allows them.

A street map comes in tiles from OpenStreetMap, whose servers then see which area is looked at. So
nothing is loaded until ``on`` is set, which only the person does. What OpenStreetMap asks of an app
is kept: it says what it is, keeps a tile for a week, asks for few at a time and names its source on
the map. An address can be looked up under the same switch.
"""

from __future__ import annotations

import json
import re
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlencode

from PySide6.QtCore import QCoreApplication, QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QImage
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxyFactory, QNetworkProxyQuery, QNetworkReply, QNetworkRequest, QSslConfiguration, QSslSocket

from .. import __version__
from ..mind import fetch
from .paths import data_dir

TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
SEARCH = "https://nominatim.openstreetmap.org/search"
CREDIT = "© OpenStreetMap contributors"
CLIENT = f"Aurelia-HUD/{__version__}"
KEEP_S = 7 * 86400
AT_ONCE, KEPT, MOST_FILES, DEEPEST = 4, 96, 1500, 18


class Streets(QObject):
    arrived = Signal()
    _warmed = Signal()

    def __init__(self, folder: Optional[Path] = None, *, tiles: str = TILES, search: str = SEARCH) -> None:
        super().__init__()
        self.on = False
        self.trouble = ""
        self._tiles, self._search, self._folder = tiles, search, folder
        self._net: Optional[QNetworkAccessManager] = None
        self._have: OrderedDict[tuple, QImage] = OrderedDict()
        self._wanted: OrderedDict[tuple[int, int, int], None] = OrderedDict()
        self._asked: set[tuple[int, int, int]] = set()
        self._failed: dict[tuple[int, int, int], float] = {}
        self._found: dict[str, Optional[tuple[float, float]]] = {}
        self._last_search = -1e9
        self._soon = self._warming = False
        self._proxy: Any = None
        self._warmed.connect(self._go_on)

    @property
    def folder(self) -> Path:
        return self._folder or data_dir() / "tiles"

    def warm(self) -> None:
        """What the first question to the network needs, on a thread of its own: what secure sockets are made of, and which proxy this
        network has. Windows searches for one before every first question, and drawing the first map waited a second and a half for it."""
        if self._warming:
            return
        self._warming = True

        def load() -> None:
            try:
                QSslSocket.supportsSsl()
                QSslConfiguration.defaultConfiguration().caCertificates()
                found = QNetworkProxyFactory.systemProxyForQuery(QNetworkProxyQuery(QUrl(self._tiles.format(z=1, x=0, y=0))))
                self._proxy = found[0] if found else None
            finally:
                self._warming = False
                self._warmed.emit()
        threading.Thread(target=load, name="aurelia-streets", daemon=True).start()

    def _go_on(self) -> None:
        if self._net is not None and self._proxy is not None:
            self._net.setProxy(self._proxy)
        self._pump()

    def _get(self, url: str) -> QNetworkReply:
        if self._net is None:
            self._net = QNetworkAccessManager(self)
            self._net.setTransferTimeout(15000)
            if self._proxy is not None:
                self._net.setProxy(self._proxy)
        request = QNetworkRequest(QUrl(url))
        request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, CLIENT)
        return self._net.get(request)

    # -- tiles ------------------------------------------------------------------------------------------
    def tile(self, z: int, x: int, y: int, dark: str, light: str) -> Optional[QImage]:
        """This tile in the theme's colours, or None while it is on its way."""
        if not self.on or not 0 <= y < 2 ** z:
            return None
        x %= 2 ** z
        key = (z, x, y, dark, light)
        if key in self._have:
            self._have.move_to_end(key)
            return self._have[key]
        path = self.folder / f"{z}-{x}-{y}.png"
        try:
            fresh = time.time() - path.stat().st_mtime < KEEP_S
        except OSError:
            fresh = False
        image = QImage(str(path)) if fresh else QImage()
        if image.isNull():
            if (z, x, y) not in self._asked and not fetch.held and time.monotonic() - self._failed.get((z, x, y), -1e9) > 60:
                self._wanted[(z, x, y)] = None
                while len(self._wanted) > 40:   # the view moved on
                    self._wanted.popitem(last=False)
                if not self._soon:              # never from within the drawing that asked for it
                    self._soon = True
                    QTimer.singleShot(0, self, self._pump)
            return None
        self._have[key] = _tinted(image, dark, light)
        while len(self._have) > KEPT:
            self._have.popitem(last=False)
        return self._have[key]

    def _pump(self) -> None:
        self._soon = False
        while self.on and not self._warming and not fetch.held and self._wanted and len(self._asked) < AT_ONCE:
            spot, _ = self._wanted.popitem(last=True)
            self._asked.add(spot)
            reply = self._get(self._tiles.format(z=spot[0], x=spot[1], y=spot[2]))
            reply.finished.connect(lambda reply=reply, spot=spot: self._came(reply, spot))

    def _came(self, reply: QNetworkReply, spot: tuple[int, int, int]) -> None:
        self._asked.discard(spot)
        body = bytes(reply.readAll()) if reply.error() == QNetworkReply.NetworkError.NoError else b""
        reply.deleteLater()
        if body.startswith(b"\x89PNG") and len(body) < 2_000_000:
            self.trouble = ""
            self.folder.mkdir(parents=True, exist_ok=True)
            (self.folder / f"{spot[0]}-{spot[1]}-{spot[2]}.png").write_bytes(body)
            self._sweep()
        else:
            self.trouble = "Streets cannot be loaded right now."
            self._failed[spot] = time.monotonic()
            self.warm()                         # the computer may be in another network by now
        self._pump()
        self.arrived.emit()

    def _sweep(self) -> None:
        files = list(self.folder.glob("*.png"))
        if len(files) > MOST_FILES:
            for old in sorted(files, key=lambda f: f.stat().st_mtime)[:len(files) - MOST_FILES + 100]:
                old.unlink(missing_ok=True)

    def forget(self) -> None:
        """Turned off: the areas looked at are not kept either."""
        self.on = False
        self._have.clear()
        self._wanted.clear()
        self._found.clear()
        for file in self.folder.glob("*.png"):
            file.unlink(missing_ok=True)

    def close(self) -> None:
        """Ends what is still being fetched. Qt crashes when its network manager goes while the answers it
        gave are still being cleared away, so this waits for them, half a second at most."""
        self.on = False
        self._wanted.clear()
        if self._net is None:
            return
        for reply in self._net.findChildren(QNetworkReply):
            reply.abort()
        ends = time.monotonic() + 0.5
        while self._net.findChildren(QNetworkReply) and time.monotonic() < ends:
            QCoreApplication.sendPostedEvents(None, 0)
            QCoreApplication.processEvents()
            time.sleep(0.002)

    # -- addresses ----------------------------------------------------------------------------------------
    def locate(self, address: str, done: Callable[[Optional[tuple[float, float]]], None]) -> None:
        """Where an address is, as (lat, lon). At most one question a second, and none twice."""
        address = re.sub(r"\s+", " ", address)[:200]
        if not self.on:
            return done(None)
        if address in self._found:
            return done(self._found[address])
        wait = self._last_search + 1.1 - time.monotonic()
        self._last_search = max(time.monotonic(), self._last_search + 1.1)
        QTimer.singleShot(max(0, int(wait * 1000)), self, lambda: self._ask(address, done))

    def _ask(self, address: str, done: Callable[[Optional[tuple[float, float]]], None]) -> None:
        if not self.on or fetch.held:
            return done(None)
        reply = self._get(f"{self._search}?{urlencode({'q': address, 'format': 'jsonv2', 'limit': 1})}")

        def came() -> None:
            spot = None
            try:
                if reply.error() == QNetworkReply.NetworkError.NoError:
                    first = (json.loads(bytes(reply.readAll())) or [None])[0]
                    if first:
                        spot = float(first["lat"]), float(first["lon"])
                    self._found[address] = spot
            except (ValueError, KeyError, TypeError, IndexError):
                pass
            reply.deleteLater()
            done(spot)
        reply.finished.connect(came)


def _tinted(image: QImage, dark: str, light: str) -> QImage:
    """A paper map as lines of light: its greys turned round and given the theme's two colours."""
    grey = image.convertToFormat(QImage.Format.Format_Grayscale8)
    grey.reinterpretAsFormat(QImage.Format.Format_Indexed8)
    a, b = QColor(dark), QColor(light)
    # Paper is near white and its streets only a little darker: the lightest third is spread wide.
    levels = [min(1.0, ((255 - v) / 255) ** 0.62 * 1.05) if v < 252 else 0.42 for v in range(256)]
    grey.setColorTable([QColor(*(round(p + (q - p) * t) for p, q in zip(a.getRgb()[:3], b.getRgb()[:3]))).rgb() for t in levels])
    return grey.convertToFormat(QImage.Format.Format_RGB32)


_only: Optional[Streets] = None


def streets() -> Streets:
    """The one all maps share."""
    global _only
    if _only is None:
        _only = Streets()
    return _only
