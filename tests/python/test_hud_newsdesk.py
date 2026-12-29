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
