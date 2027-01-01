"""A number plate in a video: shown on its box, with the country it looks like, and nothing else.

Nothing is asked of anybody here, and the finding says that it is not to be kept. A plate leads to a person.
"""

from __future__ import annotations

from typing import Optional

from . import signs
from .intel import Finding, Piece, Tools
from .lettering import PLATED, _HALF_PLATE, flat, is_plate

LINE = "Shown here only: a number plate is not looked up and not kept."


def _bears_one(piece: Piece) -> bool:
    """The plate finder said so, or it reads like one and stands on a car. Of a plate in two lines each line is half of one."""
    if piece.plate:
        return True
    if piece.on.lower() not in PLATED:
        return False
    if is_plate(piece.text):
        return True
    mine = flat(piece.text)
    return bool(_HALF_PLATE.fullmatch(mine)) and any(_HALF_PLATE.fullmatch(flat(other)) and mine.isdigit() != flat(other).isdigit() and max(len(mine), len(flat(other))) >= 4 for other in piece.beside)


def look(piece: Piece, tools: Tools) -> Optional[Finding]:
    if not _bears_one(piece):
        return None
    land = signs.plate(piece.text, " ".join(piece.beside)).rows.get("Registered in", "")
    return Finding("Number plate", " ".join(piece.text.split()), rows={"Looks like": land} if land else {}, line=LINE, kept=False)
