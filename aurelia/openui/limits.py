"""How much one program may ask of the HUD.

A program is written by a model, so it is untrusted: it can be endless, nested without end, or
small and still describe something enormous (forty lines that each use the line below twice).
Every pass over it counts what it does against these numbers and stops when they are used up.
What was read until then still shows, and the reason is reported like any other mistake.
"""

from __future__ import annotations

#: The longest program that is read, in characters. A full scene of twelve windows is a tenth of it.
MAX_PROGRAM_CHARS = 200_000
MAX_STATEMENTS = 2_000
#: How deep an expression may be, counted through the statements it refers to.
MAX_DEPTH = 100
#: How many values one pass may build, counting a shared statement once for each place it is used.
MAX_NODES = 100_000
#: How many steps one evaluation of a program may take.
MAX_STEPS = 500_000
#: The longest text an expression may put together.
MAX_TEXT = 200_000
#: The largest answer a tool may give, or value the state may hold. An image is the largest part.
MAX_DATA_NODES = 50_000
MAX_DATA_CHARS = 3_000_000
#: How many errors are listed. More of them would say nothing new.
MAX_ERRORS = 200
#: How many times a program may call the host's tools before it has to wait for the person again.
MAX_TOOL_CALLS = 100


class TooMuch(ValueError):
    """Something passed one of the limits above, with a sentence a person can read."""


class Budget:
    """Counts work, and refuses more of it than was allowed."""

    def __init__(self, steps: int = MAX_STEPS) -> None:
        self.allowed = steps
        self.used = 0

    def spend(self, steps: int = 1) -> None:
        self.used += steps
        if self.used > self.allowed:
            raise TooMuch("The program asks for too much work.")


def short(text: object, limit: int = 80) -> str:
    """A name or a value as it is quoted in a message."""
    said = str(text)
    return said if len(said) <= limit else said[: limit - 3] + "..."
