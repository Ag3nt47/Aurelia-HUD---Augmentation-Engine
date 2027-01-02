"""What somebody wears: which finds are theirs, what colour they are, and that nothing else is told."""

import cv2
import numpy as np
import pytest

from aurelia.mind import clothes
from aurelia.mind.clothes import Piece, choose, colour_of, look, sort_of
from aurelia.mind.nets import Seen

BODY = (20, 10, 160, 480)                       # somebody who stands: 160 wide, 480 high


def seen(name, box, score=0.5):
    return Seen(name, score, box)


JACKET, JEANS, SHOE = seen("leather jacket", (40, 80, 120, 180)), seen("jeans", (50, 250, 100, 200), 0.6), seen("sneaker", (50, 450, 50, 30))


def kinds(found):
    return [kind for kind, _ in found]


def test_one_piece_for_each_place_from_the_head_down():
    found = choose([SHOE, seen("sneaker", (110, 450, 50, 30), 0.4), JEANS, JACKET, seen("coat", (40, 80, 120, 185), 0.3), seen("baseball cap", (70, 5, 60, 40))], BODY)
    assert kinds(found) == ["hat", "over", "bottom", "shoes"]
    assert found[1][1].name == "leather jacket"


def test_a_hat_at_the_knee_is_no_hat_and_a_faint_ring_is_none():
    assert not choose([seen("hat", (60, 330, 60, 50)), seen("ring", (60, 250, 10, 10), 0.3), seen("jacket", (40, 80, 120, 180), 0.1)], BODY)


def test_what_somebody_beside_them_wears_is_not_theirs():
    beside = (150, 10, 160, 480)
    bag = seen("handbag", (150, 200, 60, 70))
    assert kinds(choose([bag], BODY)) == [] and kinds(choose([seen("handbag", (110, 200, 60, 70))], BODY)) == ["bag"]
    assert choose([seen("baseball cap", (140, 5, 50, 40))], BODY, [(90, 5, 160, 480)]) == []       # over the head of the other one
    assert kinds(choose([JACKET], BODY, [beside])) == ["over"]


def test_a_dress_is_not_a_shirt_and_a_skirt_as_well():
    dress, skirt = seen("dress", (40, 80, 120, 260), 0.6), seen("skirt", (45, 220, 110, 120), 0.3)
    assert kinds(choose([dress, skirt], BODY)) == ["dress"]
    assert kinds(choose([seen("dress", dress.box, 0.35), seen("shorts", skirt.box, 0.6)], BODY)) == ["bottom"]


@pytest.mark.parametrize("bgr, name", [((25, 25, 25), "black"), ((235, 235, 235), "white"), ((40, 40, 190), "red"), ((90, 40, 25), "dark blue"), ((170, 90, 40), "blue"), ((60, 130, 50), "green"),
                                       ((40, 70, 110), "brown"), ((150, 190, 215), "beige"), ((130, 130, 130), "grey"), ((40, 210, 235), "yellow")])
def test_the_colour_is_the_cloths_and_not_the_streets(bgr, name):
    street = np.random.default_rng(1).integers(90, 180, (300, 200, 3), np.uint8)
    cv2.rectangle(street, (50, 60), (150, 220), bgr, -1)
    assert colour_of(street, (45, 55, 110, 170)) == name


def test_two_colours_are_said_when_both_are_plain():
    shirt = np.full((200, 200, 3), 128, np.uint8)
    for top in range(40, 160, 20):
        shirt[top:top + 10, 40:160], shirt[top + 10:top + 20, 40:160] = (20, 20, 20), (240, 240, 240)
    assert colour_of(shirt, (40, 40, 120, 120)) in ("black and white", "white and black")
    assert colour_of(shirt, (0, 0, 3, 3)) == ""


def numbers_for(*wanted):
    names, table = clothes._names()
    found = sum(share * table[names.index(row)] for row, share in wanted)
    return found / np.linalg.norm(found)


def test_the_sort_is_only_said_when_it_stands_out():
    leather, bomber = ("over", "leather jacket"), ("over", "bomber jacket")
    assert sort_of("over", "jacket", numbers_for((leather, 1.0))) == "leather jacket"
    assert sort_of("over", "leather jacket", numbers_for((leather, 1.0), (bomber, 1.0))) == ""          # the finder's own word stays
    assert sort_of("over", "jacket", numbers_for((("", "a wall"), 1.0))) is None                        # no jacket at all
    assert len(clothes._names()[0]) == sum(map(len, clothes.SORTS.values())) + len(clothes.OTHER)       # the table was built from these very names


def test_the_shop_is_asked_for_the_piece_in_words_only():
    piece = Piece("over", "jacket", (0, 0, 5, 5), colour="black", sort="leather jacket")
    assert piece.name == "black leather jacket" and piece.shop.endswith("q=black+leather+jacket")
    assert Piece("shoes", "sneaker", (0, 0, 5, 5), colour="white").name == "white sneakers"


def picture():
    made = np.full((500, 200, 3), 128, np.uint8)
    made[80:260, 40:160], made[250:450, 50:150], made[450:480, 50:100] = (25, 25, 25), (160, 80, 40), (240, 240, 240)
    return made


def test_shoes_come_at_once_and_the_rest_after_the_slow_look():
    steps, asked = [], []

    def seek(given, names, least, each, soon):
        asked.append(names)
        return [JACKET, JEANS, seen("beard", (80, 40, 40, 30), 0.6), seen("long hair", (80, 10, 40, 60), 0.1), seen("hand", (30, 250, 30, 30), 0.9)]
    worn = look(picture(), BODY, seek, [seen("Person", BODY), seen("Sneakers", (50, 450, 50, 30), 0.8)], told=lambda some: steps.append([p.name for p in some.pieces]))
    assert steps == [["white sneakers"]]
    assert [p.name for p in worn.pieces] == ["black leather jacket", "blue jeans", "white sneakers"] and worn.features == ["a beard"]
    assert len(asked) == 1 and all(p.picture is not None for p in worn.pieces)


def test_it_is_given_up_when_nobody_waits_for_it():
    assert not look(picture(), BODY, lambda *a, **k: pytest.fail("looked on for nobody"), still=lambda: False).pieces


def test_nothing_is_asked_about_who_it_is():
    asked = " ".join((*clothes.ASKED, *(name for names in clothes.SORTS.values() for name in names))).lower()
    assert not {"man", "woman", "boy", "girl", "child", "old", "young", "hijab", "turban", "cross", "wheelchair", "tattoo"} & set(asked.split())


def test_a_small_open_umbrella_belongs_to_somebody_far_behind():
    assert not choose([seen("umbrella", (100, 150, 60, 50))], BODY)
    assert kinds(choose([seen("umbrella", (0, 0, 200, 90))], BODY)) == ["umbrella"]
    assert kinds(choose([seen("umbrella", (150, 250, 20, 160))], BODY)) == ["umbrella"]      # folded
