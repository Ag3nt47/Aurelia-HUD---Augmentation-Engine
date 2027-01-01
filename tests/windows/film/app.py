"""The real app, for the film. Three things differ: her windows are let into the recording, what her voice says is
also written to files, and where her windows are is told to the one who moves the pointer."""

import json
import os
import sys
import time
from pathlib import Path

OUT = Path(os.environ["FILM_OUT"])

import numpy as np  # noqa: E402

import aurelia.reticle.window as window  # noqa: E402


def let_in(widget):
    """Into the recording. What she reads the video from is taken without her, as it is on a person's computer: see ``without_her``."""
    widget.kept_out = type(widget).__module__ == "aurelia.hud.follow"
    return False


window.keep_out_of_captures = let_in
import aurelia.hud.sweep  # noqa: E402
import aurelia.hud.visor  # noqa: E402
import aurelia.reticle.annotate  # noqa: E402

for module in (aurelia.reticle.annotate, aurelia.hud.visor, aurelia.hud.sweep):
    module.keep_out_of_captures = window.keep_out_of_captures

from aurelia.sense.screen import Eyes  # noqa: E402

_with_her = Eyes.quick


def without_her(self, box, careful_s=0.5):
    """The video as the browser draws it. Windows leaves her boxes and labels out of every picture she takes; for the film they are let
    in, and then she read "SCAN" and "grey car" off the street."""
    left, top = max(self.origin[0], int(box[0])), max(self.origin[1], int(box[1]))
    right, bottom = min(self.origin[0] + self.size[0], int(box[0] + box[2])), min(self.origin[1] + self.size[1], int(box[1] + box[3]))
    if self._beneath is None or right <= left or bottom <= top:
        return _with_her(self, box, careful_s)
    fresh = np.zeros((bottom - top, right - left, 3), np.uint8)
    left_over = self._beneath.fill(fresh, left, top, np.ones(fresh.shape[:2], bool), sure=True)
    if left_over.mean() > 0.02:
        without_her.missed += 1
        if without_her.missed in (1, 10, 100):
            note(kind="not without her", times=without_her.missed, missing=round(float(left_over.mean()), 2))
        return _with_her(self, box, careful_s)
    without_her.worked += 1
    if without_her.worked in (1, 10, 100, 1000):
        note(kind="without her", times=without_her.worked)
    self.unseen = left_over
    return fresh, (left, top)


without_her.missed = without_her.worked = 0
Eyes.quick = without_her

from aurelia.mind import apart  # noqa: E402
from aurelia.mind.lettering import is_plate  # noqa: E402

if levels := os.environ.get("FILM_LEVELS"):         # only where it is measured how far behind the networks should stand
    apart.ON = levels != "here"
    if apart.ON:
        apart.LEVELS = {soon: int(level) for soon, level in zip((True, False), levels.split(","))}

from PySide6.QtCore import QTimer  # noqa: E402

import aurelia.mind.natural as natural  # noqa: E402

LOG = open(OUT / "voice.jsonl", "a", buffering=1, encoding="utf-8")


def note(**what):
    LOG.write(json.dumps({"t": time.time(), **what}, ensure_ascii=False) + "\n")


class FilmVoice(natural.NaturalVoice):
    """Her own voice, made as always. This computer has no loudspeaker, so it is timed instead of played."""

    count, _began, _made_so_far = 0, 0.0, 0
    file = None

    def speak(self, text, done, hold_ms=None):
        super().speak(text, done, hold_ms)
        note(kind="wanted", text=text)

    def _got(self, number, sound, last):
        if number != self._number:
            return
        self._late.stop()
        now = time.time()
        if self.file is None:
            FilmVoice.count += 1
            name = f"{FilmVoice.count:03}.pcm"
            self.file, self._began, self._made_so_far = open(OUT / name, "wb"), now, 0
            note(kind="clip", file=name, text=self._text)
        self.file.write(sound)
        self._made_so_far += len(sound)
        if last:
            self.file.close()
            self.file = None
            left = self._began + self._made_so_far / (2 * natural.RATE) - now
            QTimer.singleShot(max(0, int(left * 1000)) + 60, self, lambda: self._over(number))
        else:
            self._late.start(25000)

    def _over(self, number):
        if number == self._number and self._done:
            note(kind="free")
            done, self._done = self._done, None
            done()

    def stop(self):
        if self._done:
            note(kind="cut")
        if self.file:
            self.file.close()
            self.file = None
        super().stop()


natural.NaturalVoice = FilmVoice
import aurelia.hud.assistant as assistant  # noqa: E402

import logging  # noqa: E402

import cv2  # noqa: E402

import aurelia.mind.flight as flight  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")      # first come, first served: the app's own call changes nothing after this
logging.getLogger("aurelia.follow").setLevel(logging.DEBUG)
FILE, seen_flight = None, []
next_picture = flight.Flights.next


def saved(self, picture, at, still=()):
    """What she looks for a ball in, kept for a closer look at why she did not find it."""
    global FILE
    began = time.perf_counter()
    next_picture(self, picture, at, still)
    took = time.perf_counter() - began
    if len(seen_flight) < 900:
        small = cv2.resize(picture, (480, 270), interpolation=cv2.INTER_AREA)
        FILE = FILE or cv2.VideoWriter(str(OUT / "flight.avi"), cv2.VideoWriter_fourcc(*"XVID"), 15, (480, 270))
        FILE.write(small)
        best = self.best
        seen_flight.append((round(at, 3), round(took * 1000), len(self.paths), [[round(p.flight, 2), round(p.known, 2), round(p.clear, 2), len(p.points), round(p.points[-1][1]), round(p.points[-1][2])]
                            for p in sorted(self.paths, key=lambda p: -p.flight - p.known)[:3]], best and best.number))
        if len(seen_flight) % 50 == 0:
            (OUT / "flight.json").write_text(json.dumps(seen_flight), encoding="utf-8")
        if len(seen_flight) == 900:
            FILE.release()


flight.Flights.next = saved
STILL_S = 0.5


def watch_for_freezes(owner):
    """Whenever her own thread does nothing for half a second, what it is at just then goes into the log: a HUD that stands still."""
    import logging
    import threading
    import traceback
    from PySide6.QtCore import QTimer
    log, main, beat = logging.getLogger("aurelia.freeze"), threading.get_ident(), [time.monotonic()]
    timer = QTimer(owner)
    timer.timeout.connect(lambda: beat.__setitem__(0, time.monotonic()))
    timer.start(50)

    def watch():
        while True:
            time.sleep(0.1)
            since = beat[0]
            if time.monotonic() - since < STILL_S:
                continue
            at = []
            while beat[0] == since:
                frame = sys._current_frames().get(main)
                if frame is not None and len(at) < 40:
                    at.append(" < ".join(f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in reversed(traceback.extract_stack(frame)[-6:])))
                time.sleep(0.25)
            most = max(set(at), key=at.count) if at else ""
            log.warning("STOOD STILL %.1f s, %d of %d times at: %s", beat[0] - since, at.count(most), len(at), most)
    threading.Thread(target=watch, name="freeze-watch", daemon=True).start()


begin = assistant.Assistant.start


def started(self, *a, **k):
    out = begin(self, *a, **k)
    watch_for_freezes(self)
    self._heard.connect(lambda text, addressed: note(kind="heard", text=text, addressed=addressed))    # beside her own listener, never in its place

    def tell():
        try:
            at = {}
            for name, story in self.manager.stories.items():
                for part, frame in story.frames.items():
                    if frame.isVisible():
                        at[f"{name}/{part}"] = [*frame.geometry().getRect(), frame.windowTitle()]
                        for key, region in (getattr(frame.content, "regions", None) or {}).items():
                            spot = frame.content.mapToGlobal(region.center().toPoint())
                            at[f"{name}/{part}#{key}"] = [spot.x(), spot.y()]
            # Which of her buttons was pressed, by its window: a press that arrived shows here.
            at["chosen"] = {f"{name}/{part}": frame.content.chosen for name, story in self.manager.stories.items() for part, frame in story.frames.items() if getattr(frame.content, "chosen", None)}
            at["bar"] = bool(self.bar.isVisible() and self.bar.isActiveWindow())
            at["to_read"] = self.research.sightings.unseen
            board = getattr(self.features.all.get("report"), "board", None)
            at["board"] = [*board.geometry().getRect()] if board is not None and board.isVisible() else None
            look = self.research.scholar.look
            at["box"] = [list(r) for r in self.research.rows()] if look else None
            at["state"] = look.state if look else ""
            at["squares"] = [[*rect, tone] for rect, tone in self.research.squares] if look else []
            at["hands"], at["hand went"] = HANDS
            follower = self.research.follower
            at["following"] = len(follower.tracker.shown) + bool(follower.ball) if follower.area else 0
            at["hands_off"], at["thing"] = bool(self.research.hands_off), self.research.ambient.thing
            up, area = 1 / (follower._scale or 1), follower.area
            at["things"] = [[follower.words(t), float(area[0] + (t.box[0] + t.box[2] / 2) * up), float(area[1] + (t.box[1] + t.box[3] / 2) * up), float(t.box[2] * up), t.number == follower.tracker.locked] for t in list(follower.tracker.shown)] if area else []
            # The signs and plates she carries along in a video: what each says, where it is on the screen, and whether she is on it.
            at["signs"] = [[one.kind, one.text, *(float(v) for v in follower.sign_box(one.key)), bool(one.held), one.note] for one in list(follower.finds.shown) if follower.sign_box(one.key)] if area else []
            at["plates"] = len(getattr(follower, "plates", ()) or ()) if area else 0
            targeting = getattr(follower, "targeting", None)
            at["boxes"] = [[one.state, "" if one.plate or is_plate(one.text) else one.text[:60], *(round(float(area[i % 2] * (i < 2) + v * up)) for i, v in enumerate(one.box))] for one in targeting.targets.boards()] if area and targeting else []
            if at["boxes"] and time.monotonic() - getattr(self, "_film_boxes", 0.0) > 1.0:          # for counting afterwards what had a box, and when
                self._film_boxes = time.monotonic()
                note(kind="boxes", boxes=at["boxes"], looks=targeting.looks, reads=targeting.reads)
            if at["plates"] != getattr(self, "_film_plates", 0):
                self._film_plates = at["plates"]
                note(kind="plates marked", count=at["plates"], on=[t[0] for t in at["things"]][:8])
            # Where on the screen each detail is that she found, by its name.
            at["details"] = {d.name: [d.rect[0] + d.rect[2] / 2, d.rect[1] + d.rect[3] / 2] for d in ((look.whole or look).details if look else [])}
            # What changed, for the one who cuts the film: waiting is shown faster, and what comes up is not.
            now = {k for k, v in at.items() if "/" in k and "#" not in k}
            state = (at["state"], look.name if look else "", len(at["box"] or ()), len(at["details"]))
            if now - self._film_had or state != self._film_state:
                note(kind="shown", new=sorted(now - self._film_had), state=state)
            self._film_had, self._film_state = now, state
            line = OUT / "say.txt"
            if line.is_file():                  # a line that leads on to the next part of the film
                words = line.read_text(encoding="utf-8")
                line.unlink()
                note(kind="handed", text=words)
                self.clear_windows() if words == "clear" else self.say(words)
            line = OUT / "ear.txt"
            if line.is_file() and LINE:
                name, _, words = line.read_text(encoding="utf-8").partition("\t")
                line.unlink()
                note(kind="asked", file=name, text=words)
                LINE[0].say(name)
            part = OUT / "where.new"
            part.write_text(json.dumps(at, default=float), encoding="utf-8")
            for _ in range(20):                 # the other one may be reading it this moment
                try:
                    os.replace(part, OUT / "where.json")
                    break
                except PermissionError:
                    time.sleep(0.005)
        except (RuntimeError, OSError, AttributeError) as error:
            note(kind="tell", error=repr(error))
    self.sounds.played = lambda name: note(kind="sound", name=name)
    add = self.research.record.add

    def added(kind, **more):
        if kind == "by hand":
            HANDS[0] += 1
            HANDS[1] = bool(more.get("went"))
        return add(kind, **more)
    self.research.record.add = added
    self._film, self._film_had, self._film_state = QTimer(), set(), None
    self._film.timeout.connect(tell)
    self._film.start(200)
    return out


# -- the narrator talks to her: the sound goes the way the microphone's would, into her own listener
RATE_IN = 16000


class Line:
    """In place of a microphone, which this computer does not have. A quiet room, and in it now and then a voice."""

    def __init__(self, take):
        self.take, self.sound = take, b""
        LINE.append(self)

    def open(self):
        import threading
        threading.Thread(target=self._room, daemon=True).start()

    def close(self):
        pass

    def say(self, name):
        import numpy as np
        said = np.fromfile(OUT / name, "<i2").astype(np.float32)
        count = int(len(said) * RATE_IN / natural.RATE)
        smooth = np.convolve(said, [0.25, 0.5, 0.25], "same")
        self.sound = np.interp(np.arange(count) * natural.RATE / RATE_IN, np.arange(len(said)), smooth).astype("<i2").tobytes()

    def _room(self):
        import numpy as np
        size, due = RATE_IN // 10, time.monotonic()
        while True:
            piece, self.sound = self.sound[:2 * size], self.sound[2 * size:]
            hiss = np.random.default_rng().normal(0, 14, size)
            hiss[:len(piece) // 2] += np.frombuffer(piece, "<i2")
            self.take(np.clip(hiss, -32768, 32767).astype("<i2").tobytes())
            due += 0.1
            time.sleep(max(0.0, due - time.monotonic()))


LINE = []
if os.environ.get("FILM_EAR"):
    assistant.Microphone = Line

HANDS = [0, True]                       # steps her hands have finished, and whether the last one was done
assistant.Assistant.start = started
from aurelia.spatial.__main__ import main  # noqa: E402

sys.exit(main(["--assistant", *sys.argv[1:]]))
