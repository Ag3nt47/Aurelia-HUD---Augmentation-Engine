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
import sys


def watch() -> None:
    if sys.stderr is None:              # started without a console and with nowhere to write
        return
    try:
        faulthandler.enable(all_threads=False)
    except (OSError, ValueError, RuntimeError, AttributeError):
        pass
