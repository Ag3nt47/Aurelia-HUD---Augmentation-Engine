"""The deep dive: details, numbers, the spot under the pointer, and what she can add to herself."""

import time
from datetime import date

import numpy as np
import pytest

from aurelia.mind import abilities as catalogue
from aurelia.mind.abilities import CATALOGUE, Abilities
from aurelia.mind.atlas import Atlas, _turns
from aurelia.mind.clearing import clear, vote
from aurelia.mind.commands import understand
from aurelia.mind.dive import Detail, Diver, View, day_in, years_made
from aurelia.mind.eyes import Eyes, Guess, Sight
from aurelia.mind.lookup import Found
from aurelia.mind.nets import Seen, Written
from aurelia.mind.scholar import Look
from aurelia.sense.snap import Target

PHOTO = np.random.default_rng(1).integers(0, 255, (600, 800, 3), np.uint8)


class Nets:
    def __init__(self, things=(), writing=(), lines=(("AB12 CDE", 0.95),)):
        self.given, self.written, self.lines, self.n = list(things), list(writing), list(lines), 0

    def things(self, picture, least=0.4):
        return self.given

    def writing(self, picture, least=0.5, longest=1280):
        return self.written

    def seek(self, picture, names, least=0.27, most=12):
        return []

    def line(self, strip, turned=True):
        self.n += 1
        return self.lines[(self.n - 1) % len(self.lines)]

    def sharpen(self, picture):
        return picture

    def rest(self, after_s=None):
        pass


class Has(Abilities):
    def __init__(self, *keys):
        super().__init__(allowed=lambda: False)
        self.keys = set(keys)

    def has(self, key):
        return key in self.keys


class FakeLookup:
    asked = []

    def aircraft(self, number):
        self.asked.append(number)
        return Found(number, facts={"Owner": "KLM", "Type": "Boeing 787"}, text="x")

    def pictures(self, *a):
        return []

    def about(self, name, sort="", news=True):
        return Found(name, title="Kastoria", text="A town in the north of Greece.", facts={"Country": "Greece"}, spots=[{"lat": 40.5, "lon": 21.3}])

    def car_safety(self, make, model, year):
        return {"Recalls": f"none on file for the {year} model"}


class Scholar:
    """Only what the diver asks of it."""

    online, look = True, None

    def __init__(self, tmp_path, names=("hat", "thing", 0.15)):
        self.told, self.kept, self.lookup, self.point = [], [], FakeLookup(), (-1, -1, 0.0)
        self.lookup.asked = []
        self.eyes = Eyes(where=tmp_path)
        self.eyes.see = lambda picture: Sight([Guess(*names)], np.zeros(768, np.float32), "sure")
        self.eyes.numbers = lambda picture: np.zeros(768, np.float32)
        self.eyes.notice = lambda numbers, *aspects, least=1.3: {"setting": "savanna", "weather": "indoors"} if "setting" in aspects else {}
        outer = self

        class Rec:
            def add(self, kind, **more):
                outer.kept.append((kind, more))
                return "r"
        self.record = Rec()

    def _tell(self, what, data):
        self.told.append((what, data))

    def _still(self, look):
        return True

    def _wait(self, look, seconds):
        return True

    def _nap(self, seconds):
        pass


def made(tmp_path, nets, keys=("finder", "reader", "sharpener"), name="cyclist", sort="scene", **more):
    owner = Scholar(tmp_path, **more)
    look = Look(Target("image", (100, 50, 800, 600)), ("k",), time.monotonic() - 60, about="picture", name=name, sort=sort, sure="sure")
    look.picture, look.sight = PHOTO, Sight([Guess(name, sort, 0.15)], np.zeros(768, np.float32), "sure")

    def view(rect, longest):
        x, y, w, h = (round(v) for v in rect)
        return View(PHOTO[y - 50:y - 50 + h, x - 100:x - 100 + w], x, y, 1.0)
    return Diver(owner, Has(*keys), nets, view), owner, look


def test_details_are_named_and_known_to_the_reticle(tmp_path):
    diver, owner, look = made(tmp_path, Nets([Seen("Hat", 0.7, (200, 100, 120, 90)), Seen("Person", 0.9, (150, 90, 300, 480))]))
    diver.dive(look)
    hat = next(d for d in look.details if d.name == "hat")
    assert hat.rect == (300, 150, 120, 90) and hat.chance > 80        # where it is on the screen
    assert look.deeper["People"] == "one" and not any("erson" in d.name for d in look.details)
    assert look.deeper["Where"].startswith("savanna") and "Weather" not in look.deeper       # indoors in the savanna: neither is believed
    assert look.settled


def test_the_hat_under_the_pointer_is_looked_at_by_itself(tmp_path):
    diver, owner, look = made(tmp_path, Nets([Seen("Hat", 0.7, (180, 120, 60, 50))]))
    owner.point = (100 + 380, 50 + 270, time.monotonic() - 2)         # rests on one spot of the locked picture
    found = diver.pointed(look)
    assert found and found.name == "hat" and found.how == "pointed" and found in look.details
    assert found.rect[0] <= 480 < found.rect[0] + found.rect[2] and found.rect[1] <= 320 < found.rect[1] + found.rect[3]
    assert diver.pointed(look) is None                                  # the same spot once
    assert ("pointed", "hat") in [(k, m.get("name")) for k, m in owner.kept]


def test_a_pointer_on_its_way_means_no_spot(tmp_path):
    diver, owner, look = made(tmp_path, Nets([Seen("Hat", 0.7, (180, 120, 60, 50))]))
    owner.point = (480, 320, time.monotonic())
    assert diver.pointed(look) is None and not look.spots
    owner.point = (20, 20, time.monotonic() - 5)                        # beside the picture
    assert diver.pointed(look) is None


def test_a_face_under_the_pointer_gets_no_name(tmp_path):
    diver, owner, look = made(tmp_path, Nets([Seen("Person", 0.9, (100, 60, 200, 200))]), names=("person", "scene", 0.2))
    owner.point = (480, 320, time.monotonic() - 2)
    assert diver.pointed(look) is None and not look.details


def test_a_tail_number_is_followed_and_a_number_plate_is_not(tmp_path):
    sharp = [Written("PH-KZR", 0.99, (400, 300), (140, 40), 0.0)]
    diver, owner, look = made(tmp_path, Nets(writing=sharp), name="airliner", sort="vehicle")
    monkey = PHOTO.copy()
    diver._lettering(look, View(monkey, 100, 50, 1.0))
    assert owner.lookup.asked == ["PH-KZR"] and look.deeper["Owner"] == "KLM"
    diver, owner, look = made(tmp_path, Nets(writing=[Written("BMT214A", 0.99, (400, 300), (150, 40), 0.0)]), name="Aston Martin DB5", sort="car")
    diver._lettering(look, View(monkey, 100, 50, 1.0))
    assert look.deeper["Number plate"] == "BMT214A" and owner.lookup.asked == [] and "Owner" not in look.deeper
    plate = next(d for d in look.details if d.how == "lettering")
    assert plate.rows["Read"] == "BMT214A" and "private" in plate.rows["Whose it is"]       # in the slot where the drawing looks for it


def test_signs_in_a_photo_are_things_to_lock_on_to(tmp_path):
    from aurelia.mind import signs
    read = [Written("Kastoria", 0.97, (400, 200), (140, 40), 0.0), Written("Germas", 0.97, (400, 260), (120, 40), 0.0), Written("500m", 0.99, (400, 330), (80, 40), 0.0)]
    diver, owner, look = made(tmp_path, Nets(writing=read), name="highway", sort="place")
    diver._lettering(look, View(PHOTO, 100, 50, 1.0))
    boards = [d for d in look.details if d.sort == "sign"]
    # Two towns and a distance on one sign are one thing, and one message.
    assert [(d.name, d.rows["Leads to"], d.rows["Still to go"]) for d in boards] == [("Road sign “Kastoria, Germas, 500m”", "Kastoria", "500m")]
    assert all(isinstance(d.rows, dict) and isinstance(d.links, list) and len(d.rect) == 4 for d in boards)
    assert signs.said([signs.read("KNOLL DRIVE")]) == "The sign says Knoll Drive. That is the name of the street."
    assert signs.said([signs.Sign(signs.ROAD, "Kastoria", {"Leads to": "Kastoria"}), signs.Sign(signs.ROAD, "Germas 12 km", {"Leads to": "Germas", "Still to go": "12 km"})]) == "This way leads to Kastoria and Germas, 12 km from here."
    assert signs.plate_said("LL04 LNW") == "The number plate is from the United Kingdom and says it was first registered in March to August 2004. Whose car it is stays private."
    assert signs.said([]) == ""


def test_a_detail_cannot_be_filled_in_wrongly():
    with pytest.raises(TypeError):
        Detail("“EXIT”", "sign", 90, (0, 0, 9, 9), {"Read": "EXIT"}, [])


def test_a_hazy_number_is_cleared_up_in_front_of_the_person(tmp_path):
    hazy = [Written("PH-KZP", 0.5, (400, 300), (60, 12), 0.0)]
    diver, owner, look = made(tmp_path, Nets(writing=hazy, lines=[("PH-KZR", 0.9)]), name="airliner", sort="vehicle")
    diver._lettering(look, View(PHOTO, 100, 50, 1.0))
    detail = look.details[-1]
    assert detail.cleared.text == "PHKZR" or detail.cleared.text == "PH-KZR"
    assert detail.chance >= 86 and len(detail.cleared.ways) >= 6
    assert sum(what == "clearing" for what, _ in owner.told) >= 6       # each way is shown as it is tried
    assert owner.lookup.asked == ["PH-KZR"]                             # and what it reads is used


def test_ways_that_disagree_are_no_reading():
    agree, some = vote([("4711", 0.9)] * 6), vote([("4711", 0.5), ("4171", 0.5), ("1741", 0.5), ("9", 0.4)])
    assert agree[0] == "4711" and agree[1] > some[1]
    done = clear(Nets(lines=[("4711", 0.5), ("4171", 0.5), ("9", 0.4), ("38", 0.4)]), PHOTO[:20, :80], sharpener=False)
    assert done.sure == "no"


def test_the_side_of_the_moon_is_found_and_its_places_named():
    atlas = Atlas()
    atlas._open("moon")
    turn, (grid, _) = _turns(4, -5, 25), atlas._grid(400)
    side = atlas._side("moon", turn, grid) * (grid[..., 0] ** 2 + grid[..., 1] ** 2 < 1)
    photo = np.full((520, 600, 3), 4, np.uint8)
    photo[60:460, 100:500] = np.clip(side * 1.5, 0, 255)[..., None]
    fit = atlas.fit(photo, "moon")
    assert fit and np.degrees(np.arccos(np.clip((np.trace(fit.turn.T @ turn) - 1) / 2, -1, 1))) < 3
    names = {p.name for p in atlas.places(fit)}
    assert {"Mare Imbrium", "Mare Crisium", "Tycho", "Copernicus"} <= names
    assert atlas.fit(PHOTO, "moon") is None


@pytest.mark.parametrize("text, day", [("Lions near Nairobi, 14 March 2025", date(2025, 3, 14)), ("Taken March 3rd, 2024.", date(2024, 3, 3)), ("2023-07-01", date(2023, 7, 1)), ("31 February 2024", None), ("in 2024", None)])
def test_a_day_in_a_caption(text, day):
    assert day_in(text) == day


@pytest.mark.parametrize("text, years", [("The DB5 is a grand tourer that was produced from 1963 to 1965.", (1963, 1965)), ("a car manufactured by Ford since 1964.", (1964, date.today().year)), ("It is red.", None)])
def test_the_years_a_car_was_made(text, years):
    assert years_made(text) == years


def test_what_is_needed_is_fetched_once_with_a_word_about_it(tmp_path):
    said, got = [], []

    def get(folder, files, *more):
        got.append(sorted(files))
        folder.mkdir(parents=True, exist_ok=True)
        for name, (_, size, _) in files.items():
            with open(folder / name, "wb") as file:
                file.truncate(size)
    mine = Abilities(said.append, folder=tmp_path, get=get)
    assert not mine.has("reader")
    assert mine.want("reader", wait=True) and mine.want("reader", wait=True)
    assert got == [["signs.yml", "what.onnx", "where.onnx"]] and "22 MB" in said[0]
    assert mine.remove("reader") and not mine.has("reader")
    assert not Abilities(said.append, allowed=lambda: False, folder=tmp_path, get=get).want("reader", wait=True) and len(got) == 1


def test_a_download_that_fails_is_not_tried_at_every_look(tmp_path):
    tries = []

    def get(*a):
        tries.append(1)
        raise OSError("no internet")
    mine = Abilities(folder=tmp_path, get=get)
    assert not mine.want("finder", wait=True) and not mine.want("finder", wait=True) and len(tries) == 1


def test_every_file_is_pinned_and_checked():
    for ability in CATALOGUE:
        for address, size, digest in ability.files.values():
            assert address.startswith("https://") and "/resolve/main/" not in address and size > 0 and len(digest) == 64
    assert catalogue.BY_KEY["sharpener"].size < 6e6


@pytest.mark.parametrize("said, name, text", [("what can you add?", "abilities", None), ("download the sharpener", "get_ability", "sharpener"), ("get the image tools", "get_ability", "sharpener"), ("remove the sharpening tool", "drop_ability", "sharpener"),
                                              ("get me ready for the Kyoto trip", "prepare", None), ("clear this up", "clear_up", None), ("enhance the photo", "clear_up", None), ("how sure are you?", "how_sure", None),
                                              ("find the tyres in this picture", "seek", "tyres"), ("ignore the screen", "ignore", None), ("do not disturb", "ignore", None), ("I'm watching a movie", "ignore", None), ("come back", "unignore", None),
                                              ("turn off the sound effects", "sounds_off", None), ("sounds on", "sounds_on", None)])
def test_how_it_is_asked_for(said, name, text):
    order = understand(said)
    assert order and order.name == name and (text is None or order.text == text)


def test_a_number_is_read_from_nearer_by_before_anything_is_cleared_up(tmp_path):
    class Closer(Nets):
        def writing(self, picture, least=0.5, longest=1280):
            tall, wide = picture.shape[:2]
            if tall >= 600:                                             # the whole: hazy, and once more on the arm
                return [Written("16", 0.6, (400, 300), (40, 20), 0.0), Written("26", 0.5, (600, 500), (40, 20), 0.0)]
            return [Written("226", 0.97, (wide / 2, tall / 2), (40, 20), 0.0)] if wide < 200 else []
    diver, owner, look = made(tmp_path, Closer(lines=[("9", 0.3)]))
    diver._lettering(look, View(PHOTO, 100, 50, 1.0))
    assert look.deeper["Race number"] == "226" and [d.name for d in look.details] == ["Race number 226"]     # and the hazy one is not tried in vain
    assert not any(what == "clearing" for what, _ in owner.told)


def test_the_makers_name_at_the_edge_of_a_thing_is_read(tmp_path):
    class Edge(Nets):
        def writing(self, picture, least=0.5, longest=1280):
            return [Written("GIRO", 0.9, (picture.shape[1] / 2, picture.shape[0] * 0.75), (40, 12), 0.0)]
    diver, owner, look = made(tmp_path, Edge([Seen("Bicycle Helmet", 0.7, (200, 100, 200, 120))]), names=("Bicycle helmet", "thing", 0.14))
    diver._details(look, View(PHOTO, 100, 50, 1.0))
    helmet = look.details[0]
    assert helmet.name == "Giro bicycle helmet" and helmet.rows["Made by"].startswith("Giro") and any("Giro" in name or "giro" in url.lower() for name, url in helmet.links)


def test_a_spot_is_not_called_what_it_only_faintly_resembles(tmp_path):
    diver, owner, look = made(tmp_path, Nets())
    guess = lambda name, sort, chance: diver._worth_saying(look, Detail(name, sort, chance, (0, 0, 50, 50)))
    look.sort = "animal"
    assert not guess("pig", "thing", 90) and not guess("fur coat", "thing", 82) and guess("grass", "nature", 61)
    look.sort = "sport"
    assert not guess("guitar", "thing", 33) and guess("Giro bicycle helmet", "thing", 62)


def test_her_own_windows_over_a_picture_are_not_read_as_part_of_it(tmp_path):
    diver, owner, look = made(tmp_path, Nets())
    screen = PHOTO.copy()
    diver._view = lambda rect, longest: View(screen.copy(), 100, 50, 1.0)
    diver.keep(look)
    screen[100:300, 200:600] = 9                                        # a window of hers comes up
    assert (diver.sharp(look).picture == PHOTO).all()
    piece = diver.sharp(look, (300, 150, 200, 100))
    assert (piece.picture == PHOTO[100:200, 200:400]).all() and (piece.left, piece.top) == (300, 150)
    screen[:] = 255 - PHOTO // 3                                        # the next picture of a video
    assert (diver.sharp(look).picture == screen).all()


def test_a_piece_of_the_moon_or_of_a_plain_shape_gets_no_name_of_its_own(tmp_path):
    for sort, kind in (("sky", "image"), ("place", "shape")):
        diver, owner, look = made(tmp_path, Nets(), name="Moon", sort=sort)
        look.target = Target(kind, look.target.rect)
        owner.eyes.see = lambda picture: Sight((Guess("flag", "thing", 0.16),), np.zeros(768, np.float32))
        owner.point = (480, 320, time.monotonic() - 2)
        assert diver.pointed(look) is None


def test_a_ladybirds_back_is_no_planet_and_her_own_percentage_no_number(tmp_path):
    diver, owner, look = made(tmp_path, Nets())
    look.sort = "bug"
    assert not diver._worth_saying(look, Detail("Mars", "sky", 90, (0, 0, 50, 50)))
    look.name = "cyclist"
    assert Diver._number(look, Written("226", 0.99, (400, 300), (60, 30), 0.0)) == "Race number"
    assert Diver._number(look, Written("44%", 0.99, (400, 300), (60, 30), 0.0)) == ""


def test_who_took_the_photo_is_no_sign_in_the_street(tmp_path):
    diver, owner, look = made(tmp_path, Nets())
    tall, wide = PHOTO.shape[:2]
    by = Written("DAMIAN", 0.99, (wide - 90, tall - 26), (120, 14), 0.0)
    print_ = Written("PHOTOGRAPHY2010", 0.97, (wide - 80, tall - 10), (130, 14), 0.0)
    shop = Written("BAKERY", 0.99, (100, 60), (90, 20), 0.0)
    assert diver._credited(look, [by, print_, shop], (tall, wide)) == [shop]
    assert look.deeper["Printed on the photo"] == "DAMIAN PHOTOGRAPHY2010"
    assert diver._credited(look, [shop], (tall, wide)) == [shop]


def test_nobody_buys_a_train_in_a_shop():
    from aurelia.mind.lookup import shop_links
    assert shop_links("high-speed train") == [] == shop_links("cargo aircraft") and len(shop_links("bicycle helmet")) == 2 and shop_links("training shoes")
