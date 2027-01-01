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
