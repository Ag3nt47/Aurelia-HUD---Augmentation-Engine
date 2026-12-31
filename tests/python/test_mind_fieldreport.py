"""What the findings of one video say about each other."""

from aurelia.mind import fieldreport as fr
from aurelia.mind.fieldreport import AGAINST, FITS, NEAR, Gathered, Seen
from aurelia.mind.places import Place

LISBON = Place("Lisbon", "PT", lat=38.7167, lon=-9.1333)


def said(all_, how):
    return [tie.what for tie in fr.ties(all_) if tie.how == how]


def test_signs_and_plates_that_agree_with_the_place():
    all_ = Gathered(where=LISBON, signs=[Seen("Saída de emergência", language="Portuguese", tells="Portuguese")], vehicles=[Seen("grey car", country="PT")])
    assert said(all_, FITS) == ["1 sign is in Portuguese, which is spoken in Portugal", "1 plate is from Portugal, like the place"]


def test_what_goes_against_the_rest_comes_first():
    all_ = Gathered(where=LISBON, signs=[Seen("出口", tells="Chinese"), Seen("售票處", tells="Chinese"), Seen("Não fumar", tells="Portuguese")], vehicles=[Seen("van", country="DE")])
    found = fr.ties(all_)
    assert [tie.how for tie in found] == [AGAINST, AGAINST, FITS]
    assert "visitor" in " ".join(said(all_, AGAINST))


def test_a_language_guessed_from_the_country_proves_nothing():
    assert fr.ties(Gathered(where=LISBON, signs=[Seen("Cervejaria", language="Portuguese")])) == []


def test_letters_two_languages_share_speak_for_neither():
    tokyo = Place("Tokyo", "JP", lat=35.68, lon=139.69)
    assert fr.ties(Gathered(where=tokyo, signs=[Seen("出口", tells="Chinese"), Seen("入口", tells="Chinese")])) == []


def test_two_shops_side_by_side_say_where_the_camera_was():
    all_ = Gathered(where=LISBON, signs=[Seen("Café Rio", kind="café", address="Rua Augusta 10", spot=(38.7100, -9.1370)), Seen("Bar Sol", kind="bar", spot=(38.7110, -9.1370))])
    assert said(all_, NEAR) == ["Café Rio and Bar Sol stand 110 m apart, on Rua Augusta: the camera was there"]


def test_a_shop_of_that_name_far_away_is_likely_another_one():
    all_ = Gathered(where=LISBON, signs=[Seen("Café Rio", kind="café", spot=(41.15, -8.61))])
    assert "likely another one" in said(all_, AGAINST)[0]
    all_.wide = True                                    # only the country is known: far from its largest city says nothing
    assert not fr.ties(all_)


def test_a_shop_that_was_read_is_in_the_news():
    all_ = Gathered(where=LISBON, signs=[Seen("Café Rio", kind="café")], news=[("Fire at Café Rio, nobody hurt", "The Paper")])
    assert said(all_, NEAR) == ["Café Rio is in the news: Fire at Café Rio, nobody hurt"]


def test_an_aircraft_against_the_place():
    all_ = Gathered(where=LISBON, aircraft=[Seen("CS-TOW", state="Portugal", spot=(38.9, -9.2))])
    assert "still about" in said(all_, NEAR)[0] and said(all_, FITS) == ["CS-TOW is registered in Portugal, like the place"]


def test_what_is_not_known_is_said():
    assert fr.open_questions(Gathered(doubtful=2, to_read=1, aircraft=[Seen("G-ABCD")])) == [
        "Where this is: nothing names the place yet", "2 signs I could not read for certain", "1 picture of the video I have still to go through", "Whose G-ABCD is"]


def test_the_file_has_it_all_and_no_plate():
    all_ = Gathered(title="A walk", where=LISBON, how="the page's title says so", signs=[Seen("Saída", 3.0, "Exit", "Portuguese")], vehicles=[Seen("grey car", 5.0, country="PT")], counted={"Person": 4, "Bus": 2})
    text = fr.written(all_, "today")
    assert "| Saída | Exit |" in text and "4 people, 2 buses" in text and "Lisbon, Portugal" in text


def test_moments_are_spread_over_the_video():
    all_ = Gathered(signs=[Seen(f"Shop {n}", n * 10.0, kind="shop") for n in range(20)])
    found = fr.moments(all_)
    assert len(found) == 8 and found[0][0] == "0:00" and found[-1][0] == "3:10"


def test_a_rotor_blade_is_no_baseball_bat():
    assert fr.findings(Gathered(counted={"Person": 4, "Baseball bat": 1}))["Came by"] == "4 people"


def test_a_country_is_not_named_twice():
    assert fr.findings(Gathered(where=Place("Nepal", "NP", lat=28.0, lon=84.0)))["Place"] == "Nepal"
