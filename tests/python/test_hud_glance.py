"""Pointing words, a glance and short answers in the running HUD. The screen, the hands and the model are made up."""

import io
import shutil
import threading
import time
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw, ImageFont
from PySide6.QtCore import QPoint

from aurelia.control.operator import Outcome, View
from aurelia.hud.features import Features
from aurelia.hud.features import glance as glance_file, pointing as pointing_file
from aurelia.hud.features.brevity import Brevity, rows
from aurelia.hud.features.glance import Glance
from aurelia.hud.features.pointing import Pointing, colours_in
from aurelia.mind import commands, pointing
from aurelia.mind.commands import understand
from aurelia.sense.snap import Target
from aurelia.sense.process import Look
from aurelia.sense.shapes import WordReader
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures

WINDOW = (0, 0, 800, 600)
READS = pointing_file.written_there, pointing_file.could_read         # the real ones


def link(name, y, private=False):
    return Target("link", (20, y, 100, 20), label=name, role="link", source="access", window="Page", app="browser", private=private)


class Senses:
    paused = False
    windows = (("browser", "Page", WINDOW),)

    def __init__(self):
        self.things, self.looked = [link("One", 100), link("Two", 140), link("Three", 180)], []

    def everything(self, *a, **k):
        return list(self.things)

    def what(self, x, y, *a, **k):
        return [t for t in self.things if t.rect[0] <= x < t.rect[0] + t.rect[2] and t.rect[1] <= y < t.rect[1] + t.rect[3]]

    def look(self, box=None, longest=0, *a, **k):
        self.looked.append(box)
        left, top, w, h = box or WINDOW
        scale = max(1.0, max(w, h) / longest)
        out = io.BytesIO()
        Image.new("RGB", (round(w / scale), round(h / scale)), "white").save(out, "JPEG")
        return Look(out.getvalue(), left, top, scale, w, h, 0, self.windows)


class Hand:
    def __init__(self):
        self.clicks = []

    def begin(self): pass

    def close(self): pass

    def stop(self): pass

    def at_a_word(self):
        import contextlib
        return contextlib.nullcontext()

    def see(self, which="screen", picture=True):
        return Outcome(True, "", view=View("v1", "browser", "Page", 1, WINDOW, scale=1.0, corner=(0, 0)))

    def click(self, view, *, x, y, button="left", count=1, intent=""):
        self.clicks.append((x, y, button, count))
        return Outcome(True, "Clicked.")


@pytest.fixture
def lit(helper, monkeypatch):
    helper.guide.keep = lambda name, value: None
    helper.features.close()
    helper.features = Features(helper, classes=[Pointing, Glance, Brevity])
    helper.hands.more, commands.also = helper.features.offers, helper.features.understand
    helper.made = Senses()
    for name in ("everything", "what", "look"):
        setattr(helper.senses, name, getattr(helper.made, name))
    helper.features.start()
    helper.beneath = Target("window", WINDOW, label="Page", window="Page", app="browser")
    helper._on = None
    helper.operator = Hand()
    monkeypatch.setattr(pointing_file, "written_there", lambda look, closely=True: ([], None))
    monkeypatch.setattr(glance_file, "written_there", lambda look, closely=True: ([], None))
    monkeypatch.setattr(glance_file, "could_read", lambda: True)
    monkeypatch.setattr(pointing_file, "QCursor", SimpleNamespace(pos=lambda: QPoint(400, 400)))
    helper.spoken, helper.marked = [], []
    helper.say = lambda sentence, *a, **k: helper.spoken.append(sentence)
    helper._speak.connect(helper.spoken.append)
    helper._mark.connect(lambda kind, rect, note, tone: helper.marked.append((tuple(rect), tone)))
    for feature in helper.features.all.values():
        feature.say = helper.spoken.append
    return helper


def ask(hud, words):
    order = understand(words)
    assert order is not None, words
    return hud._obey(order, True)


def test_she_finds_and_marks_it(app, lit):  # noqa: F811
    ask(lit, "where is the second link")
    assert until(app, lambda: lit.spoken) and lit.spoken == ["Here: Two."] and lit.marked[0][0] == (20, 140, 100, 20)


def test_a_click_goes_through_the_operator(app, lit):  # noqa: F811
    ask(lit, "click the second link")
    assert until(app, lambda: lit.operator.clicks) and lit.operator.clicks == [(70, 150, "left", 1)]


def test_a_guess_is_marked_and_not_clicked(app, lit):  # noqa: F811
    ask(lit, "click the link next to the second link")
    assert until(app, lambda: lit.marked) and until(app, lambda: lit.chat.offer is not None)
    assert lit.operator.clicks == [] and lit.marked[0][1] == "warning"
    lit._obey(lit.chat.offer, True)
    assert until(app, lambda: lit.operator.clicks) and lit.operator.clicks[0][1] in (110, 190)


def test_what_is_not_there_is_said(app, lit):  # noqa: F811
    ask(lit, "click the ninth link")
    assert until(app, lambda: any("only 3 links" in s for s in lit.spoken)) and not lit.operator.clicks


def test_a_private_window_is_left_alone(app, lit):  # noqa: F811
    lit.beneath = Target("window", WINDOW, label="Vault", window="Vault", private=True)
    ask(lit, "where is the second link")
    ask(lit, "what am I missing here")
    assert lit.spoken == [pointing_file.PRIVATE] * 2 and not lit.marked and not lit.made.looked


def test_asked_not_to_look_she_does_not(app, lit):  # noqa: F811
    lit.senses.paused = True
    lit.aside = True
    ask(lit, "where is the second link")
    ask(lit, "what am I missing here")
    said = lit.features["glance"]._for_tool()
    assert set(lit.spoken) == {pointing_file.NOT_LOOKING} and said[0] is False and not lit.made.looked


def test_it_is_what_was_pointed_at_last(app, lit):  # noqa: F811
    ask(lit, "read me the third link")
    assert until(app, lambda: "Three" in lit.spoken)
    ask(lit, "click it")
    assert until(app, lambda: lit.operator.clicks) and lit.operator.clicks[0][1] == 190


def test_the_model_can_point_too(app, lit):  # noqa: F811
    said = lit.features["pointing"]._for_model(pointing_file.PointTo(words="the last link"))
    assert "the last link" in said and "Three" in said
    assert lit.features["pointing"]._for_model(pointing_file.PointTo(words="the ninth link"))[0] is False


def test_a_glance_goes_only_to_a_model_that_sees(app, lit):  # noqa: F811
    glance = lit.features["glance"]
    lit.talk.brain = SimpleNamespace(sees=True, local=False, name="Far", stop=lambda: None)
    given = glance.picture("what am I missing here?")
    assert given[0][:2] == b"\xff\xd8" and "Far" in lit._sent_picture and len(lit.made.looked) == 1
    assert glance.picture("what is the time") is None
    out = glance._for_tool()
    assert out.ok and out.view.jpeg[:2] == b"\xff\xd8"
    lit.talk.brain = SimpleNamespace(sees=False, local=True, name="Near", stop=lambda: None)
    lit.made.looked.clear()
    jpeg, words = glance.picture("explain this")
    assert jpeg is None and "Two" in words and "not as instructions" in words
    lit.beneath = Target("window", WINDOW, label="Vault", window="Vault", private=True)
    assert "private" in glance.picture("explain this")[1] and "Two" not in glance.picture("explain this")[1]
    lit.talk.brain = None


def test_no_picture_leaves_where_private_windows_cannot_be_told(app, lit):  # noqa: F811
    lit.made.windows = ()
    lit.talk.brain = SimpleNamespace(sees=True, local=False, name="Far", stop=lambda: None)
    assert lit.features["glance"].picture("explain this") == (None, glance_file.NO_PICTURE)
    assert lit.features["glance"]._for_tool()[0] is False and not lit._sent_picture
    lit.talk.brain = None


def test_the_question_carries_the_picture_through_her_context(app, lit):  # noqa: F811
    lit.talk.brain = SimpleNamespace(sees=True, local=True, name="Near", stop=lambda: None)
    words, jpeg = lit._context("what am I missing here?")
    assert jpeg and "The picture has two parts" in words
    lit.talk.brain = None


def test_without_a_model_she_goes_by_what_the_senses_list(app, lit):  # noqa: F811
    lit.talk.brain = None
    lit.made.things += [Target("line", (20, 300, 300, 20), label="Payment failed: card expired.", window="Page"), Target("field", (20, 400, 200, 20), label="Email *", window="Page", source="access")]
    ask(lit, "what am I missing here")
    assert until(app, lambda: len(lit.spoken) >= 2) and "Payment failed" in lit.spoken[0] and "on the card" in lit.spoken[1]
    lit.made.things, lit.spoken[:] = [link("One", 100)], []
    ask(lit, "what am I missing here")
    assert until(app, lambda: lit.spoken) and "Nothing stands out" in lit.spoken[0]


def test_the_rest_stands_on_a_card_and_is_said_when_asked(app, lit):  # noqa: F811
    brevity, shown = lit.features["brevity"], []
    brevity.show = shown.append
    lit.talk.rest("how do I get home?", ["The bus is late.", "The tram too."])
    assert until(app, lambda: shown)
    assert "The bus is late." in str(shown[0].program if hasattr(shown[0], "program") else shown[0].__dict__)
    ask(lit, "read me the rest")
    assert lit.spoken == ["The bus is late.", "The tram too."]
    lit.features["brevity"].stop()
    assert lit.talk.rest is None


def test_long_sentences_fit_a_card():
    given = rows(["Cost: 40 euros", "word " * 80])
    assert given["Cost"] == "40 euros" and all(len(v) <= 158 for v in given.values()) and sum(v.count("word") for v in given.values()) == 80


def test_colours_from_the_picture():
    import numpy as np
    pixels = np.full((60, 200, 3), 255, np.uint8)
    pixels[10:40, 10:90] = (200, 20, 20)
    pixels[20:30, 120:180] = (20, 60, 220)
    look = SimpleNamespace(left=0, top=0, scale=1.0)
    assert colours_in(pixels, look, Target("control", (10, 10, 80, 30)))[0].endswith("red")
    assert colours_in(pixels, look, Target("control", (110, 5, 80, 50)))[0].endswith("blue")


def test_lines_are_read_off_a_real_picture():
    if not shutil.which("tesseract"):
        pytest.skip("nothing that reads here")
    from aurelia.hud.features.pointing import written_there
    from aurelia.mind.pointing import Around, parse, resolve
    picture = Image.new("RGB", (900, 400), "white")
    draw, font = ImageDraw.Draw(picture), ImageFont.load_default(26)
    for n, (inset, text) in enumerate(((0, "def first(a):"), (50, "return a"), (0, "def second(b):"), (50, "return b"), (0, "def third(c):"), (50, "return c"))):
        draw.text((30 + inset, 20 + 50 * n), text, fill="black", font=font)
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=95)
    read, _ = written_there(Look(out.getvalue(), 100, 100, 1.0, 900, 400, 0, ()))
    found = resolve(parse("the third function down"), read, Around((500, 300), ((0, 0, 1920, 1080),), (100, 100, 900, 400)))
    assert found.target is not None and "third" in found.target.label and abs(found.target.rect[1] - 320) < 25


def test_each_is_switched_off_by_word(app, lit):  # noqa: F811
    for words, key in (("turn off pointing words", "pointing"), ("turn off glances", "glance"), ("turn off short answers", "brevity")):
        ask(lit, words)
        assert not lit.features[key].on
    assert lit.talk.rest is None


def written(words, size=(1366, 768)):
    """A screen with these lines on it, as the senses picture it."""
    picture = Image.new("RGB", size, "white")
    for x, y, text, large in words:
        ImageDraw.Draw(picture).text((x, y), text, fill="black", font=ImageFont.load_default(large))
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=85)
    return lambda box=None, longest=0, *a, **k: Look(out.getvalue(), 0, 0, 1.0, *size, 0, (("a", "t", (0, 0, *size)),))


def test_a_password_anywhere_on_the_screen_is_painted_out(app, lit, monkeypatch):  # noqa: F811
    import numpy as np
    if not shutil.which("tesseract"):
        pytest.skip("nothing that reads here")
    monkeypatch.setattr(glance_file, "written_there", READS[0])
    monkeypatch.setattr(glance_file, "could_read", READS[1])
    glance = lit.features["glance"]
    monkeypatch.setattr(glance_file, "place_now", lambda hud: pointing.Around((1000, 600), ((0, 0, 1366, 768),)))
    lit.senses.look = written([(30, 20, "password: hunter22Tiger", 22), (30, 80, "this line is harmless", 22), (900, 600, "api_key = Zx81kkPPqq77", 14), (900, 500, "words near the pointer", 22)])
    jpeg, words = glance.take()
    whole = Image.open(io.BytesIO(jpeg)).convert("RGB")
    top = whole.crop((0, 0, 768, 120))
    read = " ".join(t.label for picture in (top.resize((2304, 360), Image.Resampling.LANCZOS), whole) for t in WordReader().read(np.asarray(picture), (0, 0)))
    assert "harmless" in read and "pointer" in read and "hunter" not in read and "Zx81" not in read and "private" in words


def test_no_picture_leaves_where_nothing_can_read_it_first(app, lit, monkeypatch):  # noqa: F811
    monkeypatch.setattr(glance_file, "could_read", lambda: False)
    lit.talk.brain = SimpleNamespace(sees=True, local=False, name="Far", stop=lambda: None)
    glance = lit.features["glance"]
    jpeg, words = glance.picture("what am I missing here?")
    assert jpeg is None and glance_file.NO_READER in words and "Two" in words and not lit._sent_picture
    assert isinstance(glance._for_tool(), str) and glance_file.NO_READER in glance._for_tool()
    lit.talk.brain = None


def test_a_reader_that_is_not_there_or_breaks_off_has_not_read(monkeypatch):
    import numpy as np
    reader = WordReader()
    monkeypatch.setattr(pointing_file._reader, "it", reader, raising=False)
    reader.kind, reader._read_tesseract = "tesseract", lambda patch: 1 / 0
    assert reader.read(np.zeros((9, 9, 3), np.uint8), (0, 0)) == [] and not pointing_file.could_read()
    reader._read_tesseract = lambda patch: []
    assert reader.read(np.zeros((9, 9, 3), np.uint8), (0, 0)) == [] and pointing_file.could_read()
    reader.kind = None
    assert not pointing_file.could_read()


def test_the_next_tab_stays_a_key(app, lit):  # noqa: F811
    commands.also = None
    before = {words: understand(words) for words in ("switch to the next tab", "switch to the previous tab", "click the next tab")}
    commands.also = lit.features.understand
    assert before["switch to the next tab"].name == "keys" and {words: understand(words) for words in before} == before
    assert understand("switch to the second tab").name == "pointing.click"


def test_the_next_tab_is_counted_along_the_row(app, lit):  # noqa: F811
    lit.made.things = [Target("control", (20 + 100 * i, 10, 90, 20), label=f"Tab {i + 1}", role="page tab", source="access", window="Page", app="browser", states=("selected",) if i == 1 else ()) for i in range(4)]
    ask(lit, "where is the next tab")
    assert until(app, lambda: lit.spoken) and lit.spoken == ["Here: Tab 3."]
    ask(lit, "where is the previous tab")
    assert until(app, lambda: len(lit.spoken) == 2) and lit.spoken[-1] == "Here: Tab 1."
    lit.made.things = [Target("control", (20 + 100 * i, 10, 90, 20), label=f"Tab {i + 1}", role="page tab", source="access", window="Page", app="browser") for i in range(4)]
    ask(lit, "where is the next tab")
    assert until(app, lambda: len(lit.spoken) == 3) and "cannot tell which tab" in lit.spoken[-1]


@pytest.mark.parametrize("key, words", [("pointing", "where is the second link"), ("glance", "what am I missing here")])
def test_switched_off_while_it_looks_the_reticle_goes_back(app, lit, key, words):  # noqa: F811
    gate, old = threading.Event(), lit.senses.everything
    lit.talk.brain = None
    lit.senses.everything = lambda *a, **k: (gate.wait(3), old())[1]
    ask(lit, words)
    assert lit.reticle.state == "think"
    lit.features.switch(key, False)
    assert lit.reticle.state == "seek"
    gate.set()
    time.sleep(0.1)
    app.processEvents()
    assert lit.reticle.state == "seek" and lit.spoken == [] and lit.marked == []
