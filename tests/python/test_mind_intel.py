"""Each piece of lettering is handed to those who may know what it is."""

import sys
import types

from aurelia.mind import intel


def reader(monkeypatch, name, look):
    module = types.ModuleType(f"aurelia.mind.{name}")
    module.look = look
    monkeypatch.setitem(sys.modules, module.__name__, module)


def test_the_first_that_knows_it_answers_and_a_broken_one_is_passed_over(monkeypatch):
    def broken(piece, tools):
        raise ValueError
    reader(monkeypatch, "intel_a", broken)
    reader(monkeypatch, "intel_b", lambda piece, tools: None)
    reader(monkeypatch, "intel_c", lambda piece, tools: intel.Finding("Race number", piece.text))
    found = intel.look(intel.Piece("t1", "36"), intel.Tools(), ("intel_a", "intel_missing", "intel_b", "intel_c"))
    assert found.what == "Race number" and found.name == "36"


def test_a_plate_goes_no_further_than_its_own_reader(monkeypatch):
    asked = []
    reader(monkeypatch, "intel_plates", lambda piece, tools: None)
    reader(monkeypatch, "intel_z", lambda piece, tools: asked.append(piece))
    assert intel.look(intel.Piece("t1", "XX 000", plate=True), intel.Tools(), ("intel_plates", "intel_z")) is None and not asked
