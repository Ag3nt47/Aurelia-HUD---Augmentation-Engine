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
        assert all(spot.rect[0] + spot.rect[2] <= third or spot.rect[0] >= screen[2] - third for spot in spots if screen[2] >= 1366)
