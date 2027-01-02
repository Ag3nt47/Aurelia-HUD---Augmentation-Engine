"""The lock-on boxes: seen, boxed, read, made clear, put down and tied, one box for each piece."""

import time
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("cv2")
import cv2  # noqa: E402
from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402

from aurelia.hud import targeting  # noqa: E402
from aurelia.hud.follow import Follower  # noqa: E402
from aurelia.hud.targeting import Targeting  # noqa: E402
from aurelia.mind import intel  # noqa: E402
from aurelia.mind.nets import Seen  # noqa: E402
from aurelia.mind.targets import CLEAR, DIM, LINKED, READ, SCAN, Board  # noqa: E402
from aurelia.spatial import themes  # noqa: E402
from test_hud_assistant import app, helper, until  # noqa: F401, E402 - fixtures

WORDS = (("36", 90, 190, 1.4), ("BIRLA", 330, 90, 0.9), ("XQ", 470, 300, 0.8))


class Street:
    """A car with a number on it, a board, and something nobody can read at first."""

    def __init__(self):
        back = np.random.default_rng(4).integers(60, 110, (90, 160), np.uint8)
        self.picture = cv2.cvtColor(cv2.resize(back, (640, 360), interpolation=cv2.INTER_CUBIC), cv2.COLOR_GRAY2RGB)
        self.n = 0
        for text, x, y, size in WORDS:
            cv2.putText(self.picture, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, size, (250, 250, 250), 3)

    def grab(self, box):
        self.n += 1
        picture = self.picture.copy()
        picture[340:, :40] = self.n % 2 * 200               # something always moves in a video
        return picture, (box[0], box[1])

    @staticmethod
    def find(picture):
        return [Seen("Car", 0.9, (40, 130, 160, 110))]

    @staticmethod
    def spots(picture, taken, carriers):
        return [(86, 152, 62, 44), (326, 66, 84, 30), (466, 280, 44, 26)]


def reads(strip, wide):
    """Tells them by their shape: the last one is never read."""
    time.sleep(0.01)
    return ("36", 0.99) if strip.shape[1] < 90 and strip.shape[0] > 48 and not wide else ("BIRLA", 0.99) if strip.shape[1] > 90 and not wide else ("X?", 0.5)


def follow(app, made, clear=None, emblems=None):  # noqa: F811
    return Follower(themes.resolve(None), app, find=made.find, study=lambda track, pictures: None, profile="full", screen=lambda: made,
                    targets=lambda parent: Targeting(parent, spots=made.spots, read=reads, clear=clear, profile="full", emblems=emblems))


def test_every_piece_has_a_box_and_each_is_read_or_given_up(app):  # noqa: F811
    made, done, left = Street(), [], []
    follower = follow(app, made, clear=lambda strips, speed: SimpleNamespace(text="", chance=0.0, picture=None))
    follower.targeting.settled.connect(lambda board, picture: done.append((board, picture)))
    follower.targeting.given_up.connect(lambda board, picture: left.append(board))
    follower.start((0, 0, 640, 360))
    try:
        assert until(app, lambda: follower.sheet is not None and len(follower.sheet.boards) == 3, 8)
        assert until(app, lambda: len(done) == 2 and len(left) == 1, 15)
        assert {board.text for board, _ in done} == {"36", "BIRLA"} and all(picture.size for _, picture in done)
        number = next(board for board, _ in done if board.text == "36")
        assert follower.targeting.carrier(follower, number).name == "Car"
        assert until(app, lambda: {state for _, state, *_ in follower.sheet.boards} == {READ, DIM}, 5)
    finally:
        follower.close()


def test_what_is_hazy_is_made_clear_and_then_read(app):  # noqa: F811
    made, asked = Street(), []
    follower = follow(app, made, clear=lambda strips, speed: asked.append(len(strips)) or SimpleNamespace(text="XQ", chance=0.9, picture=strips[0]))
    follower.start((0, 0, 640, 360))
    try:
        assert until(app, lambda: any(text == "XQ" and state == READ for _, state, text, _, _ in (follower.sheet.boards if follower.sheet else [])), 15)
        assert asked and asked[0] >= 2                  # all its pictures together, not one of them
    finally:
        follower.close()


def test_the_box_is_drawn_also_where_there_is_no_room_for_its_words(app):  # noqa: F811
    tokens = themes.resolve(None)
    boards = [(f"t{n}", state, text, QRectF(40, 40 + 12 * n, 90, 10), False) for n, (state, text) in enumerate(((LINKED, "ONE"), (READ, "TWO"), (SCAN, ""), (CLEAR, ""), (DIM, "")))]
    placed = targeting.places(tokens, (400, 300), boards, [])
    tags = [tag for _, _, _, _, tag, _ in placed if tag is not None]
    assert len(placed) == 5 and not any(a.intersects(b) for n, a in enumerate(tags) for b in tags[n + 1:])
    image = QImage(400, 300, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    targeting.draw(painter, tokens, placed, 1.0, True)
    painter.end()
    assert all(image.pixelColor(36, int(rect.top() - 4)).alpha() > 0 for _, _, _, rect, _, _ in placed)


@pytest.fixture
def room(app, helper, monkeypatch):  # noqa: F811
    research, one = helper.research, helper.features["intel"]
    research.follower.area = (0, 0, 640, 360)
    research.follower.tracker._number = 0
    one.on = True
    yield one
    research.follower.area = None


def piece(key, text, plate=False):
    return Board(key, (10.0, 10.0, 60.0, 20.0), (text,), READ, 0.95, (0.0, 0.0), (key,), 0.0, plate=plate)


def test_a_piece_gets_its_window_its_line_and_its_ties(app, helper, room, monkeypatch):  # noqa: F811
    finding = intel.Finding("Advertisement", "Example Tyres", english="Good tyres", line="It makes tyres.", site="https://example.org", rows={"Home": "Example Town"}, ties=["Also on car 3"])
    monkeypatch.setattr(intel, "look", lambda asked, tools: finding if asked.text == "DOBRE PNEUMATIKY" else None)
    room._settled(piece("t1", "DOBRE PNEUMATIKY"), np.full((20, 60, 3), 90, np.uint8))
    room._settled(piece("t2", "ZZ9"), np.full((20, 60, 3), 90, np.uint8))
    assert until(app, lambda: room._busy == 0, 5)
    room._look()
    assert until(app, lambda: room.story_id() in helper.manager.stories, 5)
    lines = {row.name: row.line for row in room.rows(set(), 8)}
    assert "Good tyres" in lines["Example Tyres"] and "Also on car 3" in lines["Example Tyres"] and "ZZ9" in lines
    opened = []
    monkeypatch.setattr(helper.guide, "_open", lambda pages, *more: opened.extend(pages))
    assert room.pressed({"type": "USER_ACTION", "action_id": "site"}) and opened == ["https://example.org"]
    room._settled(piece("t3", "DOBRE PNEUMATIKY"), None)
    assert len(room.entries) == 2 and room.entries["dobrepneumatiky"].seen == 2         # the same again is the same line


def test_a_number_plate_stands_in_no_log(app, helper, room):  # noqa: F811
    room._settled(piece("t1", "AB 123", plate=True), np.full((20, 60, 3), 90, np.uint8))
    assert not room.entries and not room._ask_next


def test_a_flag_gets_its_box_and_the_country_on_it(app):  # noqa: F811
    made, done = Street(), []
    follower = follow(app, made, emblems=lambda picture, taken, carriers: [((84, 150, 66, 48), "flag", "BR", "Flag of Brazil")])
    made.spots = lambda picture, taken, carriers: []
    follower.targeting.settled.connect(lambda board, picture: done.append(board))
    follower.start((0, 0, 640, 360))
    try:
        assert until(app, lambda: bool(done) and follower.sheet is not None and any("Flag of Brazil" in board[2] for board in follower.sheet.boards), 15)
        assert done[0].kind == "flag" and done[0].text == "BR"
    finally:
        follower.close()


def test_what_a_refusal_left_open_is_looked_up_again_after_the_pause(app, helper, room, monkeypatch):  # noqa: F811
    from aurelia.mind.fetch import Quiet
    asked = []

    def web(*what, **more):
        asked.append(1)
        if len(asked) == 1:
            raise Quiet("wikimedia", 53)
        return {}

    def look(piece, tools):
        try:
            tools.web("https://example.org")
        except OSError:
            return intel.Finding("A word", piece.text, sure=False)
        return intel.Finding("Company", "Example Line", site="https://example.org", line="Ships.")
    monkeypatch.setattr(intel, "look", look)
    monkeypatch.setattr(room, "_tools", lambda: intel.Tools(web, None))
    room._settled(piece("t1", "EXAMPLE LINE"), np.full((20, 60, 3), 90, np.uint8))
    assert until(app, lambda: room._busy == 0, 5)
    entry = room.entries["exampleline"]
    assert entry.again and not room._waiting                    # no window for half an answer
    room._ask_again(entry.again + 1)
    assert until(app, lambda: room._busy == 0 and entry.found.site, 5) and len(asked) == 2 and not entry.again


def test_what_is_read_from_near_gets_a_box_where_none_was(app):  # noqa: F811
    made, done = Street(), []
    made.spots = lambda picture, taken, carriers: []
    follower = Follower(themes.resolve(None), app, find=made.find, study=lambda track, pictures: None, profile="full", screen=lambda: made,
                        targets=lambda parent: Targeting(parent, spots=made.spots, read=reads, profile="full", nearer=lambda picture, taken, carriers, found: [((86, 152, 62, 44), "36", 0.98)]))
    follower.targeting.settled.connect(lambda board, picture: done.append(board))
    follower.start((0, 0, 640, 360))
    try:
        assert until(app, lambda: bool(done), 15) and done[0].text == "36"
    finally:
        follower.close()


def test_two_figures_are_not_believed_at_the_first_glance(app):  # noqa: F811
    from aurelia.mind.targets import Targets
    targets, picture = Targets(), np.random.default_rng(1).integers(0, 255, (200, 300), np.uint8)
    key = targets.spotted(picture, [(40, 40, 60, 40)], 1.0)[0]
    targets.tell(key, "38", 0.95)
    assert not targets.boards()[0].settled
    targets.tell(key, "38", 0.9)
    assert targets.boards()[0].settled


def test_no_box_on_a_face_and_one_on_what_a_person_wears():
    from aurelia.hud.targeting import on_a_head
    people = [(1, "person", (100.0, 50.0, 80.0, 240.0)), (2, "red car", (300.0, 50.0, 80.0, 60.0))]
    assert on_a_head((125, 65, 30, 12), people)
    assert not on_a_head((115, 130, 50, 20), people) and not on_a_head((320, 55, 30, 12), people) and not on_a_head((60, 60, 160, 20), people)


def test_her_own_labels_are_no_lettering_of_the_street():
    assert targeting.without_labels("SCAN 39 39") == "39 39" and targeting.without_labels("E SCAN") == "" == targeting.without_labels("LOGGED")
    assert targeting.without_labels("SCANIA R 450") == "SCANIA R 450"


def test_what_has_gone_by_waits_for_the_boxes_but_not_for_ever(helper, monkeypatch):  # noqa: F811
    signs, targets = helper.research.sightings, helper.research.follower.targeting.targets
    monkeypatch.setattr(type(targets), "behind", property(lambda self: True))
    assert signs._boxes_wait()
    signs._waits_since -= 100
    assert not signs._boxes_wait() and signs._boxes_wait()
    monkeypatch.setattr(type(targets), "behind", property(lambda self: False))
    assert not signs._boxes_wait()


def test_her_own_window_headings_go_into_no_log(app, helper, room):  # noqa: F811
    for n, text in enumerate(("[INFO] GREY BICYCLE", "AURELIAVX", "AURELIA")):
        room._settled(piece(f"h{n}", text), None)
    assert not room.entries
    room._settled(piece("h9", "AURELIA HOTEL"), None)
    assert len(room.entries) == 1


def test_who_made_the_video_goes_into_no_log_and_the_same_words_in_the_street_do(app, helper, room, monkeypatch):  # noqa: F811
    monkeypatch.setattr(intel, "look", lambda asked, tools: None)
    targets = helper.research.follower.targeting.targets
    targets._past.append((0.0, np.zeros((540, 960), np.uint8)))
    mark = piece("m1", "©Somebody Kanal")
    mark.box = (700, 505, 250, 24)
    room._settled(mark, None)
    assert not room.entries
    mark.box = (300, 200, 250, 24)
    room._settled(mark, None)
    assert len(room.entries) == 1


def test_scraps_of_a_sign_are_the_sign_and_odd_letters_wait(app, helper, room, monkeypatch):  # noqa: F811
    monkeypatch.setattr(intel, "look", lambda asked, tools: None)
    monkeypatch.setattr(helper.research.ambient, "land", "US")
    shown = np.full((20, 60, 3), 90, np.uint8)
    room._settled(piece("s1", "EUPHORIG CELEBRATON"), shown)
    room._settled(piece("s2", "CELEBR"), shown)
    room._settled(piece("s3", "BROADWAY'S EUPHORIC CELEBRA"), shown)
    assert [one.text for one in room.entries.values()] == ["BROADWAY'S EUPHORIC CELEBRATION"]
    assert next(iter(room.entries.values())).seen == 3
    words = helper.research.follower.targeting.words
    assert words["s3"] == "BROADWAY'S EUPHORIC CELEBRATION"
    odd = piece("s4", "KEI")
    odd.score = 0.8
    room._settled(odd, shown)
    assert len(room.entries) == 1 and "s4" in room._scraps
    monkeypatch.setattr(helper.research.follower.targeting.targets, "boards", lambda: [odd])
    room._stood(helper.research.follower, time.monotonic())
    assert len(room.entries) == 1                          # not yet
    room._stood(helper.research.follower, time.monotonic() + 10)
    assert len(room.entries) == 2 and not room._scraps     # it still stands there, and says the same


def test_another_countrys_flag_has_to_be_found_twice(app, helper, monkeypatch):  # noqa: F811
    from aurelia.mind import flags
    research = helper.research
    monkeypatch.setattr(research.abilities, "has", lambda name: name == "finder")
    monkeypatch.setattr(research.sightings, "land", lambda: "US")
    monkeypatch.setattr(research, "_without_hers", lambda *_: None)
    found = [SimpleNamespace(box=(1, 1, 30, 20), code="BH", said="flag of Bahrain"), SimpleNamespace(box=(90, 1, 30, 20), code="US", said="flag of the United States")]
    monkeypatch.setattr(flags, "look", lambda *_a, **_k: found)
    monkeypatch.setattr(research, "nets", object())
    research.follower.area = (0, 0, 640, 360)
    try:
        shown = np.zeros((90, 160, 3), np.uint8)
        assert [one[2] for one in research._find_emblems(shown, 0.0, [])] == ["US"]
        assert [one[2] for one in research._find_emblems(shown, 1.0, [])] == ["BH", "US"]
    finally:
        research.follower.area = None


def test_a_sign_that_is_gone_is_read_from_its_snapshot_and_a_plate_is_not(app):  # noqa: F811
    from PySide6.QtCore import QObject
    parent, done, says = QObject(), [], {"now": ("VIKING LINE", 0.98)}
    one = Targeting(parent, spots=lambda *_: [], read=lambda strip, wide: says["now"])
    one.settled.connect(lambda board, picture: done.append(board))
    follower, full = SimpleNamespace(_scale=0.5, _run=1), np.full((400, 800, 3), 120, np.uint8)
    one.targets.slipped.append(((50.0, 50.0, 80.0, 15.0), 1.0))
    one._keep_slipped(follower, full, [])
    one._read_slipped(1, follower)
    assert [board.text for board in done] == ["VIKING LINE"] and done[0].settled and Targeting.carrier(SimpleNamespace(tracker=SimpleNamespace(shown=[])), done[0]) is None
    for text, kept in (("AB 123 C", 1), ("WBB", 1), ("PLUMBER", 2)):
        says["now"] = text, 0.99
        one.targets.slipped.append(((50.0, 50.0, 80.0, 15.0), 1.0))
        one._keep_slipped(follower, full, [(1, "white van", (80.0, 80.0, 300.0, 200.0))])
        one._read_slipped(1, follower)
        assert len(done) == kept, text


def test_the_top_of_her_own_window_is_no_sign():
    from aurelia.hud.research import Research
    me = SimpleNamespace(follower=SimpleNamespace(sheet=SimpleNamespace(kept_out=True)))
    read = lambda text: Research._of_the_street(me, text)
    assert read("[INFO] GREY BICYCLE") == read("AURELIAVX") == read("AURELIA ✓ ✕") == ""
    assert read("AURELIA HOTEL") == "AURELIA HOTEL" and read("WIKIPEDIA") == "WIKIPEDIA"


def test_small_print_nobody_knows_anything_of_gets_a_line_and_no_window(app, helper, room, monkeypatch):  # noqa: F811
    monkeypatch.setattr(intel, "look", lambda asked, tools: intel.Finding("Words", asked.text, rows={"Language": "English"}))
    shown = np.full((20, 60, 3), 90, np.uint8)
    room._settled(piece("p1", "of passing"), shown)
    assert until(app, lambda: room._busy == 0, 5)
    assert len(room.entries) == 1 and not room._waiting
    room._settled(piece("p2", "VICTORIA LIDIARD"), shown)
    assert until(app, lambda: room._busy == 0, 5)
    assert len(room._waiting) == 1


def a_ferry(helper, **written):
    from aurelia.mind.sightings import VEHICLE, Sighting
    album = helper.research.sightings.album
    ferry = Sighting(VEHICLE, 901, "white boat", keys={"v7"}, name="ferry", kind_now="boat", written=written)
    with album.lock:
        album.all.append(ferry)
    return ferry


def test_a_name_read_off_a_vehicle_is_looked_up_like_a_sign(app, helper, room, monkeypatch):  # noqa: F811
    asked = []
    line = intel.Finding("Operator", "Example Line", site="https://example.org", line="It runs ferries.")
    monkeypatch.setattr(intel, "look", lambda piece, tools: asked.append((piece.text, piece.on, piece.beside)) or (line if piece.text == "EXAMPLE LINE" else None))
    a_ferry(helper, **{"Written on it": "EXAMPLE LINE, Aurora af, 1636"})
    room._names_on_vehicles(100.0)
    assert not asked                                            # a slip of one picture is gone by the next
    room._names_on_vehicles(104.0)
    assert until(app, lambda: len(asked) == 2 and room._busy == 0, 5)
    assert asked[0] == ("EXAMPLE LINE", "boat", ("Aurora af",))
    assert [entry.title for entry in room.entries.values()] == ["Example Line"] and len(room._waiting) == 1     # what nobody knows stays on the vehicle's card
    room._names_on_vehicles(110.0)
    assert len(asked) == 2


def test_the_end_of_a_ships_name_is_no_line_of_its_own(app, helper, room):  # noqa: F811
    from types import SimpleNamespace
    a_ferry(helper, **{"Written on it": "EXAMPLELINES"})
    ferry = SimpleNamespace(number=7)
    assert room._bit_of_a_name("nes", ferry) and room._bit_of_a_name("EXAM", ferry)
    assert not room._bit_of_a_name("Aurora", ferry) and not room._bit_of_a_name("nes", None) and not room._bit_of_a_name("6", ferry)


def test_some_words_of_a_sign_she_knows_are_that_sign(app, helper, room, monkeypatch):  # noqa: F811
    guard = intel.Finding("Public service", "Example Coast Guard", site="https://guard.example")
    monkeypatch.setattr(intel, "look", lambda asked, tools: guard if asked.text == "COAST GUARD" else None)
    shown = np.full((20, 60, 3), 90, np.uint8)
    room._settled(piece("g1", "COAST GUARD"), shown)
    assert until(app, lambda: room._busy == 0, 5)
    for key, text in (("g2", "GUARD"), ("g3", "GUARD COAST GUARD")):
        room._settled(piece(key, text), shown)
    assert list(room.entries) == ["coastguard"] and room.entries["coastguard"].seen == 3
    room._settled(piece("g4", "G-1636 G-1636"), shown)
    assert [entry.text for entry in room.entries.values()] == ["COAST GUARD", "G-1636"]
