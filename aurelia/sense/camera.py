"""The camera, in a process of its own that is there only while she is asked to look for hands.

A picture lives in this process, for as long as it takes to find the hands in it, and is then gone: it is not kept, not
written down and not handed on. What goes over the pipe to the HUD is what a hand did ("took hold", "moved to") and nothing
to see. The camera is let go, and its light goes out, whenever she is not to look; and when the HUD ends, however it ends.

It looks twice a second for a hand, and about fifteen times a second while one is there.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .. import faults
from ..child import Child, Pipe
from ..mind.gestures import Gestures

log = logging.getLogger("aurelia.sense")

WIDE, TALL = 640, 480
IDLE_S, BUSY_S = 0.5, 1 / 15
STAYS_S = 1.2                   # so long after the last hand it still looks quickly
BLIND = 12                      # this many pictures in a row that do not come, and the camera is gone


class Looking:
    """Reads the camera and tells ``send`` what the hands do. ``opened`` gives a camera, or None when there is none to be had."""

    def __init__(self, opened: Callable[[], Any], hands: Any, send: Callable[[tuple], None], clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], Any] = time.sleep) -> None:
        self._opened, self._hands, self._send, self._clock, self._sleep = opened, hands, send, clock, sleep
        self.camera: Any = None
        self.gestures = Gestures()
        self._look = self._seen = -1e9
        self._blind = 0
        self._told: Any = None

    def on(self) -> bool:
        self._send(("camera", "trying"))        # each time, so that the mark stands before the camera is on
        self._sleep(0.15)                       # and has the time to be drawn
        self.camera = self._opened()
        self._send(("camera", "on" if self.camera is not None else "none"))
        self._blind = 0
        return self.camera is not None

    def off(self) -> None:
        """The camera is let go, and what was known of the hands with it."""
        if self.camera is not None:
            self.camera.release()
            self.camera = None
        self._hands.forget()
        self.gestures = Gestures()
        self._look = self._seen = -1e9
        self._told = None

    def step(self) -> bool:
        """One picture. The camera's own pace is the clock; most pictures are passed over unread. False: the camera has gone."""
        if not self.camera.grab():
            self._blind += 1
            self._sleep(0.1)
            return self._blind < BLIND
        now = self._clock()
        if now - self._look < (BUSY_S if now - self._seen < STAYS_S else IDLE_S) - 0.012:     # a little early is better than a whole picture late
            self._sleep(0.002)              # a camera that does not wait for its next picture must not turn this into a race
            return True
        fine, picture = self.camera.retrieve()
        if not fine or picture is None:
            self._blind += 1
            return self._blind < BLIND
        self._blind, self._look = 0, now
        hands = self._hands.find(picture)
        tall = picture.shape[0] / picture.shape[1]
        del picture
        if hands:
            self._seen = now
        elif not self.gestures.busy and self._told is None:
            return True
        did = self.gestures.see(now, [hand.points for hand in hands], tall)
        state = self.gestures.state
        if did or state != self._told:
            self._send(("hands", state, did))
        self._told = state if hands or self.gestures.busy else None
        return True


def open_camera(which: str) -> Any:
    """The camera with this number, small and slow; or a film, for trying it out. None when it cannot be had."""
    import cv2
    cv2.setNumThreads(1)
    try:
        cv2.setLogLevel(1)
    except AttributeError:
        pass
    if not which.isdigit():
        camera = cv2.VideoCapture(which)
    else:
        # Windows' older way in opens at once; the newer one can take half a minute with some cameras.
        camera = cv2.VideoCapture(int(which), cv2.CAP_DSHOW) if sys.platform == "win32" else cv2.VideoCapture(int(which))
    if not camera.isOpened():
        camera.release()
        return None
    if which.isdigit():
        for what, value in ((cv2.CAP_PROP_FRAME_WIDTH, WIDE), (cv2.CAP_PROP_FRAME_HEIGHT, TALL), (cv2.CAP_PROP_FPS, 15), (cv2.CAP_PROP_BUFFERSIZE, 1)):
            camera.set(what, value)
    return camera


class Watching:
    """The HUD's end of it: while this is there, the camera is looked for or on. ``told`` is called on a thread of its own
    with ("camera", "trying", "on", "none", "unready", "lost" or, once all is over, "gone") and ("hands", how it looks, what was done)."""

    def __init__(self, folder: Path, told: Callable[[tuple], None], which: str = "0") -> None:
        self._told = told
        self._child = Child("aurelia.sense.camera", (str(folder), which), told, on_lost=lambda: told(("camera", "lost")))

    @property
    def alive(self) -> bool:
        return self._child.alive

    def start(self) -> None:
        self._child.start()

    def stop(self) -> None:
        """Lets it end by itself, which gives the camera back properly, and says when it is gone. Does not wait here."""
        def end() -> None:
            self._child.close()
            self._told(("camera", "gone"))
        threading.Thread(target=end, name="aurelia-camera-off", daemon=True).start()


def look(opened: Callable[[], Any], hands: Any, send: Callable[[tuple], None], over: threading.Event, waits: tuple[float, ...] = (2.0, 4.0, 8.0, 20.0)) -> None:
    """Until it is over. A camera that is not to be had, or is pulled out, is tried again: soon at first, then without haste."""
    looking, tried = Looking(opened, hands, send), 0
    while not over.is_set():
        if looking.on():
            tried = 0
            try:
                while not over.is_set() and looking.step():
                    pass
            finally:
                looking.off()
            if over.is_set():
                return
            send(("camera", "none"))
        over.wait(waits[min(tried, len(waits) - 1)])
        tried += 1


def main(argv: list[str]) -> None:
    pipe = Pipe()
    faults.watch()
    logging.basicConfig(level=logging.WARNING, format="aurelia-camera: %(message)s")
    folder, which = Path(argv[0]), argv[1]
    over = threading.Event()

    def work() -> None:
        try:
            import cv2  # noqa: F401 - known now, and not only once the camera is wanted

            from .hands import Hands
            hands = Hands.open(folder)
        except Exception as error:              # a package or the networks are not there, or are not what they should be
            log.warning("Hands cannot be looked for: %s", error)
            pipe.send(("camera", "unready"))
            return
        look(lambda: open_camera(which), hands, pipe.send, over)

    looker = threading.Thread(target=work, name="camera")
    looker.start()
    while pipe.receive() is not None:           # nothing is sent: that the pipe is there says "go on"
        pass
    over.set()
    looker.join(2.0)                            # a camera that hangs is let go by the end of the process
    os._exit(0)


if __name__ == "__main__":
    main(sys.argv[1:])
