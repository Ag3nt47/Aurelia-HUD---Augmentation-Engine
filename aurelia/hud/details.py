"""What the box beside a locked target says: what it is, what state it is in, what can be done with it, where it is.

Only what the app, the picture or the storyboard really gave is listed. Nothing is guessed, and a private
thing says no more than that it is private.
"""

from __future__ import annotations

from ..sense.snap import Target

Row = tuple[str, str, str]              # what, its value, and agree, conflict, change or nothing
NAMES = {"static": "text", "edit": "text field", "entry": "text field", "text": "text field", "push button": "button", "hyperlink": "link", "frame": "window",
         "page tab": "tab", "tab item": "tab", "custom": "", "pane": "", "panel": "", "document web": "page", "document text": "document"}
CAN = {"press": "press it", "switch": "switch it", "choose": "choose it", "open": "open it", "type": "type in it", "set": "set it", "scroll": "scroll it"}
FROM = {"ocr": "read from the picture", "vision": "seen in the picture"}


def title(target: Target) -> str:
    role = NAMES.get(target.role, target.role)
    return (role or {"word": "word", "line": "text", "shape": "shape", "image": "picture", "control": "control"}.get(target.kind, "area")).upper()


def details(target: Target, known: tuple[Row, ...] = ()) -> tuple[Row, ...]:
    """The rows, the most useful first."""
    if target.private:
        return (("Private", "I do not read this", ""),)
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
