"""Many readings of one sign are one sign, and the best of them is what it says."""

import pytest

from aurelia.mind.consensus import overlapped

from aurelia.mind import consensus as c


@pytest.mark.parametrize("read, meant", [("EUPHORIG CELEBRATON", "EUPHORIC CELEBRATION"), ("BROADWAY'S \"EUPHORIG", "BROADWAY'S \"EUPHORIC"), ("UGGAGE", "LUGGAGE")])
def test_a_letter_that_looks_like_another_is_set_right(read, meant):
    assert c.set_right(read, "US") == meant


@pytest.mark.parametrize("name", ["VERSACE", "KIKA", "LinkNYC", "VIKING LINE", "B-2425", "9N-AIY", "2102", "Nádraží Hostivař", "中國貨運航空 CHINA CARGO", "CAF", "Lufthansa", "TESCO", "OIF1S"])
def test_names_and_numbers_are_left_alone(name):
    assert c.set_right(name, "GB") == name


def test_another_language_is_not_made_english():
    assert c.set_right("CELEBRATON", "HU") == "CELEBRATON" and c.set_right("ETELE", "HU") == "ETELE"


def test_a_scrap_is_the_sign_it_was_cut_from():
    log = ["BROADWAY'S EUPHORIC CELEBRATION", "LUGGAGE", "CHINA CARGO"]
    for scrap, whose in (("CELEBR", 0), ("EUP CELEB BROA", 0), ("GGAG", 1), ("HINA CARGO", 2)):
        found = c.compare(scrap, log)
        assert found is not None and (found.index, found.how) == (whose, c.SAME), scrap


def test_a_fuller_reading_takes_the_place_of_a_scrap():
    found = c.compare("PIAZZA", ["PAZZA PALZL"])
    assert found is not None and found.how == c.BETTER
    found = c.compare("BROADWAY'S EUPHORIC CELEBRA", ["EUPHORIC CELEBRATION"])
    assert found is not None and found.how == c.BETTER
    assert c.joined("BROADWAY'S EUPHORIC CELEBRA", "EUPHORIC CELEBRATION") == "BROADWAY'S EUPHORIC CELEBRATION"


@pytest.mark.parametrize("new, old", [("38", "33"), ("Gate 5", "Gate 4"), ("PARK", "BRYANTPARK"), ("Coffee House", "Coffee Shop"), ("WIKIPEDIA", "dia the free encyclopedia"), ("7095", "7094"), ("VIKING LINE", "LINE 22")])
def test_two_signs_stay_two(new, old):
    assert c.compare(new, [old]) is None


def test_odd_letters_wait_to_be_read_again():
    assert c.scrap("KEI", 0.8) and c.scrap("ORL", 0.7) and not c.scrap("CAF", 0.97)
    assert not c.scrap("BUS", 0.7) and not c.scrap("33", 0.6) and not c.scrap("KEVANI", 0.8) and not c.scrap("華航", 0.6)


def test_words_that_ran_together_are_parted_and_names_are_not():
    from aurelia.mind.consensus import parted, set_right, overlapped
    assert set_right("billions ofeditors", "US") == "billions of editors" and set_right("25yearsof Identity", "US") == "25 years of Identity"
    assert parted("fromall") == "from all" and parted("isabout") == "is about"
    for name in ("Starbucks", "STARBUCKS", "Tobias", "Youtube", "atelier", "fromagerie", "toyota", "andaz", "theatre", "island", "b2425"):
        assert parted(name) == name, name


def test_the_end_of_a_word_at_the_edge_is_told_from_a_short_sign():
    from aurelia.mind.consensus import half
    assert half("KOF") and half("IC") and half("MON") and half("-LO")
    assert not half("BUS") and not half("OPEN") and not half("190") and not half("WIKIPEDIA") and not half("B-2425")


def test_chinese_and_english_on_one_sign_are_compared_each_by_itself():
    from aurelia.mind.consensus import compare, words
    assert words("貨運航空CHINA CARGO") == ["貨運航空", "china", "cargo"]
    assert compare("中国货運航 CHINA CARGO", ["B-2425", "貨運航空CHINA CARGO"]).index == 1
    assert compare("東京駅前", ["東京駅"]) is not None
    assert compare("小上海香", ["石板烤肉"]) is None and compare("大阪駅", ["京都駅"]) is None


def test_a_town_is_not_made_into_a_word():
    for name in ("REDDING", "Nanning", "Cushing", "Whittier"):
        assert c.righted(name) == name
    assert c.righted("GELEBRATION") == "CELEBRATION"


def test_two_odd_letters_and_rows_of_cut_off_pieces_wait_until_they_are_read_again():
    for text in ("IC", "AB", "KOF 10N", "KOF 10N 10N KOF"):
        assert c.scrap(text, 0.99), text
    for text in ("US", "WC", "M10", "CAF", "2102 CAF", "9N-AIY", "B-2425", "GATE 4", "KOF Mormon", "華航", "104"):
        assert not c.scrap(text, 0.97), text


def test_a_piece_of_a_longer_word_waits_and_a_name_does_not():
    for text in ("CELEBRA", "UGGAGE", "EUPHOR BRATION", "encycloped"):
        assert c.scrap(text, 0.99), text
    for text in ("CELEBRATION", "Italiano", "KEVANI", "WIKIPEDIA", "HAKKASAN", "PIAZZA", "SNACKS", "Berlin", "CELEBRA 2102", "華航", "LUGGAGE"):
        assert not c.scrap(text, 0.99), text


def test_a_serial_number_is_one_number_half_hidden_or_with_the_emblem_read_as_figures():
    from aurelia.mind import consensus
    assert consensus.serial("292 PCG-1636") == consensus.serial("PCG-1636") == "PCG-1636" and not consensus.serial("Gate 4")
    better = consensus.compare("PCG-1636", ["COAST GUARD", "G-1636"])
    assert better.index == 1 and better.how == consensus.BETTER and consensus.joined("PCG-1636", "G-1636") == "PCG-1636"
    assert consensus.compare("02 G-1636", ["PCG-1636"]).how == consensus.SAME
    assert consensus.compare("PCG-1637", ["PCG-1636"]) is None


def test_two_halves_of_a_number_are_one():
    from aurelia.mind.consensus import overlapped
    assert overlapped("PCG-16", "G-1636") == overlapped("G-1636", "PCG-16") == "PCG-1636"
    assert overlapped("1636", "3655") == "" and overlapped("LINE 6B", "6B12") == ""
    assert overlapped("G-1636", "PCG-1636") == ""           # that is not half of it: it is its end
