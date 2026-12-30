"""The thread that keeps working out what the pointer means, and what changed on the screen.

It asks the cheapest finder first. Accessibility is asked while the pointer moves; the picture is
searched for shapes only where accessibility has nothing small to offer; text is read off the
pixels only once the pointer rests. When a pass takes long the next one waits longer, so on a
slow or busy computer the reticle gets a little later and the computer never gets stuck.

At rest it looks again only where something changed: a small copy of the window in question is
compared twice a second or so, which costs far less than asking an app the same thing over.
"""

from __future__ import annotations

import logging
import os
import threading
import time
import zlib
from dataclasses import dataclass, replace
from typing import Any, Callable, Iterable, Optional

from .motion import EACH_S, LOOKS, STILL_S as OVER_S, Motion, frame_of, same_place
from .person import open_person
from .privacy import Privacy, redact
from .profile import Profile
from .shapes import WordReader, find_shapes, like_a_photo, region_at, set_threads, thing_at, photo_at
from .snap import Snapper, Target, distance, overlap

log = logging.getLogger("aurelia.sense")
REST_MS = 110
STILL_S = 0.025          # no movement for this long: the pointer has stopped
READ_GRID = 48           # the piece of screen read for words starts on such a line, so a pointer that drifts a little reads nothing anew
AGAIN_MS = 3000          # looked at again after this long though nothing seemed to change
BLIND_AGAIN_MS = 700     # the same where the screen cannot be captured, so no change is seen
STARE_S = 4.0           # not more often than this
KEYS_MS = 160            # how often the keyboard's place is asked for while keys are being used
AWAY_S = 60.0            # nobody has touched anything for this long
GONE_FOR_S = 0.5                # so long another picture is seen in its place before the one that was looked at counts as gone
HANDS_OFF_S = 3.0        # nobody has moved the pointer for this long: a video that plays anywhere on the screen is found too
SMALL_KINDS = {"word", "link", "control", "image", "shape", "line"}
NOTHING_GIVEN: tuple = ((0, 0, 0, 0), [])
CELLS = (24, 16)         # the small copy by which one picture is told from the next
LARGE = 90_000           # square pixels: something this big may hold more than its app says (a video, a game, a drawing)


@dataclass(frozen=True)
class Focus:
    """What the reticle is on. ``rungs`` runs from the smallest thing under it to the window."""

    target: Optional[Target]
    locked: bool = False
    pinned: bool = False
    rungs: tuple[Target, ...] = ()
    point: tuple[int, int] = (0, 0)
    at: float = 0.0
    keyboard: bool = False      # the keyboard led here, and the pointer is somewhere else
    gone: int = -1              # how often what was found in a picture went with it: another one is there now. Below zero: not known
    playing: Optional[tuple] = None     # a video that plays while nobody is at the pointer: its frame, window, app and process


def _why(what: str, *facts: Any) -> None:
    """For the one who looks into a fault: why a picture was taken to be gone. Said only where that was asked for."""
    if os.environ.get("AURELIA_SENSE_NOTES"):
        said = []
        for fact in facts:
            if isinstance(fact, tuple) and len(fact) == 2 and hasattr(fact[0], "shape"):
                said.append(f"free {fact[1].mean():.2f} mean {fact[0][fact[1]].mean() if fact[1].any() else 0:.0f}")
            else:
                said.append(repr(fact))
        log.warning("%s: %s", what, "; ".join(said))


def _tell(words: str, error: Exception) -> None:
    """There is no picture to be had while an admin prompt or the lock screen is up. That is no fault."""
    if type(error).__name__ == "ScreenShotError":
        log.info("%s: %s", words, error)
    else:
        log.exception(words)


def _photo_within(patch, corner, x: int, y: int, shapes) -> bool:
    """A small photo on plain ground: the piece of screen around the pointer is mostly that ground, and looks like no
    photo. The outline found at the pointer is asked by itself."""
    for shape in shapes:
        if shape is None or distance(shape.rect, x, y) > 0 or min(shape.rect[2:]) < 70:
            continue
        left, top = max(0, int(shape.rect[0]) - corner[0]), max(0, int(shape.rect[1]) - corner[1])
        piece = patch[top:top + int(shape.rect[3]), left:left + int(shape.rect[2])]
        if min(piece.shape[:2]) >= 48 and like_a_photo(piece):
            return True
    return False


class Watch:
    """``on_focus`` is called on this thread; a Qt signal carries it over."""

    def __init__(self, profile: Profile, *, on_focus: Callable[[Focus], None],
                 on_look: Callable = lambda number, look: None, on_ready: Callable[[str, str], None] = lambda words, names: None, own: Callable[[], Iterable[tuple[int, int, int, int]]] = tuple, privacy: Optional[Privacy] = None,
                 finder: Optional[Callable] = None, eyes: Optional[Callable] = None, reader: Optional[Callable] = None,
                 person: Optional[Callable] = None, own_pids: Iterable[int] = ()) -> None:
        self.profile, self._on_focus, self._own_pids = profile, on_focus, own_pids
        self._on_look, self._on_ready = on_look, on_ready
        self._looks: list[tuple] = []
        self._own, self.privacy = own, privacy or Privacy()
        self._make_finder, self._make_eyes, self._make_reader, self._make_person = finder, eyes, reader, person
        self.snapper = Snapper()
        self.paused = False
        self._anew = False
        self._point = (0, 0)
        self._moved_at = 0.0
        self._lead: Optional[Target] = None       # what the keyboard is on, while it leads
        self._keys_on: Optional[tuple] = None     # what it was on when the pointer came to rest, so that a change is noticed
        self._keys_seen = 0.0
        self._ask: list[tuple[str, int]] = []
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._words: tuple[int, list[Target]] = (0, [])
        self._whole: tuple = (None, 0.0, False)     # a window, when it was looked at, and whether it is all photo
        self._cut: Optional[tuple] = None       # the last thing cut out of a photo, and the frame of that photo
        self._given: tuple[tuple, list[Target]] = NOTHING_GIVEN
        self._given_as: Optional[tuple] = None  # how the picture looked that those were found in
        self._framed: tuple = (None, 0.0, False)    # a picture an app names, when it was looked at, and whether it is a photo
        self._pictured: tuple = (None, None)    # the picture the reticle is on, and how it looked when it came there
        self._turn, self._turned = 0, []        # how often another picture took the place of one, and when it last did
        self._stale, self._ask_anew, self._gone = True, False, 0
        self._over_since, self._given_at = 0.0, ()
        self._pictured_at_rest = False                  # whether the picture a photo is told by was taken while the screen was at rest
        self._motion = Motion()
        self._found: tuple = (None, 0.0, [])    # where it last looked, when, and what was there
        self._stared = 0.0                      # when it last looked several times in a row
        self._video: Optional[tuple] = None     # the frame of a video that plays, and the window it is in
        self._wide = Motion()                   # the whole screen, while nobody is at the pointer
        self._playing: Optional[tuple] = None   # a video found that way: its frame, window, app and process
        self._wide_first: Optional[tuple] = None        # where something moved, and when: seen twice before it counts
        self._soon = False                      # something moves: whether it is a video is known after a few more looks
        self.pass_ms = 0.0
        self.words_from = "none"

    # -- from the drawing thread ----------------------------------------------------------------
    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="aurelia-sense", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=3)

    def point(self, x: int, y: int) -> None:
        if (x, y) != self._point:
            self._point, self._moved_at, self._lead, self._keys_on = (x, y), time.monotonic(), None, None
            self._hands_on()
            self._wake.set()

    def clicked(self) -> None:
        """A mouse button went down or up. What a click brings forward is not the keyboard's doing."""
        self._moved_at, self._lead, self._keys_on = time.monotonic(), None, None
        self._hands_on()
        self._wake.set()

    def give(self, inside: tuple, targets: list, turn: Optional[int] = None) -> None:
        """``turn`` is the number the picture had that these were found in: with another one there now they are nothing."""
        if turn is not None and turn != self._turn:
            return
        if tuple(inside) != self._given[0]:
            self._given_as, self._over_since = None, 0.0
        self._given, self._ask_anew = (tuple(inside), list(targets)), True
        self._wake.set()

    def pause(self, on: bool) -> None:
        self.paused, self._anew = on, not on  # afterwards everything is told again, though it be the same
        self._wake.set()

    def ask(self, what: str, by: int = 0) -> None:
        """``climb`` (by 1 or -1), ``pin``, ``unpin`` or ``again``, done on the next pass."""
        with self._lock:
            self._ask.append((what, by))
        self._wake.set()

    def look(self, number: int, box: Optional[tuple], longest: int) -> None:
        with self._lock:
            self._looks.append((number, box, longest))
        self._wake.set()

    # -- the thread -------------------------------------------------------------------------------
    def _run(self) -> None:
        from .elements import open_finder
        from .beneath import open_beneath
        from .screen import Eyes, Glance
        set_threads(self.profile.threads)
        finder = (self._make_finder or (lambda: open_finder(self.privacy)))()
        try:
            eyes = (self._make_eyes or (lambda: Eyes(self._own, open_beneath(self._own_pids))))()
        except Exception as error:
            log.warning("The screen cannot be captured (%s). Only what apps say about themselves is used.", error)
            eyes = None
        reader = (self._make_reader or WordReader)()
        self.words_from = reader.kind or finder.name
        self._on_ready(self.words_from, finder.name)
        person = (self._make_person or open_person)()
        glance, region = Glance(), None
        last_seen, last_glance, last_told = 0.0, 0.0, None
        stale = False               # something changed where the reticle is
        again = AGAIN_MS if eyes is not None else BLIND_AGAIN_MS
        seen_point = None
        period = 1.0 / self.profile.sense_hz
        while not self._stop.is_set():
            with self._lock:
                looks, self._looks = self._looks, []
            for number, box, longest in looks:
                if eyes is not None:
                    eyes.sure = True
                try:
                    if longest == -2:
                        picture = None if self.paused else finder.in_use()
                    elif longest < 0:
                        picture = [] if self.paused else self._everything(finder, eyes, reader)
                    elif longest == 0:
                        picture = self._named(finder, eyes, reader, *box)
                    else:
                        picture = None if eyes is None or self.paused else self._picture(finder, eyes, box, longest)
                except Exception as error:
                    _tell("The screen could not be pictured", error)
                    picture = None
                if eyes is not None:
                    eyes.sure = False
                self._on_look(number, picture)
            now = time.monotonic()
            if self._anew:
                self._anew, stale, last_told = False, True, None
                if eyes is not None and hasattr(eyes, "forget"):
                    eyes.forget()
            idle = person.idle() if not self.paused else float("inf")
            if not self.paused and self._keyboard(finder, now, idle):
                stale = True
            lead = self._lead
            x, y = (round(v) for v in lead.centre) if lead else self._point
            away = min(idle, now - self._moved_at) > AWAY_S
            rested = (now - self._moved_at) * 1000 >= REST_MS
            settling = not self.snapper.locked and (now - self._moved_at < 1.0 or self.snapper.held_ms(now * 1000) < 1000)
            due = bool(seen_point != (x, y) or self._ask or stale or self._ask_anew or settling or (rested and (now - last_seen) * 1000 >= again * (4 if away else 1)))
            if not self.paused and due:
                if stale:
                    self._cut = None        # that picture has changed
                began, self._stale, stale, self._ask_anew = time.perf_counter(), stale, False, False
                try:
                    focus = self._look(finder, eyes, reader, x, y, rested, lead)
                except Exception as error:
                    _tell("A look at the screen failed", error)
                    focus = Focus(None, point=(x, y), gone=self._gone, playing=self._playing)
                self.pass_ms = (time.perf_counter() - began) * 1000
                last_seen, seen_point = time.monotonic(), (x, y)
                told = (focus.target.key() if focus.target else None, focus.target and focus.target.rect, focus.target and focus.target.extra.get("turn"), focus.gone, focus.locked, focus.pinned, focus.keyboard, focus.playing)
                if told != last_told:
                    last_told = told
                    self._on_focus(focus)
            if eyes is not None and not self.paused and now - last_glance >= (EACH_S if self._soon and rested else (4 if away and not self._video else 1) / self.profile.glance_hz):
                last_glance = now
                try:
                    # On the move everything is looked at, so that what the reticle comes to cover has just been seen.
                    here = self._region(x, y) if rested else eyes.desktop()
                    seen = eyes.grab(here)[0]
                    share, box = glance.look(seen)
                    stale = self._films(eyes, seen, here, x, y, rested) or stale
                    stale = stale or (here == region and box is not None and share >= 0.001)
                    region = here
                except Exception as error:
                    _tell("A glance at the screen failed", error)
            if eyes is not None and not self.paused and rested:
                try:
                    if self._hands_off(finder, eyes, time.monotonic(), away):
                        self._ask_anew = True       # told at the next look, which is due now
                except Exception as error:
                    _tell("A look at the whole screen failed", error)
            # At least as long at rest as at work, however slow this computer is.
            rest = max(period, 1.2 * self.pass_ms / 1000 if due else 0)
            snap = self.snapper
            if due and snap.current is not None and not snap.locked and not self.paused:
                # It is on something and not yet locked: the next look comes the moment the lock is due, not a period later.
                rest = min(rest, max(0.004, (snap.tuning.dwell_ms - snap.held_ms(time.monotonic() * 1000)) / 1000 + 0.002))
            self._wake.clear()
            if due:
                # A pointer that has come to a stop somewhere new is looked at as soon as it is seen to be still, not a whole
                # period later. While it keeps moving the pace is what it was, so a long sweep costs no more.
                ends = time.monotonic() + rest
                while not self._stop.wait(min(0.008, max(0.0, ends - time.monotonic()))):
                    at = time.monotonic()
                    if at >= ends or self._looks or self._ask or (self._moved_at > now and at - self._moved_at >= STILL_S):
                        break
            else:
                self._wake.wait(0.08)

    def _keyboard(self, finder, now: float, idle: float) -> bool:
        """Whether the keyboard has just moved on to something else than what it was on."""
        still = now - self._moved_at
        if still < 0.3 or self.snapper.pinned or now - self._keys_seen < KEYS_MS / 1000:
            return False
        if self._keys_on is not None and (idle > 0.8 or idle > still - 0.15):
            return False  # nothing was pressed since the pointer came to rest
        self._keys_seen = now
        found = finder.focused()
        on = (found.key(),) if found else ()
        before, self._keys_on = self._keys_on, on
        if before is None or on == before:
            return False
        # Under the pointer it needs no leading there.
        self._lead = found if found and distance(found.rect, *self._point) > 0 else None
        return True

    def _films(self, eyes, seen, here: tuple, x: int, y: int, rested: bool) -> bool:
        """Watches for a video. True when one was found, or is over."""
        at = time.monotonic()
        if not rested or not seen.size:
            self._soon = False
            return False
        late = at - self._motion.last > 2 * EACH_S
        again = self._motion.feed(seen, here, at)
        if self._video is not None:
            self._soon = False
            if distance(self._video[0], x, y) > 0 or not same_place(self._video[1], here) or at - self._motion.changed > OVER_S:
                self._video = None
                self._motion.forget()
                return True
            if again and (wider := self._wider(x, y)) is not None:      # a cut from a face to a street may come at any time
                self._video = (wider, here)
                return True
            return False
        self._soon = again
        if again and late and at - self._stared > STARE_S:
            latest = self._stare(eyes, here, x, y)
            seen = seen if latest is None else latest
        # A browser says where a video is, and calls it a picture. No other picture goes on changing.
        film = self._motion.changes(t.rect for t in self.snapper.rungs if t.kind == "image" and t.source == "access" and distance(t.rect, x, y) == 0)
        if film is not None:
            self._video, self._soon = (film, here), False
            return True
        parts = [part for part in (self._motion.found(x, y), self._motion.spread(x, y)) if part]
        moving = max(parts, key=lambda part: part[2] * part[3], default=None)
        if moving is None:
            return False
        frames = [t.rect for t in self.snapper.rungs if t.kind in ("image", "panel", "window") or t.source == "access" and t.area >= LARGE]
        corner = (max(eyes.origin[0], here[0]), max(eyes.origin[1], here[1])) if hasattr(eyes, "origin") else here[:2]
        photo = photo_at(seen, corner, x, y, self._own())
        frame = frame_of(moving, [*frames, *([photo.rect] if photo else [])], x, y)
        if frame is None:
            return False
        self._video, self._soon = (frame, here), False
        return True

    def _hands_on(self) -> None:
        """Somebody is at the pointer again: what it is on counts from here."""
        self._playing, self._wide_first = None, None
        self._wide.forget()

    def _hands_off(self, finder, eyes, at: float, away: bool = False) -> bool:
        """Nobody has touched the pointer for a while: a video that plays anywhere on the screen is found, and held until
        it is over or somebody moves. True when what is held has changed."""
        if at - self._moved_at < 1.0 or self._video is not None:
            changed, self._playing, self._wide_first = self._playing is not None, None, None
            return changed                      # the pointer is on a video itself: that one goes the usual way
        if at - self._wide.last < (1.0 if self._playing is not None or away else 0.5):
            return False
        whole = eyes.desktop()
        seen = eyes.grab(whole)[0]
        if not seen.size:
            return False
        self._wide.feed(seen, whole, at)
        if self._playing is not None:
            if at - self._wide.changed > OVER_S:
                self._playing, self._wide_first = None, None
                return True
            return False
        moving = self._wide.found(0, 0)
        if moving is None or moving[2] < 320 or moving[3] < 180:
            self._wide_first = None if moving is None else self._wide_first
            return False
        first = self._wide_first
        if first is None or overlap(first[0], moving) < 0.5:
            self._wide_first = (moving, at)
            return False
        if at - first[1] < 1.5 or at - self._moved_at < HANDS_OFF_S:
            return False                        # a window that opens moves once, and a video goes on
        x, y = moving[0] + moving[2] // 2, moving[1] + moving[3] // 2
        found = finder.at(x, y)
        inside = next((t for t in found if t.kind == "window"), None)
        if any(t.private for t in found if t.kind == "window"):
            self._wide_first = None
            return False
        frames = [t.rect for t in found if t.kind in ("image", "panel", "window") or t.source == "access" and t.area >= LARGE]
        # A browser says where a video is, and calls it a picture: then that is its frame, however little of it moves.
        frame = self._wide.changes(t.rect for t in found if t.kind == "image" and t.source == "access") or frame_of(moving, frames, x, y) or moving
        self._playing = (tuple(int(v) for v in frame), (inside.window or inside.label) if inside else "", inside.app if inside else "", inside.pid if inside else 0)
        return True

    def _wider(self, x: int, y: int) -> Optional[tuple]:
        """A video is first seen where it moved first: a face that talks before the street behind it does. When more
        of it has moved, its frame is the larger one that holds the first."""
        held = self._video[0]
        parts = [part for part in (self._motion.found(x, y), self._motion.spread(x, y)) if part]
        moving = max(parts, key=lambda part: part[2] * part[3], default=None)
        if moving is None or moving[2] * moving[3] < 1.3 * held[2] * held[3]:
            return None
        frames = [t.rect for t in self.snapper.rungs if (t.kind in ("image", "panel", "window") or t.source == "access" and t.area >= LARGE) and tuple(t.rect) != tuple(held)]
        frame = frame_of(moving, frames, x, y)
        if frame is None or frame[2] * frame[3] < 1.3 * held[2] * held[3]:
            return None
        inside = (min(frame[0] + frame[2], held[0] + held[2]) - max(frame[0], held[0])) * (min(frame[1] + frame[3], held[1] + held[3]) - max(frame[1], held[1]))
        return frame if inside >= 0.8 * held[2] * held[3] else None

    def _stare(self, eyes, here: tuple, x: int, y: int):
        """Where one look takes long, the looks that tell a video from a page that scrolled are too far apart. So
        something that changed is looked at a few times in a row. Returns the last picture."""
        seen, still = None, 0
        for _ in range(LOOKS + 1):
            if self._stop.wait(EACH_S / 2) or self._motion.enough or still > 1 or distance((x - 3, y - 3, 6, 6), *self._point) > 0:
                break
            seen = eyes.grab(here)[0]
            before = self._motion.changed
            self._motion.feed(seen, here, time.monotonic())
            still = still + 1 if self._motion.changed == before else 0
        self._stared = time.monotonic()
        return seen

    def _region(self, x: int, y: int) -> tuple[int, int, int, int]:
        """The piece of screen whose changing matters: the window the reticle is in."""
        window = next((t.rect for t in self.snapper.rungs if t.kind == "window"), None)
        if window is None:                  # a player without a window of its own: the picture that is held will do
            held = self._video[1] if self._video else self._motion.where if self._soon and self._motion.where else None
            window = held if held and distance(held, x, y) == 0 else max((t.rect for t in self.snapper.rungs if t.kind == "image" and distance(t.rect, x, y) == 0), key=lambda r: r[2] * r[3], default=None)
        if window:
            return tuple(int(v) for v in window)
        wide, tall = self.profile.patch
        return x - wide // 2, y - tall // 2, wide, tall

    def _look(self, finder, eyes, reader, x: int, y: int, rested: bool, lead: Optional[Target] = None) -> Focus:
        now_ms = time.monotonic() * 1000
        again = (x, y, rested, self._given[0], self._video and self._video[0])
        if self._found[0] == again and now_ms - self._found[1] < 220 and not self._stale and lead is None and not self.snapper.locked and self.snapper.current is not None:
            found = self._found[2]              # the same place a moment later, and nothing has changed: only the lock was waited for
        else:
            found = self._find(finder, eyes, reader, x, y, rested)
            self._found = ((x, y, rested, self._given[0], self._video and self._video[0]), now_ms, found)
        lead = lead and finder.focused()  # where it is by now
        was = self.snapper.locked
        self.snapper.here_since = self._moved_at * 1000
        if lead is not None:
            self.snapper.hold(lead, found, x, y, now_ms)
        else:
            held = self._picture_still_there(eyes, found, x, y)
            self.snapper.see([held, *found] if held is not None else found, x, y, now_ms)
            on = self.snapper.current
            if self.snapper.locked and not was and not rested and not self.snapper.pinned and eyes is not None and not (on.source == "access" and on.kind in SMALL_KINDS | {"field", "text"}):
                self.snapper.locked = False     # a window or an outline: what the picture shows here is looked at first, once the pointer has rested
        with self._lock:
            asked, self._ask = self._ask, []
        for what, by in asked:
            if what == "climb":
                self.snapper.climb(by, x, y, now_ms)
            elif what == "pin":
                self.snapper.pin(True)
            elif what == "unpin":
                self.snapper.pin(False)
        return Focus(self._with_turn(eyes, self.snapper.current), self.snapper.locked, self.snapper.pinned, tuple(self.snapper.rungs), (x, y), time.time(), lead is not None, self._gone,
                     self._playing)

    def _find(self, finder, eyes, reader, x: int, y: int, rested: bool) -> list:
        """Everything that is at a point: what the apps say, and what the picture shows where they say nothing."""
        if self._stale and hasattr(finder, "forget"):
            finder.forget()                 # the screen has changed: nothing about it is taken as it was
        found = finder.at(x, y)
        private = any(t.private and t.kind == "window" for t in found)
        if self._given[1]:
            over = self._given_is_over(eyes)
            if over or distance(self._given[0], x, y) > 40:
                self._given = NOTHING_GIVEN             # on to something else, or another picture is there now
                self._gone += over
            else:
                here = [t for t in self._given[1] if distance(t.rect, x, y) == 0]
                app = next((t for t in found if t.kind == "window"), None)
                found = [*(replace(t, app=app.app, window=app.window, pid=app.pid) if app else t for t in here), *found]
        near = [t for t in found if t.kind in SMALL_KINDS and t.area < LARGE and distance(t.rect, x, y) == 0]
        if self._video is not None and not near and not private and distance(self._video[0], x, y) == 0 and not self._given[1]:
            # A video is held as one: what passes under the pointer in it is gone the next moment.
            inside = next((t for t in found if t.kind == "window"), None)
            named = next((t.label for t in found if t.source == "access" and t.label and t.kind != "window" and overlap(t.rect, self._video[0]) > 0.7), "Video")
            found = [Target("image", self._video[0], label=named, source="vision", app=inside.app if inside else "", window=inside.window if inside else "", pid=inside.pid if inside else 0,
                            path=(inside.app,) if inside else (), extra={"video": True}), *([inside] if inside else [])]
            near = found
        if eyes is not None and not near and not private:
            wide, tall = self.profile.patch
            patch, corner = eyes.grab((x - wide // 2, y - tall // 2, wide, tall))
            framed = patch.size and self._is_a_photo(eyes, found, x, y)
            if patch.size:
                inside = next((t for t in found if t.kind == "window"), None)
                extra = [] if framed else find_shapes(patch, corner)
                spare = any(distance(t.rect, x, y) == 0 and t.label != "shape" for t in extra)
                one = None if framed else region_at(patch, corner, x, y)
                if one is None and rested and not framed and not any(distance(t.rect, x, y) == 0 for t in extra):
                    one = self._large(eyes, inside.rect if inside else eyes.desktop(), x, y)
                photo = rested and framed or rested and (one is None or one.area < LARGE / 4 or one.extra.get("full", 1) < 0.5) and (like_a_photo(patch) or _photo_within(patch, corner, x, y, (one, *extra)) or not spare and self._photo_all_over(eyes, found))      # a dark patch between trees is no thing
                if photo and (seen := self._in_photo(eyes, found, x, y)):
                    one, extra = None, seen     # the outlines in a photo are scraps of light and shade
                if one is not None:             # its edge is exact, those found by their outline are a little off
                    extra = [one, *(t for t in extra if overlap(t.rect, one.rect) < 0.55)]
                # An app that gave the word or line here has been asked already; reading its pixels adds nothing. A document
                # that gives only the whole of its text has not said what is here.
                spoken = any(t.kind == "field" and t.text and t.area < LARGE or t.kind in ("word", "line", "text") and t.source == "access" and distance(t.rect, x, y) == 0 for t in found)
                if rested and reader.kind and not spoken:
                    # Read from a piece that starts on a grid, so that the same pixels are known for the same when the pointer drifts.
                    page, start = eyes.grab(((x - wide // 2) // READ_GRID * READ_GRID, (y - tall // 2) // READ_GRID * READ_GRID, wide, tall))
                    if not page.size:
                        page, start = patch, corner
                    mark = zlib.crc32(page.tobytes()) ^ hash(start)
                    if mark != self._words[0]:
                        self._words = (mark, reader.read(page, start))
                    extra += self._words[1]
                elif not spoken and any(distance(t.rect, x, y) == 0 for t in self._words[1]):
                    extra += self._words[1]  # still over text that was just read
                secret = [t.rect for t in found if t.private]
                for target in extra:
                    if any(distance(box, *target.centre) == 0 for box in secret):
                        continue
                    found.append(replace(target, label=redact(target.label), text=redact(target.text), app=inside.app if inside else "",
                                         window=inside.window if inside else "", pid=inside.pid if inside else 0, path=(inside.app,) if inside else ()))
        return found

    # -- the next picture in the place of the last one: a slide show, a page that scrolled under a pointer at rest
    def _looks_like(self, eyes, box) -> Optional[tuple]:
        """A very small copy of a place, and which of its cells she draws over herself."""
        import cv2
        import numpy
        picture, (left, top) = eyes.grab(tuple(int(v) for v in box))
        if not picture.size or min(picture.shape[:2]) < CELLS[1]:
            return None
        small = cv2.resize(cv2.cvtColor(picture, cv2.COLOR_RGB2GRAY), CELLS, interpolation=cv2.INTER_AREA).astype("float32")
        free = numpy.ones(small.shape, bool)
        across, down = picture.shape[1] / CELLS[0], picture.shape[0] / CELLS[1]
        for a, b, c, d in self._own():
            free[max(0, int((b - top) / down)):max(0, int((b + d - top) / down) + 1), max(0, int((a - left) / across)):max(0, int((a + c - left) / across) + 1)] = False
        return small, free

    @staticmethod
    def _another(before: Optional[tuple], now: Optional[tuple]) -> bool:
        if before is None or now is None:
            return False
        both = before[1] & now[1]
        if both.mean() < 0.25:
            return False                        # too little of it is to be seen
        apart = abs(before[0] - now[0])[both]
        return bool(apart.mean() > 14 or (apart > 18).mean() > 0.5)

    def _picture_still_there(self, eyes, found: list, x: int, y: int) -> Optional[Target]:
        """The picture that is held, where no outline of it was found this time: her own windows at its edges are enough for
        that. As long as what is to be seen of it is the same, it is there."""
        held = self.snapper.current
        if eyes is None or held is None or held.kind != "image" or held.source != "vision" or "detail" in held.extra or not self.snapper.locked or distance(held.rect, x, y) > 0:
            return None
        if self._pictured[0] is None or self._pictured[1] is None or overlap(self._pictured[0], held.rect) < 0.85 or any(t.kind == "image" and overlap(t.rect, held.rect) > 0.5 for t in found):
            return None
        now = self._looks_like(eyes, self._pictured[0])
        both = None if now is None else self._pictured[1][1] & now[1]
        return held if both is not None and both.mean() >= 0.25 and not self._another(self._pictured[1], now) else None

    def _given_is_over(self, eyes) -> bool:
        if eyes is None or not self._stale and self._given_as is not None and not self._over_since:
            return False
        if self._given_as is None:              # they were found a moment ago, in what was there when the reticle came
            # They are set against how their picture looks now, in the very place they were given with. Had another
            # picture come while they were being found, they would have been turned away by its number.
            self._given_at = tuple(self._given[0])
            self._given_as = self._looks_like(eyes, self._given_at)
        now = self._looks_like(eyes, self._given_at)
        if not self._another(self._given_as, now):
            self._over_since = 0.0
            return False
        # Seen twice, some moments apart: her own brackets fading from the picture are not another picture.
        at = time.monotonic()
        self._over_since = self._over_since or at
        if at - self._over_since >= GONE_FOR_S:
            _why("what was found in a picture is over", self._given_at, self._given[0], self._pictured[0], self._given_as, now)
            return True
        return False

    def _with_turn(self, eyes, target: Optional[Target]) -> Optional[Target]:
        """A picture with a number that changes when another one is shown in its place. A video changes all the time, and
        is one picture for all that."""
        if eyes is None or target is None or target.private or target.extra.get("video") or target.kind not in ("image", "shape") or min(target.rect[2:]) < 60:
            return target
        box = self._given[0] if "detail" in target.extra else target.extra.get("around") or target.rect
        if self._pictured[0] is not None and overlap(box, self._pictured[0]) > 0.85:
            box = self._pictured[0]             # its edge is found a little differently each time
        if box != self._pictured[0]:
            self._pictured, self._pictured_at_rest = (box, self._looks_like(eyes, box)), not self._stale
        elif not self._stale:
            # What it is told by is how it looks while the screen is at rest. The first sight of a photo may be of a
            # page that was still being drawn; set against that, the finished photo would pass for another one later.
            if not self._pictured_at_rest:
                self._pictured, self._pictured_at_rest = (box, self._looks_like(eyes, box)), True
        elif self._another(self._pictured[1], now := self._looks_like(eyes, box)):
            self._pictured_at_rest = False
            at = time.monotonic()
            self._pictured, self._turned = (box, now), [*(t for t in self._turned if at - t < 6), at]
            if len(self._turned) < 3:
                self._turn, self._gone = self._turn + 1, self._gone + 1
                _why("another picture in its place", box, self._stale)
                if "detail" in target.extra:        # it was found in the picture before this one
                    self._given, self._ask_anew = NOTHING_GIVEN, True
        return replace(target, extra={**target.extra, "turn": self._turn}) if self._turn else target

    def _is_a_photo(self, eyes, found, x: int, y: int) -> bool:
        """The app says there is a picture here, and it is a photo: spots of light and shade in it are no things."""
        frame = min((t for t in found if t.kind == "image" and t.source == "access" and distance(t.rect, x, y) == 0), key=lambda t: t.area, default=None)
        if frame is None or frame.area < LARGE / 4:
            return False
        if self._framed[0] != frame.rect or time.monotonic() - self._framed[1] > 3:
            whole, _ = eyes.grab(tuple(int(v) for v in frame.rect))
            self._framed = (frame.rect, time.monotonic(), bool(whole.size) and like_a_photo(whole))
        return self._framed[2]

    def _large(self, eyes, window, x: int, y: int) -> Optional[Target]:
        """A thing too big for the piece of screen that is read each time, from a small copy of a wider one."""
        wide, tall = (4 * v for v in self.profile.patch)
        left, top = max(window[0], x - wide // 2), max(window[1], y - tall // 2)
        box = (int(left), int(top), int(min(window[0] + window[2], x + wide // 2) - left), int(min(window[1] + window[3], y + tall // 2) - top))
        if min(box[2:]) < 60:
            return None
        whole, corner = eyes.grab(box)
        if not whole.size:
            return None
        import cv2
        scale = 3.0
        small = cv2.resize(whole, (max(1, round(whole.shape[1] / scale)), max(1, round(whole.shape[0] / scale))), interpolation=cv2.INTER_AREA)
        return region_at(small, corner, x, y, scale)

    def _photo_all_over(self, eyes, found) -> bool:
        """A dark or plain corner of a photo looks like none by itself. Then the whole window is asked, now and then."""
        window = next((t for t in found if t.kind == "window"), None)
        if window is None or any(t.kind not in ("window", "image", "panel") for t in found):
            return False                    # the app has told what is here
        if self._whole[0] != window.rect or time.monotonic() - self._whole[1] > 3:
            whole, _ = eyes.grab(tuple(int(v) for v in window.rect))
            self._whole = (window.rect, time.monotonic(), bool(whole.size) and like_a_photo(whole))
        return self._whole[2]

    def _in_photo(self, eyes, found, x: int, y: int) -> list[Target]:
        """What the pointer is on in a photo, and the photo: the one the app names, or as far as plain ground goes."""
        frame = min((t for t in found if t.kind == "image" and distance(t.rect, x, y) == 0), key=lambda t: t.area, default=None)
        if self._cut is not None and self._cut[0] == (frame and frame.rect) and distance(self._cut[1][0].rect, x, y) == 0:
            return self._cut[1]             # still on the same thing: it does not wobble as the hand does
        window = next((t.rect for t in found if t.kind == "window"), eyes.desktop())
        box = frame.rect if frame else window
        whole, corner = eyes.grab(tuple(int(v) for v in box))
        if not whole.size:
            return []
        photo = frame or photo_at(whole, corner, x, y, self._own())
        if photo is None:
            return []
        left, top = max(0, int(photo.rect[0]) - corner[0]), max(0, int(photo.rect[1]) - corner[1])
        inside = whole[top:top + int(photo.rect[3]), left:left + int(photo.rect[2])]
        thing = thing_at(inside, (corner[0] + left, corner[1] + top), x, y) if inside.size else None
        if thing:
            thing.extra["around"] = photo.rect
        seen = [t for t in (thing, None if frame else photo) if t]
        self._cut = (frame and frame.rect, seen) if seen else None
        return seen

    def _named(self, finder, eyes, reader, x: int, y: int) -> list[Target]:
        """Everything known to be at a point, smallest first, for an action aimed there."""
        found = [t for t in finder.at(x, y) if distance(t.rect, x, y) == 0]
        if not any(t.label and t.kind in SMALL_KINDS for t in found) and not any(t.private for t in found) and eyes is not None and reader.kind:
            patch, corner = eyes.grab((x - 170, y - 50, 340, 100))
            found += [replace(t, label=redact(t.label), text=redact(t.text)) for t in reader.read(patch, corner) if distance(t.rect, x, y) <= 6]
        return sorted(found, key=lambda t: (not t.private, t.area))

    def _everything(self, finder, eyes, reader) -> list[Target]:
        """What can be seen in every window: first what the apps say, then what is only in the picture of them."""
        above: list[tuple] = []
        asked: list[tuple] = []         # a window, what covers it, and what its app says is in it
        began = time.monotonic()
        for window in finder.windows()[:12]:
            if time.monotonic() - began > 5:
                break
            if not window.private:
                asked.append((window, tuple(above), [t for t in finder.everything(window) if self._shows(t, window, above)]))
            above.append(window.rect)
        out: list[Target] = []
        for window, over, found in asked:
            if eyes is not None and time.monotonic() - began < 7:
                patch, corner = eyes.grab(tuple(int(v) for v in window.rect))
                if patch.size:
                    # What the app has told already, or keeps to itself, is not read again.
                    told = [t.rect for t in found if t.private or t.kind not in ("panel", "window") and (t.label or t.text)]
                    for t in [*(reader.read(patch, corner) if reader.kind else ()), *find_shapes(patch, corner, 40)]:
                        plain = t.kind == "word" or t.kind == "shape" and (t.label == "shape" or any(distance(t.rect, r[0] + r[2] / 2, r[1] + r[3] / 2) == 0 for r in told))
                        if not plain and self._shows(t, window, over) and not any(distance(r, *t.centre) == 0 for r in told):
                            found.append(replace(t, label=redact(t.label), text=redact(t.text), app=window.app, window=window.title, pid=window.pid))
            kept: dict[tuple, Target] = {}
            for target in found:
                kept.setdefault((tuple(round(v / 4) for v in target.rect), target.kind), target)
            out += kept.values()
        return out

    @staticmethod
    def _shows(target: Target, window, above) -> bool:
        return distance(window.rect, *target.centre) == 0 and not any(distance(box, *target.centre) == 0 for box in above)

    def _picture(self, finder, eyes, box, longest: int):
        from .process import Look
        from .screen import blank, to_jpeg
        windows = finder.windows()
        secret = [w.rect for w in windows if w.private]
        # A password field shows dots, but the one being typed in may be set to show its text.
        secret += [t.rect for t in self.snapper.rungs if t.private]
        keyed = finder.focused()        # and the one that is typed in need not be where the pointer is
        secret += [keyed.rect] if keyed is not None and keyed.private else []
        picture, corner = eyes.grab(box or eyes.desktop())
        if not picture.size:
            return None
        if secret:
            picture = blank(picture, corner, secret)
        jpeg, scale = to_jpeg(picture, longest)
        seen = tuple((w.app, w.title, tuple(int(v) for v in w.rect)) for w in windows if not w.private)
        return Look(jpeg, corner[0], corner[1], scale, picture.shape[1], picture.shape[0], len(secret), seen)
