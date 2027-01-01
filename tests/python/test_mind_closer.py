"""Pictures of a video that are gone through once more, for what the quick look missed."""
import cv2
import numpy as np
import pytest

from aurelia.mind import closer
from aurelia.mind.nets import Written


def street(shift=0, blur=0):
    picture = np.full((720, 1280, 3), 90, np.uint8)
    rng = np.random.default_rng(3 + shift)
    for _ in range(60):
        x, y = int(rng.integers(0, 1200)), int(rng.integers(0, 660))
        cv2.rectangle(picture, (x, y), (x + 70, y + 50), tuple(int(v) for v in rng.integers(0, 255, 3)), -1)
    return cv2.GaussianBlur(picture, (0, 0), blur) if blur else picture


def test_of_every_moment_the_sharpest_picture_is_kept():
    moments, clear = closer.Moments(), street()
    for at, picture in ((0.0, street(blur=6)), (0.5, clear), (1.0, street(blur=4)), (1.7, street(blur=5))):
        moments.offer(picture, at, [("person", (0, 0, 9, 9), 1)])
    assert len(moments) == 1
    kept = moments.next()
    assert kept.at == 0.5 and kept.carriers == [("person", (0, 0, 9, 9), 1)] and np.abs(kept.picture().astype(int) - clear).mean() < 6
    assert moments.next() is None


def test_a_picture_that_shows_nothing_new_is_not_kept():
    moments = closer.Moments()
    for n in range(20):
        moments.offer(street(), n * 0.5)
    assert len(moments) == 1
    for n in range(20, 24):
        moments.offer(street(1), n * 0.5)
    moments.settle()
    assert len(moments) == 2


def test_when_there_are_too_many_every_stretch_keeps_one(monkeypatch):
    monkeypatch.setattr(closer, "MOST", 6)
    moments = closer.Moments()
    for n in range(14):
        moments.offer(street(n), n * 1.0)
        moments.settle()
    assert len(moments) == 6 and moments.dropped == 8
    times = [moments.next().at for _ in range(6)]
    assert times[0] == 13.0 and times[1] == 0.0 and 4.0 <= times[2] <= 9.0       # the latest is read first, and then what is furthest from it
    assert len(set(times)) == 6


def test_a_sharp_picture_is_kept_after_a_smear_of_the_same():
    moments = closer.Moments()
    moments.offer(street(blur=6), 0.0)
    moments.settle()
    moments.offer(street(), 0.5)
    moments.settle()
    moments.offer(street(blur=6), 1.0)
    moments.settle()
    assert len(moments) == 2 and moments.next().at == 0.5


def test_what_the_edge_of_a_part_cuts_is_taken_from_the_part_that_has_all_of_it():
    word = (700, 300, 160, 40)                  # in the picture's own pixels

    class Reader:
        looks = 0

        def writing(self, part, least, longest, letters, known, traces=None):
            type(self).looks += 1
            if self.looks == 1:
                return []                       # too small to be found in the whole picture
            found = np.argwhere(part[..., 0] == 255)
            if not len(found):
                return []
            (top, left), (bottom, right) = found.min(0), found.max(0)
            return [Written("Reslaurante", 0.8 if right - left > 150 else 0.95, ((left + right) / 2, (top + bottom) / 2), (float(right - left), float(bottom - top)), 0.0)]
    picture = np.full((720, 1280, 3), 120, np.uint8)
    picture[word[1]:word[1] + word[3], word[0]:word[0] + word[2]] = 255
    found = [one for part in closer.pieces(Reader(), picture) for one in part]
    assert {one.text for one in found} == {"Restaurante"} and Reader.looks == 8          # the whole, once more made small, and six parts
    assert all(abs(one.middle[0] - 780) < 3 and abs(one.middle[1] - 320) < 3 for one in found)


def test_she_stops_in_the_middle_of_a_picture_when_the_video_is_gone():
    looks = []

    class Reader:
        def writing(self, part, *_, **__):
            looks.append(1)
            return []
    list(closer.pieces(Reader(), street(), go_on=lambda: len(looks) < 2))
    assert len(looks) == 2


@pytest.mark.parametrize("read, score, stands", [("Reslaurante", 0.9, "Restaurante"), ("TICKCETS INSIDE", 0.92, "TICKETS INSIDE"), ("Yeltow bus", 0.78, "Yellow bus"), ("Farmacla", 0.8, "Farmacia"),
                                                 ("Velhinho", 0.8, "Velhinho"), ("Reslaurante", 0.99, "Reslaurante"), ("ATM", 0.7, "ATM"), ("O PIANO", 0.7, "O PIANO"), ("Martinez", 0.8, "Martinez")])
def test_a_word_every_street_knows_is_mended_and_a_name_is_left_alone(read, score, stands):
    assert closer.mended(read, score) == stands


def test_a_board_that_goes_on_outside_the_picture_is_kept_when_it_says_something():
    from aurelia.mind.sightings import Album
    album, view = Album(), np.zeros((30, 90, 3), np.uint8)
    assert album.sign(["iyeshExp nmat"], [], view, 1.0, 0.9, 12.0, cut=True) is None
    assert album.sign(["Espada com banana e molho de"], [], view, 1.0, 0.9, 12.0, cut=True) is not None


def test_several_hazy_readings_have_the_whole_of_a_sign_between_them():
    from aurelia.mind.closer import joined
    assert joined([("HILLS TRAMO TOUR", 1, 0.76), ("HILLS TIIMCAR TOUR", 1, 0.66), ("HILLS TRAMCAR TOUN", 1, 0.72)]) == "HILLS TRAMCAR TOUR"
    assert joined([("CAFE CENTPAL", 1, 0.7), ("CAFE CENTRAL", 1, 0.7), ("CAFF CENTRAL", 1, 0.7)]) == "CAFE CENTRAL"
    assert joined([("Bank", 1, 0.7), ("Menu", 1, 0.7), ("Hotel", 1, 0.7)]) == ""          # not of one sign
    assert joined([("CAFE CENTPAL", 1, 0.7), ("CAFE CENTRAL", 1, 0.7)]) == ""             # one against one tells nothing


def test_a_sign_never_read_plainly_says_what_its_readings_share():
    from aurelia.mind.sightings import Album
    album, view = Album(), np.zeros((30, 90, 3), np.uint8)
    for n, text in enumerate(("CAFE CENTPAL", "CAFE CENTRAL", "CAFF CENTRAL")):
        one = album.sign([text], [], view, 1.0 + n, 0.7, 12.0)
    assert one.text == "CAFE CENTRAL"
    assert album.sign(["CAFE CENTRAL 1905"], [], view, 5.0, 0.97, 30.0).text == "CAFE CENTRAL 1905"      # nearer, and plain


def test_smeared_readings_of_one_line_are_one_sign():
    from aurelia.mind.sightings import Album, smeared
    album, view = Album(), np.zeros((30, 90, 3), np.uint8)
    for n, text in enumerate(("GRAND TIINRO TOUR", "GRAND TMIMCA TOON", "GRAND TIIMCAR TOUR")):
        album.sign([text], [], view, 1.0 + n, 0.7, 12.0)
    assert len(album.known("sign")) == 1
    assert not smeared("HOTEL CENTRAL", "HOTEL MIRADOURO") and not smeared("Calle Mayor", "Calle Sol")


def test_a_second_look_does_not_put_a_worse_reading_in_place_of_a_better_one():
    from aurelia.mind.sightings import Album
    album, view = Album(), np.zeros((30, 90, 3), np.uint8)
    one = album.sign(["Green line"], [], view, 1.0, 0.95, 12.0)
    assert album.sign(["6reen 1ine"], [], None, 1.0, 0.7, 0.0, "sign", one).text == "Green line"
    assert album.sign(["Green lines daily"], [], None, 1.0, 0.93, 0.0, "sign", one).text == "Green lines daily"


def test_a_hazy_word_that_is_the_same_every_time_is_believed():
    from aurelia.mind.sightings import Album
    album, view = Album(), np.zeros((30, 90, 3), np.uint8)
    for n in range(3):
        one = album.sign(["WIFI"], [], view, 1.0 + n, 0.7, 12.0)
    album.sign(["WIFI"], [], None, 4.0, 0.7, 0.0, "sign", one)
    assert one.sure


def test_beside_a_picture_already_read_only_the_parts_with_lettering_are_looked_at():
    moments = closer.Moments()
    for n in range(4):
        moments.offer(street(n), n * 0.3)
        moments.settle()
    first = moments.next()
    assert first.only is None
    moments.had(first, [(20, 20, 60, 20)], 1280, 720)                # top left
    second = moments.next()
    assert second.at == 0.0 and second.only is None                    # too far away in time to know
    moments.had(second, [], 1280, 720)
    assert moments.next().only == {1}

    class Reader:
        looks = 0

        def writing(self, part, least, longest, letters, known, traces=None):
            type(self).looks += 1
            return []
    assert len(list(closer.pieces(Reader(), street(), only={1}))) == 2 and Reader.looks == 3      # the whole, once more made small, and that part


def test_when_she_is_behind_every_stretch_gets_a_glimpse_first():
    """On a slow computer one reading takes seconds: what passed in between is seen once before anything is gone through closely."""
    moments = closer.Moments()
    for n in range(50):
        moments.offer(street(n), n * 0.2)
        moments.settle()
    assert moments.unseen == 10 and moments.left == 10
    first = [moments.next() for _ in range(9)]
    assert all(one.glimpse and one.only == set() for one in first)
    times = sorted(one.at for one in first)
    assert all(b - a >= 0.99 for a, b in zip(times, times[1:])) and times[0] < 1.0 and times[-1] >= 9.0
    while (one := moments.next()).glimpse:
        pass
    assert moments.unseen == 0 and one.only is None and moments.left > 5
    assert len(moments) == 49                   # nothing that only had a glimpse is lost


def test_a_vehicle_that_is_close_goes_first_and_is_read_by_itself():
    from types import SimpleNamespace
    from aurelia.mind.nets import Written
    kept, noise = closer.Moments(), np.random.default_rng(3)
    tram = ("train", (100, 50, 300, 200), 7)
    for n in range(closer.BEHIND + 6):
        kept.offer(noise.integers(0, 255, (360, 640, 3), np.uint8), 2.0 * n, [tram] if n == 4 else [("car", (0, 0, 600, 300), 1)])
        kept.settle()
    first = kept.next()
    assert first.at == 8.0 and set(first.near) == {7} and first.glimpse and first.carriers == [tram]
    given = []
    nets = SimpleNamespace(writing=lambda cut, least, **more: (given.append(cut.shape[:2]), [Written("9068", 0.99, (30, 180), (40, 14), 0.0)])[1])
    (one, written), = closer.on_vehicles(nets, first.picture(), [*first.carriers, ("bus", (0, 0, 40, 40), 8)])
    assert one == tram and given == [(200, 300)] * 2 and len(written) == 1 and written[0].middle == (130, 230)


def test_parts_without_a_hint_of_lettering_are_not_read_again():
    from aurelia.mind import closer
    looks = []

    class Nets:
        def writing(self, picture, least, longest=0, letters="", known=None, traces=None, **_):
            looks.append(picture.shape)
            if traces is not None:
                chart = np.zeros((54, 96), np.float32)
                chart[2:5, 2:6] = 0.15              # a faint trace, at the top left only
                traces.append(chart)
            return []
    list(closer.pieces(Nets(), np.zeros((1080, 1920, 3), np.uint8)))
    assert looks == [(1080, 1920, 3)] * 2 + [(635, 800, 3)]       # the whole twice, the second time made small, and one part


def test_a_word_as_high_as_a_hand_is_read_whole_and_not_by_its_letters():
    """From near the finder has "NG" and "ON" out of the middle of a ship's side. Made small, the picture shows all of it."""
    class Reader:
        def writing(self, part, least, longest, letters, known=None, traces=None):
            if longest == closer.AFAR:
                return [Written("NORDSUND LINE", 0.93, (600, 400), (600, 150), -4.0), Written("small", 0.99, (90, 90), (60, 12), 0.0)]
            return [Written("DS", 0.98, (560, 400), (90, 90), 0.0), Written("IMO 5", 0.95, (420, 440), (60, 14), 0.0)] if part.shape[1] == 1280 else []
    found = {one.text for part in closer.pieces(Reader(), street()) for one in part}
    assert found == {"NORDSUND LINE", "IMO 5"}


def test_letters_that_stand_far_apart_are_one_name():
    line = [Written("N", 0.9, (100, 200), (50, 100), 0.0), Written("ORD", 0.95, (300, 198), (200, 100), 0.0), Written("SUND", 0.9, (600, 196), (260, 104), 0.0)]
    one, = closer.on_one_line(line)
    assert one.text == "NORD SUND" and one.score == 0.9 and abs(one.size[0] - 655) < 2 and abs(one.middle[0] - 402.5) < 2
    apart = [line[0], Written("36", 0.9, (900, 200), (80, 100), 0.0), Written("BAR", 0.9, (110, 330), (120, 90), 0.0)]
    assert len(closer.on_one_line(apart)) == 3


def test_a_side_seen_aslant_is_pulled_wide_and_its_box_is_where_it_was():
    class Reader:
        def writing(self, part, least, longest, **_):
            return [Written("NORDSUND", 0.8, (400, 300), (400, 100), 0.0)] if part.shape[1] == 2000 else []
    hull = ("boat", (100, 50, 1000, 600), 3)
    (_, written), = closer.on_vehicles(Reader(), np.zeros((720, 1280, 3), np.uint8), [hull])
    assert [one.text for one in written] == ["NORDSUND"] and written[0].middle == (300, 350) and abs(written[0].size[0] - 200) < 1 and abs(written[0].size[1] - 100) < 1
