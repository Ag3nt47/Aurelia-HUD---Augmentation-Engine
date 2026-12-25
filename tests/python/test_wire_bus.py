import asyncio
import json
import os
import stat
import sys

import pytest
from websockets.asyncio.client import connect

from aurelia.spatial import paths
from aurelia.spatial.wire_bus import BusRefused, SceneBus, open_peer
from conftest import FIXTURES

load = lambda name: json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def run(scenario):
    """Runs one scenario against a bus on a free port, with its own Aurelia folder."""
    async def main():
        bus = await SceneBus(port=0).start()
        try:
            await asyncio.wait_for(scenario(bus), 10)
        finally:
            await bus.stop()
    asyncio.run(main())


@pytest.fixture(autouse=True)
def own_home(tmp_path, monkeypatch):
    monkeypatch.setenv("AURELIA_HOME", str(tmp_path))
    return tmp_path


async def expect_silence(peer, seconds=0.15):
    with pytest.raises(asyncio.TimeoutError):
        await peer.receive(seconds)


def test_only_this_computer():
    with pytest.raises(ValueError):
        SceneBus(host="0.0.0.0")


def test_bus_file_is_private_and_removed(own_home):
    async def scenario(bus):
        found = paths.read_bus_file()
        assert found["url"] == bus.url and found["token"] == bus.token and found["pid"] == os.getpid()
        if sys.platform != "win32":
            assert stat.S_IMODE((own_home / paths.BUS_FILE).stat().st_mode) == 0o600
    run(scenario)
    assert paths.read_bus_file() is None


def test_a_newer_bus_file_is_left_alone(own_home):
    paths.write_bus_file("ws://127.0.0.1:1", "a" * 43)
    paths.remove_bus_file("b" * 43)
    assert paths.read_bus_file()["token"] == "a" * 43


def test_greeting_is_required_and_checked():
    async def scenario(bus):
        with pytest.raises(BusRefused) as refused:
            await open_peer("provider", "consilium", url=bus.url, token="x" * 43)
        assert refused.value.code == "bad_token"
        with pytest.raises(BusRefused) as refused:
            await open_peer("admin", "consilium", url=bus.url, token=bus.token)
        assert refused.value.code == "bad_hello"
        # A scene sent before any greeting is not read as one.
        async with connect(bus.url) as socket:
            await socket.send(json.dumps(load("scene-spawn.json")))
            assert json.loads(await socket.recv())["code"] == "bad_hello"
        peer = await open_peer("provider", "consilium")  # found through the bus file
        assert peer.hud_online is False
        await peer.close()
    run(scenario)


def test_a_web_page_is_turned_away():
    async def scenario(bus):
        from websockets.exceptions import InvalidStatus
        with pytest.raises(InvalidStatus):
            await connect(bus.url, origin="https://example.com")
        async with connect(bus.url, origin="tauri://localhost") as socket:
            await socket.send(json.dumps({"type": "HELLO", "protocol": "aurelia.scene/1", "role": "provider", "client_id": "consilium", "token": bus.token}))
            assert json.loads(await socket.recv())["type"] == "WELCOME"
    run(scenario)


def test_storyline_round_trip():
    async def scenario(bus):
        provider = await open_peer("provider", "consilium", url=bus.url, token=bus.token)
        hud = await open_peer("hud", "aurelia-hud", url=bus.url, token=bus.token)
        assert (await provider.receive(1)) == {"type": "PRESENCE", "hud_online": True}

        await provider.send(load("scene-spawn.json"))
        shown = await hud.receive(1)
        assert shown["type"] == "SCENE_SPAWN" and shown["provider"] == "consilium" and len(shown["windows"]) == 4

        await hud.send(load("sync-focus.json"))
        assert (await provider.receive(1))["focus_key"] == "09:10"
        await provider.send({**load("sync-focus.json"), "focus_key": "09:15"})
        assert (await hud.receive(1))["focus_key"] == "09:15"

        await hud.send(load("user-action.json"))
        assert (await provider.receive(1)) == load("user-action.json")
        await hud.send(load("window-closed.json"))
        assert (await provider.receive(1))["window_id"] == "win_commit"

        await provider.send(load("scene-resolve.json"))
        assert (await hud.receive(1))["summary_badge"].startswith("Spike traced")
        # Resolved: the storyline is gone, so a late focus has nowhere to go.
        await hud.send(load("sync-focus.json"))
        assert (await hud.receive(1))["code"] == "unknown_storyline"
        await hud.close()
        assert (await provider.receive(1)) == {"type": "PRESENCE", "hud_online": False}
        await provider.close()
    run(scenario)


def test_each_side_sends_only_its_own_messages():
    async def scenario(bus):
        provider = await open_peer("provider", "consilium", url=bus.url, token=bus.token)
        hud = await open_peer("hud", "aurelia-hud", url=bus.url, token=bus.token)
        await provider.receive(1)
        await provider.send(load("scene-spawn.json"))
        await hud.receive(1)
        await provider.send(load("user-action.json"))
        assert (await provider.receive(1))["code"] == "not_allowed"
        await hud.send(load("scene-spawn-minimal.json"))
        assert (await hud.receive(1))["code"] == "not_allowed"
        await provider.send({"type": "HELLO"})
        assert (await provider.receive(1))["code"] == "not_allowed"
        await provider._socket.send("not json")
        assert (await provider.receive(1))["code"] == "invalid_message"
        await expect_silence(hud)
        await provider.close(); await hud.close()
    run(scenario)


def test_a_storyline_belongs_to_the_app_that_opened_it():
    async def scenario(bus):
        consilium = await open_peer("provider", "consilium", url=bus.url, token=bus.token)
        other = await open_peer("provider", "another-app", url=bus.url, token=bus.token)
        hud = await open_peer("hud", "aurelia-hud", url=bus.url, token=bus.token)
        await consilium.receive(1); await other.receive(1)
        await consilium.send(load("scene-spawn.json"))
        await hud.receive(1)
        for message in (load("scene-spawn.json"), load("scene-resolve.json"), load("sync-focus.json")):
            await other.send(message)
            assert (await other.receive(1))["code"] == "not_owner"
        await expect_silence(hud)
        # What the person does goes to the owner and to nobody else.
        await hud.send(load("user-action.json"))
        assert (await consilium.receive(1))["type"] == "USER_ACTION"
        await expect_silence(other)
        for peer in (consilium, other, hud):
            await peer.close()
    run(scenario)


def test_invalid_scene_is_refused_with_its_reason_and_shown_to_nobody():
    async def scenario(bus):
        provider = await open_peer("provider", "consilium", url=bus.url, token=bus.token)
        hud = await open_peer("hud", "aurelia-hud", url=bus.url, token=bus.token)
        await provider.receive(1)
        for name in ("styled-payload", "duplicate-window", "trace-length", "remote-image", "action-with-command"):
            await provider.send(load(f"invalid/{name}.json"))
            refused = await provider.receive(1)
            assert refused["code"] == "invalid_message" and refused["message"], name
        await expect_silence(hud)
        await provider.close(); await hud.close()
    run(scenario)


def test_a_second_spawn_continues_the_storyline():
    async def scenario(bus):
        provider = await open_peer("provider", "consilium", url=bus.url, token=bus.token)
        hud = await open_peer("hud", "aurelia-hud", url=bus.url, token=bus.token)
        await provider.receive(1)
        await provider.send(load("scene-spawn-triage.json"))
        first = await hud.receive(1)
        assert first["phase"] == "TRIAGE" and "windows" not in first or first["windows"] == []
        await provider.send(load("scene-spawn.json"))
        chained = await hud.receive(1)
        assert chained["phase"] == "CHAIN" and len(chained["windows"]) == 4 and chained["hypothesis"].startswith("Latency is up")
        # A later window may be linked to one that was opened earlier.
        await provider.send({"type": "SCENE_SPAWN", "storyline_id": "story_9042", "phase": "COMPARE", "windows": [
            {"id": "win_pool", "component": "split_diff", "title": "Pool before and after", "payload": {
                "left_label": "v2.4.0", "right_label": "v2.4.1", "rows": [{"key": "pool", "label": "Pool size", "left": 64, "right": 8}]}}],
            "links": [{"from_window": "win_pool", "from_key": "pool", "to_window": "win_commit", "to_key": "pool", "relation": "SAME_ENTITY"}]})
        compared = await hud.receive(1)
        assert [w["id"] for w in compared["windows"]][-1] == "win_pool" and len(compared["links"]) == 3
        await provider.close(); await hud.close()
    run(scenario)


def test_a_hud_that_starts_late_is_shown_open_storylines():
    async def scenario(bus):
        provider = await open_peer("provider", "consilium", url=bus.url, token=bus.token)
        await provider.send(load("scene-spawn.json"))
        await provider.send(load("scene-spawn-map.json"))
        await provider.send({"type": "SCENE_RESOLVE", "storyline_id": "outage-7"})
        hud = await open_peer("hud", "aurelia-hud", url=bus.url, token=bus.token)
        replayed = await hud.receive(1)
        assert replayed["storyline_id"] == "story_9042"
        await expect_silence(hud)
        await provider.close(); await hud.close()
    run(scenario)


def test_expired_storylines_are_not_replayed():
    async def main():
        now = [1000.0]
        bus = await SceneBus(port=0, clock=lambda: now[0]).start()
        try:
            provider = await open_peer("provider", "consilium", url=bus.url, token=bus.token)
            await provider.send(load("scene-spawn-triage.json"))   # 60 seconds
            await provider.send(load("scene-spawn-map.json"))      # never expires
            await asyncio.sleep(0.1)
            now[0] += 61
            hud = await open_peer("hud", "aurelia-hud", url=bus.url, token=bus.token)
            assert (await hud.receive(1))["storyline_id"] == "outage-7"
            await expect_silence(hud)
            await provider.close(); await hud.close()
        finally:
            await bus.stop()
    asyncio.run(main())


def clocked(scenario):
    """One scenario against a bus whose clock the test moves."""
    async def main():
        now = [1000.0]
        bus = await SceneBus(port=0, clock=lambda: now[0]).start()
        try:
            await asyncio.wait_for(scenario(bus, now), 10)
        finally:
            await bus.stop()
    asyncio.run(main())


def test_a_connected_hud_decides_when_a_storyline_folds():
    # The HUD will not fold a storyline under the pointer or in the middle of a briefing, and its
    # own timer runs a moment behind the bus's. The bus used to forget the storyline first: the
    # HUD's "folded away" was then refused, and an answer given in a window still on screen was
    # dropped without a word to anyone.
    async def scenario(bus, now):
        provider = await open_peer("provider", "consilium", url=bus.url, token=bus.token)
        hud = await open_peer("hud", "aurelia-hud", url=bus.url, token=bus.token)
        assert (await provider.receive(1)) == {"type": "PRESENCE", "hud_online": True}
        spawn = load("scene-spawn.json")
        await provider.send(spawn)
        story = (await hud.receive(1))["storyline_id"]
        now[0] += spawn["ttl_seconds"] + 1
        # Still on screen, so still answerable.
        await hud.send(load("user-action.json"))
        assert (await provider.receive(1)) == load("user-action.json")
        # And the HUD's own news that it folded reaches the app that opened it.
        await hud.send({"type": "SCENE_RESOLVE", "storyline_id": story, "resolved_by": "ttl"})
        told = await provider.receive(1)
        assert told["type"] == "SCENE_RESOLVE" and told["resolved_by"] == "ttl" and told["storyline_id"] == story
        await provider.close(); await hud.close()
    clocked(scenario)


def test_a_storyline_the_bus_gives_up_on_is_told_to_both_sides():
    # The backstop for a HUD that never folds one: after the hold both sides hear it is over, so
    # no app waits on a window and no window waits on an app.
    async def scenario(bus, now):
        from aurelia.spatial.wire_bus import HUD_HOLD_SECONDS
        provider = await open_peer("provider", "consilium", url=bus.url, token=bus.token)
        hud = await open_peer("hud", "aurelia-hud", url=bus.url, token=bus.token)
        assert (await provider.receive(1)) == {"type": "PRESENCE", "hud_online": True}
        await provider.send(load("scene-spawn-triage.json"))   # 60 seconds
        triage = (await hud.receive(1))["storyline_id"]
        await provider.send(load("scene-spawn-map.json"))      # never expires
        assert (await hud.receive(1))["storyline_id"] == "outage-7"
        now[0] += 61 + HUD_HOLD_SECONDS
        await provider.send({"type": "SCENE_RESOLVE", "storyline_id": "outage-7"})
        for side in (provider, hud):
            gone = await side.receive(1)
            assert (gone["type"], gone["storyline_id"], gone["resolved_by"]) == ("SCENE_RESOLVE", triage, "ttl"), gone
        assert (await hud.receive(1))["storyline_id"] == "outage-7"
        await provider.close(); await hud.close()
    clocked(scenario)


def test_with_no_hud_a_storyline_ends_on_time_and_its_app_is_told():
    async def scenario(bus, now):
        provider = await open_peer("provider", "consilium", url=bus.url, token=bus.token)
        await provider.send(load("scene-spawn-triage.json"))   # 60 seconds
        await provider.send(load("scene-spawn-map.json"))      # never expires
        await asyncio.sleep(0.1)
        now[0] += 61
        await provider.send({"type": "SCENE_RESOLVE", "storyline_id": "outage-7"})
        gone = await provider.receive(1)
        assert (gone["type"], gone["storyline_id"], gone["resolved_by"]) == ("SCENE_RESOLVE", "story_9042", "ttl"), gone
        await provider.close()
    clocked(scenario)


def test_a_flood_is_slowed():
    async def scenario(bus):
        provider = await open_peer("provider", "consilium", url=bus.url, token=bus.token)
        await provider.send(load("scene-spawn-minimal.json"))
        for _ in range(200):
            await provider.send({"type": "SYNC_FOCUS", "storyline_id": "ab-1", "source_window": "ab", "focus_key": "cost"})
        codes = set()
        try:
            while True:
                codes.add((await provider.receive(0.3)).get("code"))
        except asyncio.TimeoutError:
            pass
        assert "rate_limited" in codes
        await provider.close()
    run(scenario)
