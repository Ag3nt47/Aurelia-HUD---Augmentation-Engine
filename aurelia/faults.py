"""Where she was when she fell over, written into what she writes.

Windows has "exceptions" that are no faults. A call to another program that is refused while a message is being
answered is one: it is raised, caught a few lines further on, and the call returns an error. Python's fault handler
hears of each of these before anyone has dealt with it, takes it for the end and writes the stacks down. To write
down the stacks of the other threads it reads what they are changing at that moment, and that is a fault of its
own, a real one: she fell over from the note-taking. So only the thread it happened in is written, which is safe,
and is the one that tells where she was.
"""

from __future__ import annotations

import faulthandler
import os
import sys

#: With AURELIA_NOTE_MEMORY set she writes down what her memory went to as she starts: for finding out, not for every day.
NOTE = bool(os.environ.get("AURELIA_NOTE_MEMORY"))
_noted = [0.0]


def held(stage: str, least: float = 4.0) -> None:
    """A line when her own memory has grown by ``least`` MB since the last line, with what was being made."""
    if not NOTE or sys.stderr is None:
        return
    try:
        import psutil
        info = psutil.Process().memory_info()
        own = getattr(info, "private", info.rss) / 1e6      # on Windows what is hers alone; elsewhere what she holds
    except Exception:
        return
    if stage.endswith("of running"):
        largest()
    if abs(own - _noted[0]) >= least:
        print(f"memory: {own:.0f} MB, {own - _noted[0]:+.0f} with {stage}", file=sys.stderr, flush=True)
        _noted[0] = own


def watch() -> None:
    if sys.stderr is None:              # started without a console and with nowhere to write
        return
    try:
        faulthandler.enable(all_threads=False)
    except (OSError, ValueError, RuntimeError, AttributeError):
        pass


def largest(most: int = 14) -> None:
    """Started with ``-X tracemalloc``: where the most of what Python itself holds was asked for."""
    import tracemalloc
    if not tracemalloc.is_tracing():
        return
    taken = tracemalloc.take_snapshot().statistics("traceback")
    print(f"memory: Python holds {sum(s.size for s in taken) / 1e6:.0f} MB in all; the largest:", file=sys.stderr)
    for stat in taken[:most]:
        frames = [f"{frame.filename.replace(os.sep, '/').rsplit('/', 2)[-2]}/{frame.filename.replace(os.sep, '/').rsplit('/', 1)[-1]}:{frame.lineno}" for frame in stat.traceback[-5:]]
        print(f"memory:   {stat.size / 1e6:6.1f} MB in {stat.count} pieces  {' < '.join(reversed(frames))}", file=sys.stderr)
    sys.stderr.flush()
