"""A document read through: how it is built, what it names, its figures, and what in it is still open."""

import zipfile

from aurelia.mind.commands import understand
from aurelia.mind.document import analyse, text_of

DOC = """Machu Picchu in May: research notes

Getting there
Mateo lands in Lima on 14 May 2027 at 06:40. The flight on to Cusco takes 85 minutes and costs about $120.
The train from Ollantaytambo to Aguas Calientes leaves at 07:45. Is the 09:15 one still running in May?

Altitude
Cusco lies at 3,400 metres and Machu Picchu at 2,430 metres. Need to plan two days in Cusco before the climb.

Money
Budget for the hostel: $350. Entry to the site costs $62 a person.
TODO: book the tickets for Huayna Picchu, only 400 people a day are let in.
"""


def test_a_document_is_read_through():
    found = analyse(DOC, "Peru notes.docx")
    assert found.outline == ["Getting there", "Altitude", "Money"] and found.words > 90 and found.minutes == 1
    assert found.names[:2] == ["Machu Picchu", "Cusco"] and "Getting there" not in found.names and found.days == ["14 May 2027"]
    assert any(f.startswith("$350") for f in found.figures) and "3,400 metres" in found.figures
    assert found.open == ["Is the 09:15 one still running in May?", "Need to plan two days in Cusco before the climb.", "book the tickets for Huayna Picchu, only 400 people a day are let in."]
    said = found.say()
    assert said[0] == "Peru notes has 104 words in 3 parts, and names Machu Picchu, Cusco and Aguas Calientes." and said[-1].startswith("3 points are still open. The first: Is the 09:15")
    assert all(len(cell) <= 200 for row in found.rows() for cell in row)
    assert analyse("Milk, bread.").open == [] and analyse("").words == 0


def test_the_words_of_a_file_are_read_without_running_anything(tmp_path):
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    style = '<w:pPr><w:pStyle w:val="Heading1"/></w:pPr>'
    body = "".join(f"<w:p>{style if head else ''}<w:r><w:t>{text}</w:t></w:r></w:p>"
                   for head, text in ((1, "Getting there"), (0, "Mateo lands in Lima on 14 May 2027."), (1, "Money"), (0, "Budget: $350.")))
    path = tmp_path / "Peru notes.docx"
    with zipfile.ZipFile(path, "w") as file:
        file.writestr("word/document.xml", f'<?xml version="1.0"?><w:document xmlns:w="{w}"><w:body>{body}</w:body></w:document>')
    assert text_of(path) == "# Getting there\nMateo lands in Lima on 14 May 2027.\n# Money\nBudget: $350."
    assert analyse(text_of(path)).outline == ["Getting there", "Money"]
    (tmp_path / "a.txt").write_text("Plain words.", encoding="utf-8")
    (tmp_path / "b.rtf").write_text(r"{\rtf1\ansi{\fonttbl\f0 Arial;}\f0\fs24 Dear Sam,\par see you Friday.}", encoding="utf-8")
    (tmp_path / "bad.docx").write_bytes(b"not a zip")
    assert text_of(tmp_path / "a.txt") == "Plain words." and "Dear Sam," in text_of(tmp_path / "b.rtf") and "see you Friday." in text_of(tmp_path / "b.rtf")
    assert text_of(tmp_path / "bad.docx") == "" and text_of(tmp_path / "none.docx") == ""


def test_the_orders_for_documents_and_maps_are_understood_and_the_old_ones_stay():
    for said, name in (("analyse this document", "document"), ("go through my notes", "document"), ("replace this with Thursday", "replace"), ("delete this word", "edit"), ("make this bold", "edit"),
                       ("zoom in", "zoom"), ("pan left", "pan"), ("search the map for Machu Picchu", "search_here"), ("fly to Cusco on the map", "search_here"), ("scroll down", "scroll"),
                       ("type hello", "type"), ("narrower", "narrow"), ("wider", "widen"), ("click this", "click"), ("what is this", "what")):
        assert understand(said).name == name, said
    assert understand("replace this with Thursday").text == "Thursday" and understand("fly to Cusco on the map").text == "Cusco"
