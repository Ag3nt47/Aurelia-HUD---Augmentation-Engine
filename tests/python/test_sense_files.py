"""What a file says about itself is read last, kept apart from what was seen, and never opens what it should not."""

import io
import json
import sqlite3
import struct
import time
import zipfile

import numpy as np
import pytest
from PIL import Image

from aurelia.mind.commands import understand
from aurelia.mind.lookup import Lookup
from aurelia.mind.scholar import ASKED
from aurelia.sense import files
from aurelia.sense.snap import Target
from test_mind_scholar import FakeEyes, home, raw, scholar, until, web  # noqa: F401


def photo(path, **more):
    image, exif = Image.fromarray(np.random.default_rng(1).integers(0, 255, (60, 80, 3), np.uint8)), Image.Exif()
    exif[271], exif[272], exif[305] = "Canon", "Canon EOS R5", "Darkroom 5"
    exif.get_ifd(0x8769).update({36867: "2024:07:14 09:21:00", 33434: 0.002, 33437: 5.6, 34855: 400})
    exif.get_ifd(0x8825).update({1: "S", 2: (2.0, 20.0, 0.0), 3: "E", 4: (34.0, 50.0, 0.0)})
    image.save(path, "JPEG", exif=exif, **more)
    return path


def box(name, body):
    return struct.pack(">I4s", len(body) + 8, name) + body


def test_a_photo_tells_when_where_and_with_what(tmp_path):
    rows = files.read(photo(tmp_path / "IMG_1.jpg"))
    assert rows["Taken"] == "2024-07-14 09:21:00" and rows["Camera"] == "Canon EOS R5" and rows["Measures"] == "80 × 60"
    assert rows["Settings"] == "1/500 s, f/5.6, ISO 400" and files.spot_of(rows) == pytest.approx((-2.33333, 34.83333), abs=1e-4)
    assert "Careful" not in rows and "SHA-256" not in rows
    assert len(files.read(tmp_path / "IMG_1.jpg", full=True)["SHA-256"]) == 64


def test_a_video_tells_its_length_place_and_time_without_being_played(tmp_path):
    made = 2082844800 + 1_700_000_000
    head = box(b"mvhd", struct.pack(">IIIII", 0, made, made, 1000, 83_500) + bytes(80))
    track = box(b"trak", box(b"tkhd", bytes(76) + struct.pack(">II", 1920 << 16, 1080 << 16)))
    place = box(b"udta", box(b"\xa9xyz", struct.pack(">HH", 18, 0x15C7) + b"-02.3333+034.8333/"))
    (tmp_path / "clip.mp4").write_bytes(box(b"ftyp", b"isom" + bytes(8)) + box(b"moov", head + track + place) + box(b"mdat", bytes(4000)))
    rows = files.read(tmp_path / "clip.mp4")
    assert rows["Length"] == "1:24" and rows["Measures"] == "1920 × 1080" and rows["Recorded"].startswith("2023-11-14") and files.spot_of(rows) == (-2.3333, 34.8333)


def test_documents_tables_mails_and_databases(tmp_path):
    with zipfile.ZipFile(tmp_path / "plan.docx", "w") as made:
        made.writestr("docProps/core.xml", '<c xmlns:d="x"><d:title>The plan</d:title><d:creator>Sam</d:creator><d:created>2026-01-02T03:04:05Z</d:created></c>')
        made.writestr("word/vbaProject.bin", "x")
    rows = files.read(tmp_path / "plan.docx")
    assert (rows["Title"], rows["By"], rows["Written"]) == ("The plan", "Sam", "2026-01-02") and "macros" in rows["Careful"]
    (tmp_path / "a.pdf").write_bytes(b"%PDF-1.4\n1 0 obj<</Type/Pages/Count 12>>endobj 2 0 obj<</Title(Field \\(notes\\))/CreationDate(D:20250304050607)>>endobj")
    rows = files.read(tmp_path / "a.pdf")
    assert (rows["Title"], rows["Pages"], rows["Written"]) == ("Field (notes)", "12", "2025-03-04")
    (tmp_path / "t.csv").write_text("name,age\nA,1\nB,2")
    assert files.read(tmp_path / "t.csv")["Columns"] == "2: name, age"
    (tmp_path / "m.eml").write_text("From: a@example.com\nSubject: Hello\nDate: Fri, 25 Dec 2026 10:00:00 +0000\n\nHi")
    assert files.read(tmp_path / "m.eml")["Title"] == "Hello"
    base = sqlite3.connect(tmp_path / "x.db")
    base.execute("create table birds (a)")
    base.commit()
    base.close()
    assert files.read(tmp_path / "x.db")["Tables"] == "1: birds"


def test_what_is_not_what_it_says_is_pointed_out_and_damage_does_no_harm(tmp_path):
    (tmp_path / "holiday.jpg").write_bytes(b"MZ" + bytes(500))
    assert "Windows program" in files.read(tmp_path / "holiday.jpg")["Careful"]
    for name, body in (("a.jpg", b"\xff\xd8\xff" + bytes(90)), ("b.mp4", struct.pack(">I4s", 1 << 30, b"ftyp") + bytes(50)), ("c.docx", b"PK\x03\x04" + bytes(90)), ("d.mp3", b"ID3\4\0\0\x7f\x7f\x7f\x7f" + bytes(20)), ("e.wav", b"RIFF1234WAVE"), ("f.db", b"SQLite format 3\0" + bytes(90))):
        (tmp_path / name).write_bytes(body)
        assert files.read(tmp_path / name)["File"] == name


def test_keys_are_not_opened(tmp_path):
    (tmp_path / "passwords.csv").write_text("site,word\nbank,hunter2")
    rows = files.read(tmp_path / "passwords.csv")
    assert "did not open" in rows["Note"] and "Columns" not in rows


def test_the_file_behind_an_icon_a_window_or_an_address(tmp_path):
    one, two = tmp_path / "one", tmp_path / "two"
    one.mkdir(), two.mkdir()
    (one / "a b.txt").write_text("x")
    (one / "same.txt").write_text("x")
    (two / "same.txt").write_text("x")
    assert files.find("a b", "", "", [one, two]) == one / "a b.txt"             # Explorer hides the ending
    assert files.find("", "a b.txt - Notepad", "", [one, two]) == one / "a b.txt"
    assert files.find("", "*a b - Notepad", "", [one, two]) == one / "a b.txt"
    assert files.find("", "a b - Google Chrome", "", [one, two]) is None
    assert files.find("same", "", "", [one, two]) is None                         # it would be a guess
    assert files.find("same", "two - File Explorer", "", [one, two]) == two / "same.txt"
    assert files.find("", "", (one / "a b.txt").as_uri()) == one / "a b.txt"
    assert files.find("", "", "file://server/share/a.txt") is None               # another computer is not asked


# -- the last resort
def setup(tmp_path, monkeypatch, guesses, **more):
    path = photo(tmp_path / "IMG_1.jpg")
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, guesses), monkeypatch, **more)
    read = []
    monkeypatch.setattr("aurelia.mind.scholar.files.find", lambda *a: read.append(a) or path)
    return made, told, shown, read


PICTURE = Target("image", (0, 0, 300, 200), label="", window="IMG_1.jpg - Photos", app="Photos")


def test_what_she_can_see_she_does_not_look_up_in_the_file(tmp_path, monkeypatch):
    made, told, shown, read = setup(tmp_path, monkeypatch, [("lion", "animal", 0.15), ("tiger", "animal", 0.11)])
    made.on(PICTURE)
    until(lambda: len(shown) >= 2)
    time.sleep(0.3)
    assert not read and not made.look.file
    made.close()


def test_when_looking_does_not_tell_the_file_is_read_and_it_is_said(tmp_path, monkeypatch):
    made, told, shown, read = setup(tmp_path, monkeypatch, [("thing", "thing", 0.02)])
    made.on(PICTURE)
    until(lambda: made.look and made.look.file and shown)
    assert made.look.about == "file" and made.look.chance == 0
    said = " ".join(b["say"] for scene in shown for b in scene["briefing"]["beats"]) + " ".join(str(s) for w, s in told if w == "speak")
    assert "Looking did not tell me, so I read the file" in said and "Canon EOS R5" in said
    steps = json.dumps([step for step in made.record.steps]) if hasattr(made.record, "steps") else ""
    assert "Canon" not in steps
    made.close()


def test_eyes_only_reads_no_file(tmp_path, monkeypatch):
    made, told, shown, read = setup(tmp_path, monkeypatch, [("thing", "thing", 0.02)])
    made.eyes_only = True
    made.on(PICTURE)
    until(lambda: any(s == "nothing" for w, s in told if w == "state"))
    time.sleep(0.3)
    assert not read and not made.read_file(made.look, ASKED)
    made.close()


def test_asked_for_it_stands_beside_what_was_seen(tmp_path, monkeypatch):
    made, told, shown, read = setup(tmp_path, monkeypatch, [("lion", "animal", 0.15), ("tiger", "animal", 0.11)])
    made.on(PICTURE)
    until(lambda: len(shown) >= 2)
    assert made.read_file(made.look, ASKED)
    assert made.look.name == "lion" and made.look.rows.get("Camera") is None
    window = next(w for w in shown[-1]["windows"] if w["id"] == "file")
    assert "not from looking" in json.dumps(window)
    made.close()


def test_a_picture_on_a_page_is_fetched_only_when_asked(tmp_path, monkeypatch):
    body = io.BytesIO()
    photo(body)
    asked = []

    def fetch(url, *a, **k):
        asked.append(url)
        return b'<img alt="A lion" src="/a.jpg"><img alt="Other" src="/b.jpg">' if url.endswith("/page") else body.getvalue() if url.endswith("/a.jpg") else raw(url)
    made, told, shown = scholar(tmp_path, FakeEyes(tmp_path, [("lion", "animal", 0.15), ("tiger", "animal", 0.11)]), monkeypatch, lookup=Lookup(web, fetch))
    made.on(Target("image", (0, 0, 300, 200), label="A lion", window="Zoo - Chrome", app="chrome"), "https://zoo.example.com/page")
    until(lambda: len(shown) >= 2)
    assert not any(url.endswith("/a.jpg") for url in asked if "zoo.example" in url)
    assert made.read_file(made.look, ASKED) and made.look.file["Camera"] == "Canon EOS R5" and made.look.file["From"] == "zoo.example.com"
    made.close()


@pytest.mark.parametrize("said, name", [("read the metadata", "file_facts"), ("when was this picture taken", "file_facts"), ("show me the exif data of this photo", "file_facts"), ("eyes only", "eyes_only"), ("no peeking", "eyes_only"), ("use everything you've got", "all_tools"), ("use all your tools", "all_tools")])
def test_the_words_for_it(said, name):
    assert understand(said).name == name


def test_a_file_on_the_desktop_is_told_in_one_sentence(tmp_path, monkeypatch):
    made, told, shown, read = setup(tmp_path, monkeypatch, [])
    (tmp_path / "Safari.txt").write_text("a\nb\n")
    monkeypatch.setattr("aurelia.mind.scholar.files.find", lambda *a: tmp_path / "Safari.txt")
    made.on(Target("control", (0, 0, 80, 90), label="Safari", window="Program Manager", app="explorer"))
    until(lambda: shown)
    time.sleep(0.2)
    said = [b["say"] for b in shown[0]["briefing"]["beats"]] + [s for w, s in told if w == "speak"]
    assert len(said) == 1 and said[0].startswith("This is Safari.txt, a text file, 2 lines, changed on ")
    made.close()
