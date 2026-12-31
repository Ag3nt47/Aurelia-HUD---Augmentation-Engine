"""A place in a video's title that no table of towns has."""

from aurelia.mind import premises


def answers(*found):
    asked = []

    def ask(address, params, pause=0.0):
        asked.append(params)
        return list(found)
    ask.asked = asked
    return ask


def one(name, lat, lon, category="aeroway"):
    return {"name": name, "display_name": f"{name}, Somewhere", "lat": str(lat), "lon": str(lon), "category": category}


def test_an_airport_is_found_by_its_name():
    ask = answers(one("Lukla Airport", 27.687, 86.73), one("Lukla", 27.689, 86.731, "place"))
    found = premises.titled("Lukla airport, Nepal - Video", "NP", ask)
    assert (found.name, found.country, round(found.lat, 2)) == ("Lukla airport", "NP", 27.69)
    assert ask.asked[0]["q"] == "Lukla airport" and ask.asked[0]["countrycodes"] == "np"


def test_a_first_word_is_just_a_word():
    ask = answers(one("Morning", 35.0, 51.0, "place"))
    assert premises.titled("Morning drive, Iran", "IR", answers()) is None
    assert premises.titled("Morning drive", "IR", ask) is None and not ask.asked


def test_a_shop_or_several_of_one_name_say_nothing():
    assert premises.titled("Walk in Springfield, USA", "US", answers(one("Springfield", 39.8, -89.6, "place"), one("Springfield", 42.1, -72.5, "place"))) is None
    assert premises.titled("Walk in Lukla, Nepal", "NP", answers(one("Lukla", 27.7, 85.3, "shop"))) is None


def test_no_map_no_place():
    def ask(*a, **k):
        raise OSError("no line")
    assert premises.titled("Lukla airport, Nepal", "NP", ask) is None


def test_a_field_named_after_a_man_is_known_by_its_town():
    ask = answers({**one("Tenzing-Hillary Airport", 27.687, 86.73), "address": {"aeroway": "Tenzing-Hillary Airport", "town": "Lukla", "country": "Nepal"}})
    assert premises.titled("Lukla airport, Nepal - Video", "NP", ask).name == "Lukla airport"


def test_the_country_itself_is_no_place_in_it():
    ask = answers(one("Nepal", 28.1, 84.0, "boundary"))
    assert premises.titled("Mountains of Nepal - Video", "NP", ask) is None and not ask.asked


def test_the_papers_leave_the_airport_out():
    assert premises.bare_name("Lukla airport") == "Lukla" and premises.bare_name("Berlin") == "Berlin"
