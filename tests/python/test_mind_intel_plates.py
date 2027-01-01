"""A number plate is shown and goes nowhere. All plates here are made up."""

from aurelia.mind import intel
from aurelia.mind.intel_plates import look


class Nobody:
    def __getattr__(self, name):
        raise AssertionError(f"a plate was taken to {name}")


TOOLS = intel.Tools(web=Nobody(), lookup=Nobody(), translator=Nobody(), nets=Nobody())


def test_a_plate_is_shown_with_its_country_and_not_kept():
    found = look(intel.Piece("t1", "XX00 XXX", on="car", plate=True), TOOLS)
    assert found.what == "Number plate" and not found.kept and "not looked up" in found.line and "not kept" in found.line
    assert list(found.rows) == ["Looks like"] and "United Kingdom" in found.rows["Looks like"]
    assert not (found.site or found.links or found.spots or found.ties or found.sources)


def test_a_plate_of_no_known_pattern_says_no_country():
    found = look(intel.Piece("t1", "X 0", plate=True), TOOLS)
    assert found.rows == {} and not found.kept


def test_what_reads_like_a_plate_on_a_car_is_taken_for_one_though_nobody_marked_it():
    assert look(intel.Piece("t1", "XX 000 XX", on="car"), TOOLS).kept is False
    assert look(intel.Piece("t2", "XXX", on="car", beside=("0000",)), TOOLS).kept is False       # an old one, in two lines
    assert intel.look(intel.Piece("t1", "XX 000 XX", on="car"), TOOLS, ("intel_plates",)).what == "Number plate"


def test_other_lettering_is_left_to_the_others():
    for piece in (intel.Piece("t1", "36", on="car"), intel.Piece("t2", "BAKERY", on="truck"), intel.Piece("t3", "XX-XXX", on="airplane"), intel.Piece("t4", "XX000XX"), intel.Piece("t5", "XXX", on="car", beside=("36",))):
        assert look(piece, TOOLS) is None
