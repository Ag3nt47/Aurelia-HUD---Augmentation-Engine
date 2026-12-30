"""The snapshots of what goes by in a video."""

import numpy as np

from aurelia.mind.sightings import SIGN, VEHICLE, Album, alike, garbled


def view(level=128, size=(20, 60)):
    return np.full((*size, 3), level, np.uint8)


def test_a_sign_seen_from_afar_and_near_is_one_and_its_best_view_stays():
    album = Album()
    album.sign(["GOSTILNA"], ["a"], view(1), 1.0, 0.7, 9)
    album.sign(["GOSTILNA", "PRI MOSTU"], ["b"], view(2), 2.0, 0.95, 30)
    one = album.sign(["GOSTlLNA"], ["a"], view(3), 2.5, 0.65, 12)
    assert len(album.known(SIGN)) == 1 and one.lines == ("GOSTILNA", "PRI MOSTU") and one.best[0, 0, 0] == 2 and one.keys == {"a", "b"}
    assert album.sign(["PEKARNA"], ["c"], view(), 3.0, 0.9, 20) is not one
    assert not alike("BAR", "BANK") and alike("Mobll", "Mobil")


def test_it_is_looked_into_also_when_it_has_gone_out_of_sight():
    album = Album()
    album.sign(["CAFE CENTRAL"], ["a"], view(), 10.0, 0.9, 20)
    assert album.next(10.2) is None                     # it may come nearer yet
    one = album.next(10.6)                              # gone by: from the snapshot
    assert one.text == "CAFE CENTRAL" and album.next(30.0) is None      # nobody else takes it meanwhile
    album.finish(one, 11.0)
    assert one.done and album.next(30.0) is None and album.waiting() == 0


def test_what_needs_a_translator_that_is_on_its_way_is_asked_again():
    album = Album()
    album.sign(["PEIXE FRESCO"], ["a"], view(), 0.0, 0.9, 20)
    one = album.next(5.0)
    album.finish(one, 5.0, wait=True)
    assert not one.done and album.next(6.0) is None and album.next(12.0) is one


def test_the_one_she_is_on_goes_before_all_others():
    album = Album()
    album.sign(["GRAND HOTEL"], ["big"], view(), 0.0, 0.95, 80)
    album.sign(["TABERNA"], ["small"], view(), 0.0, 0.7, 14)
    assert album.next(5.0, first="small").text == "TABERNA" and album.next(5.0).text == "GRAND HOTEL"


def test_every_vehicle_is_kept_with_its_best_views_and_looked_at_again_when_it_comes_near():
    album = Album()
    rough = np.random.default_rng(1).integers(0, 255, (80, 120, 3), np.uint8)
    for n, area in enumerate((2000, 4000, 9000, 6000)):
        album.vehicle(7, "grey car", "grey", rough, n * 0.5, area)
    assert len(album.known(VEHICLE)) == 1 and len(album.of("v7").views) == 3 and not album.wants_view(7, 1000) and album.wants_view(8, 1000)
    one = album.next(5.0, (VEHICLE,))
    album.finish(one, 5.0)
    assert one.done and one.title == "grey car"
    album.vehicle(7, "grey car", "grey", rough, 6.0, 90000)
    assert not one.done
    one.name, one.colour = "estate car", "grey"
    assert one.title == "grey estate car"


def test_the_oldest_that_is_done_with_makes_room():
    from aurelia.mind import sightings
    album = Album()
    for n in range(sightings.MOST + 5):
        album.vehicle(n, "car", "", view(), float(n), 5000)
    assert len(album.all) == sightings.MOST and album.of("v0") is None


def test_a_careful_second_reading_stands_and_takes_the_garbled_double_with_it():
    album = Album()
    picture = np.zeros((20, 60, 3), np.uint8)
    first = album.sign(["HILLSTOAMCO TOUR"], ["a"], picture, 1.0, 0.75, 20)
    second = album.sign(["HNLSTHIMA TOJP"], ["b"], picture, 2.0, 0.85, 22)
    assert first is not second and not second.sure              # read once, and hazily
    album.sign(["HILLS TRAMCAR", "TOUR"], second.keys, None, 2.0, 0.81, 0.0, SIGN, second)
    assert album.known(SIGN) == [second] and second.keys == {"a", "b"} and second.first == 1.0 and second.sure
    for at in (2.5, 3.0, 3.5, 4.0):
        album.sign(["HNLSTHIMA TOJP"], ["b"], picture, at, 0.9, 22)
    assert second.text == "HILLS TRAMCAR TOUR"


def test_a_plain_word_is_a_sign_too_and_says_what_it_means():
    from aurelia.mind.sightings import everyday
    assert everyday("ATM") == "A cash machine" and everyday("Wi-Fi") == "Wireless internet" and everyday("MENU") and not everyday("Hotel Union")


def test_a_mark_laid_over_the_video_goes_from_the_list_with_all_its_readings():
    """The logo of the one who filmed it stood in the list three times, each time read a little differently."""
    album = Album()
    for text in ("Yasin itc yasni", "Yasini", "Hagia Sophia", "TÜNEL"):
        album.sign([text], [text], np.full((20, 60, 3), 90, np.uint8), 1.0, 0.9, 20.0)
    album.forget_marks(["Yasin ilcebay"])
    assert [one.text for one in album.all] == ["Hagia Sophia", "TÜNEL"]
    album.forget_marks([])
    album.forget_marks(["TV"])                                                  # too short to go by
    assert len(album.all) == 2


def test_bits_of_words_are_no_sign():
    for text in ("-Jgl SL Soutn shExp West", "Rstr brk CafeBr nnt"):
        assert garbled(text), text
    for text in ("Bank Sepah", "Chamran Exp. North", "McDonald's Drive In", "Vali-ye-Asr St. North", "KFC BBQ XL", "Restaurante Velhinho", "健康不油腻"):
        assert not garbled(text), text
    album = Album()
    view = np.full((20, 60, 3), 90, np.uint8)
    assert album.sign(["iyeshExp"], ["a"], view, 1.0, 0.9, 20.0, cut=True) is None and not album.all
    album.sign(["Niyayesh Exp."], ["a"], view, 1.5, 0.9, 20.0)
    assert album.sign(["Niyayesh Exp."], ["a"], view, 2.0, 0.9, 20.0, cut=True) is album.all[0]       # it leaves the picture: still that one
