"""Writes aurelia/data/lands.npz: how each country's streets and land would be described to the recogniser.

    PYTHONPATH=. python tools/build_lands.py FOLDER VIEWS.pkl

FOLDER holds the naming files of aurelia.mind.eyes; VIEWS.pkl has {"some/COUNTRY__n.jpg": (numbers, ...)}, how some
hundred street views with a known country read to it. They are used for two things only: how well each description fits any
street at all, and how sharply the likeness is to be read, so that of the guesses given 60 percent about 60 in 100 are right.
No picture is kept. Shown one street view of 80 countries, the first of 114 guesses was right for 31 in 100, one of the
first three for 52.
"""

import pickle
import sys
from pathlib import Path

import numpy as np

from aurelia.mind.eyes import Eyes

MORE = """Brazil,China,Egypt,Morocco,South Africa,Thailand,Vietnam,Russia,Sweden,Switzerland,Poland,Serbia,Cyprus,Georgia,Mongolia,Tanzania,Namibia,Tunisia,Saudi Arabia,Iran,Pakistan,Cuba,Costa Rica,
Uruguay,Belarus,Monaco,Madagascar,Greenland,Ethiopia,Rwanda,Myanmar,Puerto Rico,Dominican Republic""".replace("\n", "").split(",")
WITH_THE = {"Netherlands", "Philippines", "United Kingdom", "United States", "United Arab Emirates", "Czech Republic", "Dominican Republic"}
WAYS = ("a photo taken in {}", "a street in {}", "a country road in {}", "google street view in {}", "the landscape of {}", "{}")


def chances(likeness: np.ndarray, sharp: float) -> np.ndarray:
    odds = np.exp(sharp * (likeness - likeness.max(axis=1, keepdims=True)))
    return odds / odds.sum(axis=1, keepdims=True)


def main() -> None:
    eyes, views = Eyes(3, Path(sys.argv[1])), pickle.load(open(sys.argv[2], "rb"))
    land = lambda path: Path(path).name.split("__")[0].replace("_", " ")        # noqa: E731
    names = sorted({land(p) for p in views}) + MORE
    called = [("the " if n in WITH_THE else "") + n for n in names]
    table = 0
    for way in WAYS:
        rows = eyes._embed([way.format(n) for n in called])
        table = table + rows / np.linalg.norm(rows, axis=1, keepdims=True)
    table = (table / np.linalg.norm(table, axis=1, keepdims=True)).astype(np.float32)
    looks, right = np.array([v[0] for v in views.values()]), np.array([names.index(land(p)) for p in views])
    likeness, order = looks @ table.T, np.random.default_rng(1).permutation(len(looks))
    told = np.zeros_like(likeness)

    def fit(rows: np.ndarray, usual: np.ndarray) -> float:
        """The sharpness at which the percentage of the first guess says how often it is right."""
        def off(sharp: float) -> float:
            all_ = chances(likeness[rows] - usual, sharp)
            return float(np.mean((all_.max(axis=1) - (all_.argmax(axis=1) == right[rows])) ** 2))
        return min(np.arange(20, 400, 5), key=off)

    for fold in np.array_split(order, 5):       # the percentages are checked on views they were not fitted on
        rest = np.setdiff1d(order, fold)
        usual = likeness[rest].mean(axis=0)
        told[fold] = chances(likeness[fold] - usual, fit(rest, usual))
    first, said = told.argmax(axis=1), told.max(axis=1)
    for low, high in ((0, 0.22), (0.22, 0.4), (0.4, 0.6), (0.6, 1.01)):
        these = (said >= low) & (said < high)
        print(f"said {low:.0%} to {high:.0%}: {these.sum()} views, right {np.mean(first[these] == right[these]):.0%}, said on average {said[these].mean():.0%}")
    print(f"first right {np.mean(first == right):.0%}, among three {np.mean([r in row for r, row in zip(right, (-told).argsort(axis=1)[:, :3])]):.0%}")
    usual = likeness.mean(axis=0)
    sharp = 0.85 * fit(order, usual)          # other streets than these are harder
    target = Path(__file__).resolve().parents[1] / "aurelia" / "data" / "lands.npz"
    np.savez_compressed(target, names=np.array(names), table=table.astype(np.float16), usual=usual.astype(np.float32), sharp=np.float32(sharp))
    print(len(names), "countries, sharp", sharp, target.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
