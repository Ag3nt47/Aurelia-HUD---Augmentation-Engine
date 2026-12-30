"""Formulas of the small apps, the descriptions they are read from, and the ready ones. Nothing here is a program."""

import math
import time

import pytest

from aurelia.mind import apps, small_apps
from aurelia.mind.apps import AppError, Running
from aurelia.mind.formula import FormulaError, Steps, read
from aurelia.spatial.schema import PAYLOADS


def work(text, **values):
    return read(text).work(values)


@pytest.mark.parametrize("text, comes_to", [
    ("1 + 2 * 3", 7), ("(1 + 2) * 3", 9), ("-2 ^ 2", -4), ("2 ^ 3 ^ 2", 512), ("2 - 3 - 4", -5), ("2 * -3", -6), ("10 % 4 * 2", 4), ("=a + 1", 3), ("2 ^ -1", 0.5),
    ("a > 1 and b < 2 or true", True), ("not a == 2", False), ("a > 5 ? 1 : b > 1 ? 7 : 8", 7), ("if(a = 2, \"yes\", 1/0)", "yes"), ("round(2.5)", 3), ("round(-1.005, 2)", -1.01),
    ("text(1234.5, 2) & \" km\"", "1,234.50 km"), ("max(a, b, 9)", 9), ("clamp(11, 0, 10)", 10), ("7 × 6 ÷ 2", 21), ("SIN(0)", 0)])
def test_a_formula_reads_as_on_paper(text, comes_to):
    assert work(text, a=2.0, b=3.0) == pytest.approx(comes_to) if not isinstance(comes_to, str) else work(text, a=2.0, b=3.0) == comes_to


@pytest.mark.parametrize("text", [
    "__import__('os').system('ls')", "().__class__", "a.b", "a[0]", "lambda: 1", "a = b = ", "[1,2]", "open('x')", "{1}", "1; 2", "f'{a}'", "eval('1')", "1 if a else 2", "a := 3", "1 2", "(1", "1 +", "", "min()", "sin(1,2)"])
def test_what_is_no_sum_is_refused(text):
    with pytest.raises(FormulaError):
        work(text, a=1.0, b=2.0)


@pytest.mark.parametrize("text", ["1/0", "sqrt(-1)", "9^9^9^9", "exp(1e6)", "ln(0)", "(-8)^(1/3)", "1e999", "s * 2", "0 ^ -1", "asin(2)", "1e18 * 10"])
def test_a_sum_with_no_answer_says_so(text):
    with pytest.raises(FormulaError):
        work(text, s="x")


def test_a_formula_has_an_end():
    for text in ("(" * 200 + "1" + ")" * 200, "-" * 300 + "1", "1+" * 199 + "1" * 200, "not " * 90 + "a"):
        with pytest.raises(FormulaError):
            read(text)
    assert work("1+" * 150 + "1") == 151
    with pytest.raises(FormulaError, match="too many steps"):
        read("a+a+a").work({"a": 1.0}, Steps(3))
    began = time.perf_counter()
    with pytest.raises(FormulaError):
        work("(((9^9)^9)^9)^9")
    assert time.perf_counter() - began < 0.1


def small(**more):
    return {"title": "Rent", "inputs": [{"id": "rooms", "label": "Rooms", "kind": "slider", "min": 1, "max": 6, "value": 2}, {"id": "rent", "label": "Rent", "kind": "number", "value": 500}],
            "outputs": [{"kind": "figure", "label": "In all", "formula": "rooms * rent", "unit": "€"}], **more}


def test_an_app_follows_its_inputs():
    live = Running(apps.read(small()))
    assert live.words() == "In all: €1,000"
    assert live.set("rooms", 4) == "" and live.words() == "In all: €2,000"
    live.set("rooms", 99)
    assert live.at["rooms"] == 6                                    # a slider goes no further than its end
    assert "needs a figure" in live.set("rent", "") and "needs a figure" in live.words()      # an empty field is said, and no old figure stands there
    live.set("rent", "1,200.50")
    assert live.words() == "In all: €7,203"
    assert live.called("the number of rooms").id == "rooms" and live.called("windows") is None


def test_an_app_is_read_however_it_is_written():
    made = apps.read({"name": "X", "inputs": {"a": {"type": "range", "max": 10, "default": "3"}, "b": {"options": ["one", "two"]}, "c": {"type": "checkbox", "value": True}},
                      "formulas": {"twice": "a * 2"}, "outputs": [{"formula": "twice", "label": "Twice"}, {"type": "line", "formula": "x * a", "x": {"to": 5}}]})
    assert [one.kind for one in made.inputs] == ["slider", "choice", "switch"] and Running(made).results()[0].payload["items"][0]["value"] == "6"


@pytest.mark.parametrize("wrong, says", [
    ({"inputs": []}, "at least one input"), ({"outputs": []}, "one output"), ({"title": ""}, "title"),
    ({"outputs": [{"kind": "figure", "formula": "rooms * price"}]}, "“price”"), ({"outputs": [{"kind": "figure", "formula": "system(1)"}]}, "“system”"),
    ({"outputs": [{"kind": "html", "formula": "1"}]}, "no kind of output"), ({"inputs": [{"id": "password", "label": "Password", "kind": "text"}]}, "secret"),
    ({"inputs": [{"id": "sin", "label": "Sin", "kind": "number"}]}, "word of the formulas"), ({"inputs": [{"id": "a", "label": "A", "kind": "slider", "min": 3, "max": 3}]}, "min below"),
    ({"inputs": [{"id": f"a{n}", "label": f"A{n}", "kind": "number"} for n in range(13)]}, "at most 12"), ({"values": [{"id": "rooms", "formula": "1"}]}, "Two parts"),
    ({"values": [{"id": "a", "formula": "b"}, {"id": "b", "formula": "a"}]}, "no value before it"), ({"note": "x" * 30_000}, "too long"), ({"outputs": "all"}, "is a list")])
def test_what_is_no_app_is_refused_with_its_reason(wrong, says):
    with pytest.raises(AppError, match=says):
        apps.read(small(**wrong))


def test_every_output_is_a_card_the_hud_can_draw_and_a_change_is_quick():
    for name, make in small_apps.READY.items():
        live = Running(apps.read(make(*(("Lisbon", "Porto") if name == "trip" else ()))))
        live.results()
        began = time.perf_counter()
        for shown in live.results():
            assert not shown.trouble, (name, shown.trouble)
            data = PAYLOADS[shown.component].model_validate(shown.payload)
            assert not hasattr(data, "rules") or data.rules() is None
        assert time.perf_counter() - began < 0.1 and not live.troubles()


def test_an_app_that_would_take_long_stops():
    heavy = "+".join(["x*x"] * 60)
    live = Running(apps.read(small(outputs=[{"kind": "chart", "x": {"to": 5}, "points": 120, "series": [{"formula": heavy}] * 4}] * 4)))
    began = time.perf_counter()
    assert any("too many steps" in shown.trouble for shown in live.results())
    assert time.perf_counter() - began < 0.5


def test_one_output_that_fails_leaves_the_others():
    live = Running(apps.read(small(outputs=[{"kind": "figure", "label": "A", "formula": "rent / (rooms - 2)"}, {"kind": "figure", "label": "B", "formula": "rent"},
                                            {"kind": "map", "points": [{"place": "Nowhereville Qxz"}]}, {"kind": "chart", "label": "1/x", "x": {"from": -1, "to": 1}, "points": 3, "series": [{"formula": "1/x"}]}])))
    figures, place, chart = live.results()
    assert figures.payload["items"][0]["value"] == "—" and "zero" in figures.payload["items"][0]["note"] and figures.payload["items"][1]["value"] == "500"
    assert "no place" in place.trouble and [x for x, _ in chart.payload["series"][0]["points"]] == [-1, 1]      # a gap where it has no value


def test_the_trip_knows_the_way_and_the_sums():
    live = Running(apps.read(small_apps.trip("Lisbon", "Porto", people=2)))
    figures = {item["label"]: item for item in live.results()[0].payload["items"]}
    road = float(figures["By road, one way"]["value"])
    assert 300 < road < 350 and "273 km in a straight line" in figures["By road, one way"]["note"] and "about" in figures["By road, one way"]["note"]
    assert float(figures["In all"]["value"].strip("€").replace(",", "")) == pytest.approx(road * 2 / 100 * 6.5 * 1.7 + 2 * 90 + 3 * 2 * 30, abs=1)
    live.set("to", "Madrid")
    pins = next(shown.payload for shown in live.results() if shown.component == "map_pin")["pins"]
    assert [pin["label"] for pin in pins] == ["Lisbon", "Madrid"]
    live.set("to", "")
    assert all(item["value"] == "—" for item in live.results()[0].payload["items"])


def test_the_loan_the_split_and_the_units_come_out_right():
    loan = Running(apps.read(small_apps.loan(200_000, 4, 25)))
    assert "Every month: €1,055.67" in loan.words()
    owed = next(shown.payload for shown in loan.results() if shown.component == "chart")["series"][0]["points"]
    assert owed[0][1] == 200_000 and owed[-1][1] == pytest.approx(0, abs=1)
    loan.set("rate", 0)
    assert "Every month: €666.67" in loan.words()
    split = Running(apps.read(small_apps.split(100, 3, 10)))
    split.set("whole", True)
    assert "Each: €37.00" in split.words() and "In all: €111.00" in split.words()
    heat = Running(apps.read(small_apps.units("heat", 100, "c", "f")))
    assert heat.words() == "Comes to: 212.0 °F"


def test_the_wave_has_its_note_and_its_shape():
    live = Running(apps.read(small_apps.frequency(440)))
    assert "A4" in live.words() and "2.273 ms" in live.words()
    for shape, top in (("sine", 0.8), ("square", 0.8), ("triangle", 0.8), ("saw", 0.8)):
        live.set("shape", shape)
        ys = [y for _, y in live.results()[1].payload["series"][0]["points"]]
        assert max(ys) == pytest.approx(top, abs=0.09) and min(ys) == pytest.approx(-top, abs=0.09), shape
    live.set("hz", 20_000)
    assert live.results()[1].payload["series"][0]["points"][-1][0] == pytest.approx(0.4)        # eight waves and not two hundred in one line
    slider = live.input("hz")
    assert slider.at(0) == 20 and slider.at(1) == 20_000 and slider.at(0.5) == pytest.approx(math.sqrt(20 * 20_000), rel=0.01)


@pytest.mark.parametrize("words, title, holds", [
    ("make me a trip calculator from Lisbon to Porto", "Trip cost", {"from": "Lisbon", "to": "Porto"}), ("a trip cost calculator to new york for four people.", "Trip cost", {"from": "", "to": "New York", "people": 4}),
    ("loan calculator for 200,000 at 3.5% over 20 years", "Loan", {"amount": 200_000, "rate": 3.5, "years": 20}), ("give me a mortgage calculator $350k 5% 30 years", "Loan", {"amount": 350_000, "currency": "$"}),
    ("frequency slider", "Frequency", {"hz": 440}), ("show me a waveform slider at 1 kHz", "Frequency", {"hz": 1000}), ("unit converter for weight", "Weight converter", {"source": "kg"}),
    ("a converter 5 miles to km", "Length converter", {"amount": 5, "source": "mi", "target": "km"}), ("make a tip calculator", "Bill split", {}), ("split calculator for 120 between 4", "Bill split", {"bill": 120, "people": 4})])
def test_the_words_that_ask_for_a_ready_one(words, title, holds):
    made = small_apps.asked(words)
    assert made is not None and made["title"] == title
    given = {one["id"]: one["value"] for one in made["inputs"]}
    assert {name: given[name] for name in holds} == holds


@pytest.mark.parametrize("words", ["split the bill", "split it by four", "plan a trip from Lisbon to Porto", "open the calculator", "what is a loan", "convert this to euros", "trip calculator with a pool", "a converter for euros to dollars"])
def test_other_words_are_left_alone(words):
    assert small_apps.asked(words) is None
