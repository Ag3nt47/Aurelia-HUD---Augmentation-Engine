"""The small movements: each is tied to something that is so, ends by itself, and stands still for who wants less motion."""

import numpy as np
import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QImage, QRegion

from aurelia.hud.proof import Subject
from aurelia.mind import natural
from aurelia.mind.scholar import Look
from aurelia.sense.snap import Target
from aurelia.sense.watch import Focus
from aurelia.spatial import themes
from aurelia.spatial.animator import POPULATE_MS
from aurelia.spatial.micro import COUNT_MS, FRAME_MS, Trail, figure, small, unrolled
from aurelia.spatial.schema import PAYLOADS
from aurelia.spatial.widgets import VIEWS
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures
from test_reticle import Bench


@pytest.fixture
def hud(helper):  # noqa: F811
    """With motion, as it is on a computer whose owner asked for nothing else."""
    helper.guide.keep = lambda *_: None
    helper.manager.motion = helper.manager.caption.motion = helper.manager.animator.motion = True
    helper.reticle.set_motion(True)
    helper.features.start()
    yield helper
    helper.features.close()
    assert not small.on


@pytest.fixture
def moving():
    small.on = True
    yield
    small.on = False


class Loud:
    """A voice that is as loud as the test says."""
    spoken = True

    def __init__(self):
        self.now = None

    def loudness(self):
        return self.now

    def speak(self, text, done, hold_ms=None):
        pass

    def stop(self):
        self.now = None


# -- figures
@pytest.mark.parametrize("written, half", [("80", "40"), ("€1,250.40", "€625.20"), ("72 %", "36 %"), ("-8 °C", "-4 °C"), ("0.5", "0.2"), ("12,000 km", "6,000 km")])
def test_a_figure_counts_in_the_way_it_is_written(written, half):
    made = figure(written)
    assert made.at(0.5) == half and made.at(1.0) == written


@pytest.mark.parametrize("words", ["08:49", "3.14.1", "2026-12-30", "007", "1984", "soon", "", "v2", "12/30", "1e+21", "10 to 20", "—"])
def test_what_is_no_amount_does_not_count(words):
    assert figure(words) is None


def test_a_year_with_a_unit_is_an_amount_and_never_minus_nothing():
    assert figure("1984", "MB") is not None and figure("1984 MB") is not None
    assert figure("-3").at(0.01) == "0"


def stats(*items):
    return PAYLOADS["stats"].model_validate({"items": list(items)})


def test_a_tile_counts_up_and_goes_on_from_where_it_stood(app, moving):  # noqa: F811
    view = VIEWS["stats"](stats({"label": "CPU", "value": 80, "unit": "W", "percent": 80}), themes.resolve("aurelia"))
    view.resize(260, 100)
    view.show()
    item = view.data.items[0]
    view.set_populate(0.0)
    assert view._growing is None
    view.set_populate(0.2)
    seen = set()
    assert until(app, lambda: seen.add(view._so_far(item)[0]) or view.grown >= 1.0, 3)
    assert len(seen) > 3 and view._so_far(item) == ("80", 80.0)
    view.set_data(stats({"label": "CPU", "value": 20, "unit": "W", "percent": 20}, {"label": "Fan", "value": 900}), "info")
    first, new = view.data.items
    assert view._so_far(first)[0] == "80" and view._so_far(new)[0] == "900"     # from where it was; what is new is simply there
    view._growing.setCurrentTime(COUNT_MS // 4)
    between = float(view._so_far(first)[0])
    assert 20 < between < 80
    view.set_data(stats({"label": "CPU", "value": 60, "unit": "W", "percent": 60}), "info")
    assert abs(float(view._so_far(view.data.items[0])[0]) - between) <= 1       # no jump back when a newer one comes on the way
    view.hide()
    assert view.grown == 1.0 and view._growing.state() == view._growing.State.Stopped
    view.set_data(stats({"label": "CPU", "value": 5}), "info")
    assert view._so_far(view.data.items[0])[0] == "5"


def test_a_figure_under_the_hand_or_without_motion_is_right_at_once(app, moving):  # noqa: F811
    view = VIEWS["stats"](stats({"label": "Paint", "value": 8}), themes.resolve("aurelia"))
    view.counts_on = False
    view.show()
    view.set_data(stats({"label": "Paint", "value": 20}), "info")
    assert view._so_far(view.data.items[0])[0] == "20"
    small.on, view.counts_on = False, True
    view.set_populate(0.5)
    view.set_data(stats({"label": "Paint", "value": 30}), "info")
    assert view._so_far(view.data.items[0])[0] == "30" and view._growing is None
    view.hide()


# -- line by line
def test_lines_come_whole_and_all_in_time():
    assert POPULATE_MS < 250
    assert [unrolled(part, 0, 160) for part in (0, 0.05, 0.11, 0.5, 1)] == [16, 16, 32, 80, 160]
    rows = [(50, 74), (74, 125), (125, 149)]
    ends = [unrolled(n / 20, 6, 149, rows) for n in range(21)]
    assert ends == sorted(ends) and set(ends) == {50, 74, 125, 149}
    assert unrolled(0.5, 0, 1000, [(0, 1000)]) == 512          # one long thing: evenly, and not all at the end


def inked(picture, top, bottom):
    return any(picture.pixelColor(x, y).alpha() for y in range(top, bottom) for x in range(0, picture.width(), 2))


def drawn(view):
    picture = QImage(view.size(), QImage.Format.Format_ARGB32_Premultiplied)
    picture.fill(0)
    view.render(picture, QPoint(), QRegion(), view.RenderFlag.DrawChildren)      # without a background
    return picture


def test_the_text_of_a_window_comes_from_the_top(app, moving):  # noqa: F811
    words = "A long value that needs several lines of its window, and is there line by line and not at once. "
    data = PAYLOADS["entity_card"].model_validate({"kind": "generic", "name": "Note", "fields": [{"key": "a", "label": "Said", "value": words}, {"key": "b", "label": "By", "value": "Sam"}]})
    view = VIEWS["entity_card"](data, themes.resolve("aurelia"))
    view.resize(300, 260)
    view.layout(view._area())
    whole = drawn(view)
    view.set_populate(0.5)
    half = drawn(view)
    foot = round(max(r.bottom() for r in view.regions.values()))
    middle = round(unrolled(0.5, 6, foot, view.rows_at()))
    assert inked(half, 6, middle - 20) and not inked(half, middle + 2, view.height()) and inked(whole, middle + 2, foot)
    assert half.copy(0, 0, 300, middle - 4) == whole.copy(0, 0, 300, middle - 4)        # as it will stay: nothing fades or moves
    assert view.populate == 0.5
    small.on = False
    assert drawn(view) != half


# -- the waveform
def test_the_stream_knows_how_loud_it_is_at_the_ear(app):  # noqa: F811
    stream = natural._Stream(app)
    second = natural.RATE
    loud = (np.sin(np.arange(second) * 0.2) * 6000).astype("<i2").tobytes()
    stream.feed(loud, False)
    assert stream.loudness() == 0.0                         # made, and not yet handed out
    stream.readData(len(loud))
    assert 0.65 < stream.loudness() < 0.75
    stream.readData(4000)                                   # the next part is late: silence
    assert stream.loudness() < 0.7 and stream.loudness(4000) > 0.65
    for _ in range(12):
        stream.feed(loud, False)
        stream.readData(len(loud))
    assert len(stream._given) <= 4 * second                 # and only the last of it is kept


def test_a_voice_that_says_nothing_has_no_loudness(app):  # noqa: F811
    voice = natural.NaturalVoice()
    assert voice.loudness() is None

    class Sink:
        def bufferSize(self):
            return 9600

        def bytesFree(self):
            return 0
    voice._sink, voice._buffer = Sink(), natural._Stream(voice)
    voice._buffer.feed(b"\xff\x3f" * 4800 + bytes(9600), True)
    voice._buffer.readData(19200)
    assert voice.loudness() == 1.0                          # what is still in the loudspeaker was not heard: she is loud until then
    voice._sink = None


def test_the_trail_sinks_and_lies_flat():
    trail = Trail(5)
    trail.add(1.0)
    trail.add(2.0)
    trail.add(-1.0)
    assert list(trail.levels) == [0, 0, 1, 1, 0]
    steps = 0
    while trail.sink():
        steps += 1
    assert 3 < steps < 20 and not any(trail.levels)


def test_the_caption_moves_with_her_voice_and_rests_with_it(app, hud):  # noqa: F811
    wave, caption = hud.features.all["motion"].wave, hud.manager.caption
    hud._real_voice = voice = Loud()
    assert not wave.clock.isActive()                        # no caption, no clock
    caption.say("It is due Friday.", controls=False)
    assert wave.clock.isActive() and wave.isHidden()
    wave.step()
    assert wave.isHidden() and wave.clock.interval() > FRAME_MS
    voice.now = 0.8
    wave.step()
    assert wave.isVisible() and wave.clock.interval() == FRAME_MS and wave.trail.levels[-1] == pytest.approx(0.8 ** 0.6) and wave.kind == "accent"
    voice.now = 0.1
    wave.step()
    assert wave.trail.levels[-1] < 0.3
    voice.now = None
    for _ in range(25):
        wave.step()
    assert wave.isHidden() and wave.clock.interval() > FRAME_MS
    caption.hide()
    assert not wave.clock.isActive()


def test_when_the_person_speaks_it_is_their_voice(app, hud):  # noqa: F811
    feature = hud.features.all["motion"]
    hud._real_voice = voice = Loud()
    voice.now = 0.9
    ear = hud.hearing
    ear.detector.speaking, ear.detector.level = True, 0.4
    assert feature.heard_now() == (0.9, "accent")           # the microphone is shut: what was measured last means nothing
    ear.mode = "open"
    assert feature.heard_now() == (0.4, "text")
    ear.detector.speaking = False
    voice.now = None
    assert feature.heard_now() is None                      # a noise in the room is nobody speaking


def test_the_computers_own_voice_gets_no_made_up_waveform(app, hud):  # noqa: F811
    hud.manager.caption.say("Hello.", controls=False)
    wave = hud.features.all["motion"].wave
    wave.step()
    assert hud.features.all["motion"].heard_now() is None and wave.isHidden()


def test_the_waveform_keeps_off_the_buttons_and_the_name(app, hud):  # noqa: F811
    hud._real_voice = voice = Loud()
    voice.now = 0.5
    wave, caption = hud.features.all["motion"].wave, hud.manager.caption
    caption.say("One.", tag="AURELIA  ·  A STORY  ·  1/3")
    wave.step()
    assert wave.isVisible() and wave.geometry().right() < min(box.left() for box in caption._buttons().values())
    caption.say("Two.", tag="AURELIA  ·  " + "W" * 60 + "  ·  2/3")
    wave.step()
    assert wave.isHidden()


def test_the_bar_shows_what_the_microphone_hears_only_while_it_listens(app, hud):  # noqa: F811
    hud.bar.open(listening=True)
    hud.bar.set_level(0.9)
    assert hud.bar.trail.levels[-1] > 0.9
    listening = hud.bar.grab().toImage()
    hud.bar.listening = False
    assert hud.bar.grab().toImage() != listening
    hud.bar.open(listening=True)
    assert not any(hud.bar.trail.levels)
    hud.bar.dismiss()


# -- the silent notice
def test_only_a_silent_notice_lights_the_corners_and_once(app, hud):  # noqa: F811
    pulse = hud.features.all["motion"].pulse
    hud.manager.caption.say("Working.", tag="WORKING", controls=False)
    assert all(corner.isHidden() for corner in pulse.corners)
    hud.quiet, hud.heard = True, ()
    hud.remark("The battery is at 9 percent.")
    assert all(corner.isVisible() for corner in pulse.corners) and not hud.said
    assert until(app, lambda: all(corner.isHidden() for corner in pulse.corners), 3)
    assert hud.manager.caption.isVisible() and pulse.run.state() == pulse.run.State.Stopped


# -- the scanline
def scan_seen(bench, frames):
    places = []
    for _ in range(frames):
        bench.run()
        places.append(bench.reticle.scan.y() if bench.reticle.scan.isVisible() else None)
    return places


@pytest.fixture
def bench():
    made = []
    yield lambda **options: made.append(Bench(**options)) or made[-1]
    for one in made:
        one.reticle.close()


def test_the_line_goes_over_it_again_and_again_only_while_it_is_analysed(bench):
    one = bench()
    one.on(Target("image", (100, 100, 400, 300)))
    one.run(60)
    assert not one.reticle.scan.isVisible() and set(scan_seen(one, 30)) == {None}
    one.reticle.set_scanning(True)
    seen = scan_seen(one, 200)
    down = [y for y in seen if y is not None]
    assert min(down) <= 105 and max(down) >= 100 + 300 - 26 - 5 and None in seen
    assert sum(b < a for a, b in zip(down, down[1:])) >= 1   # it began again
    one.reticle.set_scanning(False)
    one.run(2)
    assert set(scan_seen(one, 30)) == {None}


def test_no_line_without_motion_over_private_things_or_over_nothing(bench):
    still = bench(motion=False)
    still.on(Target("image", (100, 100, 400, 300)))
    still.reticle.set_scanning(True)
    assert set(scan_seen(still, 100)) == {None}
    one = bench()
    one.reticle.set_scanning(True)
    assert set(scan_seen(one, 60)) == {None}
    one.on(Target("field", (100, 100, 400, 300), private=True))
    one.run(40)
    assert set(scan_seen(one, 100)) == {None}


def test_where_no_picture_can_hold_the_line_nobody_is_told_of_it(bench, monkeypatch):
    monkeypatch.setattr("aurelia.reticle.window.keep_out_of_captures", lambda piece: getattr(piece, "kept_out", False))   # asked whenever it comes up
    one, told = bench(), []
    one.on(Target("image", (100, 100, 400, 300)))
    one.run(120)
    one.reticle.scan.kept_out = True
    one.reticle.placed.connect(lambda: told.append(1))
    one.reticle.set_scanning(True)
    one.reticle.scan.kept_out = True                               # coming up asks the desktop, and one without screens says no
    one.run(40)
    assert one.reticle.scan.isVisible() and len(told) <= 1         # once, as it begins
    one.reticle.scan.kept_out = False
    one.run(5)
    assert len(told) >= 4


def rest_on(hud, target):
    hud._on = Focus(target, True) if target is not None else Focus(None)
    hud.features.tell("focused", None)


def test_the_line_runs_for_the_states_that_are_work_and_stops_with_them(app, hud):  # noqa: F811
    feature, scholar = hud.features.all["motion"], hud.research.scholar
    target = Target("image", (100, 100, 400, 300))
    look = scholar.look = Look(target, ("k",), 0.0, state="analyzing")
    rest_on(hud, target)
    assert hud.reticle._scans is not None and feature._check.isActive()
    for state, runs in (("named", False), ("researching", True), ("ready", False), ("nothing", False)):
        look.state = state
        hud.research._told.emit("state", look)
        assert (hud.reticle._scans is not None) is runs, state
    assert not feature._check.isActive()
    look.state = "researching"
    hud.research._told.emit("state", look)
    rest_on(hud, Target("word", (900, 700, 60, 20)))         # the pointer is on something else: that is not what is worked at
    assert hud.reticle._scans is None
    rest_on(hud, target)
    assert hud.reticle._scans is not None
    feature._work = (look, "researching", feature._work[2] - 60)       # it hangs: the line does not claim otherwise for ever
    feature._judge()
    assert hud.reticle._scans is None
    scholar.look = None


def test_talking_with_her_is_no_analysis_and_an_order_about_a_picture_is(app, hud):  # noqa: F811
    target = Target("image", (100, 100, 400, 300))
    rest_on(hud, target)
    hud.reticle.set_state("think")
    hud.features.tell("focused", None)
    assert hud.reticle._scans is None
    look, proof = Look(target, ("k",), 0.0, state="ready"), hud.research.proof
    waiting = []
    hud.research._on_scholar = waiting.append
    proof.subject = lambda of=None: Subject("a lake", np.zeros((9, 9, 3), np.uint8), look)
    proof._whole = lambda subject: subject
    hud.hear("is this real?", typed=True)
    assert waiting and hud.reticle._scans is not None
    proof._done()
    assert hud.reticle._scans is None


# -- standing still
def test_less_motion_and_the_switch_stop_all_of_it(app, hud):  # noqa: F811
    feature = hud.features.all["motion"]
    target = Target("image", (100, 100, 400, 300))
    hud.research.scholar.look = Look(target, ("k",), 0.0, state="researching")
    rest_on(hud, target)
    hud._real_voice = voice = Loud()
    voice.now = 0.5
    hud.manager.caption.say("Hello.", controls=False)
    feature.wave.step()
    assert feature.wave.isVisible() and hud.reticle._scans is not None and small.on
    hud.reticle.set_motion(False)                           # the person asks the system for less motion
    feature.tick(0)
    assert feature.wave.isHidden() and not feature.wave.clock.isActive() and hud.reticle._scans is None and not small.on
    hud.quiet, hud.heard = True, ()
    hud.remark("The disk is nearly full.")
    assert all(corner.isHidden() for corner in feature.pulse.corners) and not feature.wave.clock.isActive()
    hud.reticle.set_motion(True)
    feature.tick(0)
    assert small.on and feature.wave.clock.isActive() and hud.reticle._scans is not None
    hud.hear("turn off the small animations", typed=True)
    assert not feature.on and feature.wave is None and not small.on and hud.reticle._scans is None and not feature._check.isActive()
    hud.manager.caption.say("Still here.", controls=False)
    hud.research._told.emit("state", hud.research.scholar.look)
    assert hud.reticle._scans is None
    hud.hear("turn on small animations", typed=True)
    assert small.on and feature.wave is not None
    hud.research.scholar.look = None
