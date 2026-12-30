"""What hands in the air mean, told from made-up points; and the networks that find the points, where they are on this machine."""

import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest

from aurelia.mind.gestures import Gestures, OneEuro, closed, palm, straight, upright
from aurelia.sense import camera, hands
from made_hands import hand

FRAME = 1 / 15


class Play:
    """Shows it hands at fifteen pictures a second and keeps what it said."""

    def __init__(self, shake=0.0015):
        self.gestures, self.at, self.all, self.shake, self.chance = Gestures(), 100.0, [], shake, np.random.default_rng(7)

    def show(self, seconds, *each, step=FRAME):
        """``each``: for every hand a function from 0..1, the part of these seconds that has gone by, to what ``hand`` takes."""
        out, count = [], max(1, round(seconds / step))
        for n in range(count):
            part = (n + 1) / count
            self.at += step
            out += self.gestures.see(self.at, [hand(shake=self.shake, chance=self.chance, **one(part)) for one in each])
        self.all += out
        return out


def rests(**how):
    return lambda part: how


def goes(x0, x1, y0=0.4, y1=0.4, **how):
    return lambda part: dict(x=x0 + (x1 - x0) * part, y=y0 + (y1 - y0) * part, **how)


def kinds(events):
    return [event.kind for event in events]


def test_the_shapes_are_told_apart():
    assert straight(hand()) == 4 and palm(hand(), False) and closed(hand()) > 1
    assert closed(hand(closes=1.0)) < 0.1 and not palm(hand(closes=1.0), False)
    assert straight(hand(fist=True)) == 0 and closed(hand(fist=True)) == 1.0       # thumb and index finger touch, and it is no pinch
    assert upright(hand(lean=90)) > 75 and not palm(hand(lean=90), False)


@pytest.mark.parametrize("large", [0.35, 0.6, 1.0])
def test_a_pinch_takes_hold_carries_and_lets_go(large):
    play = Play()
    assert play.show(0.3, rests(large=large, fist=True)) == []
    grabbed = play.show(0.4, rests(large=large, closes=1.0))
    assert kinds(grabbed) == ["grab"] and grabbed[0].x == pytest.approx(0.5, abs=0.02)
    carried = play.show(0.8, goes(0.5, 0.65, 0.4, 0.45, large=large, closes=1.0)) + play.show(0.4, rests(x=0.65, y=0.45, large=large, closes=1.0))
    assert set(kinds(carried)) == {"drag"} and play.gestures.state.holds
    assert abs(carried[0].x - grabbed[0].x) < 0.02                                 # it does not jump when it starts to move
    assert carried[-1].x - grabbed[0].x == pytest.approx(0.15, abs=0.025) and carried[-1].y - grabbed[0].y == pytest.approx(0.05, abs=0.02)
    let_go = [event for event in play.show(0.4, rests(x=0.65, y=0.45, large=large)) if event.kind != "drag"]
    assert kinds(let_go) == ["drop"] and let_go[0].way == "" and not play.gestures.state.holds


def test_a_hand_that_only_trembles_moves_nothing():
    play = Play(shake=0.004)
    play.show(0.4, rests(closes=1.0))
    assert play.show(2.0, rests(closes=1.0)) == []


def test_fingers_that_waver_between_open_and_closed_do_not_let_go_and_take_again():
    play = Play()
    play.show(0.4, rests(closes=1.0))
    play.show(3.0, lambda part: dict(closes=0.8 if int(part * 45) % 3 else 0.66))
    assert kinds(play.all) == ["grab"]


@pytest.mark.parametrize("way, to", [("right", (0.75, 0.4)), ("left", (0.2, 0.4)), ("up", (0.5, 0.12)), ("down", (0.5, 0.6))])
def test_a_flick_throws_where_the_hand_went(way, to):
    play = Play()
    play.show(0.4, rests(y=0.4, closes=1.0))
    play.show(0.2, goes(0.5, to[0], 0.4, to[1], closes=1.0))
    end = play.show(0.3, rests(x=to[0], y=to[1]))
    assert [(event.kind, event.way) for event in end if event.kind != "drag"][0] == ("throw", way)


def test_a_flick_is_known_also_when_the_quick_hand_is_no_longer_seen():
    play = Play()
    play.show(0.4, rests(closes=1.0))
    play.show(0.2, goes(0.5, 0.78, closes=1.0))
    assert ("throw", "right") in [(event.kind, event.way) for event in play.show(0.5)]


def test_a_slow_hand_that_opens_throws_nothing_and_a_blink_of_the_camera_drops_nothing():
    play = Play()
    play.show(0.4, rests(closes=1.0))
    play.show(1.0, goes(0.5, 0.6, closes=1.0))
    assert play.show(0.2) == [] and play.gestures.state.holds                      # not seen for three pictures
    assert "drop" not in kinds(play.show(0.3, rests(x=0.6, closes=1.0)))
    assert kinds(play.show(0.8)) == ["drop"]                                       # gone for good: let go, not thrown


def test_a_palm_held_up_says_stay_after_six_tenths_of_a_second_and_away_after_another():
    play = Play()
    began = play.at
    found = []
    for _ in range(40):
        found += [(event.kind, round(play.at - began, 2)) for event in play.show(FRAME, rests())]
    assert [kind for kind, _ in found] == ["held", "away"]                         # each once, however long it stays up
    assert 0.6 <= found[0][1] <= 0.75 and 1.6 <= found[1][1] <= 1.75
    play.show(0.6)
    assert kinds(play.show(0.8, rests())) == ["held"]                              # and again, once it was down


def test_a_palm_that_is_shown_briefly_waves_or_leans_says_nothing():
    play = Play()
    play.show(0.45, rests())
    play.show(0.6)
    for _ in range(5):
        play.show(0.25, goes(0.35, 0.65))
        play.show(0.25, goes(0.65, 0.35))
    play.show(0.6)
    play.show(2.0, rests(lean=75))
    play.show(0.6)
    play.show(2.0, rests(fist=True))
    assert play.all == []


def test_one_picture_that_shows_the_palm_badly_does_not_begin_it_anew():
    play = Play()
    out = play.show(0.33, rests()) + play.show(FRAME, rests(fist=True)) + play.show(0.4, rests())
    assert kinds(out) == ["held"]


def test_two_hands_drawn_apart_and_together():
    play = Play()
    left, right = rests(x=0.4, large=0.4), rests(x=0.6, large=0.4)
    assert play.show(0.6, left, right) == []                                       # two open hands are no raised palm
    assert kinds(play.show(0.5, goes(0.4, 0.22, large=0.4), goes(0.6, 0.78, large=0.4))) == ["apart"]
    assert play.show(0.5, goes(0.22, 0.4, large=0.4), goes(0.78, 0.6, large=0.4)) == []      # the hands on their way back
    play.show(1.2, rests(x=0.24, large=0.4), rests(x=0.76, large=0.4))
    assert kinds(play.show(0.5, goes(0.24, 0.42, large=0.4), goes(0.76, 0.58, large=0.4))) == ["together"]
    assert "grab" not in kinds(play.all) and "held" not in kinds(play.all)


def test_two_hands_that_move_the_same_way_or_slowly_or_one_alone_mean_nothing():
    play = Play()
    play.show(0.6, rests(x=0.3, large=0.4), rests(x=0.55, large=0.4))
    play.show(0.5, goes(0.3, 0.5, large=0.4), goes(0.55, 0.75, large=0.4))
    play.show(0.6, rests(x=0.5, large=0.4), rests(x=0.75, large=0.4))
    play.show(0.5, goes(0.5, 0.25, large=0.4), rests(x=0.75, large=0.4))           # only one of them goes
    play.show(1.0)
    play.show(0.5, rests(x=0.42, large=0.4), rests(x=0.58, large=0.4))
    play.show(5.0, goes(0.42, 0.25, large=0.4), goes(0.58, 0.75, large=0.4))
    assert play.all == []


def test_a_hand_on_the_desk_or_far_away_is_not_meant():
    play = Play()
    play.show(2.0, rests(y=0.7, closes=1.0))
    play.show(1.0)
    play.show(2.0, rests(large=0.2))
    assert play.all == []


def test_the_filter_is_calm_at_rest_and_quick_in_motion():
    chance, calm = np.random.default_rng(3), OneEuro()
    noisy = 0.5 + chance.normal(0, 0.004, 200)
    smooth = np.array([float(calm(n * FRAME, x)) for n, x in enumerate(noisy)])
    assert smooth[20:].std() < 0.55 * noisy[20:].std()
    quick = OneEuro()
    for n in range(15):
        now = float(quick(n * FRAME, n * FRAME))                                   # one width a second
    assert 14 * FRAME - now < 0.05


# -- the camera, without one
class Film:
    """A camera that is asked for pictures at its own pace, on a clock of its own."""

    def __init__(self, clock, lasts=1e9, rate=30):
        self.clock, self.lasts, self.rate, self.read, self.released = clock, lasts, rate, 0, False

    def grab(self):
        self.clock[0] += 1 / self.rate
        return self.clock[0] < self.lasts

    def retrieve(self):
        self.read += 1
        return True, np.zeros((48, 64, 3), np.uint8)

    def release(self):
        self.released = True


class Finder:
    def __init__(self, when):
        self.when, self.forgot = when, 0

    def find(self, picture):
        return self.when()

    def forget(self):
        self.forgot += 1


def test_it_looks_twice_a_second_and_fifteen_times_while_a_hand_is_there():
    clock, sent = [0.0], []
    film = Film(clock)
    looking = camera.Looking(lambda: film, Finder(lambda: [hands.Hand(hand(fist=True))] if 10 <= clock[0] < 20 else []), sent.append, lambda: clock[0], lambda s: None)
    assert looking.on() and sent == [("camera", "trying"), ("camera", "on")]
    counted = {}
    for name, until in (("before", 10), ("there", 20), ("just gone", 22), ("after", 32)):
        was = film.read
        while clock[0] < until:
            assert looking.step()
        counted[name] = film.read - was
    assert 18 <= counted["before"] <= 22 and 130 <= counted["there"] <= 155 and 18 <= counted["after"] <= 22
    assert not any(isinstance(part, np.ndarray) for message in sent for part in message)       # no picture, and no points either
    assert sent[-1][1].hands == 0                                                              # and that the hand is gone was told
    looking.off()
    assert film.released


def test_a_camera_that_is_missing_or_pulled_out_is_said_and_tried_again():
    import threading
    clock, sent, tries, told, over = [0.0], [], [], [], threading.Event()

    def opened():
        tries.append(1)
        told.append(sent[-1])
        if len(tries) == 2:
            return Film(clock, lasts=0.0)
        if len(tries) == 4:
            over.set()
        return None
    camera.BLIND, was = 2, camera.BLIND
    try:
        camera.look(opened, Finder(list), sent.append, over, waits=(0.0,))
    finally:
        camera.BLIND = was
    assert [m for m in sent if m[1] != "trying"] == [("camera", "none"), ("camera", "on"), ("camera", "none"), ("camera", "none"), ("camera", "none")]
    assert told == [("camera", "trying")] * 4                                # said before each try, not after


def test_the_process_says_that_its_networks_are_missing_and_ends_when_told_to(tmp_path):
    told = []
    watching = camera.Watching(tmp_path, told.append)
    watching.start()
    end = time.monotonic() + 20
    while not told and time.monotonic() < end:
        time.sleep(0.05)
    assert told == [("camera", "unready")]
    watching.stop()
    while told[-1] != ("camera", "gone") and time.monotonic() < end:
        time.sleep(0.05)
    assert told[-1] == ("camera", "gone") and not watching.alive


def test_nothing_of_a_picture_can_get_out_of_these_files():
    for module in (camera, hands):
        source = Path(module.__file__).read_text()
        for word in ("imwrite", "imencode", "VideoWriter", "tofile", "np.save", "socket", "urllib", ".write_bytes"):
            assert word not in source, (module.__name__, word)


# -- the networks
def test_the_fields_of_the_palm_network():
    found = hands.anchors()
    assert found.shape == (2016, 2) and found[0] == pytest.approx([0.5 / 24, 0.5 / 24]) and found[2] == pytest.approx([1.5 / 24, 0.5 / 24]) and found[-1] == pytest.approx([11.5 / 12, 11.5 / 12])


def test_a_hand_is_laid_where_it_is_however_it_is_turned():
    """With a made-up network that always finds the middle finger straight up in its square."""
    laid = np.zeros((21, 3), np.float32)
    laid[:, 0], laid[:, 1] = 112, np.linspace(200, 30, 21)
    finder = hands.Hands(None, lambda given: [laid.reshape(1, 63), np.array([[0.9]], np.float32)])
    picture = np.zeros((480, 640, 3), np.uint8)
    points, sure = finder.points(picture, hands.Place(300, 200, 224, 0.0))
    assert sure > 0.8 and points[0, :2] == pytest.approx([300, 288], abs=1) and points[20, :2] == pytest.approx([300, 118], abs=1)
    points, _ = finder.points(picture, hands.Place(300, 200, 224, np.pi / 2))      # fingers to the right
    assert points[0, :2] == pytest.approx([212, 200], abs=1) and points[20, :2] == pytest.approx([382, 200], abs=1)
    nothing = hands.Hands(None, lambda given: [laid.reshape(1, 63), np.array([[0.1]], np.float32)])
    assert nothing.points(picture, hands.Place(300, 200, 224, 0.0))[0] is None
    assert finder.points(picture, hands.Place(300, 200, 0.0, 0.0))[0] is None


def test_the_networks_find_both_hands_in_a_photo_and_follow_them():
    """With the real networks, where they are on this machine. The photo shows two hands and nobody, one of them upside down.
    Its fingertips are where a person sees them."""
    import cv2

    from aurelia.mind.abilities import Abilities
    abilities = Abilities()
    if not abilities.has("hands"):
        pytest.skip("the hand networks are not on this machine: she fetches them when the gestures are switched on")
    photo = cv2.imread(str(Path(__file__).parent / "pictures" / "two_hands.jpg"))
    wide = photo.shape[1]
    finder = hands.Hands.open(abilities.folder("hands"))
    for _ in range(3):                                          # the first look finds them, the next two follow
        found = sorted(finder.find(photo), key=lambda one: -one.points[0, 0])
        assert len(found) == 2 and all(one.sure > 0.9 and straight(one.points) == 4 for one in found)
        by_eye = ({4: (322, 208), 8: (258, 55), 12: (186, 20), 16: (124, 38), 20: (69, 90)}, {4: (396, 172), 8: (462, 324), 12: (533, 360), 16: (596, 342), 20: (651, 292)})
        for one, tips in zip(found, by_eye):
            for tip, (x, y) in tips.items():
                assert one.points[tip, :2] * wide == pytest.approx([wide - x, y], abs=16), tip
        assert palm(found[0].points, False) and not palm(found[1].points, False)
    assert finder.find(np.zeros((480, 640, 3), np.uint8)) == []


def test_the_process_module_brings_no_window_and_no_network_with_it():
    code = "import sys, aurelia.sense.camera; print([m for m in ('PySide6', 'onnxruntime', 'cv2', 'aurelia.control.operator', 'aurelia.hud') if m in sys.modules])"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, cwd=Path(__file__).parents[2]).stdout.strip() == "[]"
