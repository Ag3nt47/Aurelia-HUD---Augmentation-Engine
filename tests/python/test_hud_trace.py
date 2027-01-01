"""The plane trace: from an aircraft in a video to where it is now, step by step, and to the globe when asked."""

import time
from types import SimpleNamespace

import numpy as np
import pytest

from aurelia.mind.commands import Command
from aurelia.mind.lookup import PRIVATE, Found
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures


@pytest.fixture
def trace(app, helper, monkeypatch):  # noqa: F811
    research, one = helper.research, helper.features["trace"]
    monkeypatch.setattr(type(research.follower), "on", property(lambda self: True), raising=False)
    research.sightings.begin("Lukla", False)
    research.scholar.online = True
    one.on = True
    one._timer.stop()
    monkeypatch.setattr(research.scholar.lookup, "aircraft", lambda number: Found(number, "aircraft", number, code="70a0b1", facts={"Owner": "Tara Air", "Now": "9,000 feet, over Lukla"},
                                                                                 spots=[{"lat": 27.7, "lon": 86.7, "label": number}]))
    def no_way(*asked, **more):
        raise OSError("no net in a test")
    monkeypatch.setattr(research.scholar.lookup, "_web", no_way)
    monkeypatch.setattr(research.scholar.lookup.skies, "_web", no_way)
    yield one
    one.on = False
    research.sightings.end()


def plane(trace, tail="9N-AIY", rows=None, spot=(27.6, 86.6)):
    album, picture = trace.hud.research.sightings.album, np.full((300, 600, 3), 90, np.uint8)
    album.vehicle(1, "white airplane", "white", picture, time.monotonic(), 180000.0)
    one = album.of("v1")
    if tail:
        one.tail, one.done = tail, True
        number = album.callsign(tail, f"tail{tail}", picture, time.monotonic(), 1.0)
        number.done, number.rows, number.spot = True, rows or {"Type": "DHC-6 Twin Otter", "Owner": "Tara Air", "Registered in": "Nepal"}, spot
    return one


def states(trace):
    return {step["id"]: step["state"] for step in trace.steps()}


def test_the_steps_are_ticked_off_from_the_scan_to_the_live_position(app, helper, trace):  # noqa: F811
    plane(trace, tail="")
    trace._look()
    assert states(trace) == {"scan": "doing", "tail": "doing", "register": "todo", "live": "todo", "globe": "todo"}
    plane(trace)
    trace._look()
    assert until(app, lambda: trace._spot == (27.7, 86.7))
    trace._look()
    assert states(trace) == {"scan": "done", "tail": "done", "register": "done", "live": "done", "globe": "todo"}
    assert until(app, lambda: {"steps", "spot", "do"} <= set(helper.manager.stories[trace.story_id()].frames))
    assert trace.words() == "9N-AIY is at 9,000 feet, over Lukla."


def test_asked_for_the_globe_opens_and_follows_it(app, helper, trace, monkeypatch):  # noqa: F811
    plane(trace)
    opened, asked = [], []
    earth = SimpleNamespace(_have=lambda wait: True, aircraft=lambda code, at: asked.append(code) or ("2,700 m up", (27.7, 86.7), "http://localhost:4173/#follow"), close=lambda: None)
    monkeypatch.setattr(helper.research.proof, "earth", earth)
    monkeypatch.setattr(helper.guide, "_open", opened.extend)
    trace._look()
    assert not opened                           # not over the video by itself
    helper.hear("show that plane in God's Eye View", typed=True)
    assert until(app, lambda: opened == ["http://localhost:4173/#follow"]) and asked == ["70a0b1"]
    assert states(trace)["globe"] == "done"
    assert trace.pressed({"type": "USER_ACTION", "action_id": "globe", "story_id": trace.story_id()})
    assert until(app, lambda: len(opened) == 2, 20)


def test_a_plane_that_is_not_in_the_air_is_shown_where_it_was_filmed(app, helper, trace, monkeypatch):  # noqa: F811
    from aurelia.mind.places import Place
    lookup = helper.research.scholar.lookup
    monkeypatch.setattr(lookup, "aircraft", lambda number: Found(number, "aircraft", number, code="70a0b1", facts={"Owner": "Tara Air", "Now": "not in the air, or out of reach of the receivers"}))
    shown, opened = [], []
    monkeypatch.setattr(helper.research.proof, "earth", SimpleNamespace(show=lambda place, flying=False: shown.append(place) or opened.append(flying), close=lambda: None))
    monkeypatch.setattr(helper.research.ambient, "where", SimpleNamespace(name="Lukla", country="NP", lat=27.69, lon=86.73, exact=True, wide=False))
    plane(trace, spot=None)
    trace._look()
    assert until(app, lambda: bool(trace._now))
    trace.obey(Command("globe"), True)
    assert until(app, lambda: len(shown) == 1) and isinstance(shown[0], Place) and shown[0].name == "Lukla" and opened == [True]
    assert states(trace)["live"] == "failed" and "not in the air" in helper.said[-1] and "filmed" in helper.said[-1]


def test_an_airlines_name_on_the_plane_does_where_the_register_has_nothing(app, helper, trace, monkeypatch):  # noqa: F811
    from aurelia.mind.skies import Aloft
    monkeypatch.setattr(helper.research.scholar.lookup.skies, "one", lambda number: (Aloft("70a0b1", "", number, "", 27.7, 86.7, 9000.0, 250.0), True))
    one = plane(trace, rows={"Registered in": "Nepal"}, spot=None)
    trace._look()
    assert states(trace)["live"] == "skipped" and "whose it is" in trace.words()
    one.airline = "Tara Air"
    trace._look()
    assert until(app, lambda: trace._spot == (27.7, 86.7)) and states(trace)["live"] == "done" and trace._code == "70a0b1"


def test_a_position_without_words_is_still_an_answer(app, helper, trace):  # noqa: F811
    plane(trace)
    trace._look()
    helper.hear("where is that plane right now", typed=True)
    assert until(app, lambda: any("9N-AIY" in said for said in helper.said))


def test_what_belongs_to_a_person_is_never_followed(app, helper, trace, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(helper.research.scholar.lookup, "aircraft", lambda number: asked.append(number))
    monkeypatch.setattr(helper.guide, "_open", asked.append)
    plane(trace, "N123AB", {"Type": "Cessna 172", "Owner": PRIVATE, "Now": "not followed: it belongs to a person"}, None)
    trace._look()
    assert trace.obey(Command("globe"), True)
    app.processEvents()
    assert not asked and states(trace)["live"] == "skipped" and states(trace)["globe"] == "skipped"
    assert "spot" not in helper.manager.stories[trace.story_id()].frames
    assert "not followed" in helper.said[-1]


def test_a_card_that_was_closed_does_not_come_back_by_itself(app, helper, trace):  # noqa: F811
    one = plane(trace)
    trace._look()
    trace._shown_at -= 5
    helper.manager.stories.pop(trace.story_id(), None)
    trace._look()
    trace._look()
    assert trace.plane is None and id(one) in trace._closed


@pytest.mark.parametrize("said, name", [("show that plane in God's Eye View", "trace.globe"), ("follow it on the globe", "trace.globe"), ("where is that plane right now?", "trace.where"),
                                        ("locate that plane in real time", "trace.globe"), ("scan the plane", "trace.where")])
def test_how_it_is_asked_for(helper, trace, said, name):  # noqa: F811
    plane(trace)
    assert any(pattern.fullmatch(said) and f"{key}.{order}" == name for key, order, pattern in helper.features._patterns)


def heard(number, call, lat, lon, feet=9000):
    from aurelia.mind.skies import Aloft
    return Aloft("04c123", call, number, "D228", lat, lon, feet, 296.0, 90.0, who="adsb.lol")


def filmed_at(monkeypatch, helper):  # noqa: F811
    monkeypatch.setattr(helper.research.ambient, "where", SimpleNamespace(name="Somefield", country="FR", lat=45.7, lon=4.9, exact=True, wide=False))


def captioned(trace, *lines):
    now = time.monotonic()
    for at in (now - 1, now):
        trace.hud.research.sightings.album.sign(lines, {"caption"}, None, at, 0.95, 0.0)


def test_a_caption_gives_the_airline_and_the_map_has_its_way(app, helper, trace, monkeypatch):  # noqa: F811
    skies, lookup = helper.research.scholar.lookup.skies, helper.research.scholar.lookup
    flown = [heard("5Y-XYZ", "SMW12", 45.9, 5.5), heard("5Y-XYZ", "SMW12", 45.8, 6.0, 11000)]
    monkeypatch.setattr(skies, "one", lambda number, hex="": (flown.pop(0) if len(flown) > 1 else flown[0], True))

    def route(found, call):
        found.facts |= {"From": "Lyon (LYS)", "To": "Turin (TRN)"}
        found.spots += [{"lat": 45.7, "lon": 5.0, "label": "LYS"}, {"lat": 45.2, "lon": 7.6, "label": "TRN"}]
    monkeypatch.setattr(lookup, "_route_into", route)
    trace._looked_whose = True
    one = plane(trace, "5Y-XYZ", {"Registered in": "Kenya"}, None)
    captioned(trace, "Dornier 228", "Somewhere Air")
    trace._look()
    assert until(app, lambda: trace._spot == (45.9, 5.5))
    trace._look()
    steps = {step["id"]: step for step in trace.steps()}
    assert steps["register"]["output"] == "Somewhere Air, from the caption in the video · Kenya" and "9,000 feet, 296 km/h" in steps["live"]["output"] and "Flight SMW12, Lyon (LYS) to Turin (TRN)" in steps["live"]["output"]
    assert until(app, lambda: "spot" in helper.manager.stories[trace.story_id()].frames)
    shown = helper.manager.stories[trace.story_id()].frames["spot"].content.data
    assert [pin.label for pin in shown.pins] == ["5Y-XYZ", "LYS", "TRN"] and len(shown.routes) == 2
    painted = helper.research.sightings.painted_on(1)                            # what its box over the video and its window say
    assert painted["Flies for"] == "Somewhere Air" and painted["Flight"] == "SMW12" and painted["Now"].startswith("9,000 feet")
    trace._look()
    assert len(flown) == 1                      # not asked again at once
    trace._heard_at -= 20
    trace._look()
    assert until(app, lambda: trace._spot == (45.8, 6.0)) and helper.research.sightings.painted_on(1)["Now"].startswith("11,000 feet") and one.tail == "5Y-XYZ"
    trace._look()
    assert until(app, lambda: helper.manager.stories[trace.story_id()].frames["spot"].content.data.pins[0].lat == 45.8)


def test_not_in_the_air_the_map_shows_what_flies_there(app, helper, trace, monkeypatch):  # noqa: F811
    from aurelia.mind.skies import Last
    skies = helper.research.scholar.lookup.skies
    filmed_at(monkeypatch, helper)
    from aurelia.mind.lookup import Found
    monkeypatch.setattr(helper.research.scholar.lookup, "aircraft", lambda number: Found(number, "aircraft", number, code="04c123", facts={"Owner": "Somewhere Air", "Now": "not in the air, or out of reach of the receivers"}))
    monkeypatch.setattr(skies, "last", lambda hex: Last(time.time() - 7200, port="Lyon", who="OpenSky"))
    monkeypatch.setattr(skies, "near", lambda lat, lon, km=90: [heard("F-AAAA", "OTH1", 45.71, 4.91), heard("5Y-AAA", "SMW5", 46.2, 5.4)])
    monkeypatch.setattr(skies, "company", lambda call: {"SMW": "Somewhere Air", "OTH": "Other Lines"}[call[:3]])
    skies.answered = True
    plane(trace, "5Y-XYZ", {"Owner": "Somewhere Air"}, None)
    trace._look()
    assert until(app, lambda: trace._around is not None)
    trace._look()
    live = {step["id"]: step for step in trace.steps()}
    assert live["live"]["state"] == "failed" and "Last heard 2 hours ago, at Lyon" in live["live"]["output"] and "2 in the air within 90 km of Somefield, 1 of them Somewhere Air" in live["live"]["output"]
    assert live["globe"]["state"] == "todo" and "flights around Somefield" in live["globe"]["output"]
    assert until(app, lambda: {"spot", "do"} <= set(helper.manager.stories[trace.story_id()].frames))
    pins = helper.manager.stories[trace.story_id()].frames["spot"].content.data.pins
    assert [pin.label.split(" ")[0] for pin in pins] == ["Somefield", "SMW5", "OTH1"] and [pin.severity for pin in pins] == ["info", "warning", "info"]
    assert helper.research.sightings.painted_on(1)["Last heard"] == "2 hours ago, at Lyon"


def test_open_data_is_asked_once_whose_it_is(app, helper, trace, monkeypatch):  # noqa: F811
    skies, asked = helper.research.scholar.lookup.skies, []
    monkeypatch.setattr(skies, "one", lambda number, hex="": asked.append(number) or (heard(number, "5YXYZ", 45.9, 5.5), True))
    plane(trace, "5Y-XYZ", {"Registered in": "Kenya"}, None)
    for _ in range(3):
        trace._look()
        until(app, lambda: False, 0.1)
    assert asked == ["5Y-XYZ"] and states(trace)["live"] == "skipped" and "feet" not in str(trace.steps()) and "spot" not in helper.manager.stories[trace.story_id()].frames
    trace._looked_whose = False
    monkeypatch.setattr(skies, "one", lambda number, hex="": (heard(number, "SMW12", 45.9, 5.5), True))
    monkeypatch.setattr(skies, "company", lambda call: "Somewhere Air")
    trace._look()
    assert until(app, lambda: bool(trace._told_by))
    trace._look()
    assert until(app, lambda: trace._spot == (45.9, 5.5))


def test_the_whole_way_to_the_globe(app, helper, trace, monkeypatch):  # noqa: F811
    """From the number on the tail, by a made-up tracker, through the globe's own tool server over HTTP, to the address that is opened."""
    import test_mind_globe as stand
    import threading
    from http.server import HTTPServer
    from aurelia.mind import globe
    hears = [True]

    class Globe(stand.StandIn):
        def do_POST(self):
            import io
            import json
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            params = body.get("params") or {}
            if body["method"] == "tools/call" and params["name"] == "find_aircraft":        # as src/tools/queries/aviation.js of the real one answers
                Globe.asked.append(body)
                rows = [{"id": params["arguments"]["icao24"], "callsign": "SMW12", "lat": 45.9, "lon": 5.5, "altitude_m": 2743, "on_ground": False, "speed_mps": 82.3, "last_contact": None}] if hears[0] else []
                data = {"summary": "Found 1 aircraft.", "view": {"follow": {"kind": "aircraft", "id": "04c123"}} if rows else None, "rows": rows, "total": len(rows), "unavailable_feeds": []}
                out = json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": {"content": [{"type": "text", "text": "x"}], "structuredContent": data, "isError": False}}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)
                return
            raw = json.dumps(body).encode()
            self.rfile, self.headers = io.BytesIO(raw), {"Content-Length": str(len(raw))}
            super().do_POST()
    Globe.asked = []
    monkeypatch.setattr(stand, "TOOLS", [*stand.TOOLS, {"name": "find_aircraft", "description": "Find.", "inputSchema": {"type": "object"}, "annotations": {"readOnlyHint": True}}])
    server = HTTPServer(("127.0.0.1", 0), Globe)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(globe, "PORTS", [server.server_port])
    opened = []
    monkeypatch.setattr(helper.guide, "_open", opened.extend)
    monkeypatch.setattr(helper.research.proof.earth, "_have", lambda wait: True)
    monkeypatch.setattr(helper.research.scholar.lookup.skies, "one", lambda number, hex="": (heard(number, "SMW12", 45.9, 5.5), True))
    try:
        plane(trace, "5Y-XYZ", {"Registered in": "Kenya"}, None).airline = "Somewhere Air"
        trace._look()
        assert until(app, lambda: trace._spot == (45.9, 5.5))
        helper.hear("show that plane in God's Eye View", typed=True)
        assert until(app, lambda: len(opened) == 1, 20) and opened[0].startswith(f"http://localhost:{server.server_port}/")
        sent = [one["params"] for one in Globe.asked if one["method"] == "tools/call"]
        assert [one["name"] for one in sent] == ["find_aircraft", "show_in_gods_eye_view"] and sent[0]["arguments"] == {"icao24": "04c123"}
        assert sent[1]["arguments"]["follow"] == {"kind": "aircraft", "id": "04c123"} and sent[1]["arguments"]["layers"] == ["flights"] and sent[1]["arguments"]["camera"]["lat"] == 45.9
        hears[0] = False                        # its own receivers do not hear it: a pin where the tracker does
        helper.hear("show that plane in God's Eye View", typed=True)
        assert until(app, lambda: len(opened) == 2, 20)
        last = Globe.asked[-1]["params"]["arguments"]
        assert "follow" not in last and "annotations" not in last and last["camera"]["altitude_m"] == 40000 and last["layers"] == ["flights"]
        from aurelia.mind.places import Place
        helper.research.proof.earth.show(Place("Somefield", lat=45.7, lon=4.9), flying=True)
        last = Globe.asked[-1]["params"]["arguments"]
        assert last["layers"] == ["flights"] and last["camera"]["altitude_m"] == 120000
    finally:
        server.shutdown()
        server.server_close()


def test_a_caption_read_by_whoever_follows_the_lettering(app, helper, trace):  # noqa: F811
    plane(trace, "5Y-XYZ", {"Registered in": "Kenya"}, None)
    trace._looked_whose = True
    now = time.monotonic()
    trace._look()
    assert not trace._whose()
    trace.read(("SomewhereAir",), now)
    assert not trace._whose()                   # the name alone may be an office
    trace.read(("Domier228",), now)
    assert trace._whose().name == "Somewhere Air"
    trace._busy = True


def test_what_was_read_on_the_aircraft_itself_counts(app, helper, trace):  # noqa: F811
    one = plane(trace, "5Y-XYZ", {"Registered in": "Kenya"}, None)
    one.written = {"Written on it": "SomewhereAir"}
    trace._busy = True
    trace._look()
    assert trace._whose().by == "what is painted on it"


def test_a_number_the_lock_on_read_is_the_aircrafts(app, helper, trace):  # noqa: F811
    """"B-2425" stood in its own window for a minute, while the trace beside it was still looking for a tail number."""
    sightings = helper.research.sightings
    one = plane(trace, tail="")
    sightings.numbered(1, "9N-AIY")
    assert one.tail == "9N-AIY" and [s.text for s in sightings.album.known("aircraft number")] == ["9N-AIY"]
    sightings.numbered(1, "9N-AIV")                 # what it has already stays
    sightings.numbered(7, "9N-AFX")                 # and nothing is known of a number 7
    assert one.tail == "9N-AIY"


def test_the_flights_over_the_place_are_opened_and_the_checklist_says_so(app, helper, trace, monkeypatch):  # noqa: F811
    filmed_at(monkeypatch, helper)
    plane(trace, "5Y-XYZ", {"Owner": "Somewhere Air"}, None)
    trace._look()
    shown = []
    monkeypatch.setattr(helper.research.proof, "earth", SimpleNamespace(show=lambda place, flying=False: shown.append(flying) or len(shown) > 1, close=lambda: None, warm=lambda: None))
    trace._where_it_was_seen()
    until(app, lambda: len(shown) == 1)
    until(app, lambda: False, 0.1)
    assert trace._opened == ""                                  # the globe did not come
    trace._where_it_was_seen()
    assert until(app, lambda: trace._opened == "place")
    assert states(trace)["globe"] == "todo"                     # it is in the air after all: the globe can still go to the plane itself
    trace._spot = trace.number.spot = None
    assert states(trace)["globe"] == "done"
