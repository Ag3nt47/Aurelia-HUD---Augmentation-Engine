"""The HUD itself, drawn without a display: what opens, what is in focus, what is sent back."""

import json
from datetime import datetime, time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from aurelia.spatial import themes, widgets
from aurelia.spatial.briefing import BriefingPolicy
from aurelia.spatial.journal import Journal
from aurelia.spatial.link_overlay import route
from aurelia.spatial.narrator import BriefingDirector, SilentVoice
from aurelia.spatial.scene_manager import SceneManager
from aurelia.spatial.schema import accept, window_keys
from aurelia.spatial.widgets.image_canvas import decode
from conftest import FIXTURES

load = lambda name: json.loads((FIXTURES / name).read_text(encoding="utf-8"))
SCREEN = QRect(0, 0, 1600, 900)


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def hud(app, tmp_path):
    """A HUD with no motion, so every reveal and retraction is finished the moment it starts."""
    sent = []
    manager = SceneManager("aurelia", journal=Journal(tmp_path / "storylines.jsonl"), voice=SilentVoice(), motion=False,
                           screen=SCREEN, pointer=lambda: QPoint(800, 400))
    manager.outbound.connect(sent.append)
    manager.sent = sent
    yield manager
    manager.shutdown()
    app.processEvents()


def settle(ms=80):
    QTest.qWait(ms)


def story(hud, storyline_id="story_9042"):
    return hud.stories[storyline_id]


def test_every_component_builds_and_knows_where_its_keys_are(app):
    tokens = themes.resolve("aurelia")
    for name in ("scene-spawn.json", "scene-spawn-minimal.json", "scene-spawn-map.json"):
        for spec in accept(load(name)).message.windows:
            frame = widgets.build(spec, tokens, "consilium")
            frame.place(QRect(100, 100, 420, 300))
            assert frame.content.keys() == window_keys(spec), spec.component
            for key in window_keys(spec):
                rect = frame.key_rect_global(key)
                assert rect is not None and frame.geometry().intersects(rect), (spec.component, key)
            assert frame.key_rect_global("*") == frame.geometry()
            assert frame.key_rect_global("nope") is None
            assert not frame.grab().toImage().isNull()
            frame.deleteLater()


def test_every_theme_draws_the_same_scene(app):
    spec = accept(load("scene-spawn.json")).message.windows[0]
    seen = set()
    for name in themes.THEMES:
        frame = widgets.build(spec, themes.resolve(name))
        frame.place(QRect(0, 0, 440, 290))
        image = frame.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
        seen.add(bytes(image.constBits())[:40000])
        frame.deleteLater()
    assert len(seen) == len(themes.THEMES)


def test_text_is_never_read_as_markup(app):
    raw = load("scene-spawn-minimal.json")
    raw["windows"][0]["title"] = "<img src=x onerror=alert(1)><b>bold</b>"
    raw["windows"][0]["payload"]["rows"][0]["label"] = "<a href='http://example.com'>link</a>"
    frame = widgets.build(accept(raw).message.windows[0], themes.resolve("glass"))
    frame.place(QRect(0, 0, 440, 200))
    # Nothing in a window is a rich-text widget: all of it is painted as plain characters.
    from PySide6.QtWidgets import QLabel, QTextEdit
    assert not frame.findChildren(QLabel) and not frame.findChildren(QTextEdit)
    assert not frame.grab().toImage().isNull()
    frame.deleteLater()


def test_an_image_is_decoded_only_when_it_is_safe(app):
    good = load("scene-spawn-map.json")["windows"][1]["payload"]["image"]
    assert decode(good).width() == 48
    assert decode("https://example.com/a.png") is None
    assert decode("data:image/svg+xml;base64,PHN2Zy8+") is None
    assert decode("data:image/png;base64,AAAA") is None
    assert decode("data:image/png;base64,not-base64!") is None
    assert decode(None) is None


def test_a_storyline_opens_told_beat_by_beat(hud):
    assert hud.handle({**load("scene-spawn.json"), "provider": "consilium"})
    settle()
    opened = story(hud)
    # The first beat is about the chart, so that is the only window open yet.
    assert opened.revealed == {"win_metric"} and hud.director.index == 0
    assert hud.caption.isVisible() and "tripled" in hud.caption.sentence
    assert "From consilium" in hud.caption.footnote and "09:16" in hud.caption.footnote
    assert hud.current_focus() == ("narration", "story_9042", "win_metric", "09:10")
    hud.director.next(); settle()
    assert opened.revealed == {"win_metric", "win_events"}
    # The second beat points at the deploy; the line runs to the chart point it is linked to.
    assert hud.current_focus()[2:] == ("win_events", "ev_1")
    assert {(l.relation) for l in hud.overlay.leaders} == {"CAUSAL_SUSPECT"}
    hud.director.next(); hud.director.next(); hud.director.next(); settle()
    assert not hud.director.active and opened.revealed == {"win_metric", "win_events", "win_commit", "win_actions"}
    assert not hud.caption.isVisible() and hud.current_focus() is None and hud.overlay.reticle is None
    rects = [frame.geometry() for frame in opened.frames.values()]
    assert all(SCREEN.contains(rect) for rect in rects)
    assert not any(a.intersects(b) for i, a in enumerate(rects) for b in rects[i + 1:])
    assert hud.sent == []  # a briefing is Aurelia talking, not the person pointing


def test_hover_and_lock_cross_reference_and_are_reported(hud):
    hud.handle(load("scene-spawn.json")); hud.director.stop(); settle()
    hud._local_hover("story_9042", "win_events", "ev_1", True)
    opened = story(hud)
    assert opened.frames["win_events"].content.marks == {"ev_1": "source"}
    assert opened.frames["win_metric"].content.marks == {"09:10": "target"}
    assert opened.frames["win_commit"].whole_mark == "target"
    assert len(hud.overlay.leaders) == 2 and hud.overlay.isVisible()
    settle()
    assert hud.sent[-1] == {"type": "SYNC_FOCUS", "storyline_id": "story_9042", "source_window": "win_events",
                            "focus_key": "ev_1", "active": True, "lock": False}
    hud._local_hover("story_9042", "win_events", "ev_1", False); settle()
    assert hud.sent[-1]["active"] is False and hud.overlay.leaders == [] and not hud.overlay.isVisible()
    assert opened.frames["win_metric"].content.marks == {}
    # A click locks the focus; a passing hover elsewhere is then shown but not reported.
    hud._local_lock("story_9042", "win_metric", "09:10"); settle()
    assert hud.sent[-1]["lock"] is True and opened.frames["win_metric"].content.marks == {"09:10": "lock"}
    count = len(hud.sent)
    hud._local_hover("story_9042", "win_commit", "pool", True); settle()
    assert len(hud.sent) == count and hud.current_focus()[0] == "hover"
    hud._local_hover("story_9042", "win_commit", "pool", False)
    assert hud.current_focus()[0] == "lock"
    hud._local_lock("story_9042", "win_metric", "09:10"); settle()
    assert hud.current_focus() is None and hud.sent[-1]["active"] is False
    for message in hud.sent:
        accept(message)  # everything the HUD sends is itself a valid message


def test_a_fast_sweep_reports_only_where_the_pointer_settles(hud):
    hud.handle(load("scene-spawn.json")); hud.director.stop(); settle()
    for key in ("09:00", "09:05", "09:10", "09:15"):
        hud._local_hover("story_9042", "win_metric", key, True)
    settle()
    assert [message["focus_key"] for message in hud.sent] == ["09:15"]


def test_a_providers_focus_is_shown_and_never_echoed(hud):
    hud.handle(load("scene-spawn.json")); hud.director.stop(); settle()
    assert hud.handle(load("sync-focus.json"))
    assert hud.current_focus() == ("remote", "story_9042", "win_metric", "09:10")
    assert story(hud).frames["win_events"].content.marks == {"ev_1": "target"}
    # The person's own pointer wins while it is on something.
    hud._local_hover("story_9042", "win_commit", "pool", True)
    assert hud.current_focus()[0] == "hover"
    hud._local_hover("story_9042", "win_commit", "pool", False)
    assert hud.current_focus()[0] == "remote"
    hud.handle({**load("sync-focus.json"), "active": False})
    assert hud.current_focus() is None
    # A key that is not in the window is ignored rather than guessed at.
    hud.handle({**load("sync-focus.json"), "focus_key": "23:59"})
    assert hud.current_focus() is None
    settle()
    assert [m for m in hud.sent if m["type"] == "SYNC_FOCUS" and m["source_window"] == "win_metric"] == []


def test_a_click_on_a_choice_is_reported_once_and_runs_nothing(hud):
    hud.handle(load("scene-spawn.json")); hud.director.stop(); settle()
    deck = story(hud).frames["win_actions"].content
    centre = deck.regions["rollback"].center().toPoint()
    QTest.mouseClick(deck, Qt.MouseButton.LeftButton, pos=centre)
    QTest.mouseClick(deck, Qt.MouseButton.LeftButton, pos=deck.regions["hold"].center().toPoint())
    actions = [message for message in hud.sent if message["type"] == "USER_ACTION"]
    assert actions == [{"type": "USER_ACTION", "storyline_id": "story_9042", "source_window": "win_actions", "action_id": "rollback"}]
    assert deck.chosen == "rollback"


def test_closing_windows_and_acknowledging(hud):
    hud.handle(load("scene-spawn.json")); hud.director.stop(); settle()
    hud._local_hover("story_9042", "win_commit", "pool", True)
    hud.close_window("story_9042", "win_commit")
    assert hud.sent[-1] == {"type": "WINDOW_CLOSED", "storyline_id": "story_9042", "window_id": "win_commit", "reason": "user"}
    assert hud.current_focus() is None and "win_commit" not in story(hud).revealed
    hud.acknowledge("story_9042")
    assert hud.sent[-1]["type"] == "SCENE_RESOLVE" and hud.sent[-1]["resolved_by"] == "user"
    assert story(hud).state == "resolved" and story(hud).frames == {}
    assert [pill.state for pill in hud.dock.pills] == ["resolved"] and hud.dock.isVisible()
    assert hud.journal.earlier("story_9042").resolved_by == "user"


def test_closing_every_window_ends_the_storyline_without_a_pill(hud):
    hud.handle(load("scene-spawn-minimal.json")); hud.director.stop(); settle()
    hud.close_window("ab-1", "ab")
    assert [message["type"] for message in hud.sent] == ["WINDOW_CLOSED", "SCENE_RESOLVE"]
    assert hud.sent[-1]["collapse_mode"] == "dismiss" and "ab-1" not in hud.stories and hud.dock.pills == []


def test_resolve_from_the_provider_folds_to_a_pill_and_can_be_read_again(hud):
    hud.handle(load("scene-spawn.json")); settle()
    assert hud.handle(load("scene-resolve.json"))
    assert not hud.director.active and not hud.caption.isVisible()
    assert hud.dock.pills[0].text.startswith("Spike traced to Deploy v2.4.1")
    assert hud.sent == []  # the provider resolved it; there is nothing to tell it
    assert not hud.handle(load("sync-focus.json")) or hud.current_focus() is None
    # Opened again from the dock it is for reading only: nothing done in it is reported.
    hud.open_pill("story_9042"); settle()
    again = story(hud)
    assert again.state == "open" and again.local_only and len(again.revealed) == 4 and not hud.director.active
    hud._local_hover("story_9042", "win_events", "ev_1", True); settle()
    deck = again.frames["win_actions"].content
    QTest.mouseClick(deck, Qt.MouseButton.LeftButton, pos=deck.regions["rollback"].center().toPoint())
    hud.acknowledge("story_9042")
    assert hud.sent == [] and hud.dock.pills[0].state == "resolved"


def test_a_storyline_grows_from_hypothesis_to_chain_to_compare(hud):
    hud.handle(load("scene-spawn-triage.json")); settle()
    assert hud.caption.tag == "TRIAGE" and hud.caption.sentence.startswith("Latency is up")
    assert hud.dock.pills[0].state == "triage" and story(hud).frames == {}
    hud.handle(load("scene-spawn.json")); settle()
    assert hud.dock.pills == [] and hud.director.active and story(hud).revealed == {"win_metric"}
    hud.director.stop(); settle()
    assert len(story(hud).revealed) == 4
    kept = story(hud).frames["win_metric"]
    hud.handle({"type": "SCENE_SPAWN", "storyline_id": "story_9042", "phase": "COMPARE", "windows": [
        {"id": "win_pool", "component": "split_diff", "title": "Pool before and after", "payload": {
            "left_label": "v2.4.0", "right_label": "v2.4.1", "rows": [{"key": "pool", "label": "Pool size", "left": 64, "right": 8}]}}]})
    settle()
    grown = story(hud)
    assert grown.scene.phase == "COMPARE" and "win_pool" in grown.revealed and grown.frames["win_metric"] is kept
    rects = [frame.geometry() for frame in grown.frames.values()]
    assert not any(a.intersects(b) for i, a in enumerate(rects) for b in rects[i + 1:])
    # The new window shares the key "pool" with the commit card, so they cross-reference unlinked.
    hud._local_hover("story_9042", "win_pool", "pool", True)
    assert grown.frames["win_commit"].content.marks == {"pool": "target"}


def test_an_updated_window_is_redrawn_in_place(hud):
    hud.handle(load("scene-spawn.json")); hud.director.stop(); settle()
    before = story(hud).frames["win_metric"]
    place = before.geometry()
    update = load("scene-spawn.json")
    update["windows"] = [update["windows"][0]]
    update["windows"][0]["payload"]["current"]["values"] = [13, 15, 48, 90]
    del update["briefing"], update["links"]
    hud.handle(update); settle()
    after = story(hud).frames["win_metric"]
    assert after is not before and after.geometry() == place and after.isVisible()
    assert after.content.data.current.values[-1] == 90 and len(story(hud).frames) == 4


def test_quiet_hours_hold_a_storyline_as_a_pill_until_asked_for(app, tmp_path):
    night = lambda: datetime(2026, 12, 24, 23, 30)
    hud = SceneManager("aurelia", policy=BriefingPolicy(quiet_from=time(22, 0), quiet_to=time(7, 0)), voice=SilentVoice(),
                       journal=Journal(tmp_path / "j.jsonl"), motion=False, screen=SCREEN, pointer=lambda: QPoint(800, 400), now=night)
    sent = []
    hud.outbound.connect(sent.append)
    hud.handle(load("scene-spawn.json")); settle()
    held = hud.stories["story_9042"]
    assert held.state == "held" and held.frames == {} and not hud.caption.isVisible() and not hud.director.active
    assert [(pill.state, pill.severity) for pill in hud.dock.pills] == [("held", "warning")]
    hud.open_pill("story_9042"); settle()
    assert held.state == "open" and hud.director.active and hud.dock.pills == []
    hud.director.stop()
    # A held storyline that is waved away tells its provider so.
    hud.handle(load("scene-spawn-minimal.json")); hud.dismiss_pill("ab-1")
    assert sent[-1]["type"] == "SCENE_RESOLVE" and sent[-1]["collapse_mode"] == "dismiss" and "ab-1" not in hud.stories
    hud.shutdown()


def test_expiry_folds_a_storyline_away_but_never_under_the_pointer(hud):
    raw = {**load("scene-spawn-minimal.json"), "ttl_seconds": 5}
    hud.handle(raw); hud.director.stop(); settle()
    opened = story(hud, "ab-1")
    assert opened.timer.isActive() and opened.timer.interval() == 5000
    opened.under_pointer.add("ab")
    hud._expire(opened)
    assert opened.state == "open" and opened.timer.isActive()
    opened.under_pointer.clear()
    hud._expire(opened)
    assert opened.state == "resolved" and hud.dock.pills[0].state == "expired"
    assert hud.sent[-1] == {"type": "SCENE_RESOLVE", "storyline_id": "ab-1", "summary_badge": "Plan A against plan B",
                            "collapse_mode": "retract_to_pill", "resolved_by": "ttl"}
    never = {**load("scene-spawn-map.json")}
    hud.handle(never); hud.director.stop()
    assert story(hud, "outage-7").timer is None


def test_a_refused_message_changes_nothing(hud):
    for name in ("styled-payload", "duplicate-window", "trace-length", "remote-image"):
        assert hud.handle(load(f"invalid/{name}.json")) is False
    assert hud.handle("nonsense") is False and hud.handle(load("user-action.json")) is False
    assert hud.stories == {} and hud.surfaces() == [] and hud.sent == []


def test_a_second_storyline_opens_at_once_and_is_told_after_the_first(hud):
    hud.handle(load("scene-spawn.json")); settle()
    hud.handle(load("scene-spawn-map.json")); settle()
    assert hud.director.storyline == "story_9042" and len(story(hud, "outage-7").revealed) == 2
    hud.director.stop("story_9042"); settle()
    assert hud.director.storyline == "outage-7" and "Affected sites" in hud.caption.sentence
    taken = [frame.geometry() for s in hud.stories.values() for frame in s.frames.values()]
    assert not any(a.intersects(b) for i, a in enumerate(taken) for b in taken[i + 1:])


def test_a_storyline_that_returns_is_introduced_by_how_it_ended(hud):
    hud.handle(load("scene-spawn.json")); hud.handle(load("scene-resolve.json")); settle()
    hud.handle(load("scene-spawn.json")); settle()
    assert hud.caption.sentence == "Following up on Spike traced to Deploy v2.4.1 — rolled back."
    assert hud.dock.pills == []


def test_brief_me_tells_the_story_so_far(hud):
    hud.handle(load("scene-spawn.json")); hud.handle(load("scene-resolve.json"))
    hud.handle(load("scene-spawn-map.json")); hud.director.stop(); settle()
    hud.brief_me(); settle()
    assert "SO FAR" in hud.caption.tag and hud.caption.sentence == "2 storylines so far."
    hud.director.next(); settle()
    assert hud.caption.sentence == "Latency spike on the edge gateway: Spike traced to Deploy v2.4.1 — rolled back."
    hud.director.next(); settle()
    assert hud.caption.sentence == "Still open: Affected sites."


def test_mute_carries_on_in_captions_and_caption_controls_work(hud):
    hud.handle(load("scene-spawn.json")); settle()
    hud._on_control("mute")
    assert hud.policy.muted and hud.caption.muted and hud.director.active and hud.director.index == 0
    hud._on_control("next"); assert hud.director.index == 1
    hud._on_control("back"); assert hud.director.index == 0
    hud._on_control("pause"); assert hud.director.paused and hud.caption.paused
    QTest.qWait(1900)
    assert hud.director.index == 0  # paused: the beat does not run out
    hud._on_control("pause"); assert not hud.director.paused
    hud._on_control("stop"); settle()
    assert not hud.director.active and len(story(hud).revealed) == 4


def test_the_director_times_beats_by_itself(app):
    from aurelia.spatial.schema import Beat
    director = BriefingDirector(SilentVoice())
    seen, done = [], []
    director.beat.connect(lambda storyline, index, total, beat: seen.append((storyline, index, total)))
    director.finished.connect(done.append)
    director.brief("a", [Beat(id="1", say="One.", hold_ms=800), Beat(id="2", say="Two.", hold_ms=800)], False)
    director.brief("b", [Beat(id="1", say="Other.", hold_ms=800)], False)
    QTest.qWait(4200)
    assert seen == [("a", 0, 2), ("a", 1, 2), ("b", 0, 1)] and done == ["a", "b"] and not director.active
    director.brief("c", [], False)
    assert done[-1] == "c"


def test_theme_can_change_while_storylines_are_open(hud):
    hud.handle(load("scene-spawn.json")); hud.director.stop(); settle()
    for name in themes.THEMES:
        hud.set_theme(name)
        assert all(frame.tokens["name"] == name for frame in story(hud).frames.values())
        assert hud.overlay.tokens["name"] == name and hud.dock.tokens["name"] == name


def test_leader_lines_run_level_then_diagonal_then_level():
    path = route(QPointF(0, 0), QPointF(100, 40))
    assert [(p.x(), p.y()) for p in path] == [(0, 0), (30, 0), (70, 40), (100, 40)]
    assert len(route(QPointF(0, 0), QPointF(100, 0))) == 2
    tall = route(QPointF(0, 0), QPointF(20, 100))
    assert tall[1].x() == 0 and tall[2].x() == 20


def test_an_animation_lets_go_of_what_it_moved_at_once(app):
    """Held until Qt deletes it, the callback could be the last to hold the animation's own parent: a crash."""
    import weakref
    from aurelia.spatial.animator import Animator

    class Moved:
        def __call__(self, amount):
            pass

    class Overlay:
        def set_sweep(self, key, sweep):
            pass
    moves = Animator(Overlay())
    for stop in (lambda: moves.cancel("k"), lambda: settle(120)):       # broken off, and come to its end
        moved = Moved()
        gone = weakref.ref(moved)
        moves._run("k", 60, lambda amount, moved=moved: moved(amount))
        settle(15)
        del moved
        stop()
        assert gone() is None and not moves.busy("k")


def test_windows_stand_in_columns_at_the_edges_and_never_over_the_middle():
    from aurelia.spatial.rails import TITLE, Piece, arrange, shared
    screen, photo = (0, 0, 1920, 1080), (560, 107, 900, 875)
    pieces = [Piece("picture", 320, wish="left", rank=(1, 0)), Piece("facts", 420, wish="right", rank=(1, -1)), Piece("map", 300, wish="left", rank=(1, -2)),
              Piece("news", 260, wish="right", rank=(1, -3)), Piece("do", 120, rank=(1, -4))]
    at = arrange(screen, pieces, [], [(photo, 1.0)])
    rects = [spot.rect for spot in at.values()]
    assert len(at) == 5 and not any(spot.rolled for spot in at.values())
    assert not any(shared(rect, (500, 0, 920, 1080)) for rect in rects) and not any(shared(a, b) for n, a in enumerate(rects) for b in rects[n + 1:])
    assert {rect[0] for rect in rects} == {14, 1436} and {rect[2] for rect in rects} == {470}      # two straight columns
    assert at["picture"].side == "left" and at["facts"].side == "right"
    # What is looked at lies at the right, with room for two columns to its left: both stand there, and none lies on it.
    beside = arrange(screen, pieces[:3], [], [((1200, 0, 720, 1080), 1.0)])
    assert len(beside) == 3 and all(spot.rect[0] + spot.rect[2] <= 1200 for spot in beside.values()) and {spot.side for spot in beside.values()} == {"left", "right"}
    # With room for one column only, the left is filled first.
    assert all(spot.side == "left" for spot in arrange(screen, pieces[:3], [], [((600, 0, 1320, 1080), 1.0)]).values())
    # No room for all: what matters least is rolled up to its title, and what the person opened is not.
    small = arrange((0, 0, 1280, 680), [*pieces, Piece("held", 300, side="left", rank=(0, 0), held=True)])
    assert {key for key, spot in small.items() if spot.rolled} and not small["held"].rolled and not small["picture"].rolled
    assert all(spot.rect[3] == TITLE for spot in small.values() if spot.rolled)
    # Not even the titles fit: the least of them is left out, and nothing lies over anything.
    crowd = arrange((0, 0, 1280, 300), [Piece(n, 200, rank=(n,)) for n in range(30)])
    assert 0 < len(crowd) < 30 and 29 in crowd and 0 not in crowd


def test_beside_a_picture_at_the_edge_her_columns_stay_while_the_hand_goes_to_a_button(hud, monkeypatch):
    """A photo against the left edge of the screen: both her columns stand to its right, none on it. The hand leaves the
    photo for one of her buttons and is on nothing on the way: the columns do not go back to the edges, onto the photo.
    When something in the middle is looked at, they do."""
    from aurelia.spatial import scene_manager
    monkeypatch.setattr(scene_manager, "side_of", lambda storyline, kind: "right" if kind in ("timeline", "action_deck") else "left")
    from PySide6.QtCore import QPoint
    full = hud._screen_for(None).getRect() if hasattr(hud, "_screen_for") else (0, 0, 1920, 1080)
    photo = (full[0] + 16, full[1] + 60, full[2] - 16 - 34 - 2 * 350, full[3] - 160)       # room for two slim columns beside it
    subject = [[(photo, 1.0)]]
    hud.room = lambda: ([], subject[0])
    hud._pointer = lambda: QPoint(-500, -500)
    hud.handle(load("scene-spawn.json")); hud.director.stop(); hud.open_all("story_9042"); settle()
    opened = story(hud)
    opened.under_pointer.clear(); hud.tidy(); settle()
    frames = [f for f in opened.frames.values() if f.isVisible()]
    places = lambda: [f.geometry().getRect() for f in frames]
    on_photo = lambda: [r for r in places() if min(r[0] + r[2], photo[0] + photo[2]) > max(r[0], photo[0]) and min(r[1] + r[3], photo[1] + photo[3]) > max(r[1], photo[1])]
    assert frames and not on_photo() and len({r[0] for r in places()}) == 2 and all(r[0] > photo[0] + photo[2] for r in places())
    was = places()
    subject[0] = []                                                 # on its way: the pointer is on nothing
    opened.under_pointer.clear(); hud.tidy(); settle()
    assert places() == was and not on_photo()
    subject[0] = [((photo[0], photo[1], photo[2], photo[3]), 0.5)]  # or only on where it was last
    opened.under_pointer.clear(); hud.tidy(); settle()
    assert places() == was
    middle = (full[0] + full[2] // 2 - 300, full[1] + 200, 600, 400)
    subject[0] = [(middle, 1.0)]                                    # something else is looked at now, in the middle
    opened.under_pointer.clear(); hud.tidy(); settle()
    assert places() != was and min(r[0] for r in places()) == full[0] + 14 and not any(
        min(r[0] + r[2], middle[0] + middle[2]) > max(r[0], middle[0]) for r in places())


def test_a_window_that_goes_leaves_no_gap_and_a_title_opens_again(app):
    from aurelia.spatial.scene_manager import SceneManager
    from aurelia.spatial.storyteller import Story
    manager = SceneManager(motion=False, screen=QRect(0, 0, 1280, 700), pointer=lambda: QPoint(640, 350))
    manager.set_muted(True)
    for n in range(4):
        story = Story(f"aurelia-found-{n}", f"Story {n}")
        for w in range(2):
            story.entity(f"w{w}", f"Card {n} {w}", "generic", "x", {f"k{i}": "v" for i in range(6)}, slot="secondary_right")
        assert manager.handle(story.build(), narrate=False)
    frames = {(name, window): frame for name, story in manager.stories.items() for window, frame in story.frames.items()}
    boxes = [frame.geometry() for frame in frames.values() if frame.isVisible()]
    assert not any(a.intersects(b) for i, a in enumerate(boxes) for b in boxes[i + 1:]) and not any(b.intersects(QRect(360, 0, 560, 700)) for b in boxes)
    rolled = [key for key, frame in frames.items() if frame.rolled]
    assert rolled and all(key[0] != "aurelia-found-3" for key in rolled)             # the newest is whole
    manager.unroll(*rolled[0])
    assert not frames[rolled[0]].rolled
    first = min((f for f in frames.values() if f.geometry().x() > 640), key=lambda f: f.geometry().y())
    key = next(k for k, f in frames.items() if f is first)
    manager.close_window(*key)
    manager.tidy()
    assert min(f.geometry().y() for k, f in frames.items() if k != key and f.geometry().x() > 640 and f.isVisible()) == first.geometry().y()
    manager.shutdown()


def test_a_window_does_not_slide_away_under_the_pointer_when_another_closes(hud):
    hud.handle(load("scene-spawn.json")); hud.director.stop(); hud.open_all("story_9042"); settle()
    opened = story(hud)
    shown = sorted((w for w in opened.frames if opened.frames[w].isVisible()), key=lambda w: opened.frames[w].y())
    pairs = [(a, b) for a in shown for b in shown if opened.sides.get(a) == opened.sides.get(b) and opened.frames[a].y() < opened.frames[b].y()]
    assert pairs, {w: (opened.sides.get(w), opened.frames[w].geometry().getRect()) for w in shown}
    above, below = pairs[0]
    was = opened.frames[below].geometry()
    opened.under_pointer.add(below)                     # a hand is on the one below
    hud.close_window("story_9042", above)
    hud._settle()
    assert opened.frames[below].geometry() == was and hud._settling.isActive()      # it waits where it is
    opened.under_pointer.clear()
    hud._settle(); settle()
    assert opened.frames[below].geometry() != was       # the hand has left: the gap is closed


def test_the_window_under_the_pointer_stays_where_it_is_when_the_story_grows(hud):
    hud.handle(load("scene-spawn.json")); hud.director.stop(); hud.open_all("story_9042"); settle()
    opened = story(hud)
    shown = sorted((w for w in opened.frames if opened.frames[w].isVisible()), key=lambda w: opened.frames[w].y())
    pairs = [(a, b) for a in shown for b in shown if opened.sides.get(a) == opened.sides.get(b) and opened.frames[a].y() < opened.frames[b].y()]
    above, below = pairs[0]
    was = opened.frames[below].geometry()
    hud._pointer_on(opened, below, True)                # a hand is on the one below
    hud.close_window("story_9042", above)               # what stood over it goes
    hud.tidy(); settle()                                # and the rest is put in order at once, as when more was found
    assert opened.frames[below].geometry() == was       # the button is where the hand is going
    hud._pointer_on(opened, below, False)
    assert hud._settling.isActive()                     # it takes its place once the hand has left
    hud._settle(); settle()
    assert opened.frames[below].geometry() != was


def test_a_window_taken_away_while_it_glides_ends_its_move_quietly(hud, capfd):
    hud.handle(load("scene-spawn.json")); hud.director.stop(); hud.open_all("story_9042"); settle()
    opened = story(hud)
    name, frame = next((w, f) for w, f in opened.frames.items() if f.isVisible())
    was = frame.geometry()
    hud.animator.motion = True                          # the test desktop moves nothing by itself
    hud.animator.glide("gone", frame, was, was.translated(0, 80))
    import shiboken6
    opened.frames.pop(name)
    shiboken6.delete(frame)                             # as when the story was put anew in the middle of the move
    settle(500)
    assert not hud.animator.busy("gone")
    assert "already deleted" not in capfd.readouterr().err      # and no error for every step that was left


def test_windows_under_the_box_about_the_pointer_stay_put_while_the_pointer_travels(hud, monkeypatch):
    """The box changes with everything the pointer passes, and goes when the pointer is on a window of hers. A button in
    a window under it is still where it was when the hand gets there."""
    from aurelia.spatial import scene_manager
    monkeypatch.setattr(scene_manager, "side_of", lambda storyline, kind: "right" if kind in ("timeline", "action_deck") else "left")
    from PySide6.QtCore import QPoint, QPointF

    class Box:
        side, rank, tall, shown = "", float("inf"), 120, None
        def wanted(self): return self.tall
        def about(self): return QPointF(800, 400)
        def put(self, rect): self.shown = rect

    hud.handle(load("scene-spawn.json")); hud.director.stop(); hud.open_all("story_9042"); settle()
    box, here = Box(), [600, 400]
    hud._pointer = lambda: QPoint(*here)
    hud.guests.append(box); hud.tidy(); settle()
    opened = story(hud)
    column = [f for w, f in opened.frames.items() if f.isVisible() and opened.sides.get(w) == box.side]
    assert column and box.shown is not None, (box.side, opened.sides)
    places = lambda: [f.geometry().getRect() for f in column]
    was = places()
    for tall in (60, 210, 0, 150):                      # over one thing and the next, then on a window of hers, then off it
        here[0] += 90
        box.tall = tall
        hud.tidy(); settle()
        assert places() == was, tall
    box.tall = 330                                      # it rests on something there is a great deal to say about
    hud._moved -= 1.0
    hud.tidy(); settle()
    assert places() != was and min(y for _, y, _, _ in places()) > min(y for _, y, _, _ in was)


def test_a_column_stands_still_while_a_hand_is_in_it_and_closes_up_when_the_hand_has_gone(hud, monkeypatch):
    """A hand on its way to a button: more is found meanwhile, the box at the head of the column grows, and nothing in
    the column moves. Once the hand is elsewhere, all take their places."""
    from aurelia.spatial import scene_manager
    monkeypatch.setattr(scene_manager, "side_of", lambda storyline, kind: "right" if kind in ("timeline", "action_deck") else "left")
    from PySide6.QtCore import QPoint, QPointF

    class Box:
        side, rank, tall, shown = "", float("inf"), 120, None
        def wanted(self): return self.tall
        def about(self): return QPointF(400, 400)
        def put(self, rect): self.shown = rect

    hud.handle(load("scene-spawn.json")); hud.director.stop(); hud.open_all("story_9042"); settle()
    box, here = Box(), [-500, -500]
    hud._pointer = lambda: QPoint(*here)
    hud.guests.append(box); hud.tidy(); settle()
    opened = story(hud)
    column = [f for w, f in opened.frames.items() if f.isVisible() and opened.sides.get(w) == box.side]
    assert column
    places = lambda: [f.geometry().getRect() for f in column]
    was = places()
    lowest = max(column, key=lambda f: f.geometry().bottom()).geometry()
    here[:] = [lowest.center().x(), lowest.bottom() + 12]          # in the column, under its last window: on none of them
    opened.under_pointer.clear()                                    # whatever the real mouse of this machine may have touched
    hud.tidy(); settle()
    opened.under_pointer.clear()
    box.tall = 420                                                  # much more to say at the head of the column
    hud.tidy(); settle()
    assert places() == was
    here[:] = [-500, -500]                                          # the hand has gone
    hud.tidy(); settle()
    assert hud._settling.isActive() or places() != was              # looked at again by itself in a moment, when it rests there
    hud._moved -= 1.0
    hud.tidy(); settle()
    assert places() != was


def test_maps_stand_top_left_research_right_and_all_else_left_under_them(app):
    from aurelia.spatial.scene_manager import SceneManager
    from aurelia.spatial.storyteller import Story
    manager = SceneManager(motion=False, screen=QRect(0, 0, 1920, 1080), pointer=lambda: QPoint(960, 540))
    manager.set_muted(True)
    note = Story("aurelia-notes", "Notes").entity("note", "A note", "generic", "x", {"a": "b"}, slot="secondary_right")
    sign = Story("aurelia-video-sign", "A sign").entity("sign", "SIGN", "generic", "x", {"a": "b"}, slot="primary_left")
    sign.map("spot", "WHERE IT IS", [{"id": "p0", "lat": 46.05, "lon": 14.5, "label": "Here", "severity": "info"}])
    for story in (note, sign):
        assert manager.handle(story.build(), narrate=False)
        manager.open_all(story.id if hasattr(story, "id") else story.build()["storyline_id"])
    manager.tidy()
    where = {window: frame.geometry() for story in manager.stories.values() for window, frame in story.frames.items()}
    assert where["spot"].x() < 100 and where["note"].x() < 100 and where["sign"].x() > 960
    assert where["spot"].y() < where["note"].y()        # whatever came first: the map is at the head of the column
    manager.shutdown()


def test_two_lists_stand_under_the_windows_and_nothing_moves_with_them(app):
    """A street video: a map, what is known of the place, and two lists of which one changes twice a second. The map is at the very
    top, and a button above the lists stays where it is whatever comes into them."""
    from aurelia.hud.scan import Row, ScanPanel
    from aurelia.spatial.scene_manager import SceneManager
    from aurelia.spatial.storyteller import Story
    manager = SceneManager(motion=False, screen=QRect(0, 0, 1920, 1040), pointer=lambda: QPoint(960, 540))
    manager.set_muted(True)
    now, seen = ScanPanel(manager.tokens, manager.tidy), ScanPanel(manager.tokens, manager.tidy)
    now.foot, seen.foot = 2, 1
    manager.guests += [now, seen]
    picture = QImage(60, 40, QImage.Format.Format_RGB32)
    now.show_rows("In this video", [Row("1", "Red tram")], QPointF(900, 500))
    seen.show_rows("Seen on the way", [Row("≡", f"Shop {n}", "a shop", picture) for n in range(6)], QPointF(900, 500))
    place = Story("aurelia-video-place", "Lisbon").map("map", "WHERE THIS IS", [{"id": "p0", "lat": 38.7, "lon": -9.1, "label": "Lisbon", "severity": "info"}])
    place.actions("go", "GO THERE", {"globe": "Stand there on the globe"}).entity("place", "THIS STREET", "generic", "Lisbon", {"How I know": "the title says so"})
    place.timeline("news", "NEWS", [{"id": f"n{n}", "ts": "BBC", "label": "Something happened in the town today"} for n in range(3)])
    assert manager.handle(place.build(), narrate=False)
    manager.open_all("aurelia-video-place")
    frames = manager.stories["aurelia-video-place"].frames
    where = lambda: {name: frame.geometry().getRect() for name, frame in frames.items()}
    was = where()
    assert was["map"][1] == min(y for _, y, _, _ in was.values()) == 14 and was["go"][1] > was["map"][1]
    for many in (3, 9, 1, 6):
        now.show_rows("In this video", [Row(str(n), f"Car {n}") for n in range(many)], QPointF(900, 500))
        assert where() == was and not any(frame.rolled for frame in frames.values()), many
        boxes = [QRect(*box) for box in was.values()] + [seen.geometry(), now.geometry()]
        assert not any(a.intersects(b) for n, a in enumerate(boxes) for b in boxes[:n]), "nothing lies on anything"
        assert max(y + h for _, y, _, h in was.values()) < seen.y() < now.y() and now.geometry().bottom() < 1040
        assert now.shown() and seen.shown() and len(now.shown()) <= many
        assert not now.grab().isNull()
    manager.shutdown()


def test_a_window_is_as_tall_as_what_it_shows(app):
    from aurelia.spatial.widgets.entity_card import EntityCardView
    from aurelia.spatial.widgets.image_canvas import ImageCanvasView
    tokens = themes.resolve("aurelia")
    spec = next(s for s in accept(load("scene-spawn.json")).message.windows if s.component == "entity_card")
    card = EntityCardView(spec.data(), tokens)
    tall = card.wanted_height(340)
    card.resize(338, tall - 29)
    card.layout(card._area())
    assert card._area().bottom() - 40 < max(r.bottom() for r in card.regions.values()) <= card._area().bottom() + 1
    view = ImageCanvasView.__new__(ImageCanvasView)
    view.image = QImage(400, 60, QImage.Format.Format_RGB32)
    assert view.wanted_height(340) < 130
    view.image = QImage(300, 900, QImage.Format.Format_RGB32)
    assert view.wanted_height(340) == 245


def test_a_window_that_opens_or_folds_is_never_an_empty_box(app):
    """In a film an opening window stood there for a second as a dark empty box: the computer was busy between its opening and its lines."""
    tokens = themes.resolve("aurelia")
    for name in ("scene-spawn.json", "scene-spawn-map.json"):
        for spec in accept(load(name)).message.windows:
            for motion in (0.0, 0.3, 0.6, 0.8, 1.0):
                frame = widgets.build(spec, tokens, "consilium")
                frame.place(QRect(100, 100, 420, 300))
                frame.content.set_populate(motion)
                frame.set_expand(motion)
                picture = QImage(420, 300, QImage.Format.Format_ARGB32)
                picture.fill(0)
                frame.render(picture)
                wide, tall = frame._open_part() if motion < 1 else (420, 300)
                bright = lambda top, bottom: sum(picture.pixelColor(x, y).lightness() > 90 for y in range(top, bottom) for x in range(6, wide - 6))     # noqa: E731, B023
                assert bright(4, 24) > 20, (spec.component, motion, "has no title")
                if tall > 150:
                    assert bright(30, tall - 4) > 20, (spec.component, motion, "holds nothing")
                assert all(picture.pixelColor(x, y).alpha() == 0 for y in range(tall + 2, 300, 9) for x in range(0, 420, 9)), "nothing hangs out below the box"
                frame.deleteLater()


def test_the_lines_of_a_window_come_with_the_window(hud):
    frame, steps = None, []
    hud.handle(load("scene-spawn-minimal.json"), narrate=False)
    frame = next(iter(next(iter(hud.stories.values())).frames.values()))
    hud.animator._run = lambda key, duration, step, done=None, easing=None: steps.append((key, step, done))
    frame.hide()
    hud.animator.reveal("again", frame, QPointF(0, 0))
    assert not frame.isVisible(), "while its line runs out there is no window yet"
    steps.pop()[2]()
    key, step, _ = steps.pop()
    step(0.7)
    assert frame.isVisible() and frame.expand == 0.7 and frame.content.populate == 0.7 and frame.content.isVisible()


def test_a_newer_version_of_a_window_is_there_before_the_older_goes(hud):
    raw = load("scene-spawn-minimal.json")
    hud.handle(raw, narrate=False)
    held = next(iter(hud.stories.values()))
    window_id, old = next(iter(held.frames.items()))
    old.update_spec = lambda spec: False
    seen = []
    old.hide = lambda: seen.append(held.frames[window_id].isVisible() if held.frames.get(window_id) not in (None, old) else [
        f.isVisible() for f in QApplication.topLevelWidgets() if getattr(f, "window_id", "") == window_id and f is not old and f.isVisible()])
    changed = json.loads(json.dumps(raw))
    changed["windows"][0]["title"] = "Another title"
    hud.handle(changed, narrate=False)
    assert held.frames[window_id] is not old and held.frames[window_id].content.populate == 1.0
    assert seen and seen[0], "the newer one is on the screen when the older one goes"


def test_a_button_does_not_slide_up_when_the_box_over_it_has_less_to_say(app):
    """As it went on Windows: the box at the head of the column had grown, the hand came, the box shrank step by step and then went,
    and the button slid up under the pointer three times."""
    from aurelia.spatial.scene_manager import SceneManager
    from aurelia.spatial.storyteller import Story
    from PySide6.QtCore import QPointF

    class Box:
        side, rank, tall = "", float("inf"), 346
        def wanted(self): return self.tall
        def about(self): return QPointF(300, 300)
        def put(self, rect): pass

    here = [400, 500]
    manager = SceneManager(motion=False, screen=QRect(0, 0, 1024, 768), pointer=lambda: QPoint(*here))
    manager.set_muted(True)
    box = Box()
    manager.guests.append(box)
    found = Story("aurelia-found-77", "A test")
    found.actions("do", "Go further", {"enc": "Encyclopedia", "where_taken": "Where was this taken?"})
    assert manager.handle(found.build(), narrate=False)
    manager.open_all("aurelia-found-77")
    manager.tidy()
    story = manager.stories["aurelia-found-77"]
    frame = story.frames["do"]
    was = frame.geometry()
    assert was.y() > 300
    for point, tall in ((was.center(), 346), (was.center(), 180), (QPoint(400, 500), 180), (was.center(), 166), (was.center(), 0), (QPoint(400, 500), 166), (was.center(), 0)):
        here[:], box.tall = [point.x(), point.y()], tall
        story.under_pointer.clear()                     # Windows has not said so yet
        manager.tidy()
        assert frame.geometry() == was, (tall, frame.geometry())
    manager.shutdown()


def test_a_gap_left_for_what_was_read_is_closed_when_the_pointer_rests_and_not_while_it_travels(app):
    from aurelia.spatial.scene_manager import SceneManager
    from aurelia.spatial.storyteller import Story
    here, line = [870, 60], [(700, 10, 320, 120)]            # a line at the right edge is being read
    manager = SceneManager(motion=False, screen=QRect(0, 0, 1024, 768), pointer=lambda: QPoint(*here))
    manager.set_muted(True)
    manager.room = lambda: (list(line), [])
    found = Story("aurelia-found-77", "A test")
    found.actions("do", "Go further", {"enc": "Encyclopedia"})
    assert manager.handle(found.build(), narrate=False)
    manager.open_all("aurelia-found-77")
    manager.tidy()
    frame = manager.stories["aurelia-found-77"].frames["do"]
    was = frame.geometry()
    assert was.y() > 120
    line.clear()
    for x in (500, 560, 620):                               # the hand sets out for the button
        here[:] = [x, 400]
        manager.tidy()
        assert frame.geometry() == was, x
        manager.tidy()                                      # asked twice in one instant: it does not rest for that
        assert frame.geometry() == was, x
    manager._moved -= 1.0
    manager.tidy()                                          # it rests, and not at the column
    assert frame.geometry().y() < was.y()
    now = frame.geometry()
    for x in (560, 640):                                    # the room about the pointer comes along with the hand: it does not push the window away
        here[:], line[:] = [x, now.center().y()], [(x - 170, now.center().y() - 60, 340, 120)]
        manager.tidy()
        assert frame.geometry() == now, x
    line[:], here[:] = [tuple(now.getRect())], [300, 300]
    manager._set_out -= 1.0                                 # but one that goes on travelling does not go on being in the way of what is read
    manager.tidy()
    assert frame.geometry() != now
    manager.shutdown()
