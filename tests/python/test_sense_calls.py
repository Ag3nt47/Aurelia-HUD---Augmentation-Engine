"""On a call she keeps to captions: who has the microphone, and what she does about it."""

from aurelia.sense.calls import using
from test_hud_assistant import app, helper  # noqa: F401

ME = r"C:\Users\me\venv\Scripts\python.exe"


def test_who_has_the_microphone_now_and_her_own_listening_does_not_count():
    store = {"C:#Program Files#Zoom#bin#Zoom.exe": 0, "MSTeams_8wekyb3d8bbwe": 133800000000000000, "C:#Users#me#venv#Scripts#python.exe": 0,
             "C:#Users#me#venv#Scripts#pythonw.exe": 0, "Microsoft.Windows.Search_cw5n1h2txyewy": 0, "C:#Windows#System32#SystemSettings.exe": 0}
    assert using(store, ME) == ["Zoom"]
    assert using({"MSTeams_8wekyb3d8bbwe": 0, "C:#Program Files#Google#Chrome#Application#chrome.exe": 0}, ME) == ["Teams", "Chrome"]
    assert using({"C:#Other#python.exe": 0}, ME) == ["Python"]         # somebody else's program in Python is not hers
    assert using({}, ME) == []


def test_on_a_call_she_keeps_to_captions_and_has_her_voice_back_after(app, helper):
    said, lines = [], []
    helper._real_voice.spoken = True
    helper._real_voice.speak = lambda text, done, hold=None: said.append(text)
    helper._no_voice.speak = lambda text, done, hold=None: lines.append(text)
    caption = []
    helper.manager.caption.say = lambda text, **more: caption.append(text)
    who = []
    helper._who_calls = lambda: list(who)

    helper._calls()
    helper.speak("Before the call.", lambda: None)
    assert said == ["Before the call."] and not caption

    who.append("Zoom")
    helper._calls()
    helper._calls()                                                     # told once, not at every look
    helper.speak("During the call.", lambda: None)
    assert said == ["Before the call."] and lines == ["During the call."]
    assert len(caption) == 1 and "Zoom" in caption[0] and "Captions only" in caption[0]

    who.clear()
    helper._calls()
    helper.speak("After the call.", lambda: None)
    assert said == ["Before the call.", "After the call."] and len(caption) == 2

    helper.mind_calls = False                                           # for whoever wants her voice in a call
    who.append("Zoom")
    helper._calls()
    helper.speak("Spoken all the same.", lambda: None)
    assert said[-1] == "Spoken all the same." and len(caption) == 2
