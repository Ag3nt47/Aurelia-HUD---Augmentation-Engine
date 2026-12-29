"""Aurelia's own voice: what is read out, how it is fetched, and what happens when it cannot speak."""

import hashlib
import threading
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import numpy as np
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
    ("Opened Trip to Peru.txt for you.", "Opened the Trip to Peru file for you."),
    ("I keep it in notes.txt file.", "I keep it in the notes file."),
    ("It moves at 12 km/h, or 60 mph.", "It moves at 12 kilometres an hour, or 60 miles an hour."),
    ("It is 5°C, tonight -3 °C, 30% rain.", "It is 5 degrees, tonight minus 3 degrees, 30 percent rain."),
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


@pytest.mark.parametrize("speed", [1.2, 1.35, 0.9])
def test_faster_speech_keeps_its_pitch_and_its_loudness(speed):
    t = np.arange(natural.RATE * 2) / natural.RATE
    sound = (0.5 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    hurry = natural.Hurry(speed)
    out = np.concatenate([hurry.feed(sound[n:n + 1920]) for n in range(0, len(sound), 1920)] + [hurry.feed([], True)])
    assert len(out) / natural.RATE == pytest.approx(2 / speed, abs=0.06)
    loudest = np.abs(np.fft.rfft(out)).argmax() * natural.RATE / len(out)
    assert loudest == pytest.approx(220, abs=3) and np.sqrt((out ** 2).mean()) == pytest.approx(0.354, abs=0.02)
    assert np.abs(np.diff(out)).max() < 0.06                # no clicks where the pieces meet


def test_a_short_word_and_an_even_pace_come_through_whole():
    word = np.linspace(-0.5, 0.5, 500, dtype=np.float32)
    assert len(natural.Hurry(1.2).feed(word, True)) and np.array_equal(natural.Hurry(1.0).feed(word, True), word)


def test_another_voice_and_another_speed_stay_within_reason(monkeypatch):
    monkeypatch.setattr(natural.style, "name", "jane")
    monkeypatch.setattr(natural.style, "pace", 1.2)
    natural.choose("nobody", 9)
    assert (natural.style.name, natural.style.pace) == ("jane", natural.FASTEST)
    natural.choose("anna")
    assert (natural.style.name, natural.style.pace) == ("anna", natural.FASTEST)


def test_her_voice_is_angerona_two_voices_in_equal_parts(tmp_path, monkeypatch):
    import sys
    import types
    import numpy as np
    assert natural.style.name == natural.ANGERONA == next(iter(natural.VOICES)) and natural.style.pace > 1.25
    monkeypatch.setattr(natural, "folder", lambda: tmp_path)
    np.full((510, 1, 256), 1.0, np.float32).tofile(tmp_path / "heart.bin")
    np.full((510, 1, 256), 3.0, np.float32).tofile(tmp_path / "sarah.bin")
    said = []

    class Kokoro:
        @classmethod
        def from_session(cls, session, shelf):
            return cls()

        def create(self, text, voice, speed, lang):
            said.append((text, float(voice.mean()), speed, lang))
            return np.zeros(240, np.float32), 24000

    monkeypatch.setitem(sys.modules, "kokoro_onnx", types.SimpleNamespace(Kokoro=Kokoro))
    monkeypatch.setitem(sys.modules, "onnxruntime", types.SimpleNamespace(SessionOptions=lambda: types.SimpleNamespace(), InferenceSession=lambda *a, **k: object()))
    monkeypatch.setattr(natural.quiet, "workers", lambda make: make())
    monkeypatch.setattr(natural, "kokoro_installed", lambda: True)
    monkeypatch.setattr(natural, "vera_installed", lambda: True)       # the other voices being there changes nothing: she is asked for by name
    monkeypatch.setattr(natural.style, "name", natural.ANGERONA)
    assert natural.blended()
    made = natural.Synth.__new__(natural.Synth)
    made._made, made._kokoro = [], None
    assert b"".join(made._stream("Hello there.")) and said == [("Hello there.", 2.0, pytest.approx(min(1.7, natural._pace())), "en-us")]
    monkeypatch.setattr(natural.style, "name", "jane")
    assert not natural.blended()


def test_her_first_words_are_short_and_nothing_is_lost():
    long = "This is the northern hemisphere, going by the trees and the light, and more attacks around Kyiv until the truce announced for 30 December."
    parts = natural.sooner(natural.pieces(long, 90))
    assert len(parts[0]) <= 60 and " ".join(parts) == " ".join(natural.pieces(long, 90))
    for text in ("Done.", "This is the Moon.", "A sentence without any place to pause goes on and on until it ends"):
        assert " ".join(natural.sooner([text])) == text


def test_a_voice_without_its_package_is_stood_in_for(monkeypatch, tmp_path):
    """Angerona is not one of the voices the other engine has: that one is asked for its own."""
    import sys
    import types
    asked = []
    model = types.SimpleNamespace(get_state_for_audio_prompt=lambda name: asked.append(name) or name)
    fake = types.ModuleType("pocket_tts")
    fake.TTSModel = types.SimpleNamespace(load_model=lambda temp: model)
    hub, constants = types.ModuleType("huggingface_hub"), types.ModuleType("huggingface_hub.constants")
    hub.constants = constants
    torch = types.ModuleType("torch")
    torch.set_num_threads = lambda n: None
    for name, module in {"pocket_tts": fake, "torch": torch, "huggingface_hub": hub, "huggingface_hub.constants": constants}.items():
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(natural, "folder", lambda: tmp_path)
    monkeypatch.setattr(natural.style, "name", natural.ANGERONA)
    assert natural.load_vera()[1] == "jane" and asked == ["jane"]
