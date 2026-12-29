"""What Windows' own reader makes of lettering on things in photos: makers on helmets, numbers on aircraft."""

import json
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy

from aurelia.mind.eyes import Guess
from aurelia.mind.lookup import TAIL
from aurelia.mind.scholar import Scholar
from aurelia.sense.shapes import WordReader

me = SimpleNamespace(reader=WordReader())
print("reader", me.reader.kind)


def photo(number):
    with urllib.request.urlopen(f"https://s3.amazonaws.com/open-images-dataset/validation/{number}.jpg", timeout=25) as reply:
        return cv2.imdecode(numpy.frombuffer(reply.read(), numpy.uint8), cv2.IMREAD_COLOR)


for number, box in (("9c9417e24b422e47", (512, 0, 512, 512)), ("6022a450df278025", (478, 0, 307, 307)), ("65e09a0b34a86860", (478, 0, 307, 307)), ("d672a62768a6c629", (239, 0, 307, 307)), ("f00f30818fb46708", (0, 0, 900, 600))):
    picture = photo(number)
    x, y, w, h = box
    large = cv2.resize(picture[y:y + h, x:x + w], None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)[..., ::-1].copy()
    print("MADE", number, Scholar._made_by(me, picture, Guess("Bicycle helmet", "thing", 0.12), box).name, "| read:", [t.label for t in me.reader.read(large, (0, 0)) if t.kind == "word"][:14], flush=True)
planes = json.loads((Path(__file__).parent / "photos.json").read_text(encoding="utf-8")).get("planes", [])
for number, _ in planes[:70]:
    try:
        words = [t.label.upper().strip(" .,:;|'\"") for t in me.reader.read(photo(number)[..., ::-1].copy(), (0, 0)) if t.kind == "word"]
    except OSError:
        continue
    if any(TAIL.fullmatch(w) for w in words):
        print("TAIL", number, [w for w in words if TAIL.fullmatch(w)], flush=True)
