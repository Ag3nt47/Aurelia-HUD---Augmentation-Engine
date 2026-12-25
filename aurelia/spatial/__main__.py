"""Starts the storyline HUD.

    python -m aurelia.spatial                    host the scene bus and wait for storylines
    python -m aurelia.spatial --demo             also play a sample storyline, to see it work
    python -m aurelia.spatial --demo cards       linked cards: a table, a chart, numbers and a pipeline, then a newer version
    python -m aurelia.spatial --demo answers     cards that ask: changes to review, an approval, a vote and a form
    python -m aurelia.spatial --demo plan        a board, a task tree, a grid of checks and a schedule
    python -m aurelia.spatial --theme netrunner  aurelia, netrunner, glassos, retro84, glass, or a token file

It lives in the notification area: brief me on the story so far, mute the voice, snooze, change
theme, clear the journal, quit. Needs PySide6; speech also needs the QtTextToSpeech add-on.
"""

from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
from datetime import time as clock_time
from pathlib import Path
from typing import Optional


def _quiet_hours(text: str) -> tuple[clock_time, clock_time]:
    try:
        start, end = text.split("-")
        return clock_time.fromisoformat(start.strip()), clock_time.fromisoformat(end.strip())
    except ValueError:
        raise argparse.ArgumentTypeError("give quiet hours as HH:MM-HH:MM, for example 22:00-07:00") from None


#: The sample storylines, by the name ``--demo`` takes. Each is a fixture of the scene contract.
#: A second file is a newer version of some windows, sent a while after the first.
DEMOS = {
    "story": ("scene-spawn.json", None),
    "cards": ("scene-spawn-cards.json", "scene-spawn-cards-update.json"),
    "answers": ("scene-spawn-cards-answer.json", None),
    "plan": ("scene-spawn-cards-plan.json", None),
}
DEMO_UPDATE_MS = 30000


def main(argv: Optional[list[str]] = None) -> int:
    from . import themes
    from .wire_bus import DEFAULT_PORT

    parser = argparse.ArgumentParser(prog="python -m aurelia.spatial", description="The Aurelia storyline HUD.")
    parser.add_argument("--theme", default=None, help=f"{', '.join(themes.THEMES)}, or the path of a token file")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="the scene bus port on this computer (default 8765)")
    parser.add_argument("--join", action="store_true", help="plug into a bus that is already running rather than hosting one")
    parser.add_argument("--mute", action="store_true", help="captions only, no voice")
    parser.add_argument("--quiet", type=_quiet_hours, metavar="HH:MM-HH:MM", help="hours when storylines wait in the dock")
    parser.add_argument("--no-motion", action="store_true", help="no animation")
    parser.add_argument("--no-journal", action="store_true", help="do not keep the story-so-far file")
    parser.add_argument("--demo", nargs="?", const="story", choices=list(DEMOS), metavar="NAME",
                        help=f"play a sample storyline once the HUD is up: {', '.join(DEMOS)} (default story)")
    parser.add_argument("--verbose", action="store_true")
    options = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO if options.verbose else logging.WARNING, format="%(name)s: %(message)s")

    try:
        from PySide6.QtCore import QSettings, QTimer
        from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
        from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon
    except ImportError:
        print("The HUD needs PySide6:  python -m pip install \"PySide6-Essentials>=6.8\" websockets pydantic", file=sys.stderr)
        return 2
    from .briefing import BriefingPolicy
    from .journal import Journal
    from .scene_manager import SceneManager
    from .wire_client import WireClient

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Aurelia HUD")
    app.setOrganizationName("Aurelia")
    app.setQuitOnLastWindowClosed(False)
    settings = QSettings()
    theme = options.theme or settings.value("theme", "aurelia")
    try:
        themes.resolve(theme)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    policy = BriefingPolicy(muted=options.mute or settings.value("muted", False, type=bool))
    if options.quiet:
        policy.quiet_from, policy.quiet_to = options.quiet
    manager = SceneManager(theme, policy=policy, journal=Journal(enabled=not options.no_journal), motion=not options.no_motion)
    client = WireClient(host_bus=not options.join, port=options.port)
    client.message.connect(manager.handle)
    manager.outbound.connect(client.send)
    client.refused.connect(lambda reason: print(f"The scene bus refused the HUD: {reason}", file=sys.stderr))
    client.start()

    pixmap = QPixmap(64, 64)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QColor("#00f0ff"))
    painter.setBrush(QColor("#0a0e14"))
    painter.drawEllipse(6, 6, 52, 52)
    painter.setBrush(QColor("#00f0ff"))
    painter.drawEllipse(24, 24, 16, 16)
    painter.end()
    tray = None
    if QSystemTrayIcon.isSystemTrayAvailable():
        tray = QSystemTrayIcon(QIcon(pixmap), app)
        menu = QMenu()
        menu.addAction("Brief me on the story so far", manager.brief_me)
        mute = QAction("Voice off", menu, checkable=True, checked=policy.muted)

        def set_muted(muted: bool) -> None:
            manager.set_muted(muted)
            settings.setValue("muted", muted)

        mute.toggled.connect(set_muted)
        menu.addAction(mute)
        menu.addAction("Snooze for 30 minutes", lambda: manager.snooze(30))
        theme_menu = menu.addMenu("Theme")

        def set_theme(name: str) -> None:
            manager.set_theme(name)
            settings.setValue("theme", name)

        for name in themes.THEMES:
            theme_menu.addAction(name.capitalize(), lambda name=name: set_theme(name))
        menu.addAction("Clear the storyline journal", manager.journal.clear)
        menu.addSeparator()
        menu.addAction("Quit Aurelia HUD", app.quit)
        tray.setContextMenu(menu)
        tray.setToolTip("Aurelia HUD")
        tray.show()

    if options.demo:
        fixtures = Path(__file__).resolve().parents[2] / "wire" / "scene" / "v1" / "fixtures"
        first, later = DEMOS[options.demo]
        try:
            scene = json.loads((fixtures / first).read_text(encoding="utf-8"))
            update = json.loads((fixtures / later).read_text(encoding="utf-8")) if later else None
        except (OSError, ValueError):
            print(f"The sample storyline was not found in {fixtures}.", file=sys.stderr)
        else:
            scene.pop("anchor", None)  # open around the pointer, wherever it is
            QTimer.singleShot(900, lambda: manager.handle({**scene, "provider": "demo"}))
            if update:
                # A newer version of two cards, to show them change where they stand.
                QTimer.singleShot(DEMO_UPDATE_MS, lambda: manager.handle({**update, "provider": "demo"}))

    def shutdown() -> None:
        manager.shutdown()
        client.stop()

    app.aboutToQuit.connect(shutdown)
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    wake = QTimer()
    wake.start(250)
    wake.timeout.connect(lambda: None)  # lets Ctrl+C reach Python while Qt's loop runs
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
