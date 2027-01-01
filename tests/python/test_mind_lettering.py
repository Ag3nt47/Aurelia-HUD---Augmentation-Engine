"""Everything that is written in a video, and what it is written on."""

from aurelia.mind.lettering import LINE, NUMBER, SAYS, TO, Lettering, is_plate, line_of, says_something
from aurelia.mind.nets import Written
from aurelia.mind.tails import agreed

TRAM = ("train", (100, 100, 600, 300), 7)
PLANE = ("airplane", (0, 0, 500, 200), 3)
CAR = ("car", (800, 300, 200, 120), 9)


def piece(text, x, y, score=0.95, tall=30):
    return Written(text, score, (x, y), (len(text) * tall * 0.6, tall), 0.0)


def test_the_line_the_number_and_the_words_on_a_tram_are_told_of_that_tram():
    mine = Lettering()
    for at in (0.0, 1.0):
        rest, touched = mine.sort_out([piece("M10", 300, 130), piece("S+U Hauptbahnhof", 480, 130), piece("9068", 150, 360, 1.0), piece("BVG", 260, 300), piece("APOTHEKE", 900, 60)], [TRAM, CAR], at)
        assert [one.text for one in rest] == ["APOTHEKE"] and touched == {7}
    rows = mine.rows(7)
    assert rows == {LINE: "M10", TO: "S+U Hauptbahnhof", NUMBER: "9068", SAYS: "BVG"}
    assert line_of(rows) == "Line M10 to S+U Hauptbahnhof · number 9068 · BVG"


def test_a_window_frame_is_no_letter_and_one_hazy_reading_is_not_believed():
    mine = Lettering()
    for at in (0.0, 1.0, 2.0):
        mine.sort_out([piece("L", 200, 200, 0.99), piece("厂", 250, 200, 0.96), piece("II", 220, 200, 0.99)], [TRAM], at)
    mine.sort_out([piece("FFS", 300, 200, 0.64), piece("5506", 400, 300, 0.92)], [TRAM], 3.0)
    assert mine.rows(7) == {}
    assert not says_something("L") and not says_something("一") and says_something("36") and says_something("出口")


def test_two_numbers_that_differ_by_one_figure_are_two_numbers():
    mine = Lettering()
    for at in (0.0, 1.0):
        mine.by_itself(piece("9055", 10, 10), at)
        mine.by_itself(piece("9056", 10, 10), at)
    assert sorted(mine.by_themselves()) == ["9055", "9056"]


def test_two_readings_of_one_moment_count_once():
    mine = Lettering()
    mine.by_itself(piece("M6", 10, 10, 0.84), 5.0)
    mine.by_itself(piece("M6", 10, 10, 0.84), 5.1)
    assert mine.by_themselves() == []
    mine.by_itself(piece("M6", 10, 10, 0.84), 6.0)
    assert mine.by_themselves() == ["M6"]


def test_a_number_plate_is_kept_nowhere():
    mine, plate = Lettering(), "AB-CD 1234"
    assert is_plate(plate) and not is_plate("9068") and not is_plate("M10") and not is_plate("Boeing 717")
    for at in (0.0, 1.0):
        rest, touched = mine.sort_out([piece(plate, 850, 350), piece(plate, 300, 300)], [TRAM, CAR], at)
        assert not touched and rest == []
        mine.by_itself(piece(plate, 10, 10), at)
        mine.sort_out([piece(plate, 850, 350)], [("bus", CAR[1], 9)], at)
    assert mine.by_themselves() == [] and mine.rows(7) == {} and mine.rows(9) == {}


def test_what_stood_behind_the_plane_is_not_on_it():
    mine = Lettering()
    for at in (0.0, 1.0):
        mine.sort_out([piece("LA VILLA SHERPANI", 200, 100), piece("Tara Air", 100, 150)], [PLANE], at)
    assert "SHERPANI" in mine.rows(3)[SAYS]
    mine.sort_out([piece("LA VILLA SHERPANI", 700, 100)], [PLANE], 2.0)
    assert mine.rows(3) == {SAYS: "Tara Air"}


def test_hazy_readings_of_an_aircrafts_number_agree_on_it():
    hazy = [("9N-AFXE", 2, 0.87), ("ON-AFXE", 3, 0.99), ("BN-AFXE", 1, 0.7)]
    assert agreed(hazy) == "9N-AFX"
    assert agreed(hazy[1:]) == "" and agreed([("9N-AFX", 1, 0.95)]) == ""                # the marks never read plainly; read once only
    assert agreed([("9N-AFX", 3, 0.95), ("9N-AFK", 3, 0.95)]) == ""                     # which of the two is not known
    mine = Lettering()
    for at, said in enumerate(("9N-AFXE", "ON-AFXE", "9N-AFXE")):
        mine.sort_out([piece(said, 100, 100, 0.9)], [PLANE], float(at))
    assert mine.tail(3) == "9N-AFX" and mine.rows(3) == {}
    assert mine.tail(7) == ""


def test_what_stands_on_a_vehicle_is_not_told_twice():
    mine = Lettering()
    for at in (0.0, 1.0):
        mine.sort_out([piece("9068", 150, 360, 1.0)], [TRAM], at)
        mine.by_itself(piece("9068", 10, 10, 1.0), at + 5)
        mine.by_itself(piece("36", 10, 10, 1.0), at + 5)
    assert mine.by_themselves() == ["36"]
    mine.clear()
    assert mine.by_themselves() == [] and mine.rows(7) == {}


def test_a_part_of_a_number_is_not_another_number():
    mine = Lettering()
    for at in (0.0, 1.0):
        mine.sort_out([piece("9055", 150, 360, 1.0), piece("905", 150, 330, 0.99), piece("00", 300, 200, 0.9)], [TRAM], at)
        mine.by_itself(piece("0055", 10, 10, 0.9), at)
    assert mine.rows(7) == {NUMBER: "9055"}
    assert mine.by_themselves() == []


def test_a_line_in_lamps_is_the_one_read_most_often_on_any_tram():
    mine = Lettering()
    for at in (0.0, 1.0, 2.0):
        mine.on_vehicle(1, "tram", [piece("M10", 200, 130, 0.85)], at)
    for at in (3.0, 4.0):
        mine.on_vehicle(2, "tram", [piece("H10", 200, 130, 0.9), piece("NG", 300, 300, 0.9), piece("23", 300, 200, 0.95)], at)
    assert mine.rows(1) == {LINE: "M10"} and mine.rows(2) == {LINE: "M10"}


def test_three_figures_alone_on_a_tram_are_no_line_until_a_destination_stands_beside_them():
    mine = Lettering()
    for at in (0.0, 1.0):
        mine.on_vehicle(1, "tram", [piece("236", 200, 130, 0.95), piece("9060", 300, 400, 0.95)], at)
        mine.on_vehicle(2, "bus", [piece("245", 200, 130, 0.95), piece("Nordbahnhof", 330, 130, 0.95)], at)
    assert mine.rows(1) == {NUMBER: "9060"}
    assert mine.rows(2)[LINE] == "245"


def test_bits_of_words_and_patterns_are_no_signs():
    from aurelia.mind.sightings import garbled
    assert garbled("cYanaGntaYelow") and garbled("ne ane") and garbled("ERDDERERD")
    assert not any(garbled(sign) for sign in ("Tara Air", "Mississippi", "BANANA BAR", "Bar", "S+U-Bahnhof", "To let", "McDonald's", "PlayStation", "exit", "no entry"))


def test_a_number_read_once_on_the_tram_and_once_beside_it_is_the_trams():
    mine = Lettering()
    mine.on_vehicle(1, "tram", [piece("9060", 300, 400, 0.85)], 3.0)
    assert mine.rows(1) == {}
    mine.by_itself(piece("9060", 310, 400, 0.9), 5.0)
    assert mine.rows(1) == {NUMBER: "9060"}
    assert "9060" not in mine.by_themselves()
    mine.on_vehicle(2, "tram", [piece("9061", 300, 400, 0.85)], 9.0)      # another figure is another tram
    assert mine.rows(2) == {}


def test_a_tail_number_read_once_on_the_plane_is_borne_out_by_what_was_read_beside_it():
    mine = Lettering()
    mine.on_vehicle(1, "airplane", [piece("9N-AIY", 300, 400, 0.95)], 1.0)
    mine.on_vehicle(2, "airplane", [piece("9N-AFX", 300, 400, 0.95)], 1.0)
    assert mine.tail(1) == ""
    for at in (3.0, 5.0):
        mine.by_itself(piece("9N-AIY", 310, 400, 0.9), at)
    assert mine.tail(1) == "9N-AIY" and mine.tail(2) == ""


def test_what_looks_like_an_aircrafts_number():
    from aurelia.mind.tails import may_be
    assert all(may_be(text) for text in ("9N-AIY", "GN-AIV", "AIN-NG", "一AIN", "D–AIXA"))
    assert not any(may_be(text) for text in ("U-Bahn", "Drive-in", "EXIT", "Wi-Fi", "T-Mobile"))


def test_the_pieces_of_a_ships_name_are_the_name():
    letters = Lettering()
    for at, texts in ((0.0, ("LIN", "VIKING LINE")), (1.0, ("LINE", "VIKINGLINE")), (2.0, ("KING LINE", "VIKING LINE")), (3.0, ("LIN", "LINE")), (4.0, ("VIKINGLINE",))):
        letters.on_vehicle(1, "boat", [Written(text, 0.97, (100 * n, 50), (90, 30), 0.0) for n, text in enumerate(texts, 1)], at)
    assert letters.rows(1) == {"Written on it": "VIKING LINE"}


def test_a_plate_in_two_lines_is_not_kept_and_a_name_stays_whole():
    from aurelia.mind.lettering import maker
    from aurelia.mind.tails import piece_of
    album = Lettering()
    word = lambda text, y: piece(text, 200, y, 0.97, 20)         # noqa: E731
    for at in (1.0, 2.0, 3.0):
        album.on_vehicle(1, "car", [word("BRR", 10), word("1234", 34), word("36", 80), word("The Statesman", 120)], at)
        album.on_vehicle(2, "boat", [word("VIKING LI", 10)], at)
    album.on_vehicle(2, "boat", [word("VIKING LINE", 10)], 4.0)
    said = " ".join(album.rows(1).values())
    assert "BRR" not in said and "1234" not in said and "36" in said and "The Statesman" in said
    assert album.rows(2) == {SAYS: "VIKING LINE"}
    assert maker("Domier228") == "Dornier 228"
    assert piece_of("AIY-NG", "9N-AIY") and piece_of("ON-AIY", "9N-AIY") and not piece_of("Sita Air", "9N-AIY") and not piece_of("AIYANA HOTEL", "9N-AIY")


def test_the_halves_of_an_old_plate_are_kept_nowhere_whatever_the_car_is_taken_for():
    for kind in ("truck", "car"):
        mine, old = Lettering(), (kind, (800, 300, 400, 300), 9)
        for at in (0.0, 1.0):
            rest, _ = mine.sort_out([piece("XYZ", 900, 500), piece("1234", 905, 535), piece("36", 1000, 400), piece("QQQ", 300, 500), piece("9876", 302, 532)], [old], at)
        assert {one.text for one in rest} <= {"36"} and "1234" not in str(mine.rows(9)) and "XYZ" not in str(mine.rows(9))
    rest, _ = Lettering().sort_out([piece("BUS", 300, 100), piece("145", 300, 400)], [CAR], 0.0)
    assert len(rest) == 2                       # not one above the other: the name of a stop and a house
