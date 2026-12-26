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
from dataclasses import dataclass, replace
from typing import Iterator, Optional

from .privacy import Privacy, redact
from .snap import Rect, Target

log = logging.getLogger("aurelia.sense")
MAX_DEPTH = 40
MAX_TEXT = 2000
_URL = re.compile(r"^(https?://|www\.)\S+$", re.IGNORECASE)


@dataclass(frozen=True)
class Window:
    app: str
    title: str
    pid: int
    rect: Rect
    handle: int = 0
    private: bool = False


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
        if self._held and self._held[0] == (window.handle, window.pid):
            try:
                if self._held[1].get_state_set().contains(self._a.StateType.SHOWING):
                    return self._held[1]
            except Exception:
                pass
        frame = self._search(window)
        self._held = ((window.handle, window.pid), frame) if frame is not None else None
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
        for _ in range(MAX_DEPTH):
            child = self._children_at(node, x, y) if node is not None else None
            if child is None or child == node:
                break
            node = child
            try:
                target = self._target(node, window, tuple(path))
            except Exception:
                break
            if target is None:
                continue
            out.append(target)
            if target.label and target.kind != "window":
                path.append(target.label[:60])
            if not target.private:
                out += self._words(node, x, y, target, tuple(path))
        return out

    def focused(self) -> Optional[Target]:
        active = self._property(self._root, "_NET_ACTIVE_WINDOW")
        window = next((w for w in self._each() if w.handle == active[0]), None) if active else None
        if window is None or window.private:
            return None
        try:
            kinds, everything = self._a.CollectionMatchType, self._a.CollectionMatchType.ALL
            rule = self._a.MatchRule.new(self._a.StateSet.new([self._a.StateType.FOCUSED]), kinds.ALL, {}, everything, [], everything, [], everything, False)
            found = self._frame(window).get_collection_iface().get_matches(rule, self._a.CollectionSortOrder.CANONICAL, 1, True)
            return self._target(found[0], window, (window.app or window.title,)) if found else None
        except Exception as error:  # not every app can be searched
            log.debug("The keyboard's place is not known: %s", error)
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
                      text=redact(text), app=window.app, window=window.title, path=path, pid=window.pid, states=flags, private=secret)

    def _words(self, node, x: int, y: int, owner: Target, path: tuple[str, ...]) -> list[Target]:
        """The word under the point and the line it is on, from the app's own text."""
        text = node.get_text_iface()
        if text is None:
            return []
        api, screen = self._a.Text, self._a.CoordType.SCREEN
        out = []
        try:
            offset = api.get_offset_at_point(text, x, y, screen)
            if offset < 0:
                return []
            line = api.get_string_at_offset(text, offset, self._a.TextGranularity.LINE)
            sentence = redact(line.content.strip()) if line else ""
            for kind, unit in (("word", self._a.TextGranularity.WORD), ("line", self._a.TextGranularity.LINE)):
                piece = api.get_string_at_offset(text, offset, unit)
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
                label = redact(content.strip())
                if kind == "word":
                    label = label.strip(".,;:!?()[]{}\"'") or label
                    if len(label) > 60 and " " in label:
                        continue
                out.append(Target("link" if _URL.match(label) else kind, (box.x, box.y, box.width, box.height), label=label[:300], role=kind,
                                  text=sentence, app=owner.app, window=owner.window, path=path, pid=owner.pid))
        except Exception as error:
            log.debug("No words at the point: %s", error)
        return out


class UiaElements:
    """Windows, through UI Automation."""

    name = "uia"
    #: UI Automation's control type numbers, by the word used for them here.
    ROLES = {50000: "button", 50001: "calendar", 50002: "check box", 50003: "combo box", 50004: "edit", 50005: "hyperlink", 50006: "image",
             50007: "list item", 50008: "list", 50009: "menu", 50010: "menu bar", 50011: "menu item", 50012: "progress bar", 50013: "radio button",
             50014: "scroll bar", 50015: "slider", 50016: "spin button", 50017: "status bar", 50018: "tab", 50019: "tab item", 50020: "static",
             50021: "tool bar", 50022: "tool tip", 50023: "tree", 50024: "tree item", 50025: "custom", 50026: "group", 50027: "thumb",
             50028: "data grid", 50029: "data item", 50030: "document", 50031: "split button", 50032: "window", 50033: "pane", 50034: "header",
             50035: "header item", 50036: "table", 50037: "title bar", 50038: "separator"}
    TEXT_PATTERN, VALUE_PATTERN = 10014, 10002
    UNIT_WORD, UNIT_LINE = 2, 3

    def __init__(self, privacy: Optional[Privacy] = None, own_pids: Optional[set[int]] = None) -> None:
        import comtypes
        import comtypes.client
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as uia
        self._uia = uia
        self._auto = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=uia.IUIAutomation)
        self._walker = self._auto.ControlViewWalker
        self.privacy = privacy or Privacy()
        self.own = own_pids or {os.getpid()}
        self._names: dict[int, str] = {}

    def _app(self, pid: int) -> str:
        if pid not in self._names:
            import ctypes
            from ctypes import wintypes
            kernel = ctypes.windll.kernel32
            kernel.OpenProcess.restype = wintypes.HANDLE
            handle = kernel.OpenProcess(0x1000, False, pid)  # only enough to ask its name
            buffer, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            ok = handle and kernel.QueryFullProcessImageNameW(wintypes.HANDLE(handle), 0, buffer, ctypes.byref(size))
            if handle:
                kernel.CloseHandle(wintypes.HANDLE(handle))
            self._names[pid] = os.path.splitext(os.path.basename(buffer.value))[0] if ok else ""
        return self._names[pid]

    @staticmethod
    def _rect(box) -> Rect:
        return box.left, box.top, box.right - box.left, box.bottom - box.top

    def _chain(self, x: int, y: int) -> list:
        """The element at the point and everything around it, window first."""
        from ctypes import wintypes
        return self._around(self._auto.ElementFromPoint(wintypes.POINT(int(x), int(y))))

    def _around(self, node) -> list:
        chain: list = []
        root = self._auto.GetRootElement()
        while node and len(chain) < MAX_DEPTH and not self._auto.CompareElements(node, root):
            chain.append(node)
            node = self._walker.GetParentElement(node)
        return chain[::-1]

    def _window(self, chain: list) -> Optional[Window]:
        if not chain:
            return None
        top = chain[0]
        pid = top.CurrentProcessId
        if pid in self.own:
            return None
        app, title = self._app(pid), top.CurrentName or ""
        return Window(app, title[:300], pid, self._rect(top.CurrentBoundingRectangle), int(top.CurrentNativeWindowHandle or 0), self.privacy.private(app, title))

    def windows(self) -> list[Window]:
        """Every visible app window, topmost first."""
        out, node = [], self._walker.GetFirstChildElement(self._auto.GetRootElement())
        while node and len(out) < 200:
            try:
                window = None if node.CurrentIsOffscreen else self._window([node])
                if window and window.rect[2] > 1 and window.rect[3] > 1:
                    out.append(window)
            except Exception:  # it closed while being read
                pass
            node = self._walker.GetNextSiblingElement(node)
        return out

    def window_at(self, x: int, y: int) -> Optional[Window]:
        try:
            return self._window(self._chain(x, y))
        except Exception as error:
            log.debug("UI Automation did not answer: %s", error)
            return None

    def at(self, x: int, y: int, window: Optional[Window] = None) -> list[Target]:
        try:
            chain = self._chain(x, y)
            window = self._window(chain)
        except Exception as error:
            log.debug("UI Automation did not answer: %s", error)
            return []
        if window is None:
            return []
        shell = Target("window", window.rect, label=window.title, role="window", app=window.app, window=window.title, pid=window.pid, private=window.private)
        if window.private:
            return [replace(shell, label="Private window", window="", app="")]
        out, path = [shell], [window.app or window.title]
        for node in chain[1:]:
            try:
                target = self._target(node, window, tuple(path))
                if target is None:
                    continue
                out.append(target)
                if target.label:
                    path.append(target.label[:60])
                if not target.private:
                    out += self._words(node, x, y, target, tuple(path))
            except Exception as error:  # it went away while being read
                log.debug("An element could not be read: %s", error)
        return out

    def _target(self, node, window: Window, path: tuple[str, ...]) -> Optional[Target]:
        role = self.ROLES.get(node.CurrentControlType, "custom")
        secret = bool(node.CurrentIsPassword)
        rect = self._rect(node.CurrentBoundingRectangle)
        if rect[2] <= 1 or rect[3] <= 1 or node.CurrentIsOffscreen:
            return None
        label = "Password field" if secret else redact(node.CurrentName or node.CurrentHelpText or "")
        text = "" if secret else redact(self._value(node))
        states = tuple(name for name, on in (("focused", node.CurrentHasKeyboardFocus), ("disabled", not node.CurrentIsEnabled)) if on)
        return Target(kind_of(role), rect, label=label[:300], role=role, text=text, app=window.app, window=window.title, path=path,
                      pid=window.pid, states=states, private=secret)

    def focused(self) -> Optional[Target]:
        try:
            chain = self._around(self._auto.GetFocusedElement())
            window = self._window(chain)
            if window is None or window.private or len(chain) < 2:
                return None
            return self._target(chain[-1], window, (window.app or window.title,))
        except Exception as error:
            log.debug("The keyboard's place is not known: %s", error)
            return None

    def _value(self, node) -> str:
        pattern = node.GetCurrentPattern(self.VALUE_PATTERN)
        if not pattern:
            return ""
        return (pattern.QueryInterface(self._uia.IUIAutomationValuePattern).CurrentValue or "")[:MAX_TEXT]

    def _words(self, node, x: int, y: int, owner: Target, path: tuple[str, ...]) -> list[Target]:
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
            boxes = list(piece.GetBoundingRectangles() or [])  # left, top, width, height for each line it covers
            if not label or len(boxes) < 4:
                continue
            rect = tuple(boxes[:4])
            if not (rect[0] - 2 <= x <= rect[0] + rect[2] + 2 and rect[1] - 2 <= y <= rect[1] + rect[3] + 2):
                continue  # the nearest text to the point, not text at it
            sentence = sentence or label
            if kind == "word":
                label = label.strip(".,;:!?()[]{}\"'") or label
            out.append(Target("link" if _URL.match(label) else kind, rect, label=label, role=kind, text=sentence, app=owner.app,
                              window=owner.window, path=path, pid=owner.pid))
        return out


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
