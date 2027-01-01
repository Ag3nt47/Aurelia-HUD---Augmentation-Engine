"""The single figure beside a destination."""

import numpy as np

from aurelia.mind import line_number as ln

PICTURE = np.zeros((400, 600, 3), np.uint8)
TRAM, BOARD = (200.0, 50.0, 200.0, 320.0), (260.0, 80.0, 110.0, 22.0)


def reader(*said):
    answers = iter(said)
    return lambda cut: next(answers, ("", 0.0))


def test_the_board_is_wide_and_high_up_on_the_vehicle():
    found = [(BOARD, True), ((270.0, 300.0, 60.0, 20.0), True), ((262.0, 84.0, 20.0, 30.0), False), ((20.0, 80.0, 110.0, 22.0), True)]
    assert ln.boards(found, TRAM) == [BOARD]


def test_several_cuts_have_to_agree():
    got = ln.beside(reader(("22", 0.95), ("", 0.0), ("22", 0.97)), PICTURE, BOARD)
    assert got is not None and got[1:] == ("22", 0.97) and got[0][0] + got[0][2] < BOARD[0]
    assert ln.beside(reader(("22", 0.95), ("27", 0.96)), PICTURE, BOARD) is None
    assert ln.beside(reader(("22", 0.7), ("22", 0.8)), PICTURE, BOARD) is None


def test_a_post_is_not_soon_a_one():
    assert ln.beside(reader(("1", 0.95), ("1", 0.97)), PICTURE, BOARD) is None
    assert ln.beside(reader(("1", 0.95), ("1", 0.97), ("1", 0.94)), PICTURE, BOARD) is not None


def test_a_word_is_no_line_and_the_edge_of_the_picture_is_no_harm():
    assert ln.beside(reader(*[("TAXI", 0.99)] * 6), PICTURE, BOARD) is None
    assert ln.beside(reader(*[("7", 0.99)] * 6), PICTURE, (2.0, 2.0, 80.0, 20.0)) is None
