"""One look at the whole and one at the detail: a small overview of the screens above a sharp piece around the reticle, in
one picture, so that any model that sees can take it. And for when there is no such model, what a person may have overlooked,
told by rule from what the senses list: an error, a field that must be filled, a button that is greyed out, something not saved.

Nothing here looks at the screen by itself: it is given pictures and lists, made because the person asked.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, replace
from typing import Any, Iterable, Optional, Sequence

from ..sense.privacy import redact
from ..sense.snap import Rect, Target, distance
from . import reading, troubles
from .understanding import _sentences, subject_of

OVERVIEW, OVERVIEW_WIDE = 768, 1280             # the longest side of the overview, for one screen and for several: enough for what is where, too little to read by
TILE, LAPS = (1400, 900), (400, 60)             # the screens are read in pieces of this size, which lap over so that no line is cut in every one
SHARP = (1024, 640)                             # the piece around the reticle, as large as it is on the screen
GAP = 10

_PLEASE = r"(?:(?:please|now|then|so|okay|ok|can you|could you|would you|will you|just)[, ]+)*"
MISSING = (r"(?:what|anything|is there anything|is there something|do you see (?:what|anything|something)|tell me what) (?:am i|i am|i'm|i’m|that i am|i might be|am i maybe) (?:missing|overlooking|not seeing)(?: here| on (?:this|the|my) (?:screen|page))?|what (?:did|have) i (?:overlook|overlooked|missed here)(?: here)?|"
           r"(?:have |take )(?:a )?(?:quick )?(?:look|glance)(?: at (?:this|the screen|my screen|it))?|glance at (?:this|the screen|my screen|my screens|it)|does anything (?:here )?(?:look|seem) (?:wrong|off|odd)(?: here| to you)?|what(?:'s|’s| is) (?:wrong|off|odd) (?:here|with this)")
EXPLAIN = (r"explain (?:this|that|it|what (?:i am|i'm|i’m) looking at|what (?:this|that) is|what is (?:here|on (?:the|my) screen)|the screen|my screen)(?: to me| here| for me)?|help me (?:to )?understand (?:this|that|what (?:i am|i'm|i’m) looking at)|"
           r"walk me through (?:this|what is on (?:the|my) screen)|make sense of (?:this|that)(?: for me)?")
LOOKING = r"what (?:am i|are we) looking at(?: here)?"           # her own order without a model; with one it takes a look too
_WANTS = {name: re.compile(rf"{_PLEASE}(?:{pattern})(?: please)?[?.!\s]*", re.IGNORECASE) for name, pattern in (("missing", MISSING), ("explain", f"{EXPLAIN}|{LOOKING}"))}


def wants(text: str) -> str:
    """Whether a glance at everything is asked for: "missing", "explain" or nothing."""
    text = " ".join(text.split())
    return next((name for name, pattern in _WANTS.items() if len(text) < 120 and pattern.fullmatch(text)), "")


# -- the picture --------------------------------------------------------------------------------------------------------------

def sharp_box(at: Sequence[float], screen: Rect, about: Optional[Rect] = None) -> tuple[int, int, int, int]:
    """The piece worth seeing sharply: around the thing where it fits, else around the pointer, and all of it on that screen."""
    wide, tall = min(SHARP[0], screen[2]), min(SHARP[1], screen[3])
    x, y = at
    if about is not None and about[2] <= 1.8 * wide and about[3] <= 1.8 * tall:
        wide, tall = min(screen[2], max(wide, about[2] + 60)), min(screen[3], max(tall, about[3] + 60))
        x, y = about[0] + about[2] / 2, about[1] + about[3] / 2
    left = max(screen[0], min(x - wide / 2, screen[0] + screen[2] - wide))
    top = max(screen[1], min(y - tall / 2, screen[1] + screen[3] - tall))
    return round(left), round(top), round(wide), round(tall)


def overview_size(desktop: Rect) -> int:
    """How long the overview's longer side is: several screens side by side get more of it."""
    return round(min(OVERVIEW_WIDE, max(OVERVIEW, OVERVIEW * desktop[2] / max(1.0, 1.9 * desktop[3]))))


def tiles(screen: Rect) -> list[tuple[int, int, int, int]]:
    """A screen as pieces small enough to be read in good time."""
    def along(start: float, long: float, most: int, lap: int) -> list[tuple[float, float]]:
        if long <= most * 1.2:                  # one piece somewhat larger is quicker than two
            return [(start, long)]
        count = -int(-(long - lap) // (most - lap))
        step = (long - lap) / count
        return [(start + n * step, step + lap) for n in range(count)]
    return [(round(x), round(y), round(w), round(h)) for y, h in along(screen[1], screen[3], TILE[1], LAPS[1]) for x, w in along(screen[0], screen[2], TILE[0], LAPS[0])]


def piece(whole: Any, box: Rect, longest: Optional[int] = None, quality: int = 90) -> Any:
    """A part of a look as a look of its own, made smaller where it is longer than ``longest``. All of a glance comes from one
    picture this way, so what was read in it is what is sent."""
    from PIL import Image
    x, y, w, h = ((v - corner) / whole.scale for v, corner in zip(box, (whole.left, whole.top, 0, 0)))
    cut = whole.picture.crop((max(0, round(x)), max(0, round(y)), min(whole.picture.width, round(x + w)), min(whole.picture.height, round(y + h))))
    smaller = max(1.0, max(cut.size) / longest) if longest else 1.0
    if smaller > 1:
        cut = cut.resize((max(1, round(cut.width / smaller)), max(1, round(cut.height / smaller))), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    cut.save(out, "JPEG", quality=quality)
    return replace(whole, jpeg=out.getvalue(), left=whole.left + max(0, round(x)) * whole.scale, top=whole.top + max(0, round(y)) * whole.scale, scale=whole.scale * smaller, picture=None)


@dataclass(frozen=True)
class Whole:
    """All screens at their own size, in memory for as long as a glance takes."""

    picture: Any                    # of the imaging library
    left: float
    top: float
    scale: float
    hidden: int = 0
    jpeg: bytes = b""

    @classmethod
    def of(cls, look: Any) -> "Whole":
        from PIL import Image
        return cls(Image.open(io.BytesIO(look.jpeg)).convert("RGB"), look.left, look.top, look.scale, getattr(look, "hidden", 0))


#: A reader loses a sign that stands alone, as in "api_key = x1y2z3": what looks like a value right behind such a word is one.
_KEEPS = re.compile(r"\b(?:password|passwd|pwd|passcode|secret|api[ _-]?key|access[ _-]?token)\b[ :=]*(?=\S*\d)(?=\S*[^\d\s]|\d{4,}\b)\S{4,}", re.IGNORECASE)
_ASKS = re.compile(r"\b(?:password|passwd|pwd|passcode|secret|api[ _-]?key|access[ _-]?token)\s*[:=]\s*$", re.IGNORECASE)


def secret_lines(read: Iterable[Target]) -> list[Rect]:
    """Where a line stands that holds a key, a password or a card number. Of a private key written out, all lines of it. Behind
    a "password:" with nothing that could be read after it, the space where one would stand."""
    out, within = [], False
    for t in sorted((t for t in read if t.kind in ("line", "word")), key=lambda t: t.rect[1]):
        within = within or re.search(r"BEGIN [A-Z ]*PRIVATE KEY", t.label) is not None
        if within or redact(t.label) != t.label or _KEEPS.search(t.label):
            out.append(t.rect)
        elif t.kind == "line" and _ASKS.search(t.label):
            out.append((t.rect[0], t.rect[1], t.rect[2] + 25 * t.rect[3], t.rect[3]))
        if re.search(r"END [A-Z ]*PRIVATE KEY", t.label):
            within = False
    return out


def compose(overview: Any, sharp: Any, at: Sequence[float], secrets: Iterable[Rect] = ()) -> tuple[bytes, str]:
    """The two looks as one picture, and the words that tell a model how to read it. Each look has jpeg, left, top and scale."""
    from PIL import Image, ImageDraw
    above, below = (Image.open(io.BytesIO(look.jpeg)).convert("RGB") for look in (overview, sharp))
    for look, picture in ((overview, above), (sharp, below)):
        draw = ImageDraw.Draw(picture)
        for x, y, w, h in secrets:
            a, b = (x - look.left) / look.scale - 2, (y - look.top) / look.scale - 2
            draw.rectangle((a, b, a + w / look.scale + 4, b + h / look.scale + 4), fill=(24, 24, 24))
    frame = tuple((v - corner) / overview.scale for v, corner in ((sharp.left, overview.left), (sharp.top, overview.top)))
    size = (below.width * sharp.scale / overview.scale, below.height * sharp.scale / overview.scale)
    ImageDraw.Draw(above).rectangle((*frame, frame[0] + size[0] - 1, frame[1] + size[1] - 1), outline=(0, 220, 255), width=2)
    whole = Image.new("RGB", (max(above.width, below.width), above.height + GAP + below.height), (0, 0, 0))
    whole.paste(above, (0, 0))
    whole.paste(below, (0, above.height + GAP))
    out = io.BytesIO()
    whole.save(out, "JPEG", quality=82)
    x, y = round((at[0] - sharp.left) / sharp.scale), round((at[1] - sharp.top) / sharp.scale) + above.height + GAP
    hidden = max(getattr(overview, "hidden", 0), getattr(sharp, "hidden", 0))
    return out.getvalue(), (f"The picture has two parts. The upper {above.height} pixels are all of their screens, small; the frame there shows where the lower part is from. "
                            f"The lower part is that piece, sharp, with the reticle at {x},{y} of the whole picture"
                            + (". What is private is blacked out: say nothing about it but that it is private" if hidden or secrets else ""))


# -- without a model that sees --------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Finding:
    """Something that may have been overlooked, as a sentence. ``weight`` puts the most pressing first."""

    says: str
    weight: float
    target: Optional[Target] = None


_WRONG = re.compile(r"\b(?:errors?|failed|failure|fatal|invalid|expired|overdue|denied|declined|rejected|not saved|unsaved|could ?n[o'’]t|cannot|can['’]t|unable to|not responding|no connection|offline|disconnected|out of (?:date|space|memory)|incorrect|conflict)\b", re.IGNORECASE)
_WARNS = re.compile(r"\b(?:warning|caution|attention|important|deadline|expires|ends (?:today|tomorrow)|last chance|action (?:required|needed)|cannot be undone|unread)\b", re.IGNORECASE)
_ALL_WELL = re.compile(r"\b(?:no|0|zero|without) (?:\w+ )?(?:errors?|failures?|conflicts?|warnings?)\b", re.IGNORECASE)
_SENDS = re.compile(r"^(?:submit|send|save|next|continue|pay|buy|order|confirm|finish|sign in|log in|register|apply|publish|post|create|book)\b", re.IGNORECASE)
_MUST = re.compile(r"\*\s*:?\s*$|\(required\)|\brequired\b", re.IGNORECASE)


def _bare(label: str) -> str:
    return re.sub(r"\s*(?:\*|\(required\)|\brequired\b)\s*:?\s*$", "", label, flags=re.IGNORECASE).strip(" :")


def overlooked(things: Iterable[Target], at: Sequence[float] = (0, 0), clashes: Iterable[str] = (), most: int = 6) -> list[Finding]:
    """What on the screen asks for attention, the most pressing first. Of a private field only that it is empty is ever known, and not even that is told."""
    things = [t for t in things if not t.private]
    out: list[Finding] = [Finding(sentence, 2.6) for sentence in list(clashes)[:2]]
    for title in dict.fromkeys(t.window for t in things if re.match(r"\s*[*●•]\s*\S", t.window)):
        out.append(Finding(f"“{subject_of(title)}” is not saved yet.", 1.6))
    said: set[str] = set()
    for t in things:
        label, states = " ".join((t.label or "").split()), set(t.states)
        if t.kind == "field" and _MUST.search(label) and not t.text.strip() and _bare(label):
            out.append(Finding(f"“{_bare(label)[:60]}” has to be filled in, and is empty.", 2.4, t))
        elif t.kind == "control" and "disabled" in states and _SENDS.match(label):
            out.append(Finding(f"“{label[:40]}” is greyed out.", 1.8, t))
        elif t.kind in ("line", "text", "link", "control"):
            words = label if t.kind != "text" else " ".join(t.text.split())
            if t.kind == "control" and not re.search(r"\(\d+\)|unread", label):
                continue
            sentence = next((s for s in _sentences(redact(words)) if _WRONG.search(s) and not _ALL_WELL.search(s)), "") or next((s for s in _sentences(redact(words)) if _WARNS.search(s) and not _ALL_WELL.search(s)), "")
            if not sentence or len(sentence.split()) < 2 or len(sentence) > 240 or any(sentence.casefold() in one or one in sentence.casefold() for one in said):
                continue
            said.add(sentence.casefold())
            known = troubles.signature(words) is not None
            out.append(Finding(f"It says: “{sentence[:150].rstrip('.')}”.", 3.0 if known else 2.5 if _WRONG.search(sentence) else 1.4, t))
    for t in things:
        if t.kind == "text" and reading.worth_reading(t.text):
            for ask in reading.read(t.text).asks[:1]:
                if not any(ask.casefold() in one or one in ask.casefold() for one in said):
                    said.add(ask.casefold())
                    out.append(Finding(f"You are asked: “{redact(ask)[:150].rstrip('.')}”.", 1.5, t))
    # What the pointer is on they have seen: what is elsewhere is what one misses.
    score = lambda one: one.weight - (0.8 if one.target is not None and distance(one.target.rect, *at) < 40 else 0)
    return sorted(out, key=lambda one: -score(one))[:most]


def listed(things: Iterable[Target], title: str, most: int = 1600) -> str:
    """What can be read in the window, line by line, for a model without eyes. Without what is private, and cut to a bound."""
    from .pointing import rows_of
    out, size = [], 0
    lines = [t for t in things if not t.private and (not title or not t.window or t.window == title) and t.kind in ("line", "link", "control", "field") and (t.label or t.text)]
    for row in rows_of(lines):
        words = " | ".join(dict.fromkeys(" ".join(redact(t.label or t.text).split())[:160] + (f" = {' '.join(redact(t.text).split())[:80]}" if t.kind == "field" and t.label and t.text else "") for t in row))
        if words and (not out or out[-1] != words):
            size += len(words) + 1
            if size > most:
                break
            out.append(words)
    return redact("\n".join(out))
