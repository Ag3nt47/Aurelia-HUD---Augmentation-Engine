"""On a real Windows desktop: can she click, type, press keys, open things and run a command there?

The operator is the real one, with NOCA's controllers behind it. Every approval is given, and noted.
"""

import subprocess
import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("needs a Windows desktop", allow_module_level=True)

from aurelia.control.ledger import Ledger  # noqa: E402
from aurelia.control.operator import Operator, Stopped  # noqa: E402

asked = []


def approve(ask):
    asked.append(ask)
    return "once"


@pytest.fixture(scope="module")
def hands(tmp_path_factory):
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    operator = Operator(ledger=Ledger(tmp_path_factory.mktemp("ledger") / "ledger.jsonl"), ask=approve, pace="fast")
    yield operator
    operator.close()


@pytest.fixture(scope="module")
def pad(tmp_path_factory, hands):
    """A window that says in its title what was done to it, so that nothing is taken on trust."""
    script = tmp_path_factory.mktemp("pad") / "pad.ps1"
    script.write_text(PAD, encoding="ascii")
    app = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)])
    ends = time.monotonic() + 40
    while time.monotonic() < ends and not any(w["title"].startswith("Aurelia pad") for w in hands.windows()):
        time.sleep(0.3)
    yield app
    app.kill()


PAD = """
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$form = New-Object Windows.Forms.Form -Property @{ Text = 'Aurelia pad'; StartPosition = 'Manual'; Left = 80; Top = 80; Width = 620; Height = 420 }
$name = New-Object Windows.Forms.TextBox; $name.SetBounds(20, 20, 300, 28); $name.AccessibleName = 'Name'
$go = New-Object Windows.Forms.Button; $go.SetBounds(20, 70, 140, 36); $go.Text = 'Greet'
$said = New-Object Windows.Forms.Label; $said.SetBounds(20, 125, 500, 30); $said.Text = 'Nothing yet'; $said.UseMnemonic = $false
$list = New-Object Windows.Forms.ListBox; $list.SetBounds(20, 170, 200, 120); 1..60 | ForEach-Object { [void]$list.Items.Add("Row $_") }
$secret = New-Object Windows.Forms.TextBox; $secret.SetBounds(340, 20, 200, 28); $secret.AccessibleName = 'Password'; $secret.UseSystemPasswordChar = $true
$go.Add_Click({ $said.Text = 'Hello ' + $name.Text })
$form.KeyPreview = $true
$form.Add_KeyDown({ param($s, $e) if ($e.Control -and $e.KeyCode -eq 'G') { $said.Text = 'Shortcut' } })
$form.Controls.AddRange(@($name, $go, $said, $list, $secret))
[void]$form.ShowDialog()
"""


def look(hands, name="Aurelia pad"):
    seen = hands.see(name)
    assert seen.ok, seen.text
    return seen.view


def ref(view, name, role=""):
    found = [e for e in view.elements.values() if e.name == name and role in e.role]
    assert found, [(e.ref, e.role, e.name) for e in view.elements.values()]
    return found[0].ref


def shows(hands, text):
    ends = time.monotonic() + 5
    while time.monotonic() < ends:
        if any(text in (e.name, e.value) for e in look(hands).elements.values()):
            return True
        time.sleep(0.3)
    print("hands: not shown:", text, "but", [(e.role, e.name, e.value) for e in look(hands).elements.values() if e.role in ("text", "textbox")])
    return False


def test_she_finds_the_window_and_what_is_in_it(hands, pad):
    view = look(hands)
    print("hands:", hands.describe(view))
    assert view.jpeg and {"Greet", "Name"} <= {e.name for e in view.elements.values()}


def test_she_types_and_clicks(hands, pad):
    view = look(hands)
    typed = hands.type_text(view.id, "Zoë 東京 100%", ref=ref(view, "Name"), intent="fill in the name")
    print("hands:", typed.result, typed.text[:300])
    assert typed.ok, typed.text
    view = typed.view or look(hands)
    done = hands.click(view.id, ref=ref(view, "Greet"), intent="press Greet")
    print("hands:", done.result, done.text[:300])
    assert done.ok and shows(hands, "Hello Zoë 東京 100%")


def test_she_replaces_what_a_field_holds(hands, pad):
    view = look(hands)
    assert hands.type_text(view.id, "Ada", ref=ref(view, "Name"), replace_all=True, intent="another name").ok
    view = look(hands)
    assert hands.click(view.id, ref=ref(view, "Greet"), intent="press Greet").ok and shows(hands, "Hello Ada")


def test_she_clicks_a_point_in_the_picture(hands, pad):
    view = look(hands)
    assert hands.type_text(view.id, "Point", ref=ref(view, "Name"), replace_all=True, intent="another name").ok
    view = look(hands)
    x, y, w, h = view.to_picture(next(e for e in view.elements.values() if e.name == "Greet").rect)
    done = hands.click(view.id, x=x + w / 2, y=y + h / 2, intent="press Greet")
    assert done.ok, done.text
    assert shows(hands, "Hello Point")


def test_she_presses_keys(hands, pad):
    view = look(hands)
    done = hands.press(view.id, ["ctrl", "g"], intent="the pad's shortcut")
    assert done.ok, done.text
    assert shows(hands, "Shortcut")


def test_she_scrolls_a_list(hands, pad):
    def rows():
        view = look(hands)
        return [e.name for e in view.elements.values() if e.name.startswith("Row ")], view
    before, view = rows()
    done = hands.scroll(view.id, "down", 5, ref=ref(view, before[0]))
    print("hands:", done.result, done.text[:200])
    assert done.ok, done.text


def test_said_in_so_many_words_she_clicks_and_types_where_the_pointer_is(hands, pad):
    """"Click this", "type …", "press ctrl g": aimed at the whole screen, at the place the reticle is on."""
    view = look(hands)
    assert hands.type_text(view.id, "Q", ref=ref(view, "Name"), replace_all=True, intent="a name to add to").ok
    view = look(hands)
    spots = {e.name: e.rect for e in view.elements.values() if e.name in ("Name", "Greet")}

    def at(name):
        seen = hands.see("screen", picture=False)
        assert seen.ok and seen.view is not None, seen.text
        x, y, w, h = spots[name]
        return seen.view, (x + w / 2 - seen.view.corner[0]) / seen.view.scale, (y + h / 2 - seen.view.corner[1]) / seen.view.scale
    with hands.at_a_word():
        screen, x, y = at("Name")
        done = hands.click(screen.id, x=x, y=y, intent="a click where the reticle is, as the person said")
        print("hands: by word, click:", done.result, done.text[:200])
        assert done.ok, done.text
        screen, x, y = at("Name")
        assert hands.press(screen.id, ["end"], intent="keys pressed, as the person said").ok        # wherever in the field the click fell
        screen, x, y = at("Name")
        typed = hands.type_text(screen.id, "By word", intent="typed where the cursor is, as the person said")
        print("hands: by word, typed:", typed.result, typed.text[:200])
        assert typed.ok, typed.text
        screen, x, y = at("Greet")
        assert hands.click(screen.id, x=x, y=y, intent="a click where the reticle is, as the person said").ok
    assert shows(hands, "Hello QBy word")


def test_she_types_no_password(hands, pad):
    view = look(hands)
    done = hands.type_text(view.id, "hunter2", ref=ref(view, "Password"), intent="sign in")
    assert not done.ok and done.result == "refused"


def test_she_runs_a_command_and_reads_its_answer(hands):
    done = hands.run("Write-Output (6 * 7)", intent="a sum")
    print("hands:", done.result, done.text[:300])
    assert done.ok and "42" in done.text


def test_she_writes_and_reads_a_file(hands, tmp_path):
    file = tmp_path / "note.txt"
    wrote = hands.write_file(str(file), "Kyoto, 5 January\n", intent="a note")
    assert wrote.ok, wrote.text
    assert file.read_text(encoding="utf-8").strip() == "Kyoto, 5 January" and "Kyoto" in hands.read_file(str(file)).text


def test_she_opens_an_app_and_brings_it_forward(hands, pad):
    opened = hands.open("notepad")
    assert opened.ok, opened.text
    ends = time.monotonic() + 20
    while time.monotonic() < ends and not any("Notepad" in w["title"] for w in hands.windows()):
        time.sleep(0.4)
    print("hands: open", [w["title"] for w in hands.windows()])
    assert hands.focus("Aurelia pad").ok and hands.windows()[0]["title"].startswith("Aurelia pad")
    assert hands.focus("Untitled - Notepad").ok and "Notepad" in hands.windows()[0]["title"]
    view = look(hands, "Untitled - Notepad")
    hands.press(view.id, ["alt", "f4"], intent="close it")


@pytest.fixture(scope="module")
def steps():
    from PySide6.QtCore import QObject
    from PySide6.QtWidgets import QApplication

    from aurelia.hud.steps import Steps
    app = QApplication.instance() or QApplication([])
    host = QObject()
    yield Steps(host)
    del app


def test_a_program_is_opened_by_what_people_call_it(hands, steps):
    """"Open the calculator", "open the registry editor": some by their short name, the rest as the Start menu lists them."""
    from aurelia.control import desktop
    from aurelia.mind.commands import understand
    print("hands: start menu", len(desktop._in_start_menu("notepad") and desktop._start_menu), sorted(desktop._start_menu)[:40])
    order = understand("open 7-Zip File Manager")
    name = order.text
    before = {w["title"] for w in hands.windows()}
    with hands.at_a_word():
        done = steps._opened(hands, name)
    ends = time.monotonic() + 15
    while time.monotonic() < ends and not any(("7-Zip" in w["title"] or "7zFM" in w["app"]) for w in hands.windows()):
        time.sleep(0.4)
    print("hands: opened by name", done.ok, done.text[:120], [w["title"] for w in hands.windows() if w["title"] not in before])
    assert done.ok and any(("7-Zip" in w["title"] or "7zFM" in w["app"]) for w in hands.windows() if w["title"] not in before)
    subprocess.run(["taskkill", "/IM", "7zFM.exe", "/F"], capture_output=True)
    with pytest.raises(ValueError):
        desktop.open_thing("Nothing of this name at all")


def test_a_window_is_moved_and_put_away_by_word(hands, pad, steps):
    from aurelia.mind.commands import understand

    def do(said):
        keys, _, words = understand(said).text.partition(" ")
        assert hands.focus("Aurelia pad").ok
        with hands.at_a_word():
            done = steps._press(hands, keys, words)
        time.sleep(1.0)
        if keys in ("win+left", "win+right"):
            from aurelia.control import desktop
            print("hands: half:", desktop.settle_half(keys[4:]), [(w["title"], w["rect"]) for w in hands.windows()[:3]])
        rect = next((w["rect"] for w in hands.windows() if w["title"].startswith("Aurelia pad")), None)
        print("hands: by word:", said, done.ok, done.text[:100], rect)
        assert done.ok, done.text
        return rect
    was = next(w["rect"] for w in hands.windows() if w["title"].startswith("Aurelia pad"))
    big = do("maximize this window")
    assert big[2] > was[2] * 1.4
    left = do("snap this to the left")
    assert left[0] < 40 and left[2] < big[2] * 0.75
    right = do("snap this to the right")
    assert right[0] > big[2] * 0.4 and right[2] < big[2] * 0.75


def test_words_are_found_and_changed_in_a_document(hands, steps, tmp_path):
    """"Replace Monday with Tuesday", in Notepad, with its own search."""
    file = tmp_path / "plan.txt"
    file.write_text("We meet on Monday at nine.\nBring the maps.\n", encoding="utf-8")
    assert hands.open(str(file)).ok
    ends = time.monotonic() + 20
    while time.monotonic() < ends and not any("plan" in w["title"] for w in hands.windows()):
        time.sleep(0.4)
    assert hands.focus("plan").ok
    with hands.at_a_word():
        done = steps._by_words(hands, "replace", "Monday", "Tuesday")
        print("hands: replaced", done.ok, done.text[:160])
        assert done.ok, done.text
        assert steps._press(hands, "ctrl+s", "saved").ok
    ends = time.monotonic() + 5
    while time.monotonic() < ends and "Tuesday" not in file.read_text(encoding="utf-8"):
        time.sleep(0.3)
    print("hands: the file now", repr(file.read_text(encoding="utf-8")))
    assert file.read_text(encoding="utf-8").replace("\r", "") == "We meet on Tuesday at nine.\nBring the maps.\n"


def test_a_stop_ends_a_command_at_once(hands):
    import threading
    threading.Timer(3, hands.stop).start()
    began = time.monotonic()
    try:
        done = hands.run("Start-Sleep -Seconds 40", timeout=50, intent="wait")
        assert not done.ok
    except Stopped:
        pass
    assert time.monotonic() - began < 15
    hands.begin()
    assert hands.run("Write-Output back", intent="again").ok


def test_what_was_asked_is_told_in_words():
    print("hands: asked", [(a.risk, a.title) for a in asked])
    assert all(a.title and a.reason for a in asked)
