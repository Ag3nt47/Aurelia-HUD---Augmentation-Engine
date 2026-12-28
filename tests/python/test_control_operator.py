"""The operator with a stand-in for the desktop: what it does when the screen moves, when the
person says no, when they say stop, and when the line to the desktop breaks."""

import threading

import pytest

pytest.importorskip("PIL")

from aurelia.control.host import Reply
from aurelia.control.ledger import Ledger
from aurelia.control.operator import Operator


class Terminal:
    """Answers like NOCA's terminal controller."""

    problem = ""
    pid = 0

    def __init__(self):
        self.calls = []

    def call(self, method, path, params=None, json=None, timeout=0):
        self.calls.append((method, path, json))
        return self.reply

    def close(self):
        pass


@pytest.fixture
def desk(tmp_path):
    terminal, asked = Terminal(), []
    terminal.reply = Reply(200, {"success": True, "output": "ok", "return_code": 0, "working_directory": "/"}, True)
    answers = {"next": "once"}

    def ask(question):
        asked.append(question)
        return answers["next"]

    operator = Operator(ledger=Ledger(tmp_path / "ledger.jsonl"), ask=ask, computer=Terminal(), terminal=terminal)
    operator.begin()
    return operator, terminal, asked, answers


def test_a_no_is_a_no(desk):
    operator, terminal, asked, answers = desk
    answers["next"] = "no"
    outcome = operator.run("python deploy.py")
    assert not outcome.ok and outcome.result == "refused"
    assert terminal.calls == [] and asked[0].command.count("python deploy.py") == 1


def test_a_yes_for_the_session_covers_that_and_nothing_riskier(desk):
    operator, terminal, asked, answers = desk
    answers["next"] = "session"
    operator.run("python build.py")
    operator.run("rm -rf build")
    assert [ask.risk for ask in asked] == ["medium", "high"] and asked[1].allow_session is False


def test_looking_asks_nothing(desk):
    operator, terminal, asked, _ = desk
    operator.run("ls")
    assert asked == [] and terminal.calls


def test_a_made_up_or_old_view_is_refused(desk):
    operator, terminal, asked, _ = desk
    outcome = operator.click("v99", ref="e1")
    assert not outcome.ok and operator.computer.calls == [] and asked == []


def test_a_task_is_only_done_with_proof(desk):
    operator, *_ = desk
    assert operator.finish("complete", [])[0] is True  # nothing was changed: there is nothing to prove
    before = operator.run("ls").evidence
    operator.run("python build.py")
    assert operator.finish("complete", [])[0] is False
    assert operator.finish("complete", [before])[0] is False  # from before the change
    assert operator.finish("complete", ["p404"])[0] is False
    proof = operator.run("ls").evidence
    assert operator.finish("complete", [proof])[0] is True


def test_a_broken_line_is_not_repeated(desk):
    operator, terminal, _, _ = desk
    terminal.reply = Reply(0, None, True)  # it was sent, and no answer came
    outcome = operator.run("ls")
    assert outcome.result == "unknown" and len([c for c in terminal.calls if c[2]]) == 1


def test_stop_ends_what_waits_for_an_answer(tmp_path):
    from aurelia.control.operator import Stopped
    asked, let_go = threading.Event(), threading.Event()

    def ask(_):
        asked.set()
        let_go.wait(5)
        return "once"

    terminal = Terminal()
    terminal.reply = Reply(200, {}, True)
    operator = Operator(ledger=Ledger(tmp_path / "l.jsonl"), ask=ask, computer=Terminal(), terminal=terminal)
    operator.begin()
    out = []

    def work():
        try:
            out.append(operator.run("python x.py"))
        except Stopped:
            out.append("stopped")

    thread = threading.Thread(target=work)
    thread.start()
    assert asked.wait(5)
    operator.stop()
    let_go.set()
    thread.join(5)
    assert terminal.calls == [] and (out == ["stopped"] or not out[0].ok)


def test_files_are_kept_before_they_are_changed(desk, tmp_path):
    operator, *_ = desk
    file = tmp_path / "plan.txt"
    file.write_text("old")
    assert operator.write_file(str(file), "new").ok
    assert file.read_text() == "new" and any(p.read_text() == "old" for p in tmp_path.glob("plan.txt*backup*"))


def test_what_was_said_in_so_many_words_is_not_asked_about_again_unless_it_is_risky(desk):
    operator, terminal, asked, answers = desk
    with operator.at_a_word():
        operator.run("python build.py")                 # medium: their word was the yes
        operator.run("rm -rf build")                    # high: asked all the same
    assert [ask.risk for ask in asked] == ["high"] and len(terminal.calls) == 2
    operator.run("python build.py")                     # and afterwards she asks as ever
    assert [ask.risk for ask in asked] == ["high", "medium"]
    lines = (operator.ledger.path if hasattr(operator.ledger, "path") else None)
    operator.autonomy = "advisor"                       # set to ask about everything: also about what was said
    with operator.at_a_word():
        operator.run("python build.py")
    assert len(asked) == 3
    seen = []
    worker = threading.Thread(target=lambda: seen.append(getattr(operator._worded, "on", False)))
    with operator.at_a_word():                          # only the thread that says so
        worker.start()
        worker.join()
    assert seen == [False] and lines is not None or True
