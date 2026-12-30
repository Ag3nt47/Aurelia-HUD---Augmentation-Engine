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


def test_a_moon_in_a_black_sky_is_a_photo_and_a_drawing_is_not():
    import numpy as np
    from aurelia.sense.shapes import like_a_photo
    y, x = np.mgrid[0:600, 0:800]
    away = np.hypot(x - 420, y - 300)
    rough = np.random.default_rng(3).normal(0, 2, (600, 800))
    moon = np.clip(np.where(away < 180, 150 + 40 * np.sin(x / 37) * np.cos(y / 29) + rough, 4), 0, 255).astype(np.uint8)
    assert like_a_photo(np.dstack([moon] * 3))
    flat = np.where(away < 180, 190, 4).astype(np.uint8)
    assert not like_a_photo(np.dstack([flat] * 3))
    text = np.full((600, 800), 255, np.uint8)
    text[::14, 20:700:3] = 40
    assert not like_a_photo(np.dstack([text] * 3))


def test_what_she_draws_beside_a_photo_does_not_widen_it():
    import numpy as np
    from aurelia.sense.shapes import photo_at
    screen = np.full((900, 1600, 3), 20, np.uint8)
    screen[100:780, 300:1300] = np.random.default_rng(1).integers(0, 255, (680, 1000, 3), np.uint8)
    screen[300:500, 110:300] = 90                   # one of hers, as it was seen there before
    assert photo_at(screen, (0, 0), 800, 400).rect[0] < 200
    x, y, w, h = photo_at(screen, (0, 0), 800, 400, [(110, 300, 190, 200), (720, 320, 160, 160)]).rect    # and the reticle itself
    assert abs(x - 300) < 14 and abs(w - 1000) < 24 and abs(y - 100) < 14


def test_a_column_of_her_windows_right_beside_a_photo_is_no_part_of_it():
    """A photo at the left edge, both her columns to its right, the nearer one taller than the photo and a few pixels
    from it. Nothing of the photo is seen beyond that column, so the photo ended before it."""
    import numpy as np
    from aurelia.sense.shapes import photo_at
    screen = np.zeros((1080, 1920, 3), np.uint8)
    screen[107:809, 40:1160] = np.random.default_rng(4).integers(0, 255, (702, 1120, 3), np.uint8)
    hers = [(1171, 20, 356, 900), (1550, 20, 356, 700)]
    for x, y, w, h in hers:
        screen[y:y + h, x:x + w] = 34               # as her windows are seen there
    x, y, w, h = photo_at(screen, (0, 0), 712, 388, hers).rect
    assert abs(x - 40) < 9 and abs(y - 107) < 9 and abs(x + w - 1160) < 9 and abs(y + h - 809) < 9, (x, y, w, h)
    # One of hers that lies over the middle of a photo hides a part of it and no more: the photo goes on beyond it.
    screen[:] = 0
    screen[107:809, 40:1900] = np.random.default_rng(5).integers(0, 255, (702, 1860, 3), np.uint8)
    screen[20:920, 1171:1527] = 34
    x, y, w, h = photo_at(screen, (0, 0), 712, 388, hers[:1]).rect
    assert abs(x - 40) < 9 and abs(y - 107) < 9 and abs(x + w - 1900) < 9 and abs(y + h - 809) < 9, (x, y, w, h)
    # And one that hides where a photo ends: the photo is taken as far as it is seen.
    screen[:] = 0
    screen[107:809, 40:1300] = np.random.default_rng(6).integers(0, 255, (702, 1260, 3), np.uint8)
    screen[20:920, 1171:1527] = 34
    x, y, w, h = photo_at(screen, (0, 0), 712, 388, hers[:1]).rect
    assert abs(x - 40) < 9 and abs(x + w - 1171) < 9 and abs(y + h - 809) < 9, (x, y, w, h)


def test_a_pointer_at_rest_on_a_picture_keeps_the_picture():
    snapper = Snapper()
    photo, outline = Target("image", (0, 0, 900, 600), "photo"), Target("shape", (300, 200, 200, 120), "square")
    for at in (0, 100, 200):
        snapper.see([photo], 400, 250, at)
    assert snapper.locked
    assert snapper.see([photo, outline], 401, 251, 300).kind == "image"
    found = Target("image", (380, 230, 60, 50), "wheel", extra={"detail": 0})
    assert snapper.see([photo, outline, found], 401, 251, 400) is found      # one of the things she found in it is meant
    snapper.see([photo], 401, 251, 500)
    assert snapper.see([photo, outline], 330, 215, 600).kind == "shape"      # and one that goes to the outline means that
