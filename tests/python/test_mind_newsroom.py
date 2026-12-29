"""A story in depth, on made-up outlets and a made-up country's quarrel: finding reports, order of events, and marked outlooks."""

from datetime import date

import pytest

from aurelia.mind import newsroom as n
from aurelia.mind.articles import Article

TODAY = date(2026, 12, 29)
BODY = {
    "one": """Forces of the Northern Alliance advanced towards Bergen on Sunday, the defence ministry said. Residents of Bergen reported shelling overnight and 12 people were injured.
The Alliance captured the port of Stavanger on 22 December after a week of fighting. Commander Ola Berg said his troops would hold the town.
Foreign ministers will meet in Geneva on 5 January to discuss a ceasefire. Analysts expect the Alliance to press on before the talks begin.""",
    "two": """The Northern Alliance advanced towards Bergen on Sunday and took a bridge south of the city, officials in Oslo said. At least 15 people were injured in Bergen on Monday.
Drones struck a depot near Trondheim on 26 December. Talks in Geneva on 5 January will bring the foreign ministers together for the first time.""",
    "three": """An attack near Trondheim on 24 December cut the railway, the operator said. The Northern Alliance denied it. Talks were held in Oslo on 27 December about prisoners.""",
    "four": """A new bakery opened in Lyon on Saturday. Its bread is said to be the best in town, and people queue for it from six in the morning every single day of the week.""",
}


def feed(*items):
    return ("<rss><channel>" + "".join(f"<item><title>{t}</title><link>https://{k}.example/{k}</link><description>{d}</description><pubDate>Tue, 29 Dec 2026 08:00:00 GMT</pubDate></item>" for k, t, d in items) + "</channel></rss>").encode()


PAGES = {
    "https://a.example/rss": feed(("one", "Northern Alliance nears Bergen", "Forces of the Northern Alliance move on Bergen.")),
    "https://b.example/rss": feed(("two", "Bergen under pressure as Northern Alliance takes bridge", "The Northern Alliance is close to Bergen."), ("four", "The best bread in Lyon", "A bakery opens.")),
    "https://c.example/rss": feed(("three", "Railway cut near Trondheim, Northern Alliance denies attack", "The line to Bergen is shut.")),
}


def raw(url, **_):
    if url in PAGES:
        return PAGES[url]
    key = url.split("//")[1].split(".")[0]
    text = "".join(f"<p>{line}</p>" for line in (BODY[key] + "\nThe rest of the report repeats what was known. " + "It adds little to what has been said before, and names nobody else. " * 4).split("\n"))
    return f"""<!doctype html><html><head><title>{key} title</title><meta property="og:type" content="article"><meta property="article:published_time" content="2026-12-29T08:00:00Z"></head><body><article><h1>Report {key} on Bergen</h1>{text}</article></body></html>""".encode()


@pytest.fixture(scope="module")
def brief():
    room = n.Newsroom(raw, {"Alpha": "https://a.example/rss", "Beta": "https://b.example/rss", "Gamma": "https://c.example/rss"})
    mine = Article("Northern Alliance closes in on Bergen", "Delta", "2026-12-28", "", "The Northern Alliance closed in on Bergen on Monday. Bergen is a port of 290,000 people, and the Northern Alliance has fought for it since autumn. " * 3, "https://d.example/x")
    return room.brief(mine, today=TODAY)


def test_the_reports_on_the_story_are_found_and_the_others_left(brief):
    assert {"Alpha", "Beta", "Gamma"} <= set(brief.outlets)
    assert not any("bread" in r.article.whole.lower() for r in brief.reports)
    assert sum(r.whole for r in brief.reports) >= 3


def test_events_are_put_in_order_and_two_outlets_make_one_entry(brief):
    days = [h.day for h in brief.happenings]
    assert days == sorted(days) and date(2026, 12, 22) in days
    taken = next(h for h in brief.happenings if h.day == date(2026, 12, 27) and h.kind == "Movement")
    assert set(taken.outlets) >= {"Alpha", "Beta"}
    assert next(h for h in brief.happenings if "Stavanger" in h.said).kind == "Movement"


def test_the_map_has_the_latest_at_each_place(brief):
    where = {p.name: said for p, said, _ in n.pins(brief)}
    assert {"Bergen", "Trondheim", "Stavanger"} <= set(where) and "22 Dec" in where["Stavanger"]


def test_what_may_come_is_never_told_as_known(brief):
    kinds = {o.kind for o in brief.outlook}
    assert {"announced", "expected", "estimate"} <= kinds
    meeting = next(o for o in brief.outlook if o.kind == "announced")
    assert meeting.day == date(2027, 1, 5) and set(meeting.outlets) >= {"Alpha", "Beta"} and meeting.chance == "likely"
    assert all(o.rests for o in brief.outlook)
    said = n.words(brief)
    assert any(line.startswith("My estimate, and no more than that") for line in said)
    assert not any("will" in line for line in said if line.startswith("The latest"))


def test_a_photo_caption_and_an_opinion_are_no_events():
    report = n.Report("Alpha", Article("Strikes on Bergen", "Alpha", "2026-12-29", "", "People check their cars after a strike in Bergen on Sunday. (Ola Berg/Reuters)\nAnalysts say the war in Bergen has killed thousands since autumn began there."), True)
    found = n.Briefing("Bergen", ["Bergen"], [report])
    assert n.happenings([report], ["Bergen"], TODAY) == [] and [o for o in n.outlook(found, TODAY) if o.kind == "expected"] == []


def test_the_dead_of_two_different_days_are_not_set_against_each_other():
    texts = [("Alpha", "Three people were killed in Bergen on Sunday, the mayor said."), ("Beta", "At least 1,500 people have been killed in Trondheim this year, the ministry said."), ("Gamma", "Eleven people were killed in Bergen on Friday, the mayor said.")]
    found = n.Briefing("Bergen", ["Bergen"], [n.Report(o, Article(f"{o} on Bergen", o, "2026-12-29", "", t), True) for o, t in texts])
    n._figures(found, TODAY)
    assert found.differ == [] and found.agree == []


def test_an_announced_truce_changes_what_she_expects():
    days = ("24 December", "26 December", "28 December")
    reports = [n.Report(o, Article("Bergen under fire", o, "2026-12-29", "", f"Drones struck Bergen again on {d}, the mayor of the city said. Talks were held in Oslo on {d} about Bergen and its port. A truce around Bergen will begin on 31 December, both sides say."), True) for o, d in zip(("Alpha", "Beta", "Gamma"), days)]
    found = n.Briefing("Bergen", ["Bergen"], reports)
    found.happenings = n.happenings(reports, ["Bergen"], TODAY)
    mine = [o.what for o in n.goes_on(found, TODAY)]
    assert any("until the truce announced for 31 December" in what for what in mine) and any(what.startswith("The fighting eases for the truce") for what in mine)


def test_they_differ_on_the_injured(brief):
    what, who = next(d for d in brief.differ if "injured" in d[0])
    assert who["Alpha"].startswith("12") and who["Beta"].startswith("15")


@pytest.mark.parametrize("said,day,ahead", [
    ("It fell on 28 December.", date(2026, 12, 28), False), ("They met on Friday.", date(2026, 12, 25), False), ("They will meet on Friday.", date(2027, 1, 1), True),
    ("It happened overnight.", date(2026, 12, 28), False), ("A vote is due on January 12.", date(2027, 1, 12), True), ("Prices may 12 percent higher be.", None, False), ("In early 2027 it ends.", None, False)])
def test_days_are_read_from_the_day_of_the_report(said, day, ahead):
    assert n.day_of(said, TODAY) == (day, ahead)


def test_nothing_found_is_said_plainly():
    room = n.Newsroom(raw, {"Alpha": "https://a.example/rss"})
    found = room.brief(None, "Elections in Peru", TODAY)
    assert not found.reports and "nothing else" in n.words(found)[0]


def test_an_outlet_that_does_not_answer_is_left_out():
    def refused(url, **_):
        if "a.example" in url:
            raise OSError("no")
        return raw(url)
    room = n.Newsroom(refused, {"Alpha": "https://a.example/rss", "Beta": "https://b.example/rss"})
    assert {r.outlet for r in room.latest()} == {"Beta"}


def test_a_town_is_known_by_another_spelling_within_the_country_of_the_story():
    assert [p.name for p in n.places_in("Three were killed in Zaporizhzhia on Tuesday.", {"UA"})] == ["Zaporizhzhya"]
    assert n.places_in("Three were killed in Zaporizhzhia on Tuesday.", {"US"}) == []


def test_many_reports_of_one_happening_are_no_trend():
    reports = [n.Report(o, Article("Strike on Bergen harbour", o, "2026-12-29", "", f"A strike hit the harbour of Bergen on Monday, {w}. The strike on Bergen on Monday damaged a shipyard, {w}. Bergen was struck on Monday before dawn, {w}."), True)
               for o, w in (("Alpha", "the mayor said"), ("Beta", "officials said"), ("Gamma", "residents told us"))]
    found = n.Briefing("Bergen", ["Bergen"], reports)
    found.happenings = n.happenings(reports, ["Bergen"], TODAY)
    mine = n.goes_on(found, TODAY)
    assert mine and mine[0].chance == "open" and "one happening is no trend" in mine[0].what and not any("More attacks" in o.what for o in mine)


def test_the_latest_is_about_the_story_and_not_beside_it():
    reports = [n.Report("Alpha", Article("Strike on Bergen", "Alpha", "2026-12-29", "", "Rescuers searched the harbour of Bergen after the strike."), True), n.Report("Beta", Article("Mining firm and Bergen", "Beta", "2026-12-29", "", "Shares rose. The firm holds its meeting in Toronto on Tuesday."), True)]
    found = n.Briefing("Bergen", ["Bergen"], reports)
    found.happenings = n.happenings(reports, ["Bergen"], TODAY)
    assert "Toronto" not in next(line for line in n.words(found) if line.startswith("The latest"))
