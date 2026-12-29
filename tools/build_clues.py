"""Writes aurelia/data/clues.npz: how each clue of the clue book reads to the recogniser, and when it may be spoken of.

    PYTHONPATH=. python tools/build_clues.py FOLDER VIEWS.npz

FOLDER holds the naming files of aurelia.mind.eyes. VIEWS.npz holds ``v``, how some hundred street views read to the
recogniser, and ``c``, the country each is from. They say how much a clue has to stand out before it means anything, and
which clues mean nothing: those are left out. No picture is kept.
"""

import sys
from pathlib import Path

import numpy as np

from aurelia.mind.cluebook import CLUES
from aurelia.mind.eyes import Eyes

SPARE = 0.4                     # what one clue adds. More made the guesses worse: the trained eye has seen the tree as well


def main() -> None:
    eyes, views = Eyes(3, Path(sys.argv[1])), np.load(sys.argv[2])
    likes, lands = views["v"], [str(c) for c in views["c"]]
    lines, of = [line for c in CLUES for line in c.looks], np.array([n for n, c in enumerate(CLUES) for _ in c.looks])
    read = eyes._embed(lines)
    rows = np.stack([read[of == n].mean(0) for n in range(len(CLUES))])
    rows /= np.linalg.norm(rows, axis=1, keepdims=True)
    likeness = likes @ rows.T
    usual, spread = likeness.mean(0), likeness.std(0)
    stands = (likeness - usual) / spread
    kept, least = [], []
    for n, clue in enumerate(CLUES):
        inside = np.array([land in clue.lands for land in lands])
        usually, best = inside.mean(), None
        if inside.sum() < 8:                    # too few to tell: it has to stand out a great deal
            best = 3.2
        else:
            for cut in (1.8, 2.1, 2.4, 2.7, 3.0):
                there = stands[:, n] >= cut
                if there.sum() >= 5 and inside[there].mean() >= min(0.95, max(0.5, 1.6 * usually)):
                    best = cut
                    break
        if best is None:
            print(f"left out: {clue.key}")
            continue
        there = stands[:, n] >= best
        print(f"{clue.key}: from {best}, seen in {there.sum()}, of those {inside[there].mean() if there.any() else 0:.0%} from its lands ({usually:.0%} of all)")
        kept.append(n)
        least.append(best)
    target = Path(__file__).resolve().parents[1] / "aurelia" / "data" / "clues.npz"
    np.savez_compressed(target, keys=np.array([CLUES[n].key for n in kept]), rows=rows[kept].astype(np.float16), usual=usual[kept].astype(np.float32), spread=spread[kept].astype(np.float32),
                        least=np.array(least, np.float32), worth=np.full(len(kept), SPARE, np.float32))
    print(len(kept), "clues", target.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
