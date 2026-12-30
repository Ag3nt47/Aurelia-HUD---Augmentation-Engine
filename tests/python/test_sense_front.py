"""The window in front, and what can be read where the keyboard is, on Windows: its answers are made up here."""

from types import SimpleNamespace

from aurelia.sense.elements import UiaElements
from aurelia.sense.front import Front, WindowsFront
from aurelia.sense.privacy import Privacy


class Screen:
    def __init__(self, title="bash", kind="CASCADIA", pid=50, handle=9):
        self.said, self.sort, self.process, self.handle = title, kind, pid, handle
        self.user = SimpleNamespace(GetForegroundWindow=lambda: self.handle, IsHungAppWindow=lambda handle: False)

    top = lambda self, handle: handle
    pid = lambda self, handle: self.process
    title = lambda self, handle: self.said
    kind = lambda self, handle: self.sort


def front(screen, app="WindowsTerminal"):
    made = WindowsFront.__new__(WindowsFront)
    made._screen, made._privacy, made._own, made._shell = screen, Privacy(), {1}, UiaElements.SHELL
    made._names, made._name = {50: app}, UiaElements._app
    return made.now()


def test_the_window_in_front():
    assert front(Screen()) == Front("WindowsTerminal", "bash", 9)
    assert front(Screen(kind="ConsoleWindowClass"), "python").app == "Console"
    assert front(Screen(pid=1)) is None and front(Screen(handle=0)) is None           # her own, or none at all
    assert front(Screen("Vault - Bitwarden")) == Front("", "", 9, True)
    assert front(Screen("Program Manager", "Progman")) == Front("Desktop", "", 9)


def finder(screen, lines, secret=False):
    made = UiaElements.__new__(UiaElements)
    ranges = SimpleNamespace(Length=len(lines), GetElement=lambda n: SimpleNamespace(GetText=lambda most: lines[n]))
    pattern = SimpleNamespace(QueryInterface=lambda kind: SimpleNamespace(GetVisibleRanges=lambda: ranges))
    node = SimpleNamespace(GetCurrentPattern=lambda number: pattern)
    made._screen, made._names, made.own, made.privacy, made._ask = screen, {50: "WindowsTerminal"}, {1}, Privacy(), None
    made._uia, made._auto = SimpleNamespace(IUIAutomationTextPattern=None), SimpleNamespace(GetFocusedElementBuildCache=lambda ask: node)
    made._read = lambda node: {"secret": secret, "pid": 50}
    return made


def test_what_stands_where_the_keyboard_is_comes_line_by_line_and_without_secrets():
    assert finder(Screen(), ["$ make\r\n", "password: hunter22\r\n", "make: *** [all] Error 1"]).in_use() == ("WindowsTerminal", "bash", "$ make\n[redacted]\nmake: *** [all] Error 1")


def test_password_fields_private_windows_and_her_own_are_not_read():
    assert finder(Screen(), ["x"], secret=True).in_use() is None
    assert finder(Screen("Vault - Bitwarden"), ["x"]).in_use() is None and finder(Screen(pid=1), ["x"]).in_use() is None
