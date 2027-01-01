"""Hazy lettering from several pictures of it: what they agree on is told, and nothing else."""

import cv2
import numpy as np

from aurelia.mind.clearing import plain
from aurelia.mind.unhaze import agreed, crispness, key, laid_over, together, unhaze


def drawn(text="NORD 77", dx=0.0, smear=0, noise=0.0, seed=0):
    picture = np.full((60, 230, 3), 220, np.uint8)
    cv2.putText(picture, text, (20, 42), cv2.FONT_HERSHEY_DUPLEX, 1.3, (30, 30, 30), 3, cv2.LINE_AA)
    picture = cv2.warpAffine(picture, np.float32([[1, 0, dx], [0, 1, 0]]), (230, 60), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    if smear:
        picture = cv2.blur(picture, (smear, 1))
    return np.clip(picture + np.random.default_rng(seed).normal(0, noise, picture.shape), 0, 255).astype(np.uint8)


class Nets:
    """Reads what it is told to, one after the other."""

    def __init__(self, *lines):
        self.lines, self.asked, self.letters = lines, 0, set()

    def line(self, strip, turned=True, letters=""):
        self.asked += 1
        self.letters.add(letters)
        return self.lines[(self.asked - 1) % len(self.lines)]

    def writing(self, picture, least=0.5, longest=1280):
        return []

    def sharpen(self, picture, largest=420):
        return np.repeat(np.repeat(picture, 2, 0), 2, 1)


SIX = [drawn(dx=n * 1.3, noise=5, seed=n) for n in range(6)]


def test_what_most_readings_say_is_told_as_it_is_written():
    text, chance = agreed([("Café Nord", 0.95), ("Cafe Nord", 0.7), ("Café Nord", 0.96), ("Gate Nord", 0.6), ("Café Nord", 0.9), ("Café Nord", 0.9)])
    assert text == "Café Nord" and chance > 0.7


def test_one_good_reading_alone_is_not_enough():
    assert agreed([("BAKERY", 0.97)])[1] < 0.6


def test_readings_that_differ_leave_their_letters_open():
    text, chance = agreed([("VELOX", 0.9), ("VELOK", 0.9), ("VELOA", 0.9)])
    assert text == "VELO?" and chance < 0.6
    assert agreed([("QWERT", 0.7), ("ZUIOP", 0.7), ("ASDFG", 0.7)])[0] == ""


def test_an_end_that_is_cut_off_in_some_pictures_is_not_lost():
    assert agreed([("095", 0.95), ("095", 0.95), ("7095", 0.95), ("7095", 0.93), ("7095", 0.9), ("095", 0.95), ("095", 0.95)])[0] == "7095"


def test_a_single_stroke_is_never_sure():
    assert agreed([("I", 0.8)] * 8)[1] < 0.6


def test_other_scripts_are_told_too():
    assert agreed([("Аптека", 0.95)] * 5)[0] == "Аптека" and key("Ö-L 1") == "OL1" and plain("Trawöl") == "TRAWOL"


def test_it_stops_as_soon_as_they_agree_and_hears_the_reader_of_the_country():
    nets = Nets(("NORD 77", 0.99))
    got = unhaze(nets, SIX, letters="latin")
    assert got.text == "NORD 77" and got.sure == "sure" and nets.asked <= 12 and nets.letters == {"latin"}
    assert got.picture is not None and got.picture.shape[0] >= 60 and got.before is not None


def test_a_stopped_video_is_one_look_and_not_six():
    nets = Nets(("NORD 77", 0.99))
    got = unhaze(nets, [SIX[0]] * 6)
    assert not any(way.startswith("Picture 2") for way, _ in got.ways)


def test_what_nobody_can_read_comes_back_unclear_and_with_a_picture():
    got = unhaze(Nets(("NQRB", 0.6), ("WOLD", 0.62), ("", 0.0), ("77", 0.5)), SIX, speed=(600, 0))
    assert got.sure == "no" and got.chance < 0.6 and got.picture is not None
    assert unhaze(Nets(("X", 0.9)), []).text == ""


def test_a_way_that_fails_leaves_the_others():
    class Broken(Nets):
        def writing(self, *a, **k):
            raise RuntimeError

        def sharpen(self, *a, **k):
            raise RuntimeError
    assert unhaze(Broken(("NORD 77", 0.85), ("NORD 71", 0.6)), SIX).text == "NORD 77"


def test_it_goes_on_while_they_do_not_agree():
    nets = Nets(("NORD 77", 0.8), ("NORD 71", 0.8))
    got = unhaze(nets, SIX)
    assert got.sure == "no" and nets.asked > 15 and got.text == "NORD 7?"


def test_it_ends_when_its_time_is_over():
    nets = Nets(("NORD 77", 0.5))
    unhaze(nets, SIX, within_s=0.0)
    assert nets.asked <= 6


def test_moved_pictures_are_laid_on_each_other_and_the_noise_goes():
    clean = drawn()
    (fit, laid), = laid_over(clean, [drawn(dx=7.4)])
    inside = (slice(8, -8), slice(16, -16))
    assert fit > 0.95 and np.abs(laid[inside].astype(int) - clean[inside]).mean() < 4 < np.abs(drawn(dx=7.4)[inside].astype(int) - clean[inside]).mean()
    noisy = [drawn(noise=25, seed=n) for n in range(6)]
    stacked, larger = together(noisy)
    want = cv2.resize(clean, stacked.shape[1::-1], interpolation=cv2.INTER_CUBIC)
    alone = cv2.resize(noisy[0], stacked.shape[1::-1], interpolation=cv2.INTER_CUBIC)
    assert larger > 1 and np.abs(stacked.astype(int) - want).mean() < 0.6 * np.abs(alone.astype(int) - want).mean()


def test_a_smeared_picture_is_left_out():
    sharp, hazy = drawn(), drawn(smear=21)
    assert crispness(hazy) < 0.6 * crispness(sharp)
    alone, _ = together([sharp])
    assert np.array_equal(together([hazy, sharp, hazy])[0], alone)


def test_the_large_reader_confirms_and_never_decides():
    class Large(Nets):
        says = "NORD 77", 0.9

        def finer(self, strip, before, soon=False):
            return self.says
    doubtful = [("NORD 77", 0.7), ("NQRB 71", 0.66), ("HORD 7", 0.66)]
    assert unhaze(Large(*doubtful), SIX).sure == "no"
    got = unhaze(Large(*doubtful), SIX, slow=True)
    assert got.text == "NORD 77" and got.sure == "likely"
    other = Large(*doubtful)
    other.says = "LORD 77", 0.99
    assert unhaze(other, SIX, slow=True).sure == "no"
