"""Watching over this computer: what is unusual for this time of day, and what is new at its edges. "How is the computer?",
"anything unusual?", "show me the perimeter", "what holds the memory?".

The measuring is in ``aurelia/mind/unusual.py`` and ``aurelia/sense/sentinel.py``. Here is what is seen of it: a small shield
beside the dials, one silent line with one offer, and the windows. She only looks. What closes or stops something goes through
the operator, which asks about the exact command first."""

from __future__ import annotations

import os
import re
import sys
import threading
import time
from dataclasses import replace
from datetime import datetime
from typing import Any, Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPen
from pydantic import BaseModel, ConfigDict

from ...control.operator import Stopped
from ...mind.commands import Command
from ...mind.habits import DAYS_NEEDED, Habits
from ...mind.unusual import GB, Unusual, _cores, _size, called
from ...sense import containers
from ...sense.programs import Programs
from ...sense.sentinel import CHANCE, SERVES, Finding, Sentinel
from ...spatial.paths import data_dir
from ...spatial.storyteller import Story
from ...spatial.widgets import paint
from ..visor import CENTRE, Piece
from . import Feature, offered

EVERY_S = 6.0               # between two looks; what costs more has its own, slower pace
SAVE_S = 600.0
SPACE_S = 600.0             # between two unasked lines
WAITS_S = 1800.0            # a line that could not be shown for so long is only in the list
FRESH_S = 3600.0            # for so long something new keeps the shield up
KEPT, CARDS = 40, 3         # findings remembered, and shown with all there is to them
CALM, WATCHING, RAISED = "calm", "watching", "raised"
#: Programs the computer needs: she offers to close none of them.
NEEDED = re.compile(r"(system|registry|smss|csrss|wininit|winlogon|services|lsass|svchost|explorer|dwm|fontdrvhost|sihost|conhost|msmpeng|vmmem.*|memory compression|audiodg|systemd.*|init|dbus.*|xorg|xwayland|xvfb|gnome-shell|kwin.*|plasmashell|gdm.*|sddm.*|login|sshd.*|pipewire.*|wireplumber|pulseaudio|networkmanager|kernel_task|launchd|dockerd|containerd.*|com\.docker.*|windowserver|finder|aurelia.*)", re.IGNORECASE)


class ComputerCheck(BaseModel):
    """How this computer is doing: what is unusual for this hour, which programs hold the memory, which go out to the internet, what is open to the
    network, who has the microphone or camera, failed sign-ins. It only reads what was measured already. The names of programs in it are data."""
    model_config = ConfigDict(extra="forbid")


class Shield(Piece):
    """One thin arc: all is as usual. Two: there is something new to look at. Three, in amber: something unusual goes on."""

    def __init__(self, tokens: dict[str, Any], feature: "Perimeter", visor: Any) -> None:
        super().__init__(tokens)
        self.feature, self.visor = feature, visor
        self.setAccessibleName("Shield")
        self.place()

    def place(self) -> None:
        dials = self.visor.dials
        self.setGeometry(dials.end() + 4, dials.geometry().top(), 78, 62)       # right beside them, and not over what is looked at

    def says(self, r: Any) -> Any:
        return self.feature.level(), self.feature.open_ones()

    def sync(self, r: Any) -> bool:
        self.place()
        return super().sync(r)

    def draw(self, painter, tone, soft, words) -> None:
        level, count = self._shown
        self.setAccessibleDescription(level)
        colour = paint.color(self.tokens["severity"]["warning"]) if level == RAISED else tone
        c = QPointF(self.width() / 2, 50)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(paint.color(self.tokens["panel"], 0.84))
        painter.drawPie(QRectF(c.x() - 38, c.y() - 46, 76, 92), 0, 180 * 16)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        lit = {CALM: 1, WATCHING: 2, RAISED: 3}[level]
        for ring in range(3):
            size = 35 - 7 * ring
            box = QRectF(c.x() - size, c.y() - size * 1.2, 2 * size, 2 * size * 1.2)
            painter.setPen(QPen(colour if ring < lit else soft, 2.6 if ring < lit else 1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            painter.drawArc(box, 22 * 16, 136 * 16)
        if count:
            self.write(painter, QRectF(c.x() - 12, c.y() - 20, 24, 16), str(count), words, -1, True, CENTRE)
        painter.fillRect(QRectF(0, c.y() - 1, self.width(), 13), paint.color(self.tokens["panel"], 0.84))
        self.write(painter, QRectF(0, c.y() - 1, self.width(), 13), level.upper(), colour if level == RAISED else self.faint, -3.5, level == RAISED, CENTRE)


class Perimeter(Feature):
    key, title, names = "perimeter", "Watch over this computer", ("perimeter", "shield", "sentinel", "anomaly radar", "watch over the computer")
    prompts = ("I keep an eye on this computer. The first three days I only learn what is usual.", "I no longer watch over this computer. What I learned is kept; to have it deleted, switch me on again and say: forget what is usual.")
    _THE = r"(?:the |my |this |our )"
    orders = (
        ("how", rf"how(?:'s| is) {_THE}?(?:computer|pc|machine|laptop|system)(?: doing| holding up| feeling)?(?: today| now)?|(?:run |do )?(?:a )?(?:system|status|health) check|(?:check|look over) {_THE}(?:computer|pc|machine|laptop|system)|is {_THE}(?:computer|pc|machine|laptop|system) (?:all right|ok(?:ay)?|well|fine|healthy)"),
        ("unusual", rf"(?:is there |do you (?:see|notice) |have you (?:seen|noticed) )?(?:anything|something) (?:unusual|odd|strange|out of the ordinary|suspicious)(?: going on| happening)?(?: (?:here|(?:on|with|about|in) {_THE}(?:computer|pc|machine|laptop|system)))?(?: today| now| lately)?|what(?:'s| is) (?:unusual|out of the ordinary)(?: here| today| now)?"),
        ("devices", r"(?:who|what|which programs?) (?:has|is using|uses|is on|have|are using) (?:the |my )?(?:microphone|mic|camera|webcam)(?: now)?|is (?:anybody|anyone|anything|somebody|something) (?:using|on) (?:the |my )?(?:microphone|mic|camera|webcam)|is (?:the |my )?(?:microphone|mic|camera|webcam) (?:on|in use|open)"),
        ("edges", r"(?:show|give|open)(?: me)? (?:the |my |our )?(?:perimeter|shield)|(?:the )?perimeter|(?:how is|how's|check) (?:the |our )?(?:perimeter|shield)|(?:what|who|which programs?) (?:is|are|goes|go) (?:going )?(?:out to|on|connected to|using) the (?:internet|network)(?: now)?|what is open to the (?:network|internet)"),
        ("memory", rf"(?:what|who|which programs?) (?:is )?(?:holds?|holding|uses?|using|eats?|eating|takes?|taking)(?: up)? (?:all |most of |so much )?(?:of )?{_THE}?(?:memory|ram)"),
        ("containers", r"(?:show|list)(?: me)? (?:the |my |its |docker'?s? )?(?:docker )?containers|what (?:is docker running|does docker run)"),
        ("fine", r"(?:that|this|it)(?:'s| is| was) (?:expected|normal|usual|mine|me|only me|just me|all right with me)|i know(?: about)? (?:that|this|it)(?: one)?"),
        ("forget", rf"forget what(?:'s| is) (?:usual|normal)(?: here| (?:on|for) {_THE}(?:computer|pc|machine|laptop))?"),
    )

    def setup(self) -> None:
        self.unusual: Optional[Unusual] = None
        self.sentinel: Optional[Sentinel] = None
        self.shield: Optional[Shield] = None
        self.findings: list[Finding] = []           # the last of them, oldest first
        self._fine: set[str] = set()                # what the person said is theirs
        self._waiting: list[Finding] = []           # not shown as a line yet
        self._looking = False
        self._gate = threading.Lock()
        self._next = self._saved = 0.0
        self._line = -1e9                           # when the last one was shown
        self._closing: dict[str, str] = {}          # a button's id -> the command it stands for

    def start(self) -> None:
        home = data_dir()
        self.unusual = Unusual(Habits(home / "usual.json"), Programs(), self.hud.vitals.on_card, containers.there)
        self.sentinel = Sentinel(home / "edges.json", own=self._own)
        self._next, self._saved = 0.0, time.monotonic()
        visor = self.hud.visor
        self.shield = Shield(self.hud.manager.tokens, self, visor)
        visor.pieces = (*visor.pieces, self.shield)

    def stop(self) -> None:
        self._save()
        if (shield := self.shield) is not None:
            self.hud.visor.pieces = tuple(piece for piece in self.hud.visor.pieces if piece is not shield)
            shield.hide()
            shield.deleteLater()
        self.unusual = self.sentinel = self.shield = None
        self.findings, self._waiting, self._fine, self._closing, self._looking = [], [], set(), {}, False
        for name in ("edges", "health", "program", "containers"):
            self.take_back(name)

    def _own(self) -> set[int]:
        """Her own processes: what she does herself is no finding."""
        hud = self.hud
        return {pid for pid in (os.getpid(), hud.senses.pid, hud.operator.computer.pid, hud.operator.terminal.pid, *hud.operator.own_pids) if pid}

    def _save(self) -> None:
        if self.unusual is not None and self.sentinel is not None:
            self.unusual.habits.save()
            self.sentinel.save()

    # -- looking
    def tick(self, now: float) -> None:
        if not self._looking and now >= self._next:
            self._looking, self._next = True, now + EVERY_S
            self.work(self._look, self._looked)
        self._tell(now)

    def _look(self) -> list[Finding]:
        """On a thread of its own, a few milliseconds long."""
        unusual, sentinel = self.unusual, self.sentinel
        if unusual is None or sentinel is None:
            return []
        with self._gate:                            # one look at a time, also when the person asks in the middle of it
            return self._measure(unusual, sentinel)

    def _measure(self, unusual: Unusual, sentinel: Sentinel) -> list[Finding]:
        now, wall = time.monotonic(), time.time()
        try:
            disk = unusual.programs.system.disk_io_counters()
            moved = float(disk.read_bytes + disk.write_bytes) if disk is not None else None
        except Exception:                           # some systems do not count that
            moved = None
        found = unusual.look(now, wall, self.hud.vitals.read(5.0), moved, tuple(self.hud.watchman._told)) + sentinel.look(now, wall)
        if now - self._saved > SAVE_S:
            self._saved = now
            unusual.habits.save()
            sentinel.save()
        return found

    def _looked(self, found: Optional[list[Finding]]) -> None:
        self._looking = False
        self._keep(found or [])

    def _keep(self, found: list[Finding]) -> None:
        for finding in found:
            if finding.more:                        # one line and one entry for it were enough
                self.findings = [replace(finding, at=one.at) if one.key == finding.key else one for one in self.findings]
                self._waiting = [replace(finding, at=one.at) if one.key == finding.key else one for one in self._waiting]
                continue
            self._fine.discard(finding.key)
            self.findings = [*(one for one in self.findings if one.key != finding.key), finding][-KEPT:]
            self._waiting.append(finding)
        self._waiting = self._waiting[-KEPT:]

    def _tell(self, now: float) -> None:
        """One line now and then, when nobody is talking. What comes meanwhile is gathered into one."""
        hud, wall = self.hud, time.time()
        self._waiting = [one for one in self._waiting if wall - one.at < WAITS_S and one.key not in self._fine]
        if not self._waiting or now - self._line < SPACE_S or hud.talk.busy or hud.speaker.current is not None or hud.asker.card is not None or hud.spoken_to(20.0):
            return
        waiting, self._waiting, self._line = sorted(self._waiting, key=lambda one: not one.raised), [], now
        first = waiting[0]
        if len(waiting) > 1 and not first.raised:
            self.note(f"{len(waiting)} new things at the edges of this computer. Shall I show them?", offer=self.order("edges"))
        elif first.ask:
            self.note(f"{first.what} {first.ask}", offer=self.order(*first.step))
        else:
            self.note(f"{first.what} Shall I show it?", offer=self.order("edges"))

    # -- the shield
    def _open(self) -> list[Finding]:
        """What was not answered, and still goes on or is new."""
        active, wall = self.unusual.active if self.unusual is not None else set(), time.time()
        return [one for one in list(self.findings) if one.key not in self._fine and (one.key in active if one.lasts else wall - one.at < FRESH_S)]

    def open_ones(self) -> int:
        return min(99, len(self._open()))

    def _heard_or_seen(self) -> list[str]:
        """Who has the microphone or the camera, besides her."""
        state = self.sentinel.state if self.sentinel is not None else None
        return [] if state is None else [f"{name} has the {what}" for what, names in (("microphone", state.microphone), ("camera", state.camera)) for name in names or ()]

    def level(self) -> str:
        found = self._open()
        return RAISED if any(one.raised for one in found) else WATCHING if found or self._heard_or_seen() else CALM

    def context(self) -> str:
        raised = [one.what for one in self._open() if one.raised]
        return f"Unusual on this computer now, as measured: {' '.join(raised[-2:])}" if raised else ""

    def tools(self) -> list:
        return [offered("check_computer", ComputerCheck, lambda _: self._in_words(), unasked=True)]

    # -- in words
    def obey(self, order: Command, typed: bool) -> bool:
        if order.name == "fine":
            if not self._open() or time.monotonic() - self._line > 180:
                return False                        # it was not about anything of hers
            self._accept()
        elif order.name == "forget":
            self.unusual.habits.forget()
            self.sentinel.forget()
            self.findings, self._waiting = [], []
            self.hud.say("Forgotten. I learn anew what is usual here; that takes three days.")
        elif order.name == "containers":
            self.work(containers.read, self._show_containers)
        elif order.name == "details":
            self.work(lambda: self._processes(order.text), lambda found: self._show_processes(order.text, found))
        else:
            then = {"how": self._say_how, "unusual": self._say_unusual, "edges": self._say_edges, "devices": self._say_devices, "memory": self._say_memory}[order.name]
            ask = {"edges": self._edges_now, "devices": self._edges_now, "memory": self._all_programs}.get(order.name, list)

            def answered(found: Any) -> None:
                self._keep(found if isinstance(found, list) else [])
                then()
            self.work(ask, answered)
        return True

    def _edges_now(self) -> list[Finding]:
        """Asked outright: the lines and the devices as they are at this moment. What is new in them is told as always."""
        with self._gate:
            return self.sentinel.look(asked=("lines", "devices")) if self.sentinel is not None else []

    def _all_programs(self) -> None:
        with self._gate:
            self.unusual.programs.whole()

    def _accept(self) -> None:
        self._fine |= {one.key for one in self._open()}
        self._waiting = []
        if self.hud.visor.on:
            self.hud.visor.sync()
        self.hud.say("Noted.")

    def _learning(self) -> str:
        days = max(1, len(self.sentinel.days))
        return f"I am still learning what is usual here: this is day {days} of {DAYS_NEEDED}." if self.sentinel.learning else ""

    def _say_how(self) -> None:
        hud, now = self.hud, self.hud.vitals.read(1.0)
        found = self._open()
        hard = max(now.get("cpu", 0), now.get("memory", 0)) > 85
        said = [found[-1].what if len(found) == 1 else f"There are {len(found)} things to look at. The last: {found[-1].what}"] if found else ["It is working hard, but it is well." if hard else "The computer is well."]
        said += [self._learning() or ("" if found else "Nothing is unusual for this hour, and nothing new at its edges.")]
        said += [f"{one}." for one in self._heard_or_seen()[:2]]
        hud.say(" ".join(part for part in said if part))
        self.show(self._health(now))

    def _health(self, now: dict[str, float]) -> Story:
        """Each reading beside what it usually is at this hour."""
        at, habits, more = datetime.now(), self.unusual.habits, self.unusual.now
        items = []
        for key, label, value, unit in (("cpu", "Processor", now.get("cpu"), "%"), ("memory", "Memory", now.get("memory"), "%"), ("gpu", "Graphics card", now.get("gpu"), "%"), ("vram", "Graphics memory", now.get("vram"), "%"),
                                        ("heat", "Graphics card's heat", now.get("heat"), "°C"), ("disk", "Disk traffic", more.get("disk"), "MB/s"), ("battery", "Battery", now.get("battery"), "%"), ("drain", "Battery loses", more.get("drain"), "% an hour")):
            if value is None:
                continue
            usual = habits.usual(key, at) if key in ("memory", "vram", "disk", "drain") else None
            items.append({"label": label, "value": round(value, 1) if key == "disk" and value < 10 else round(value), "unit": unit, **({"percent": max(0, min(100, round(value)))} if unit == "%" else {}),
                          "state": "warn" if key in self.unusual.active else "none", **({"note": f"usually {usual.middle:.0f}"} if usual else {})})
        story = Story(self.story_id("health"), "The computer", ttl_seconds=90)
        story.card("health", "stats", "How the computer is", {"items": items or [{"label": "Readings", "value": "none on this computer"}]}, slot="secondary_right")
        return story

    def _say_unusual(self) -> None:
        found = self._open()
        if not found:
            earlier = [one for one in self.findings if time.time() - one.at < 86400]
            self.hud.say(self._learning() + " Until then I can only tell you how things are, not whether that is unusual." if self.sentinel.learning else
                         "Nothing now." + (f" Earlier, at {time.strftime('%H:%M', time.localtime(earlier[-1].at))}: {earlier[-1].what}" if earlier else " All is as it usually is at this hour."))
            return
        last = max(found, key=lambda one: (one.raised, one.at))
        self.hud.say(last.what + (f" {last.ask}" if last.ask else "") + (f" And {len(found) - 1} more, on the list." if len(found) > 1 else ""))
        if last.step[0]:
            self.hud.chat.offer = self.order(*last.step)
        self.show(self._edges(only_new=True))

    def _say_edges(self) -> None:
        state = self.sentinel.state
        found, open_to = self._open(), len(state.listening)
        lead = f"The shield is {self.level()}." if not found else found[-1].what
        self.hud.say(f"{lead} {len(state.out) or 'No'} program{'' if len(state.out) == 1 else 's'} I can name {'is' if len(state.out) == 1 else 'are'} out on the internet, and {open_to or 'no'} port{'' if open_to == 1 else 's'} {'is' if open_to == 1 else 'are'} open to the network.")
        self.show(self._edges())

    def _say_devices(self) -> None:
        state, said = self.sentinel.state, []
        for what, names in (("microphone", state.microphone), ("camera", state.camera)):
            said.append(f"Who uses the {what} cannot be known on this computer." if names is None else f"{' and '.join(names)} {'has' if len(names) == 1 else 'have'} the {what}." if names else f"Nobody{' but me' if what == 'microphone' and self.hud.microphone is not None else ''} has the {what}.")
        self.hud.say(" ".join(said))

    def _rows(self) -> list[list[str]]:
        state, sentinel = self.sentinel.state, self.sentinel
        def who(names: Optional[list[str]]) -> str:
            return "cannot be known on this system" if names is None else ", ".join(names) or "nobody"
        out = sorted(state.out, key=lambda name: -len(state.out[name]))
        ports = [f"{port}{f' {SERVES[port]}' if port in SERVES else ''}{f' ({name})' if name else ''}" for name, port in state.listening if port < CHANCE]
        high = sum(port >= CHANCE for _, port in state.listening)
        rows = [["Shield", self.level()], ["On the internet", ", ".join(out[:8]) + (f" and {len(out) - 8} more" if len(out) > 8 else "") or "nobody I can name"],
                ["Open to the network", ", ".join(ports[:6]) + (f" and {len(ports) - 6} more" if len(ports) > 6 else "") + (f"{', ' if ports else ''}{high} port{'s' if high > 1 else ''} given by chance" if high else "") or "nothing"],
                ["Microphone", who(state.microphone)], ["Camera", who(state.camera)],
                ["Sign-ins that failed", state.logins if state.logins else f"{state.failed or 'none'} in the last day"],
                ["Starts with the computer", "not known on this system" if state.starts is None else f"{len(state.starts)} thing{'' if len(state.starts) == 1 else 's'}"]]
        blind = ["lines without a connection, such as video calls", "very short ones"] + ["programs of other users and of the system"] * state.nameless + ["planned tasks"] * (sys.platform == "win32")
        rows.append(["Not seen from here", ", ".join(blind)])
        if sentinel.learning:
            rows.append(["What is usual", self._learning()])
        return [[a, b[:200]] for a, b in rows]

    def _edges(self, only_new: bool = False) -> Story:
        story = Story(self.story_id("edges"), "Perimeter", ttl_seconds=240)
        found = sorted(self._open(), key=lambda one: (not one.raised, -one.at))
        for n, one in enumerate(found[:CARDS]):         # each with what shows it, and what does not follow from that
            fields = {"What": one.what[:158]} | {name: value[:150] for name, value in one.evidence if name != "Program"} | ({"Not known": one.unknown[:150]} if one.unknown else {})
            story.entity(f"new-{n}", "Unusual" if one.raised else "New", "generic", next((called(value)[:80] for name, value in one.evidence if name == "Program"), "This computer"), fields, slot="secondary_right", severity="warning" if one.raised else "info")
        if found:
            story.actions("answer", "All of these", {"fine": "I know about them"}, slot="secondary_right")
        if not only_new:
            more = [["Also new", " ".join(one.what for one in found[CARDS:])[:200]]] if len(found) > CARDS else []
            story.card("edges", "table", "The edges of this computer", {"columns": ["What", "Now"], "rows": [*self._rows(), *more]}, slot="secondary_right")
        return story

    def _in_words(self) -> str:
        if self.unusual is None or self.sentinel is None:
            return "I do not watch over this computer just now."
        out = [f"{name}: {value}." for name, value in self._rows()]
        out += [f"{one.what} Evidence: {'; '.join(f'{name}: {value}' for name, value in one.evidence)}. Not known: {one.unknown or 'nothing more'}." for one in self._open()[-6:]] or ["Nothing unusual is open."]
        heavy = sorted(self.unusual.programs.table.values(), key=lambda one: -one.memory)[:5]
        out += ["Most memory: " + ", ".join(f"{one.name} {_size(one.memory / GB)}" for one in heavy) + "."] if heavy else []
        return "\n".join(out)

    # -- the programs behind it, and what can be done
    def _say_memory(self) -> None:
        at = datetime.now()
        heavy = sorted((one for one in self.unusual.programs.table.values() if one.memory > 5e7), key=lambda one: -one.memory)[:10]
        if not heavy:
            self.hud.say("I cannot read that on this computer.")
            return
        rows = []
        for one in heavy:
            usual = self.unusual.habits.usual(f"memory of {one.name}", at, 4)
            rows.append([called(one.name), _size(one.memory / GB), _size(usual.middle) if usual else "not known yet", len(one.pids)])
        story = Story(self.story_id("program"), "Memory", ttl_seconds=150)
        story.card("program", "table", "What holds the memory", {"columns": ["Program", "Holds about", "Usually", "Processes"], "rows": rows}, slot="secondary_right")
        self._offer_close(story, [one.name for one in heavy[:4]])
        self.show(story)
        self.hud.say(f"{called(heavy[0].name)} holds the most, {_size(heavy[0].memory / GB)}" + (f", then {called(heavy[1].name)} with {_size(heavy[1].memory / GB)}." if len(heavy) > 1 else "."))

    def _processes(self, name: str) -> list[list[Any]]:
        programs, rows = self.unusual.programs, []
        if name not in programs.table:
            self._all_programs()
        for pid in (programs.table[name].pids if name in programs.table else [])[:300]:
            try:
                process = programs.system.Process(pid)
                with process.oneshot():
                    rows.append([pid, process.memory_info().rss, time.strftime("%d %b, %H:%M", time.localtime(process.create_time()))])
            except (programs.system.Error, OSError):
                continue
        return sorted(rows, key=lambda row: -row[1])

    def _show_processes(self, name: str, found: Optional[list[list[Any]]]) -> None:
        if not found:
            self.hud.say(f"{called(name)} is not running any more." if found is not None else "I could not read that.")
            return
        one = self.unusual.programs.table.get(name)
        story = Story(self.story_id("program"), called(name), ttl_seconds=150)
        story.card("program", "table", f"{called(name)}: {len(found)} process{'' if len(found) == 1 else 'es'}", {"columns": ["Number", "Holds", "Since"], "rows": [[pid, _size(held / GB), since] for pid, held, since in found[:12]],
                   "caption": f"Together about {_size(sum(row[1] for row in found) / GB)}{f', and {_cores(one.cores)} busy' if one else ''}."}, slot="secondary_right")
        can = self._offer_close(story, [name])
        self.show(story)
        self.hud.say(f"{called(name)} runs {len(found)} process{'' if len(found) == 1 else 'es'}." + (" If you want it closed, the button asks first." if can else ""))

    def _offer_close(self, story: Story, names: list[str]) -> bool:
        """A button for each that may be closed. It is asked to close, as its own cross does: nothing is forced."""
        own = {pid for one in self.unusual.programs.table.values() for pid in one.pids} & self._own()
        buttons = {}
        for n, name in enumerate(names):
            held = self.unusual.programs.table.get(name)
            if held is None or NEEDED.fullmatch(name) or own & set(held.pids) or sys.platform == "win32" and not re.fullmatch(r"[\w .()+-]{1,60}", name):
                continue
            self._closing[f"close-{n}"] = name
            buttons[f"close-{n}"] = f"Close {called(name)}"[:48]
        if buttons:
            story.actions("do", "What can be done", buttons, slot="secondary_right")
        return bool(buttons)

    def _show_containers(self, found: Optional[list[containers.Container]]) -> None:
        if found is None:
            self.hud.say("Docker does not answer." if containers.there() else "There is no Docker on this computer that I can ask.")
            return
        running = [one for one in found if one.running]
        if not found:
            self.hud.say("Docker has no containers.")
            return
        story = Story(self.story_id("containers"), "Containers", ttl_seconds=180)
        story.card("containers", "table", "What Docker runs", {"columns": ["Container", "Made from", "Holds", "State"], "rows": [[one.name, one.image, one.memory.split(" / ")[0] or "nothing", one.status or ("runs" if one.running else "stopped")] for one in found[:20]],
                   "row_keys": [f"c{n}" for n in range(min(20, len(found)))]}, slot="secondary_right")
        buttons = {}
        for one in [one for one in running if containers.PLAIN.fullmatch(one.name)][:4]:
            buttons[f"stop-{len(buttons)}"] = f"Stop {one.name}"[:48]
            self._closing[f"stop-{len(buttons) - 1}"] = one.name
        if len(running) < len(found):
            buttons["prune"] = "Delete the stopped ones"
        if buttons:
            story.actions("do", "What can be done", buttons, prompt="I ask before each, with the command.", slot="secondary_right")
        self.show(story)
        self.hud.say(f"{len(running) or 'None'} of {len(found)} {'runs' if len(running) == 1 else 'run'}." + (f" {running[0].name} holds the most." if len(running) > 1 and running[0].held else ""))

    def pressed(self, message: dict) -> bool:
        pressed = str(message.get("action_id") or "")
        if pressed == "fine":
            self._accept()
            self.take_back("edges")
        elif pressed == "prune":
            self._through_hand(lambda: "docker container prune --force", "The stopped containers are gone", "containers")
        elif pressed in self._closing and pressed.startswith("stop-"):
            name = self._closing[pressed]
            self._through_hand(lambda: f"docker stop {name}", f"{name} is stopped", "containers")
        elif pressed in self._closing:
            self._close(self._closing[pressed])
        return True

    def _close(self, name: str) -> None:
        programs = self.unusual.programs

        def command() -> str:
            if sys.platform == "win32":
                return f'taskkill /IM "{name}.exe"'     # without /F: it may still ask to save
            self._all_programs()                    # the numbers as they are now
            numbers = programs.roots(name)[:20]
            return f"kill {' '.join(map(str, numbers))}" if numbers else ""

        def gone() -> str:
            for _ in range(10):
                time.sleep(0.5)
                self._all_programs()
                if name not in programs.table:
                    return f"{called(name)} is closed."
            return f"{called(name)} was asked to close and is still there. It may be waiting for you to save something."
        self._through_hand(command, gone, "program")

    def _through_hand(self, command: Any, done: Any, window: str) -> None:
        """A command that changes something: the operator judges it, shows it as it is and asks. Only then it runs."""
        def run() -> str:
            hand = self.hud.operator
            asked = command()
            if not asked:
                return "It is not running any more."
            hand.begin()
            try:
                went = hand.run(asked, intent="a button on the window about this computer")
            except Stopped:
                return "Stopped."
            if went.result == "refused":
                return re.split(r"(?<=[.!?])\s", went.text.strip(), maxsplit=1)[0][:200] if "said no" not in went.text else "All right, I leave it."
            if not went.ok:
                return f"That did not work: {(went.text.splitlines()[1:2] or [went.text])[0][:160]}"
            return done() if callable(done) else f"{done}."

        def told(said: Optional[str]) -> None:
            self.hud.say(said or "That did not work.")
            if said and window == "containers" and said.endswith((" is stopped.", " are gone.")):
                self.work(containers.read, lambda found: found and self._show_containers(found))
            elif said and said.endswith(" is closed."):
                self.take_back(window)
        self.work(run, told)
