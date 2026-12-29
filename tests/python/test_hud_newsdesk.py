"""The news on the HUD, on made-up outlets: headlines, opening one, a story in depth, and "research this" on something else."""

import pytest

from aurelia.hud.newsdesk import SEARCH
from aurelia.mind import pages
from aurelia.mind.commands import understand
from aurelia.mind.newsroom import Newsroom
from aurelia.mind.scholar import Look
from aurelia.sense.snap import Target

from test_hud_assistant import app, helper, until  # noqa: F401 - the fixtures
from test_mind_newsroom import raw
from test_proof import shown


@pytest.fixture
def desk(helper, monkeypatch):  # noqa: F811
    desk = helper.research.proof.desk
    desk.room = Newsroom(raw, {"Alpha": "https://a.example/rss", "Beta": "https://b.example/rss", "Gamma": "https://c.example/rss"})
    desk.opened = []
    monkeypatch.setattr(helper.guide, "_open", desk.opened.extend)
    helper.research.scholar.online = True
    return desk


def article():
    text = "The Northern Alliance closed in on Bergen on Monday. Bergen is a port of 290,000 people, and the Northern Alliance has fought for it since autumn. " * 3
    return pages.Page("https://d.example/x", "Northern Alliance closes in on Bergen", "Delta", "article", "2026-12-28", "", "", text)


def on_article(helper):  # noqa: F811
    page = article()
    helper.research.scholar._read[page.address] = page
    helper.research.scholar.look = Look(Target("line", (0, 0, 300, 20), label="closed in", window="Northern Alliance closes in on Bergen - Chrome", app="chrome"), ("p",), 0.0, about="page", name=page.title, page=page)


def test_the_headlines_come_up_and_one_is_opened_by_its_number(app, helper, desk):  # noqa: F811
    assert helper.research.obey(understand("open the news"))
    frames = shown(app, helper, "news-headlines").frames
    assert "headlines" in frames and desk.opened[0].startswith("https://news.google.com/")
    until(app, lambda: any(said.startswith("The news now.") for said in helper.said))
    assert helper.research.obey(understand("open the second story")) and desk.opened[-1] == desk.shown[1].article.address
    assert helper.research.obey(understand("open the eighth story")) and "Which one?" in helper.said[-1]


def test_news_on_a_topic_leaves_the_rest_out(app, helper, desk):  # noqa: F811
    assert helper.research.obey(understand("show me the news about Bergen"))
    shown(app, helper, "news-headlines")
    assert desk.opened == [] and not any("bread" in r.article.title for r in desk.shown)
    assert helper.research.obey(understand("open the news about Bergen"))
    until(app, lambda: desk.opened)
    assert desk.opened == [SEARCH.format("Bergen")]


def test_a_story_in_depth_with_its_order_its_places_and_marked_outlooks(app, helper, desk):  # noqa: F811
    on_article(helper)
    helper.braid.add("Norway trip", "Hotel in Bergen from 4 January. Ferry to Stavanger on 6 January.")
    assert helper.research.obey(understand("research this story further"))
    story = shown(app, helper, "news-depth")
    assert {"when", "where", "next", "who", "ties"} <= set(story.frames)
    until(app, lambda: any("My estimate, and no more than that" in said for said in helper.said))
    assert any("Norway trip" in tie for tie in desk.last.ties)
    kinds = {o.kind for o in desk.last.outlook}
    assert {"announced", "estimate"} <= kinds


def test_research_this_on_a_car_is_about_the_car(app, helper, desk, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(helper.research, "_look_up", asked.append)
    helper.research.proof.desk._at_hand = lambda near=False: None
    helper.research.scholar.look = Look(Target("region", (0, 0, 300, 200), label=""), ("p",), 0.0, about="picture", name="Audi A4 or Audi A5")
    assert helper.research.obey(understand("research this")) and asked == ["Audi A4"]


def test_with_nothing_at_hand_she_asks_which_story(helper, desk):  # noqa: F811
    helper.research.proof.desk._at_hand = lambda near=False: None
    helper.talk.brain = None
    assert helper.research.obey(understand("what happens next")) and "which story you mean" in helper.said[-1]


def test_a_story_does_not_wait_for_a_helper_that_is_slow_to_start(app, helper, desk, monkeypatch):  # noqa: F811
    import time
    on_article(helper)
    monkeypatch.setattr(helper.operator, "windows", lambda: time.sleep(6) or [])
    began = time.monotonic()
    assert helper.research.obey(understand("research this story further"))
    shown(app, helper, "news-depth")
    assert time.monotonic() - began < 5


def test_a_story_is_tied_to_the_windows_that_are_open(app, helper, desk, monkeypatch):  # noqa: F811
    on_article(helper)
    monkeypatch.setattr(helper.operator, "windows", lambda: [{"title": "Bergen harbour plan - Paint", "private": False}, {"title": "Bergen secrets", "private": True}])
    assert helper.research.obey(understand("research this story further"))
    shown(app, helper, "news-depth")
    assert any("Bergen harbour plan" in tie for tie in desk.last.ties) and not any("secrets" in tie for tie in desk.last.ties)


def test_a_story_is_written_up_into_the_document_in_front(app, helper, desk, monkeypatch):  # noqa: F811
    from types import SimpleNamespace
    typed = []
    hand = SimpleNamespace(see=lambda *a, **k: SimpleNamespace(ok=True, view=SimpleNamespace(id="v1")), type_text=lambda view, text, intent="": typed.append(text) or SimpleNamespace(ok=True))
    monkeypatch.setattr(helper, "by_hand", lambda what, said, do=None: bool(do(hand)))
    assert helper.research.obey(understand("write that up")) and "no story" in helper.said[-1] and not typed
    on_article(helper)
    assert helper.research.obey(understand("research this story further"))
    shown(app, helper, "news-depth")
    until(app, lambda: desk.last is not None)
    for said in ("write that up", "write it up in this document", "write a report on this", "put your findings into the document"):
        assert understand(said).name == "write_up", said
    assert helper.research.obey(understand("write that up")) and typed
    text = typed[0]
    assert "What happened" in text and "My estimate" in text and "Alpha" in text and "What may come" in text
    assert understand("write a report on the bakery") is None or understand("write a report on the bakery").name != "write_up"


def test_a_topic_is_gathered_by_its_names_and_a_lone_story_is_widened_to_it(app, helper, desk):  # noqa: F811
    from aurelia.mind.newsroom import names_of
    assert names_of("the war in Ukraine") == ["Ukraine"] and names_of("the war in ukraine") == ["Ukraine"] and names_of("Gaza and Israel") == ["Gaza", "Israel"]
    assert helper.research.obey(understand("what is the news on the fighting in Bergen?"))
    shown(app, helper, "news-headlines")
    assert len(desk.shown) == 3 and desk.topic == "the fighting in Bergen"       # all three newsrooms, and not only one that has those very words
    lone = desk.shown[0]
    import dataclasses
    lone.article = dataclasses.replace(lone.article, title="A baker remembers the old harbour", text="A baker remembers. " * 30)
    desk.room._whole = lambda report: report.article
    assert helper.research.obey(understand("research the first story further"))
    until(app, lambda: any("as a whole" in said for said in helper.said))
    said = " ".join(helper.said)
    assert f"Only {lone.outlet} has that story so far. On the fighting in Bergen, as a whole:" in said and "outlets on this" in said


def test_how_a_story_affects_something_of_the_persons_own_is_told_by_place(app, helper, desk):  # noqa: F811
    on_article(helper)
    helper.braid.add("Norway trip", "Hotel in Bergen from 4 January. Flight to Lisbon on 6 January.")
    helper.braid.add("Shopping", "Milk, bread and a lamp.")
    assert helper.research.obey(understand("research this story further"))
    shown(app, helper, "news-depth")
    until(app, lambda: desk.last is not None)
    before = len(helper.said)
    assert helper.research.obey(understand("How does this affect the trip?"))
    said = " ".join(helper.said[before:])
    assert "Norway trip names Bergen" in said and "Nothing in them about Lisbon" in said, said
    before = len(helper.said)
    desk.last.happenings, desk.last.outlook = [], []
    assert helper.research.obey(understand("How does this affect the trip?")) and "I see no effect on the trip" in " ".join(helper.said[before:])
    desk.last = None                            # no story gone into: the question is about what the reticle is on, as before
    assert not desk.affects("How does this affect the trip?")
