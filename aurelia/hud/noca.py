"""NVIDIA NOCA from the HUD: a task is proposed on a card, started on a yes, watched, and stopped on a word.

NOCA is a separate program with its own model, its own sandbox and its own questions for each tool it uses.
Aurelia hands it a task and shows what it reports. The rules of ``aurelia.providers.noca`` hold here too:

* a task starts only when a person has said yes to this exact text, for this sandbox and this task;
* what NOCA reports is shown as text. It is never spoken as an instruction, never given to a model as one,
  and never counts as an approval of anything;
* NOCA's own prompts stay on, and a version that was not checked is refused.
"""

from __future__ import annotations

import logging
import re
import secrets
import threading
import time
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QSettings, QTimer, Signal

from .. import quiet
from ..control.operator import Ask
from ..mind.commands import Command
from ..providers import noca as provider

log = logging.getLogger("aurelia.hud")
EVERY_MS = 6000                 # how often a running task is asked how it is doing
LONGEST_S = 45 * 60             # and for how long at most
_OVER = re.compile(r"complete|done|succe|finish|fail|error|stop|cancel|abort|timed? ?out", re.IGNORECASE)
_FAILED = re.compile(r"fail|error|abort|timed? ?out", re.IGNORECASE)


def state_of(data: Any) -> str:
    """What a status report says the task's state is, wherever in it that stands. Empty when it does not say."""
    if isinstance(data, dict):
        for key in ("status", "state", "phase"):
            if isinstance(data.get(key), str):
                return data[key][:40]
        for value in data.values():
            if found := state_of(value):
                return found
    if isinstance(data, list):
        for value in data[:20]:
            if found := state_of(value):
                return found
    return ""


class Noca(QObject):
    """``handle`` is the provider's, so that tests need no NOCA."""

    _replied = Signal(object, object, object)

    def __init__(self, host: Any, handle: Callable[[dict], dict] = provider.handle, settings: Optional[Any] = None) -> None:
        super().__init__(host)
        self.host, self._handle = host, handle
        self._settings = settings if settings is not None else QSettings()
        self.task: Optional[dict] = None            # the task that runs: sandbox, its id, when it began
        self.proposed: Optional[dict] = None        # the one on the card
        self._replied.connect(self._on_reply)
        self._watch = QTimer(self)
        self._watch.setInterval(EVERY_MS)
        self._watch.timeout.connect(self._how_is_it)
        self._asking = False

    # -- words
    @property
    def sandbox(self) -> str:
        name = str(self._settings.value("noca_sandbox", "") or "")
        return name if provider.TARGET.fullmatch(name) else ""

    def obey(self, order: Command) -> bool:
        if order.name == "noca_health":
            self._ask({"operation": "health"}, self._health)
        elif order.name == "noca_sandbox":
            name = order.text.strip().lower()
            if not provider.TARGET.fullmatch(name):
                self.host.say("That is no name a NOCA sandbox can have: small letters, digits and hyphens.")
                return True
            self._settings.setValue("noca_sandbox", name)
            self.host.say(f"NOCA tasks go to the sandbox {name}.")
        elif order.name == "noca_task":
            self.propose(order.text)
        elif order.name == "noca_stop":
            self.stop()
        elif order.name == "noca_status":
            if self.task is None:
                self.host.say("NOCA has no task from me.")
            else:
                self._how_is_it(told=True)
        else:
            return False
        return True

    # -- a task
    def propose(self, query: str) -> None:
        query = " ".join(query.split())
        if not self.sandbox:
            self.host.say("Tell me the NOCA sandbox first. Say: NOCA sandbox, and its name.")
            return
        if self.task is not None:
            self.host.say("NOCA is on a task from me already. Say stop NOCA to end that one first.")
            return
        request = {"operation": "propose", "target": self.sandbox, "task_id": f"aurelia-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}", "query": query}
        try:
            proposal = self._handle(request)
        except provider.ProviderError as error:
            self.host.say(f"NOCA cannot be given that: {error}")
            return
        self.proposed = {**request, "approval": proposal["approval"]}
        ask = Ask(-int(time.time() * 1000) % 10**9, f"Hand this task to NVIDIA NOCA, in the sandbox {self.sandbox}", "high", "another program will work a computer with its own model",
                  proposal["query"], ("NOCA is a separate program. It decides its own steps and asks its own question before each tool: answer those in NOCA.",
                                      f"Your yes covers this text, this sandbox and this task, and nothing else. Approval {proposal['approval'][:16]}."),
                  "say: stop NOCA", proposal["approval"], False)
        self.host._on_question(ask, self._answered)

    def _answered(self, given: str) -> None:
        proposed, self.proposed = self.proposed, None
        if proposed is None:
            return
        if given != "once":
            self.host.say("NOCA was not given the task.")
            return
        self.host.say("Handing it to NOCA.")
        self._ask({**proposed, "operation": "start"}, self._started)

    def stop(self) -> None:
        if self.task is None:
            self.host.say("NOCA has no task from me to stop.")
            return
        self._watch.stop()
        self._ask({"operation": "stop", "target": self.task["target"], "task_id": self.task["task_id"]}, self._stopped)

    # -- asking NOCA, off the drawing thread
    def _ask(self, request: dict, then: Callable[[dict, dict], None]) -> None:
        def work() -> None:
            operation = request.get("operation")
            try:
                reply = {"ok": True, "operation": operation, "data": self._handle(request)}
            except provider.ProviderError as error:
                reply = {"ok": False, "operation": operation, "error": {"code": error.code, "message": str(error)}}
            except Exception as error:      # whatever it is, it must not end in silence
                log.warning("NOCA could not be asked: %s", error)
                reply = {"ok": False, "operation": operation, "error": {"code": "failed", "message": str(error)[:300]}}
            self._replied.emit(request, reply, then)
        quiet.start(threading.Thread(target=work, name="aurelia-noca", daemon=True))

    def _on_reply(self, request: dict, reply: dict, then: Callable[[dict, dict], None]) -> None:
        self.host.research.record.add("noca", operation=request.get("operation"), target=request.get("target"), task=request.get("task_id"), ok=reply["ok"],
                                      error=(reply.get("error") or {}).get("code", ""))
        then(request, reply)

    def _show(self, request: dict, reply: dict) -> None:
        """What NOCA reported, as it is and marked as not checked: a window to read, with nothing in it to press."""
        try:
            self.host.manager.handle({**provider.scene_for(request, reply), "provider": "nvidia-noca"}, narrate=False)
        except Exception as error:
            log.warning("NOCA's report could not be shown: %s", error)

    def _health(self, request: dict, reply: dict) -> None:
        if not reply["ok"]:
            missing = reply["error"]["code"] in ("not_installed", "not_runnable", "not_found")
            self.host.say("NOCA is not installed on this computer. It is a separate program by NVIDIA; the guide says how to set it up." if missing else f"NOCA did not answer: {reply['error']['message']}")
            return
        data = reply["data"]
        self.host.say(f"NOCA {data['version']} is here" + (f", and tasks go to the sandbox {self.sandbox}." if data["supported"] and self.sandbox else
                                                           ". Tell me its sandbox: say NOCA sandbox, and the name." if data["supported"] else ", but that version has not been checked with me, so I will not hand it tasks."))

    def _started(self, request: dict, reply: dict) -> None:
        self._show(request, reply)
        if not reply["ok"]:
            self.host.say(f"NOCA did not take the task: {reply['error']['message']}")
            return
        self.task = {"target": request["target"], "task_id": request["task_id"], "began": time.monotonic(), "state": ""}
        self._watch.start()
        self.host.say("NOCA has the task. I am watching it; its own questions come up in NOCA.")

    def _how_is_it(self, told: bool = False) -> None:
        task = self.task
        if task is None or self._asking:
            return
        if time.monotonic() - task["began"] > LONGEST_S:
            self._watch.stop()
            self.task = None
            self.host.say("I have stopped watching the NOCA task: it runs longer than I wait. Ask NOCA itself how it stands.")
            return
        self._asking = True
        self._ask({"operation": "status", "target": task["target"], "task_id": task["task_id"]}, lambda request, reply: self._status(request, reply, told))

    def _status(self, request: dict, reply: dict, told: bool) -> None:
        self._asking = False
        task = self.task
        if task is None or request.get("task_id") != task["task_id"]:
            return
        state = state_of(reply["data"].get("noca")) if reply["ok"] else ""
        if reply["ok"] and (state != task["state"] or told):
            self._show(request, reply)
        task["state"] = state or task["state"]
        if reply["ok"] and state and _OVER.search(state):
            self._watch.stop()
            self.task = None
            # What it reports is read by the person, not said as fact and not acted on.
            self.host.say("NOCA reports that the task failed. Its report is on screen." if _FAILED.search(state) else "NOCA reports that the task is over. Its report is on screen; I have not acted on it.")
            self._ask({"operation": "result", "target": task["target"], "task_id": task["task_id"]}, lambda request, reply: self._show(request, reply))
        elif told:
            self.host.say(f"NOCA says: {state}." if state and re.fullmatch(r"[\w -]{1,40}", state) else "NOCA is still on it. What it reports is on screen." if reply["ok"] else f"NOCA did not answer: {reply['error']['message']}")

    def _stopped(self, request: dict, reply: dict) -> None:
        self._show(request, reply)
        if reply["ok"]:
            self.task = None
            self.host.say("NOCA was told to stop.")
        else:
            self._watch.start()
            self.host.say(f"NOCA could not be stopped from here: {reply['error']['message']} Stop it in NOCA.")
