"""Where a reading is going: a line through its last minutes, and when it gets to a mark if it goes on like that.
A few numbers held in memory, no more work than an addition or two at each reading."""

from __future__ import annotations

from collections import deque
from typing import Optional


class Trend:
    """One reading over the last ``keep_s`` seconds."""

    def __init__(self, keep_s: float, least_s: float) -> None:
        self.keep_s, self.least_s = keep_s, least_s     # no word about where it goes before it was watched for least_s
        self._seen: deque[tuple[float, float]] = deque()

    def add(self, now: float, value: float) -> None:
        if self._seen and now - self._seen[-1][0] > max(60.0, self.least_s / 2):
            self._seen.clear()                          # asleep or set aside in between: that is no steady climb
        self._seen.append((now, value))
        while now - self._seen[0][0] > self.keep_s:
            self._seen.popleft()

    def clear(self) -> None:
        self._seen.clear()

    def per_minute(self) -> Optional[float]:
        """How fast it changes. None while it was watched too shortly, or goes up and down rather than one way."""
        if len(self._seen) < 6 or self._seen[-1][0] - self._seen[0][0] < self.least_s:
            return None
        n = len(self._seen)
        t0 = sum(t for t, _ in self._seen) / n
        v0 = sum(v for _, v in self._seen) / n
        across = sum((t - t0) ** 2 for t, _ in self._seen)
        along = sum((t - t0) * (v - v0) for t, v in self._seen)
        spread = sum((v - v0) ** 2 for _, v in self._seen)
        if across <= 0 or spread <= 0 or along * along / (across * spread) < 0.85:
            return None
        return 60.0 * along / across

    def minutes_to(self, mark: float) -> Optional[float]:
        """In how many minutes it is at the mark if it goes on like this. None when it does not go there."""
        rate = self.per_minute()
        if not rate:
            return None
        left = (mark - self._seen[-1][1]) / rate
        return left if left > 0 else None


def about(minutes: float) -> str:
    """"in about 6 minutes": rounded as a person would say it."""
    whole = max(1, round(minutes)) if minutes < 10 else 5 * round(minutes / 5)
    return f"in about {whole} minute{'' if whole == 1 else 's'}"
