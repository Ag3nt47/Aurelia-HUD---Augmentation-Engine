"""Does things on the computer, one checked step at a time.

A model proposes; this decides whether, and does it. For every step it:

1. works out what is really under the point, from the app itself, not from what the model says;
2. judges the risk, and asks a person when the rules say so. A yes covers that exact action, with
   those exact words, on that exact screen, once;
3. checks that the screen still shows what the step was aimed at;
4. writes the step in the ledger, then takes it;
5. looks at the result, which becomes the evidence that it worked.

A step whose answer never came is not taken again. The person can stop everything at any moment,
and taking hold of the mouse makes Aurelia wait.
"""

from __future__ import annotations

import base64
import hashlib
import io
import itertools
import json
import logging
import re
import sys
import threading
from contextlib import contextmanager
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from ..sense.privacy import Privacy, redact
from . import desktop
from .host import Host, Reply
from .ledger import Ledger
from .policy import AUTONOMY, Action, Verdict, judge, must_ask

log = logging.getLogger("aurelia.control")
#: How long the pointer takes to travel to where it will click, so that a person can follow it.
PACE = {"careful": 700, "normal": 300, "fast": 90}
MAX_NODES = 800
SHOWN_ELEMENTS = 90
QUIET_S = 1.2           # the person has let go of the mouse for this long
OUTPUT_CHARS = 12000


class Stopped(Exception):
    """The person pressed stop."""


@dataclass(frozen=True)
class Element:
    ref: str
    role: str
    name: str
    value: str
    rect: tuple[float, float, float, float]   # on the desktop
    states: tuple[str, ...] = ()
    protected: bool = False
    inside: str = ""


@dataclass
class View:
    """What the screen showed at one moment. An action is aimed at a view, never at "the screen"."""

    id: str
    app: str
    window: str
    pid: int
    rect: tuple[int, int, int, int]
    visual: Optional[str] = None
    semantic: Optional[str] = None
    transform: dict = field(default_factory=dict)
    jpeg: Optional[bytes] = None
    scale: float = 1.0
    corner: tuple[int, int] = (0, 0)
    elements: dict[str, Element] = field(default_factory=dict)
    at: float = field(default_factory=time.time)

    def to_desktop(self, x: float, y: float) -> tuple[float, float]:
        return self.corner[0] + x * self.scale, self.corner[1] + y * self.scale

    def to_picture(self, rect: tuple[float, float, float, float]) -> tuple[int, int, int, int]:
        return (round((rect[0] - self.corner[0]) / self.scale), round((rect[1] - self.corner[1]) / self.scale), round(rect[2] / self.scale), round(rect[3] / self.scale))

    def to_capture(self, x: float, y: float) -> dict:
        t = self.transform or {"a": 1, "d": 1, "tx": self.rect[0], "ty": self.rect[1]}
        return {"space": "capture_px", "x": round((x - t["tx"]) / (t["a"] or 1), 2), "y": round((y - t["ty"]) / (t["d"] or 1), 2)}


@dataclass(frozen=True)
class Ask:
    """A question for the person, holding everything their yes will cover."""

    id: int
    title: str
    risk: str
    reason: str
    command: str
    details: tuple[str, ...]
    undo: str
    digest: str
    allow_session: bool
    rect: Optional[tuple[float, float, float, float]] = None
    wanted: Optional[Callable[[], bool]] = field(default=None, compare=False)       # False once what it is about was called off: see ``only_while``


@dataclass(frozen=True)
class Outcome:
    ok: bool
    text: str
    evidence: str = ""
    view: Optional[View] = None
    result: str = "done"            # done, refused, failed, unknown


UNDO = {"click": "Depends on the app; Ctrl+Z often undoes it.", "type": "Ctrl+Z undoes the typing.", "keys": "Depends on the app.", "drag": "Ctrl+Z often undoes it.",
        "run": "A command cannot be taken back by itself.", "write_file": "The file as it was is kept beside it, ending in .aurelia-backup.",
        "open": "Close what was opened.", "read_file": "Nothing is changed.", "focus": "Nothing is changed.", "scroll": "Nothing is changed."}


class Operator:
    """Call from a worker thread. ``ask`` blocks until the person answers: once, session or no."""

    def __init__(self, *, ledger: Ledger, ask: Callable[[Ask], str], autonomy: str = "assistant", pace: str = "normal", look: Optional[Callable] = None,
                 identify: Optional[Callable[[int, int], list]] = None, tell: Callable[[str, dict], None] = lambda what, more: None,
                 own: Callable[[], Iterable[tuple[int, int, int, int]]] = tuple, own_pids: Iterable[int] = (), privacy: Optional[Privacy] = None,
                 glide: Optional[Callable[[int, int, int], None]] = None, computer: Optional[Host] = None, terminal: Optional[Host] = None) -> None:
        self.ledger, self._ask, self.pace = ledger, ask, pace
        self.autonomy = autonomy
        self._look, self._identify, self._tell, self._own, self._glide = look, identify, tell, own, glide
        self.own_pids, self.privacy = set(own_pids), privacy or Privacy()
        self.computer, self.terminal = computer or Host("computer"), terminal or Host("terminal")
        self.views: dict[str, View] = {}
        self.evidence: dict[str, dict] = {}
        self._numbers = itertools.count(1)
        self._display: Optional[dict] = None
        self._asks = itertools.count(1)
        self._stop = threading.Event()
        self._worded = threading.local()
        self._warming = sys.platform == "win32"      # its accessibility service wakes up slowly
        self._granted: set[str] = set()
        self._person_moved = 0.0
        self._acting_until = 0.0
        self._turn = threading.Lock()
        self.last_change = 0            # the evidence number of the last thing that changed anything

    @property
    def autonomy(self) -> str:
        return self._autonomy

    @autonomy.setter
    def autonomy(self, value: str) -> None:
        if value not in AUTONOMY:
            raise ValueError(f"The level is one of {', '.join(AUTONOMY)}.")
        self._autonomy = value
        self._granted = set()

    # -- the person's hand on it --------------------------------------------------------------------
    def stop(self) -> None:
        """Stops at once: nothing more is done, and a command that is running is ended."""
        self._stop.set()
        self._granted.clear()
        if self.terminal.pid:
            threading.Thread(target=self._stop_commands, daemon=True).start()

    def _stop_commands(self) -> None:
        # Ending the shell ends what runs in it. The next command starts a new one.
        self.terminal.close(at_once=True)
        self.terminal = Host("terminal")

    def begin(self) -> None:
        """A new request from the person: whatever was stopped before is over."""
        self._stop.clear()

    @contextmanager
    def at_a_word(self):
        """For what the person asked for in so many words, "click this" or "press enter": no second question about it,
        unless it is risky. Only for the thread that says so, and only until it is done."""
        self._worded.on = True
        try:
            yield
        finally:
            self._worded.on = False

    @contextmanager
    def only_while(self, wanted: Callable[[], bool]):
        """What this thread does in here is as good as stopped once ``wanted`` says no, and everything else goes on. A yes that
        comes later carries nothing out."""
        self._worded.wanted = wanted
        try:
            yield
        finally:
            self._worded.wanted = None

    @property
    def busy(self) -> bool:
        """Something is being done, or waits for the person's yes."""
        return self._turn.locked()

    @property
    def stopped(self) -> bool:
        return self._stop.is_set()

    def person_moved(self) -> None:
        """The mouse moved. Moves made by Aurelia itself are not counted."""
        if time.monotonic() > self._acting_until:
            self._person_moved = time.monotonic()

    def _check(self) -> None:
        if self._stop.is_set() or (wanted := getattr(self._worded, "wanted", None)) is not None and not wanted():
            raise Stopped()

    def _wait_for_hands_off(self, limit: float = 20.0) -> bool:
        began = time.monotonic()
        told = False
        while time.monotonic() - self._person_moved < QUIET_S:
            self._check()
            if time.monotonic() - began > limit:
                return False
            if not told:
                told = True
                self._tell("waiting", {"text": "You have the mouse. I will wait."})
            time.sleep(0.05)
        return True

    # -- looking ----------------------------------------------------------------------------------------
    def windows(self) -> list[dict]:
        """Windows that can be operated, the active one first. Private ones are left out by name."""
        reply = self.computer.call("GET", "/accessibility/roots")
        out = []
        for root in reply.data.get("roots", []):
            if root["kind"] != "window" or root.get("pid") in self.own_pids or not root.get("bounds"):
                continue
            title, app = root.get("title") or "", root.get("app_name") or ""
            box = tuple(int(root["bounds"][name]) for name in ("x", "y", "width", "height"))
            lane = "visual" if "visual_action" in root["capabilities"] else "semantic"
            same = next((w for w in out if w["title"] == title and w["pid"] == root.get("pid") and _near(w["rect"], box) and lane not in w["roots"]), None)
            if same is None:
                same = {"title": title, "app": app, "pid": root.get("pid") or 0, "rect": box, "roots": {}, "active": False, "private": self.privacy.private(app, title)}
                out.append(same)
            same["roots"][lane] = root["root_id"]
            same["active"] = same["active"] or bool(root.get("active") or root.get("focused"))
        return sorted(out, key=lambda w: not w["active"])

    def see(self, window: str = "", *, picture: bool = True) -> Outcome:
        """Looks at a window (the active one when no name is given), or at everything for "screen"."""
        self._check()
        if window.strip().lower() in ("screen", "desktop", "everything", "all"):
            return self._see_screen(picture)
        found = self.windows()
        wanted = window.strip().lower()
        match = next((w for w in found if not wanted or wanted in f"{w['title']} {w['app']}".lower()), None)
        if match is None:
            names = "; ".join(w["title"] for w in found if not w["private"]) or "none"
            return Outcome(False, f"No open window matches “{window}”. Open windows: {names}.", result="failed") if wanted else self._see_screen(picture)
        if match["private"]:
            return Outcome(False, "That window is private. I do not look at it.", result="refused")
        view = self._view(match, picture)
        for _ in range(4):
            if view.visual and (view.elements or not self._warming):
                break
            # Asked for the first time, the system can take seconds to say what a window holds.
            time.sleep(0.5)
            self._check()
            match = next((w for w in self.windows() if w["pid"] == match["pid"] and w["title"] == match["title"]), None) or match
            view = self._view(match, picture)
        self._warming = self._warming and not view.elements
        return self._observed(view)

    def _see_screen(self, picture: bool) -> Outcome:
        """The whole screen. Which display that is does not change between two looks, and asking for it costs seconds
        where an app answers slowly about itself: it is asked for once, and again only when the look fails."""
        view = None
        for again in (False, True):
            root = self._display
            if root is None:
                reply = self.computer.call("GET", "/accessibility/roots")
                root = next((r for r in reply.data.get("roots", []) if r["kind"] == "display"), None)
                if root is None:
                    return Outcome(False, f"The screen cannot be seen: {reply.error or 'no display was found'}.", result="failed")
                self._display = root
            box = tuple(int(root["bounds"][name]) for name in ("x", "y", "width", "height"))
            view = self._view({"title": "", "app": "", "pid": 0, "rect": box, "roots": {"visual": root["root_id"]}}, picture)
            if view.visual or again:
                break
            self._display = None
        return self._observed(view)

    def _view(self, window: dict, picture: bool = True) -> View:
        view = View(f"v{next(self._numbers)}", window["app"], window["title"], window["pid"], window["rect"], corner=window["rect"][:2])
        if "visual" in window["roots"]:
            reply = self.computer.call("GET", "/screenshot/", params={"root_id": window["roots"]["visual"]})
            state = reply.data.get("state")
            if state:
                view.visual, view.transform = state["header"]["state_id"], state["geometry"]["capture_to_desktop_transform"]
                bounds = state["geometry"]["capture_bounds_desktop_px"]
                view.rect = tuple(int(bounds[name]) for name in ("x", "y", "width", "height"))
                view.corner = view.rect[:2]
                if picture:
                    self._picture(view, state["image"])
        if "semantic" in window["roots"]:
            reply = self.computer.call("POST", "/accessibility/snapshot", json={"scope": {"type": "root", "root_id": window["roots"]["semantic"]}, "max_nodes": MAX_NODES, "max_depth": 30})
            state = reply.data.get("state")
            if state:
                view.semantic, view.elements = state["header"]["state_id"], _elements(state["outline"])
        self.views[view.id] = view
        for old in list(self.views)[:-12]:
            del self.views[old]
        return view

    def _picture(self, view: View, image: dict) -> None:
        """The picture a model gets: Aurelia's own drawing left out and private windows painted
        over. Without the senses there is no way to do that, and then only a single window is shown."""
        look = self._look(view.rect) if self._look else None
        if look is not None:
            view.jpeg, view.scale, view.corner = look.jpeg, look.scale, (look.left, look.top)
        elif view.window and image.get("base64"):
            from PIL import Image
            shot = Image.open(io.BytesIO(base64.b64decode(image["base64"]))).convert("RGB")
            out = io.BytesIO()
            shot.save(out, "JPEG", quality=82)
            view.jpeg, view.scale = out.getvalue(), view.rect[2] / shot.width

    def _observed(self, view: View) -> Outcome:
        name = self._note("saw", view.window or "the screen", view)
        return Outcome(True, self.describe(view), name, view)

    def describe(self, view: View) -> str:
        """The view in words, for a model: what can be named there, and where it is in the picture."""
        head = f"View {view.id} of “{view.window or 'the whole screen'}”" + (f" ({view.app})" if view.app else "")
        if view.jpeg:
            head += f". Points are pixels in the attached picture, {round(view.rect[2] / view.scale)} by {round(view.rect[3] / view.scale)}"
        lines = [head + "."]
        shown = [e for e in view.elements.values() if _useful(e)]
        for element in shown[:SHOWN_ELEMENTS]:
            box = view.to_picture(element.rect)
            line = f"{element.ref} {element.role} “{element.name[:80]}” at {box[0] + box[2] // 2},{box[1] + box[3] // 2}"
            if element.value and not element.protected:
                line += f" = “{redact(element.value)[:300]}”"
            marks = [s for s in element.states if s in ("focused", "checked", "selected", "expanded")]
            lines.append(line + (f" ({', '.join(marks)})" if marks else "") + (" (password: only a person types here)" if element.protected else ""))
        if len(shown) > SHOWN_ELEMENTS:
            lines.append(f"… and {len(shown) - SHOWN_ELEMENTS} more.")
        if not shown:
            lines.append("The app names nothing here. Go by the picture.")
        return "\n".join(lines)

    # -- evidence -----------------------------------------------------------------------------------------
    def _note(self, what: str, detail: str, view: Optional[View] = None, changed: bool = False) -> str:
        number = len(self.evidence) + 1
        name = f"p{number}"
        self.evidence[name] = {"n": number, "what": what, "detail": redact(detail)[:300], "at": time.time(), "view": view.id if view else None, "changed": changed}
        if changed:
            self.last_change = number
        return name

    def finish(self, status: str, evidence: Iterable[str]) -> tuple[bool, str]:
        """Whether a task may be called done. It takes a look, or a command's result, from after
        the last change, not a belief."""
        names = [name for name in evidence if name in self.evidence]
        if status != "complete":
            return True, "Noted."
        if not self.last_change:
            return (True, "Noted.") if names or not self.evidence else (False, "Name the evidence (such as p3) that shows it.")
        proof = [name for name in names if self.evidence[name]["n"] >= self.last_change and (self.evidence[name]["view"] or self.evidence[name]["what"] == "ran")]
        if not proof:
            return False, "That does not show it. Look at the result now, and name that look as the evidence."
        return True, "Noted."

    # -- acting ------------------------------------------------------------------------------------------------
    def click(self, view: str, *, ref: str = "", x: Optional[float] = None, y: Optional[float] = None, button: str = "left", count: int = 1, intent: str = "") -> Outcome:
        return self._aimed("click", view, {"button": button, "count": max(1, min(3, int(count)))}, ref=ref, x=x, y=y, intent=intent)

    def scroll(self, view: str, direction: str, amount: int = 5, *, ref: str = "", x: Optional[float] = None, y: Optional[float] = None) -> Outcome:
        return self._aimed("scroll", view, {"direction": direction, "amount": max(1, min(50, int(amount)))}, ref=ref, x=x, y=y)

    def drag(self, view: str, x: float, y: float, to_x: float, to_y: float, intent: str = "") -> Outcome:
        return self._aimed("drag", view, {"to_x": to_x, "to_y": to_y}, x=x, y=y, intent=intent)

    def type_text(self, view: str, text: str, *, ref: str = "", replace_all: bool = False, intent: str = "") -> Outcome:
        """Into the named field, or where the cursor is."""
        return self._aimed("type", view, {"text": text, "replace": replace_all}, ref=ref, intent=intent)

    def press(self, view: str, keys: list[str], intent: str = "") -> Outcome:
        return self._aimed("keys", view, {"keys": [str(key).lower() for key in keys][:6]}, intent=intent)

    def _aimed(self, kind: str, view_id: str, args: dict, *, ref: str = "", x: Optional[float] = None, y: Optional[float] = None, intent: str = "") -> Outcome:
        with self._turn:
            self._check()
            view = self.views.get(view_id)
            if view is None:
                return Outcome(False, f"There is no view {view_id}. Look at the screen first.", result="failed")
            element = view.elements.get(ref.lstrip("@")) if ref else None
            if ref and element is None:
                return Outcome(False, f"View {view_id} has no {ref}.", result="failed")
            point = None
            if x is not None and y is not None and not ref:
                point = view.to_desktop(float(x), float(y))
                left, top, width, height = view.rect
                if not (left <= point[0] < left + width and top <= point[1] < top + height):
                    return Outcome(False, "That point is outside the picture.", result="failed")
            if kind in ("click", "drag") and element is None and point is None:
                return Outcome(False, "Say where: a ref from the view, or a point in the picture.", result="failed")
            element = element or (self._under(view, point) if point else self._focused(view) if kind in ("type", "keys") else None)
            action = self._action(kind, args, view, element, point, intent)
            return self._do(action, view, element if ref else None, element, point)

    def _under(self, view: View, point: tuple[float, float]) -> Optional[Element]:
        """What is really at a point: from the app if it says, else read off the screen."""
        from ..sense.snap import distance
        hits = [e for e in view.elements.values() if distance(e.rect, *point) == 0 and _useful(e)]
        best = min(hits, key=lambda e: e.rect[2] * e.rect[3], default=None)
        if best is not None and (best.name or best.protected):
            return best
        for target in self._identify(int(point[0]), int(point[1])) if self._identify else []:
            if target.kind != "window" and (target.label or target.private) and target.label not in ("shape", "rectangle", "circle", "ellipse", "triangle"):
                return Element("", target.role, target.label, "", target.rect, target.states, target.private, inside=" / ".join(target.path))
        return best

    @staticmethod
    def _focused(view: View) -> Optional[Element]:
        return next((e for e in view.elements.values() if "focused" in e.states and e.role not in ("window", "frame", "application")), None)

    def _action(self, kind: str, args: dict, view: View, element: Optional[Element], point, intent: str) -> Action:
        own = view.pid in self.own_pids if view.pid else False
        if point:
            own = own or any(b[0] <= point[0] < b[0] + b[2] and b[1] <= point[1] < b[1] + b[3] for b in self._own())
        app, window, private = view.app, view.window, False
        if point and not view.window:
            under = next((w for w in self.windows() if w["rect"][0] <= point[0] < w["rect"][0] + w["rect"][2] and w["rect"][1] <= point[1] < w["rect"][1] + w["rect"][3]), None)
            if under:
                app, window, private = under["app"], under["title"], under["private"]
        elif kind in ("type", "keys") and not view.window:
            active = next((w for w in self.windows() if w["active"]), None)
            if active:
                app, window, private = active["app"], active["title"], active["private"]
        return Action(kind, args, app, window, element.role if element else "", element.name if element else "", element.inside if element else "",
                      secret=bool(element and element.protected), private=private or self.privacy.private(app, window), own=own, intent=intent[:300])

    def _do(self, action: Action, view: Optional[View] = None, by_ref: Optional[Element] = None, element: Optional[Element] = None, point=None,
            outside: Optional[tuple[Verdict, Callable[[], tuple[bool, str]]]] = None) -> Outcome:
        verdict = outside[0] if outside else judge(action)
        ask = must_ask(verdict, self.autonomy)
        title = _title(action)
        if ask is None:
            why = verdict.reason if verdict.forbidden else "I am set to only look"
            self.ledger.end(self.ledger.begin(action.kind, action.args, risk=verdict.risk, window=action.window, target=action.label, approved="not allowed"), "refused", why)
            return Outcome(False, f"Not done: {why}. A person has to do this.", result="refused")
        digest = _digest(action, view, point)
        # "exact": a yes that lasts covers this very call and no other of its kind.
        grant = _digest(replace(action, args={"kind": action.args.get("keys") or action.args.get("exact") or ""}, label=action.label, intent=""), None, None)
        approved = None
        # Said by the person in so many words: their word is the yes, short of what is risky, and unless she is set to ask about everything.
        worded = bool(ask) and getattr(self._worded, "on", False) and verdict.risk != "high" and self.autonomy != "advisor"
        if ask and not worded and not (verdict.risk == "medium" and grant in self._granted):
            question = Ask(next(self._asks), title, verdict.risk, verdict.reason, _command(action), _details(action, verdict), UNDO.get(action.kind, "") or str(action.args.get("undo", "")), digest,
                           allow_session=verdict.risk == "medium", rect=element.rect if element else ((point[0] - 20, point[1] - 14, 40, 28) if point else None), wanted=getattr(self._worded, "wanted", None))
            self._tell("asking", {"text": title, "rect": question.rect})
            answer = self._ask(question)
            self._check()
            if answer not in ("once", "session"):
                self.ledger.end(self.ledger.begin(action.kind, action.args, risk=verdict.risk, window=action.window, target=action.label, approved="declined"), "refused", "The person said no.")
                return Outcome(False, "The person said no. Do not try it another way; ask what they want instead.", result="refused")
            if answer == "session" and question.allow_session:
                self._granted.add(grant)
            approved = "by the person"
        if view is not None:
            fresh = self._still(view, by_ref, element, point, asked=approved is not None)
            if isinstance(fresh, Outcome):
                return fresh
            view, by_ref = fresh
            if not self._wait_for_hands_off():
                return Outcome(False, "The person is using the mouse, so nothing was done. Ask, or try again in a while.", result="refused")
        self._check()
        number = self.ledger.begin(action.kind, action.args, risk=verdict.risk, window=action.window, target=action.label, approved=approved or ("said by the person" if worded else None))
        self._tell("acting", {"text": title, "rect": element.rect if element else None, "point": point, "risk": verdict.risk})
        try:
            if outside:
                good, said = outside[1]()
                outcome = Outcome(good, said, self._note("ran", f"{title}: {said}", changed=True), result="done" if good else "failed")       # the other program says itself what came of it
            else:
                outcome = self._take(action, view, by_ref, point, number) if view is not None else self._run(action)
        except Stopped:
            self.ledger.end(number, "unknown", "Stopped by the person.")
            raise
        except Exception as error:
            log.exception("An action failed")
            outcome = Outcome(False, f"It failed: {error}", result="failed")
        self.ledger.end(number, outcome.result, outcome.text[:400])
        self._tell("acted", {"text": title, "ok": outcome.ok, "result": outcome.result})
        return outcome

    def _still(self, view: View, by_ref: Optional[Element], element: Optional[Element], point, asked: bool):
        """The same view, fresh enough to act on. An Outcome when the screen now shows something else
        where the action was aimed: what was approved, or meant, is no longer there."""
        if time.time() - view.at < 20 and not asked:
            return view, by_ref
        window = next((w for w in self.windows() if w["pid"] == view.pid and w["title"] == view.window), None) if view.window else None
        if view.window and window is None:
            return Outcome(False, f"“{view.window}” is no longer open under that name, so nothing was done. Look again.", result="refused")
        now = self._view(window) if window else self._see_screen(True).view
        if now is None:
            return Outcome(False, "The screen cannot be seen any more, so nothing was done.", result="failed")
        if element is not None and element.ref:
            twin = next((e for e in now.elements.values() if e.role == element.role and e.name == element.name and _near(e.rect, element.rect, 12)), None)
            if twin is None:
                return Outcome(False, f"“{element.name or element.role}” is not where it was, so nothing was done. Look again.", result="refused")
            return now, (twin if by_ref else None)
        if point is not None and not _same_patch(view, now, point):
            return Outcome(False, "The screen changed where this was aimed, so nothing was done. Look again.", result="refused")
        return now, by_ref

    def _take(self, action: Action, view: View, by_ref: Optional[Element], point, number: int) -> Outcome:
        args, key = action.args, {"deadline_ms": 20000}
        state, target = (view.semantic, {"ref": f"@{by_ref.ref}"}) if by_ref else (view.visual, {"point": view.to_capture(*point)} if point else {"focused": True})
        if by_ref and (action.kind in ("scroll",) or args.get("button", "left") != "left" or args.get("count", 1) != 1):
            # Apps let their elements be pressed, not right-clicked or scrolled: those go by the mouse.
            point = (by_ref.rect[0] + by_ref.rect[2] / 2, by_ref.rect[1] + by_ref.rect[3] / 2)
            state, target = view.visual, {"point": view.to_capture(*point)}
        if state is None and view.visual and by_ref:
            point = (by_ref.rect[0] + by_ref.rect[2] / 2, by_ref.rect[1] + by_ref.rect[3] / 2)
            state, target = view.visual, {"point": view.to_capture(*point)}
        if state is None:
            return Outcome(False, "This window cannot be operated here.", result="failed")
        self._acting_until = time.monotonic() + 3
        spot = point or ((by_ref.rect[0] + by_ref.rect[2] / 2, by_ref.rect[1] + by_ref.rect[3] / 2) if by_ref else None)
        if spot and self._glide and action.kind != "scroll":
            self._glide(round(spot[0]), round(spot[1]), PACE.get(self.pace, 300))
            self._check()
        body: dict[str, Any] = {"state_id": state, "target": target, **key}
        if action.kind == "click":
            path = "/mouse/click"
            body |= {"button": args["button"], "count": args["count"]}
            if by_ref and "ref" in target:
                body = {"state_id": state, "target": target, **key}
        elif action.kind == "scroll":
            path = "/mouse/scroll"
            body |= {"direction": args["direction"], "amount": args["amount"]}
        elif action.kind == "drag":
            path = "/mouse/drag"
            end = view.to_desktop(args["to_x"], args["to_y"])
            body = {"state_id": state, "from": target, "to": {"point": view.to_capture(*end)}, "duration_ms": 600, **key}
        elif action.kind == "type":
            if by_ref or args["replace"]:
                return self._write(view, by_ref, args["text"], args["replace"], _title(action))
            path = "/keyboard/type"
            body |= {"text": args["text"], "replace": False}
        else:
            keys = args["keys"]
            path = "/keyboard/hotkey" if len(keys) > 1 else "/keyboard/keyPress"
            body |= {"keys": keys} if len(keys) > 1 else {"key": keys[0]}
        reply = self.computer.call("POST", path, json=body, timeout=30)
        self._acting_until = time.monotonic() + 0.4
        if not reply.ok and by_ref and view.visual and _never_ran(reply) and action.kind == "click":
            # The element could not be pressed as such, and nothing happened: press the place instead.
            spot = (by_ref.rect[0] + by_ref.rect[2] / 2, by_ref.rect[1] + by_ref.rect[3] / 2)
            reply = self.computer.call("POST", path, json={"state_id": view.visual, "target": {"point": view.to_capture(*spot)}, **key}, timeout=30)
        return self._result(reply, view, _title(action))

    def _write(self, view: View, field: Optional[Element], text: str, replace_all: bool, title: str) -> Outcome:
        """Into a named field, or over what is there. The controller only types where the keyboard is, so the
        field is clicked first, and what it holds is chosen. Each step looks again: the one before changed the screen."""
        steps: list[tuple[str, dict]] = []
        if field:
            spot = (field.rect[0] + field.rect[2] / 2, field.rect[1] + field.rect[3] / 2)
            steps.append(("/mouse/click", {"target": {"point": view.to_capture(*spot)}, "button": "left", "count": 1}))
        if replace_all:
            # Not Ctrl+A: many a plain field on Windows does not know it.
            for keys in [["cmd", "a"]] if sys.platform == "darwin" else [["ctrl", "home"], ["ctrl", "shift", "end"]]:
                steps.append(("/keyboard/hotkey", {"target": {"focused": True}, "keys": keys}))
        steps.append(("/keyboard/type", {"target": {"focused": True}, "text": text, "replace": False}))
        now = view
        for number, (path, body) in enumerate(steps):
            self._acting_until = time.monotonic() + 3
            reply = self.computer.call("POST", path, json={"state_id": now.visual, "deadline_ms": 20000, **body}, timeout=30)
            self._acting_until = time.monotonic() + 0.4
            if number + 1 == len(steps):
                return self._result(reply, view, title)
            done = [r for r in reply.data.get("results") or [] if r.get("dispatched") and not r.get("error")]
            if not reply.ok or not done:
                return self._result(reply, view, title)
            self._note("did", f"{title}: {'clicked the field' if path.endswith('click') else 'chose what it holds'}", changed=True)
            time.sleep(0.12)
            self._check()
            now = self._after(view)
            if now is None or not now.visual:
                return Outcome(False, "The window went away before anything was typed.", result="failed")
        raise AssertionError("there is always a last step")

    def _result(self, reply: Reply, view: View, title: str) -> Outcome:
        if reply.status == 0 and reply.sent:
            self._note("lost", title, changed=True)
            return Outcome(False, "The answer was lost, so it may or may not have happened. Look at the screen before doing anything else, and do not repeat it blindly.", result="unknown")
        results = reply.data.get("results") or []
        ran = any(r.get("dispatched") for r in results)
        bad = next((r["error"] for r in results if r.get("error")), None)
        if not reply.ok or (bad and not ran) or (results and not ran):
            code = (bad or {}).get("code") or reply.error
            if ran:
                self._note("half", title, changed=True)
                return Outcome(False, f"It began but did not finish cleanly ({code}). Look before going on.", result="unknown")
            if "stale" in str(code) or "expired" in str(code) or "gone" in str(code) or "not_found" in str(code):
                return Outcome(False, "The screen changed since that view, so nothing was done. Look again.", result="refused")
            return Outcome(False, f"Nothing was done: {code}. {(bad or {}).get('message') or reply.message}"[:400], result="failed")
        self._note("did", title, changed=True)
        time.sleep(0.25)  # the app draws what came of it
        self._check()
        after = self._after(view)
        if after is None:
            return Outcome(True, f"{title}: done. The window it was in is gone now.", self._note("saw", "the window closed", view))
        name = self._note("saw", f"after: {title}", after)
        return Outcome(True, f"{title}: done. This is how it looks now (proof {name}).\n{self.describe(after)}", name, after)

    def _after(self, view: View) -> Optional[View]:
        found = self.windows()
        if not view.window:
            return self._see_screen(True).view
        active = next((w for w in found if w["active"]), None)
        # The same window, or the dialog it just opened.
        same = active if active and active["pid"] == view.pid else next((w for w in found if w["pid"] == view.pid), None) or active
        return self._view(same) if same and not same["private"] else None

    # -- without a view ----------------------------------------------------------------------------------------
    def run(self, command: str, folder: str = "", timeout: float = 60.0, intent: str = "") -> Outcome:
        with self._turn:
            self._check()
            return self._do(Action("run", {"command": command, "folder": folder, "timeout": max(1.0, min(600.0, float(timeout)))}, intent=intent))

    def read_file(self, path: str) -> Outcome:
        with self._turn:
            self._check()
            return self._do(Action("read_file", {"path": str(Path(path).expanduser())}))

    def write_file(self, path: str, content: str, intent: str = "") -> Outcome:
        with self._turn:
            self._check()
            return self._do(Action("write_file", {"path": str(Path(path).expanduser()), "content": content}, intent=intent))

    def open(self, what: str) -> Outcome:
        with self._turn:
            self._check()
            return self._do(Action("open", {"what": what}))

    def focus(self, window: str) -> Outcome:
        with self._turn:
            self._check()
            match = next((w for w in self.windows() if window.lower() in f"{w['title']} {w['app']}".lower()), None)
            if match is None or match["private"]:
                return Outcome(False, f"No open window matches “{window}”.", result="failed")
            return self._do(Action("focus", {"pid": match["pid"], "title": match["title"]}, app=match["app"], window=match["title"]))

    def elsewhere(self, kind: str, title: str, whole: str, do: Callable[[], tuple[bool, str]], *, risk: str, reason: str, args: Optional[dict] = None, undo: str = "", intent: str = "") -> Outcome:
        """Something done through another program's own interface, such as a home's: judged by its caller, and from there on like the
        rest: asked about, written down, stopped. ``whole`` is all that a yes covers; ``args`` is what is really sent."""
        with self._turn:
            self._check()
            return self._do(Action(kind, {"title": title, "whole": whole, "undo": undo, **(args or {})}, label=title, intent=intent), outside=(Verdict(risk, reason), do))

    def _run(self, action: Action) -> Outcome:
        args = action.args
        if action.kind == "run":
            json_body = {"command": args["command"], "timeout": args["timeout"]} | ({"working_directory": str(Path(args["folder"]).expanduser())} if args["folder"] else {})
            reply = self.terminal.call("POST", "/command/execute", json=json_body, timeout=args["timeout"] + 5)
            self._check()
            if reply.status == 0:
                if not reply.sent:
                    return Outcome(False, "The terminal did not start.", result="failed")
                self._note("lost", args["command"], changed=True)
                return Outcome(False, "The command's result was lost. It may have run. Check before repeating it.", result="unknown")
            body = reply.body if isinstance(reply.body, dict) else {}
            output = redact("\n".join(part for part in (body.get("output"), body.get("error")) if part))
            if len(output) > OUTPUT_CHARS:
                output = f"{output[:OUTPUT_CHARS // 2]}\n… {len(output) - OUTPUT_CHARS} characters left out …\n{output[-OUTPUT_CHARS // 2:]}"
            good, code = bool(body.get("success")), body.get("return_code")
            changed = judge(action).risk != "low"
            name = self._note("ran", f"{args['command']} → {code}", changed=changed)
            return Outcome(good, f"Exit code {code} in {body.get('working_directory')} (proof {name}).\n{output or 'No output.'}", name, result="done" if good else "failed")
        if action.kind == "open":
            said = desktop.open_thing(args["what"])
            self._note("did", said, changed=True)
            return Outcome(True, f"{said} Look at the screen to see it.")
        if action.kind == "focus":
            if not desktop.bring_forward(args["pid"], args["title"]):
                return Outcome(False, "That window could not be brought forward.", result="failed")
            time.sleep(0.3)
            seen = self.see(args["title"])
            return replace(seen, text=f"Brought forward.\n{seen.text}")
        path = Path(args["path"])
        if action.kind == "read_file":
            with path.open("rb") as handle:
                raw = handle.read(400_000)
            if b"\0" in raw[:4000]:
                return Outcome(False, f"{path.name} is not a text file.", result="failed")
            text = redact(raw.decode("utf-8", "replace"))
            name = self._note("ran", f"read {path}")
            return Outcome(True, text[:40_000] + ("\n… the rest was left out." if len(text) > 40_000 else ""), name)
        if path.exists():
            backup = path.with_name(path.name + ".aurelia-backup")
            backup.write_bytes(path.read_bytes())
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(args["content"], encoding="utf-8")
        name = self._note("ran", f"wrote {len(args['content'])} characters to {path}", changed=True)
        return Outcome(True, f"Wrote {path} (proof {name}).", name)

    def close(self) -> None:
        self._stop.set()
        self.computer.close()
        self.terminal.close()


def _near(a, b, within: float = 24) -> bool:
    return all(abs(p - q) <= within for p, q in zip(a, b))


def _never_ran(reply: Reply) -> bool:
    return reply.status != 0 and not any(r.get("dispatched") for r in reply.data.get("results") or [])


def _text(value: Any) -> str:
    return str(value.get("value") or "") if isinstance(value, dict) else str(value or "")


def _elements(outline: list[dict]) -> dict[str, Element]:
    out, names = {}, {}
    for node in outline:
        bounds, parent = node.get("bounds"), names.get(node.get("parent_ref"), "")
        name = " ".join(_text(node.get("name")).split())
        names[node["ref"]] = f"{parent} / {name}"[-240:] if name else parent
        if not bounds or not node.get("visible") or bounds["width"] <= 1 or bounds["height"] <= 1:
            continue
        states = tuple(state for state in ("focused", "selected") if node.get(state)) + tuple(s for s in node.get("states", []) if s in ("checked", "expanded", "editable"))
        if not node.get("enabled", True):
            states += ("disabled",)
        ref = node["ref"].lstrip("@")
        protected = bool(node.get("protected")) or "password" in node["role"]
        out[ref] = Element(ref, node["role"], name[:300], "" if protected else (_text(node.get("text")) or _text(node.get("value")))[:2000],
                           (bounds["x"], bounds["y"], bounds["width"], bounds["height"]), states, protected, parent)
    return out


_PLAIN = {"panel", "filler", "separator", "split_pane", "scroll_pane", "viewport", "redundant_object", "window", "frame", "application", "group", "pane", "layered_pane", "root_pane",
          "page_tab_list", "section", "form", "unknown", "tool_bar", "menu_bar", "status_bar"}


def _useful(element: Element) -> bool:
    return element.role not in _PLAIN or bool(element.name and element.role not in ("window", "frame", "application"))


def _same_patch(before: View, now: View, point: tuple[float, float]) -> bool:
    if not before.jpeg or not now.jpeg:
        return before.jpeg is now.jpeg
    import numpy as np
    from PIL import Image

    def cut(view: View):
        x, y = (point[0] - view.corner[0]) / view.scale, (point[1] - view.corner[1]) / view.scale
        return np.asarray(Image.open(io.BytesIO(view.jpeg)).convert("L").crop((round(x) - 60, round(y) - 24, round(x) + 60, round(y) + 24)), dtype=np.int16)

    return before.rect == now.rect and float(np.abs(cut(before) - cut(now)).mean()) < 7.0


def _digest(action: Action, view: Optional[View], point) -> str:
    whole = {"kind": action.kind, "args": action.args, "app": action.app, "window": action.window, "role": action.role, "label": action.label,
             "rect": view.rect if view else None, "point": [round(v) for v in point] if point else None}
    return hashlib.sha256(json.dumps(whole, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _in_words(what: str) -> str:
    """A web address by its site, as one would say it. What a yes covers shows it in full (`_command`)."""
    hit = re.match(r"https?://(?:www\.)?([^/?#:]+)(:\d+)?([^\s]*)", what)
    if not hit:
        return what[:80]
    if hit[1] in ("localhost", "127.0.0.1"):
        return "God's Eye View" if "#v=" in hit[3] else "a page on this computer"
    return hit[1][:80]


def _title(action: Action) -> str:
    what, args = action.label or action.role or "this place", action.args
    text = " ".join(str(args.get("text", "")).split())
    if "whole" in args:
        return args["title"]
    return {
        "click": lambda: f"Click “{what[:60]}”", "scroll": lambda: f"Scroll {args['direction']}", "drag": lambda: f"Drag “{what[:60]}”",
        "type": lambda: f"Type “{redact(text)[:60]}{'…' if len(text) > 60 else ''}”", "keys": lambda: f"Press {'+'.join(args['keys'])}",
        "run": lambda: f"Run {redact(args['command'])[:80]}", "open": lambda: f"Open {_in_words(args['what'])}", "focus": lambda: f"Bring “{action.window[:60]}” forward",
        "read_file": lambda: f"Read {args['path']}", "write_file": lambda: f"Write {args['path']}"}[action.kind]()


def _command(action: Action) -> str:
    """Everything a yes will cover, word for word. Nothing is shortened out of sight."""
    args = action.args
    if "whole" in args:
        return args["whole"]
    if action.kind == "run":
        return args["command"] + (f"\nin {args['folder']}" if args["folder"] else "")
    if action.kind == "type":
        return args["text"] + ("\n(replacing what is there)" if args["replace"] else "")
    if action.kind == "write_file":
        return f"{args['path']}\n\n{args['content']}"
    return _title(action)


def _details(action: Action, verdict) -> tuple[str, ...]:
    lines = [f"Why I ask: {verdict.reason}."]
    if action.window:
        lines.append(f"Where: {action.window}" + (f" ({action.app})" if action.app else ""))
    if action.intent:
        lines.append(f"What it is for: {action.intent}")
    return tuple(lines)
