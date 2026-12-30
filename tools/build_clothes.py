"""Writes aurelia/data/clothes.npz: how each sort of clothing reads to the eye that names pictures.

    PYTHONPATH=. python tools/build_clothes.py FOLDER

FOLDER holds the naming files of aurelia.mind.eyes. The names come from ``SORTS`` and ``OTHER`` in aurelia.mind.clothes: what a
piece can be, and what a cut-out shows when no such piece is on it.
"""

import sys
from pathlib import Path

import numpy as np

from aurelia.mind.clothes import OTHER, SORTS
from aurelia.mind.eyes import Eyes

WAYS = ("a photo of {}.", "a close-up of a person wearing {}.")


def main(folder: Path) -> None:
    rows = [(kind, name) for kind, names in SORTS.items() for name in names] + [("", name) for name in OTHER]
    ways = [[way.format(name) for way in (WAYS if kind else WAYS[:1])] for kind, name in rows]
    found = iter(Eyes(4, folder)._embed([line for lines in ways for line in lines]))      # all at once: the model is large to load
    table = np.array([sum(next(found) for _ in lines) for lines in ways])
    table /= np.linalg.norm(table, axis=1, keepdims=True)
    target = Path(__file__).resolve().parent.parent / "aurelia" / "data" / "clothes.npz"
    np.savez_compressed(target, names=np.array([f"{kind}\t{name}" for kind, name in rows]), table=np.round(table * 127 / np.abs(table).max()).astype(np.int8))
    print(len(rows), "names,", round(target.stat().st_size / 1e3), "kB")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
