"""What the box beside a locked target says: what it is, what state it is in, what can be done with it, where it is.

Only what the app, the picture or the storyboard really gave is listed. Nothing is guessed, and a private
thing says no more than that it is private.
"""

from __future__ import annotations

from typing import Optional

from ..mind.reading import read, rows_of, word_rows
from ..sense.snap import Target

Row = tuple[str, str, str]              # what, its value, and agree, conflict, change or nothing
NAMES = {"static": "text", "edit": "text field", "entry": "text field", "text": "text field", "push button": "button", "hyperlink": "link", "frame": "window",
         "page tab": "tab", "tab item": "tab", "custom": "", "pane": "", "panel": "", "document web": "page", "document text": "document"}
CAN = {"press": "press it", "switch": "switch it", "choose": "choose it", "open": "open it", "type": "type in it", "set": "set it", "scroll": "scroll it"}
FROM = {"ocr": "read from the picture", "vision": "seen in the picture"}


def reads_whole(target: Target, box: Optional[Target]) -> bool:
    """Whether what is locked on to is a box of text, to be told as a whole: the box itself, or a line of it between its words."""
    return box is not None and (box is target or target.kind == "line" or target.kind in ("panel", "field", "window") and box.rect == target.rect)


def title(target: Target, box: Optional[Target] = None) -> str:
    if reads_whole(target, box):
        return "TEXT"
    role = NAMES.get(target.role, target.role)
    return (role or {"word": "word", "line": "text", "shape": "shape", "image": "picture", "control": "control"}.get(target.kind, "area")).upper()


def details(target: Target, known: tuple[Row, ...] = (), box: Optional[Target] = None) -> tuple[Row, ...]:
    """The rows, the most useful first. ``box`` is the box of text it is in, which was read as a whole."""
    if target.private:
        return (("Private", "I do not read this", ""),)
    if box is not None and box.private:
        box = None
    where = target.window or target.app
    if reads_whole(target, box):        # all of the box: what it comes to, and what the storyboard has against it
        read_as = list(rows_of(read(box.text)))
        told = [*read_as[:1], *(row for row in known if row[2]), *read_as[1:]]         # what it says, who says otherwise, then the rest
        told += [row for row in known if not row[2] and row[0] not in ("Seen in", *(name for name, _, _ in told))][:2]
        return tuple([*told[:6], *((("Window", where[:120], ""),) if where and target.kind != "window" else ())][:7])
    if box is not None and target.kind in ("word", "link") and target.label:     # one word of it, by what the box says
        sentence = " ".join(target.text.split())
        told = [("Says", " ".join(target.label.split())[:240], "")]
        told += [("In", sentence[:240], "")] if sentence and sentence != told[0][1] else []
        told += [row for row in known if row[2]]
        told += word_rows(target.label, sentence, box.text)
        told += [row for row in known if not row[2] and row[0] != "Seen in"]
        if target.kind == "link" and "press" in target.extra.get("can", ()):
            told.append(("You can", "open it", ""))
        return tuple([*told[:6], *((("Window", where[:120], ""),) if where else ())][:7])
    rows: list[Row] = []
    name = " ".join(target.label.split())
    named = target.source == "vision" and any(what in ("This is", "Looks like", "Looks", "Game", "Page") for what, _, _ in known)
    if named:                           # "dark grey shape" is no name for the Moon
        name = ""
    if name:
        rows.append(("Says" if target.kind in ("word", "line", "link") else "Name", name[:240], ""))
    text = " ".join(target.text.split())
    if text and text != name:
        rows.append(("In" if target.kind in ("word", "link") else "Holds", text[:240], ""))
    if target.states:
        rows.append(("State", ", ".join(target.states), "change" if "disabled" in target.states else ""))
    rows += [row for row in known if row[2]]                # where sources agree or disagree
    can = [CAN[word] for word in target.extra.get("can", ()) if word in CAN]
    if can and "disabled" not in target.states:
        rows.append(("You can", ", ".join(can), ""))
    if target.extra.get("keys"):
        rows.append(("Keys", str(target.extra["keys"]), ""))
    if target.extra.get("help") and target.extra["help"] != name:
        rows.append(("Help", str(target.extra["help"]), ""))
    if target.kind == "shape" and not named:
        rows.append(("Size", f"{round(target.rect[2])} × {round(target.rect[3])}", ""))
    rows += [row for row in known if not row[2] and row[0] != "Seen in"]
    where = target.window or target.app
    if where and target.kind != "window":
        rows.append(("Window", where[:120], ""))
    if target.app and target.app.lower() not in where.lower():
        rows.append(("App", target.app, ""))
    if target.source in FROM and not named:
        rows.append(("Source", FROM[target.source], ""))
    return tuple(rows[:7])
