"""Everything a person does with the mouse and the keyboard, done because they said so: pages, tabs, windows, folders and
programs, a click on a thing by its name, words found and changed, dictation, and several orders in one breath.

What the words mean is in ``mind.spoken``. Each step here goes through the same operator as all she does, so it is judged,
written down and stopped like the rest, and the next one waits until the last is through.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections import deque
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject, QStandardPaths, QTimer

from ..control.operator import Outcome
from ..mind import spoken
from ..mind.commands import Command
from ..mind.lookup import brief
from ..spatial.storyteller import Story

if TYPE_CHECKING:
    from .assistant import Assistant

log = logging.getLogger("aurelia.hud")
ORDERS = ("keys", "sound", "open_it", "visit", "folder", "start", "find_text", "by_words", "quit", "click_on", "dictate", "windows", "hear")
OPENS = ("visit", "start", "folder", "open_app", "open_it", "switch", "headline", "news")     # what the next step has to wait for
_PLACES = {"download": "DownloadLocation", "document": "DocumentsLocation", "desktop": "DesktopLocation", "picture": "PicturesLocation", "music": "MusicLocation", "video": "MoviesLocation", "home": "HomeLocation"}


def no_document(view: Any) -> Any:
    """With the bare desktop in front there is nothing to change: keys sent there would go nowhere, or somewhere unmeant."""
    if view is not None and (view.window or "").strip().lower() in ("", "program manager", "desktop") and re.sub(r"\.exe$", "", (view.app or "").lower()) in ("explorer", "", "desktop"):
        return Outcome(False, "No document is in front. Open it, or click into it, and say it again.", result="refused")
    return None


class Steps(QObject):
    def __init__(self, host: "Assistant") -> None:
        super().__init__(host)
        self.host = host
        self.dictating = False
        self._begins = True                         # the next words begin a sentence
        self._left: deque[Command] = deque()
        self._waits_until = 0.0
        self._typed = False
        self._clock = QTimer(self, interval=120)
        self._clock.timeout.connect(self._go_on)

    # -- several in one breath
    def take(self, orders: list[Command], typed: bool) -> None:
        self._left, self._typed = deque(orders), typed
        self.host.stumbled = False
        self._waits_until = 0.0
        self._clock.start()
        self._go_on()

    def stop(self) -> None:
        self._left.clear()
        self._clock.stop()

    def _go_on(self) -> None:
        if self.busy() or time.monotonic() < self._waits_until:
            return
        if self.host.stumbled and self._left:       # the last one did not go: what builds on it would land somewhere else
            left = len(self._left)
            self.stop()
            self.host.say(f"I stopped there, with {left} step{'s' if left != 1 else ''} left.")
            return
        if not self._left:
            self._clock.stop()
            return
        order = self._left.popleft()
        self._waits_until = time.monotonic() + (0.9 if order.name in OPENS else 0.25)
        if order.name == "hear":
            self.host.hear(order.text, typed=self._typed)
        elif not self.host._obey(order, self._typed):
            self.host.stumbled = True

    def busy(self) -> bool:
        return any(t.name in ("aurelia-hand", "aurelia-open", "aurelia-scan") and t.is_alive() for t in threading.enumerate())

    # -- one order
    def obey(self, order: Command) -> bool:
        name, text, host = order.name, order.text, self.host
        if name == "keys":
            keys, _, said = text.partition(" ")
            return host.by_hand("keys", said, lambda hand: self._press(hand, keys, said))
        if name == "sound":
            return host.by_hand("sound", text, lambda hand: self._sound(hand, *text.partition(" ")[::2]))
        if name == "visit":
            host.say(f"Opening {re.sub(r'^https?://(?:www.)?', '', text).split('/')[0]}." if "search" not in text else "Searching.")
            return host.by_hand("visit", text, lambda hand: self._opened(hand, text))
        if name == "folder":
            path = QStandardPaths.writableLocation(getattr(QStandardPaths.StandardLocation, _PLACES[text]))
            return host.by_hand("folder", f"your {text}s" if text in ("download", "document", "picture", "video") else f"your {text}", lambda hand: self._opened(hand, path))
        if name == "start":
            program, _, called = text.partition(" ")
            return host.by_hand("start", called or program, lambda hand: self._started(hand, program, called))
        if name == "open_it":
            return self._open_it()
        if name == "find_text":
            return host.by_hand("find_text", text, lambda hand: self._find(hand, text, leave_open=True))
        if name == "by_words":
            return host.by_hand("by_words", text, lambda hand: self._by_words(hand, *text.split("\t")))
        if name == "quit":
            return self._quit(text)
        if name == "click_on":
            how, what, kind = text.split("\t")
            host.scan(f"{what} {kind}".strip(), then=how or "left")
            return True
        if name == "dictate":
            self.dictate(text == "on")
            return True
        if name == "windows":
            return self._windows()
        return False

    # -- by hand
    @staticmethod
    def _seen(hand) -> Any:
        seen = hand.see("screen", picture=False)
        return seen

    def _press(self, hand, keys: str, said: str) -> Any:
        done = None
        for part in keys.split("|"):
            seen = self._seen(hand)
            if not seen.ok or seen.view is None:
                return seen
            done = hand.press(seen.view.id, part.split("+"), intent=f"{said}, as the person said")
            if not done.ok:
                return done
        if keys in ("win+left", "win+right"):
            from ..control import desktop
            time.sleep(0.4)
            log.info("Half of the screen: %s", desktop.settle_half(keys[4:]))
        return done

    @staticmethod
    def _sound(hand, way: str, much: str) -> Any:
        from ..control import desktop
        if hand.autonomy == "observer":
            return Outcome(False, "Not done: I am set to only look.", result="refused")
        return Outcome(True, desktop.volume(way, 8 if much else 3))

    def _opened(self, hand, what: str) -> Any:
        """Opened, and there: the next step is for the new window."""
        before = self._windows_now(hand)
        done = hand.open(what)
        until = time.monotonic() + 7
        while done.ok and time.monotonic() < until and self._windows_now(hand) == before:
            time.sleep(0.25)
        time.sleep(0.5)
        return done

    @staticmethod
    def _windows_now(hand) -> list[str]:
        try:
            return [w["title"] for w in hand.windows()]
        except Exception:       # no hands, or stopped: the opening itself will say so
            return []

    def _started(self, hand, program: str, called: str) -> Any:
        try:
            done = self._opened(hand, program)
        except (OSError, ValueError):
            done = None
        if done is None or not done.ok:             # not under its short name: the way Windows lists it
            done = self._opened(hand, called or program)
        return done

    def _find(self, hand, text: str, leave_open: bool = False) -> Any:
        for step in (lambda v: hand.press(v, ["ctrl", "f"], intent="the search of this page, as the person said"), lambda v: hand.type_text(v, text, intent="typed into the search of this page, as the person said"),
                     lambda v: hand.press(v, ["enter"], intent="the search started, as the person said"), *(() if leave_open else (lambda v: hand.press(v, ["escape"], intent="the search closed"),))):
            seen = self._seen(hand)
            if not seen.ok or seen.view is None:
                return seen
            done = step(seen.view.id)
            if not done.ok:
                return done
            time.sleep(0.12)
        return done

    def _by_words(self, hand, how: str, what: str, new: str = "") -> Any:
        """The words are found with the program's own search, which leaves them selected. Then they are changed."""
        if how != "select" and (nothing := no_document(self._seen(hand).view)) is not None:
            return nothing
        done = self._find(hand, what)
        if not done.ok or how == "select":
            return done
        seen = self._seen(hand)
        if not seen.ok or seen.view is None:
            return seen
        if how == "replace":
            return hand.type_text(seen.view.id, new, intent=f"“{what}” replaced, as the person said")
        keys = {"delete": ["backspace"], "bold": ["ctrl", "b"], "italic": ["ctrl", "i"], "italics": ["ctrl", "i"], "underlined": ["ctrl", "u"]}[how if how == "delete" else new.lower()]
        return hand.press(seen.view.id, keys, intent=f"“{what}” changed, as the person said")

    def _quit(self, name: str) -> bool:
        def work(hand) -> Any:
            done = hand.focus(name)
            if not done.ok:
                return done
            seen = self._seen(hand)
            if not seen.ok or seen.view is None or name.lower() not in f"{seen.view.window} {seen.view.app}".lower():
                return Outcome(False, f"{name} did not come to the front, so I closed nothing.", result="failed")
            return hand.press(seen.view.id, ["alt", "f4"], intent=f"{name} closed, as the person said")
        return self.host.by_hand("quit", name, work)

    def _open_it(self) -> bool:
        """What the reticle is on: a link takes one click, a file or an icon two."""
        on = self.host._on
        target = on.target if on is not None else None
        icon = target is not None and re.search(r"list ?item|icon|file|tree", f"{getattr(target, 'role', '')} {target.kind}", re.IGNORECASE) is not None and target.kind not in ("link", "word", "line")
        return self.host.by_hand("click", "double click" if icon else "click")

    def _windows(self) -> bool:
        def work() -> None:
            try:
                there = [w for w in self.host.operator.windows() if not w["private"] and w["title"]]
            except Exception as error:      # no hands on this computer
                log.info("The windows are not known: %s", error)
                self.host._speak.emit("I cannot list the windows on this computer.")
                return
            if not there:
                self.host._speak.emit("I see no window open.")
                return
            story = Story("steps-windows", "Open windows", ttl_seconds=60)
            story.card("open", "table", "Open windows", {"columns": ["Window", "Program"], "rows": [[brief(w["title"])[:110] or "–", (w["app"] or "–")[:60]] for w in there[:14]], "caption": "Say switch to, and a word of its name."}, slot="secondary_right")
            self.host._scene.emit(story.build())
            self.host._speak.emit(f"{len(there)} window{'s' if len(there) != 1 else ''}. {'In front' if len(there) > 1 else 'It is'}: {brief(there[0]['title'])[:80]}.")
        threading.Thread(target=work, name="aurelia-windows", daemon=True).start()
        return True

    # -- dictation
    def dictate(self, on: bool) -> None:
        if on == self.dictating:
            self.host.say("I am writing already. Say stop dictation when you are done." if on else "I was not writing.")
            return
        self.dictating, self._begins = on, True
        self.host.say("Go ahead. I write what you say, until you say stop dictation." if on else "Done writing.")

    def heard(self, text: str) -> bool:
        """While she takes dictation: her name still gets an order through, everything else is written where the cursor is."""
        from ..mind.commands import called, understand
        named, rest = called(text)
        order = understand(rest if named else text)
        if named or order is not None and order.name in ("dictate", "stop"):
            return False
        if order is not None and order.name == "keys" and re.match(r"(?:enter|ctrl\+backspace|shift\+home)", order.text):
            self._begins = self._begins or order.text.startswith("enter")
            return self.obey(order)
        words = spoken.written(text.strip(), start=self._begins)
        self._begins = words.rstrip(" ”)").endswith((".", "!", "?")) or words.endswith("\n")
        return self.host.by_hand("type", words if words.endswith("\n") else f"{words} ")
