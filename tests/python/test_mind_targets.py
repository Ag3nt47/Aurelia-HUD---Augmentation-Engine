"""Every piece of lettering has its box from the moment it is seen."""

import numpy as np
import pytest

pytest.importorskip("cv2")
import cv2  # noqa: E402

from aurelia.mind.targets import CLEAR, DIM, LINKED, LOGGED, READ, SCAN, Targets  # noqa: E402


def street(shift=0, words=(("36", 60, 90, 2.0), ("BIRLA", 300, 60, 0.9), ("TYRES", 300, 92, 0.9))):
    picture = np.full((240, 640), 90, np.uint8)
    for text, x, y, size in words:
        cv2.putText(picture, text, (x + shift, y), cv2.FONT_HERSHEY_SIMPLEX, size, 250, 3)
    return picture


NUMBER, UPPER, LOWER = (55, 42, 85, 55), (296, 36, 92, 30), (296, 68, 98, 30)


def test_lettering_has_a_box_before_it_is_read():
    targets = Targets()
    targets.spotted(street(), [NUMBER, UPPER, LOWER, (5, 5, 6, 4)], 1.0)
    boards = targets.boards()
    assert len(boards) == 2 and {board.state for board in boards} == {SCAN}         # the sponsor's two lines are one sign, the number another
    assert targets.open == 3


def test_a_box_goes_along_and_knows_where_it_was():
    targets = Targets()
    targets.next(street(), 1.0)
    targets.spotted(street(), [NUMBER], 1.0)
    for n in range(1, 7):
        targets.next(street(6 * n), 1.0 + n / 10)
    board = targets.boards()[0]
    assert abs(board.box[0] - NUMBER[0] - 36) < 3
    assert targets.heard_at(NUMBER, "36", 0.98, 1.0) == board.key                   # read off the first picture, when it had long gone on
    assert targets.boards()[0].text == "36" and targets.boards()[0].state == READ


def test_it_is_looked_at_closely_and_then_cleared_up():
    targets = Targets()
    targets.spotted(street(), [NUMBER], 1.0)
    key, strip = targets.due(2.0)[0].key, np.zeros((20, 30, 3), np.uint8)
    targets.tell(key, "3G", 0.5)                                                    # something is written there, but what?
    assert [targets.looked(key, 2.0 + n, strip, n) for n in range(4)] == [False, False, False, True]
    assert targets.boards()[0].state == CLEAR and not targets.due(9.0)
    targets.cleared(key, "3?", 0.9)
    assert targets.boards()[0].state == DIM and targets.boards()[0].strip is not None
    targets.all[key].box = (55, 42, 130, 84)                                        # it has come nearer
    assert targets.due(10.0)[0].key == key
    targets.cleared(key, "36", 0.7)
    assert targets.boards()[0].text == "36" and targets.boards()[0].settled


def test_a_state_never_goes_back():
    targets = Targets()
    targets.spotted(street(), [NUMBER], 1.0)
    key = targets.boards()[0].key
    targets.tell(key, "36", 0.99)
    targets.mark([key], LINKED)
    targets.mark([key], LOGGED)
    targets.tell(key, "36", 0.99)
    assert targets.boards()[0].state == LINKED


def test_the_large_ones_have_room_first():
    targets = Targets()
    rng = np.random.default_rng(1).integers(0, 255, (700, 1200), dtype=np.uint8)
    targets.spotted(rng, [(20 + 60 * (n % 18), 20 + 40 * (n // 18), 30, 12) for n in range(40)], 1.0)
    targets.spotted(rng, [(100, 400, 200, 80)], 1.1)
    assert len(targets.all) == 32 and any(one.box[2] == 200 for one in targets.all.values())


def test_where_nothing_is_written_no_box_stays():
    targets = Targets()
    targets.spotted(street(), [NUMBER, UPPER], 1.0)
    bare = next(one.key for one in targets.all.values() if one.box[0] == NUMBER[0])
    targets.looked(bare, 2.0)
    targets.looked(bare, 3.0)                                                       # twice from close by, and not one letter
    assert len(targets.all) == 1
    targets.spotted(street(), [NUMBER, UPPER], 4.0)
    assert len(targets.all) == 1 and not targets.gone                               # it is not boxed again either


def test_a_box_goes_when_its_lettering_is_not_seen_any_more():
    targets = Targets()
    targets.spotted(street(), [NUMBER, UPPER], 1.0)
    targets.tell(next(one.key for one in targets.all.values() if one.box[0] == NUMBER[0]), "36", 0.99)
    for n in range(7):
        targets.spotted(street(), [], 2.0 + n)
    assert [one.text for one in targets.all.values()] == ["36"]                     # what was read is kept for longer
    for n in range(7):
        targets.spotted(street(), [], 10.0 + n)
    assert not targets.all


def test_what_was_found_a_second_ago_is_boxed_where_it_is_by_now_and_as_large():
    first = cv2.GaussianBlur(street(words=(("HOTEL", 100, 120, 1.6),)), (3, 3), 0)
    views = [cv2.warpAffine(first, np.float32([[1 + 0.02 * n, 0, 5 * n], [0, 1 + 0.02 * n, 0]]), (640, 240), borderMode=cv2.BORDER_REPLICATE) for n in range(11)]     # the camera comes closer and turns
    targets = Targets()
    for n, view in enumerate(views):
        targets.next(view, 1.0 + n / 10)
    targets.spotted(views[0], [(96, 78, 150, 48)], 1.0)                             # the look for lettering took a whole second
    x, y, w, h = targets.boards()[0].box
    assert abs(x - (96 * 1.2 + 50)) < 6 and abs(y - 78 * 1.2) < 6 and abs(w - 150 * 1.2) < 12


def test_a_box_is_not_shown_where_its_lettering_is_gone():
    targets = Targets()
    targets.next(street(), 1.0)
    targets.spotted(street(), [NUMBER], 1.0)
    for n in range(1, 6):
        targets.next(np.full((240, 640), 90, np.uint8), 1.0 + n / 10)               # another scene
    assert not targets.boards()


def test_several_smeared_readings_have_the_whole_of_it_between_them():
    targets = Targets()
    targets.spotted(street(), [NUMBER], 1.0)
    for text in ("HILLS TRAMO TOUR", "HILLS TIIMCAR TOUR", "HILLS TRAMCAR TOUH"):
        targets.tell("t1", text, 0.62)
    assert not targets.boards()[0].settled
    targets.tell("t1", "HILLS TRAMCAE TOUN", 0.6)
    assert targets.boards()[0].settled and targets.boards()[0].text == "HILLS TRAMCAR TOUR"


def test_what_was_read_from_afar_is_read_again_from_near():
    targets = Targets()
    targets.spotted(street(), [NUMBER], 1.0)
    targets.tell("t1", "7095", 0.95)
    targets.looked("t1", 1.0)
    assert not targets.due(3.0)
    one = targets.all["t1"]
    one.box = (*one.box[:3], one.box[3] * 1.5)
    assert targets.due(3.0) == [one]


def test_a_look_that_took_longer_than_is_remembered_boxes_nothing_beside_its_sign():
    targets = Targets()
    for n in range(80):
        targets.next(street(n % 40), 1.0 + n / 10)                                  # the first seconds are forgotten by now
    targets.spotted(street(), [NUMBER], 1.0)
    assert [round(board.box[0]) for board in targets.boards()] == [NUMBER[0] + 39]    # where it stands now, and not where it was
    targets.spotted(street(20), [(NUMBER[0] + 20, *NUMBER[1:])], 7.0)
    assert len(targets.boards()) == 1


def test_three_shops_in_a_row_are_three_signs_and_one_sign_of_two_lines_is_one():
    targets = Targets()
    picture = np.random.default_rng(3).integers(0, 255, (400, 900), np.uint8)
    banner, red, board, above, below = (20, 40, 40, 160), (80, 40, 44, 170), (150, 60, 200, 50), (420, 60, 180, 40), (430, 112, 160, 38)
    targets.spotted(picture, [banner, red, board, above, below], 1.0)
    groups = sorted(len(one.members) for one in targets.boards())
    assert groups == [1, 1, 1, 2]


def test_a_flag_is_known_at_once_and_is_no_line_of_the_sign_beside_it():
    targets = Targets()
    targets.spotted(street(), [(55, 42, 85, 55)], 1.0)
    key = targets.emblem(street(words=(("70", 60, 90, 1.6), ("X", 200, 90, 1.6))), (195, 42, 60, 55), "flag", "BR", 1.0)
    flag = next(one for one in targets.boards() if one.key == key)
    assert flag.kind == "flag" and flag.text == "BR" and flag.settled and len(targets.boards()) == 2
    for n in range(20):                                                             # no finder of letters sees it again
        targets.spotted(street(), [(55, 42, 85, 55)], 1.0)
    assert key in targets.all


def test_a_box_that_slid_off_its_sign_goes():
    import cv2
    wall, targets = np.random.default_rng(4).integers(60, 110, (240, 400), np.uint8), Targets()
    sign = cv2.putText(np.full((40, 160), 20, np.uint8), "HILLS TOUR", (6, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.85, 235, 2)
    there = wall.copy()
    there[100:140, 120:280] = sign
    targets.next(there, 0.0)
    key = targets.spotted(there, [(120, 100, 160, 40)], 0.0)[0]
    for n in range(1, 9):
        targets.next(there, n / 10)
    assert key in targets.all                                   # as long as it stands there
    one = targets.all[key]
    for n in range(9, 20):                                      # the box is still carried along, and the sign is not in it any more
        one.box, one.seen = (120, 20, 160, 40), n / 10
        if targets._slid_off(one, there, n / 10):
            break
    assert one.unlike == 3


def test_one_figure_alone_needs_more_than_one_good_reading_and_a_number_boxed_twice_is_said_once():
    from aurelia.mind.targets import DIM, READ, SCAN, Target, Targets
    targets = Targets()
    for n, box in enumerate(((10, 10, 40, 30), (14, 12, 40, 30), (200, 10, 12, 30), (300, 10, 12, 30))):
        targets.all[f"t{n}"] = Target(f"t{n}", "text", "", box, 0.0, 0.0, number=n)
    assert targets.behind
    for key in ("t0", "t1"):
        targets.tell(key, "39", 0.99)
    targets.tell("t2", "L", 0.99)
    assert targets.all["t2"].state == SCAN
    targets.tell("t2", "L", 0.99)
    assert targets.all["t2"].state == READ
    targets.cleared("t3", "8", 0.8)
    assert targets.all["t3"].state == DIM
    assert [board.text for board in targets.boards() if "t0" in board.members] == ["39"]


def test_two_words_keep_their_gap_when_a_reading_had_it():
    targets = Targets()
    key = targets.spotted(street(), [NUMBER], 1.0)[0]
    for text in ("VIKINGLINE", "VIKING LINE", "VIKINGLINE"):
        targets.tell(key, text, 0.9)
    assert targets.all[key].text == "VIKING LINE" and targets.all[key].said["VIKING LINE"][0] >= 2 and "VIKINGLINE" not in targets.all[key].said
    targets.tell(key, "9N-A IY", 0.9)                # a bit of two letters is no word
    assert "9N-A IY" in targets.all[key].said and targets.all[key].text == "VIKING LINE"


def test_lines_that_rise_are_read_line_by_line():
    """An advert seen from the side: "Today, / Wikipedia has" stands on one line, and "of editors" below it."""
    targets = Targets()
    grey = street(words=(("Today,", 60, 110, 1.0), ("Wikipedia", 180, 92, 1.0), ("of editors", 110, 142, 1.0)))
    keys = targets.spotted(grey, [(56, 84, 112, 36), (178, 66, 160, 36), (108, 116, 170, 36)], 1.0)
    assert len(keys) == 3
    for key in keys:
        x = targets.all[key].box[0]
        targets.tell(key, "Today," if x < 80 else "of editors" if x < 150 else "Wikipedia", 0.97)
    assert [board.lines for board in targets.boards()] == [("Today, Wikipedia", "of editors")]


def test_a_sign_is_found_again_after_the_camera_swung_round():
    targets = Targets()
    targets.next(street(), 1.0)
    for n in range(1, 4):
        targets.next(street(150), 1.0 + n / 5)                                      # at once far to the side: no letter can be followed there
    keys = targets.spotted(street(), [UPPER], 1.0)
    assert keys and abs(targets.all[keys[0]].box[0] - UPPER[0] - 150) < 4 and not targets.slipped


def test_a_look_that_took_longer_than_is_remembered_is_not_lost():
    targets = Targets()
    for n in range(4):
        targets.next(street(150), 20.0 + n / 5)
    assert targets.spotted(street(), [UPPER], 1.0)
    targets.next(street(154), 21.0)
    assert abs(targets.boards()[0].box[0] - UPPER[0] - 154) < 4


def test_what_is_gone_is_kept_for_a_snapshot_and_twins_are_not_guessed_at():
    targets = Targets()
    targets.next(street(), 1.0)
    for n in range(1, 4):
        targets.next(street(words=(("OPEN", 60, 200, 1.5),)), 1.0 + n / 5)
    assert not targets.spotted(street(), [UPPER], 1.0) and targets.slipped.popleft() == (tuple(map(float, UPPER)), 1.0)
    twice = street(words=(("BIRLA", 100, 180, 0.9), ("BIRLA", 420, 180, 0.9)))
    for n in range(1, 4):
        targets.next(twice, 2.0 + n / 5)
    assert not targets.spotted(street(), [UPPER], 1.0) and len(targets.slipped) == 1


def test_a_name_that_stands_there_twice_is_said_once():
    from aurelia.mind.targets import Board
    text = lambda *lines: Board("a", (0, 0, 9, 9), lines, READ, 1.0, (0, 0), ("a",), 0.0).text
    assert text("PIAZZA", "Piazza", "PIAZZA") == "PIAZZA" and text("25", "25", "GIFTS", "LUGGAGE") == "25 25 GIFTS LUGGAGE"


def test_the_edge_is_the_edge_of_the_video_and_not_of_the_black_beside_it():
    targets = Targets()
    upright = np.zeros((240, 640), np.uint8)
    upright[:, 200:440] = 120
    targets.next(upright, 1.0)
    assert targets.at_edge((201, 50, 30, 20)) and targets.at_edge((400, 50, 38, 20)) and not targets.at_edge((260, 50, 60, 20))


def test_lines_of_a_slanted_advert_are_put_in_order_by_how_each_leans():
    from aurelia.mind.nets import Spot
    targets, picture = Targets(), np.random.default_rng(5).integers(0, 255, (400, 600), np.uint8)
    lean, turn = -12.0, np.radians(-12.0)

    def line(u, v, long, tall):                         # along the slanted sign, and down it
        x, y = 100 + u * np.cos(turn) - v * np.sin(turn), 150 + u * np.sin(turn) + v * np.cos(turn)
        wide, high = long * np.cos(turn) + tall * abs(np.sin(turn)), long * abs(np.sin(turn)) + tall * np.cos(turn)
        return Spot((x - wide / 2, y - high / 2, wide, high), lean, (long, tall))
    said = {"Today,": line(50, 0, 90, 30), "Wikipedia has": line(210, 0, 200, 30), "billions of readers": line(170, 45, 320, 30)}
    for text, box in said.items():
        key = targets.spotted(picture, [box], 1.0)[0]
        targets.tell(key, text, 0.99)
    assert [board.text for board in targets.boards()] == ["Today, Wikipedia has billions of readers"]


def test_a_line_that_leans_is_laid_level():
    from aurelia.mind.nets import level
    flat = np.full((200, 400, 3), 30, np.uint8)
    flat[90:110, 100:300] = 240
    leaning = cv2.warpAffine(flat, cv2.getRotationMatrix2D((200, 100), 12, 1.0), (400, 200))           # rises to the right
    strip = level(leaning, (200, 100), (200, 20), -12.0)
    assert strip.shape[:2] == (20, 200) and strip[3:-3, 5:-5].mean() > 225
