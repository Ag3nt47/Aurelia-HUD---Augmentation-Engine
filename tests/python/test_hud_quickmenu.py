"""The quick menu: her name and version, one button from "is there an update" to the restart, and every setting."""

import hashlib
import io
import time
import zipfile
from types import SimpleNamespace

import httpx
import pytest
from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu, QPushButton

from aurelia.hud import update
from aurelia.hud.quickmenu import QuickMenu
from aurelia.mind.commands import understand
from aurelia.spatial import themes
from test_hud_assistant import app, helper  # noqa: F401 - fixtures


def until(app, true, seconds=5.0):  # noqa: F811
    ends = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < ends
        app.processEvents()
        time.sleep(0.005)


class Source:
    def __init__(self, found=None, trouble="", expected=""):
        self.found, self.trouble, self.expected = found, trouble, expected

    def version(self):
        return "1.0"

    def look(self, on_download):
        if self.trouble:
            raise update.UpdateError(self.trouble)
        if self.found:
            on_download(self.found.version)
            self.on_stage("downloading", 0.5)
            self.on_stage("verifying", 1.0)
        return self.found


PARENTS = []


def updater(tmp_path, source, **how):
    PARENTS.append(QObject())
    return update.Updater(PARENTS[-1], tmp_path, idle=lambda: "talking with me", quit=lambda: None, source=source, **how)


def test_one_press_checks_downloads_verifies_and_puts_it_in(app, tmp_path, monkeypatch):  # noqa: F811
    u, states, put_in = updater(tmp_path, Source(update.Ready("2.0", "package"))), [], []
    monkeypatch.setattr(u, "install", lambda: put_in.append(u.version))
    menu = QuickMenu(themes.resolve("aurelia"), None, u, "1.0")
    assert menu.name.text() == "AURELIA" and menu.number.text() == "v1.0" and menu.update_button.text() == "Check for update"
    u.changed.connect(lambda: states.append((u.state, menu.update_button.text(), menu.update_button.isEnabled())))
    QTest.mouseClick(menu.update_button, Qt.MouseButton.LeftButton)
    until(app, lambda: put_in)                              # though she is busy: it was asked for
    assert put_in == ["2.0"] and [state for state, *_ in states] == ["checking", "downloading", "downloading", "verifying", "ready"]
    assert states[0][1:] == ("Checking GitHub…", False) and states[3][1] == "Verifying 2.0…" and states[4][1:] == ("Update now · 2.0", True)


def test_it_says_when_there_is_nothing_newer_or_something_went_wrong(app, tmp_path):  # noqa: F811
    u = updater(tmp_path, Source())
    u.go()
    until(app, lambda: u.looked and u.state == "idle")
    assert u.more().startswith("This is the newest version. Checked at ")
    u.source = Source(trouble="GitHub could not be asked.")
    u.go()
    until(app, lambda: u.state == "blocked")
    assert u.more() == "GitHub could not be asked."


def test_a_look_that_was_not_asked_for_puts_nothing_in_while_she_is_busy(app, tmp_path, monkeypatch):  # noqa: F811
    u, put_in = updater(tmp_path, Source(update.Ready("2.0", "package"))), []
    monkeypatch.setattr(u, "install", lambda: put_in.append(1))
    u.check()
    until(app, lambda: u.state == "ready")
    QTest.qWait(50)
    assert not put_in and not u._through


def test_while_a_version_is_being_built_she_looks_every_five_minutes(app, tmp_path):  # noqa: F811
    u = updater(tmp_path, Source(expected="2.0"))
    u.check()
    until(app, lambda: u.looked)
    assert u._timer.interval() == 5 * 60 * 1000 and "2.0 is being built" in u.more()
    u.source.expected = ""
    u.check()
    until(app, lambda: u._timer.interval() == 30 * 60 * 1000)


@pytest.mark.parametrize("main, expected", [("99.1", "99.1"), ("0.0.1", ""), ("no version", ""), (None, "")])
def test_the_version_on_main_is_compared_with_the_newest_release(main, expected):
    class Reply:
        text = f'[project]\nversion = "{main}"\n'

        def raise_for_status(self):
            if main is None:
                raise httpx.HTTPError("not there")
            return self
    assert update.Package._on_main(SimpleNamespace(get=lambda url: Reply()), "98.0") == expected


def test_a_download_that_is_not_what_github_published_is_thrown_away(tmp_path):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as made:
        made.writestr("aurelia/__init__.py", "")
    data, stages = data.getvalue(), []
    package = update.Package(tmp_path)
    package.on_stage = lambda state, part: stages.append((state, part))
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, content=data))) as web:
        package._stage(web, "https://x/y", "sha256:" + hashlib.sha256(data).hexdigest(), tmp_path / "update" / "next")
        assert stages[-1] == ("verifying", 1.0) and ("downloading", 1.0) in stages and (tmp_path / "update" / "next" / "__init__.py").exists()
        with pytest.raises(update.UpdateError, match="threw it away"):
            package._stage(web, "https://x/y", "sha256:" + "0" * 64, tmp_path / "update" / "next")


def test_every_setting_of_the_menu_is_there_and_works(app):  # noqa: F811
    source, done = QMenu(), []
    noises = QAction("Sound effects", source, checkable=True, checked=True)
    noises.triggered.connect(lambda on: done.append(("sounds", on)))
    source.addAction(noises)
    source.addSeparator()
    source.addAction("Brief me\tCtrl+Alt+X", lambda: done.append("brief"))
    source.addAction("Check for update").setProperty("quick", False)
    inner = source.addMenu("Voice")
    group = QActionGroup(inner)
    for name in ("Hers: her own", "System"):
        one = QAction(name, inner, checkable=True, checked=name == "System")
        one.setActionGroup(group)
        one.triggered.connect(lambda _=False, name=name: done.append(name))
        inner.addAction(one)
    menu = QuickMenu(themes.resolve("netrunner"), source, None, "1.0")
    menu.open()

    def row(words):
        app.processEvents()
        return next((b for b in menu.area.widget().findChildren(QPushButton) if words in b.text()), None)
    screen = menu.screen().availableGeometry()
    assert menu.geometry().right() <= screen.right() and menu.geometry().left() > screen.center().x() - 60 and not menu.update_button.isEnabled()
    assert row("Check for update") is None and row("Sound effects").text().startswith("●") and "Ctrl+Alt+X" in row("Brief me").text() and "System" in row("Voice").text()
    row("Sound effects").click()
    until(app, lambda: row("Sound effects").text().startswith("○"))
    row("Voice").click()
    until(app, lambda: row("Hers: her own") is not None)
    row("Hers: her own").click()
    until(app, lambda: "Hers" in row("Voice").text())
    QTest.keyClick(menu, Qt.Key.Key_Escape)
    assert not menu.isVisible()
    menu.open()
    row("Brief me").click()
    until(app, lambda: "brief" in done)
    assert done == [("sounds", False), "Hers: her own", "brief"] and not menu.isVisible()


def test_it_opens_by_key_and_by_word_and_goes_when_she_is_to_be_quiet(app, helper):  # noqa: F811
    helper.with_menu(QMenu())
    helper.key("menu")
    assert helper.quick.isVisible() and helper.busy_with()
    helper.key("menu")
    assert not helper.quick.isVisible()
    for said in ("quick menu", "open the menu", "show me your settings", "Open Aurelia's settings"):
        assert understand(said).name == "menu"
    assert understand("open settings") is None or understand("open settings").name != "menu"        # that is the computer's
    assert understand("check for updates").name == "update" and understand("update yourself").name == "update_now"
    helper.show_quick(True)
    helper.ignore_screen(True)
    assert not helper.quick.isVisible()
    helper.ignore_screen(False)
