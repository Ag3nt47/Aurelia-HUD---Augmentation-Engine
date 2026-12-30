"""Signs and plates in a video: carried from picture to picture, called by what they were read as most often."""

from pathlib import Path

import cv2
import numpy as np
import pytest

from aurelia.mind import premises
from aurelia.mind.finds import PLATE, PLATE_SURE, SIGN, Finds, describe, is_vehicle, key_of, one_board, plate_again, plate_among, plate_on, plate_view, reads_alike, same_plate


def street(shift: int = 0) -> np.ndarray:
    """A grey street with one board on it, moved to the right by ``shift``."""
    grey = cv2.GaussianBlur(np.random.default_rng(5).integers(60, 150, (360, 640), np.uint8), (0, 0), 4)
    board = np.full((40, 120), 235, np.uint8)
    cv2.putText(board, "CAFE", (8, 30), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 20, 3)
    grey[100:140, 200 + shift:320 + shift] = board
    return grey


def test_a_sign_is_carried_along_as_the_camera_goes_by_it():
    finds = Finds()
    one = finds.add(street(), SIGN, "CAFE", (200, 100, 120, 40), 0.0, score=0.9)
    assert one is not None and one.key == "cafe"
    for step in range(1, 9):
        finds.next(street(12 * step), 0.1 * step)
    assert abs(one.box[0] - (200 + 96)) <= 3 and abs(one.box[1] - 100) <= 3 and one.carried
    assert [f.key for f in finds.shown] == ["cafe"] and one.speed[0] > 60        # some 120 pixels a second


def test_reading_took_a_moment_and_the_sign_is_found_further_on():
    finds = Finds()
    one = finds.add(street(), SIGN, "CAFE", (200, 100, 120, 40), 0.0, score=0.9)
    finds.next(street(70), 0.5)                     # half a second later, and 70 pixels on: further than from one picture to the next
    assert abs(one.box[0] - 270) <= 3


def walk(step: int, mark: bool = True) -> np.ndarray:
    """A street that goes by, 6 points a picture, under a channel's mark that stays in its corner."""
    wide = cv2.GaussianBlur(np.random.default_rng(7).integers(30, 220, (360, 1600), np.uint8), (0, 0), 3)
    grey = wide[:, 6 * step:6 * step + 640].copy()
    if mark:
        board = np.full((40, 150), 240, np.uint8)
        cv2.putText(board, "TRAVEL", (6, 30), cv2.FONT_HERSHEY_SIMPLEX, 1.0, 15, 3)
        grey[12:52, 14:164] = board
    return grey


def test_a_mark_that_stays_in_its_corner_while_the_street_goes_by_is_no_sign():
    finds = Finds()
    assert finds.add(walk(0), SIGN, "TRAVEL", (14, 12, 150, 40), 0.0, score=0.97) is not None
    for step in range(1, 60):
        finds.next(walk(step), 0.1 * step)
    assert not finds.shown and [one.text for one in finds.laid_over] == ["TRAVEL"]
    assert finds.add(walk(60), SIGN, "TRAVEL", (14, 12, 150, 40), 6.0, score=0.97) is None         # read again: still no sign
    assert finds.add(walk(60), SIGN, "TRAVE", (16, 12, 140, 40), 6.1, score=0.6) is None           # nor when it is read a little differently
    finds.clear()
    assert not finds.laid_over                                                                     # another video: all of it anew


def test_a_sign_that_stands_still_before_a_camera_that_stands_still_stays_a_sign():
    finds = Finds()
    one = finds.add(street(), SIGN, "CAFE", (200, 100, 120, 40), 0.0, score=0.9)
    for step in range(1, 80):
        finds.next(street(), 0.1 * step)
    assert finds.shown == [one] and not finds.laid_over and one.stuck == 0.0


def test_what_left_the_picture_is_gone_and_told_once():
    finds = Finds()
    finds.add(street(), SIGN, "CAFE", (200, 100, 120, 40), 0.0)
    plain = cv2.GaussianBlur(np.random.default_rng(9).integers(60, 150, (360, 640), np.uint8), (0, 0), 4)
    for step in range(1, 30):
        finds.next(plain, 0.1 * step)
    assert not finds.shown and [f.key for f in finds.left()] == ["cafe"] and not finds.left()


def test_the_same_board_read_twice_is_one_and_is_called_what_it_said_most_often():
    finds = Finds()
    one = finds.add(street(), SIGN, "Mobll", (200, 100, 120, 40), 0.0, score=0.91)
    assert not one.settled                          # read once, and not well
    assert finds.add(street(), SIGN, "Mobil", (204, 101, 120, 40), 0.1, score=0.87) is one
    assert finds.add(street(), SIGN, "Mobil", (203, 100, 120, 40), 0.2, score=0.88) is one
    assert one.text == "Mobil" and one.settled and len(finds.all) == 1 and one.reads == 3
    other = finds.add(street(260), SIGN, "Bakery", (460, 100, 120, 40), 0.2, score=0.97)
    assert other is not one and other.settled       # read once, but well


def test_nothing_to_know_it_by_is_not_kept():
    finds = Finds()
    assert finds.add(np.full((360, 640), 128, np.uint8), SIGN, "CAFE", (200, 100, 120, 40), 0.0) is None
    assert finds.add(street(), SIGN, "!!", (200, 100, 120, 40), 0.0) is None


def test_names_that_are_one_and_lines_of_one_board():
    assert reads_alike("Mobll", "Mobil") and reads_alike("TONYS", "Tony") and not reads_alike("Bakery", "Mobil")
    assert key_of("Tony's Fine Foods") == "tonysfinefoods"
    assert one_board((100, 100, 200, 50), (120, 156, 150, 24)) and not one_board((100, 100, 200, 50), (420, 100, 150, 50))
    assert not one_board((100, 100, 200, 50), (120, 300, 150, 24))


def test_what_stands_beside_a_find():
    finds = Finds()
    sign = finds.add(street(), SIGN, "CAFE", (200, 100, 120, 40), 0.0)
    assert describe(sign) == "CAFE"
    sign.note = "RESTAURANT"
    assert describe(sign) == "CAFE  ·  RESTAURANT"
    plate = finds.add(street(), PLATE, "plate 3", (200, 100, 120, 40), 0.0, key="plate3")
    assert describe(plate) == "PLATE"               # what it says is nobody's business


def car(plate: bool) -> np.ndarray:
    picture = np.full((200, 320, 3), (60, 60, 70), np.uint8)
    cv2.rectangle(picture, (40, 30), (280, 90), (25, 25, 30), -1)             # the rear window
    if plate:
        cv2.rectangle(picture, (120, 130), (200, 152), (235, 235, 235), -1)
        cv2.putText(picture, "AB12 CDE", (123, 147), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (15, 15, 15), 1)
    return picture


def test_a_plate_is_found_where_lettering_stands_low_on_a_car():
    found = plate_on(car(True), written=[(120, 130, 80, 22)])
    assert found is not None and abs(found[0] * 320 - 120) <= 6 and abs(found[1] * 200 - 130) <= 6        # as shares of the car
    assert plate_on(car(True), written=[(60, 20, 200, 30)]) is None            # lettering at the top of it is a roof sign or a banner
    assert plate_on(car(False), written=[]) is None
    assert plate_on(car(False), written=[(120, 130, 80, 22)]) is None          # no row of letters there after all


def test_the_plate_finder_is_given_a_square_around_the_car_that_stays_in_the_picture():
    """The plate finder squashes what it gets to a square. So it gets a square: the car in its middle with some room around it, and
    all of it inside the picture, moved in at an edge and never cut to another shape."""
    assert plate_view((500, 400, 200, 100), 1920, 1080) == (470, 320, 260, 260)            # 1.3 times the car's width, the car in the middle
    assert plate_view((-40, 900, 400, 200), 1920, 1080) == (0, 560, 520, 520)               # a car at the corner: moved in
    assert plate_view((100, 100, 1700, 900), 1920, 1080) == (0, 0, 1920, 1080)              # a car as large as the picture: all of the picture
    assert plate_view((500, 400, 200, 100), 1920, 1080, middle=(700, 480)) == (570, 350, 260, 260)     # a second look: around where the first one found a plate


def test_the_plate_of_a_car_is_the_sure_box_low_on_it_with_the_shape_of_a_plate():
    """The plate finder also answers to a tail light, to a firm's name along a van and to lettering in a rear window. What is taken for
    a car's plate lies on the car and not high on it, is wider than tall, neither tiny nor wider than half the car, and the finder is
    sure of it. Only places are handed about: left, top, width, height and how sure."""
    car, plate = (100, 200, 400, 200), (260, 340, 80, 25, 0.8)
    assert plate_among([plate], car) == (260, 340, 80, 25)
    assert plate_among([(260, 340, 80, 25, PLATE_SURE - 0.05)], car) is None    # not sure enough: a wrong mark is worse than a missing one
    assert plate_among([(260, 210, 80, 25, 0.8)], car) is None                  # high on the car: lettering in the rear window, a sign on the roof
    assert plate_among([(120, 330, 300, 60, 0.8)], car) is None                 # wider than half the car: a firm's name along a van
    assert plate_among([(260, 320, 30, 60, 0.8)], car) is None                  # taller than wide: a tail light
    assert plate_among([(290, 345, 16, 8, 0.8)], car) is None                   # too small to tell from a badge
    assert plate_among([(700, 340, 80, 25, 0.8)], car) is None                  # on the car beside this one
    assert plate_among([(120, 350, 70, 22, 0.6), plate], car) == (260, 340, 80, 25)         # of two, the one the finder is surer of
    assert plate_among([(260, 405, 80, 25, 0.8)], car) == (260, 405, 80, 25)    # just below a box that is a little short, as the boxes round things that are followed are


def test_two_looks_agree_when_the_second_sees_a_plate_where_the_first_found_one():
    """A plate is marked only when it was found twice in one place. The first look has to be sure of it. The second is asked about that
    one place, where the plate is by now, and may be less sure: but something elsewhere, however sure, is no second find."""
    first = (260, 340, 80, 25)
    assert same_plate(first, (266, 343, 84, 27)) and not same_plate(first, (360, 340, 80, 25))     # moved a little it is the same one, a plate's width on it is not
    assert not same_plate(first, (200, 300, 240, 110))                          # nor is something far larger that lies over it
    assert plate_again([(120, 350, 70, 22, 0.9), (264, 342, 80, 26, 0.35)], first) == (264, 342, 80, 26)
    assert plate_again([(264, 342, 80, 26, 0.2)], first) is None and plate_again([(120, 350, 70, 22, 0.9)], first) is None


def test_the_plate_finder_finds_the_plate_on_a_car_and_is_sure_of_nothing_else():
    """With the real plate finder, where it is on this machine: a car cut from a film of a street, as it went by, with her own label
    and brackets on the cars behind it in the picture. It finds the plate where a person sees it, and is sure of nothing else in
    the picture. Where the plate is, and nothing of what stands on it: this test knows only a box.

    The car is a real one, so what stood on its plate was painted over with her own name before the picture was put here: no
    real plate is kept in this repository, as none is kept anywhere else."""
    from aurelia.mind.abilities import Abilities
    from aurelia.mind.nets import Nets
    abilities = Abilities()
    if not abilities.has("plates"):
        pytest.skip("the plate finder is not on this machine: she fetches it the first time a car in a video is large enough")
    picture = cv2.imread(str(Path(__file__).parent / "pictures" / "car_with_plate.jpg"))
    car, by_eye = (11, 89, 304, 219), (188, 262, 84, 36)                        # where the car and its plate are in the picture, as a person sees them
    found = Nets(abilities, 2).plates(picture)
    plate = plate_among(found, car)
    assert plate is not None and same_plate(plate, by_eye) and abs(plate[0] - by_eye[0]) <= 8 and abs(plate[1] - by_eye[1]) <= 8
    assert all(same_plate(one[:4], by_eye) for one in found if one[4] >= PLATE_SURE)


def test_what_counts_as_a_vehicle():
    assert is_vehicle("White car") and is_vehicle("SUV") and is_vehicle("delivery van") and not is_vehicle("Person") and not is_vehicle("dog")


def answer(*found):
    asked = []

    def ask(url, params=None, **more):
        asked.append(dict(params or {}))
        return list(found)
    ask.asked = asked
    return ask


CAFE = {"name": "Kavarna Zvezda", "category": "amenity", "type": "cafe", "lat": "46.0503", "lon": "14.5068",
        "address": {"pedestrian": "Wolfova ulica", "house_number": "14", "city": "Ljubljana", "country_code": "si"},
        "extratags": {"opening_hours": "Mo-Sa 07:00-23:00; Su 10:00-20:00", "cuisine": "coffee_shop;cake", "website": "https://www.example.org/", "phone": "+386 1 000 00 00"}}


def test_a_name_on_a_sign_is_looked_up_near_where_the_video_is():
    ask = answer(CAFE)
    found = premises.find("Kavarna Zvezda", near=(46.05, 14.51), ask=ask)
    assert found.name == "Kavarna Zvezda" and found.kind == "café" or found.kind == "cafe"
    assert found.rows()["Where"] == "Wolfova ulica 14, Ljubljana" and found.rows()["Open"].startswith("Monday to Saturday 07:00 to 23:00")
    assert found.rows()["Its site"] == "example.org" and found.serves == "Coffee shop, Cake"
    assert "viewbox" in ask.asked[0] and ask.asked[0]["bounded"] == 1          # only near there


def test_the_map_answering_with_another_name_is_no_answer():
    assert premises.find("Zvezda Bar", near=(46.05, 14.51), ask=answer({**CAFE, "name": "Hotel Union"})) is None
    assert premises.find("ab", near=(46.05, 14.51), ask=answer(CAFE)) is None                  # two letters name nothing


def test_the_same_name_in_several_towns_is_nobodys_without_a_place():
    far = {**CAFE, "lat": "45.5", "lon": "13.7"}
    assert premises.find("Kavarna Zvezda", country="SI", ask=answer(CAFE, far)) is None
    one = premises.find("Kavarna Zvezda", near=(46.05, 14.51), ask=answer(CAFE, far))
    assert one is not None and one.others == 1


def test_the_map_not_reached_is_nothing_found():
    def down(url, params=None, **more):
        raise OSError("no network")
    assert premises.find("Kavarna Zvezda", near=(46.05, 14.51), ask=down) is None


def test_opening_hours_the_way_a_person_reads_them():
    assert premises.hours_said("Mo-Fr 08:00-18:00; Sa 09:00-13:00") == "Monday to Friday 08:00 to 18:00, Saturday 09:00 to 13:00"
    assert premises.hours_said("24/7") == "always" and premises.hours_said("") == ""


def test_a_sign_that_went_right_out_of_the_picture_stops_nothing():
    """Carried on at its last speed it was looked for beyond the edge, where there is no picture at all: that ended the following of the whole video."""
    finds = Finds()
    one = finds.add(street(), SIGN, "CAFE", (200, 100, 120, 40), 0.0, score=0.9)
    finds.next(street(12), 0.1)
    one.speed = (9000.0, 0.0)
    finds.next(street(24), 0.6)
    one.speed = (-9000.0, -9000.0)
    finds.next(street(36), 1.6)
