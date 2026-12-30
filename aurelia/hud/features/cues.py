"""The line out of the house, by ear: a soft falling sound when the network is gone, the same turned round when it is back.

The system tells of it when it happens; nothing is asked, and nothing is sent to find out. A line that is back within a few
seconds is not worth a word. All other sounds are played where their event is (see ``hud/sounds.py``).
"""

from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import QTimer

from . import Feature

log = logging.getLogger("aurelia.hud")
SETTLES_MS = 5000


class Line(Feature):
    key = "cues"

    def setup(self) -> None:
        self.told = self.there = True
        self.info: Any = None
        self._settles = QTimer(self, singleShot=True, interval=SETTLES_MS)
        self._settles.timeout.connect(self._tell)

    def start(self) -> None:
        try:
            from PySide6.QtNetwork import QNetworkInformation
            if QNetworkInformation.loadBackendByFeatures(QNetworkInformation.Feature.Reachability):
                self.info = QNetworkInformation.instance()
                self.info.reachabilityChanged.connect(self._changed)
                self.told = self.there = self._is(self.info.reachability())
        except Exception as error:              # no such thing on this desktop: then there is no such sound
            log.info("The network does not tell of itself: %s", error)

    def stop(self) -> None:
        self._settles.stop()
        if self.info is not None:
            self.info.reachabilityChanged.disconnect(self._changed)
            self.info = None

    @staticmethod
    def _is(reach: Any) -> bool:
        return reach.name != "Disconnected"

    def _changed(self, reach: Any) -> None:
        self.there = self._is(reach)
        self._settles.start()

    def _tell(self) -> None:
        if self.there == self.told:
            return
        self.told = self.there
        if self.hud.ignoring or self.hud.prompted:
            return
        self.hud.sounds.play("online" if self.there else "fallback")
        self.hud.manager.caption.say("The network is back." if self.there else "The network is gone.", tag="NETWORK", controls=False, linger_ms=4000)
