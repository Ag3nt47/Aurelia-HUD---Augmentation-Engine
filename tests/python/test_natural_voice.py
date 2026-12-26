"""Aurelia's own voice: what is read out, how it is fetched, and what happens when it cannot speak."""

import hashlib
import threading
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from PySide6.QtWidgets import QApplication

from aurelia.mind import natural


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("written, said", [
    ("Tokyo is in Japan, where it is 08:49 now.", "Tokyo is in Japan, where it is 8 49 a.m. now."),
    ("It lands at 21:00, and notes.txt says $1,200.", "It lands at 9 p.m., and the notes file says 1200 dollars."),
    ("From home it is 10,791 km.", "From home it is 10791 kilometres."),
    ("-33.8568, 151.2153", "minus 33 point 8 5 6 8, 151 point 2 1 5 3"),
    ("JFK to LHR is far.", "J F K to L H R is far."),
    ("See https://www.example.com/a?b=1 for “more”.", "See example.com for more."),
    ("Version 3.14 at 99:99", "Version 3.14 at 99:99"),
])
def test_what_is_written_is_said_as_one_would_say_it(written, said):
    assert natural.aloud(written) == said


def test_a_long_answer_is_cut_where_one_breathes():
    text = "One thing does not fit. You land in Tokyo at about 9 p.m. on 7 January, but dinner with Aiko in Kyoto is at 8 p.m. that day."
    assert " ".join(natural.pieces(text)) == text and len(natural.pieces(text)) >= 1
    assert not any(piece.endswith("9 p.m.") for piece in natural.pieces(text))
    assert natural.pieces("Yes.") == ["Yes."] and natural.pieces("") == []


def test_only_the_right_file_is_kept(tmp_path, monkeypatch):
    good = b"voice" * 1000
    served = {"/a": good}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(served[self.path])

        def log_message(self, *a):
            pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("AURELIA_HOME", str(tmp_path))
    monkeypatch.setattr(natural, "FILES", {"a.bin": ("a", len(good), hashlib.sha256(good).hexdigest())})
    source, told = f"http://127.0.0.1:{server.server_port}/", []
    for wrong in (b"other" * 1000, good[:-1], good + b"x"):
        served["/a"] = wrong
        with pytest.raises(ValueError):
            natural.fetch(source=source)
        assert not list(natural.folder().iterdir())
    served["/a"] = good
    natural.fetch(told.append, source)
    assert (natural.folder() / "a.bin").read_bytes() == good and told[-1] == 100
    server.shutdown()


class Instead:
    def __init__(self):
        self.said = []

    def speak(self, text, done, hold_ms=None):
        self.said.append(text)
        done()

    def stop(self):
        pass


def voice_with(monkeypatch, sound):
    made = natural.Synth()
    monkeypatch.setattr(made, "_sound", sound)
    monkeypatch.setattr(natural.Synth, "_one", made)
    voice = natural.NaturalVoice(Instead())
    voice.played = []
    voice.play = lambda pcm: (voice.played.append(pcm), voice._next())
    return voice


def until(app, done):
    ends = time.monotonic() + 5
    while not done():
        assert time.monotonic() < ends
        app.processEvents()
        time.sleep(0.005)


def test_the_pieces_are_played_in_order_and_done_is_told_once(app, monkeypatch):
    voice, over = voice_with(monkeypatch, lambda text: text.encode()), []
    voice.speak("The first sentence is long enough to stand on its own here, I think. The second one is long enough for that as well, surely.", lambda: over.append(1))
    until(app, lambda: over)
    assert len(voice.played) == 2 and voice.played[0].startswith(b"The first") and over == [1] and not voice._instead.said


def test_when_it_cannot_speak_the_other_voice_says_it(app, monkeypatch):
    def broken(text):
        raise RuntimeError("no model")
    voice, over = voice_with(monkeypatch, broken), []
    voice.speak("Hello.", lambda: over.append(1))
    until(app, lambda: over)
    assert voice._instead.said == ["Hello."] and over == [1]


def test_what_was_stopped_is_not_heard_later(app, monkeypatch):
    go = threading.Event()
    voice, over = voice_with(monkeypatch, lambda text: go.wait(2) and text.encode()), []
    voice.speak("Old.", lambda: over.append("old"))
    voice.stop()
    voice.speak("New.", lambda: over.append("new"))
    go.set()
    until(app, lambda: over)
    assert voice.played == [b"New."] and over == ["new"]


def test_without_the_systems_sound_library_the_other_voice_says_it(app, monkeypatch):
    """Seen on a Linux without libva: the sentence never ended, and the briefing hung."""
    voice, over = voice_with(monkeypatch, lambda text: text.encode()), []
    del voice.play
    monkeypatch.setitem(sys.modules, "PySide6.QtMultimedia", None)
    voice.speak("Good evening.", lambda: over.append(1))
    until(app, lambda: over)
    assert voice._instead.said == ["Good evening."] and over == [1]
