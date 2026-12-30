"""One window by one call: forgiving about how it is written, strict about what is shown, the same from inside and outside."""

import asyncio

import pytest

from aurelia.spatial.schema import SceneError, SceneSpawn, accept
from aurelia.spatial.widget_call import PLAIN, TYPES, CallError, _covered, from_outside, is_call, message, read, size_of
from aurelia.spatial.wire_bus import SceneBus, open_peer


def spawned(**call):
    return accept(message(read({"action": "spawn_widget", **call}), "s")).message


def test_the_call_as_it_is_meant():
    scene = spawned(type="metric_card", title="Build", data={"value": 42, "unit": "s"}, position="top_right", ttl_seconds=30)
    window = scene.windows[0]
    assert (scene.ttl_seconds, scene.title, window.component, window.slot) == (30, "Build", "stats", "secondary_right")
    assert window.payload["items"] == [{"label": "Build", "value": 42, "unit": "s"}]


@pytest.mark.parametrize("call, component, slot", [
    ({"type": "metric_card", "data": 7}, "stats", "primary_left"), ({"type": "MetricCard", "data": {"cpu": "12", "ram": 40}}, "stats", "primary_left"),
    ({"type": "code-diff", "data": {"before": "a = 1", "after": "a = 2"}}, "diff", "secondary_right"), ({"type": "bar_chart", "data": {"Mon": 3, "Tue": 5}}, "chart", "secondary_right"),
    ({"type": "chart", "data": [1, 2, "3"]}, "chart", "secondary_right"), ({"type": "chart", "data": {"series": [{"label": "a", "data": [[0, 1], [1, 2]]}]}}, "chart", "secondary_right"),
    ({"type": "chart", "data": {"labels": ["a", "b"], "datasets": [{"label": "n", "data": [1, None]}]}}, "chart", "secondary_right"), ({"type": "alert", "data": "The disk is full."}, "table", "primary_left"),
    ({"type": "table", "data": {"rows": [{"a": 1, "b": 2}, {"a": 3}]}}, "table", "secondary_right"), ({"type": "list", "data": ["x", "y"]}, "table", "primary_left"), ({"type": "todo", "data": {"wash": "done", "dry": None}}, "steps", "primary_left"),
    ({"type": "facts", "data": {"Owner": "Priya", "Due": "Friday"}}, "entity_card", "secondary_right"), ({"type": "timeline", "data": [{"time": "09:10", "label": "Deploy"}]}, "timeline", "secondary_right"),
    ({"type": "map", "data": {"points": [{"label": "A", "lat": 1, "lng": 2}, {"label": "B", "lat": "3", "lon": 4}], "route": True}}, "map_pin", "secondary_right"), ({"type": "tree", "data": {"nodes": [{"id": "a", "label": "A"}]}}, "tree", "secondary_right")])
def test_every_type_and_many_ways_to_write_it(call, component, slot):
    window = spawned(title="T", **call).windows[0]
    assert (window.component, window.slot) == (component, slot)


def test_how_long_it_stays_however_it_is_said():
    for said, seconds in ((None, None), (0, None), ("never", None), ("45s", 45), ("2 minutes", 120), (1, 5), (10 ** 9, 86_400), ("30", 30)):
        assert spawned(type="text", title="T", data="x", ttl_seconds=said).ttl_seconds == seconds
    assert spawned(type="text", title="T", data="x").ttl_seconds == 30


@pytest.mark.parametrize("call, says", [
    ({"action": "explode", "title": "T"}, "no action"), ({"type": "hologram", "title": "T"}, "no type"), ({"type": "metric_card", "title": "T"}, "value"), ({"type": "metric_card", "data": 1}, "title"),
    ({"type": "code_diff", "title": "T", "data": {}}, "before and after"), ({"type": "code_diff", "title": "T", "data": {"before": "a", "after": "a"}}, "the same"), ({"type": "chart", "title": "T", "data": {"series": []}}, "series"), ({"type": "chart", "title": "T", "data": ["x"]}, "no figures"),
    ({"type": "map", "title": "T", "data": [{"label": "A"}]}, "lat"), ({"type": "text", "title": "T", "data": "x", "ttl_seconds": "soon"}, "seconds"), ({"title": "T", "data": 1}, "Which type")])
def test_what_makes_no_sense_is_said(call, says):
    with pytest.raises(CallError, match=says):
        spawned(**{"action": "spawn_widget", **call}) if "action" not in call else message(read(call), "s")


def test_the_contract_still_has_the_last_word():
    with pytest.raises(SceneError):
        spawned(type="map", title="T", data=[{"lat": 100, "lon": 0}])
    with pytest.raises(SceneError):
        spawned(type="form", title="T", data={"fields": [{"id": "password", "label": "Password"}]})
    with pytest.raises(SceneError):
        spawned(type="image_canvas", title="T", data={"alt": "x", "image": "https://example.com/x.png"})


def test_secrets_are_blacked_out_and_no_markup_is_read():
    window = spawned(type="alert", title="Login", data={"message": "password: hunter2 was used\x07 <b>now</b>"}).windows[0]
    assert "hunter2" not in str(window.payload) and "[redacted]" in str(window.payload) and "<b>now</b>" in str(window.payload)
    assert "hunter2" not in str(spawned(type="code_diff", title="D", data={"before": "password = hunter2", "after": "x"}).windows[0].payload)


def test_a_unified_diff_becomes_its_changes():
    patch = "diff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n@@ -1,3 +1,3 @@ def f():\n a\n-b\n+c\n@@ -9,1 +9,2 @@\n d\n+e\n"
    changes = spawned(type="code_diff", title="D", data={"diff": patch}).windows[0].payload["changes"]
    assert [(one["before"], one["after"]) for one in changes] == [("b", "c"), ("", "e")] and changes[0]["heading"] == "x.py def f():"


def test_a_long_text_is_whole_and_a_long_table_is_cut():
    words = " ".join(f"word{n}" for n in range(200))
    rows = spawned(type="text", title="T", data=words).windows[0].payload["rows"]
    assert " ".join(row[0] for row in rows) == words
    assert len(spawned(type="table", title="T", data={"rows": [[n] for n in range(900)]}).windows[0].payload["rows"]) == 300


def test_an_update_keeps_what_it_does_not_name():
    up = spawned(type="metric_card", title="Host", data={"items": [{"label": "CPU", "value": 10, "unit": "%"}, {"label": "Up", "value": 3, "unit": "d"}]}, ttl_seconds=90)
    said = message(read({"action": "update", "title": "Host", "data": {"cpu": 55}}), "s", up)
    items = accept(said, onto=up).message.windows[0].payload["items"]
    assert [(one["label"], one["value"], one["unit"]) for one in items] == [("CPU", 55, "%"), ("Up", 3, "d")] and items[0]["percent"] == 55 and said["ttl_seconds"] == 90
    with pytest.raises(CallError, match="is a metric_card"):
        message(read({"action": "update", "type": "chart", "title": "Host", "data": [1, 2]}), "s", up)
    with pytest.raises(CallError, match="no widget"):
        message(read({"action": "update", "title": "Other", "data": 1}), "s", None)


def test_pin_and_size():
    up = spawned(type="text", title="T", data="x")
    pinned = accept(message(read({"action": "pin", "title": "T"}), "s", up), onto=up).message
    assert pinned.ttl_seconds is None and pinned.windows == up.windows
    assert accept(message(read({"action": "pin", "title": "T", "data": {"pinned": False}}), "s", up), onto=up).message.ttl_seconds == 30
    assert [size_of(read({"action": "resize", "title": "T", "data": data})) for data in ({"size": "large"}, {"scale": 9}, "small", {"height": 300})] == [1.5, 2.5, 0.7, 1.5]
    with pytest.raises(CallError):
        size_of(read({"action": "resize", "title": "T", "data": {"size": "odd"}}))


def test_an_app_outside_cannot_pass_for_her_or_for_another():
    call = {"action": "spawn_widget", "type": "metric_card", "title": "CPU", "data": {"value": 1}}
    names = {from_outside(call, client)["storyline_id"] for client in ("aurelia-script", "other-app")}
    assert len(names) == 2 and not any(name.startswith("aurelia-") for name in names)
    long = from_outside({**call, "title": "T" * 120}, "a" * 64)
    assert isinstance(accept(long).message, SceneSpawn)
    with pytest.raises(CallError, match="measures itself"):
        from_outside({**call, "data": {"source": "cpu"}}, "app")
    assert not is_call({"type": "SCENE_SPAWN", "storyline_id": "x"}) and not is_call([1]) and is_call(call)


def test_over_the_bus_it_is_a_scene_like_any_other(tmp_path, monkeypatch):
    monkeypatch.setenv("AURELIA_HOME", str(tmp_path))

    async def scenario():
        bus = await SceneBus(port=0, announce=False).start()
        hud, app, other = [await open_peer(role, name, url=bus.url, token=bus.token) for role, name in (("hud", "aurelia-hud"), ("provider", "build-bot"), ("provider", "other"))]
        try:
            async def next_of(peer):
                while (frame := await peer.receive(2))["type"] == "PRESENCE":
                    pass
                return frame

            await app.send({"action": "spawn_widget", "type": "metric_card", "title": "Build", "data": {"value": 1, "unit": "s"}})
            first = await next_of(hud)
            assert first["type"] == "SCENE_SPAWN" and first["provider"] == "build-bot" and first["storyline_id"] == "widget.build-bot.build"
            await app.send({"action": "update", "title": "Build", "data": {"value": 2}})
            assert (await next_of(hud))["windows"][0]["payload"]["items"][0] == {"label": "Build", "value": 2, "unit": "s"}
            await app.send({"action": "pin", "title": "Build"})
            pinned = await next_of(hud)
            assert pinned["ttl_seconds"] is None and pinned["windows"]
            await other.send({"action": "dismiss", "title": "Build"})
            assert "no widget" in (await next_of(other))["message"]
            for wrong in ({"action": "resize", "title": "Build", "data": {"size": "large"}}, {"action": "spawn_widget", "type": "hologram", "title": "x"}, {"action": "spawn_widget", "type": "map", "title": "x", "data": [{"lat": 900, "lon": 1}]}):
                await app.send(wrong)
                refused = await next_of(app)
                assert (refused["type"], refused["code"]) == ("ERROR", "invalid_message")
            await hud.send({"action": "spawn_widget", "type": "text", "title": "x", "data": "y"})
            assert (await next_of(hud))["code"] == "not_allowed"            # only an app that shows things may send one
            await app.send({"action": "dismiss", "title": "Build"})
            assert (await next_of(hud))["type"] == "SCENE_RESOLVE"
        finally:
            for peer in (hud, app, other):
                await peer.close()
            await bus.stop()
    asyncio.run(scenario())


ODD = [None, True, 0, 5, -1.5, 10 ** 400, -10 ** 400, 10 ** 5000, float("inf"), float("nan"), "", "x", "9" * 6000, "1e999", [], [5], [None], [[]], [[1, 2, 3], 4], [{}], {}, {"value": 10 ** 400}, {"value": 1, "percent": 10 ** 400}, {"value": 1, "note": 10 ** 400}, {"value": {"a": [1]}},
       *({name: odd} for name in ("rows", "columns", "items", "steps", "events", "points", "pins", "series", "values", "fields", "changes", "before", "diff", "nodes", "severity", "source", "size", "message", "labels") for odd in (True, 5, 10 ** 400, "x", [5], [[5]], [{"a": 1}], {"a": 1})),
       {"rows": [1], "columns": 5}, {"values": [1, 2], "categories": 7}, {"series": [{"name": 1, "values": [10 ** 400, 2]}]}]


@pytest.mark.parametrize("kind", [*dict.fromkeys(TYPES.values()), *PLAIN])
def test_whatever_the_data_is_the_answer_is_a_window_or_a_sentence(kind):
    up = spawned(type="metric_card", title="T", data=1)
    deep = []
    for _ in range(5000):
        deep = [deep]
    for data in [*ODD, deep]:
        for call in ({"action": "spawn_widget", "type": kind, "title": "T", "data": data}, {"action": "update", "title": "T", "data": data}, {"action": "resize", "title": "T", "data": data}, {"type": kind, "title": data, "data": 1, "ttl_seconds": data, "id": data}):
            for do in (lambda: accept(message(read(call), "s", up if call.get("action") == "update" else None)), lambda: size_of(read(call)), lambda: from_outside(call, "app")):
                try:
                    do()
                except (CallError, SceneError) as error:
                    assert str(error)


def test_one_figure_is_a_table_too_and_a_number_too_large_is_said():
    assert spawned(type="table", title="T", data=5).windows[0].payload["rows"] == [[5]] and spawned(type="table", title="T", data=True).windows[0].payload["rows"] == [["yes"]]
    assert spawned(type="metric_card", title="T", data={"value": 10 ** 400}).windows[0].payload["items"][0]["value"] == "too large"


@pytest.mark.parametrize("kind, data", [
    ("tree", {"nodes": [{"id": "a", "label": "password: hunter2 sk-abcdefghijklmnop1234"}]}), ("kanban", {"columns": [{"id": "c", "title": "Do", "cards": [{"id": "k", "title": "password: hunter2"}]}]}),
    ("form", {"fields": [{"id": "a", "label": "Note", "value": "password: hunter2"}]}), ("split_diff", {"left_label": "a", "right_label": "b", "rows": [{"key": "k", "label": "API key", "left": "hunter2", "right": "hunter2"}]}),
    ("facts", {"password": "hunter2"}), ("facts", {"wifiPassword": "hunter2", "Owner": "Priya"}), ("facts", {"fields": [{"label": "API key", "value": "hunter2"}]}), ("facts", {"db_password": ["hunter2"]}),
    ("metric_card", {"password": "hunter2"}), ("metric_card", {"items": [{"label": "Access token", "value": "hunter2"}]}), ("text", {"message": "Here.", "wifi_password": "hunter2"}),
    ("table", {"rows": [["password", "hunter2"]]}), ("table", [["password", "hunter2"]]), ("table", {"password": "hunter2"}), ("table", {"columns": ["Name", "Password"], "rows": [["wifi", "hunter2"]]}), ("table", {"rows": [{"name": "wifi", "password": "hunter2"}]})])
def test_a_secret_is_blacked_out_by_its_name_and_in_every_type(kind, data):
    shown = str(spawned(type=kind, title="T", data=data).windows[0].payload)
    assert "hunter2" not in shown and "[redacted]" in shown


def test_a_secret_named_by_the_title_and_one_that_is_none():
    assert "hunter2" not in str(spawned(type="metric_card", title="Wifi password", data="hunter2").windows[0].payload)
    assert spawned(type="metric_card", title="T", data={"Cost per token": 3, "Tokens": 512}).windows[0].payload["items"] == [{"label": "Cost per token", "value": 3}, {"label": "Tokens", "value": 512}]
    assert spawned(type="steps", title="T", data={"Change password": "done"}).windows[0].payload["steps"][0]["state"] == "done"
    picture = "data:image/png;base64,iVBORw0KGgo/sk" + "a" * 40
    assert _covered({"image": picture}, texts=True) == {"image": picture}


def test_a_change_without_a_heading_gets_one():
    assert [one["heading"] for one in spawned(type="code_diff", title="D", data={"file": "a.py", "before": "a=1", "after": "a=2"}).windows[0].payload["changes"]] == ["Change 1"]


def test_wrong_data_over_the_bus_is_refused_and_the_program_stays_connected(tmp_path, monkeypatch):
    monkeypatch.setenv("AURELIA_HOME", str(tmp_path))

    async def scenario():
        bus = await SceneBus(port=0, announce=False).start()
        app = await open_peer("provider", "build-bot", url=bus.url, token=bus.token)
        try:
            for data in ({"columns": 5, "rows": [1]}, {"rows": [[1] * 20]}):
                await app.send({"action": "spawn_widget", "type": "table", "title": "x", "data": data})
                refused = await app.receive(2)
                assert (refused["type"], refused["code"]) == ("ERROR", "invalid_message")
            await app.send({"action": "spawn_widget", "type": "table", "title": "x", "data": 5})
            await app.send({"action": "spawn_widget", "type": "metric_card", "title": "y", "data": {"value": 10 ** 400}})
            await app.send({"action": "dismiss", "title": "nothing"})
            assert "no widget" in (await app.receive(2))["message"]
        finally:
            await app.close()
            await bus.stop()
    asyncio.run(scenario())
