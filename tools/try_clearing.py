"""How often a hazy number is read right, and whether her percentage means what it says.

    PYTHONPATH=. python tools/try_clearing.py [FOLDER]      # FOLDER holds abilities/reader and abilities/sharpener

Numbers are drawn, then blurred, shrunk, made noisy and pressed into a JPEG, as a poor video does.
"""

import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from aurelia.mind.abilities import Abilities
from aurelia.mind.clearing import SURE, clear, plain
from aurelia.mind.nets import Nets

FONTS = (cv2.FONT_HERSHEY_DUPLEX, cv2.FONT_HERSHEY_SIMPLEX, cv2.FONT_HERSHEY_TRIPLEX, cv2.FONT_HERSHEY_COMPLEX)


def plate(rng: random.Random) -> tuple[str, np.ndarray]:
    letter, digit = (lambda n: "".join(rng.choices("ABCDEFGHJKLMNPRSTUVWXYZ", k=n))), (lambda n: "".join(rng.choices("0123456789", k=n)))
    text = rng.choice((f"{letter(3)} {digit(4)}", f"N{digit(3)}{letter(2)}", f"{letter(1)}-{letter(4)}", f"{digit(5)}", f"{letter(2)}{digit(2)} {letter(3)}"))
    dark = rng.random() < 0.6
    paper, ink = ((rng.randint(190, 250),) * 3, (rng.randint(0, 60),) * 3) if dark else ((rng.randint(20, 90),) * 3, (rng.randint(200, 255),) * 3)
    font = rng.choice(FONTS)
    (w, h), _ = cv2.getTextSize(text, font, 3, 8)
    picture = np.full((h + 50, w + 60, 3), paper, np.uint8)
    cv2.putText(picture, text, (30, h + 25), font, 3, ink, 8, cv2.LINE_AA)
    return text, picture


def spoil(picture: np.ndarray, rng: random.Random, how: float) -> np.ndarray:
    spread = how * rng.uniform(2, 7)
    if rng.random() < 0.4:
        size = max(3, int(spread * 3) | 1)
        smear = np.zeros((size, size), np.float32)
        smear[size // 2] = 1 / size
        picture = cv2.filter2D(picture, -1, smear)
    else:
        picture = cv2.GaussianBlur(picture, (0, 0), max(0.3, spread))
    tall = max(9, round(48 - how * rng.uniform(22, 38)))
    picture = cv2.resize(picture, (max(16, round(picture.shape[1] * tall / picture.shape[0])), tall), interpolation=cv2.INTER_AREA)
    noise = np.random.default_rng(rng.randrange(10**6)).normal(0, how * 14, picture.shape)
    picture = np.clip(picture + noise, 0, 255).astype(np.uint8)
    return cv2.imdecode(cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, round(90 - how * 45)])[1], cv2.IMREAD_COLOR)


def some(part: int) -> list[tuple]:
    nets = Nets(Abilities(folder=Path(sys.argv[1]) if len(sys.argv) > 1 else None), 1)
    rng, rows = random.Random(47 + part), []
    for _ in range(60):
        text, picture = plate(rng)
        poor = spoil(picture, rng, rng.uniform(0.7, 1.35))
        alone, got = nets.line(poor, turned=False), clear(nets, poor)
        sharp = next((read for way, read in got.ways if way == "Sharpened"), "")
        rows.append((plain(alone[0]) == plain(text), plain(sharp) == plain(text), plain(got.text) == plain(text), got.chance, alone[1]))
    return rows


def main() -> None:
    with ProcessPoolExecutor(4) as pool:
        rows = [row for part in pool.map(some, range(4)) for row in part]
    share = lambda n, of=rows: f"{np.mean([r[n] for r in of]):.0%}"
    print(f"{len(rows)} numbers. Read as they are: {share(0)} right; only sharpened: {share(1)}; every way and a vote: {share(2)}")
    for low, high in ((0, 0.3), (0.3, 0.6), (0.6, SURE), (SURE, 1.01)):
        for name, right, column in (("vote", 2, 3), ("the reader alone", 0, 4)):
            part = [r for r in rows if low <= r[column] < high]
            print(f"  {name} {low:.0%} to {high:.0%}: {len(part)} numbers" + (f", {share(right, part)} right" if part else ""))


if __name__ == "__main__":
    main()
