"""Writes aurelia/data/made.npz: what sets pictures made by an AI apart, as they read to the recogniser.

    python tools/build_made.py NUMBERS.pkl [REAL.pkl]

NUMBERS.pkl has {path: (numbers, ...)}: under corpus/ those learned from, called 1__SOURCE__n.jpg when made by an AI and
0__SOURCE__n.jpg when not (from the Real vs AI Corpus, see aurelia/data/README.md), and under ai/ and real/ a set from
elsewhere that was only tested on. Each was seen as on a screen: at most 900 dots, JPEG 88. REAL.pkl: more real photos.
Needs scipy.
"""

import pickle
import sys
from pathlib import Path

import numpy as np
from scipy.optimize import minimize


def learn(looks: np.ndarray, made: np.ndarray, hold: float = 1e-3) -> np.ndarray:
    share, sign = np.where(made, 0.5 / made.sum(), 0.5 / (~made).sum()), np.where(made, 1.0, -1.0)

    def off(w: np.ndarray) -> tuple[float, np.ndarray]:
        z = sign * (looks @ w[:-1] + w[-1])
        slope = -share * sign / (1 + np.exp(z))
        return float((share * np.logaddexp(0, -z)).sum() + 0.5 * hold * (w[:-1] @ w[:-1])), np.r_[looks.T @ slope + hold * w[:-1], slope.sum()]
    return minimize(off, np.zeros(looks.shape[1] + 1), jac=True, method="L-BFGS-B", options={"maxiter": 400}).x


def told_apart(score: np.ndarray, made: np.ndarray) -> float:
    """How often a made one scores above a real one."""
    return float((score[made][:, None] > score[~made][None, :]).mean())


def main() -> None:
    held = pickle.load(open(sys.argv[1], "rb"))
    paths = [p for p in sorted(held) if p.startswith("corpus/") or "/e" in p]
    looks, made = np.array([held[p][0] for p in paths], np.float64), np.array([p.startswith("ai/") or "/1__" in p for p in paths])
    learned = np.array([p.startswith("corpus/") for p in paths])
    w = learn(looks[learned], made[learned])
    score = looks @ w[:-1] + w[-1]
    seen, right = score[~learned], made[~learned]
    print(f"learned from {learned.sum()}, tested on {len(seen)} others: told apart {told_apart(seen, right):.1%}")
    # The percentage: a slope and a start fitted on one half of the test set and checked on the other, twice.
    halves, said = np.arange(len(seen)) % 2 == 0, np.zeros(len(seen))
    level = lambda rows: learn(seen[rows][:, None], right[rows], 1e-4)        # noqa: E731
    for rows in (halves, ~halves):
        a, b = level(rows)
        said[~rows] = 1 / (1 + np.exp(-(a * seen[~rows] + b)))
    print(f"of the made ones {np.mean(said[right] >= 0.8):.0%} are said to be at 80 % or more, of the real ones {np.mean(said[~right] >= 0.8):.0%}; under 50 %: {np.mean(said[right] < 0.5):.0%} and {np.mean(said[~right] < 0.5):.0%}")
    a, b = level(np.ones(len(seen), bool))
    if len(sys.argv) > 2:
        real = np.array([v[0] for v in pickle.load(open(sys.argv[2], "rb")).values()])
        more = 1 / (1 + np.exp(-(a * (real @ w[:-1] + w[-1]) + b)))
        print(f"{len(real)} more real photos: {np.mean(more >= 0.8):.0%} at 80 % or more, {np.mean(more < 0.5):.0%} under 50 %, the middle one at {np.median(more):.0%}")
    target = Path(__file__).resolve().parents[1] / "aurelia" / "data" / "made.npz"
    np.savez_compressed(target, weights=(a * w[:-1]).astype(np.float32), start=np.float32(a * w[-1] + b))
    print(target.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
