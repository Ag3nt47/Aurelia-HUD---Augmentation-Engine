"""How often she may ask one place, learnt from its refusals."""

import pytest


def test_a_house_that_refuses_is_asked_less_at_all_its_doors(monkeypatch):
    import urllib.error
    from email.message import Message
    from aurelia.mind import fetch
    now, answers = [1000.0], []
    for kept in ("_shut", "_asked", "_most", "_last"):
        monkeypatch.setattr(fetch, kept, {})
    monkeypatch.setitem(fetch._lost, "hosts", type(fetch._lost["hosts"])())         # another test may have lost the line just before
    monkeypatch.setattr(fetch.time, "monotonic", lambda: now[0])

    def ask(url, most, timeout):
        answers.append(url)
        if len(answers) == 11:
            later = Message()
            later["Retry-After"] = "53"
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", later, None)
        return b"{}"
    monkeypatch.setattr(fetch, "_ask", ask)
    for _ in range(10):
        fetch.get("https://en.wikipedia.org/w/api.php")
    with pytest.raises(fetch.Quiet):
        fetch.get("https://www.wikidata.org/w/api.php")
    with pytest.raises(fetch.Quiet) as wait:                    # another door of the same house: it is not even asked
        fetch.get("https://cs.wikipedia.org/w/api.php")
    assert len(answers) == 11 and 50 < wait.value.seconds <= 53
    now[0] += 61
    for _ in range(9):
        fetch.get("https://en.wikipedia.org/w/api.php")         # as many as it bore
    with pytest.raises(fetch.Quiet):
        fetch.get("https://en.wikipedia.org/w/api.php")


def test_a_place_that_points_at_its_rules_is_left_alone(monkeypatch):
    import urllib.error
    from email.message import Message
    from aurelia.mind import fetch
    now, asked = [1000.0], []
    for kept in ("_shut", "_asked", "_most", "_last", "_barred"):
        monkeypatch.setattr(fetch, kept, {})
    monkeypatch.setitem(fetch._lost, "hosts", type(fetch._lost["hosts"])())
    monkeypatch.setattr(fetch.time, "monotonic", lambda: now[0])

    def ask(url, most, timeout):
        asked.append(url)
        refusal = urllib.error.HTTPError(url, 403, "Forbidden", Message(), None)
        refusal.says = "Please respect our robot policy" if "wiki" in url else "members only"
        raise refusal
    monkeypatch.setattr(fetch, "_ask", ask)
    with pytest.raises(urllib.error.HTTPError):
        fetch.get("https://paper.example/story")                # one page that is closed says nothing of the others
    assert not fetch.barred(now[0])
    for host in ("www.wikidata.org", "en.wikipedia.org", "en.wiktionary.org"):
        with pytest.raises(fetch.Quiet):
            fetch.get(f"https://{host}/w/api.php")
    assert len(asked) == 2 and fetch.barred(now[0])
    now[0] += fetch.BARRED_S + 1
    assert not fetch.barred(now[0])


def test_only_the_encyclopedia_and_its_sister_sites_are_told_where_her_makers_are_found():
    from aurelia.mind import fetch
    for url in ("https://en.wikipedia.org/w/api.php", "https://www.wikidata.org/w/api.php", "https://upload.wikimedia.org/a.jpg"):
        assert "https://github.com/" in fetch.agent(url)["User-Agent"]
    for url in ("https://nominatim.openstreetmap.org/search", "https://wikipedia.org.example.com/", "https://notwikipedia.org/"):
        assert fetch.agent(url) == fetch.AGENT and "github" not in fetch.AGENT["User-Agent"]
