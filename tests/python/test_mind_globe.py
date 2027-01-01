"""God's Eye View: fetched from its own source and checked, started on this computer, asked over its tool server, and
handed to Consilium. A stand-in answers as the real program does; the real one is installed and asked by the probe that
runs on a fresh machine (tests/windows/film/placeprobe.py --globe)."""

import io
import json
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from aurelia.mind import globe
from aurelia.mind.abilities import BY_KEY, Abilities, megabytes

TOOLS = [
    {"name": "get_terrain_height", "description": "Ground elevation.", "inputSchema": {"type": "object", "properties": {"points": {"type": "array"}}}, "annotations": {"readOnlyHint": True, "title": "Terrain height"}},
    {"name": "get_map_features", "description": "Named features.", "inputSchema": {"type": "object", "properties": {"location": {}, "kind": {}}}, "annotations": {"readOnlyHint": True}},
    {"name": "show_in_gods_eye_view", "description": "A view.", "inputSchema": {"type": "object", "properties": {"camera": {}}}, "annotations": {"readOnlyHint": True}},
    {"name": "panel_request", "description": "Only for its own panel.", "inputSchema": {"type": "object"}, "annotations": {"readOnlyHint": True}},
    {"name": "write_something", "description": "Would change something.", "inputSchema": {"type": "object"}, "annotations": {"readOnlyHint": False}},
]


class StandIn(BaseHTTPRequestHandler):
    asked: list = []
    fetched: list = []
    PAGES = {"/": '<html><script type="module" src="/src/main.jsx"></script><script src="//elsewhere.example/x.js"></script></html>',
             "/src/main.jsx": 'import React from "/node_modules/.vite/deps/react.js?v=1"; import App from "/src/App.jsx"; import("/src/late.js")',
             "/src/App.jsx": 'import React from "/node_modules/.vite/deps/react.js?v=1"; export default 1', "/node_modules/.vite/deps/react.js?v=1": "export default {}", "/src/late.js": "1"}

    def log_message(self, *a):
        pass

    def do_GET(self):
        type(self).fetched.append(self.path)
        body = self.PAGES.get(self.path, "").encode()
        self.send_response(200 if self.path in self.PAGES else 404)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).asked.append(body)
        method, params = body["method"], body.get("params") or {}
        if method == "initialize":
            result = {"serverInfo": {"name": "gods-eye-view", "version": "0.4.0"}, "capabilities": {}}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        else:
            name, given = params["name"], params["arguments"]
            if name == "get_terrain_height":
                data = {"summary": "Ground elevation is 312.4 m.", "points": [{"lat": 1, "lon": 2, "elevation_m": 312.4}]}
            elif name == "get_map_features" and given["kind"] == "administrative_areas":
                data = {"summary": "3 named features.", "rows": [{"name": "United States", "admin_level": 2}, {"name": "California", "admin_level": 4}, {"name": "Fresno County", "admin_level": 6}]}
            elif name == "get_map_features":
                result = {"isError": True, "content": [{"type": "text", "text": "Map feature lookups need an Overpass server"}]}
                data = None
            else:
                data = {"summary": "Open it.", "url": f"http://localhost:{self.server.server_port}/#v=2&lat={given['camera']['lat']}", "view": given}
            if data is not None:
                result = {"content": [{"type": "text", "text": data["summary"]}], "structuredContent": data, "isError": False}
        out = json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": result}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


@pytest.fixture
def running(monkeypatch):
    """A globe that is up already, as one the person started would be."""
    server = HTTPServer(("127.0.0.1", 0), StandIn)
    StandIn.asked, StandIn.fetched = [], []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(globe, "PORTS", [server.server_port])
    yield globe.Globe()
    server.shutdown()
    server.server_close()


def test_one_that_runs_already_is_used_and_never_stopped(running):
    assert running.start() == globe.PORTS[0] and running.running
    running.stop()
    assert globe.answers(globe.PORTS[0])            # it was not hers to end


def test_it_is_made_ready_ahead_by_asking_for_each_piece_of_its_page_once(running):
    assert running.warm() == 5
    assert sorted(StandIn.fetched) == sorted(StandIn.PAGES)        # each once, what one names in the next included, and nothing from elsewhere
    assert running.warm(most=2) == 2                                # and no more than it is given


def test_only_tools_that_read_are_offered_and_its_panel_tool_is_not(running):
    names = [t["name"] for t in running.tools()]
    assert names == ["get_terrain_height", "get_map_features", "show_in_gods_eye_view"]
    for refused in ("panel_request", "write_something", "no_such_tool"):
        with pytest.raises(globe.GlobeError):
            running.call(refused, {})


def test_a_view_looks_the_way_the_camera_looked_and_a_pin_only_goes_where_neither_height_nor_direction_matters(running):
    url = running.view(36.72035, -118.99531, 275.0, "Highway 180", street=True)
    sent = StandIn.asked[-1]["params"]["arguments"]
    assert url.startswith("http://localhost:") and sent["camera"]["heading_deg"] == 275.0 and sent["camera"]["pitch_deg"] == -28
    assert "annotations" not in sent                    # the globe would fly to the pin, and look elsewhere
    assert sent["street_level"]["provider"] == "panoramax"
    running.view(1.0, 2.0)                           # no direction known: straight down
    assert StandIn.asked[-1]["params"]["arguments"]["camera"] == {"lat": 1.0, "lon": 2.0, "altitude_m": 450.0, "pitch_deg": -90}
    running.view(36.72035, -118.99531, None, "Highway 180")
    assert StandIn.asked[-1]["params"]["arguments"]["annotations"] == [{"type": "pin", "latitude": 36.72035, "longitude": -118.99531, "label": "Highway 180", "color": "cyan"}]
    running.view(36.72035, -118.99531, None, "Highway 180", 120_000.0, layers=("flights",))
    assert "annotations" not in StandIn.asked[-1]["params"]["arguments"]


def test_what_its_sources_say_of_a_spot_and_what_fails_is_left_out(running):
    assert running.around(36.7, -119.0) == {"Height": "312 m above the sea", "Belongs to": "United States, California, Fresno County"}


def test_only_node_24_from_14_on_will_do():
    assert globe.fits((24, 14, 0)) and globe.fits((24, 24, 0))
    assert not globe.fits((24, 13, 9)) and not globe.fits((25, 0, 0)) and not globe.fits((22, 20, 1)) and not globe.fits(())


def _source(lock: bytes) -> bytes:
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w") as box:
        box.writestr(f"gods-eye-view-{globe.COMMIT}/package-lock.json", lock)
        box.writestr(f"gods-eye-view-{globe.COMMIT}/server/mcp/stdio.js", "// it")
    return held.getvalue()


def _served(monkeypatch, body: bytes):
    monkeypatch.setattr(globe.urllib.request, "urlopen", lambda request, timeout=0: io.BytesIO(body))


def test_a_program_that_is_not_the_version_she_knows_is_left_alone(tmp_path, monkeypatch):
    _served(monkeypatch, _source(b'{"other": true}'))
    with pytest.raises(globe.GlobeError, match="not the version"):
        globe._get_source(tmp_path, lambda step: None)
    assert not (tmp_path / "app").exists() and not (tmp_path / "unpacked").exists() and not (tmp_path / "source.zip").exists()


def test_working_offline_stops_a_download_that_is_running(tmp_path, monkeypatch):
    class Slow(io.BytesIO):
        def read(self, size=-1):
            globe.fetch.held = True                 # they say it while it comes in
            return super().read(1000)
    monkeypatch.setattr(globe.fetch, "held", False)
    monkeypatch.setattr(globe.urllib.request, "urlopen", lambda request, timeout=0: Slow(bytes(5000)))
    with pytest.raises(globe.fetch.Offline):
        globe._get_source(tmp_path, lambda step: None)
    assert not (tmp_path / "source.zip").exists() and not (tmp_path / "app").exists()


def test_an_archive_cannot_write_outside_its_folder(tmp_path):
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as box:
        box.writestr("../outside.txt", "x")
    with pytest.raises(ValueError):
        globe._unpack(bad, tmp_path / "in")
    assert not (tmp_path / "outside.txt").exists()


def test_installing_runs_the_lock_file_only_with_no_scripts_and_no_keys(tmp_path, monkeypatch):
    lock = b'{"lockfileVersion": 3}'
    monkeypatch.setattr(globe, "LOCK", globe.hashlib.sha256(lock).hexdigest())
    _served(monkeypatch, _source(lock))
    node = tmp_path / "node" / "node-v24.24.0-linux-x64" / "bin" / "node"
    (node.parent.parent / "lib" / "node_modules" / "npm" / "bin").mkdir(parents=True)
    (node.parent.parent / "lib" / "node_modules" / "npm" / "bin" / "npm-cli.js").write_text("")
    node.parent.mkdir(parents=True)
    node.write_text("")
    monkeypatch.setattr(globe, "node", lambda home=None: node)
    monkeypatch.setattr(globe, "own_copy", lambda: None)
    monkeypatch.setenv("SOME_API_KEY", "secret")
    ran, steps = [], []

    def run(command, cwd, env, **more):
        ran.append((command, env))
        (Path(cwd) / "node_modules" / "vite" / "bin").mkdir(parents=True)
        (Path(cwd) / "node_modules" / "vite" / "bin" / "vite.js").write_text("")
        return globe.subprocess.CompletedProcess(command, 0, "", "")
    monkeypatch.setattr(globe.subprocess, "run", run)
    app = globe.install(steps.append, tmp_path)
    command, env = ran[0]
    assert command[0] == str(node) and command[1].endswith("npm-cli.js") and command[2:5] == ["ci", "--ignore-scripts", "--no-audit"]
    assert "SOME_API_KEY" not in env and env["PUPPETEER_SKIP_DOWNLOAD"] == "1"
    assert globe.installed(tmp_path) and app == tmp_path / "app" and steps == ["the program itself", "the packages its lock file names"]
    assert globe.install(steps.append, tmp_path) == app and len(ran) == 1          # once
    assert globe.remove(tmp_path) and not globe.installed(tmp_path)


def test_it_is_one_of_her_abilities_and_she_fetches_it_herself(tmp_path, monkeypatch):
    said, asked = [], []
    monkeypatch.setattr(globe, "own_copy", lambda: None)
    monkeypatch.setattr(globe, "install", lambda told, home: (asked.append(home), (home / "app").mkdir(parents=True), (home / "app" / ".ready").write_text("x")))
    mine = Abilities(said.append, folder=tmp_path)
    assert BY_KEY["globe"].program and megabytes(BY_KEY["globe"].size) == "800 MB" and mine.match("the globe").key == "globe" and mine.match("god's eye view").key == "globe"
    assert not mine.has("globe")
    assert mine.want("globe", wait=True) and mine.has("globe") and asked == [tmp_path / "globe"]
    assert "Getting it: 800 MB" in said[0] and said[-1].startswith("I have it.")
    assert mine.remove("globe") and not mine.has("globe")


def test_consilium_gets_the_entry_beside_what_it_has_and_a_broken_file_is_not_touched(tmp_path):
    path = tmp_path / "mcp.json"
    path.write_text(json.dumps({"mcpServers": {"files": {"command": "npx", "args": ["x"]}}}))
    globe.add_to_consilium(path)
    held = json.loads(path.read_text())["mcpServers"]
    assert held["files"] == {"command": "npx", "args": ["x"]}
    assert held["gods-eye-view"]["args"] == ["-m", "aurelia.mind.globe", "mcp"] and Path(held["gods-eye-view"]["command"]).name.startswith("python")
    assert json.loads((tmp_path / "mcp.json.before-aurelia").read_text()) == {"mcpServers": {"files": {"command": "npx", "args": ["x"]}}}
    path.write_text("{ not json")
    with pytest.raises(globe.GlobeError):
        globe.add_to_consilium(path)
    assert path.read_text() == "{ not json"
