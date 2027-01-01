"""A flag is named only when it is that one. They are drawn here, hung in folds, shaded and made small."""

import numpy as np
import pytest

from aurelia.mind import flags

cv2 = pytest.importorskip("cv2")
INK = {"r": (38, 17, 206), "w": (250, 250, 250), "b": (120, 40, 0), "g": (61, 140, 0), "y": (0, 209, 255), "k": (15, 15, 15), "s": (150, 90, 0)}        # blue, green, red


def bands(inks, upright=False):
    flag = np.repeat(np.repeat(np.array([[INK[c] for c in inks]], np.uint8), 240, 0), 360 // len(inks), 1)
    return flag if upright else cv2.resize(cv2.rotate(flag, cv2.ROTATE_90_CLOCKWISE), (360, 240), interpolation=cv2.INTER_NEAREST)


def cloth(ink):
    return np.full((240, 360, 3), INK[ink], np.uint8)


def nordic(field, cross):
    flag = cloth(field)
    flag[96:144], flag[:, 112:160] = INK[cross], INK[cross]
    return flag


def japan():
    return cv2.circle(cloth("w"), (180, 120), 72, INK["r"], -1)


def brazil():
    flag = cv2.fillPoly(cloth("g"), [np.array([[30, 120], [180, 20], [330, 120], [180, 220]])], INK["y"])
    return cv2.circle(flag, (180, 120), 60, INK["b"], -1)


def hung(flag, seed=1, wide=150, folds=1.4, deep=9.0, behind=False):
    """As it hangs in the wind before a grey wall: in waves that are light and dark, a little askew, with the noise of a camera."""
    chance = np.random.default_rng(seed)
    down, across = np.mgrid[0:200, 0:240].astype(np.float32)
    u = (across - 45) / wide
    v = (down - 50 - deep * np.sin(2 * np.pi * folds * u + 1) - 12 * (u - 0.5)) / (wide / 1.5)
    there = (u >= 0) & (u <= 1) & (v >= 0) & (v <= 1)
    seen = cv2.remap(flag[:, ::-1] if behind else flag, u * 359, v * 239, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
    seen = (seen * 0.85 + 18) * (1 + 0.16 * np.cos(2 * np.pi * folds * u + 1))[..., None]
    out = np.where(there[..., None], seen, 128.0) + chance.normal(0, 5, (200, 240, 3))
    ys, xs = np.nonzero(there)
    return out.clip(0, 255).astype(np.uint8), (int(xs.min()), int(ys.min()), int(np.ptp(xs)), int(np.ptp(ys)))


class Recogniser:
    """Sees in any picture the flag it was told."""

    def __init__(self, *codes):
        names, table, many = flags._said()
        look = sum(table[names.index(code)] * share for code, share in codes) - table[:many].mean(0)
        self.look = 0.16 * look / float(table[names.index(codes[0][0])] @ look)
        self.looks = 0

    def numbers(self, picture):
        self.looks += 1
        return self.look


@pytest.mark.parametrize("code, flag", [("FR", bands("bwr", True)), ("SE", nordic("s", "y")), ("JP", japan()), ("BR", brazil()), ("DE", bands("kry")), ("IT", bands("gwr", True))])
@pytest.mark.parametrize("behind", [False, True])
def test_a_flag_in_folds_is_its_own_countrys(code, flag, behind):
    picture, box = hung(flag, behind=behind)
    found = flags.find(picture, [(*box, 0.6)])
    assert [one.code for one in found] == [code] and found[0].sure and found[0].country == code


def test_two_countries_with_one_cloth_are_told_apart_only_by_where_it_hangs():
    picture, box = hung(bands("byr", True))
    (found,) = flags.find(picture, [(*box, 0.6)])
    assert not found.sure and {"Chad", "Romania"} <= set(found.like) and found.said.startswith("a flag, ")
    (found,) = flags.find(picture, [(*box, 0.6)], country="RO")
    assert found.code == "RO" and found.said == "flag of Romania"
    (found,) = flags.find(picture, [(*box, 0.6)], country="FR")
    assert not found.sure


@pytest.mark.parametrize("ink", "rgbwk")
def test_a_cloth_of_one_colour_is_no_countrys(ink):
    picture, box = hung(cloth(ink))
    assert flags.find(picture, [(*box, 0.3)]) == []
    (found,) = flags.find(picture, [(*box, 0.7)])          # the finder is sure that it is one: a flag, and no more
    assert found.code == "" and found.said == "a flag"


def test_noise_and_specks_are_nobodys():
    noise = np.random.default_rng(2).integers(0, 255, (120, 160, 3), np.uint8)
    assert flags.find(noise, [(10, 10, 100, 70, 0.3), (5, 5, 9, 6, 0.4)]) == []
    assert flags.find(noise, [(150, 110, 60, 60, 0.05), (-20, -20, 22, 22, 0.9)]) == []


def test_it_takes_what_the_finder_gives_and_each_flag_once():
    from aurelia.mind.nets import Seen
    picture, (x, y, w, h) = hung(japan())
    found = flags.find(picture, [Seen("Flag", 0.6, (x, y, w, h)), Seen("Flag", 0.3, (x + 4, y + 4, w - 9, h - 9)), Seen("Person", 0.9, (x, y, w, h))])
    assert [one.code for one in found] == ["JP"] and found[0].box == (x, y, w, h)


def test_the_recogniser_names_what_its_folds_hide_but_not_against_the_colours():
    rag = np.zeros((90, 140, 3), np.uint8)
    rag[:, :] = INK["g"]
    rag[30:70, 30:90], rag[40:60, 50:72] = INK["y"], INK["b"]
    assert flags.name(rag, Recogniser(("BR", 1.0)))[0] == "BR"
    assert flags.name(japan(), Recogniser(("SE", 1.0)))[0] != "SE"


def test_nobody_looks_further_when_neither_sees_a_flag():
    class Blind(Recogniser):
        def numbers(self, picture):
            self.looks += 1
            return self.look * 0.1
    blind = Blind(("JP", 1.0))
    picture, box = hung(japan())
    assert flags.find(picture, [(*box, 0.2)], eyes=blind) == [] and blind.looks == 1


def test_a_flag_on_an_engine_is_looked_for_from_close_by():
    from aurelia.mind.nets import Seen
    picture, box = hung(brazil())
    street = np.full((500, 700, 3), 120, np.uint8)
    street[200:400, 300:540] = picture

    class Finder:
        def things(self, given, least, soon=False):
            return [Seen("Flag", 0.3, box)] if given.shape[0] < 500 else [Seen("Train", 0.9, (300, 200, 240, 200))]
    assert flags.look(Finder(), street) == []
    (found,) = flags.look(Finder(), street, [(300, 200, 240, 200)])
    assert found.code == "BR" and found.box == (300 + box[0], 200 + box[1], box[2], box[3])


def test_each_flag_has_a_name_and_the_table_is_small():
    from aurelia.mind.places import DATA
    assert len(flags.drawn()) > 200 and all(flags.name_of(code) not in ("", code) for code in flags.drawn())
    assert (DATA / "flags.npz").stat().st_size < 300_000
