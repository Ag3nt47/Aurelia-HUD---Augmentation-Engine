"""Her windows stand at the edges, and what is looked at stays free."""
import random

from aurelia.spatial import rails

SCREEN = (0, 0, 1920, 1040)


def test_a_column_is_as_narrow_as_leaves_the_picture_free():
    photo = (410, 160, 1100, 680)
    wide = rails.fitting(SCREEN, [(photo, 1.0), ((800, 400, 300, 220), 6.0)])
    pieces = [rails.Piece(n, 280) for n in range(6)]
    spots = rails.arrange(SCREEN, pieces, subject=[(photo, 1.0)], wide=wide)
    assert len(spots) == 6 and wide >= rails.SLIM and not any(rails.shared(spot.rect, photo) for spot in spots.values())


def test_a_picture_over_the_whole_screen_gets_slim_columns_and_a_free_middle():
    wide = rails.fitting(SCREEN, [(SCREEN, 1.0)])
    spots = rails.arrange(SCREEN, [rails.Piece(n, 400) for n in range(9)], subject=[(SCREEN, 1.0)], wide=wide)
    assert wide == rails.SLIM and all(spot.rect[0] + spot.rect[2] <= 14 + wide or spot.rect[0] >= 1920 - 14 - wide for spot in spots.values())


def test_with_nothing_looked_at_it_is_a_quarter_of_the_screen():
    assert rails.fitting(SCREEN, []) == 470 and rails.fitting((0, 0, 1366, 728), []) == rails.SLIM + 2 and rails.fitting((0, 0, 800, 600), []) == 280


def test_nothing_ever_lies_over_another_or_over_the_middle():
    dice = random.Random(5)
    for _ in range(400):
        screen = (0, 0, dice.choice((1280, 1366, 1600, 1920, 2560, 3840)), dice.choice((720, 768, 900, 1080, 1440, 2160)))
        box = (dice.randrange(0, screen[2] // 2), dice.randrange(0, screen[3] // 2), dice.randrange(200, screen[2] // 2), dice.randrange(200, screen[3] // 2))
        subject, keep = [(box, 1.0)], [(screen[2] // 2 - 300, screen[3] - 90, 600, 80)]
        pieces = [rails.Piece(n, dice.randrange(60, 460), rank=(n,)) for n in range(dice.randrange(1, 12))]
        spots = list(rails.arrange(screen, pieces, keep, subject, rails.fitting(screen, subject)).values())
        assert not any(rails.shared(a.rect, b.rect) for i, a in enumerate(spots) for b in spots[:i]) and not any(rails.shared(spot.rect, keep[0]) for spot in spots)
        third = screen[2] * 0.3
        if rails.aside(screen, subject):        # both columns beside a picture that lies against one edge: off it, whatever part of the screen that is
            assert not any(rails.shared(spot.rect, box) for spot in spots)
        else:
            assert all(spot.rect[0] + spot.rect[2] <= third or spot.rect[0] >= screen[2] - third for spot in spots if screen[2] >= 1366)


def test_beside_a_picture_that_lies_against_one_edge_both_columns_stand_on_the_free_side():
    """A photo on the left of a page, the rest of the page empty: a column at the left edge would lie on the photo. Both
    stand to its right, the one called left still left of the other, and all eight windows are whole."""
    photo = (16, 104, 1144, 832)
    wide = rails.fitting(SCREEN, [(photo, 1.0)])
    spots = rails.arrange(SCREEN, [rails.Piece(n, 230, wish="left" if n % 2 else "right") for n in range(8)], subject=[(photo, 1.0)], wide=wide)
    assert rails.aside(SCREEN, [(photo, 1.0)]) == ("right", wide) and wide >= rails.SLIM
    assert len(spots) == 8 and not any(rails.shared(spot.rect, photo) for spot in spots.values()) and not any(spot.rolled for spot in spots.values())
    lefts = {spot.side: spot.rect[0] for spot in spots.values()}
    assert set(lefts) == {"left", "right"} and photo[0] + photo[2] < lefts["left"] < lefts["right"]
    mirrored = (1920 - 16 - 1144, 104, 1144, 832)          # and the same against the right edge
    spots = rails.arrange(SCREEN, [rails.Piece(n, 230) for n in range(8)], subject=[(mirrored, 1.0)], wide=rails.fitting(SCREEN, [(mirrored, 1.0)]))
    assert len(spots) == 8 and not any(rails.shared(spot.rect, mirrored) for spot in spots.values())


def test_a_picture_in_the_middle_keeps_one_column_at_each_edge():
    photo = (410, 160, 1100, 680)
    assert rails.aside(SCREEN, [(photo, 1.0)]) is None and rails.aside(SCREEN, [(SCREEN, 1.0)]) is None and rails.aside(SCREEN, []) is None
    assert rails.columns(SCREEN, [(photo, 1.0)], 386) == {side: rails.strip(SCREEN, side, 386) for side in ("left", "right")}


def test_a_list_gives_way_before_a_window_is_rolled_up():
    screen = (0, 0, 1600, 900)
    windows = [rails.Piece("map", 245, wish="left", rank=(True, 1), firm=True, top=True), *(rails.Piece(name, tall, wish="left", rank=(False, tall), firm=True) for name, tall in (("place", 150), ("news", 180)))]
    seen = rails.Piece("seen", 310, wish="left", rank=(9,), held=True, firm=True, shorter=(236, 190, 144))
    video = rails.Piece("video", 150, wish="left", rank=(9,), held=True, firm=True, shorter=(76,))
    spots = rails.arrange(screen, [seen, *windows, video])
    assert {spot.side for spot in spots.values()} == {"left"}
    assert not any(spot.rolled for spot in spots.values())
    assert min(spots, key=lambda key: spots[key].rect[1]) == "map"              # whoever came before it in the list
    assert spots["seen"].rect[3] in (144, 190) and spots["video"].rect[3] == 76, "each has at least its least"
    alone = rails.arrange(screen, [seen, video])
    assert alone["seen"].rect[3] == 310 and alone["video"].rect[3] == 150       # with room for all of it, it has all of it


def test_the_map_goes_back_to_the_left_over_a_video():
    """In a night market a sign came by at the left edge: the map dodged to the right, and stayed there for good."""
    from aurelia.spatial import rails
    screen, video = (0, 0, 1920, 1080), [((0, 0, 1920, 1080), 1.0)]
    pieces = [rails.Piece("map", 245, wish="left", rank=(True, 1), firm=True, top=True), rails.Piece("sign", 300, wish="right", firm=True)]
    spots = rails.arrange(screen, pieces, (), video)
    assert spots["map"].side == "left" and spots["sign"].side == "right"
