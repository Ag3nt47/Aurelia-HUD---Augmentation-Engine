"""Whether somebody has just come back to the computer, from nothing but how long the mouse and the keyboard have rested.

Somebody who was gone for long and is back is greeted once a morning, after a few quiet seconds. Who starts typing at once has
something in mind: then nothing is said, and the morning's greeting is spent all the same.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional

GONE_S = 30 * 60.0          # nobody touched anything for this long: gone
SETTLES_S = 7.0             # so long she waits after somebody is back
KEYS = 3                    # so many looks that find a key pressed are typing; one wakes the screen
MORNING = (5, 12)


@dataclass
class Presence:
    greeted: Optional[date] = None      # the day of the last greeting; all that is ever kept
    gone: bool = False
    back_at: float = 0.0                # when somebody came back and is given time to settle; 0 for never
    keys: int = 0
    looked: float = 0.0

    def look(self, now: float, idle: float, when: datetime, pointer: bool) -> str:
        """Asked every few seconds, and more often while somebody settles. ``now`` counts through sleep, ``idle`` is how long
        nothing was touched, and ``pointer`` whether what was touched last was the mouse. Gives "settling", "greet" or nothing."""
        slept, self.looked = self.looked and now - self.looked > GONE_S, now
        if idle >= GONE_S or slept:
            self.gone, self.back_at = True, 0.0
            if idle >= GONE_S:
                return ""
        if self.gone and idle < 10:
            self.gone = False
            if not MORNING[0] <= when.hour < MORNING[1] or self.greeted == when.date():
                return ""
            self.back_at, self.keys = now, 0
            return "settling"
        if not self.back_at:
            return ""
        if idle < 1.0 and not pointer:
            self.keys += 1
            if self.keys >= KEYS:
                self.back_at, self.greeted = 0.0, when.date()
                return ""
        if now - self.back_at < SETTLES_S:
            return "settling"
        self.back_at, self.greeted = 0.0, when.date()
        return "greet"


def greeting(first: str, count: int) -> str:
    """Of something real, or just the greeting. ``first`` is the next thing today, in words."""
    if not count:
        return "Good morning."
    return f"Good morning. {'One thing' if count == 1 else f'{count} things'} today{': ' if count == 1 else '; first, '}{first}."
