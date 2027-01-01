"""What stands on one sign, from pieces of lettering as they were read off real photos."""

from types import SimpleNamespace

import numpy as np

from aurelia.mind import signs
from aurelia.mind.dive import View
from aurelia.mind.nets import Written
from aurelia.mind.scholar import Look, Scholar
from aurelia.sense.snap import Target


def row(text, x, y, w, h=20):
    return Written(text, 0.95, (x, y), (w, h), 0.0)


GANTRY = [row("EXIT", 380, 222, 40), row("5", 420, 222, 10), row("SOUTH", 240, 230, 60), row("4500 South", 390, 252, 150), row("Holladay", 390, 277, 104), row("1 MILE", 390, 303, 64),
          row("EXIT", 555, 222, 40), row("4", 595, 222, 10), row("3900 South", 562, 249, 136), row("HOSPITAL", 562, 272, 86)]


def test_the_rows_of_one_sign_are_one_message():
    read = [sign for board in signs.whole(GANTRY) if (sign := signs.read_whole(board, on_road_sign=True))]
    first = next(sign for sign in read if sign.rows.get("Exit") == "5")
    assert first.rows["Leads to"] == "Holladay" and first.rows["Still to go"] == "1 MILE"
    other = next(sign for sign in read if sign.rows.get("Exit") == "4")
    assert "Leads to" not in other.rows                                         # a hospital is no town, and South is a direction
    assert signs.said([first]) == "Exit 5 leads to Holladay, 1 mile from here."
    assert signs.said([other]) == "This is exit 4."


def test_a_street_in_two_words_or_glued_together():
    for pieces in ([row("KNOLL", 100, 50, 90), row("DRIVE", 200, 50, 90), row("SCHOOL", 200, 90, 80)], [row("KNOLLDRIVE", 150, 50, 190), row("Nos 1-53", 90, 90, 80)]):
        read = [sign for board in signs.whole(pieces) if (sign := signs.read_whole(board))]
        assert any(sign.kind == signs.STREET and sign.rows["Street"] == "Knoll Drive" for sign in read)
    assert all(signs.read_whole(board) is None for board in signs.whole([row("RAILROAD", 100, 50, 90)]))
    assert all(signs.read_whole(board) is None for board in signs.whole([row("Save", 100, 50, 50), row("the file", 180, 50, 70)]))


def test_words_far_apart_are_on_two_signs():
    assert len(signs.whole([row("Bangor", 100, 50, 70), row("Holyhead", 600, 52, 90), row("Betws-y-coed", 100, 400, 120)])) == 3


def on_word(written, rect):
    made = Scholar.__new__(Scholar)
    view = View(np.zeros((300, 700, 3), np.uint8), 0, 0, 1.0)
    made.diver = SimpleNamespace(around=lambda place: view, abilities=SimpleNamespace(has=lambda key: True), nets=SimpleNamespace(writing=lambda picture, least, **more: written))
    look = Look(Target("word", rect, label="Holladay", source="ocr"), (), 0.0)
    return made._on_a_sign(look), look


def test_on_one_word_of_a_sign_the_sign_is_meant():
    found, look = on_word(GANTRY, (340, 268, 104, 20))
    assert found and look.name == "exit 5" and look.saying == "Exit 5 leads to Holladay, 1 mile from here."
    assert look.rows["Leads to"] == "Holladay" and look.links
    found, look = on_word([row("Holladay", 390, 277, 104), row("season", 480, 277, 60)], (340, 268, 104, 20))
    assert not found and not look.saying                                        # a word somewhere, and no sign


def test_lettering_that_is_no_sign_is_shown_and_not_said():
    assert signs.said([signs.read("Damianmorys")]) == ""
    shop = signs.read("Black Bear Diner")
    assert shop.rows.get("It is a") and signs.said([shop]) == "A sign says Black Bear Diner."


def test_a_street_name_spread_over_the_rows_of_its_plaque_is_one_name():
    from types import SimpleNamespace as Row
    rows = [[Row(text="8°Arrt")], [Row(text="AVENUE")], [Row(text="DES")], [Row(text="CHAMPS ELYSEES")]]
    read = signs.read_whole(rows)
    assert read is not None and read.kind == signs.STREET
    assert read.rows["Street"] == "Avenue des Champs Elysees"
    assert signs.named("RUE DE LA PAIX") == "Rue de la Paix" and signs.named("Knoll Drive") == "Knoll Drive"


def test_a_column_of_letters_is_laid_side_by_side():
    column = np.zeros((120, 30, 3), np.uint8)
    for n in range(4):
        column[n * 30:(n + 1) * 30] = 60 * (n + 1)
    line = signs.laid_out(column, 4)
    assert line.shape == (30, 120, 3) and [int(line[15, 15 + 30 * n, 0]) for n in range(4)] == [60, 120, 180, 240]


def test_a_column_is_cut_into_as_many_places_as_it_has_letters():
    """Cut in the wrong places it gives other letters, and as a rule not as many."""
    picture = np.zeros((300, 100, 3), np.uint8)
    down, along = np.mgrid[20:220, 30:80]
    spot = np.stack([along.ravel(), down.ravel()], 1).astype(float)
    asked = []
    def read(strip):
        asked.append(strip)
        places = round(strip.shape[1] / strip.shape[0])
        return ("蒜香豆干", 0.9) if places == 4 else ("蒜香豆", 0.95) if places == 2 else ("蒜", 0.99)
    assert signs.again(read, lambda strip: ("", 0.0), picture, spot) == ("蒜香豆干", 0.9) and len(asked) == 3
    slow = []
    assert signs.again(lambda strip: ("蒜香豆千", 0.4) if round(strip.shape[1] / strip.shape[0]) == 4 else ("蒜", 0.3), lambda strip: slow.append(1) or ("蒜香豆干", 0.97), picture, spot) == ("蒜香豆干", 0.97)
    assert len(slow) == 1                       # the slow reader is asked once, and not of every way to lay it out
    assert signs.again(lambda strip: ("", 0.0), lambda strip: 1 / 0, picture, spot) == ("", 0.0)
    assert signs.again(lambda strip: ("ABCD", 0.99), lambda strip: ("ABCD", 0.99), picture, spot) == ("", 0.0)          # letters that lie on their side are no column


def test_a_board_at_the_side_of_the_street_is_turned_to_the_front():
    picture = np.zeros((200, 300, 3), np.uint8)
    spot = []
    for x in range(40, 240):
        top, bottom = round(100 - 0.3 * (x - 40)), round(140 + 0.1 * (x - 40))
        picture[top:bottom, x] = 255
        spot += [(x, y) for y in range(top, bottom)]
    front = signs.straightened(picture, np.array(spot, float))
    lit = [np.flatnonzero(front[:, x, 0] > 128) for x in (int(front.shape[1] * part) for part in (0.5, 0.6, 0.7))]
    assert max(len(one) for one in lit) - min(len(one) for one in lit) <= 3 and max(int(one[0]) for one in lit) - min(int(one[0]) for one in lit) <= 3
    assert signs.straightened(picture, np.zeros((3, 2))) is None
