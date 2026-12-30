"""Pointing with words: "the third function down", "the last row", "the button next to it", "the chart on my right monitor".

``parse`` takes such words apart, ``resolve`` finds the one thing among what the senses listed, and ``in_words`` goes the
other way: from a box on the screen to how a person would say where it is. No screen and no drawing here, only words and boxes.
A guess is marked as one (``Found.sure``): whoever acts on it must not act on a guess.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Callable, Iterable, Optional, Sequence

from ..sense.privacy import redact
from ..sense.snap import Rect, Target, distance, merge, overlap

#: What people call things, and the one name used here. The first of each is the word she says.
KINDS = {
    "function": ("function", "method", "routine", "procedure"), "class": ("class",), "row": ("row",), "column": ("column",), "line": ("line",), "paragraph": ("paragraph",),
    "link": ("link", "hyperlink"), "button": ("button",), "checkbox": ("checkbox", "check box", "tick box", "radio button", "switch"), "field": ("field", "text field", "text box", "input box", "search box"),
    "tab": ("tab",), "icon": ("icon",), "picture": ("picture", "image", "photo", "photograph"), "chart": ("chart", "graph", "plot", "diagram"),
    "heading": ("heading",), "item": ("item", "entry", "option"), "": ("one", "thing"),
}
_KIND_OF = {word: kind for kind, words in KINDS.items() for word in words}
_ORDINALS = {word: n for n, word in enumerate("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth".split(), 1)}
_ORDINALS |= {"last": -1, "final": -1, "bottom": -1, "bottommost": -1, "second to last": -2, "second-to-last": -2, "next to last": -2, "last but one": -2, "third to last": -3, "third from last": -3, "top": 1, "topmost": 1}
_COUNTS = {word: n for n, word in enumerate("one two three four five six seven eight nine ten".split(), 1)}
#: Words for a colour, as ``colour_name`` in the senses calls it.
COLOURS = {"red": "red", "orange": "orange", "amber": "orange", "yellow": "yellow", "golden": "yellow", "green": "green", "cyan": "cyan", "teal": "cyan", "turquoise": "cyan", "blue": "blue", "navy": "blue",
           "purple": "purple", "violet": "purple", "pink": "pink", "brown": "brown", "grey": "grey", "gray": "grey", "black": "black", "white": "white"}
_WAYS = {"next to": "beside", "beside": "beside", "near": "beside", "nearest to": "beside", "closest to": "beside", "right next to": "beside", "below": "below", "under": "below", "underneath": "below", "beneath": "below", "above": "above", "over": "above",
         "left of": "left", "right of": "right"}

_ORD = r"(?:second[ -]to[ -]last|next to last|last but one|third (?:to|from) last|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|eleventh|twelfth|\d{1,3}(?:st|nd|rd|th)|last|final|bottommost|bottom|topmost|top|next|previous|leftmost|rightmost)"
_COLOUR = rf"(?:{'|'.join(COLOURS)})"
_SIDE_WORD = r"(?:left|right|left-hand|right-hand|upper|lower|middle)"
_THE = r"(?:the|my|that)"
_SCREEN = r"(?:monitor|screen|display)"
_ON_SCREEN = rf"(?: (?:on|of|at) (?:my|the) (?:left|right|left-hand|right-hand|other|first|second|third|main|primary|middle|centre|center|top|upper|bottom|lower) {_SCREEN})"
_ON_SIDE = (r"(?: (?:on|at|in|near|to) (?:the |my )?(?:very )?(?:(?:top|bottom|upper|lower)[ -](?:left|right)|top|bottom|left|right|middle|centre|center)(?:[ -]?hand)?(?: (?:side|corner|half|edge))?(?: of (?:the |this |my )?(?:window|screen|page))?)")
_COUNTING = r"(?: (?:down|up|across|in|along)| (?:from|counting from) (?:the )?(?:top|bottom|left|right|end))"
_HERE = r"(?: from (?:here|this|the reticle|where i am))"
_WAY = r"(?:right next to|next to|beside|near(?:est to)?|closest to|below|underneath|under|beneath|above|over|(?:to |on )?(?:the )?(?:left|right) of)"
_ANCHOR = r"(?:it|this|that|here|the reticle|(?:the|my) .{2,50}?)"
_BESIDE = rf"(?: {_WAY} {_ANCHOR}| above| below| underneath)"
_WITHIN = r"(?: (?:in|on|of) (?:this|the|that) (?:window|page|list|table|file|document|menu|code|editor|text|form|toolbar|app|program))"
_TAIL = f"(?:{_ON_SCREEN}|{_ON_SIDE}|{_COUNTING}|{_HERE}|{_BESIDE})"


def phrase(kinds: Iterable[str] = tuple(KINDS), bare: bool = False) -> str:
    """A pattern, without groups of its own, for the words that point at one of these kinds. Only what needs pointing: "the save
    button" is a name, and is found by its name elsewhere. ``bare``: no verb goes with it, so what may mean something else is left out."""
    of = "|".join(sorted((re.escape(word) for kind in kinds for word in KINDS[kind]), key=len, reverse=True))
    of = f"(?:{of})"
    named = r"(?:[\w'’-]+ ){0,2}?"
    adjective = f"(?:{_ORD}|{_COLOUR}|{_SIDE_WORD})"
    ways = [rf"{_THE} (?:{adjective} ){{1,2}}{named}{of}{_TAIL}{{{1 if bare else 0},3}}{_WITHIN}?",
            rf"{_THE} {named}{of}{_TAIL}{{1,3}}{_WITHIN}?",
            rf"(?:the )?(?:\d{{1,2}}|{'|'.join(_COUNTS)}) {of}s? (?:down|up|above|below)(?:{_HERE}| (?:this|it|here))?"]
    if not bare:                                # "the button next to Save": with a verb in front, a plain name will do
        ways.append(rf"{_THE} {named}{of} (?:right )?(?:next to|beside) [\w\"“][^,.?!]{{1,30}}")
    if "" in kinds:
        ways.append(rf"{_THE} {_ORD}{_TAIL}{{1,3}}{_WITHIN}?")
    if not bare:
        ways.append(rf"(?:the )?(?:row|column|line|paragraph|link|button|item) (?:number )?\d{{1,4}}{_ON_SCREEN}?")
    return f"(?:{'|'.join(ways)})"


@dataclass(frozen=True)
class Phrase:
    """What such words say. ``ordinal`` counts from the front, or from the back when it is below zero; 0 is none."""

    said: str = ""
    kind: str = ""
    ordinal: int = 0
    way: str = "down"               # down: in reading order; left or right: counted from that side
    steps: int = 0                  # so many further down (or up, below zero) from the pointer
    relation: str = ""              # beside, above, below, left, right
    anchor: Optional["Phrase"] = None       # of what; None with a relation is "it"
    side: tuple[str, ...] = ()      # left, right, top, bottom, middle
    monitor: str = ""
    colour: str = ""
    name: str = ""                  # words that are part of its own name

    @property
    def points(self) -> bool:
        return bool(self.ordinal or self.steps or self.relation or self.side or self.monitor or self.colour)


_TAILS = (
    ("within", re.compile(rf"(.*?){_WITHIN}$")),
    ("monitor", re.compile(rf"(.*?) (?:on|of|at) (?:my|the) ([\w-]+) {_SCREEN}$")),
    ("side", re.compile(r"(.*?) (?:on|at|in|near|to) (?:the |my )?(?:very )?((?:top|bottom|upper|lower)[ -](?:left|right)|top|bottom|left|right|middle|centre|center)(?:[ -]?hand)?(?: (?:side|corner|half|edge))?(?: of (?:the |this |my )?(?:window|screen|page))?$")),
    ("here", re.compile(rf"(.*?){_HERE}$")),
    ("counted", re.compile(r"(.*?) (?:counting )?from (?:the )?(top|bottom|left|right|end)$")),
    ("counted", re.compile(r"(.*?) (down|up|across|in|along)$")),
    ("above", re.compile(r"(.*?) (above|below|underneath)$")),
)
_BESIDE_OF = re.compile(rf"(.+?) ((?:to |on )?(?:the )?(?:left|right) of|{_WAY}) (.+)$")


def parse(words: str) -> Optional[Phrase]:
    """The words taken apart. None when they name no thing at all."""
    said = " ".join(words.lower().replace("’", "'").split()).strip(" .,!?")
    rest = re.sub(r"^(?:the|my|that|this|a|an) ", "", said)
    found = Phrase(said)
    if (steps := re.fullmatch(rf"(\d{{1,2}}|{'|'.join(_COUNTS)}) (.+?)s? (down|up|above|below)(?: from here| from this| from the reticle| from where i am| this| it| here)?", rest)) and steps[2] in _KIND_OF:
        many = int(steps[1]) if steps[1].isdigit() else _COUNTS[steps[1]]
        return replace(found, kind=_KIND_OF[steps[2]], steps=-many if steps[3] in ("up", "above") else many)
    here = False
    if apart := _BESIDE_OF.match(rest):         # what it stands by comes first: all behind that belongs to the other thing
        inner = re.fullmatch(r"(it|this|that|here|the reticle)( .+)?", apart[3])
        side_of = re.fullmatch(r"(?:the |this |my )?(?:window|screen|page)", apart[3])
        if not side_of:
            way = re.sub(r"^(?:to |on )?(?:the )?", "", apart[2])
            rest = apart[1] + (inner[2] or "" if inner else "")
            found = replace(found, relation=_WAYS[way], anchor=None if inner else parse(apart[3]))
    for _ in range(5):
        for name, pattern in _TAILS:
            if (cut := pattern.match(rest)) and cut[1]:
                rest = cut[1]
                if name == "monitor":
                    found = replace(found, monitor=re.sub(r"-hand$", "", {"center": "middle", "centre": "middle", "upper": "top", "lower": "bottom", "primary": "main"}.get(cut[2], cut[2])))
                elif name == "side":
                    if re.search(r" to (?:the |my )?(?:left|right)$", cut[0]):          # "the button to the right": of what one is on
                        found = replace(found, relation=cut[2])
                    else:
                        found = replace(found, side=tuple({"upper": "top", "lower": "bottom", "centre": "middle", "center": "middle"}.get(part, part) for part in re.split("[ -]", cut[2])))
                elif name == "counted":
                    found = replace(found, way={"left": "left", "right": "right", "across": "left", "along": "left", "bottom": "up", "end": "up", "up": "up"}.get(cut[2], "down"))
                elif name == "above":
                    found = replace(found, relation="above" if cut[2] == "above" else "below")
                elif name == "here":
                    here = True
                break
        else:
            break
    kind = max((word for word in _KIND_OF if re.search(rf"(?:^| ){word}$", rest)), key=len, default="")
    ordinal, colour, sides = 0, "", ()
    left = rest[:len(rest) - len(kind)].strip() if kind else rest
    while left:
        if one := re.match(r"(top|bottom|upper|lower)[ -](left|right)(?: |$)", left):
            sides = ({"upper": "top", "lower": "bottom"}.get(one[1], one[1]), one[2])
        elif one := re.match(rf"({_ORD})(?: |$)", left):
            word = one[1].replace("-", " ")
            if word in ("next", "previous"):
                found = replace(found, steps=1 if word == "next" else -1)
            elif word in ("leftmost", "rightmost"):
                ordinal, found = 1, replace(found, way=word[:-4])
            else:
                ordinal = _ORDINALS.get(word) or int(re.match(r"\d+", word)[0])
        elif one := re.match(rf"({_COLOUR})(?: |$)", left):
            colour = COLOURS[one[1]]
        elif one := re.match(rf"({_SIDE_WORD})(?: |$)", left):
            sides = ({"upper": "top", "lower": "bottom"}.get(one[1].replace("-hand", ""), one[1].replace("-hand", "")),)
        else:
            break
        left = left[one.end():]
    if not kind and (numbered := re.fullmatch(r"(\w+) (?:number )?(\d{1,4})", left)) and numbered[1] in _KIND_OF:
        return replace(found, kind=_KIND_OF[numbered[1]], ordinal=int(numbered[2]))
    if found.way == "up" and ordinal > 0:       # "the second from the bottom"
        ordinal = -ordinal
    if here and ordinal:                        # counted from where the pointer is, not from the top
        found, ordinal = replace(found, steps=ordinal), 0
    found = replace(found, kind=_KIND_OF.get(kind, ""), ordinal=ordinal, colour=colour, side=found.side or sides, name=left)
    return found if kind or left or found.points else None


# -- among what is there ------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Around:
    """Where all that is: in screen pixels. ``screens`` begins with the main one."""

    at: tuple[float, float] = (0.0, 0.0)            # the pointer
    screens: tuple[Rect, ...] = ()
    window: Optional[Rect] = None                   # the window that is meant when nothing else is said
    title: str = ""
    it: Optional[Target] = None                     # what "it" is
    colour: Optional[Callable[[Target], Sequence[str]]] = None      # the colours a thing has, the main one first
    before: str = ""                                # the kind of thing the talk was on: "and the second one?"


@dataclass(frozen=True)
class Found:
    target: Optional[Target] = None
    kind: str = ""
    index: int = 0                  # the how-manieth it is, from 1
    count: int = 0                  # of how many of its kind there
    sure: bool = True
    why: str = ""                   # when nothing was found, or it is a guess: the sentence for it
    others: tuple[Target, ...] = field(default=(), compare=False)


_FUNCTION = re.compile(r"^\W{0,2}(?:\d{1,5}[ |:]+)?(?:(?:export|default|public|private|protected|internal|static|async|inline|virtual|final|override|abstract|unsafe|extern|pub(?:\(\w+\))?) )*"
                       r"(?:(?:def|function\*?|fn|func|sub|proc|fun) \(?[\w$~:.]+|(?:const|let|var) [\w$]+ ?= ?(?:async )?(?:\([^)]*\)|\w+) ?=>|(?!(?:if|for|while|switch|return|else|elif|new|catch|with|print|assert|await|throw|using|and|or|not)\b)[\w:<>\[\],*&]+ [\w:<>*&~ ]*?[\w~]+ ?\([^;]*\) ?(?:const )?\{$)")
_CLASS = re.compile(r"^\W{0,2}(?:\d{1,5}[ |:]+)?(?:(?:export|default|public|private|protected|internal|static|final|abstract|sealed|data|pub(?:\(\w+\))?) )*(?:class|struct|interface|trait|enum|impl) \w+")
_CHARTED = re.compile(r"\b(?:chart|graph|plot|diagram|histogram|sparkline|candlestick|figure)\b", re.IGNORECASE)
_CELL = re.compile(r"table cell|data ?item|row header|tree item|list item")
LINES = frozenset(("line", "row", "column", "paragraph", "function", "class", "heading"))       # kinds made of what is written: these need the lines read
CLICKED = ("link", "button", "checkbox", "field", "tab", "icon", "item", "picture", "")


def in_cells(things: Iterable[Target], box: Optional[Rect]) -> bool:
    """Whether the app itself tells of a table or a list there."""
    return sum(_CELL.search((t.role or "").lower()) is not None and (box is None or distance(box, *t.centre) == 0) for t in things) > 1


def _middle(rect: Rect) -> tuple[float, float]:
    return rect[0] + rect[2] / 2, rect[1] + rect[3] / 2


def union(rects: Iterable[Rect]) -> Rect:
    rects = list(rects)
    left, top = min(r[0] for r in rects), min(r[1] for r in rects)
    return left, top, max(r[0] + r[2] for r in rects) - left, max(r[1] + r[3] for r in rects) - top


def rows_of(things: Iterable[Target]) -> list[list[Target]]:
    """What stands side by side, as rows from top to bottom, each from left to right."""
    rows: list[list[Target]] = []
    for thing in sorted(things, key=lambda t: _middle(t.rect)[1]):
        y = _middle(thing.rect)[1]
        last = rows[-1] if rows else None
        if last is not None and abs(y - sum(_middle(t.rect)[1] for t in last) / len(last)) < 0.55 * min(thing.rect[3], min(t.rect[3] for t in last)):
            last.append(thing)
        else:
            rows.append([thing])
    return [sorted(row, key=lambda t: t.rect[0]) for row in rows]


def in_order(things: Iterable[Target]) -> list[Target]:
    """As they are read."""
    return [thing for row in rows_of(things) for thing in row]


def _joined(row: list[Target], kind: str) -> Target:
    text = " · ".join(t.label or t.text for t in row if t.label or t.text)
    return row[0] if len(row) == 1 else replace(row[0], kind="line", rect=union(t.rect for t in row), label=text[:300], text=text, role=kind)


def _written(things: list[Target], at: tuple[float, float]) -> list[Target]:
    """The lines of text. Where they stand in columns, those of the column the pointer is in."""
    lines = [t for t in things if t.kind == "line" and (t.label or t.text) and not t.private and t.role != "heading" or t.kind == "word" and t.role == "line"]
    lines = [t for t in lines if not any(o is not t and o.source == "ocr" and t.source != "ocr" and distance(t.rect, *_middle(o.rect)) == 0 for o in lines)]      # a paragraph the app names is no line where its lines were read
    inside = [t for t in lines if distance(t.rect, *at) == 0]
    if inside:
        x, _, w, _ = inside[0].rect
        near = [t for t in lines if min(x + w, t.rect[0] + t.rect[2]) - max(x, t.rect[0]) > 0]
        return near if len(near) > 1 else lines
    return lines


def _blocks(things: list[Target], begins: re.Pattern, ends: re.Pattern) -> list[Target]:
    """Functions or classes: from the line that begins one to the last line that still belongs to it."""
    lines = [_joined(row, "line") for row in rows_of(t for t in things if t.kind == "line" and not t.private and (t.label or t.text))]
    out = []
    for index, line in enumerate(lines):
        said = line.label or line.text
        if not begins.match(said):
            continue
        body, tall = [line], line.rect[3]
        for below in lines[index + 1:]:
            words = below.label or below.text
            further = below.rect[0] - line.rect[0]
            closing = re.fullmatch(r"[\])};,\s]+", words) is not None
            if ends.match(words) and further < tall * 0.8 or further < -tall * 0.6 or abs(further) <= tall * 0.6 and not closing and not re.match(r"\W{0,2}\d+[ |:]", said):
                break                           # as far to the left as the line that began it: the next thing
            body.append(below)
            if closing and abs(further) <= tall * 0.6:
                break
        out.append(replace(line, kind="text", rect=union(t.rect for t in body), label=said[:200], role="function" if begins is _FUNCTION else "class", text="\n".join(t.label or t.text for t in body)))
    return out


def of_kind(kind: str, things: list[Target], at: tuple[float, float] = (0.0, 0.0)) -> tuple[list[Target], bool]:
    """All of that kind, in the order they are read, and whether they are that for certain."""
    things = [t for t in things if not t.private and min(t.rect[2:]) > 1]
    role = lambda t: (t.role or "").lower()
    if kind == "function":
        return _blocks(things, _FUNCTION, re.compile(f"{_FUNCTION.pattern}|{_CLASS.pattern}")), True
    if kind == "class":
        return _blocks(things, _CLASS, _CLASS), True
    if kind in ("row", "column"):
        cells = [t for t in things if _CELL.search(role(t))]
        sure = len(cells) > 1
        if not sure:
            cells = [t for t in things if t.kind == "line" and (t.label or t.text)]
        if kind == "row":
            return [_joined(row, "row") for row in rows_of(cells)], True
        return [_joined(sorted(column, key=lambda t: t.rect[1]), "column") for column in _columns(cells)], sure
    if kind == "line":
        return [_joined(row, "line") for row in rows_of(_written(things, at))], True
    if kind == "paragraph":
        whole = [t for t in things if t.kind == "text" or role(t) == "paragraph" or t.kind == "line" and t.source == "access" and role(t) != "heading" and len((t.text or t.label).split()) >= 8]
        whole = [t for t in whole if not any(o is not t and distance(o.rect, *_middle(t.rect)) == 0 and o.area > t.area for o in whole)]
        alone = [t for t in things if t.kind == "line" and t.source == "ocr" and len(t.label.split()) >= 6 and not any(distance(o.rect, *_middle(t.rect)) == 0 for o in whole)]
        return in_order(merge([*whole, *alone])), True
    if kind == "heading":
        named = [t for t in things if role(t) in ("heading", "column header", "header item")]
        return in_order(named), True
    if kind == "link":
        return in_order(merge(t for t in things if t.kind == "link")), True
    if kind == "button":
        return in_order(merge(t for t in things if t.kind == "control" and "button" in role(t) and "radio" not in role(t))), True
    if kind == "checkbox":
        return in_order(merge(t for t in things if t.kind == "control" and re.search(r"check|radio|toggle|switch", role(t)))), True
    if kind == "field":
        return in_order(merge(t for t in things if t.kind == "field")), True
    if kind == "tab":
        return in_order(merge(t for t in things if "tab" in role(t) and "table" not in role(t))), True
    if kind == "item":
        return in_order(merge(t for t in things if re.search(r"list item|tree item|data item|menu item|option", role(t)))), True
    if kind == "icon":
        return in_order(merge(t for t in things if t.kind == "image" and max(t.rect[2:]) <= 128 or "icon" in role(t))), True
    if kind == "picture":
        return in_order(merge(t for t in things if t.kind == "image" and min(t.rect[2:]) >= 32)), True
    if kind == "chart":
        named = [t for t in things if t.kind in ("image", "panel") and _CHARTED.search(f"{t.label} {t.role}")]
        if named:
            return in_order(merge(named)), True
        drawn = [t for t in things if min(t.rect[2:]) >= 90 and t.rect[2] >= 140 and (t.kind == "image" or t.source == "vision" and t.kind == "shape")]
        return in_order(t for t in merge(drawn) if not any(o is not t and o.area > t.area and distance(o.rect, *_middle(t.rect)) == 0 for o in drawn)), False      # it looks like one: nobody says so
    return in_order(merge(t for t in things if t.kind in ("control", "link", "field", "image", "shape"))), True


def _columns(cells: list[Target]) -> list[list[Target]]:
    columns: list[list[Target]] = []
    for cell in sorted(cells, key=lambda t: t.rect[0]):
        x, _, w, _ = cell.rect
        home = next((c for c in columns if any(min(x + w, t.rect[0] + t.rect[2]) - max(x, t.rect[0]) > 0.4 * min(w, t.rect[2]) for t in c)), None)
        home.append(cell) if home is not None else columns.append([cell])
    return columns


def screen_called(name: str, around: Around) -> tuple[Optional[Rect], str]:
    """The screen meant by "my right monitor", or a sentence that says why there is none."""
    screens = list(around.screens)
    here = next((s for s in screens if distance(s, *around.at) == 0), screens[0] if screens else None)
    if not screens:
        return None, "I do not know your screens."
    if name in ("main", "first"):
        return screens[0], ""
    if len(screens) == 1:
        return None, "You have one screen, so I do not know which other you mean."
    across, down = sorted(screens, key=lambda s: _middle(s)[0]), sorted(screens, key=lambda s: _middle(s)[1])
    stacked = _middle(down[-1])[1] - _middle(down[0])[1] > 0.6 * min(s[3] for s in screens)
    if name == "other":
        others = [s for s in screens if s != here]
        return (others[0], "") if len(others) == 1 else (None, f"You have {len(screens)} screens. Say left, right or middle.")
    if name in ("top", "bottom"):
        return (down[0 if name == "top" else -1], "") if stacked else (None, "Your screens stand side by side. Say left or right.")
    if name == "middle":
        return (across[1], "") if len(across) == 3 else (None, "There is no middle one among your screens.")
    if name in ("second", "third"):
        n = {"second": 1, "third": 2}[name]
        return (screens[n], "") if n < len(screens) else (None, f"You have {len(screens)} screens.")
    if abs(_middle(across[0])[0] - _middle(across[-1])[0]) < 0.4 * min(s[2] for s in screens):
        return None, "Your screens stand one above the other. Say top or bottom."
    return across[0 if name == "left" else -1], ""


def _on_side(target: Target, side: tuple[str, ...], whole: Rect) -> bool:
    x, y = _middle(target.rect)
    fx, fy = (x - whole[0]) / max(1.0, whole[2]), (y - whole[1]) / max(1.0, whole[3])
    return all({"left": fx < 0.5, "right": fx > 0.5, "top": fy < 0.5, "bottom": fy > 0.5, "middle": 0.25 < fx < 0.75 and 0.2 < fy < 0.8}[part] for part in side)


def _gap(a: Rect, b: Rect) -> float:
    across, down = max(a[0] - b[0] - b[2], b[0] - a[0] - a[2], 0), max(a[1] - b[1] - b[3], b[1] - a[1] - a[3], 0)
    return (across ** 2 + down ** 2) ** 0.5


def _beside(pool: list[Target], relation: str, it: Rect) -> list[Target]:
    """Those that stand so to it, the nearest first."""
    ix, iy = _middle(it)
    out = []
    for thing in pool:
        r = thing.rect
        x, y = _middle(r)
        if overlap(r, it) > 0.6 or distance(it, x, y) == 0 and thing.area <= it[2] * it[3] or distance(r, ix, iy) == 0:
            continue                            # it itself, a part of it, or what it is in
        off_x, off_y = max(0.0, abs(x - ix) - (r[2] + it[2]) / 2), max(0.0, abs(y - iy) - (r[3] + it[3]) / 2)
        fits = {"beside": True, "above": y < iy and r[1] + r[3] <= it[1] + 0.35 * it[3], "below": y > iy and r[1] >= it[1] + 0.65 * it[3],
                "left": x < ix and r[0] + r[2] <= it[0] + 0.35 * it[2], "right": x > ix and r[0] >= it[0] + 0.65 * it[2]}[relation]
        if fits:
            astray = off_x if relation in ("above", "below") else off_y         # what is not straight above, below or beside counts as further away
            out.append((_gap(r, it) + (3 if relation != "beside" else 1.5) * astray, thing))
    return [thing for _, thing in sorted(out, key=lambda pair: pair[0])]


def _called(kind: str, many: bool = True) -> str:
    word = KINDS[kind][0] if kind else "thing"
    return f"{word}{'es' if word.endswith(('x', 's')) else 's'}" if many else word


def resolve(meant: Phrase, things: Iterable[Target], around: Around) -> Found:
    """The thing these words mean. Without one, ``why`` says what is there instead."""
    things = [t for t in things if not t.private]
    kind = meant.kind or around.before if meant.kind or not (meant.colour or meant.relation or meant.name) else ""
    if not kind and (meant.ordinal or meant.steps) and not (meant.colour or meant.name):
        return Found(why=f"The {ordinal_word(meant.ordinal) if meant.ordinal else 'next'} what? Say a line, a link, a button, or what it is.")
    whole, where = around.window, "in this window"
    if meant.monitor:
        whole, why = screen_called(meant.monitor, around)
        if whole is None:
            return Found(kind=kind, why=why)
        where = f"on your {meant.monitor} screen"
    it = around.it
    if meant.relation and meant.anchor is not None:
        by = resolve(replace(meant.anchor, monitor=meant.anchor.monitor or meant.monitor), things, replace(around, before="")) if meant.anchor.points or meant.anchor.kind else named(meant.anchor.name, things, around)
        if by.target is None:
            return Found(kind=kind, why=by.why)
        it = by.target
    if meant.relation and it is None:
        return Found(kind=kind, why="Next to what? Rest the reticle on it, or name it.")
    if meant.relation and not meant.monitor:
        whole = next((s for s in around.screens if distance(s, *_middle(it.rect)) == 0), whole)
        if not meant.anchor and around.window is not None and distance(around.window, *_middle(it.rect)) == 0:
            whole = around.window
    near = [t for t in things if whole is None or distance(whole, *_middle(t.rect)) == 0]
    if not meant.monitor and not meant.relation and around.title:
        near = [t for t in near if not t.window or t.window == around.title] or near
    pool, sure = of_kind(kind, near, around.at)
    if not pool and not meant.monitor:          # not in the window that is looked at: then anywhere
        pool, sure = of_kind(kind, things, around.at)
        whole, sure, where = None, sure and len(pool) == 1, "on the screen"
    everyone = pool
    if meant.name:
        pool = _with_name(pool, meant.name)
        if not pool:
            return Found(kind=kind, why=f"I see no {KINDS[kind][0] if kind else 'thing'} called {meant.name} {where}.")
    if meant.colour and pool:
        main, partly = [], []
        for thing in pool[:80]:
            colours = [str(c).split()[-1] for c in (around.colour(thing) if around.colour else [thing.extra.get("colour_name", "")]) if c]
            (main if colours[:1] == [meant.colour] else partly if meant.colour in colours else []).append(thing)
        pool = main or partly
        if not pool:
            return Found(kind=kind, why=f"I see nothing {meant.colour} {where} that I can tell apart." if not kind else f"None of the {_called(kind)} {where} looks {meant.colour} to me.")
        if not kind:                            # a red dot in a red button is the button
            pool = [t for t in pool if not any(o is not t and o.kind != "shape" and distance(o.rect, *_middle(t.rect)) == 0 for o in pool)]
    if not pool:
        return Found(kind=kind, why=_none_there(kind, where))
    if meant.relation:
        pool = _beside(pool, meant.relation, it.rect)
        if not pool:
            return Found(kind=kind, why=f"There is no {KINDS[kind][0] if kind else 'other thing'} {'next to it' if meant.relation == 'beside' else 'above it' if meant.relation == 'above' else 'below it' if meant.relation == 'below' else f'to the {meant.relation} of it'}.")
        nth = max(1, meant.ordinal) if meant.ordinal >= 0 else len(pool)
        if nth > len(pool):
            return Found(kind=kind, count=len(pool), why=_too_few(kind, len(pool), "there"))
        close = len(pool) > 1 and not meant.ordinal and _gap(pool[1].rect, it.rect) < _gap(pool[0].rect, it.rect) + 6 and meant.relation == "beside" and _gap(pool[0].rect, it.rect) > 2
        return _taken(pool[nth - 1], everyone, kind, sure and not close, why="There is one on either side." if close else "", others=pool)
    if meant.side:
        frame = whole or (union(t.rect for t in pool))
        sided = [t for t in pool if _on_side(t, meant.side, frame)]
        if not sided:
            return Found(kind=kind, count=len(pool), why=f"There is no {KINDS[kind][0] if kind else 'such thing'} at the {' '.join(meant.side)}." if len(pool) > 1 or not kind else f"The only {KINDS[kind][0]} {where} is not at the {' '.join(meant.side)}.")
        pool = sided
    if meant.steps:
        return _stepped(meant, pool, around, kind, sure, everyone)
    if meant.ordinal:
        if kind == "line" and meant.ordinal > 0 and re.search(r"line (?:number )?\d", meant.said):      # an editor that numbers its lines
            numbered = [t for t in pool if re.match(rf"\D{{0,2}}{meant.ordinal}\b[ |:]", t.label)]
            if len(numbered) == 1 and sum(bool(re.match(r"\D{0,2}\d+\b[ |:]", t.label)) for t in pool) > len(pool) / 2:
                return _taken(numbered[0], everyone, kind, sure)
        if meant.way in ("left", "right"):
            rows = rows_of(pool)                # counted along one row: that of the pointer, or else the longest, which is a guess
            on = next((row for row in rows if row[0].rect[1] <= around.at[1] <= row[0].rect[1] + row[0].rect[3]), None)
            sure = sure and (on is not None or len(rows) == 1 or kind == "column")
            pool = pool if kind == "column" else on or max(rows, key=len)
            pool = sorted(pool, key=lambda t: _middle(t.rect)[0], reverse=meant.way == "right")
        if abs(meant.ordinal) > len(pool):
            return Found(kind=kind, count=len(pool), why=_too_few(kind, len(pool), where))
        return _taken(pool[meant.ordinal - 1 if meant.ordinal > 0 else meant.ordinal], everyone, kind, sure, why="" if sure else "I am not certain of it.")
    if len(pool) == 1:
        return _taken(pool[0], everyone, kind, sure)
    under = [t for t in pool if distance(t.rect, *around.at) == 0]
    if under:
        return _taken(min(under, key=lambda t: t.area), everyone, kind, sure)
    best = max(pool, key=lambda t: t.area) if kind in ("picture", "chart") else pool[0]
    return _taken(best, everyone, kind, False, why=f"There are {len(pool)} of them.", others=pool)


def _none_there(kind: str, where: str) -> str:
    if kind in LINES:
        return f"I can read no {KINDS[kind][0]} {where}."
    if kind == "chart":
        return f"I see no chart {where}."
    return f"I see no {_called(kind, False)} {where} that the app tells me of."


def _too_few(kind: str, count: int, where: str) -> str:
    return f"I see only one {_called(kind, False)} {where}." if count == 1 else f"I see only {count} {_called(kind)} {where}."


def _taken(target: Target, everyone: list[Target], kind: str, sure: bool, why: str = "", others: Iterable[Target] = ()) -> Found:
    index = next((n for n, t in enumerate(everyone, 1) if t is target), 0)
    return Found(target, kind, index, len(everyone), sure, why, tuple(others))


def _stepped(meant: Phrase, pool: list[Target], around: Around, kind: str, sure: bool, everyone: list[Target]) -> Found:
    if kind in ("tab", "column") and re.search(r"\b(?:next|previous)\b", meant.said):       # they stand side by side: along the row, from the open one
        rows = [pool] if kind == "column" else rows_of(pool)
        x, y = around.at
        row, on = next(((row, n) for row in rows for n, t in enumerate(row) if "selected" in t.states), None) or next(((row, n) for row in rows for n, t in enumerate(row) if distance(t.rect, x, y) == 0), (None, 0))
        if row is None and kind == "column":
            row, on = next(((pool, n) for n, t in enumerate(pool) if t.rect[0] <= x < t.rect[0] + t.rect[2]), (None, 0))
        if row is None:
            return Found(kind=kind, count=len(pool), why=f"I cannot tell which {kind} you are on. Rest the reticle on it, or say the second {kind}.")
        if not 0 <= on + meant.steps < len(row):
            return Found(kind=kind, count=len(pool), why=f"There is no {kind} {'after' if meant.steps > 0 else 'before'} this one.")
        return _taken(row[on + meant.steps], everyone, kind, sure)
    x, y = _middle(around.it.rect) if around.it is not None and around.it.kind not in ("window", "panel") else around.at
    on = next((n for n, t in enumerate(pool) if distance(t.rect, x, y) == 0), None)
    if on is None:                              # between two of them
        above = sum(_middle(t.rect)[1] < y for t in pool)
        index = above + meant.steps - 1 if meant.steps > 0 else above + meant.steps
    else:
        index = on + meant.steps
    if not 0 <= index < len(pool):
        left = len(pool) - 1 - (on if on is not None else -1) if meant.steps > 0 else (on or 0)
        return Found(kind=kind, count=len(pool), why=f"There {'is' if left == 1 else 'are'} no {_called(kind)} that far {'down' if meant.steps > 0 else 'up'}." if left else f"There is no {_called(kind, False)} {'below' if meant.steps > 0 else 'above'} this one.")
    return _taken(pool[index], everyone, kind, sure)


def _with_name(pool: list[Target], words: str) -> list[Target]:
    wanted = [w for w in words.lower().split() if w not in ("of", "the", "a", "to")]
    return [t for t in pool if wanted and all(w in f"{t.label} {t.text[:200]}".lower() for w in wanted)]


def named(words: str, things: list[Target], around: Around) -> Found:
    """A thing by its own name, for "the button next to Save"."""
    hits = _with_name([t for t in things if t.kind in ("control", "link", "field", "image", "line", "text")], words)
    if not hits:
        return Found(why=f"I do not see {words} on the screen.")
    exact = [t for t in hits if t.label.lower() == words]
    pool = [t for t in exact or hits if around.window is None or distance(around.window, *_middle(t.rect)) == 0] or exact or hits
    return _taken(min(pool, key=lambda t: (len(t.label), t.area)), hits, "", len(pool) == 1)


# -- the other way round ---------------------------------------------------------------------------------------------------------

def ordinal_word(n: int) -> str:
    words = {v: k for k, v in _ORDINALS.items() if 1 <= v <= 12 and k not in ("top", "topmost")}
    if n < 0:
        return {-1: "last", -2: "second to last"}.get(n, f"{ordinal_word(-n)} from the end")
    return words.get(n) or f"{n}{'th' if 10 < n % 100 < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def count_words(found: Found) -> str:
    """Which of its kind it is: "the third function down", "the last row", "the only link"."""
    kind = KINDS[found.kind][0] if found.kind else "one"
    if found.count == 1:
        return f"the only {kind}"
    if not found.index:
        return f"a {kind}"
    if found.index == found.count and found.count > 2:
        return f"the last {kind}"
    across = found.kind in ("tab", "column")
    return f"the {ordinal_word(found.index)} {kind}{' from the left' if across else ' down' if found.kind in LINES and found.index > 1 else ''}"


def screen_words(rect: Rect, around: Around) -> str:
    """Which screen it is on, as its owner would say it. Empty where there is only one, or for the one the pointer is on."""
    screens = around.screens
    on = next((s for s in screens if distance(s, *_middle(rect)) == 0), None)
    if on is None or len(screens) < 2 or distance(on, *around.at) == 0:
        return ""
    for name in ("left", "right", "middle", "top", "bottom", "other"):
        if screen_called(name, around)[0] == on:
            return f"on your {name} screen"
    return "on another screen"


def spot_words(rect: Rect, whole: Rect) -> str:
    """Where in that window or screen: "at the top left", "in the middle"."""
    x, y = _middle(rect)
    fx, fy = (x - whole[0]) / max(1.0, whole[2]), (y - whole[1]) / max(1.0, whole[3])
    if rect[2] > 0.75 * whole[2]:
        fx = 0.5
    across, down = "left" if fx < 0.36 else "right" if fx > 0.64 else "", "top" if fy < 0.34 else "bottom" if fy > 0.66 else ""
    return f"at the {down} {across}".rstrip() if down else f"on the {across}" if across else "in the middle"


def in_words(rect: Rect, around: Around, things: Iterable[Target] = (), kind: str = "") -> str:
    """Where a box is, in the words of a person beside them: "the third line down, at the top left, on your right screen"."""
    parts = []
    if kind:
        window = around.window if around.window is not None and distance(around.window, *_middle(rect)) == 0 else None
        pool, _ = of_kind(kind, [t for t in things if window is None or distance(window, *_middle(t.rect)) == 0], _middle(rect))
        best = max(enumerate(pool, 1), key=lambda one: overlap(one[1].rect, rect), default=None)
        if best is not None and overlap(best[1].rect, rect) > 0.3:
            parts.append(count_words(Found(best[1], kind, best[0], len(pool))))
    screen = next((s for s in around.screens if distance(s, *_middle(rect)) == 0), None)
    whole = around.window if around.window is not None and distance(around.window, *_middle(rect)) == 0 else screen
    if whole is not None and rect[2] * rect[3] < 0.5 * whole[2] * whole[3]:
        parts.append(spot_words(rect, whole))
    if other := screen_words(rect, around):
        parts.append(other)
    return ", ".join(parts)


def called(target: Target, most: int = 60) -> str:
    """What to call it: its own words, cut short; a function by its name alone. Nothing where it has none."""
    label = " ".join(redact(target.label or target.text).split())
    if target.role in ("function", "class") and (own := re.search(r"(?:def|function\*?|fn|func|sub|proc|fun|class|struct|interface|trait|enum|impl|const|let|var) \(?([\w$~:.]+)|([\w~]+) ?\(", label)):
        return own[1] or own[2]
    if target.kind == "shape" or label.lower() in ("", target.role.lower()):
        return ""
    return label if len(label) <= most else label[:most].rsplit(" ", 1)[0].rstrip(" ,;:·") + "…"
