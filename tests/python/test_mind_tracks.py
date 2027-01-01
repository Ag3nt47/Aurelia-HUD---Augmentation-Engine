"""Following several things at once, on pictures made here: textured blocks that move over a textured ground."""

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from aurelia.mind.nets import Seen  # noqa: E402
from aurelia.mind.tracks import Tracker, colour_of  # noqa: E402

RATE = 12.0


def cloth(width, height, colour, seed):
    grain = np.random.default_rng(seed).integers(-45, 45, (height // 4 + 1, width // 4 + 1, 1)).repeat(4, 0).repeat(4, 1)[:height, :width]
    return np.clip(np.array(colour)[None, None] + grain, 0, 255).astype(np.uint8)


GROUND = cloth(640, 360, (90, 110, 100), 1)
WHITE, BLACK = cloth(90, 60, (225, 225, 225), 2), cloth(150, 100, (28, 28, 28), 3)


def scene(*things):
    """Later ones lie in front. Returns the picture."""
    picture = GROUND.copy()
    for block, x, y in things:
        h, w = block.shape[:2]
        left, right = max(0, x), min(640, x + w)
        if left < right:
            picture[y:y + h, left:right] = block[:, left - x:right - x]
    return picture


def car(x, y, block, score=0.7):
    return Seen("Car", score, (x, y, block.shape[1], block.shape[0]))


def test_a_thing_is_carried_along_between_two_looks():
    tracker = Tracker()
    for n in range(10):
        tracker.next(scene((WHITE, 100 + 8 * n, 150)), n / RATE)
        if n == 0:
            tracker.found([car(100, 150, WHITE)], 0.0)
    [track] = tracker.shown
    assert abs(track.box[0] - 172) < 4 and abs(track.box[1] - 150) < 4 and track.speed[0] == pytest.approx(96, abs=15)


def test_what_the_finder_reports_late_is_brought_up_to_now():
    tracker = Tracker()
    for n in range(6):
        tracker.next(scene((WHITE, 100 + 10 * n, 150)), n / RATE)
    tracker.found([car(100, 150, WHITE)], 0.0)              # this was half a second ago
    assert abs(tracker.shown[0].box[0] - 150) < 4


def test_a_spot_on_a_car_is_brought_along_from_picture_to_picture():
    """What belongs to a thing that is followed and is not followed itself, such as the number plate on a car, is brought from the
    picture it was found in to the newest one, and from then on from each picture to the next."""
    tracker = Tracker()
    for n in range(6):
        tracker.next(scene((WHITE, 100 + 10 * n, 150)), n / RATE)
    spot = (125, 165, 40, 30)                               # a piece of the car, where it was in the first picture
    [now] = tracker.to_now([spot], 0.0)                     # five pictures later the car is 50 pixels on
    assert now is not None and abs(now[0] - 175) < 4 and abs(now[1] - 165) < 4
    tracker.next(scene((WHITE, 160, 150)), 6 / RATE)
    [then] = tracker.to_now([now])                          # and with the next picture, ten more
    assert then is not None and abs(then[0] - 185) < 4 and abs(then[1] - 165) < 4
    assert tracker.to_now([spot], -1.0) == [None]           # of a time before her first picture nothing can be said


def test_a_car_hidden_behind_another_keeps_its_number_and_the_other_does_not_take_it():
    tracker = Tracker()
    for n in range(48):
        x = -150 + 16 * n                                   # the black one passes in front of the white one
        tracker.next(scene((WHITE, 300, 160), (BLACK, x, 140)), n / RATE)
        seen = [car(x, 140, BLACK)] if 0 <= x <= 490 else []
        if not (x < 390 and x + 150 > 300):
            seen.append(car(300, 160, WHITE))
        if n % 3 == 0:
            tracker.found(seen, n / RATE)
        if n == 6:
            white = next(t.number for t in tracker.shown if t.colour == "white")
    now = next(t for t in tracker.shown if abs(t.box[0] - 300) < 6)
    assert now.number == white and now.colour == "white"


def test_two_names_for_one_thing_are_one_and_a_weak_sighting_starts_nothing():
    tracker = Tracker()
    tracker.next(scene((WHITE, 100, 150)), 0.0)
    tracker.found([car(100, 150, WHITE), Seen("Truck", 0.5, (103, 152, 90, 60)), Seen("Dog", 0.3, (400, 200, 60, 60))], 0.0)
    assert [t.name for t in tracker.tracks] == ["Car"]


def test_what_is_large_and_close_is_followed_on_a_weaker_word_once_it_was_seen_twice():
    """A car that fills the foreground, cut off by the edge: the finder is only a little sure of it, and it is what the
    person sees first. A small thing of which the finder is as unsure starts nothing, as before."""
    near = cloth(300, 200, (190, 190, 195), 4)
    tracker = Tracker()
    for n in range(6):
        tracker.next(scene((WHITE, 40, 40), (near, 200, 160)), n / RATE)
        if n in (0, 3):
            tracker.found([car(200, 160, near, 0.24), car(40, 40, WHITE, 0.24)], n / RATE)
            assert bool(tracker.shown) == (n == 3)          # one sighting of it shows nothing yet
    [track] = tracker.shown
    assert track.box[2] == 300 and track.hits == 2


def test_another_scene_forgets_all():
    tracker = Tracker()
    tracker.next(scene((WHITE, 100, 150)), 0.0)
    tracker.found([car(100, 150, WHITE)], 0.0)
    assert not tracker.next(255 - scene((WHITE, 100, 150)) // 3, 0.1) and not tracker.tracks
    assert tracker.found([car(100, 150, WHITE)], 0.0) == []     # and what is still said about the old one is not believed


@pytest.mark.parametrize("bgr, name", [((230, 230, 230), "white"), ((25, 25, 25), "black"), ((130, 130, 130), "grey"), ((40, 40, 200), "red"),
                                       ((190, 90, 30), "blue"), ((40, 210, 230), "yellow"), ((50, 160, 50), "green")])
def test_colours_have_the_names_people_use(bgr, name):
    picture = np.full((80, 120, 3), bgr, np.uint8)
    assert colour_of(picture, (0, 0, 120, 80), 1.0) == name


def test_a_yellow_tram_of_glass_is_yellow_and_a_grey_car_beside_a_yellow_one_stays_grey():
    tram = np.full((120, 160, 3), 90, np.uint8)
    tram[30:80, 20:140] = (70, 60, 55)                          # windows
    tram[100:112] = (20, 165, 235)
    tram[45:112, 4:14] = (20, 165, 235)
    assert colour_of(tram, (0, 0, 160, 120), 1.0) == "yellow"
    car = np.full((120, 160, 3), 130, np.uint8)
    car[110:116, 140:156] = (20, 165, 235)
    assert colour_of(car, (0, 0, 160, 120), 1.0) == "grey"


def test_which_one_is_meant():
    from collections import Counter

    from aurelia.mind.tracks import Track, is_one, meant
    make = lambda number, name, colour, x, w=60: Track(number, (x, 100, w, 40), 0.0, 0.9, 3, names=Counter({name: 1.0}), colours=Counter([colour]))
    white, grey, black, man = make(1, "Car", "white", 400), make(2, "Car", "grey", 100), make(3, "Car", "black", 200, 120), make(4, "Person", "red", 20)
    among = [white, grey, black, man]
    for words, one in [("the white car", white), ("that white car", white), ("silver car", grey), ("car on the left", grey), ("the car on the right", white), ("3", black), ("number 4", man),
                       ("the car", black), ("the man", man), ("the biggest one", black), ("the red car", None), ("the dog", None)]:
        assert meant(words, among, 640) is one, words
    assert meant("that one", among, 640, (110, 120)) is grey
    assert is_one("the white car") and is_one("number 3") and not is_one("up on the mail to Priya")


@pytest.mark.parametrize("text, name", [("lock onto that white car", "follow_one"), ("track the bus on the left", "follow_one"), ("stop following", "follow_off"), ("track everything", "follow"),
                                        ("find me one for sale", "for_sale"), ("is it for sale?", "for_sale"), ("find this car for sale", "for_sale"), ("what have you seen in this video", "passed"),
                                        ("how many cars went by", "passed"), ("lock on to the save button", "find"), ("lock on to 14", "go"), ("lock on to this", "pin"), ("unlock", "unpin")])
def test_orders_for_a_video(text, name):
    from aurelia.mind.commands import understand
    assert understand(text).name == name


def test_a_small_blurred_thing_goes_where_the_hand_goes():
    from aurelia.mind.tracks import carry, carry_along
    hand = cv2.GaussianBlur(np.random.default_rng(3).integers(0, 255, (160, 160), np.uint8), (5, 5), 0)
    def scene(x):
        picture = np.full((240, 400), 90, np.uint8)
        picture[40:200, x:x + 160] = hand
        picture[90:150, x + 50:x + 110] = 200               # the disc in it: so plain that no point of it can be made out
        return picture
    before, after, box = scene(80), scene(86), (130.0, 90.0, 60.0, 60.0)
    assert carry(before, after, [box], 1.0) == [None]
    moved, = carry_along(before, after, [box], 1.0, [True])
    assert moved is not None and abs(moved[0] - 136) < 1.5 and abs(moved[1] - 90) < 1.5
    assert carry_along(before, after, [box], 1.0, [False]) == [None]


def test_the_boat_is_meant_whatever_kind_of_boat_she_takes_it_for():
    from aurelia.mind.tracks import fits
    assert fits("lock onto the boat", "Gondola") and fits("the boat", "canoe") and fits("that ship", "Ferry") and fits("the gondola", "gondola")
    assert not fits("the boat", "Person") and not fits("the car", "gondola")


def test_her_own_label_read_back_off_the_screen_is_told_from_lettering():
    from aurelia.mind.tracks import own_label
    assert own_label("3 person") and own_label("12 white car") and own_label("[VID] 7 boat") and own_label("4 persons")
    assert not own_label("769") and not own_label("PH-KZR") and not own_label("Exit 12 Springfield") and not own_label("3 for 2 today")


def road(at, cars, length=0.0):
    """A tiny picture of a road with cars that come by, as a still camera sees it. ``length``: after so long it begins again."""
    at = at % length if length else at
    out = np.full((27, 48, 3), 90, np.int16) + np.random.default_rng(int(at * 1000)).integers(-3, 4, (27, 48, 3))
    for begins, lane, shade in cars:
        x = int((at - begins) * (11 + shade % 7))              # none looks and drives quite like the other
        if 0 <= x < 44:
            out[lane:lane + 3, x:x + 5] = shade
    return out


def watched(length, seconds, step=0.09, seed=5, every=1.6):
    from aurelia.mind.tracks import Rounds
    draw = np.random.default_rng(seed)
    cars = [(t + draw.uniform(0, 1.2), int(draw.choice([6, 12, 18])), int(draw.integers(0, 250))) for t in np.arange(0, 200, every)]
    rounds = Rounds()
    found = [t for t in np.arange(100.0, 100.0 + seconds, step) if rounds.next(road(t - 100, cars, length), t)]
    return rounds, found


@pytest.mark.parametrize("length", [6.4, 13.0, 31.7])
def test_a_clip_that_begins_again_is_noticed_once(length):
    rounds, found = watched(length, length + 16)
    assert len(found) == 1 and rounds.again
    assert abs(rounds.began - (100 + length)) < 2.0 and found[0] < 100 + length + 14


@pytest.mark.parametrize("seed, every", [(5, 1.6), (6, 1.6), (7, 3.0), (8, 0.9), (9, 5.0)])
def test_traffic_that_goes_on_is_no_clip_that_begins_again(seed, every):
    rounds, found = watched(0, 90, seed=seed, every=every)
    assert found == [] and not rounds.again


def test_a_tram_is_red_whatever_its_windows_show_and_a_windscreen_does_not_make_a_bus_blue():
    """Cream above and dark red below is a red tram; the sky in a tall windscreen is not the colour of a yellow bus."""
    def painted(top, below, share):
        piece = np.zeros((100, 200, 3), np.uint8)
        piece[:] = top
        piece[int(100 * (1 - share)):] = below
        return colour_of(piece, (0.0, 0.0, 200.0, 100.0), 1.0)
    assert painted((170, 175, 180), (35, 30, 130), 0.45) == "red"              # the pictures are blue, green, red
    assert painted((200, 140, 70), (30, 170, 220), 0.4) in ("yellow", "orange")
    assert painted((190, 190, 190), (185, 185, 185), 0.5) in ("grey", "white")


def test_what_no_look_sees_any_more_is_let_go_at_once():
    """It walked out of its box, and the wall behind it stayed: two looks without it are enough, well before the time is up."""
    wall = np.random.default_rng(3).integers(0, 255, (360, 640, 3), np.uint8)
    following = Tracker()
    following.next(wall, 0.0)
    following.found([Seen("Person", 0.9, (200, 100, 60, 150))], 0.0)
    assert len(following.shown) == 1
    for at in (0.1, 0.2):
        following.next(wall, at)
        following.found([], at)
    assert not following.shown


def test_what_stays_is_told_by_the_clock_where_looks_are_slow():
    """Six looks are half a second on one computer and over four on another, and by then a car has driven by."""
    from aurelia.mind.tracks import Track
    assert Track(1, (0, 0, 9, 9), 5.0, hits=6, since=4.6).stays                     # quick looks
    assert Track(1, (0, 0, 9, 9), 6.4, hits=3, since=5.0).stays                     # slow ones
    assert not Track(1, (0, 0, 9, 9), 5.4, hits=3, since=5.0).stays and not Track(1, (0, 0, 9, 9), 9.0, hits=2, since=5.0).stays


def test_a_person_is_shown_a_little_sooner_than_a_boat():
    for name, shown in (("Person", True), ("Car", True), ("Boat", False)):
        tracker = Tracker()
        tracker.next(scene((WHITE, 100, 150)), 0.0)
        tracker.found([Seen(name, 0.54, (100, 150, 90, 60))], 0.0)
        assert bool(tracker.shown) == shown, name


@pytest.mark.parametrize("height, width, given", [(720, 1280, (640, 384)), (1280, 720, (384, 640)), (600, 600, (640, 640)), (300, 2000, (640, 256)), (270, 480, (640, 384))])
def test_the_quick_finder_is_given_a_picture_in_its_own_shape(height, width, given):
    """Pulled to a square, a street video took more than twice as long to look at. What it finds is still told in the picture's own pixels."""
    from aurelia.mind.nets import Nets

    class Net:
        def get_inputs(self): return [type("I", (), {"name": "p"})]
        def run(self, _, fed):
            self.shape = fed["p"].shape
            logits = np.full((1, 2, 80), -9.0, np.float32)
            logits[0, 0, 2] = 3.0
            return logits, np.array([[[0.5, 0.5, 0.2, 0.4], [0.1, 0.1, 0.1, 0.1]]], np.float32)
    nets, net = Nets(None), Net()
    nets._net = lambda *_: net
    [one] = nets.moving(np.zeros((height, width, 3), np.uint8))
    assert net.shape == (1, 3, given[1], given[0]) and one.name == "Car"
    assert one.box == (round(0.4 * width), round(0.3 * height), round(0.6 * width) - round(0.4 * width), round(0.7 * height) - round(0.3 * height))


def test_a_yellow_car_half_in_the_shade_is_yellow_and_a_dark_one_brown():
    from aurelia.mind.tracks import colour_of
    car = np.full((100, 200, 3), 60, np.uint8)
    car[30:90, 20:180] = cv2.cvtColor(np.uint8([[[22, 180, 95]]]), cv2.COLOR_HSV2BGR)[0, 0]
    assert colour_of(car, (0, 0, 200, 100), 1.0) == "brown"
    car[30:90, 120:180] = cv2.cvtColor(np.uint8([[[22, 180, 205]]]), cv2.COLOR_HSV2BGR)[0, 0]
    assert colour_of(car, (0, 0, 200, 100), 1.0) == "yellow"
