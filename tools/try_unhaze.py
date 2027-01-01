"""How often hazy lettering in a video is read right from six pictures of it, wrong, or not at all.

    PYTHONPATH=. python tools/try_unhaze.py FOLDER      # FOLDER holds abilities/reader, and reader_latin where she has it

Words and numbers are drawn, then each of six pictures is moved a little, smeared by another length, made hazy, small and noisy, and pressed
into a JPEG, as a poor video does. ``clear`` with the later pictures is what was there before.
"""

import random
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from aurelia.mind.abilities import Abilities
from aurelia.mind.clearing import LIKELY, SURE, clear
from aurelia.mind.nets import Nets
from aurelia.mind.unhaze import key, unhaze

FONTS = (cv2.FONT_HERSHEY_DUPLEX, cv2.FONT_HERSHEY_SIMPLEX, cv2.FONT_HERSHEY_TRIPLEX, cv2.FONT_HERSHEY_COMPLEX)
WORDS = "HARBOUR BAKERY FREIGHT Transport Museum GLOBAL EXPRESS Market Hotel MARITIM WINTER Ferry SILVER LINE Coffee CITY BANK Oceanic CARGO".split()


def smeared(rng: random.Random) -> tuple[str, list[np.ndarray], tuple[float, float]]:
    """The text, six pictures of it, and how it moves."""
    text = " ".join(rng.sample(WORDS, rng.choice((1, 1, 2)))) if rng.random() < 0.55 else "".join(rng.choices("0123456789", k=rng.randint(2, 5)))
    font = rng.choice(FONTS)
    (w, h), _ = cv2.getTextSize(text, font, 3, 9)
    dark = rng.random() < 0.5
    sheet = np.full((h + 70, w + 90, 3), rng.randint(150, 250) if dark else rng.randint(20, 90), np.uint8)
    cv2.putText(sheet, text, (45, h + 35), font, 3, (rng.randint(0, 70),) * 3 if dark else (rng.randint(170, 255),) * 3, 9, cv2.LINE_AA)
    tall, haze, smear = rng.randint(12, 36), rng.uniform(0.05, 0.14), rng.uniform(0.0, 0.45)
    tilt, strips = rng.uniform(-6, 6), []
    for _ in range(6):
        move = cv2.getRotationMatrix2D((sheet.shape[1] / 2, sheet.shape[0] / 2), tilt + rng.uniform(-0.7, 0.7), 1.0)
        move[:, 2] += rng.uniform(-0.1, 0.1) * h, rng.uniform(-0.1, 0.1) * h
        poor = cv2.warpAffine(sheet, move, sheet.shape[1::-1], borderMode=cv2.BORDER_REPLICATE)
        if (long := round(smear * rng.uniform(0.3, 1.3) * h)) >= 2:
            poor = cv2.blur(poor, (long, 1))
        poor = cv2.GaussianBlur(poor, (0, 0), haze * h * rng.uniform(0.8, 1.2))
        poor = cv2.resize(poor, None, fx=tall / h, fy=tall / h, interpolation=cv2.INTER_AREA)
        noise = np.random.default_rng(rng.randrange(10**6)).normal(0, rng.uniform(1, 7), poor.shape)
        poor = np.clip(poor + noise, 0, 255).astype(np.uint8)
        strips.append(cv2.imdecode(cv2.imencode(".jpg", poor, [cv2.IMWRITE_JPEG_QUALITY, rng.randint(45, 85)])[1], cv2.IMREAD_COLOR))
    return text, strips, (smear * tall / 0.02, 0.0)


def main() -> None:
    nets, rng = Nets(Abilities(folder=Path(sys.argv[1]) if len(sys.argv) > 1 else None), 1), random.Random(11)
    rows: dict[str, list[tuple[bool, float, float]]] = {"before": [], "unhaze": []}
    for _ in range(100):
        text, strips, speed = smeared(rng)
        for name, way in (("before", lambda: clear(nets, strips[0], more=strips[1:])), ("unhaze", lambda: unhaze(nets, strips, speed))):
            began = time.monotonic()
            got = way()
            rows[name].append((key(got.text) == key(text) and "?" not in got.text, 0.0 if "?" in got.text or not got.text else got.chance, time.monotonic() - began))
    for name, of in rows.items():
        for least in (LIKELY, SURE):
            told = [right for right, chance, _ in of if chance >= least]
            print(f"{name}, from {least:.0%} on: {sum(told)} right, {len(told) - sum(told)} wrong, {len(of) - len(told)} not clear")
        print(f"  {np.mean([took for *_, took in of]):.2f} s each, {max(took for *_, took in of):.2f} s at most")


if __name__ == "__main__":
    main()
