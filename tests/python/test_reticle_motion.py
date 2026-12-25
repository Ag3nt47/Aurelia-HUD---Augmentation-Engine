"""The reticle's timing, frame by frame."""

import math

import pytest

from aurelia.reticle.motion import Follower, Phase, Sequence, Timing, along, decipher, trace

T = Timing()


def chase(fps, seconds):
    follower = Follower(T)
    follower.step((0, 0), 0)
    for frame in range(1, round(fps * seconds) + 1):
        follower.step((1000, 0), frame * 1000 / fps)
    return follower


def test_the_ring_covers_014_of_the_way_in_a_frame_at_60():
    assert chase(60, 1 / 60).at[0] == pytest.approx(140)


@pytest.mark.parametrize("fps", [30, 62.5, 120, 144])
def test_it_is_as_fast_on_a_slow_screen_as_on_a_quick_one(fps):
    assert chase(fps, 0.4).at[0] == pytest.approx(chase(60, 0.4).at[0], abs=3)


def test_ghosts_trail_in_order_and_are_gone_at_rest():
    follower = chase(60, 0.15)
    spots = follower.ghosts()
    assert len(spots) == 7 and all(spots)
    xs = [follower.at[0], *(x for x, _ in spots)]
    assert xs == sorted(xs, reverse=True)
    settled = chase(60, 2)
    assert settled.still and settled.at == (1000, 0) and settled.ghosts() == [None] * 7


def test_fringes_only_in_a_fast_sweep():
    def sweep(speed):
        follower = Follower(T)
        for frame in range(30):
            follower.step((speed * frame / 60, 0), frame * 1000 / 60)
        return follower.fringe()
    assert sweep(500) == (0, 0)
    assert sweep(6000) == (3, 0)
    assert 1 <= sweep(2500)[0] < 3


def run(sequence, until, start=0.0, frame=1000 / 60):
    """The phase drawn in each frame."""
    now, seen = start, []
    while now < until:
        sequence.step(now)
        seen.append((round(now), sequence.phase))
        now += frame
    return seen


def test_two_frames_of_glitch_then_160_ms_then_120_ms():
    sequence = Sequence(T)
    sequence.enter(True, 0)
    seen = [phase for _, phase in run(sequence, 600)]
    count = {phase: seen.count(phase) for phase in Phase}
    assert count[Phase.FLASH] == 2
    assert count[Phase.ACQUIRE] == pytest.approx(160 / 16.7, abs=1)
    assert count[Phase.LOCK] == pytest.approx(120 / 16.7, abs=1)
    assert seen[-1] is Phase.LOCKED


def test_it_waits_in_amber_until_the_target_is_clearly_meant():
    sequence = Sequence(T)
    sequence.enter(False, 0)
    assert run(sequence, 1000)[-1][1] is Phase.ACQUIRE
    assert sequence.gap(1000, 60) == T.hold_gap and not sequence.busy(1000)
    sequence.confirm(True)
    assert run(sequence, 1300, 1000)[-1][1] is Phase.LOCKED


def test_the_brackets_only_ever_close_in_and_end_flush():
    sequence = Sequence(T)
    sequence.enter(True, 0)
    gaps, now = [], 0.0
    while now < 500:
        sequence.step(now)
        gaps.append(sequence.gap(now, 90))
        now += 1000 / 60
    assert gaps[0] == 30 and gaps[-1] == 0 and gaps == sorted(gaps, reverse=True)


def test_racing_over_many_targets_never_flashes_more_than_three_times_a_second():
    sequence, flashes = Sequence(T), 0
    for now in range(0, 1000, 50):
        sequence.enter(False, now)
        flashes += sequence.phase is Phase.FLASH
    assert flashes == 3


def test_without_motion_nothing_happens_over_time():
    sequence = Sequence(T, still=True)
    sequence.enter(True, 0)
    assert sequence.phase is Phase.LOCKED and sequence.gap(0, 90) == 0 and not sequence.busy(0)
    assert decipher("notes.txt", sequence.told(0)) == "notes.txt"


@pytest.mark.parametrize("label", ["OK", "Save file", "x" * 80, ""])
def test_a_label_settles_from_the_front_and_in_time(label):
    looks = [decipher(label, ms) for ms in range(0, 400, 40)]
    assert looks[-1] == label
    settled = [next((i for i, (a, b) in enumerate(zip(look, label)) if a != b), min(len(look), len(label))) for look in looks]
    assert all(len(look) <= len(label) for look in looks) and settled[-1] == len(label)
    if len(label) > 5:
        assert looks[0] != looks[1] != label  # the glyphs do cycle


@pytest.mark.parametrize("start,end", [((0, 0), (40, -60)), ((0, 0), (-90, -30)), ((5, 5), (5, 90)), ((0, 0), (4, 80)), ((0, 0), (50, 0)), ((3, 3), (3, 3))])
def test_a_tether_has_only_straight_and_45_degree_parts(start, end):
    points = trace(start, end)
    assert points[0] == start and points[-1] == end
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        assert ax == bx or ay == by or abs(bx - ax) == pytest.approx(abs(by - ay))
    whole = sum(math.dist(a, b) for a, b in zip(points, points[1:]))
    half = along(points, 0.5)
    assert sum(math.dist(a, b) for a, b in zip(half, half[1:])) == pytest.approx(whole / 2)
    assert along(points, 1)[-1] == pytest.approx(end)


def test_constants_that_make_no_sense_are_refused():
    for wrong in ({"lerp": 0}, {"ghosts": 40}, {"sweep": "sideways"}):
        with pytest.raises(ValueError):
            Timing(**wrong)
