import json
from datetime import datetime, time

from aurelia.spatial.briefing import BriefingPolicy, describe, reading_ms, recap, script_for
from aurelia.spatial.journal import Entry, Journal
from aurelia.spatial.layout import size_for
from aurelia.spatial.rails import Piece, arrange
from aurelia.spatial.schema import accept
from aurelia.spatial import themes
from conftest import FIXTURES

load = lambda name: json.loads((FIXTURES / name).read_text(encoding="utf-8"))
scene = lambda name: accept(load(name)).message


def test_a_providers_own_beats_are_used_as_sent():
    beats = script_for(scene("scene-spawn.json"))
    assert [beat.id for beat in beats] == ["b1", "b2", "b3", "b4"]
    assert (beats[0].window, beats[0].focus_key) == ("win_metric", "09:10")


def test_a_scene_without_beats_is_still_told_in_order():
    raw = load("scene-spawn.json")
    del raw["briefing"]
    beats = script_for(accept(raw).message)
    said = [beat.say for beat in beats]
    assert said[0] == "Latency spike on the edge gateway."
    # The chart beat points at the widest gap between the two traces.
    assert said[1] == "Latency Delta: Live is 52 ms at 09:15, against 12 ms for Prev 7d. That is over the limit of 40 ms."
    assert (beats[1].window, beats[1].focus_key) == ("win_metric", "09:15")
    assert said[2] == "Related Events: 2 events, from Deploy v2.4.1 at 09:10 to Port 443 spike at 09:12."
    assert said[3] == "Suspect change: commit_8a3f, Deploy v2.4.1."
    assert said[4] == "Roll the deploy back? Propose rollback or Keep watching."
    # Then what ties the windows together, pointing at the linked element.
    assert said[5] == "09:10 in Latency Delta lines up with Deploy v2.4.1, a possible cause."
    assert (beats[5].window, beats[5].focus_key) == ("win_metric", "09:10")
    assert said[6] == "Deploy v2.4.1 and Suspect change are the same thing."
    assert len({beat.id for beat in beats}) == len(beats)


def test_other_components_have_a_sentence_too():
    said = [beat.say for beat in script_for(scene("scene-spawn-map.json"))]
    assert said == ["Affected sites: 2 places in Front Range, Denver POP first.",
                    "Status board: Status board with the Denver row marked red."]
    said = [beat.say for beat in script_for(scene("scene-spawn-minimal.json"))]
    assert said == ["Plan A against plan B: 2 of 3 rows differ between A and B, starting with Monthly cost."]
    assert [beat.say for beat in script_for(scene("scene-spawn-triage.json"))] == [
        "Latency is up three times on the edge gateway. Checking recent deploys."]


def test_a_storyline_that_follows_an_earlier_one_says_so():
    earlier = Entry("story_9042", "Latency spike", "consilium", 1.0, 2.0, "Spike traced to Deploy v2.4.1 — rolled back", "agent")
    beats = script_for(scene("scene-spawn.json"), earlier)
    assert beats[0].say == "Following up on Spike traced to Deploy v2.4.1 — rolled back." and beats[1].id == "b1"


def test_describe_names_elements_the_way_a_person_would():
    story = scene("scene-spawn.json")
    assert describe(story.window("win_events"), "ev_2") == "Port 443 spike"
    assert describe(story.window("win_commit"), "pool") == "Connection pool of commit_8a3f"
    assert describe(story.window("win_commit"), "*") == "Suspect change"


def test_policy_decides_whether_to_speak_show_or_hold():
    noon, night = datetime(2026, 12, 24, 12, 0), datetime(2026, 12, 24, 23, 30)
    assert BriefingPolicy().mode(noon) == "full"
    assert BriefingPolicy().mode(noon, wants_voice=False) == "silent"
    assert BriefingPolicy(muted=True).mode(noon) == "silent"
    quiet = BriefingPolicy(quiet_from=time(22, 0), quiet_to=time(7, 0))
    assert quiet.mode(night) == "held" and quiet.mode(datetime(2026, 12, 25, 6, 59)) == "held"
    assert quiet.mode(noon) == "full" and quiet.mode(datetime(2026, 12, 25, 7, 0)) == "full"
    snoozed = BriefingPolicy()
    snoozed.snooze(noon, 30)
    assert snoozed.mode(noon) == "held" and snoozed.mode(datetime(2026, 12, 24, 12, 31)) == "full"
    # Mute never overrides quiet hours into showing something.
    assert BriefingPolicy(muted=True, quiet_from=time(22, 0), quiet_to=time(7, 0)).mode(night) == "held"


def test_reading_time_has_a_floor():
    assert reading_ms("Hi.") == 1600 and reading_ms("x" * 100) == 6200


def test_journal_keeps_how_each_storyline_ended(tmp_path):
    journal = Journal(tmp_path / "storylines.jsonl")
    journal.opened("story_9042", "Latency spike", "consilium", now=100.0)
    journal.opened("outage-7", "Outage", "consilium", now=110.0)
    journal.resolved("story_9042", "Rolled back", "agent", now=200.0)
    again = Journal(tmp_path / "storylines.jsonl")
    assert again.earlier("story_9042").summary == "Rolled back"
    assert again.earlier("other", "Latency spike").storyline_id == "story_9042"
    assert again.earlier("outage-7") is None  # still open
    assert recap(again.since(0), ["Outage"]) == ["2 storylines so far.", "Latency spike: Rolled back.", "Still open: Outage."]
    # The same id opened again is a new chapter, not an edit of the resolved one.
    again.opened("story_9042", "Latency spike", "consilium", now=300.0)
    assert len(again.since(0)) == 3
    again.clear()
    assert Journal(tmp_path / "storylines.jsonl").since(0) == []
    assert recap([], []) == ["Nothing to report. No storylines have been opened."]


def test_journal_survives_a_damaged_file_and_can_be_switched_off(tmp_path):
    path = tmp_path / "storylines.jsonl"
    path.write_text('{"storyline_id":"a","title":"A","provider":"p","opened_at":1}\nnot json\n{"bad":1}\n', encoding="utf-8")
    assert [entry.storyline_id for entry in Journal(path).since(0)] == ["a"]
    off = Journal(tmp_path / "none.jsonl", enabled=False)
    off.opened("a", "A", "p")
    assert not (tmp_path / "none.jsonl").exists()


def overlap(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


WISH = {"primary_left": "left", "secondary_right": "right"}


def test_windows_sit_around_the_anchor_without_covering_it_or_each_other():
    screen, anchor = (0, 0, 1920, 1080), (960, 540)
    story = scene("scene-spawn.json")
    placed = arrange(screen, [Piece(w.id, size_for(w.component, 2)[1], wish=WISH.get(w.slot, "")) for w in story.windows])
    rects = [spot.rect for spot in placed.values()]
    assert len(rects) == len(story.windows)
    assert placed["win_metric"].rect[0] + placed["win_metric"].rect[2] < anchor[0] < placed["win_events"].rect[0]
    for index, rect in enumerate(rects):
        assert rect[0] >= 0 and rect[1] >= 0 and rect[0] + rect[2] <= 1920 and rect[1] + rect[3] <= 1080
        assert not (rect[0] <= anchor[0] <= rect[0] + rect[2])
        assert not any(overlap(rect, other) for other in rects[index + 1:])


def test_placement_avoids_windows_already_open_and_stays_on_a_small_screen():
    first = arrange((0, 0, 1920, 1080), [Piece("a", 280, wish="left")])["a"]
    second = arrange((0, 0, 1920, 1080), [Piece("b", 280, wish="left")], keep=[first.rect])["b"]
    assert not overlap(first.rect, second.rect)
    crowded = arrange((0, 0, 800, 600), [Piece(str(i), 280) for i in range(12)])
    for rect in (spot.rect for spot in crowded.values()):
        assert rect[0] >= 0 and rect[1] >= 0 and rect[0] + rect[2] <= 800 and rect[1] + rect[3] <= 600
    assert len(crowded) == 12
    assert arrange((1920, 0, 1280, 1024), [Piece("a", 200, wish="right")])["a"].rect[0] >= 1920


def test_themes_are_complete_and_extendable(tmp_path):
    keys = set(themes.AURELIA)
    for name in themes.THEMES:
        tokens = themes.resolve(name)
        assert set(tokens) >= keys - {"radius"} and set(tokens["severity"]) == {"neutral", "info", "warning", "critical"}
    custom = themes.resolve({"extends": "glass", "accent": "#123456", "severity": {"critical": "#ff0000"}, "made_up": 1})
    assert custom["accent"] == "#123456" and custom["severity"]["critical"] == "#ff0000" and custom["severity"]["info"] == "#ffffff"
    assert "made_up" not in custom
    token_file = tmp_path / "mine.json"
    token_file.write_text(json.dumps({"extends": "retro84", "chamfer": 2}), encoding="utf-8")
    assert themes.resolve(str(token_file))["chamfer"] == 2
    assert themes.link_color(themes.AURELIA, "CAUSAL_SUSPECT") == "#ffb000"
    assert themes.link_color(themes.AURELIA, "SOMETHING_NEW") == themes.AURELIA["link"]["default"]


def test_voice_off_without_beats_still_gets_a_written_telling():
    """A provider that speaks for itself asks for captions only and leaves the wording to the HUD."""
    scene = accept(load("scene-spawn-captions-only.json")).message
    assert scene.briefing.voice == "off" and scene.briefing.beats == []
    beats = script_for(scene)
    assert beats and beats[-1].window == "ab" and beats[-1].focus_key == "cost"
    assert BriefingPolicy().mode(datetime(2026, 12, 24, 12, 0), wants_voice=False) == "silent"
