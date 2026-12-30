"""Two texts side by side: the rows that name the same thing, and where their numbers differ.

A row is what stands on a line before its numbers. Where a table came as one cell to a line, as many apps give it, the lines
are put together again. Rows are paired by their name, also when it is written a little differently, and never by their place.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Optional

MOST_ROWS = 400

_NUMBER = re.compile(r"(?P<neg>\(|[-−–](?=[\d$£€.]))?\s?(?P<cur>[$£€¥]|\b(?:USD|EUR|GBP|CHF)\s?)?\s?(?P<neg2>[-−])?(?P<n>\d{1,3}(?:[ \u00a0\u202f'’]\d{3})+(?:[.,]\d+)?|\d[\d.,]*\d|\d)\s?(?P<unit>%|[$£€¥]|(?:USD|EUR|GBP|CHF|k|m|bn|kg|g|km|cm|mm|ms|s|h|GB|MB|TB|kB)\b)?\)?", re.IGNORECASE)
#: Numbers that are part of a name or a day, not a figure of the row: "Q3", "v2.4", "2026-12-30", "14:05", "3rd floor".
_NOT = re.compile(r"\d{4}-\d\d-\d\d|\d{1,2}[/.]\d{1,2}[/.]\d{2,4}|\b\d{1,2}:\d\d(?::\d\d)?\b|\bv?\d+\.\d+\.\d+\b|\b[A-Za-z]+[-_]?\d+\w*|\b\d+(?:st|nd|rd|th)\b", re.IGNORECASE)
_CELLS = re.compile(r"\t+|\s{2,}|\s*\|\s*")
_LEADS = re.compile(r"^(?:[-*•·]\s+|\d{1,3}[.)]\s+)")


@dataclass(frozen=True)
class Row:
    name: str
    numbers: tuple[float, ...] = ()
    said: tuple[str, ...] = ()              # the numbers as they were written
    heads: tuple[str, ...] = ()             # what the columns are called, where the text says so

    @property
    def key(self) -> str:
        plain = "".join(c for c in unicodedata.normalize("NFKD", self.name) if not unicodedata.combining(c)).casefold()
        return " ".join(re.findall(r"\w+", plain))


@dataclass(frozen=True)
class Pair:
    name: str
    left: Optional[str]
    right: Optional[str]
    change: str                             # same, changed, added (only on the right) or removed (only on the left)
    by: Optional[float] = None              # right less left


@dataclass
class Compared:
    pairs: list[Pair] = field(default_factory=list)
    matched: int = 0                        # rows that are in both

    def of(self, change: str) -> list[Pair]:
        return [pair for pair in self.pairs if pair.change == change]


def number_of(text: str) -> Optional[float]:
    """The number written here, whether the comma or the point parts its thousands."""
    text = re.sub(r"[ \u00a0\u202f'’]", "", text)
    points, commas = text.count("."), text.count(",")
    if points and commas:
        last = max(text.rfind("."), text.rfind(","))
        text = re.sub(r"[.,]", "", text[:last]) + "." + text[last + 1:]
    elif commas:
        text = text.replace(",", "") if commas > 1 or re.fullmatch(r"\d{1,3},\d{3}", text) and not text.startswith("0,") else text.replace(",", ".")
    elif points > 1:
        text = text.replace(".", "")
    try:
        return float(text)
    except ValueError:
        return None


def _numbers(text: str) -> list[tuple[int, float, str]]:
    """Each number of a line: where it stands, what it is, and how it was written."""
    kept_out = [found.span() for found in _NOT.finditer(text)]
    out = []
    for found in _NUMBER.finditer(text):
        if any(begins < found.end("n") and found.start("n") < ends for begins, ends in kept_out):
            continue
        value = number_of(found["n"])
        if value is None:
            continue
        said = found.group().strip()
        minus = found["neg2"] is not None or (found["neg"] or "").strip() in ("-", "−", "–") or found["neg"] is not None and said.endswith(")")
        if found["neg"] is not None and not minus:
            said = said.lstrip("( ")
        out.append((found.start(), -value if minus else value, said if said.startswith("(") and said.endswith(")") else said.rstrip(")")))
    return out


def _is_number(cell: str) -> bool:
    found = _numbers(cell) if len(cell) < 40 else []
    return len(found) == 1 and len(re.sub(r"[\W\d_]", "", cell.replace(found[0][2], ""))) == 0


def _put_together(lines: list[str]) -> list[str]:
    """A table that came as one cell to a line: each name with the numbers that follow it."""
    alone = [_is_number(line) for line in lines]
    if sum(alone) < 2 or sum(alone) < 0.3 * len(lines):
        return lines
    out: list[str] = []
    for line, number in zip(lines, alone):
        if number and out and (not _is_number(out[-1])):
            out[-1] = f"{out[-1]}\t{line}"
        else:
            out.append(line)
    return out


def rows_of(text: str) -> list[Row]:
    """The rows of a table or a list in this text: a name with numbers. A sentence that holds a number is no row."""
    lines = _put_together([line.strip(" |") for line in text.split("\n") if line.strip(" |\t-=+:")][:MOST_ROWS * 6])
    out, heads = [], ()
    for line in lines:
        if len(line) > 300:
            continue                            # a paragraph
        cells = [cell.strip() for cell in _CELLS.split(line) if cell.strip()]
        if len(cells) >= 2 and not any(_is_number(cell) for cell in cells):
            heads = tuple(cells)                # a line of words above lines of numbers
            continue
        if len(cells) >= 3 and not re.search(r"[^\W\d_]", cells[1]) and re.search(r"[^\W\d_]", cells[0]) and all(re.fullmatch(r"(?:19|20)\d\d", c) for c in cells[1:]):
            heads = tuple(cells)                # years as heads
            continue
        line = _LEADS.sub("", line)
        found = _numbers(line)
        if not found:
            continue
        parts = _CELLS.split(line)
        if len(parts) > 1 and len(found) > 1 and re.fullmatch(r".*[^\W\d_]{2}\s\d{1,3}", parts[0].strip()) and found[1][0] >= len(parts[0]):
            found = found[1:]                   # "Room 1" in a cell of its own is a name
        elif len(found) == 1 and len(parts) == 1 and re.fullmatch(r"(?:19|20)\d\d", found[0][2]) and ":" not in line:
            continue                            # "Budget 2026" is a title
        cut = found[0][0]
        name = re.sub(r"[\s.:=·…–—-]+$", "", line[:cut].replace("\t", " ")).strip(" |")
        if not re.search(r"[^\W\d_]{2}", name):         # the name may come after: "3 tents"
            after = re.sub(r"^[\s.:%-]+", "", line[cut + len(found[0][2]):]).strip()
            if len(found) != 1 or not re.search(r"[^\W\d_]{2}", after):
                continue
            name = after
        rest = _CELLS.split(line[cut:])
        words = len(re.findall(r"[^\W\d_]{2,}", name))
        if words > 9 or len(name) > 90 or len(re.findall(r"[^\W\d_]{3,}", " ".join(rest))) > 4:
            continue                            # a sentence
        columns = heads[-len(found):] if len(heads) in (len(found), len(found) + 1) else ()
        out.append(Row(" ".join(name.split()), tuple(n for _, n, _ in found), tuple(s for _, _, s in found), columns))
        if len(out) >= MOST_ROWS:
            break
    return out


def _pairs(left: list[Row], right: list[Row]) -> list[tuple[Optional[Row], Optional[Row]]]:
    free = dict(enumerate(right))
    out: list[list] = []
    for row in left:                            # first those written alike, so that a near one never takes the place of the true one
        n = next((n for n, other in free.items() if other.key == row.key), None)
        out.append([row, free.pop(n) if n is not None else None])
    for pair in out:
        if pair[1] is not None:
            continue
        mine, best = set(pair[0].key.split()), (0.0, None)
        for n, other in free.items():
            theirs = set(other.key.split())
            if {w for w in mine if w.isdigit()} != {w for w in theirs if w.isdigit()}:
                continue                        # "Room 1" is not "Room 2", however alike they are
            like = max(SequenceMatcher(None, pair[0].key, other.key).ratio(), 0.9 * len(mine & theirs) / max(1, len(mine | theirs)) + 0.05 if len(mine & theirs) > 1 else 0.0)
            if like > best[0]:
                best = (like, n)
        if best[0] >= 0.8:
            pair[1] = free.pop(best[1])
    return [tuple(pair) for pair in out] + [(None, row) for row in free.values()]


def _alike(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


def compare(left: str, right: str) -> Compared:
    """Row by row, those that differ first. Only what is on both sides can be the same or changed."""
    out = Compared()
    for one, two in _pairs(rows_of(left), rows_of(right)):
        if one is None or two is None:
            row = one or two
            side = " · ".join(row.said)
            out.pairs.append(Pair(row.name, side if one else None, side if two else None, "removed" if one else "added"))
            continue
        out.matched += 1
        if len(one.numbers) == len(two.numbers) and len(one.numbers) > 1:
            heads = one.heads or two.heads
            both = [n for n, (a, b) in enumerate(zip(one.numbers, two.numbers)) if not _alike(a, b)]
            if not both:
                out.pairs.append(Pair(one.name, " · ".join(one.said), " · ".join(two.said), "same"))
            for n in both:                      # only the columns that differ, each by its name
                out.pairs.append(Pair(f"{one.name} · {heads[n] if n < len(heads) else f'column {n + 1}'}", one.said[n], two.said[n], "changed", two.numbers[n] - one.numbers[n]))
        elif len(one.numbers) == len(two.numbers) == 1:
            same = _alike(one.numbers[0], two.numbers[0])
            out.pairs.append(Pair(one.name, one.said[0], two.said[0], "same" if same else "changed", None if same else two.numbers[0] - one.numbers[0]))
        else:                                   # one side has more columns: a number that both have is common ground, else they differ
            shared = [a for a in one.numbers if any(_alike(a, b) for b in two.numbers)]
            out.pairs.append(Pair(one.name, " · ".join(one.said), " · ".join(two.said), "same" if len(shared) == min(len(one.numbers), len(two.numbers)) else "changed"))
    order = {"changed": 0, "removed": 1, "added": 2, "same": 3}
    out.pairs.sort(key=lambda pair: order[pair.change])
    return out


def table_text(things: list[tuple[tuple[float, float, float, float], str]]) -> str:
    """The words found in a window, put back into the lines they stand in: ``things`` are boxes with what they say. What
    stands well apart on one line are cells of a table."""
    things = sorted((t for t in things if t[1].strip()), key=lambda t: (t[0][1] + t[0][3] / 2, t[0][0]))
    rows: list[list] = []
    for box, said in things:
        middle = box[1] + box[3] / 2
        if rows and abs(rows[-1][0] - middle) <= 0.5 * min(box[3], rows[-1][1]):
            rows[-1][2].append((box, said))
        else:
            rows.append([middle, box[3], [(box, said)]])
    out = []
    for _, height, cells in rows:
        cells.sort(key=lambda t: t[0][0])
        line, ends = "", None
        for box, said in cells:
            said = " ".join(said.split())
            if ends is not None and box[0] < ends - 0.6 * box[2] and said in line:
                continue                        # the same words again, from a box around them
            line += ("" if ends is None else "\t" if box[0] - ends > 0.9 * height else " ") + said
            ends = max(ends or 0, box[0] + box[2])
        out.append(line)
    return "\n".join(out)
