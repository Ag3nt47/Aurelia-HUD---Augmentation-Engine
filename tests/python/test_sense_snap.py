"""What the reticle locks onto, how hard it holds on, and what it may never see."""

import pytest

from aurelia.sense.privacy import Privacy, redact
from aurelia.sense.profile import PROFILES, choose, pick
from aurelia.sense.snap import Snapper, Target, distance, ladder, merge

WORD = Target("word", (100, 100, 40, 16), "Friday", text="Friday", source="ocr")
LINE = Target("line", (20, 98, 300, 20), "moves to Friday", text="moves to Friday", source="ocr")
BUTTON = Target("control", (400, 90, 80, 30), "Save", role="button", source="access")
WINDOW = Target("window", (0, 0, 900, 600), "notes.txt", source="access")


def test_a_word_wins_over_the_window_it_is_in():
    found = Snapper().see([WINDOW, LINE, WORD, BUTTON], 118, 108, 0)
    assert found.kind == "word" and found.label == "Friday"


def test_the_reticle_reaches_for_a_button_just_beside_it():
    assert Snapper().see([WINDOW, BUTTON], 397, 104, 0).label == "Save"


def test_widening_goes_out_and_narrowing_comes_back():
    snapper = Snapper()
    snapper.see([WINDOW, LINE, WORD], 118, 108, 0)
    assert snapper.climb(1, 118, 108, 10).kind == "line"
    assert snapper.climb(1, 118, 108, 20).kind == "window"
    assert snapper.climb(1, 118, 108, 30).kind == "window"
    assert snapper.climb(-2, 118, 108, 40).kind == "word"


def test_a_pinned_target_stays_when_the_pointer_leaves():
    snapper = Snapper()
    snapper.see([WINDOW, WORD], 118, 108, 0)
    snapper.pin()
    assert snapper.see([WINDOW, BUTTON], 440, 100, 5000).label == "Friday"
    snapper.pin(False)
    assert snapper.see([WINDOW, BUTTON], 440, 100, 9000).label == "Save"


def test_rungs_go_from_small_to_large():
    areas = [rung.area for rung in ladder([WINDOW, WORD, LINE], 118, 108)]
    assert areas == sorted(areas) and len(areas) == 3


def test_the_same_box_seen_twice_is_one_target():
    twin = Target("shape", (401, 91, 79, 29), source="vision")
    assert [t.label for t in merge([BUTTON, twin])] == ["Save"]


def test_distance_is_nothing_inside():
    assert distance((0, 0, 10, 10), 5, 5) == 0 and distance((0, 0, 10, 10), 13, 14) == 5


@pytest.mark.parametrize("memory,cores,name", [(6144, 8, "balanced"), (6144, 4, "balanced"), (3072, 8, "lite"), (None, 2, "lite"), (None, 8, "balanced"), (12288, 16, "full"), (12288, 4, "balanced")])
def test_the_profile_suits_the_computer(memory, cores, name):
    assert choose(memory, cores) == name


def test_a_gtx_1060_loses_no_feature():
    """Lower profiles are slower and use smaller models. None of them has a switch that turns something off."""
    for profile in PROFILES.values():
        assert profile.pointer_hz >= 60 and profile.sense_hz >= 10
        assert profile.chat_model and profile.vision_model and profile.hearing_model


def test_an_unknown_profile_is_an_error():
    with pytest.raises(ValueError):
        pick("turbo")


@pytest.mark.parametrize("secret", ["sk-abc123def456ghi789jkl012mno345", "4111 1111 1111 1111", "password: hunter2hunter2", "ghp_abcdefghijklmnopqrstuvwxyz0123456789"])
def test_secrets_are_taken_out(secret):
    assert secret.split(": ")[-1] not in redact(f"before {secret} after")


def test_ordinary_numbers_stay():
    assert redact("Budget 4,200 of 6,000, order 1234 5678") == "Budget 4,200 of 6,000, order 1234 5678"


def test_private_windows():
    privacy = Privacy(("diary",))
    assert privacy.private("KeePassXC", "Passwords.kdbx") and privacy.private("Notepad", "My Diary.txt")
    assert not privacy.private("gedit", "notes.txt")


def test_shapes_are_found_in_a_picture():
    numpy = pytest.importorskip("numpy")
    pytest.importorskip("cv2")
    from aurelia.sense.shapes import find_shapes
    picture = numpy.full((200, 300, 3), 240, numpy.uint8)
    picture[60:120, 80:200] = (40, 90, 200)
    boxes = [target.rect for target in find_shapes(picture, (1000, 500))]
    assert any(abs(x - 1080) < 5 and abs(y - 560) < 5 and abs(w - 120) < 8 and abs(h - 60) < 8 for x, y, w, h in boxes)


def test_a_word_is_cut_where_a_person_would_cut_it():
    from aurelia.sense.elements import word_at
    line = "Hotel budget: $1,200. (see https://example.com/a?b=1)"
    cut = lambda text: (lambda span: line[slice(*span)] if span else None)(word_at(line, line.index(text)))
    assert [cut(t) for t in ("budget", "1,2", "see", "example")] == ["budget", "$1,200", "see", "https://example.com/a?b=1"]
    assert word_at(line, 5) is None and word_at("x" * 80, 3) is None and word_at("", 0) is None


def test_a_shape_seen_in_the_picture_gives_no_name_to_a_field():
    from aurelia.sense.snap import merge
    field = Target("field", (10, 10, 200, 24), "", role="edit", source="access", exact=True)
    kept = merge([field, Target("shape", (10, 10, 200, 24), "circle", role="circle", source="vision")])
    assert [t.label for t in kept] == [""]


def test_a_photo_that_fills_its_window_is_a_photo():
    from aurelia.sense.snap import Snapper, Target
    window = Target("window", (300, 80, 1024, 683), label="photo.jpg", source="access")
    photo = Target("image", (300, 80, 1024, 683), source="vision")
    snapper = Snapper()
    snapper.see([window], 800, 420, 0)
    snapper.see([window], 800, 420, 500)
    assert snapper.locked and snapper.current.kind == "window"
    snapper.see([window, photo], 800, 420, 600)
    assert snapper.current.kind == "image" and [r.kind for r in snapper.rungs] == ["window", "image"]
