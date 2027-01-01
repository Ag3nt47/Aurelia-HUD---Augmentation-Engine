"""What is looked at from close by, and by whose turn."""

from types import SimpleNamespace

import numpy as np

from aurelia.mind import closeup
from aurelia.mind.closeup import Closeups
from aurelia.mind.nets import Written

PICTURE = np.full((1080, 1920, 3), 160, np.uint8)


def holds(cut, box):
    return cut[0] <= box[0] and cut[1] <= box[1] and cut[0] + cut[2] >= box[0] + box[2] and cut[1] + cut[3] >= box[1] + box[3]


class Reader:
    """Reads what stands wholly in the piece it is given, and the end of what stands there in part, where ``halves`` says so."""

    def __init__(self, *there, halves=()):
        self.there, self.halves, self.asked = there, dict(halves), []

    def writing(self, picture, least, longest, letters="", soon=False):
        self.asked.append((picture.shape[1], picture.shape[0], longest))
        return [Written(text, 0.95, (x + w / 2, y + h / 2), (w, h), 0.0) for text, (x, y, w, h) in self.there]


def test_a_found_piece_is_cut_out_with_enough_about_it():
    """Half of a number was found: the cut shows the whole of it."""
    half = (800, 400, 30, 60)
    cut, = Closeups().next(PICTURE, [], [half], 0.0)
    assert holds(cut, (770, 400, 60, 60)) and holds(cut, (800, 400, 60, 60))
    assert 2.5 * 60 <= cut[3] <= 4 * 60


def test_a_long_line_is_not_lost_in_a_square():
    cut, = Closeups().next(PICTURE, [], [(300, 400, 500, 30)], 0.0)
    assert holds(cut, (300, 400, 500, 30)) and cut[3] < 160


def test_by_turns_over_vehicles():
    cars = [("red car", (100, 300, 300, 200), 1), ("car", (600, 300, 300, 200), 2), ("car", (1200, 300, 300, 200), 3)]
    close, first = Closeups(), set()
    for turn in range(2):
        cuts = close.next(PICTURE, cars, [], turn * 0.5)
        assert 1 <= len(cuts) <= 2
        first |= {number for cut in cuts for _, box, number in cars if holds(cut, box)}
    assert first == {1, 2, 3}


def test_a_vehicle_is_looked_at_in_other_parts_each_time():
    close = Closeups()
    cuts = [cut for turn in range(6) for cut in close.next(PICTURE, [("car", (400, 300, 600, 300), 1)], [], turn * 0.5)]
    assert len(set(cuts)) == 6


def test_what_was_read_is_left_alone_and_what_never_comes_out_is_given_up():
    close = Closeups()
    assert close.next(PICTURE, [], [((500, 500, 60, 50), True)], 0.0) == []
    assert close.next(PICTURE, [], [SimpleNamespace(box=(500, 500, 60, 50), settled=True)], 0.5) == []
    close = Closeups()
    looks = sum(len(close.next(PICTURE, [], [(500, 500, 60, 50)], turn * 0.5)) for turn in range(12))
    assert looks == closeup.TIMES


def test_a_slow_computer_looks_less_often():
    cars = [("car", (100 + 400 * n, 300, 300, 200), n + 1) for n in range(4)]
    close = Closeups(budget_ms=150)
    for _ in range(30):
        close.took(300)
    looks = [len(close.next(PICTURE, cars, [], turn * 0.5)) for turn in range(10)]
    assert max(looks) == 1 and 4 <= sum(looks) <= 6


def test_a_vehicle_that_was_read_waits_and_people_that_bear_nothing_come_last():
    close = Closeups()
    cars = [("car", (100, 300, 300, 200), 1), ("person", (900, 300, 120, 300), 2)]
    cut = close.next(PICTURE, cars, [], 0.0)
    assert holds(cut[0], cars[0][1])
    for one in cut:
        close.told(one, [Written("36", 0.95, (200, 400), (40, 40), 0.0)] if holds(one, cars[0][1]) else [])
    cut = close.next(PICTURE, [*cars, ("car", (1300, 300, 300, 200), 3)], [], 0.5)
    assert holds(cut[0], (1300, 300, 300, 200))


def test_read_gives_the_places_in_the_whole_picture_and_no_word_that_was_cut_through():
    nets = Reader(("36", (100, 80, 50, 50)), ("TYR", (270, 100, 60, 20)))
    got = closeup.read(nets, PICTURE, (1000, 500, 300, 200))
    assert [(one.text, one.box) for one in got] == [("36", (1100, 580, 50, 50))]
    assert nets.asked == [(300, 200, round(320 * 1.5 ** 0.5))]


def test_at_the_edge_of_the_picture_nothing_is_cut_through():
    got = closeup.read(Reader(("TYR", (270, 100, 60, 20))), PICTURE, (1620, 500, 300, 200))
    assert [one.text for one in got] == ["TYR"]


def test_one_figure_by_itself_is_looked_at_again_with_what_is_beside_it():
    class Halves:
        looks = 0

        def writing(self, picture, *_, **__):
            self.looks += 1
            middle = (picture.shape[1] / 2, picture.shape[0] / 2)
            return [Written("2", 0.9, middle, (30, 50), 0.0) if self.looks == 1 else Written("32", 0.97, (middle[0] - 15, middle[1]), (60, 50), 0.0)]
    nets = Halves()
    assert [one.text for one in closeup.read(nets, PICTURE, (400, 400, 500, 500))] == ["32"] and nets.looks == 2


def test_a_real_single_figure_stays():
    nets = Reader(("7", (230, 220, 40, 60)))
    assert "7" in [one.text for one in closeup.read(nets, PICTURE, (400, 400, 500, 500))]
