"""Which signs an AI is asked to read, what it is shown, and what of its answer is believed."""

import cv2
import numpy as np
import pytest

from aurelia.mind import askread
from aurelia.mind.sightings import Album

VIEW = np.full((40, 200, 3), 120, np.uint8)


def sign(album, *lines, score=0.7, at=1.0, view=VIEW):
    one = album.sign(lines, [], view, at, score, 20.0)
    one.tries = 1
    return one


def test_only_what_she_could_not_read_herself_is_asked():
    album = Album()
    assert askread.wanted(sign(album, "Reitouante Ton"))
    assert not askread.wanted(sign(album, "BAKERY", score=0.98))
    person = sign(album, "Embaindo")
    person.private = True
    assert not askread.wanted(person)


@pytest.mark.parametrize("text", ["AB 12 CDE", "5820 GCE", "M-AB 1234", "Mercado / 12-34-XY"])
def test_what_may_be_a_plate_is_never_shown_and_never_taken_over(text):
    album = Album()
    assert not askread.wanted(sign(album, *text.split(" / ")))
    asked = askread.Asked(sign(album, "Restaurnte Velho"))
    assert askread.believed(asked, text) is None


@pytest.mark.parametrize("text", ["Restaurante O Velhinho", "TICKETS INSIDE", "24 hours", "Risotto 12€", "章魚燒"])
def test_an_ordinary_sign_is_no_plate(text):
    assert not askread.plated(text)


def test_the_sheet_has_the_cut_outs_and_nothing_else():
    picture = cv2.imdecode(np.frombuffer(askread.sheet([VIEW, VIEW[:20]]), np.uint8), cv2.IMREAD_COLOR)
    assert picture.shape[1] == askread.WIDE + 64 and picture.shape[0] <= 2 * (askread.TALL + 12)


def test_a_reply_is_read_line_by_line():
    reply = "Here is what I see:\n1: HILLS TRAMCAR TOUR\n2: ?\n3. \"Restaurante\" / O Velhinho\n4: (unreadable)\n9: made up\n1: again"
    assert askread.answers(reply, 4) == {1: "HILLS TRAMCAR TOUR", 3: "Restaurante / O Velhinho"}


def test_an_answer_that_fits_her_own_letters_stands_at_once():
    asked = askread.Asked(sign(Album(), "HILLSTRONCRNTOUN", score=0.83))
    assert askread.believed(asked, "HILLS TRAMCAR TOUR") == "HILLS TRAMCAR TOUR"


def test_one_that_does_not_has_to_be_the_same_from_another_view():
    asked = askread.Asked(sign(Album(), "DIGNO", score=0.7))
    assert askread.believed(asked, "Farmacia Central") is None
    assert askread.believed(asked, "Hotel Paris") is None
    assert askread.believed(asked, "Farmacia Centrale") == "Farmacia Centrale"


def test_what_stands_is_translated_and_looked_for_anew():
    album = Album()
    one = sign(album, "Reitouante Ton")
    one.done, one.english = True, "nonsense"
    album.stands(one, ["Restaurante", "Taverna"], "Claude")
    assert one.text == "Restaurante Taverna" and one.sure and one.by == "Claude" and not one.done and not one.english
    album.sign(["Reitouante Tan"], [], VIEW, 2.0, 0.7, 20.0)
    assert [s.text for s in album.known("sign")] == ["Restaurante Taverna"]          # another hazy look changes nothing


def test_less_than_she_has_already_changes_nothing():
    asked = askread.Asked(sign(Album(), "Espada com banana e motho de", score=0.84))
    assert askread.believed(asked, "Espada com banana") is None
    assert askread.believed(asked, "Espada com banana e molho de") == "Espada com banana e molho de"


def test_one_sign_made_out_in_two_ways_stands_once_as_the_better_view_has_it():
    album = Album()
    far, near = sign(album, "SILLSTRIKCR", at=1.0), sign(album, "HTTWGTINGTDUR", at=5.0)
    far.views, near.views = [(10.0, VIEW)], [(30.0, VIEW)]
    album.stands(near, ["HILLS TRAMCAR TOUR"], "Claude")
    album.stands(far, ["HILLS THORNTON TOUR"], "Claude")
    assert [one.text for one in album.known("sign")] == ["HILLS TRAMCAR TOUR"]


def test_a_hazy_reading_the_ai_did_not_see_there_is_no_sign():
    one = sign(Album(), "bune", score=0.81)
    one.said[("bune",)] = (3, 0.81)
    assert one.sure
    one.doubted = True
    assert not one.sure


def test_lines_made_up_to_go_with_one_that_is_there_are_left_out():
    asked = askread.Asked(sign(Album(), "熊小丸子", "味苔粉茉副脆", score=0.76))
    assert askread.believed(asked, "熊小丸子 / 原始鲜虾自助中餐 / 电音烤鱼自助中餐 / 小鱼排一元") == "熊小丸子"
    other = askread.Asked(sign(Album(), "Yellow bu", score=0.88))
    assert askread.believed(other, "yellow bus / OFFICIAL SIGHTSEEING TOURS") == "yellow bus / OFFICIAL SIGHTSEEING TOURS"
