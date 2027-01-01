"""Writes aurelia/data/flags.npz: which colour stands where on each country's flag.

    PYTHONPATH=. python tools/build_flags.py FOLDER EYES

FOLDER holds the drawings of flag-icons (https://github.com/lipis/flag-icons, MIT, as npm gives it: ``npm pack flag-icons``), one
SVG of 4 to 3 for each code. Of each only a small chart of colours is kept, 48 by 32, in the nine colours flags are made of. EYES holds the naming files
of aurelia.mind.eyes: how the name of each flag reads to the recogniser is kept beside the charts.
"""

import os
import sys
from pathlib import Path

import numpy as np

from aurelia.mind.eyes import Eyes
from aurelia.mind.flags import COLOURS, FINE, _INKS, _MORE, _the, name_of
from aurelia.mind.places import _countries

#: Of these the drawing shows the flag of the country they belong to, or nobody flies one by itself.
LEFT_OUT = {"AC", "AQ", "AN", "BL", "BQ", "BV", "CP", "CS", "DG", "EA", "GF", "GP", "HM", "IC", "MF", "MQ", "PM", "RE", "SJ", "TA", "TF", "UM", "YT", "WF", "EH", "SH"}


WAYS = ("the flag of {}", "a photo of the flag of {} waving in the wind", "the national flag of {} on a building")
#: What the finder takes for flags, and is none.
NONE = ("a red cloth", "a green roof", "clothes on a washing line", "an advertising banner", "a street sign", "the sky", "an awning", "a painted wall", "a shirt", "a car", "a building", "a train", "a logo", "grass",
        "a tarpaulin", "a colourful flag of a shop", "prayer flags", "a football club flag")


def main(folder: Path, eyes: Path) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    app = QGuiApplication.instance() or QGuiApplication([])
    import cv2
    wide, tall = FINE[0] * 6, FINE[1] * 6
    inks = np.array([ink for c in COLOURS for ink in _INKS[c]], np.float32)
    lab = lambda rgb: cv2.cvtColor((rgb.reshape(-1, 1, 3) / 255).astype(np.float32), cv2.COLOR_RGB2LAB).reshape(-1, 3)
    codes, charts = [], []
    for code in sorted({*_countries(), *_MORE} - LEFT_OUT):
        file = folder / f"{code.lower()}.svg"
        if not file.is_file():
            print("no drawing of", code)
            continue
        image = QImage(wide, tall, QImage.Format.Format_RGB888)
        image.fill(0xFFFFFF)
        painter = QPainter(image)
        QSvgRenderer(str(file)).render(painter, QRectF(0, 0, wide, tall))
        painter.end()
        seen = np.frombuffer(image.constBits(), np.uint8).reshape(tall, -1)[:, :wide * 3].reshape(-1, 3)
        near = np.linalg.norm(lab(seen.astype(np.float32))[:, None] - lab(inks)[None], axis=2).argmin(1).reshape(tall, wide) // 2
        shares = np.stack([(near == n) for n in range(len(COLOURS))]).reshape(len(COLOURS), FINE[1], 6, FINE[0], 6).mean((2, 4))
        codes.append(code)
        charts.append(shares.argmax(0).astype(np.uint8))
    del app
    target = Path(__file__).resolve().parent.parent / "aurelia" / "data" / "flags.npz"
    rows = Eyes(2, eyes)._embed([way.format(_the(name_of(code))) for code in codes for way in WAYS] + [f"a photo of {what}" for what in NONE])
    table = np.vstack([rows[:len(codes) * len(WAYS)].reshape(len(codes), len(WAYS), -1).mean(1), rows[len(codes) * len(WAYS):]])
    table /= np.linalg.norm(table, axis=1, keepdims=True)
    np.savez_compressed(target, codes=np.array(codes), charts=np.stack(charts), table=np.round(table * 127 / np.abs(table).max()).astype(np.int8))
    print(len(codes), "flags,", round(target.stat().st_size / 1e3), "kB")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
