"""A ball in flight: found by how it moves, confirmed by the finder, and followed to where it goes."""

import numpy as np
import pytest

pytest.importorskip("cv2")
import cv2                                                                      # noqa: E402

from aurelia.mind.flight import Flights, flies                                  # noqa: E402

WIDE, TALL = 960, 540


def ground(seed=3):
    noise = np.random.default_rng(seed).integers(40, 130, (90, 200, 3), np.uint8)
    return cv2.resize(noise, (WIDE + 600, TALL), interpolation=cv2.INTER_CUBIC)


def place(n):
    return 80 + 26 * n, 430 - 30 * n + 0.85 * n * n


def picture(n, pan=0, ball=True, bars=0):
    out = ground()[:, pan * n:pan * n + WIDE].copy()
    if ball:
        x, y = place(n)
        cv2.circle(out, (int(x), int(y)), 9, (240, 245, 250), -1, cv2.LINE_AA)
    if bars:
        out[:, :bars] = out[:, -bars:] = 0
    return out


def confirm(flights, n, off=0.0):
    """The finder knows the ball in the close look, and nothing else."""
    sheet, where = flights.closer()
    if sheet is None:
        return
    x, y = place(n)
    seen = []
    for path, a, b, much in where:
        if np.hypot(path.points[-1][1] / flights._scale - x, path.points[-1][2] / flights._scale - y) < 15:
            side = 18 * flights._scale * much
            seen.append(("Sports ball", 0.5, (a - side / 2, b - side / 2, side, side)))
    flights.answered(where, seen)


def fly(pictures=26, **how):
    flights, right, shown = Flights(), 0, 0
    for n in range(pictures):
        flights.next(picture(n, **how), n / 15)
        if n % 3 == 2:
            confirm(flights, n)
        if (path := flights.best) is not None and flights.seen(path):
            flights.kept = path.number
            x, y, w, h = flights.box(path)
            shown += 1
            right += np.hypot(x + w / 2 - place(n)[0], y + h / 2 - place(n)[1]) < 20
    return flights, right, shown


@pytest.mark.parametrize("how", [{}, {"pan": 9}, {"pan": 9, "bars": 60}])
def test_a_ball_is_followed_also_when_the_camera_turns(how):
    flights, right, shown = fly(**how)
    assert shown >= 14 and right >= 0.9 * shown
    came, goes = flights.way(flights.best)
    assert len(came) > 10 and len(goes) == 5
    x, y = place(25 + 0.4 * 15)
    assert np.hypot(goes[-1][0] - x, goes[-1][1] - y) < 60       # the curve of its flight, not a straight line


@pytest.mark.parametrize("times", [2, 3])
def test_a_video_that_stutters_loses_no_ball(times):
    """The computer is busy, and the video shows the same picture two or three times running."""
    flights, right, shown = Flights(), 0, 0
    for n in range(26 * times):
        real = n // times
        flights.next(picture(real), n / 30)
        if n % 6 == 5:
            confirm(flights, real)
        if (path := flights.best) is not None and flights.seen(path):
            flights.kept = path.number
            x, y, w, h = flights.box(path)
            shown += 1
            right += np.hypot(x + w / 2 - place(real)[0], y + h / 2 - place(real)[1]) < 20
    assert shown >= 14 * times and right >= 0.9 * shown


def test_a_slow_finder_knows_the_next_throw_by_the_last():
    """Its answer comes when the ball is gone. The one that is thrown after that looks the same."""
    flights, shown = Flights(), 0
    for n in range(26):
        flights.next(picture(n), n / 18)
    for n in range(26, 52):                     # it is out of the picture
        flights.next(picture(n, ball=False), n / 18)
    assert not flights.paths or flights.best is None
    x, y = place(12)
    flights.told([("Sports ball", 0.6, (x - 8, y - 8, 16, 16))], 12 / 18)
    assert flights.best is None                 # nothing flies now
    for n in range(26):
        flights.next(picture(n), (52 + n) / 18)
        shown += flights.best is not None and np.hypot(*(np.array(flights.box(flights.best)[:2]) + np.array(flights.box(flights.best)[2:]) / 2 - place(n))) < 20
    assert shown >= 12


def test_who_asks_for_the_ball_is_believed_until_the_finder_says_no():
    flights, taken = Flights(), 0
    flights.asked_for, flights.patience = True, 12.0            # a slow computer
    for n in range(20):
        flights.next(picture(n), n / 18)
        taken += flights.best is not None
    assert taken >= 8
    for _ in range(4):                          # it looked, and knows no ball there
        flights.answered([(path, 0.0, 0.0, 1.0) for path in flights.paths], [])
    assert flights.best is None


def test_what_goes_along_under_a_ball_is_its_shadow():
    """Both fly smoothly, side by side. With a slow finder and somebody who speaks of a ball the upper one is taken."""
    from aurelia.mind.flight import Path
    flights = Flights()
    def path(number, x, y, size, rise):
        points = [(n / 12, x + 24.0 * n, y - rise * n + 0.5 * n * n, size) for n in range(12)]
        out = Path(number, seen=12, clear=0.5, size=size, at=11 / 12)
        out.points.extend(points)
        out.where.extend(p[:3] for p in points[-5:])
        return out
    ball, shadow = path(1, 50, 200, 30, 12), path(2, 52, 310, 14, 5.5)
    flights.paths, flights.at = [shadow, ball], 11 / 12
    assert flights.best is None                 # nobody spoke of one
    flights.asked_for = True
    assert flights.best is None                 # and a quick finder is waited for
    flights.patience = 12.0
    assert flights.best is ball and shadow.known == 0


def test_the_ball_is_remembered_as_it_was_when_it_was_looked_at():
    """While the finder looked, the path went over to something else: that thing's colour is not the ball's."""
    flights = Flights()
    for n in range(10):
        flights.next(picture(n), n / 15)
    sheet, where = flights.closer(1)
    path, x, y, much = where[0]
    before = path.colour.copy()
    path.colour = np.zeros(3)
    flights.answered(where, [("Sports ball", 0.6, (x - 10, y - 10, 20, 20))])
    assert np.allclose(flights.looks[-1][0], before)


def test_what_the_finder_does_not_confirm_is_never_called_a_ball():
    flights = Flights()
    for n in range(24):
        flights.next(picture(n), n / 15)
        assert flights.best is None


def test_the_next_throw_is_known_by_its_looks():
    flights, _, shown = fly()
    assert shown and flights.looks
    for n in range(12):                                         # it is gone for a while
        flights.next(picture(0, ball=False), 2 + n / 15)
    assert not any(flights.seen(p) and p.known for p in flights.paths)
    seen = 0
    for n in range(20):
        flights.next(picture(n), 3 + n / 15)
        path = flights.best
        seen += path is not None and flights.seen(path)
    assert seen >= 8


def test_a_still_picture_and_a_new_scene_have_no_flights():
    flights = Flights()
    for n in range(8):
        flights.next(picture(0, ball=False), n / 15)
    assert not flights.paths
    fresh = np.random.default_rng(9).integers(0, 255, (TALL, WIDE, 3), np.uint8)
    flights.next(cv2.GaussianBlur(fresh, (0, 0), 3), 1.0)
    assert not flights.paths and flights.best is None


@pytest.mark.parametrize("words, yes", [("the ball", True), ("that frisbee", True), ("the soccer ball", True), ("the white car", False), ("the ballroom", False)])
def test_who_means_a_ball(words, yes):
    assert flies(words) is yes
