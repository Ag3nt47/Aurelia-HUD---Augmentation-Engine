"""Widgets by one call and by word: where they stand, how long, live figures, and pin that, close that, bring it back."""

import threading
import time

import pytest

from aurelia.hud.features.widgets import MOST
from aurelia.mind import commands
from aurelia.mind.brain import Call
from aurelia.sense.gauges import Gauges, Reading, called, source_of
from aurelia.spatial.widgets.diff import ReadDiff
from test_hud_assistant import app, helper, until  # noqa: F401 - fixtures
from test_hud_small_apps import PAINT, hud, is_open  # noqa: F401 - fixtures


@pytest.fixture
def widgets(app, hud, monkeypatch):  # noqa: F811
    made = hud.features.all["widgets"]
    monkeypatch.setattr(hud, "_under_pointer", lambda: made.pointed)
    made.pointed = None
    return made


def spawn(widgets, title="Build", data=7, kind="metric_card", **more):
    return widgets.call({"action": "spawn_widget", "type": kind, "title": title, "data": data, **more})


def test_a_model_opens_changes_and_dismisses_one(app, hud, widgets):
    said, one = widgets.call({"action": "spawn_widget", "type": "metric_card", "title": "Build", "data": {"value": 42, "unit": "s"}, "position": "top_right", "ttl_seconds": 45})
    assert said and "right" in one and "45 seconds" in one
    story = "aurelia-widgets-build"
    assert until(app, lambda: is_open(hud, story))
    there = hud.manager.stories[story]
    assert there.scene.windows[0].slot == "secondary_right" and "Build" in widgets.context()
    assert widgets.call({"action": "update", "title": "build", "data": {"value": 43}})[0]
    assert until(app, lambda: there.scene.windows[0].payload["items"] == [{"label": "Build", "value": 43, "unit": "s"}])
    assert widgets.call({"action": "resize", "title": "Build", "data": {"size": "large"}})[0] and until(app, lambda: there.sizes == {"metric_card": 1.5})
    good, told = widgets.call({"action": "update", "title": "Deploy", "data": 1})
    assert not good and "no widget “Deploy”" in told and "Build" in told
    assert widgets.call({"action": "dismiss", "title": "Build"})[0] and until(app, lambda: not is_open(hud, story)) and not widgets.up


def test_it_is_offered_to_a_model_and_nothing_it_returns_is_obeyed(hud, widgets):
    offered = hud.features.offers()
    assert {"spawn_widget", "make_app"} <= set(offered) and not offered["spawn_widget"].unasked
    for wrong in (None, [], {}, {"action": "spawn_widget"}, {"action": "run", "title": "x"}, {"action": "spawn_widget", "type": "chart", "title": "x", "data": {"source": "camera"}}):
        good, told = widgets.call(wrong)
        assert not good and told and not widgets.up


def test_a_change_in_code_is_there_to_be_read_and_has_nothing_to_press(app, hud, widgets):
    assert spawn(widgets, "retry.py", {"before": "a\nsleep(1)", "after": "a\nsleep(2)"}, "code_diff")[0]
    assert until(app, lambda: is_open(hud, "aurelia-widgets-retry-py"))
    shown = hud.manager.stories["aurelia-widgets-retry-py"].frames["code_diff"].content
    shown.grab()
    assert isinstance(shown, ReadDiff) and not shown.buttons and not shown.toggles and shown.data.changes[0].before == "sleep(1)"


def test_another_kind_under_the_same_title_takes_its_place(app, hud, widgets):
    spawn(widgets)
    app.processEvents()
    assert spawn(widgets, kind="chart", data=[1, 2, 3])[0]
    assert until(app, lambda: is_open(hud, "aurelia-widgets-build") and [w.id for w in hud.manager.stories["aurelia-widgets-build"].scene.windows] == ["chart"])


def test_it_fades_after_its_time_and_leaves_no_line_and_a_pinned_one_stays(app, hud, widgets):
    spawn(widgets, "Short", ttl_seconds=5)
    spawn(widgets, "Kept", ttl_seconds=5)
    app.processEvents()
    assert widgets.call({"action": "pin", "title": "Kept"})[0]
    app.processEvents()
    manager = hud.manager
    assert manager.stories["aurelia-widgets-kept"].scene.ttl_seconds is None and widgets.up["aurelia-widgets-kept"].until is None
    manager.stories["aurelia-widgets-short"].under_pointer.clear()      # another test may have left the pointer just there
    manager._expire(manager.stories["aurelia-widgets-short"])
    assert until(app, lambda: "aurelia-widgets-short" not in manager.stories)
    assert is_open(hud, "aurelia-widgets-kept") and list(widgets.up) == ["aurelia-widgets-kept"]
    hud.hear("bring it back", typed=True)
    assert until(app, lambda: is_open(hud, "aurelia-widgets-short")) and "aurelia-widgets-short" in widgets.up


def test_pin_that_close_that_bring_it_back(app, hud, widgets):
    spawn(widgets)
    story = "aurelia-widgets-build"
    assert until(app, lambda: is_open(hud, story))
    hud.hear("pin that", typed=True)
    assert widgets.up[story].until is None and hud.said[-1] == "It stays."
    hud.hear("close that", typed=True)
    assert until(app, lambda: not is_open(hud, story)) and not widgets.up
    hud.hear("bring that back", typed=True)
    assert until(app, lambda: is_open(hud, story)) and hud.manager.stories[story].scene.ttl_seconds is None      # as it was: pinned
    hud.hear("close the build card", typed=True)
    assert until(app, lambda: not is_open(hud, story)) and not hud.brain.heard


def test_words_that_mean_something_else_are_left_to_the_others(app, hud, widgets):
    understand = hud.features.understand
    for words in ("pin that", "close that", "bring it back", "make it bigger", "close the browser", "keep it"):
        assert understand(words) is None, words         # nothing of hers is up: the reticle and the programs have these words
    spawn(widgets)
    app.processEvents()
    hud.manager.stories["aurelia-widgets-build"].opened -= 120
    assert understand("close that") is None             # long up: "that" is something else by now
    widgets.pointed = "aurelia-widgets-build"
    assert understand("close that").name == "widgets.close"
    assert understand("close the browser") is None


def test_make_it_bigger(app, hud, widgets):
    spawn(widgets)
    app.processEvents()
    hud.hear("make that card smaller", typed=True)
    assert hud.manager.stories["aurelia-widgets-build"].sizes == {"metric_card": 0.7}
    widgets.pointed = "aurelia-widgets-build"
    hud.hear("make it bigger", typed=True)
    assert hud.manager.stories["aurelia-widgets-build"].sizes == {"metric_card": 1.5}
    hud.hear("make it normal again", typed=True)
    assert hud.manager.stories["aurelia-widgets-build"].sizes == {"metric_card": 1.0}


def test_only_so_many_and_the_pinned_ones_are_not_pushed_out(app, hud, widgets):
    for n in range(MOST + 1):
        assert spawn(widgets, f"W{n}")[0]
        app.processEvents()
    assert len(widgets.up) == MOST and "aurelia-widgets-w0" not in widgets.up
    for title in [one.title for one in widgets.up.values()]:
        widgets.call({"action": "pin", "title": title})
    app.processEvents()
    good, told = spawn(widgets, "One more")
    assert not good and "Dismiss one first" in told and len(widgets.up) == MOST


def test_switched_off_everything_goes_and_is_forgotten(app, hud, widgets):
    spawn(widgets)
    spawn(widgets, "Other")
    app.processEvents()
    hud.hear("close that", typed=True)
    hud.hear("turn off widgets by word", typed=True)
    assert until(app, lambda: not any(name.startswith("aurelia-widgets") for name in hud.manager.stories)) and not widgets.up and not widgets.gone


class Machine:
    """A computer whose figures the test sets."""
    WINDOWS = False
    programs: list = []
    scans = 0

    def process_iter(self, _):
        self.scans += 1
        return iter(self.programs)

    def cpu_count(self):
        return 4


class Program:
    def __init__(self, pid, name, cpu, size, gone=False):
        self.pid, self.info, self.cpu, self.size, self.gone = pid, {"name": name}, cpu, size, gone

    def cpu_percent(self, _):
        if self.gone:
            raise OSError("no such process")
        return self.cpu

    def memory_info(self):
        return type("M", (), {"rss": self.size})()


class Vitals:
    def __init__(self, **now):
        self.now, self.threads = now, set()

    def read(self, *_):
        self.threads.add(threading.get_ident())
        return dict(self.now)


def test_a_live_figure_keeps_itself_up_to_date(app, hud, widgets):
    vitals = Vitals(cpu=12.0)
    widgets._gauges = Gauges(vitals, Machine())
    hud.hear("show me the cpu meter", typed=True)
    story = "aurelia-widgets-processor"
    assert until(app, lambda: is_open(hud, story))
    value = lambda: hud.manager.stories[story].scene.windows[0].payload["items"][0]["value"]        # noqa: E731
    assert value() == 12 and widgets.up[story].until is None
    vitals.now["cpu"] = 80.0
    widgets.tick(time.monotonic())
    assert until(app, lambda: value() == 80) and threading.get_ident() not in vitals.threads       # measured on a thread of its own
    vitals.now.clear()
    widgets.tick(time.monotonic())
    assert until(app, lambda: value() == "—")
    assert not widgets.call({"action": "update", "title": "Processor", "data": 5})[0]
    assert widgets.call({"action": "update", "title": "processor", "data": {"source": "gpu"}}) == (False, "This computer does not tell me about its graphics card.")
    hud.hear("close that", typed=True)
    app.processEvents()
    vitals.threads.clear()
    widgets.tick(time.monotonic())
    app.processEvents()
    assert not vitals.threads                           # nothing is up, nothing is measured


def test_a_live_chart_grows_and_goes_when_its_time_is_up(app, hud, widgets):
    vitals = Vitals(memory=40.0)
    widgets._gauges = Gauges(vitals, Machine())
    assert spawn(widgets, "Memory", {"source": "memory"}, "chart", ttl_seconds=30)[0]
    story = "aurelia-widgets-memory"
    assert until(app, lambda: is_open(hud, story))
    until_then = widgets.up[story].until
    for n in range(3):
        vitals.now["memory"] = 50.0 + n
        widgets.tick(time.monotonic())
        assert until(app, lambda: not widgets._reading)
    assert until(app, lambda: hud.manager.stories[story].scene.windows[0].payload["series"][0]["values"] == [40, 50, 51, 52])
    assert widgets.up[story].until == until_then and hud.manager.stories[story].scene.ttl_seconds <= 30     # being refreshed does not keep it up
    vitals.threads.clear()
    widgets.tick(until_then - 1)
    app.processEvents()
    assert not vitals.threads


def test_what_this_computer_has_not_got_is_said(hud, widgets):
    widgets._gauges = Gauges(Vitals(), Machine())
    assert spawn(widgets, "B", {"source": "battery"}) == (False, "This computer does not tell me about its battery.")
    assert spawn(widgets, "B", {"source": "process:blender:cpu"}) == (False, "blender is not running.")
    assert "no source" in spawn(widgets, "B", {"source": "the moon"})[1]


def test_one_program_is_measured_over_all_its_processes_and_looked_up_seldom():
    system = Machine()
    system.programs = [Program(1, "chrome.exe", 100, 2e8), Program(2, "Chrome.exe", 60, 1e8), Program(3, "code", 5, 1e8), Program(4, "chrome.exe", 9, 1, gone=True)]
    gauges = Gauges(Vitals(), system)
    assert (gauges.read("process:chrome:cpu").value, gauges.read("process:chrome:memory").value) == (40, 300)
    gauges.read("process:chrome:cpu")
    assert system.scans == 1
    assert gauges.read("process:gimp:cpu") is None


@pytest.mark.parametrize("words, source", [("cpu", "cpu"), ("the memory usage", "memory"), ("graphics card temperature", "heat"), ("process:Blender:memory", "process:blender:memory"), ("process:chrome", "process:chrome:cpu"), ("memory of chrome", "process:chrome:memory"), ("weather", "")])
def test_what_a_source_is_called(words, source):
    assert source_of(words) == source and (not source or called(source))


def test_an_app_can_be_pinned_by_the_tool_too(app, hud, widgets):
    hud.features.all["apps"].make(PAINT)
    assert until(app, lambda: is_open(hud, "aurelia-apps-paint"))
    assert widgets.call({"action": "pin", "title": "Paint"})[0]
    assert until(app, lambda: hud.features.all["apps"].up["aurelia-apps-paint"].pinned)


def test_through_the_same_door_as_every_tool(app, hud, widgets):
    said = hud.hands.run(Call("1", "spawn_widget", {"action": "spawn_widget", "type": "alert", "title": "Disk", "data": {"message": "Nearly full."}, "ttl_seconds": "1 minute"}))
    assert "Disk" in str(said) and until(app, lambda: is_open(hud, "aurelia-widgets-disk"))
    assert "no type" in str(hud.hands.run(Call("2", "spawn_widget", {"action": "spawn_widget", "type": "hologram", "title": "x"})))
    assert "8 l" in str(hud.hands.run(Call("3", "make_app", PAINT)))


def test_a_choice_made_on_a_widget_becomes_the_next_words(app, hud, widgets, monkeypatch):
    heard = []
    monkeypatch.setattr(hud.talk, "hear", lambda text, *a, **k: heard.append(text))
    monkeypatch.setattr(hud.talk, "brain", object())
    assert spawn(widgets, "Next", {"actions": [{"id": "ship", "label": "Ship it"}]}, "action_deck")[0]
    assert until(app, lambda: is_open(hud, "aurelia-widgets-next"))
    hud.manager.outbound.emit({"type": "USER_ACTION", "storyline_id": "aurelia-widgets-next", "window_id": "action_deck", "action_id": "ship"})
    assert len(heard) == 1 and "ship" in heard[0] and "Next" in heard[0]


def test_an_apps_own_window_is_closed_under_the_pointer_and_its_app_is_told(app, hud, widgets):
    from aurelia.spatial.widget_call import from_outside
    told = []
    hud.manager.outbound.connect(told.append)
    hud.manager.handle({**from_outside({"action": "spawn_widget", "type": "metric_card", "title": "Tests", "data": 3}, "build-bot"), "provider": "build-bot"})
    story = "widget.build-bot.tests"
    assert until(app, lambda: is_open(hud, story)) and hud.features.understand("close that") is None
    widgets.pointed = story
    hud.hear("close that", typed=True)
    assert until(app, lambda: not is_open(hud, story)) and any(one.get("window_id") == "metric_card" for one in told)


@pytest.mark.parametrize("words, source, kind", [("watch the memory of blender", "process:blender:memory", "metric_card"), ("watch the memory as a chart", "memory", "chart"), ("show me the cpu live", "cpu", "metric_card"), ("gpu temperature gauge", "heat", "metric_card")])
def test_the_words_for_a_live_one(hud, widgets, monkeypatch, words, source, kind):
    asked = []
    monkeypatch.setattr(widgets, "call", lambda call: asked.append(call) or (True, ""))
    monkeypatch.setattr(widgets, "work", lambda do, then: then(do()))
    hud.hear(words, typed=True)
    assert [(one["data"]["source"], one["type"]) for one in asked] == [(source, kind)]


@pytest.mark.parametrize("words", ["close this window", "close that window", "remove this", "remove that", "hide this", "hide it", "make it bigger", "make this smaller", "pin this", "pin it", "unpin it", "keep this", "close this", "take this away"])
def test_words_with_another_meaning_are_hers_only_under_the_pointer(app, hud, widgets, words):
    spawn(widgets)
    assert until(app, lambda: is_open(hud, "aurelia-widgets-build"))
    before = commands._understand(words)
    hud.features.switch("widgets", False)
    assert commands._understand(words) == before and (before is None or "." not in before.name)     # a window that has just come up changes nothing
    hud.features.switch("widgets", True)
    spawn(widgets)
    assert until(app, lambda: is_open(hud, "aurelia-widgets-build"))
    widgets.pointed = "aurelia-widgets-build"
    assert commands._understand(words).name.startswith("widgets.")
    hud.hear(words, typed=True)
    assert hud.manager.stories.get("aurelia-widgets-build") is None or widgets.up["aurelia-widgets-build"].until is None or "pin" in words or hud.manager.stories["aurelia-widgets-build"].sizes


@pytest.mark.parametrize("words", ["open the network monitor", "open the memory widget", "open the trip planner", "open docker", "open my computer", "open services", "open the services", "open my branches"])
def test_open_starts_a_program_as_before(hud, words):
    assert commands._understand(words).name == "open_app"


class Slow:
    """Figures that come when the test lets them."""
    def __init__(self):
        self.asked, self.go = threading.Event(), threading.Event()

    def read(self, source):
        self.asked.set()
        self.go.wait(10)
        return Reading(5.0, "%", 5.0)


@pytest.mark.parametrize("end", ["switch", "close"])
def test_switched_off_while_it_measures_nothing_comes_up(app, hud, widgets, end):
    slow = widgets._gauges = Slow()
    hud.hear("watch the memory", typed=True)
    assert slow.asked.wait(5)
    hud.features.switch("widgets", False) if end == "switch" else hud.features.close()
    slow.go.set()
    assert until(app, lambda: not any(thread.name == "aurelia-widgets" for thread in threading.enumerate()))
    app.processEvents()
    assert not widgets.up and "aurelia-widgets-memory" not in hud.manager.stories and not hud.manager.makers
    assert spawn(widgets) == (False, "Widgets by word is switched off.")


def test_switched_off_with_one_on_its_way_it_does_not_arrive(app, hud, widgets):
    worker = threading.Thread(target=lambda: spawn(widgets))
    worker.start()
    worker.join()                                       # it is up as far as the thread knows, and waits for the window's thread
    assert widgets.up
    hud.features.switch("widgets", False)
    app.processEvents()
    assert not widgets.up and "aurelia-widgets-build" not in hud.manager.stories


def test_an_app_that_is_over_is_not_brought_back_as_a_dead_card(app, hud, widgets):
    apps, story = hud.features.all["apps"], "aurelia-apps-paint"
    apps.make(PAINT)
    assert until(app, lambda: is_open(hud, story))
    hud.hear("close the paint", typed=True)
    assert until(app, lambda: not is_open(hud, story)) and hud.features.understand("bring back the paint").name == "widgets.again"
    for n in range(4):
        apps.make({**PAINT, "title": f"Other {n}"})
    app.processEvents()
    assert story not in apps.up and hud.features.understand("bring back the paint") is None
    widgets.pointed = "aurelia-apps-other-3"
    hud.hear("close that", typed=True)
    widgets.pointed = None
    hud.features.switch("apps", False)
    hud.features.switch("apps", True)
    assert not [one for one in widgets.gone if one[0].startswith("aurelia-apps")]
    hud.features.switch("apps", False)
    assert apps.make(PAINT) == (False, "Small apps are switched off.") and not apps.up


def test_data_that_fits_nothing_is_a_sentence_for_a_model(hud, widgets):
    for data in ({"rows": 10 ** 400, "columns": 3}, {"source": {"a": 1}}, {"source": 10 ** 400}):
        for kind in ("table", "metric_card", "chart"):
            good, told = spawn(widgets, "x", data, kind)
            assert told
