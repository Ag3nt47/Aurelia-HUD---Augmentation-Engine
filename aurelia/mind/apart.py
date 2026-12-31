"""Networks that run on the processor, in processes of their own, on Windows.

Python lets one thread go on at a time. A thread put behind other programs, so that a video keeps playing smoothly, can be stopped
by Windows with that turn in its hand, and all of Aurelia waits for it: her drawing stood still for 5 and for 10 seconds in a
measurement (tests/windows/film/stalls.py). With the thread left level there was no such wait, but a third of the processor
was gone for the other programs. In a process of its own a network can stay behind them and hold nobody up.

There are two: one for what is waited for in the same moment, one for all else, so that neither waits for the other. Each starts
with its first network and ends with its last, and its memory goes back with it.
"""

from __future__ import annotations

import itertools
import logging
import os
import sys
import threading
import weakref
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Optional

from .. import quiet
from ..child import Child, Pipe

log = logging.getLogger("aurelia.mind")
ON = sys.platform == "win32"            # elsewhere a thread cannot be put behind the others like this in the first place
#: How far each process stands behind, all of its threads alike: none of them can hold up another. The processes themselves are below
#: normal already. One step further back for the reader kept a playing video no smoother (its longest gap was 64 ms either way, as without
#: her), and she read less than half as many pictures.
LEVELS = {True: 0, False: 0}
OPEN_S, RUN_S = 90.0, 300.0             # longer than this no answer comes any more


class Gone(RuntimeError):
    """The process ended while it was asked. What took it down is not tried again in the HUD's own."""


class _House:
    """One of the two processes, and who waits for an answer from it."""

    def __init__(self, soon: bool) -> None:
        self.soon, self._numbers = soon, itertools.count(1)
        self._child: Optional[Child] = None
        self._lock = threading.Lock()
        self._waiting: dict[int, Future] = {}
        self.living: set[int] = set()           # the networks that are open there
        self.turn = 0                           # how many times it has been started: a network opened before that is not there any more

    def number(self) -> int:
        return next(self._numbers)

    def ask(self, what: str, *with_it: Any, patience: float) -> Any:
        number, answer = self.number(), Future()        # type: ignore[var-annotated]
        with self._lock:
            if self._child is None:
                self._child = Child("aurelia.mind.apart", (str(LEVELS[self.soon]),), self._came, self._ended, self._ended)
                self._child.start()
                self.turn += 1
            child = self._child
            self._waiting[number] = answer
        try:
            if not child.send((what, number, *with_it)):
                raise Gone("it is not there")
            return answer.result(patience)
        finally:
            self._waiting.pop(number, None)

    def _came(self, message: Any) -> None:
        number, good, what = message
        waiting = self._waiting.get(number)
        if waiting is None or waiting.done():
            return
        if good:
            waiting.set_result(what)
        else:
            waiting.set_exception(RuntimeError(what))

    def _ended(self) -> None:
        self.turn += 1
        self.living.clear()
        for waiting in list(self._waiting.values()):
            if not waiting.done():
                waiting.set_exception(Gone("it ended"))

    def let_go(self, network: int) -> None:
        """One network less. With the last one the process ends. Never waited for."""
        def work() -> None:
            with self._lock:
                self.living.discard(network)
                child = self._child
                if child is None:
                    return
                if self.living or self._waiting:
                    child.send(("close", 0, network))
                    return
                self._child = None
            child.close()
        quiet.start(threading.Thread(target=work, name="aurelia-apart-end", daemon=True))


_houses = {soon: _House(soon) for soon in (True, False)}


class Apart:
    """Looks like a session of the library: ``run`` and ``get_inputs``."""

    def __init__(self, path: Path, threads: int, soon: bool, quick: bool, make: Callable[[], Any]) -> None:
        self._how, self._make = (str(path), threads, quick), make
        self._house, self._lock = _houses[soon], threading.Lock()
        self._here: Optional[Any] = None        # in the HUD's own process, where there can be no other
        self._number, self._turn, self._inputs = 0, -1, []
        self._finalizer: Optional[Any] = None
        self._open()

    def _open(self) -> None:
        number = self._house.number()
        try:
            self._house.living.add(number)
            self._inputs = [_Named(name) for name in self._house.ask("open", number, *self._how, patience=OPEN_S)]
            self._house.living.add(number)
            self._number, self._turn = number, self._house.turn
            if self._finalizer is not None:
                self._finalizer.detach()
            self._finalizer = weakref.finalize(self, self._house.let_go, number)
            self._finalizer.atexit = False
        except Exception as error:
            log.warning("%s runs in the HUD's own process: %s", Path(self._how[0]).name, str(error)[:200] or type(error).__name__)
            self._house.let_go(number)
            self._here = self._make()

    def get_inputs(self) -> list[Any]:
        return self._here.get_inputs() if self._here is not None else self._inputs

    def run(self, wanted: Optional[list[str]], given: dict[str, Any]) -> list[Any]:
        if self._here is None and self._turn != self._house.turn:
            with self._lock:
                if self._here is None and self._turn != self._house.turn:
                    self._open()                # the process was started again
        if self._here is not None:
            return self._here.run(wanted, given)
        return self._house.ask("run", self._number, wanted, given, patience=RUN_S)


class _Named:
    def __init__(self, name: str) -> None:
        self.name = name


def session(path: Path, threads: int, soon: bool, make: Callable[[], Any], quick: bool = False) -> Any:
    """The network in that file, in a process of its own where that is of use, else as ``make`` makes it here."""
    return Apart(path, threads, soon, quick, make) if ON else make()


def load(path: str, threads: int, quick: bool, level: int = quiet.LOWEST) -> Any:
    """The network itself. ``quick``: a large one that is read in often. Measured: 620 MB held and 1.1 s to read without these two
    settings, 400 MB and 0.5 s with; a look takes the same."""
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = threads
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")     # an idle core stays idle
    options.log_severity_level = 3
    if quick:
        options.add_session_config_entry("session.disable_prepacking", "1")
        options.graph_optimization_level = onnxruntime.GraphOptimizationLevel.ORT_ENABLE_BASIC
    # The version that comes with the graphics card (1.24) fails over this one step on half-precision models, and reads them without it.
    return quiet.workers(lambda: onnxruntime.InferenceSession(path, options, providers=["CPUExecutionProvider"], disabled_optimizers=["SimplifiedLayerNormFusion"]), level)


# -- in the process itself ------------------------------------------------------------------------------------------------
def main(level: int) -> None:
    from ..hud import priority
    pipe = Pipe()
    priority.take("apart")
    quiet.mine(level)
    held: dict[int, Any] = {}
    reading = threading.Lock()

    def answer(what: str, number: int, *with_it: Any) -> None:
        quiet.mine(level)
        try:
            if what == "open":
                network, path, threads, quick = with_it
                with reading:
                    held[network] = load(path, threads, quick, level)
                pipe.send((number, True, [one.name for one in held[network].get_inputs()]))
            elif what == "run":
                network, wanted, given = with_it
                pipe.send((number, True, held[network].run(wanted, given)))
        except Exception as error:              # whatever the library says
            pipe.send((number, False, f"{type(error).__name__}: {error}"))

    with ThreadPoolExecutor(6) as at_work:
        while (message := pipe.receive()) is not None:
            if message[0] == "close":
                held.pop(message[2], None)
                quiet.give_back()
            else:
                at_work.submit(answer, *message)
        os._exit(0)                             # the HUD has gone, or needs it no more: nobody waits for what is under way


if __name__ == "__main__":
    main(int(sys.argv[1]))
