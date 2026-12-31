"""Whether two readers side by side get through the pictures of a paused video quicker than one, on this computer. By turns, so
that a computer that is slower just then is slower for both."""

import json
import os
import threading
import time
import urllib.request
from pathlib import Path

import cv2
import numpy

from aurelia.mind import closer
from aurelia.mind.abilities import Abilities
from aurelia.mind.nets import Nets


def photo(number):
    with urllib.request.urlopen(f"https://s3.amazonaws.com/open-images-dataset/validation/{number}.jpg", timeout=25) as reply:
        return cv2.imdecode(numpy.frombuffer(reply.read(), numpy.uint8), cv2.IMREAD_COLOR)[..., ::-1].copy()


def main():
    abilities = Abilities()
    if not abilities.has("reader"):
        abilities.fetch("reader")
    pictures = []
    known = json.loads((Path(__file__).parent / "photos.json").read_text(encoding="utf-8"))
    for number in [*(one[0] for one in known["album"].values()), *(one[0] for one in known["blind"])]:
        try:
            pictures.append(cv2.resize(photo(number), (1920, 1080)))
        except OSError:
            continue
        if len(pictures) == 6:
            break
    print("READERS cores", os.cpu_count(), "pictures", len(pictures), flush=True)
    all_read = {}
    for threads in (2, 3):
        nets = Nets(abilities, threads)
        for _ in closer.pieces(nets, pictures[0]):
            pass
        for readers in (1, 2, 1, 2):
            read = {}

            def go(mine):
                for n in mine:
                    read[n] = sorted(one.text for new in closer.pieces(nets, pictures[n]) for one in new)
            began = time.perf_counter()
            going = [threading.Thread(target=go, args=(range(k, len(pictures), readers),)) for k in range(readers)]
            for one in going:
                one.start()
            for one in going:
                one.join()
            took = (time.perf_counter() - began) / len(pictures)
            print(f"READERS {readers} with {threads} threads: {took:.2f} s a picture; the same words: {all_read.setdefault('first', read) == read}", flush=True)


if __name__ == "__main__":
    main()

