"""The reticle on its own, over a panel of things to lock on to: ``python -m aurelia.reticle.demo``.

Nothing of the screen is read here; the panel says itself what is under the pointer. ``--slow 8``
shows the design at an eighth of its speed.
"""

from __future__ import annotations

import argparse
import sys
import time

from PySide6.QtCore import QRectF, QTimer
from PySide6.QtWidgets import QApplication, QGridLayout, QLabel, QLineEdit, QPushButton, QWidget

from ..sense.snap import Target
from ..sense.watch import Focus
from ..spatial import themes
from ..spatial.comfort import less_motion
from . import space
from .motion import Timing
from .window import Reticle


class Panel(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Aurelia reticle")
        self.setStyleSheet("QWidget { background: #0b1016; color: #cfe9f5; font-size: 15px } QPushButton, QLineEdit { border: 1px solid #2b4656; padding: 14px }")
        grid = QGridLayout(self)
        grid.setContentsMargins(60, 90, 60, 60)
        grid.setSpacing(46)
        things = (QPushButton("Launch"), QPushButton("Hold"), QLabel("Friday"), QLineEdit("The Falcon release moves to Friday."), QPushButton("A much larger control\nwith two lines"), QLabel("Sam"))
        for index, thing in enumerate(things):
            grid.addWidget(thing, index // 3, index % 3)
        self.resize(900, 460)


def under(app: QApplication, point) -> Target | None:
    widget = app.widgetAt(point)
    if widget is None or isinstance(widget, Panel) or not isinstance(widget.window(), Panel):
        return None
    corner = widget.mapToGlobal(widget.rect().topLeft())
    rect = space.rect_to_pixels(QRectF(corner.x(), corner.y(), widget.width(), widget.height()))
    kind = "control" if isinstance(widget, QPushButton) else "field" if isinstance(widget, QLineEdit) else "word"
    return Target(kind, rect, widget.text().replace("\n", " "), app="demo", window="demo")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m aurelia.reticle.demo", description=__doc__.split("\n")[0])
    parser.add_argument("--slow", type=float, default=1.0, help="how many times slower than real")
    parser.add_argument("--theme", default="aurelia")
    parser.add_argument("--hz", type=int, default=60)
    parser.add_argument("--no-motion", action="store_true", help="as when the system asks for less motion")
    parser.add_argument("--touch", choices=["auto", "on", "off"], default="auto")
    options = parser.parse_args(argv)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    panel = Panel()
    panel.show()
    reticle = Reticle(themes.resolve(options.theme), hz=options.hz, motion=not (options.no_motion or less_motion()), touch=options.touch, timing=Timing(),
                      clock=lambda: time.perf_counter() * 1000 / max(0.1, options.slow))
    seen: list = [None, 0.0, None]  # the target, since when, and what the reticle was last told

    def look() -> None:
        target = under(app, reticle._pointer())
        if (target and target.key()) != (seen[0] and seen[0].key()):
            seen[:2] = target, time.monotonic()
        told = (target and target.key(), target is not None and time.monotonic() - seen[1] >= 0.14)
        if told != seen[2]:
            seen[2] = told
            reticle.show_focus(Focus(target, told[1]))

    sense = QTimer(panel)
    sense.timeout.connect(look)
    sense.start(40)
    app.aboutToQuit.connect(reticle.close)
    reticle.start()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
