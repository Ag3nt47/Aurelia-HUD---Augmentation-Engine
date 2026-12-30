"""Six ways to get to the bottom of a picture: copies, signs of editing, the place, side by side, sources, corrections."""

import time
from collections import Counter

import cv2
import numpy as np
import pytest

from aurelia.hud import proof as hud
from aurelia.mind import evidence, origins, scenes
from aurelia.mind.commands import understand
from aurelia.mind.eyes import Eyes, Guess, Sight
from aurelia.mind.lookup import Found
from aurelia.mind.places import heart_of
from aurelia.mind.scholar import Look
from aurelia.mind.tracks import Track
from aurelia.sense.snap import Target

from test_hud_assistant import app, helper, until  # noqa: F401 - the fixtures


def photo(seed=1, size=(420, 640)):
    """Something with as much in it as a photo has: soft shapes, edges and grain."""
    rng = np.random.default_rng(seed)
    base = cv2.resize(rng.integers(30, 225, (14, 21, 3), dtype=np.uint8), size[::-1], interpolation=cv2.INTER_CUBIC)
    for _ in range(70):
        x, y, r = int(rng.integers(size[1])), int(rng.integers(size[0])), int(rng.integers(6, 34))
        cv2.circle(base, (x, y), r, tuple(int(v) for v in rng.integers(0, 255, 3)), -1 if rng.random() < 0.5 else 2)
    return np.clip(base + rng.normal(0, 5, base.shape), 0, 255).astype(np.uint8)


def sent(picture, quality=88):
    return cv2.imdecode(cv2.imencode(".jpg", picture, [cv2.IMWRITE_JPEG_QUALITY, quality])[1], cv2.IMREAD_COLOR)


# -- signs of editing
def test_a_piece_put_in_twice_is_found_where_it_is():
    picture = photo(3)
    assert evidence.copied(sent(picture)) == []
    changed = picture.copy()
    changed[260:350, 420:530] = picture[60:150, 100:210]
    found = evidence.copied(sent(changed))
    assert len(found) == 1
    boxes = sorted([found[0].first, found[0].second])
    for (x, y, w, h), (px, py) in zip(boxes, ((100, 60), (420, 260))):
        assert px - 4 <= x and x + w <= px + 114 and py - 4 <= y and y + h <= py + 94


def test_a_pattern_that_goes_on_is_no_copied_piece():
    tile = photo(5, (60, 80))
    assert evidence.copied(sent(np.tile(tile, (6, 7, 1)))) == []


# -- side by side
def test_what_differs_is_marked_though_the_second_was_cut_and_brightened():
    one = photo(7)
    two = one.copy()
    two[200:260, 300:380] = photo(8)[20:80, 20:100]
    two = sent(cv2.convertScaleAbs(cv2.resize(two[20:400, 30:620], None, fx=0.9, fy=0.9, interpolation=cv2.INTER_AREA), alpha=1.07, beta=5))
    apart = evidence.differences(one, two)
    assert apart.same and len(apart.first) == 1 and apart.turned
    x, y, w, h = apart.first[0]
    assert abs(x - 300) < 16 and abs(y - 200) < 16 and w < 110 and h < 90
    x, y, w, h = apart.second[0]
    assert abs(x - (300 - 30) * 0.9) < 16 and abs(y - (200 - 20) * 0.9) < 16
    assert evidence.differences(one, sent(one[10:, 10:])).first == []
    assert not evidence.differences(one, photo(9)).same


def test_a_copy_of_a_photo_is_told_from_another_photo():
    one = photo(11)
    assert evidence.same_picture(one, sent(cv2.resize(one, (320, 210), interpolation=cv2.INTER_AREA)))
    assert not evidence.same_picture(one, photo(12))


def test_two_texts_are_compared_line_by_line():
    assert evidence.changes("The budget is $900. We land at 18:40.\nBring a coat.", "The budget is $1,200. We land at 18:40.\nBring a coat. The taxi is booked.") == \
        [("The budget is $900.", "The budget is $1,200."), ("", "The taxi is booked.")]


def test_what_two_things_do_not_share_comes_first():
    rows = evidence.rows_apart({"Made by": "Ford", "Top speed": "200 km/h", "Seats": "2"}, {"Made by": "Ford", "Top speed": "250 km/h", "Doors": "4"})
    assert rows[0] == ["Top speed", "200 km/h", "250 km/h"] and rows[1][0] == "Made by"


# -- where it was taken
@pytest.fixture(scope="module")
def lands():
    return scenes.Scenes()


def test_a_country_is_told_by_its_look_and_better_by_its_signs(lands):
    names, table, _, _ = lands._table()
    japan = table[names.index("Japan")]
    plain = lands.lands([japan])
    assert plain.best[0] == "Japan" and sum(c for _, c in plain.guesses) <= 101
    mixed = [table.mean(axis=0) + 0.05 * table[names.index("Iceland")]]        # a street that could be anywhere
    signs = lands.lands(mixed, ["駅前 タクシー"])
    assert signs.best[0] == "Japan" and ("On the signs", "Japanese") in signs.clues
    assert "Japanese on the signs" in scenes.sentence(signs)


def test_several_pictures_of_a_video_are_added_up(lands):
    names, table, _, _ = lands._table()
    found = lands.lands([table[names.index("Iceland")], table[names.index("Iceland")], table[names.index("Norway")]])
    assert found.looks == 3 and found.best[0] == "Iceland"


def test_a_landmark_is_a_spot_on_the_map():
    found = scenes.Scenes.landmark("Eiffel Tower", 96, [{"lat": 48.858, "lon": 2.294}])
    assert found.spot.lat == 48.858 and "taken there" in scenes.sentence(found)


def test_where_people_are_and_live_is_left_alone():
    assert scenes.may_place("thing", "Person", "a city street", 1)
    assert scenes.may_place("", "sofa", "a living room", 0)
    assert not scenes.may_place("scene", "street", "a city street", 0)
    assert heart_of("Japan").name == "Tokyo" and heart_of("Nowhere") is None


# -- who says so
def test_each_fact_has_its_source_and_its_age():
    now = time.time()
    found = Found("Lion", "animal", "Lion", facts={"Status": "Vulnerable"}, sources=["Wikipedia", "Wikidata"], at=now - 3 * 86400)
    found.says("Wikidata", now - 3 * 86400)
    look = Look(Target("image", (0, 0, 9, 9)), (), 0.0, about="picture", name="lion", found=found, rows={"In short": "Large cat", "Status": "Vulnerable"}, deeper={"Light": "dusk"})
    rows = {r[0]: r[2:] for r in origins.table(look, {**look.rows, **look.deeper})}
    assert rows["Status"] == ["Wikidata", "3 days old"] and rows["In short"][0] == "Wikipedia" and rows["Light"] == ["my eyes", "now"]
    marks, notes = origins.footnotes(look, [*look.rows, "Light"])
    assert marks["Light"] == "³" and notes[1] == "² Wikidata, 3 days old" and all(len(n) <= 32 for n in notes)


# -- "that is wrong"
def test_a_refused_name_does_not_come_back_for_that_picture(tmp_path):
    eyes = Eyes(where=tmp_path)
    eyes._load()
    numbers = eyes._table[100]
    first = eyes.judge(numbers).best.name
    eyes.refuse(first, numbers)
    assert eyes.judge(numbers).best.name != first
    assert eyes.judge(eyes._table[1500]).best is not None
    again = Eyes(where=tmp_path)                # and after a new start
    assert again.judge(numbers).best.name != first
    again.allow(first, numbers)
    assert again.judge(numbers).best.name == first


def looked_at(helper, names=(("Boeing 747", "vehicle", 0.15), ("Airbus A380", "vehicle", 0.13), ("helicopter", "vehicle", 0.1))):  # noqa: F811
    research = helper.research
    numbers = np.ones(768, np.float32) / np.sqrt(768)
    guesses = tuple(Guess(*n) for n in names)
    research.eyes.judge = lambda found, most=5, began=None: Sight(guesses, found)
    research.eyes.refuse = lambda name, found: None
    research.eyes.allow = lambda name, found: None
    research.eyes.traits = lambda seen: ""
    research.scholar.online = False
    look = Look(Target("image", (100, 100, 400, 300), window="Planes"), ("a",), time.monotonic(), about="picture", state="ready", name=guesses[0].name, sort="vehicle", sure="sure",
                sight=Sight(guesses, numbers), picture=photo(2), rows={"In short": "An airliner", "Length": "70 metres"}, story="aurelia-research-7")
    research.scholar.standing = look
    return look


def test_one_press_takes_the_next_guess_and_another_takes_it_back(app, helper):  # noqa: F811
    look = looked_at(helper)
    helper.key("wrong")
    assert look.name == "Airbus A380" and look.sure == "likely" and "Length" not in look.rows
    assert until(app, lambda: any("Not a Boeing 747" in said and "Airbus A380" in said for said in helper.said)), helper.said
    helper.key("wrong")
    assert look.name.lower() == "helicopter"
    helper.key("wrong")
    assert look.name == "" and until(app, lambda: any("no better guess" in said for said in helper.said))
    helper._obey(understand("you were right"), "you were right") if hasattr(helper, "_obey") else helper.research.obey(understand("you were right"))
    assert look.name.lower() == "helicopter"


def test_a_correction_stays_with_the_thing_in_a_video(app, helper):  # noqa: F811
    research = helper.research
    follower = research.follower
    look = looked_at(helper)
    look.track = 4
    follower._names[4] = ("Boeing 747", 90, 5000.0, 3)
    assert helper.research.proof.wrong()
    assert follower._names[4][0] == "Airbus A380" and "boeing 747" in follower.refused[4]
    research.eyes.numbers = lambda picture: np.ones(768, np.float32) / 28
    from aurelia.mind import eyes as sight
    before, sight.ready = sight.ready, lambda: True
    try:
        assert research._name_moving(photo(1), "airplane", frozenset(follower.refused[4]))[0] != "Boeing 747"
    finally:
        sight.ready = before
    follower._names[5], five = ("bus", 80, 1.0, 1), Track(5, (0, 0, 9, 9), 0.0, names=Counter(["Car"]))
    follower.corrected(5, "bus", "", 0)
    assert follower.words(five).endswith("car")


# -- on the HUD
def shown(app, helper, story):  # noqa: F811
    assert until(app, lambda: story in helper.manager.stories, 8.0), helper.said
    return helper.manager.stories[story]


def test_two_pictures_come_up_side_by_side(app, helper):  # noqa: F811
    look = looked_at(helper)
    before = Look(Target("image", (0, 0, 9, 9)), ("b",), 0.0, about="picture", name="Airbus A380", picture=photo(4), rows={"Length": "73 metres"}, record="x")
    helper.research.scholar._dived = [before, look]
    helper.research.obey(understand("compare this with the last one"))
    frames = shown(app, helper, "aurelia-proof-beside").frames
    assert {"both", "facts"} <= set(frames)
    assert until(app, lambda: any("Length: 70 metres against 73 metres" in said for said in helper.said))


def test_the_last_one_is_another_photo(app, helper):  # noqa: F811
    """Looked at twice, or called something else meanwhile, a photo is still the same one."""
    look = looked_at(helper)
    where = Target("image", tuple(look.target.rect))
    again = Look(where, ("c",), 0.0, about="picture", name="car", picture=look.picture.copy(), record="z")
    edited = look.picture.copy()
    edited[260:350, 420:530] = edited[60:150, 100:210].copy()
    assert helper.research.proof._one_photo(again, look)
    assert not helper.research.proof._one_photo(Look(where, ("d",), 0.0, about="picture", name=look.name, picture=edited, record="w"), look)
    before = Look(Target("image", (0, 0, 9, 9)), ("b",), 0.0, about="picture", name="Airbus A380", picture=photo(4), record="x")
    before.settled = True
    passed_by = Look(Target("image", (0, 0, 9, 9)), ("e",), 0.0, about="picture", name="BMW M5", picture=photo(5), record="v")
    helper.research.scholar._dived = [before, passed_by, again]
    helper.research.obey(understand("compare this with the last one"))
    shown(app, helper, "aurelia-proof-beside")
    assert until(app, lambda: any(said.startswith("Boeing 747 on the left, Airbus A380") for said in helper.said)), helper.said


def test_on_a_part_the_whole_photos_are_compared(app, helper):  # noqa: F811
    look = looked_at(helper)
    before = Look(Target("image", (0, 0, 9, 9)), ("b",), 0.0, about="picture", name="Airbus A380", picture=photo(4), rows={}, record="x")
    from types import SimpleNamespace
    part = Look(Target("image", (0, 0, 9, 9)), ("c",), 0.0, about="detail", name="door handle", record="y")
    part.whole, part.detail = look, SimpleNamespace(crop=photo(5)[:60, :60])
    helper.research.scholar._dived, helper.research.scholar.look = [before], part
    helper.research.obey(understand("compare this with the last one"))
    shown(app, helper, "aurelia-proof-beside")
    assert until(app, lambda: any(said.startswith("Boeing 747 on the left, Airbus A380") for said in helper.said)), helper.said


def test_what_was_checked_is_told_with_how_much_it_tells(app, helper):  # noqa: F811
    look = looked_at(helper)
    changed = photo(3)
    changed[260:350, 420:530] = changed[60:150, 100:210].copy()
    look.picture = changed
    helper.research.obey(understand("is this picture real?"))
    frames = shown(app, helper, "aurelia-proof-real").frames
    assert {"checked", "signs"} <= set(frames)
    assert until(app, lambda: any("stands there twice" in said and "not a proof" in said for said in helper.said))


def test_a_copy_is_found_without_sending_anything(app, helper, monkeypatch):  # noqa: F811
    look = looked_at(helper)
    research = helper.research
    research.scholar.online, opened = True, []
    monkeypatch.setattr(research.scholar.lookup, "open_pictures", lambda name, sort="", most=30: [
        {"title": "Some other plane", "picture": photo(30), "page": "https://commons.wikimedia.org/a", "by": "A", "when": "", "licence": ""},
        {"title": "Jumbo at dawn (747).jpg", "picture": cv2.resize(look.picture, (320, 210), interpolation=cv2.INTER_AREA), "page": "https://commons.wikimedia.org/b", "by": "Jo Doe", "when": "2019", "licence": "CC BY 4.0"}])
    monkeypatch.setattr(hud.QDesktopServices, "openUrl", lambda url: opened.append(url.toLocalFile()))
    asked = []
    monkeypatch.setattr(research, "_allow", lambda who, whole: asked.append((who, whole)) or False)
    research.obey(understand("where else does this picture appear?"))
    shown(app, helper, "aurelia-proof-else")
    assert until(app, lambda: any("Jumbo at dawn, by Jo Doe" in said for said in helper.said))
    assert not opened and not asked
    research.obey(understand("search Google with this picture"))
    assert until(app, lambda: any("stays here" in said for said in helper.said)) and not opened and asked[0][0] == "Google Lens"
    research.outbound({"type": "USER_ACTION", "storyline_id": "aurelia-proof-else", "action_id": "bing"})      # the button says that it sends it
    assert until(app, lambda: opened)
    with open(opened[0], encoding="utf-8") as file:
        assert "bing.com" in file.read()


def test_the_sending_page_hands_the_picture_to_one_search_only():
    page = hud.sending_page(b"\xff\xd8abc", "google")
    assert 'action="https://lens.google.com/v3/upload' in page and 'name="encoded_image"' in page and "bing" not in page


def test_what_an_ai_made_is_told_as_a_percentage():
    weights = np.load(evidence.resources.files("aurelia.data").joinpath("made.npz").open("rb"))["weights"]
    way = weights / np.linalg.norm(weights)
    assert evidence.made(way) == 95 and evidence.made(-way) == 3 and "worth" in evidence.weight(95) and "weak" in evidence.weight(3)


def test_sources_are_shown_as_a_table(app, helper):  # noqa: F811
    looked_at(helper)
    assert helper.research.obey(understand("who says so?"))
    shown(app, helper, "aurelia-proof-sources")


def test_a_country_is_tied_to_what_was_read_about_it(helper):  # noqa: F811
    helper.guide.foresight.atlas.add("Demo Mail - Inbox", "Our flight lands in Bergen, Norway.")
    assert helper.research.proof._read_of("Norway") == " Bergen, in Demo Mail, is in Norway too."
    assert helper.research.proof._read_of("Japan") == ""


def test_an_answer_goes_when_another_picture_is_looked_at(app, helper):  # noqa: F811
    look, research = looked_at(helper), helper.research
    research.obey(understand("who says so?"))
    story = shown(app, helper, "aurelia-proof-sources")
    same = Look(Target("image", (0, 0, 9, 9), window="Planes"), ("b",), 0.0, about="picture", state="named", name=look.name, sort="vehicle")
    research._on_told("state", same)
    app.processEvents()
    assert story.state == "open"                # still the same one
    research._on_told("state", Look(Target("image", (0, 0, 9, 9), window="Birds"), ("c",), 0.0, about="picture", state="named", name="puffin", sort="bird"))
    assert until(app, lambda: helper.manager.stories.get("aurelia-proof-sources") is not story or story.state != "open")


def test_an_answer_somebody_took_hold_of_stays(app, helper):  # noqa: F811
    looked_at(helper)
    helper.research.obey(understand("who says so?"))
    story = shown(app, helper, "aurelia-proof-sources")
    next(iter(story.frames.values())).by_hand = True
    helper.research.proof.leave()
    app.processEvents()
    assert story.state == "open"


def test_what_she_has_not_named_is_not_put_right_by_an_older_answer(app, helper):  # noqa: F811
    older, research = looked_at(helper), helper.research
    research.scholar.look = Look(Target("image", (0, 0, 400, 300), window="Cars"), ("d",), time.monotonic(), about="picture", state="nothing", sure="no", picture=photo(5),
                                 sight=Sight((Guess("BMW M5", "car", 0.1), Guess("BMW Z4", "car", 0.08)), None))
    helper.key("wrong")
    assert older.name == "Boeing 747" and any("not said what this is" in said and "BMW M5" in said for said in helper.said), helper.said


def test_a_speck_in_a_picture_stands_for_the_picture(app, helper):  # noqa: F811
    look, research = looked_at(helper), helper.research
    research.scholar.look = Look(Target("shape", (200, 200, 20, 20), window="Planes"), ("e",), time.monotonic(), state="nothing")
    assert research.proof.subject().look is look


def test_orders_about_a_video_get_an_answer_without_one(app, helper):  # noqa: F811
    research = helper.research
    research.scholar.look = research.scholar.standing = None
    for words, answer in (("lock onto the white car", "Nothing is moving"), ("find one for sale", "Rest on the thing you mean first"), ("who says so", "Rest on something first")):
        assert research.obey(understand(words)), words
        assert any(answer in said for said in helper.said), (words, helper.said)


@pytest.mark.parametrize("words,does", [("where was this taken?", "where_taken"), ("is this real?", "is_it_real")])
def test_on_a_part_the_question_is_about_the_whole_photo(app, helper, monkeypatch, words, does):  # noqa: F811
    from types import SimpleNamespace
    look = looked_at(helper)
    part = Look(Target("image", (0, 0, 9, 9)), ("c",), 0.0, about="detail", name="lake", record="y")
    part.whole, part.detail = look, SimpleNamespace(crop=photo(5)[:60, :60])
    helper.research.scholar.look, helper.research.scholar.diver = part, None
    asked = []
    monkeypatch.setattr(helper.research.proof, does, asked.append)
    helper.hear(words, typed=True)
    assert until(app, lambda: asked)
    assert asked[0].picture.shape == look.picture.shape and asked[0].look is look           # the fjord, not the water under the pointer


def test_the_button_in_a_photos_window_is_about_that_photo_wherever_the_pointer_is(app, helper, monkeypatch):  # noqa: F811
    """To press it the pointer has to leave the photo: she then answered that it should rest on a picture first."""
    look = looked_at(helper)
    scholar = helper.research.scholar
    button = Look(Target("button", (900, 900, 90, 20)), ("b",), 0.0, about="words", name="Where was this taken?", record="z", story="aurelia-found-77")
    look.story, scholar._dived, scholar.look, scholar.standing, scholar.diver = "aurelia-found-76", [look], button, button, None
    asked = []
    monkeypatch.setattr(helper.research.proof, "where_taken", asked.append)
    assert helper.research.outbound({"type": "USER_ACTION", "storyline_id": "aurelia-found-76", "action_id": "where_taken"})
    assert until(app, lambda: asked) and asked[0].look is look and asked[0].picture is look.picture


def test_two_articles_come_up_side_by_side_with_what_ties_them_to_the_rest(app, helper):  # noqa: F811
    from aurelia.mind import pages
    from test_mind_articles import ONE, TWO
    scholar = helper.research.scholar
    assert helper.research.obey(understand("compare the articles")) and "I have read no article yet" in helper.said[-1]
    read = [pages.Page(a.address, a.title, a.site, "article", a.at, a.by, "", a.text) for a in (ONE, TWO)]
    scholar._read[read[0].address] = read[0]
    assert helper.research.obey(understand("how do they differ")) and "one article so far" in helper.said[-1]
    scholar._read[read[1].address] = read[1]
    helper.braid.add("Peru notes", "Hostel in Cusco from 15 May. Train to Machu Picchu on 16 May.")
    scholar.look = Look(Target("line", (0, 0, 300, 20), label="The death toll", window="Peru earthquake - Chrome", app="chrome"), ("p",), 0.0, about="page", name=TWO.title, page=read[1])
    assert helper.research.obey(understand("compare this with the last one"))          # on an article, "the last one" is the article before
    frames = shown(app, helper, "aurelia-proof-beside").frames
    assert {"articles", "ties"} <= set(frames)
    assert any("They differ on the death toll: The Courier says 15, The Herald says 12." in said for said in helper.said)
    assert any(said.startswith("And it touches something of yours: Peru notes: both name") for said in helper.said)
    assert helper.research.obey(understand("how does this relate to my trip"))
    shown(app, helper, "aurelia-proof-ties")
    assert helper.said[-1].startswith("It touches: Peru notes: both name Cusco and Machu Picchu")


def test_a_case_is_laid_out_from_what_was_read(app, helper):  # noqa: F811
    from test_mind_case import SOURCES
    assert helper.research.obey(understand("what does not add up")) and helper.said[-1].startswith("I have read nothing yet with a time in it")
    for name, text in SOURCES:
        helper.braid.add(name, text.split("\n")[0], more=text)
    assert helper.research.obey(understand("lay out the case"))
    frames = shown(app, helper, "aurelia-proof-case").frames
    assert {"timeline", "clashes", "during"} <= set(frames)
    assert any("3 things do not fit" in said for said in helper.said) and helper.said[-1] == "That is where I would look next."
    helper.said.clear()                 # asked who did it, she names nobody
    assert helper.research.obey(understand("who did it")) and helper.said[0].startswith("That I cannot tell you, and I will not guess.")
    assert not any(said.startswith("I have ") and "moments" in said for said in helper.said) and helper.said[-1].endswith("That is where I would look next.")
    assert len(helper.said) == 2        # she has just gone through it: it is not all said again
    assert "texts" not in helper.braid.path.read_text(encoding="utf-8") if helper.braid.path and helper.braid.path.is_file() else True      # what was read in full is written nowhere


def test_a_document_under_the_reticle_is_gone_through(app, helper):  # noqa: F811
    from test_mind_document import DOC
    from aurelia.mind.understanding import Attention
    assert helper.research.obey(understand("analyse this document")) and helper.said[-1].startswith("Rest on the document first")
    helper.attention = Attention("Peru notes.txt - Notepad", "notepad", "Altitude", "word", "Altitude", DOC)
    assert helper.research.obey(understand("go through my notes"))
    frames = shown(app, helper, "aurelia-proof-document").frames
    assert {"read", "open"} <= set(frames) and any("3 points are still open" in said for said in helper.said)


def test_figure_this_out_goes_by_the_build_then_the_page_then_a_model(app, helper):  # noqa: F811
    from types import SimpleNamespace
    from aurelia.mind.scholar import Look
    from aurelia.sense.snap import Target
    helper.talk.brain = None
    helper.research.advisers.ready = lambda: ["council"]
    assert helper.research.obey(understand("figure this out")) and helper.said[-1].startswith("Rest on it first")
    target = Target("shape", (0, 0, 400, 400), window="Bombs Away! - Chrome", app="chrome")
    look = Look(target, ("k",), 0.0, state="ready", about="game", name="minesweeper")
    look.rows = {"Safe to open": "row 4, column 3; row 5, column 3"}
    helper.research.scholar.look = look
    assert helper.research.obey(understand("what is the best move")) and helper.said[-1] == "By its build this is Minesweeper. Row 4, column 3; row 5, column 3."
    page = SimpleNamespace(text="Try to join all the islands into one group. Click a square to turn it black.", title="Islands", kind="game")
    helper.research.scholar.look = Look(target, ("k2",), 0.0, state="ready", about="game", name="Islands", page=page)
    helper.research.scholar._sharp = lambda rect: None
    assert helper.research.obey(understand("figure this out"))
    assert helper.said[-1].startswith("The page says: Try to join all the islands into one group.") and "none is connected" in helper.said[-1]
    asked = []
    helper.research.advisers.ready = lambda: ["paid", "council"]
    helper.research.ask = lambda who, question="": asked.append((who, question))
    assert helper.research.obey(understand("figure this out")) and asked[0][0] == "paid" and "The page's own rules: Try to join" in asked[0][1]
