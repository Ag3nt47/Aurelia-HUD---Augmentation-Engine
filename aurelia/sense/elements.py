"""What the app under the pointer says about itself.

Each desktop has one way for an app to name its buttons, fields and text: UI Automation on
Windows, AT-SPI on Linux. A finder asks it what is at one point and gets back that thing, the
word or line in it, and everything it sits inside, up to the window. That is one short walk down
one branch, never a read of the whole window, so it stays quick on a slow computer.

A finder belongs to one thread: make it on the thread that will use it.
"""

from __future__ import annotations

import logging
import os
import re
import sys
import time
from dataclasses import dataclass, replace
from typing import Iterator, Optional

from .privacy import Privacy, redact
from .snap import Rect, Target, distance

log = logging.getLogger("aurelia.sense")
MAX_DEPTH = 40
TRAIL_S = 0.3           # for so long the way down to a thing is taken as it was
MAX_TEXT = 4000
BOX_AREA = 700_000          # a dialog or a card is smaller than this; what is larger is a page and is read by its paragraphs
PAGE_AREA = 1_400_000           # and a paragraph larger than this is a page
SAYING = {"label", "static", "paragraph", "heading", "caption", "text", "link", "hyperlink", "list item", "table cell"}     # what a box says, as against what it does
_URL = re.compile(r"^(https?://|www\.)\S+$", re.IGNORECASE)


@dataclass(frozen=True)
class Window:
    app: str
    title: str
    pid: int
    rect: Rect
    handle: int = 0
    private: bool = False
    over: bool = False          # it lies above everything an app can draw, as the Start menu does


_KINDS = {
    "field": {"entry", "password text", "text", "terminal", "document text", "document web", "spin button", "edit", "document", "editbar", "date editor"},
    "link": {"link", "hyperlink"},
    "image": {"image", "icon", "canvas", "drawing area", "animation"},
    "line": {"label", "static", "paragraph", "heading", "caption"},
    "window": {"frame", "window", "dialog", "alert", "file chooser"},
    "control": {"push button", "button", "toggle button", "check box", "radio button", "combo box", "menu item", "menu", "check menu item",
                "radio menu item", "page tab", "tab item", "list item", "tree item", "table cell", "slider", "scroll bar", "column header",
                "row header", "split button", "data item", "header item", "thumb"},
}


def kind_of(role: str) -> str:
    return next((kind for kind, roles in _KINDS.items() if role in roles), "panel")


def word_at(line: str, place: int) -> Optional[tuple[int, int]]:
    """From where to where the word at this place goes, without what surrounds it: "$1,200" and a
    whole address are one. None between words, and where a script writes without spaces."""
    found = next((m for m in re.finditer(r"\S+", line) if m.start() <= place < m.end()), None)
    if found is None or len(found.group()) > 60 and not _URL.match(found.group()):
        return None
    word = found.group()
    bare = word.strip(".,;:!?()[]{}\"'“”‘’")
    start = found.start() + (word.index(bare) if bare else 0)
    return start, start + len(bare or word)


class NoElements:
    """For a desktop with no finder: windows are not known, and shapes and words do the work."""

    name = "none"

    def windows(self) -> list[Window]:
        return []

    def window_at(self, x: int, y: int) -> Optional[Window]:
        return None

    def at(self, x: int, y: int, window: Optional[Window] = None) -> list[Target]:
        return []

    def focused(self) -> Optional[Target]:
        """What the keyboard acts on now, if an app says so."""
        return None

    def in_use(self) -> Optional[tuple[str, str, str]]:
        """The app and title of the window in front, and what can be read now where the keyboard is. None: not told, or private."""
        return None

    def everything(self, window: Window, most: int = 600) -> list[Target]:
        """All that can be seen in a window and has a name or can be used."""
        return []


class AtspiElements:
    """Linux under X11. Only for a process with no toolkit in it: a toolkit's own loop would run this
    library on another thread at the same time, and it crashes."""

    name = "atspi"

    def __init__(self, privacy: Optional[Privacy] = None, own_pids: Optional[set[int]] = None) -> None:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
        from Xlib import X, display
        self._a, self._x = Atspi, X
        Atspi.init()
        Atspi.set_timeout(250, 1500)  # an app that hangs must not hang the reticle
        self._display = display.Display()
        self._root = self._display.screen().root
        self.privacy = privacy or Privacy()
        self.own = own_pids or {os.getpid()}
        self._atoms = {name: self._display.intern_atom(name) for name in
                       ("_NET_CLIENT_LIST_STACKING", "_NET_WM_PID", "_NET_WM_NAME", "_NET_FRAME_EXTENTS", "_GTK_FRAME_EXTENTS", "_NET_ACTIVE_WINDOW")}
        self._held: Optional[tuple] = None  # the window last asked for, and its frame
        self._boxed: dict = {}    # the dialogs and cards read as a whole of late, and when
        self._trail: Optional[tuple] = None     # the way down to the thing looked at last, and when
        self._line: Optional[tuple] = None      # the line of text the pointer was on last, and what stands around it

    def _property(self, window, name: str):
        found = window.get_full_property(self._atoms[name], self._x.AnyPropertyType)
        return found.value if found else None

    def windows(self) -> list[Window]:
        """Every visible app window, topmost first."""
        return list(self._each())

    def _each(self) -> Iterator[Window]:
        """The same one at a time: whoever needs only the topmost does not wait for the others."""
        for handle in reversed(list(self._property(self._root, "_NET_CLIENT_LIST_STACKING") or [])):
            try:
                window = self._display.create_resource_object("window", handle)
                if window.get_attributes().map_state != self._x.IsViewable:
                    continue
                pid = int((self._property(window, "_NET_WM_PID") or [0])[0])
                if pid in self.own:
                    continue
                size = window.get_geometry()
                corner = self._root.translate_coords(window, 0, 0)
                # A window that draws its own shadow says how wide it is: the shadow is not the window.
                left, right, top, bottom = (list(self._property(window, "_GTK_FRAME_EXTENTS") or []) + [0] * 4)[:4]
                title = self._property(window, "_NET_WM_NAME")
                title = title.decode("utf-8", "replace") if isinstance(title, bytes) else (window.get_wm_name() or "")
                app = (window.get_wm_class() or ("", ""))[1]
                rect = (corner.x + left, corner.y + top, size.width - left - right, size.height - top - bottom)
                found = Window(app, title[:300], pid, rect, handle, self.privacy.private(app, title))
            except Exception:  # it closed while being read
                continue
            yield found

    def window_at(self, x: int, y: int) -> Optional[Window]:
        return next((w for w in self._each() if w.rect[0] <= x < w.rect[0] + w.rect[2] and w.rect[1] <= y < w.rect[1] + w.rect[3]), None)

    def _frame(self, window: Window):
        """The window as accessibility knows it. Finding it means asking every app, so it is kept."""
        now = time.monotonic()
        if self._held and self._held[0] == (window.handle, window.pid):
            if now - self._held[2] < TRAIL_S:
                return self._held[1]        # asked a moment ago whether it still shows
            try:
                if self._held[1].get_state_set().contains(self._a.StateType.SHOWING):
                    self._held = (*self._held[:2], now)
                    return self._held[1]
            except Exception:
                pass
        frame = self._search(window)
        self._held = ((window.handle, window.pid), frame, now) if frame is not None else None
        return frame

    def _search(self, window: Window):
        desktop = self._a.get_desktop(0)
        best, best_gap = None, 1e9
        for index in range(desktop.get_child_count()):
            app = desktop.get_child_at_index(index)
            try:
                if app is None or app.get_process_id() != window.pid:
                    continue
                for number in range(app.get_child_count()):
                    frame = app.get_child_at_index(number)
                    box = frame.get_component_iface().get_extents(self._a.CoordType.SCREEN)
                    gap = abs(box.x - window.rect[0]) + abs(box.y - window.rect[1]) + abs(box.width - window.rect[2])
                    if gap < best_gap and frame.get_state_set().contains(self._a.StateType.SHOWING):
                        best, best_gap = frame, gap
            except Exception:
                continue
        return best

    def _children_at(self, node, x: int, y: int):
        """The child under the point. The app is asked first; one that answers with nothing useful
        is looked through by hand, a few dozen children at most."""
        try:
            found = node.get_component_iface().get_accessible_at_point(x, y, self._a.CoordType.SCREEN)
            if found is not None and found != node:
                return found
        except Exception:
            pass
        try:
            count = min(node.get_child_count(), 60)
        except Exception:
            return None
        best, best_area, unplaced = None, None, None
        for index in range(count):
            try:
                child = node.get_child_at_index(index)
                if child is None or not child.get_state_set().contains(self._a.StateType.SHOWING):
                    continue
                box = child.get_component_iface().get_extents(self._a.CoordType.SCREEN)
                if box.width <= 0 or box.height <= 0:
                    unplaced = unplaced or child  # GTK's notebook tabs say nothing of where they are, yet hold the page
                    continue
                if box.x <= x < box.x + box.width and box.y <= y < box.y + box.height:
                    area = box.width * box.height
                    if best is None or area < best_area:
                        best, best_area = child, area
            except Exception:
                continue
        return best if best is not None else unplaced

    def at(self, x: int, y: int, window: Optional[Window] = None) -> list[Target]:
        window = window or self.window_at(x, y)
        if window is None:
            return []
        shell = Target("window", window.rect, label=window.title, role="window", app=window.app, window=window.title, pid=window.pid, private=window.private)
        if window.private:
            return [replace(shell, label="Private window", window="", app="")]
        out, path, node = [shell], [window.app or window.title], self._frame(window)
        holders = [(node, shell)] if node is not None else []
        # A pointer that moves stays in the same thing for many looks: in a page of text, a list, a picture. The way
        # down to it was a dozen questions to the app, and is taken as it was for a moment; only what lies below it,
        # and the word, are asked anew. With the pointer out of any of them, or the window moved, it is asked from the top.
        key, now, trail = (window.handle, window.pid, window.rect, id(node)), time.monotonic(), self._trail
        known = trail[2] if trail and trail[0] == key and now - trail[1] < TRAIL_S and all(_holds(step[1].rect, x, y) for step in trail[2] if step[1] is not None) else []
        steps: list[tuple] = []
        for _ in range(MAX_DEPTH):
            text = None                 # not asked yet whether it has text of its own
            if known:
                node, target, text = known.pop(0)
            else:
                child = self._children_at(node, x, y) if node is not None else None
                if child is None or child == node:
                    break
                node = child
                try:
                    target = self._target(node, window, tuple(path))
                except Exception:
                    break
            steps.append([node, target, text])
            if target is None:
                continue
            out.append(target)
            if target.kind in ("panel", "window") and not target.private:
                holders.append((node, target))
            if target.label and target.kind != "window":
                path.append(target.label[:60])
            if not target.private and text is not False:
                # Most things have no text of their own, and saying so was a question to the app each time.
                text = steps[-1][2] = text or node.get_text_iface() or False
                if text is not False:
                    out += self._words(node, x, y, target, tuple(path), text)
        self._trail = (key, trail[1] if trail and trail[0] == key and now - trail[1] < TRAIL_S else now, steps)
        return with_box(out, holders, self._said_in)

    def forget(self) -> None:
        """What is on the screen has changed: the way down is asked anew."""
        self._trail = self._line = None

    def _said_in(self, node, target: Target) -> str:
        """All that a dialog or a card says, line by line, as far as a quarter of a second gets."""
        now, key = time.monotonic(), (target.pid, target.window, target.rect)
        if (held := self._boxed.get(key)) and now - held[0] < 4:
            return held[1]
        lines, waiting, ends = [], [node], now + 0.25
        while waiting and len(lines) < 80 and time.monotonic() < ends:
            one = waiting.pop(0)
            try:
                for index in range(min(one.get_child_count(), 60)):
                    child = one.get_child_at_index(index)
                    if child is None or not child.get_state_set().contains(self._a.StateType.SHOWING):
                        continue
                    role = child.get_role_name()
                    if role == "password text":
                        continue
                    waiting.append(child)
                    if role in SAYING:
                        iface = child.get_text_iface()
                        said = self._a.Text.get_text(iface, 0, min(self._a.Text.get_character_count(iface), 600)) if iface is not None else ""
                        lines.append(" ".join((said or child.get_name() or "").split()))
            except Exception:           # it went away while being read
                continue
        return kept_box(self._boxed, key, redact("\n".join(dict.fromkeys(line for line in lines if line)))[:MAX_TEXT])

    def _keyboard_on(self) -> Optional[tuple]:
        """The node with the keyboard, and its window."""
        active = self._property(self._root, "_NET_ACTIVE_WINDOW")
        window = next((w for w in self._each() if w.handle == active[0]), None) if active else None
        if window is None or window.private:
            return None
        kinds, everything = self._a.CollectionMatchType, self._a.CollectionMatchType.ALL
        rule = self._a.MatchRule.new(self._a.StateSet.new([self._a.StateType.FOCUSED]), kinds.ALL, {}, everything, [], everything, [], everything, False)
        found = self._frame(window).get_collection_iface().get_matches(rule, self._a.CollectionSortOrder.CANONICAL, 1, True)
        return (found[0], window) if found else None

    def focused(self) -> Optional[Target]:
        try:
            on = self._keyboard_on()
            return self._target(on[0], on[1], (on[1].app or on[1].title,)) if on else None
        except Exception as error:  # not every app can be searched
            log.debug("The keyboard's place is not known: %s", error)
            return None

    def in_use(self) -> Optional[tuple[str, str, str]]:
        try:
            on = self._keyboard_on()
            iface = on[0].get_text_iface() if on and on[0].get_role_name() != "password text" else None
            if iface is None:
                return None
            end = self._a.Text.get_character_count(iface)       # what a terminal wrote last stands at its end
            return on[1].app, on[1].title, redact(self._a.Text.get_text(iface, max(0, end - MAX_TEXT), end) or "")
        except Exception as error:
            log.debug("What is in use did not tell what it says: %s", error)
            return None

    def _target(self, node, window: Window, path: tuple[str, ...]) -> Optional[Target]:
        role = node.get_role_name()
        box = node.get_component_iface().get_extents(self._a.CoordType.SCREEN)
        if box.width <= 1 or box.height <= 1:
            return None
        states = node.get_state_set()
        secret = role == "password text"
        label = node.get_name() or node.get_description() or ""
        text = ""
        iface = None if secret else node.get_text_iface()
        if iface is not None:
            text = self._a.Text.get_text(iface, 0, min(self._a.Text.get_character_count(iface), MAX_TEXT))
        flags = tuple(name for name, state in (("focused", self._a.StateType.FOCUSED), ("checked", self._a.StateType.CHECKED),
                                               ("selected", self._a.StateType.SELECTED), ("editable", self._a.StateType.EDITABLE)) if states.contains(state))
        if not states.contains(self._a.StateType.SENSITIVE):
            flags += ("disabled",)
        return Target(kind_of(role), (box.x, box.y, box.width, box.height), label=("Password field" if secret else redact(label))[:300], role=role,
                      text=redact(text), app=window.app, window=window.title, path=path, pid=window.pid, states=flags, private=secret, extra=self._more(node))

    #: What apps call their actions, in the words used here.
    VERBS = {"click": "press", "press": "press", "activate": "press", "jump": "open", "open": "open", "toggle": "switch", "select": "choose", "edit": "type"}

    def _more(self, node) -> dict:
        try:
            iface = node.get_action_iface()
            names = [self._a.Action.get_action_name(iface, n).lower() for n in range(min(self._a.Action.get_n_actions(iface), 4))] if iface else []
            keys = (self._a.Action.get_key_binding(iface, 0) or "") if names else ""
            can = tuple(dict.fromkeys(self.VERBS[name] for name in names if name in self.VERBS))
            return {"can": can, "keys": keys.split(";")[-1].replace("<Primary>", "Ctrl+").replace("<Alt>", "Alt+").replace("<Shift>", "Shift+")[:40]}
        except Exception:
            return {}

    def everything(self, window: Window, most: int = 600) -> list[Target]:
        frame = None if window.private else self._frame(window)
        if frame is None:
            return []
        out, waiting, ends = [], [frame], time.monotonic() + 1.5
        while waiting and len(out) < most and time.monotonic() < ends:
            node = waiting.pop(0)
            try:
                for index in range(min(node.get_child_count(), 200)):
                    child = node.get_child_at_index(index)
                    if child is None or not child.get_state_set().contains(self._a.StateType.SHOWING):
                        continue
                    waiting.append(child)
                    target = self._target(child, window, (window.app or window.title,))
                    if target is not None and target.kind in ("control", "link", "field", "image", "line") and (target.label or target.kind not in ("image", "line")):
                        out.append(target)
            except Exception:           # it went away while being read
                continue
        return out

    def _words(self, node, x: int, y: int, owner: Target, path: tuple[str, ...], text=None) -> list[Target]:
        """The word under the point and the line it is on, from the app's own text."""
        text = text or node.get_text_iface()
        if text is None:
            return []
        api, screen = self._a.Text, self._a.CoordType.SCREEN
        out = []
        try:
            offset = api.get_offset_at_point(text, x, y, screen)
            if offset < 0:
                return []
            # Along a line the line stays, and the paragraph around it: asked once, they were eight of the ten
            # questions of every look. Only the word, and where it stands, are new.
            held, now = self._line, time.monotonic()
            if held and held[0] is text and now - held[1] < TRAIL_S and held[2] <= offset < held[2] + len(held[3]) and (at := word_at(held[3], offset - held[2])):
                label = redact(held[3][at[0]:at[1]].replace("\ufffc", "").strip())
                label = label.strip(".,;:!?()[]{}\"'") or label
                box = api.get_range_extents(text, held[2] + at[0], held[2] + at[1], screen)
                if label and box.width >= 2 and box.height >= 2 and not (len(label) > 60 and " " in label):
                    word = Target("link" if _URL.match(label) else "word", (box.x, box.y, box.width, box.height), label=label[:300], role="word",
                                  text=held[4], app=owner.app, window=owner.window, path=path, pid=owner.pid, extra={"boxed": True} if held[6] else {})
                    return [word, *held[5]]
            line = api.get_string_at_offset(text, offset, self._a.TextGranularity.LINE)
            sentence = redact(line.content.strip()) if line else ""
            for kind, unit in (("word", self._a.TextGranularity.WORD), ("line", self._a.TextGranularity.LINE)):
                piece = line if kind == "line" else api.get_string_at_offset(text, offset, unit)
                content = piece.content.rstrip() if piece else ""
                if not content.strip():
                    continue
                lead = len(content) - len(content.lstrip())
                start, end = piece.start_offset + lead, piece.start_offset + len(content)
                if kind == "word" and line and (whole := word_at(line.content, offset - line.start_offset)):
                    # GTK's words run on to the next one: "budget: $" and then "1".
                    start, end = (line.start_offset + place for place in whole)
                    content = line.content[whole[0]:whole[1]]
                if kind == "word" and not start <= offset <= end:
                    continue
                box = api.get_range_extents(text, start, end, screen)
                if box.width < 2 or box.height < 2:
                    continue
                label = redact(content.replace("\ufffc", "").strip())
                if not label:
                    out += in_text((box.x, box.y, box.width, box.height), owner, path) if kind == "word" else []
                    continue
                if kind == "word":
                    label = label.strip(".,;:!?()[]{}\"'") or label
                    if len(label) > 60 and " " in label:
                        continue
                out.append(Target("link" if _URL.match(label) else kind, (box.x, box.y, box.width, box.height), label=label[:300], role=kind,
                                  text=sentence, app=owner.app, window=owner.window, path=path, pid=owner.pid))
            whole = api.get_string_at_offset(text, offset, self._a.TextGranularity.PARAGRAPH) if out else None
            raw, begins = (whole.content, whole.start_offset) if whole and whole.content else ("", 0)
            if out and not raw:         # GTK knows lines as they are wrapped, and no paragraphs: from one line break to the next
                first = max(0, offset - MAX_TEXT // 2)
                near = api.get_text(text, first, min(api.get_character_count(text), offset + MAX_TEXT // 2))
                start, end = near.rfind("\n", 0, offset - first) + 1, near.find("\n", offset - first)
                raw, begins = near[start:end if end >= 0 else len(near)], first + start
            content = redact(raw.strip())[:MAX_TEXT]
            if more_than_a_line(content, sentence):
                lead = len(raw) - len(raw.lstrip())
                box = api.get_range_extents(text, begins + lead, begins + lead + min(len(raw.strip()), MAX_TEXT), screen)
                if box.width > 2 and box.height > 2 and box.x - 2 <= x <= box.x + box.width + 2 and box.y - 2 <= y <= box.y + box.height + 2:
                    out = [replace(t, extra={**t.extra, "boxed": True}) for t in out]
                    out.append(Target("text", (box.x, box.y, box.width, box.height), label=content[:120], role="paragraph", text=content, app=owner.app,
                                      window=owner.window, path=path, pid=owner.pid))
            # Kept for the next look along this line, where the app gave a word of its own here and nothing private is near.
            if line and len(out) >= 2 and out[0].kind in ("word", "link") and out[1].kind == "line" and out[0].label in line.content and distance(out[1].rect, x, y) == 0:
                self._line = (text, now, line.start_offset, line.content, sentence, out[1:], bool(out[0].extra.get("boxed")))
        except Exception as error:
            log.debug("No words at the point: %s", error)
        return out


class _Desktop:
    """The windows on a Windows desktop, as the system itself lists them: topmost first, at once,
    and without a word from the apps they belong to."""

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes
        self._c, self._w = ctypes, wintypes
        user, dwm = ctypes.WinDLL("user32"), ctypes.WinDLL("dwmapi")
        self._visit = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        for name, takes, gives in (("EnumWindows", (self._visit, wintypes.LPARAM), wintypes.BOOL), ("IsWindowVisible", (wintypes.HWND,), wintypes.BOOL),
                                   ("IsIconic", (wintypes.HWND,), wintypes.BOOL), ("IsHungAppWindow", (wintypes.HWND,), wintypes.BOOL),
                                   ("GetWindowLongW", (wintypes.HWND, ctypes.c_int), wintypes.LONG), ("GetDesktopWindow", (), wintypes.HWND),
                                   ("GetForegroundWindow", (), wintypes.HWND), ("GetWindowRect", (wintypes.HWND, ctypes.POINTER(wintypes.RECT)), wintypes.BOOL),
                                   ("GetWindowTextW", (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int), ctypes.c_int),
                                   ("GetClassNameW", (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int), ctypes.c_int),
                                   ("GetAncestor", (wintypes.HWND, wintypes.UINT), wintypes.HWND),
                                   ("GetWindowThreadProcessId", (wintypes.HWND, ctypes.POINTER(wintypes.DWORD)), wintypes.DWORD)):
            call = getattr(user, name)
            call.argtypes, call.restype = takes, gives
        dwm.DwmGetWindowAttribute.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
        user.WindowFromPoint.argtypes, user.WindowFromPoint.restype = (wintypes.POINT,), wintypes.HWND
        self._layer = getattr(user, "GetWindowBand", None)      # not in the books, but there since Windows 8
        if self._layer:
            self._layer.argtypes, self._layer.restype = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD)), wintypes.BOOL
        self.user, self._dwm = user, dwm
        self.root = int(user.GetDesktopWindow() or 0)

    def handles(self) -> list[int]:
        found: list[int] = []

        def visit(handle, _):
            found.append(int(handle))
            return True
        self.user.EnumWindows(self._visit(visit), 0)
        return found

    def at(self, x: int, y: int) -> int:
        """The window that would get a click there. The list of windows leaves out those above all apps."""
        return self.top(int(self.user.WindowFromPoint(self._w.POINT(int(x), int(y))) or 0))

    def above(self, handle: int) -> bool:
        """Whether it lies in a layer above all apps, as the Start menu and the search do. Nothing an app
        draws can be on top of it."""
        layer = self._w.DWORD()
        return bool(self._layer and self._layer(handle, self._c.byref(layer)) and layer.value > 1)

    def shown(self, handle: int) -> bool:
        """Whether a person can see it and click on it: not another overlay that lets clicks through."""
        if not self.user.IsWindowVisible(handle) or self.user.IsIconic(handle) or self.user.GetWindowLongW(handle, -20) & 0x20:
            return False
        hidden = self._w.DWORD()        # a store app put to sleep, or a window on another desktop
        return self._dwm.DwmGetWindowAttribute(handle, 14, self._c.byref(hidden), 4) != 0 or not hidden.value

    def real(self, handle: int) -> int:
        """While a program does not answer, Windows shows a stand-in for its window, "(Not Responding)", which belongs to
        the system. The window it stands for; any other is itself."""
        if self.kind(handle) != "Ghost":
            return handle
        try:
            asked = self.user.HungWindowFromGhostWindow     # not in the books either
            asked.argtypes, asked.restype = (self._w.HWND,), self._w.HWND
            return int(asked(handle) or handle)
        except AttributeError:
            return handle

    def pid(self, handle: int) -> int:
        pid = self._w.DWORD()
        self.user.GetWindowThreadProcessId(self.real(handle), self._c.byref(pid))
        return pid.value

    def rect(self, handle: int) -> Rect:
        box = self._w.RECT()
        # Without the wide invisible border Windows 10 and 11 put around a window.
        if self._dwm.DwmGetWindowAttribute(handle, 9, self._c.byref(box), self._c.sizeof(box)) != 0:
            self.user.GetWindowRect(handle, self._c.byref(box))
        return box.left, box.top, box.right - box.left, box.bottom - box.top

    def title(self, handle: int) -> str:
        text = self._c.create_unicode_buffer(512)
        self.user.GetWindowTextW(self.real(handle), text, 512)
        return text.value

    def kind(self, handle: int) -> str:
        text = self._c.create_unicode_buffer(256)
        self.user.GetClassNameW(handle, text, 256)
        return text.value

    def top(self, handle: int) -> int:
        return int(self.user.GetAncestor(handle, 2) or handle)


def start_com() -> None:
    """COM for this thread, for many threads if it may choose. Importing ``comtypes`` starts it by itself
    in the other way, and Windows refuses to change it afterwards: asked for so, it always failed."""
    if "comtypes" not in sys.modules:
        sys.coinit_flags = 0            # what comtypes looks at while it is imported
    import comtypes
    try:
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    except OSError as error:            # started already, the other way: that serves as well
        if error.winerror != -2147417850:
            raise


class UiaElements:
    """Windows, through UI Automation."""

    name = "uia"
    #: UI Automation's control type numbers, by the word used for them here.
    ROLES = {50000: "button", 50001: "calendar", 50002: "check box", 50003: "combo box", 50004: "edit", 50005: "hyperlink", 50006: "image",
             50007: "list item", 50008: "list", 50009: "menu", 50010: "menu bar", 50011: "menu item", 50012: "progress bar", 50013: "radio button",
             50014: "scroll bar", 50015: "slider", 50016: "spin button", 50017: "status bar", 50018: "tab", 50019: "tab item", 50020: "static",
             50021: "tool bar", 50022: "tool tip", 50023: "tree", 50024: "tree item", 50025: "custom", 50026: "group", 50027: "thumb",
             50028: "data grid", 50029: "data item", 50030: "document", 50031: "split button", 50032: "window", 50033: "pane", 50034: "header",
             50035: "header item", 50036: "table", 50037: "title bar", 50038: "separator", 50040: "app bar"}
    HOLDERS = {"window", "pane", "group", "custom", "list", "tree", "tab", "tool bar", "menu bar", "menu", "document", "table", "data grid", "title bar", "app bar"}
    #: Everything asked of an element, in one question. Each question to another app costs a round trip.
    ASKED = {"box": 30001, "pid": 30002, "type": 30003, "name": 30005, "keys": 30006, "letter": 30007, "focused": 30008, "takes_keys": 30009, "enabled": 30010,
             "id": 30011, "class": 30012, "help": 30013, "secret": 30019, "handle": 30020, "away": 30022,
             "opens": 30028, "press": 30031, "ranged": 30033, "scrolls": 30034, "chosen_from": 30036, "texts": 30040, "toggles": 30041, "valued": 30043,
             "value": 30045, "fixed": 30046, "amount": 30047, "open": 30070, "chosen": 30079, "on": 30086}
    TEXT_PATTERN = 10014
    UNIT_WORD, UNIT_LINE, UNIT_PARAGRAPH = 2, 3, 4
    CHILDREN, DESCENDANTS = 2, 4
    PATIENCE_MS = 700                   # for an app that does not answer

    def __init__(self, privacy: Optional[Privacy] = None, own_pids: Optional[set[int]] = None) -> None:
        start_com()
        import comtypes.client
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as uia
        self._uia = uia
        self._auto = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=uia.IUIAutomation)
        try:
            newer = comtypes.client.CreateObject("{e22ad333-b25f-460c-83d0-0581107395c9}", interface=uia.IUIAutomation2)
            newer.ConnectionTimeout = newer.TransactionTimeout = self.PATIENCE_MS
            self._auto = newer
        except Exception as error:      # before Windows 8
            log.debug("UI Automation waits as long as it likes: %s", error)
        self._trail: Optional[tuple] = None     # the things around the one looked at last, and when
        self._ask = self._auto.CreateCacheRequest()
        for number in self.ASKED.values():
            self._ask.AddProperty(number)
        self._walker, self._control = self._auto.ControlViewWalker, self._auto.ControlViewCondition
        self._screen = _Desktop()
        self.privacy = privacy or Privacy()
        self.own = own_pids or {os.getpid()}
        self._names: dict[int, str] = {}
        self._paged: tuple = (None, 0.0, "")        # the text of the page the pointer is on
        self._boxed: dict = {}        # the dialogs and cards read as a whole of late, and when
        kinds = [self._auto.CreatePropertyCondition(self.ASKED["type"], number) for number in (50020, 50005)]     # texts and links
        self._saying = self._auto.CreateAndCondition(self._control, self._auto.CreateOrCondition(*kinds))

    # -- windows
    def _app(self, pid: int) -> str:
        if pid not in self._names:
            import ctypes
            from ctypes import wintypes
            kernel = ctypes.WinDLL("kernel32")
            kernel.OpenProcess.argtypes, kernel.OpenProcess.restype = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD), wintypes.HANDLE
            kernel.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
            kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
            handle = kernel.OpenProcess(0x1000, False, pid)  # only enough to ask its name
            buffer, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            ok = handle and kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size))
            if handle:
                kernel.CloseHandle(handle)
            self._names[pid] = os.path.splitext(os.path.basename(buffer.value))[0] if ok else ""
        return self._names[pid]

    #: Windows of the desktop itself have no title worth saying.
    SHELL = {"Shell_TrayWnd": "Taskbar", "Shell_SecondaryTrayWnd": "Taskbar", "Progman": "Desktop", "WorkerW": "Desktop"}

    def _each(self) -> Iterator[Window]:
        for handle in self._screen.handles():
            if not self._screen.shown(handle):
                continue
            pid = self._screen.pid(handle)
            rect = self._screen.rect(handle)
            if pid in self.own or rect[2] <= 1 or rect[3] <= 1:
                continue
            title = self.SHELL.get(self._screen.kind(handle)) or self._screen.title(handle)
            app = self._app(pid)
            yield Window(app, title[:300], pid, rect, handle, self.privacy.private(app, title))

    def windows(self) -> list[Window]:
        """Every visible app window, topmost first."""
        front = self._above(self._screen.top(int(self._screen.user.GetForegroundWindow() or 0)))
        return [*([front] if front else []), *self._each()]

    def _above(self, handle: int) -> Optional[Window]:
        """This window, if it is one of those above all apps."""
        pid = self._screen.pid(handle) if handle else 0
        if not handle or not self._screen.above(handle) or pid in self.own:
            return None
        app, title = self._app(pid), self._screen.title(handle)
        return Window(app, title[:300] or "Start", pid, self._screen.rect(handle), handle, self.privacy.private(app, title), over=True)

    def window_at(self, x: int, y: int) -> Optional[Window]:
        above = self._above(self._screen.at(x, y))
        return above or next((w for w in self._each() if w.rect[0] <= x < w.rect[0] + w.rect[2] and w.rect[1] <= y < w.rect[1] + w.rect[3]), None)

    # -- elements
    def _read(self, node) -> dict:
        """What was asked of it. What an app does not know is None."""
        out = {}
        for name, number in self.ASKED.items():
            try:
                out[name] = node.GetCachedPropertyValue(number)
            except Exception:
                out[name] = None
        return out

    def _chain(self, x: int, y: int, window: Window) -> list[tuple]:
        """The element at the point and everything around it, window first, each with what it says of itself."""
        from ctypes import wintypes
        # A pointer that moves stays near the same things for many looks. Each thing around the one at the point is a
        # question to the app, and they were most of a look's time. So the one at the point is asked for every time (a
        # bold word lies inside its paragraph, and only the app knows), and what is around it only up to what was found
        # a moment ago.
        key, now, trail = (window.handle, window.rect), time.monotonic(), self._trail
        known = trail[2] if trail and trail[0] == key and now - trail[1] < TRAIL_S else []
        try:
            node = self._auto.ElementFromPointBuildCache(wintypes.POINT(int(x), int(y)), self._ask)
        except Exception as error:
            log.debug("UI Automation did not answer: %s", error)
            node = None
        chain: list[tuple] = []
        above: list[tuple] = []
        while node and len(chain) < MAX_DEPTH:
            facts = self._read(node)
            if facts["handle"] == self._screen.root:
                break
            chain.append((node, facts))
            if facts["handle"] and int(facts["handle"]) == window.handle:
                break
            place = next((n for n, (_, was) in enumerate(known) if _same_thing(was, facts)), None)
            if place is not None:
                above = known[:place]       # what holds it has been asked a moment ago
                break
            node = self._walker.GetParentElementBuildCache(node, self._ask)
        chain.reverse()
        chain = [*above, *chain]
        # A window drawn over this one can answer in its place, Aurelia's own included: then this one is asked itself.
        if not chain or int(chain[0][1]["handle"] or 0) != window.handle:
            node = self._auto.ElementFromHandleBuildCache(window.handle, self._ask)
            chain = [(node, self._read(node))] if node else []
        while chain and len(chain) < MAX_DEPTH and self.ROLES.get(chain[-1][1]["type"], "custom") in self.HOLDERS:
            inner = self._inside(chain[-1][0], x, y)        # some answer with what holds the thing, not with the thing
            if inner is None:
                break
            chain.append(inner)
        if chain and int(chain[0][1]["handle"] or 0) == window.handle:
            self._trail = (key, trail[1] if known else now, list(chain))
        return chain

    def forget(self) -> None:
        """What is on the screen has changed: everything is asked anew."""
        self._trail = None

    def _inside(self, node, x: int, y: int) -> Optional[tuple]:
        """The smallest child under the point."""
        try:
            children = node.FindAllBuildCache(self.CHILDREN, self._control, self._ask)
            count = min(children.Length, 400)
        except Exception:
            return None
        best, best_area = None, None
        for index in range(count):
            child = children.GetElement(index)
            box = child.CachedBoundingRectangle
            if box.left <= x < box.right and box.top <= y < box.bottom and not child.CachedIsOffscreen:
                area = (box.right - box.left) * (box.bottom - box.top)
                if best is None or area < best_area:
                    best, best_area = child, area
        return (best, self._read(best)) if best is not None else None

    def at(self, x: int, y: int, window: Optional[Window] = None) -> list[Target]:
        window = window or self.window_at(x, y)
        if window is None:
            return []
        shell = Target("window", window.rect, label=window.title, role="window", app=window.app, window=window.title, pid=window.pid, private=window.private)
        if window.private:
            return [replace(shell, label="Private window", window="", app="")]
        if self._screen.user.IsHungAppWindow(window.handle):
            return [shell]
        try:
            chain = self._chain(x, y, window)
        except Exception as error:
            log.debug("UI Automation did not answer: %s", error)
            return [shell]
        out, path, texts, page_node = [shell], [window.app or window.title], None, None
        holders = [(chain[0][0], shell)] if chain else []
        for node, facts in chain[1:]:
            target = self._target(facts, window, tuple(path))
            if target is None:
                continue
            out.append(target)
            if target.kind in ("panel", "window") and not target.private:
                holders.append((node, target))
            if facts["type"] == 50030 and facts["texts"] and page_node is None and not target.private:
                page_node = (node, target)
            if target.label:
                path.append(target.label[:60])
            texts = None if target.private else (node, target, tuple(path)) if facts["texts"] else texts
        if texts:                       # the innermost that has text, and only that one: each costs several questions
            try:
                node, owner, _ = texts
                if page_node:           # on a web page each bold word and link is a text of its own: the page has them all
                    node, owner = page_node
                whole = self._all_of(node, owner) if page_node or owner.kind in ("field", "text", "panel") else ""
                out += [replace(t, text=line_with(t.label, whole) or t.text) if t.kind in ("word", "link") and len(t.text) <= len(t.label) + 2 else t for t in self._words(*texts, x, y)]
                if whole and not owner.text and owner in out:
                    out[out.index(owner)] = replace(owner, text=whole)
            except Exception as error:  # it went away while being read
                log.debug("No words at the point: %s", error)
        out = with_box(out, holders, self._said_in)
        page = next((str(facts["value"]) for _, facts in reversed(chain) if facts["type"] == 50030 and str(facts["value"] or "").startswith("http")), "")
        more = {**({"over": window.rect} if window.over else {}), **({"address": page[:600]} if page else {})}
        return [replace(t, extra={**t.extra, **more}) for t in out] if more else out

    def _target(self, facts: dict, window: Window, path: tuple[str, ...]) -> Optional[Target]:
        role, box = self.ROLES.get(facts["type"], "custom"), facts["box"]
        if not box or len(box) < 4 or not (box[2] > 1 and box[3] > 1) or facts["away"]:
            return None
        secret = bool(facts["secret"])
        label = "Password field" if secret else redact(facts["name"] or facts["help"] or "")
        if role == "image" and label.startswith("To get missing image descriptions"):
            label = ""                  # what Chrome says of a picture without a name
        value = "" if secret or not facts["valued"] else str(facts["value"] or "")[:MAX_TEXT]
        if facts["ranged"] and not value and facts["amount"] is not None:
            value = f"{facts['amount']:g}"
        states = [name for name, on in (("focused", facts["focused"]), ("disabled", facts["enabled"] is False), ("selected", facts["chosen_from"] and facts["chosen"]),
                                        ("editable", facts["valued"] and facts["fixed"] is False and role in ("edit", "combo box", "document", "spin button"))) if on]
        if facts["toggles"]:
            states.append({0: "off", 1: "on"}.get(facts["on"], "partly on"))
        if facts["opens"] and facts["open"] in (0, 1):
            states.append("open" if facts["open"] == 1 else "closed")
        can = [word for word, on in (("press", facts["press"]), ("switch", facts["toggles"]), ("choose", facts["chosen_from"]), ("open", facts["opens"]),
                                     ("type", "editable" in states), ("set", facts["ranged"] and role in ("slider", "spin button")), ("scroll", facts["scrolls"])) if on]
        more = {"can": tuple(can), "keys": str(facts["keys"] or facts["letter"] or "")[:40], "help": redact(str(facts["help"] or ""))[:200]}
        kind = kind_of(role)
        if kind == "panel" and facts["press"] and facts["name"]:
            kind = "control"            # many an app draws its own buttons and calls them groups
        return Target(kind, tuple(float(v) for v in box[:4]), label=label[:300], role=role, text=redact(value), app=window.app, window=window.title, path=path,
                      pid=window.pid, states=tuple(states), private=secret, extra=more)

    def focused(self) -> Optional[Target]:
        try:
            front = self._screen.top(int(self._screen.user.GetForegroundWindow() or 0))
            pid = self._screen.pid(front)
            title, app = self._screen.title(front), self._app(pid)
            if not front or pid in self.own or self.privacy.private(app, title):
                return None
            facts = self._read(self._auto.GetFocusedElementBuildCache(self._ask))
            if facts["pid"] in self.own or int(facts["handle"] or 0) == front:
                return None
            return self._target(facts, Window(app, title[:300], pid, self._screen.rect(front), front), (app or title,))
        except Exception as error:
            log.debug("The keyboard's place is not known: %s", error)
            return None

    def in_use(self) -> Optional[tuple[str, str, str]]:
        try:
            front = self._screen.top(int(self._screen.user.GetForegroundWindow() or 0))
            pid = self._screen.pid(front)
            title, app = self._screen.title(front), self._app(pid)
            if not front or pid in self.own or self.privacy.private(app, title) or self._screen.user.IsHungAppWindow(front):
                return None
            node = self._auto.GetFocusedElementBuildCache(self._ask)
            facts = self._read(node)
            pattern = None if facts["secret"] or facts["pid"] in self.own else node.GetCurrentPattern(self.TEXT_PATTERN)
            if not pattern:
                return None
            # Only what stands on the screen: the whole of a console is thousands of lines, and what it wrote last is at the end.
            seen = pattern.QueryInterface(self._uia.IUIAutomationTextPattern).GetVisibleRanges()
            lines = [seen.GetElement(n).GetText(MAX_TEXT) or "" for n in range(min(seen.Length, 200))] if seen else []
            text = "\n".join(line.rstrip("\r\n") for line in lines).replace("\r", "\n").replace("\ufffc", " ")
            return app, title[:300], redact(text[-2 * MAX_TEXT:])
        except Exception as error:
            log.debug("What is in use did not tell what it says: %s", error)
            return None

    def everything(self, window: Window, most: int = 600) -> list[Target]:
        """All that can be seen in a window and has a name or can be used."""
        if window.private or self._screen.user.IsHungAppWindow(window.handle):
            return []
        seen = self._auto.CreateAndCondition(self._control, self._auto.CreatePropertyCondition(self.ASKED["away"], False))
        try:
            found = self._auto.ElementFromHandle(window.handle).FindAllBuildCache(self.DESCENDANTS, seen, self._ask)
        except Exception as error:
            log.debug("This window did not tell what is in it: %s", error)
            return []
        out = []
        for index in range(min(found.Length, 4000)):
            target = self._target(self._read(found.GetElement(index)), window, (window.app or window.title,))
            if target is not None and target.kind in ("control", "link", "field", "image", "line") and (target.label or target.kind != "image"):
                out.append(target)
                if len(out) >= most:
                    break
        return out

    def _said_in(self, node, target: Target) -> str:
        """All that a dialog or a card says, line by line: one question to the app, and its answers are kept a moment."""
        now, key = time.monotonic(), (target.pid, target.window, target.rect)
        if (held := self._boxed.get(key)) and now - held[0] < 4:
            return held[1]
        lines = []
        try:
            found = node.FindAllBuildCache(self.DESCENDANTS, self._saying, self._ask)
            for index in range(min(found.Length, 80)):
                facts = self._read(found.GetElement(index))
                if not facts["away"] and not facts["secret"] and facts["name"]:
                    lines.append(" ".join(str(facts["name"]).split()))
        except Exception as error:
            log.debug("This box did not tell what it says: %s", error)
        return kept_box(self._boxed, key, redact("\n".join(dict.fromkeys(lines)))[:MAX_TEXT])

    def _all_of(self, node, owner: Target) -> str:
        """The page as text, as far as she reads one. Asked for once in a while: it is the same at the next word."""
        now, key = time.monotonic(), (owner.pid, owner.window, owner.rect)
        if self._paged[0] != key or now - self._paged[1] > 4:
            pattern = node.GetCurrentPattern(self.TEXT_PATTERN)
            text = pattern.QueryInterface(self._uia.IUIAutomationTextPattern).DocumentRange.GetText(MAX_TEXT) if pattern else ""
            self._paged = (key, now, redact((text or "").replace("\r", "\n").replace("\ufffc", " ").strip()))
        return self._paged[2]

    def _words(self, node, owner: Target, path: tuple[str, ...], x: int, y: int) -> list[Target]:
        from ctypes import wintypes
        pattern = node.GetCurrentPattern(self.TEXT_PATTERN)
        if not pattern:
            return []
        spot = pattern.QueryInterface(self._uia.IUIAutomationTextPattern).RangeFromPoint(wintypes.POINT(int(x), int(y)))
        out, sentence = [], ""
        for kind, unit in (("line", self.UNIT_LINE), ("word", self.UNIT_WORD)):
            piece = spot.Clone()
            piece.ExpandToEnclosingUnit(unit)
            label = redact((piece.GetText(300) or "").strip())
            boxes = list(piece.GetBoundingRectangles() or [])  # left, top, width, height for each stretch it covers
            if not label or len(boxes) < 4:
                continue
            rect = piece_at(boxes, x, y, whole_row=kind == "line")
            if rect is None:
                continue  # the nearest text to the point, not text at it
            if "\ufffc" in label:
                if not (label := label.replace("\ufffc", "").strip()):
                    out += in_text(rect, owner, path) if kind == "word" else []
                    continue
            sentence = sentence or label
            if kind == "word":
                label = label.strip(".,;:!?()[]{}\"'") or label
            out.append(Target("link" if _URL.match(label) else kind, rect, label=label, role=kind, text=sentence, app=owner.app,
                              window=owner.window, path=path, pid=owner.pid))
        if out:
            try:
                piece = spot.Clone()
                piece.ExpandToEnclosingUnit(self.UNIT_PARAGRAPH)
                content = redact((piece.GetText(MAX_TEXT) or "").replace("\r", "\n").replace("\ufffc", " ").strip())
                boxes = list(piece.GetBoundingRectangles() or [])
                if more_than_a_line(content, sentence) and len(boxes) >= 4:
                    parts = [boxes[n:n + 4] for n in range(0, len(boxes) - 3, 4)]
                    left, top = min(p[0] for p in parts), min(p[1] for p in parts)
                    rect = (left, top, max(p[0] + p[2] for p in parts) - left, max(p[1] + p[3] for p in parts) - top)
                    if rect[0] - 2 <= x <= rect[0] + rect[2] + 2 and rect[1] - 2 <= y <= rect[1] + rect[3] + 2 and not_the_page(rect, owner):
                        out = [replace(t, extra={**t.extra, "boxed": True}) for t in out]
                        out.append(Target("text", rect, label=content[:120], role="paragraph", text=content, app=owner.app, window=owner.window, path=path, pid=owner.pid))
            except Exception as error:      # many an app knows words and lines, and no paragraphs
                log.debug("No paragraph at the point: %s", error)
        return out


def piece_at(boxes: list, x: float, y: float, whole_row: bool = False) -> Optional[Rect]:
    """The stretch of a piece of text that holds the point. A line with a bold word in it comes as several stretches
    side by side, now and then: for a line they are one."""
    parts = [tuple(boxes[n:n + 4]) for n in range(0, len(boxes) - 3, 4)]
    here = next((p for p in parts if p[0] - 2 <= x <= p[0] + p[2] + 2 and p[1] - 2 <= y <= p[1] + p[3] + 2), None)
    if here is None or not whole_row:
        return here
    row = [p for p in parts if min(p[1] + p[3], here[1] + here[3]) - max(p[1], here[1]) > 0.5 * min(p[3], here[3])]
    left, top = min(p[0] for p in row), min(p[1] for p in row)
    return (left, top, max(p[0] + p[2] for p in row) - left, max(p[1] + p[3] for p in row) - top)


def kept_box(kept: dict, key: tuple, said: str) -> str:
    """Several things hold the pointer at once, and each is asked on every pass: all of them are kept, for a few seconds."""
    now = time.monotonic()
    for old in [k for k, (at, _) in kept.items() if now - at > 8 or len(kept) > 24]:
        del kept[old]
    kept[key] = (now, said)
    return said


def _holds(rect, x: float, y: float) -> bool:
    """Whether the point is in it, as an app counts: its right and lower edge belong to the next thing."""
    return rect[0] <= x < rect[0] + rect[2] and rect[1] <= y < rect[1] + rect[3]


def _same_thing(was: dict, now: dict) -> bool:
    """Whether two answers of an app are about one thing: the same kind and name in the same place."""
    return bool(now["box"]) and tuple(was["box"] or ()) == tuple(now["box"]) and all(was[k] == now[k] for k in ("type", "name", "handle"))


def with_box(out: list[Target], holders: list[tuple], said_in) -> list[Target]:
    """A dialog or a card says what it says in many small pieces. Where no paragraph was found at the point, the smallest
    of what holds the point is read as a whole, if it is small enough to be a box and no page."""
    if any(t.kind == "text" for t in out):
        return out
    for node, target in reversed(holders):
        if target.area > BOX_AREA:
            break
        if target.text or target not in out:
            continue
        said = said_in(node, target)
        if more_than_a_line(said, ""):
            out[out.index(target)] = replace(target, text=said, extra={**target.extra, "box": True})
            break
    return out


def not_the_page(rect: tuple, owner: Target) -> bool:
    """Whether what an app calls the paragraph at a point is one, and not all of a document. On a web page the text asked
    is often one bold word, and its paragraph is larger than it: only against a document does the size tell."""
    area = rect[2] * rect[3]
    return area < PAGE_AREA and (owner.area < 100_000 or area < 0.8 * owner.area)


def more_than_a_line(whole: str, line: str) -> bool:
    """Whether this is a box of text to read, and not the line once more."""
    return len(whole) > len(line) + 12 and len(whole.split()) >= 7


def line_with(word: str, whole: str) -> str:
    """The one line of a page that has this word in it; nothing when several do, for then it is not known which."""
    lines = {" ".join(line.split()) for line in whole.splitlines() if re.search(rf"(?<!\w){re.escape(word)}(?!\w)", line)} if word else set()
    line = lines.pop() if len(lines) == 1 else ""
    if len(line) <= 300:
        return line
    at = line.find(word)
    return line[max(0, at - 140):at + 140].strip()


def in_text(rect: tuple, owner: Target, path: tuple[str, ...]) -> list[Target]:
    """A text has one sign, which nobody sees, in the place of each picture in it. That is a picture and no word."""
    return [Target("image", rect, role="image", app=owner.app, window=owner.window, path=path, pid=owner.pid)] if min(rect[2:]) >= 36 else []


def open_finder(privacy: Optional[Privacy] = None, own_pids: Optional[set[int]] = None):
    """This desktop's finder, or one that finds nothing when the desktop offers none."""
    try:
        if sys.platform == "win32":
            return UiaElements(privacy, own_pids)
        if sys.platform.startswith("linux") and os.environ.get("DISPLAY"):
            return AtspiElements(privacy, own_pids)
    except Exception as error:
        log.warning("Apps cannot be asked what is on screen (%s). Shapes and words still work.", error)
    return NoElements()
