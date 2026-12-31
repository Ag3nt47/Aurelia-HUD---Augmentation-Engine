"""Starts the storyline HUD.

    python -m aurelia.spatial                    host the scene bus and wait for storylines
    python -m aurelia.spatial --demo             also play a sample storyline, to see it work
    python -m aurelia.spatial --demo cards       linked cards: a table, a chart, numbers and a pipeline, then a newer version
    python -m aurelia.spatial --demo answers     cards that ask: changes to review, an approval, a vote and a form
    python -m aurelia.spatial --demo plan        a board, a task tree, a grid of checks and a schedule
    python -m aurelia.spatial --assistant        the whole assistant: reticle, storyboard, voice and hands (or: aurelia)
    python -m aurelia.spatial --theme netrunner  aurelia, netrunner, glassos, retro84, glass, or a token file

It lives in the notification area: brief me on the story so far, mute the voice, snooze, change
theme, clear the journal, quit. Needs PySide6; speech also needs the QtTextToSpeech add-on.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import sys
from datetime import time as clock_time
from pathlib import Path
from typing import Optional


def _quiet_hours(text: str) -> tuple[clock_time, clock_time]:
    try:
        start, end = text.split("-")
        return clock_time.fromisoformat(start.strip()), clock_time.fromisoformat(end.strip())
    except ValueError:
        raise argparse.ArgumentTypeError("give quiet hours as HH:MM-HH:MM, for example 22:00-07:00") from None


#: The sample storylines, by the name ``--demo`` takes. Each is a fixture of the scene contract.
#: A second file is a newer version of some windows, sent a while after the first.
DEMOS = {
    "story": ("scene-spawn.json", None),
    "cards": ("scene-spawn-cards.json", "scene-spawn-cards-update.json"),
    "answers": ("scene-spawn-cards-answer.json", None),
    "plan": ("scene-spawn-cards-plan.json", None),
}
DEMO_UPDATE_MS = 30000


def _assistant_menu(menu, assistant, settings) -> None:
    from PySide6.QtGui import QAction, QActionGroup

    from ..control.policy import AUTONOMY
    from ..mind.commands import Command

    menu.addSeparator()
    keyed = {menu.addAction(words, lambda name=name: assistant.key(name)): (words, name) for name, words in
             (("talk", "Talk or type"), ("menu", "Quick menu"), ("scan", "Mark everything on the screen"), ("board", "Live storyboard"), ("wrong", "That's wrong: take the next guess"), ("stop", "Stop everything"), ("reticle", "Reticle on or off"))}

    for action, (_, name) in keyed.items():
        action.setProperty("quick", name != "menu")       # it is there already

    def name_keys() -> None:  # those it really got: another app may have had the usual ones
        for action, (words, name) in keyed.items():
            action.setText(f"{words}\t{assistant.words(name)}".rstrip())

    assistant.changed.connect(name_keys)
    menu.addAction("Keys and commands", assistant.help)
    aside = QAction("Hide while another app is full screen", menu, checkable=True, checked=assistant.step_aside)

    def step_aside(on: bool) -> None:
        assistant.set_step_aside(on)
        settings.setValue("hide_for_full_screen", on)

    aside.toggled.connect(step_aside)
    menu.addAction(aside)
    ignore = QAction("Ignore the screen: no windows, no voice, no sounds", menu, checkable=True)
    ignore.triggered.connect(assistant.ignore_screen)
    menu.addAction(ignore)
    noises = QAction("Sound effects", menu, checkable=True, checked=assistant.sounds.on)
    noises.triggered.connect(assistant.set_sounds)
    menu.addAction(noises)
    hush = QAction("Speak only when spoken to", menu, checkable=True, checked=assistant.quiet)
    hush.triggered.connect(assistant.set_quiet)
    menu.addAction(hush)
    away = QAction("Look away", menu, checkable=True)
    away.triggered.connect(assistant.look_away)
    menu.addAction(away)

    def choices(title: str, names: dict[str, str], current, choose) -> None:
        inner = menu.addMenu(title)
        group = QActionGroup(inner)
        for name, words in names.items():
            action = QAction(words, inner, checkable=True)
            action.setActionGroup(group)
            action.setData(name)
            action.triggered.connect(lambda _=False, name=name: choose(name))
            inner.addAction(action)

        def show() -> None:
            for action in group.actions():
                action.setChecked(action.data() == current())
            away.setChecked(assistant.looks_away)
            ignore.setChecked(assistant.ignoring)
            noises.setChecked(assistant.sounds.on)
            hush.setChecked(assistant.quiet)

        assistant.changed.connect(show)
        show()

    def think(name: str) -> None:
        if assistant.set_brain(name):
            settings.setValue("brain", name)

    def free(level: str) -> None:
        assistant.set_autonomy(level)
        settings.setValue("autonomy", level)

    def listen(how: str) -> None:
        assistant.set_listening(how)
        settings.setValue("listen", how)

    instruments = QAction("Instruments around the edge", menu, checkable=True, checked=assistant.visor.on)

    def show_visor(on: bool) -> None:
        settings.setValue("visor", on)
        if on != assistant.visor.on:
            assistant.show_visor(on)

    instruments.toggled.connect(show_visor)
    menu.addAction(instruments)
    detail = QAction("A box about whatever I rest on", menu, checkable=True, checked=settings.value("details", True, bool))
    assistant.set_details(detail.isChecked())
    detail.triggered.connect(lambda on: (settings.setValue("details", on), assistant.set_details(on)))
    menu.addAction(detail)
    street_maps = QAction("Street maps (OpenStreetMap then sees the area you look at)", menu, checkable=True, checked=assistant.guide.foresight.streets)
    street_maps.triggered.connect(lambda on: assistant.guide.set_streets(on))
    menu.addAction(street_maps)
    for words, on, order in (("Look things up by herself while I rest on them", assistant.research.scholar.online, "research"), ("Keep a record of what she saw and did, on this computer", assistant.research.record.on, "record")):
        choice = QAction(words, menu, checkable=True, checked=on)
        choice.triggered.connect(lambda on, order=order: assistant.research.obey(Command(f"{order}_{'on' if on else 'off'}", "")))
        menu.addAction(choice)
    menu.addAction("What she can add to herself", lambda: assistant.research.obey(Command("abilities", "")))
    menu.addAction("Check her work", assistant.research.check)

    def folder() -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        from .paths import data_dir
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(data_dir())))

    menu.addAction("Open her folder (logs and crashes)", folder)

    def elsewhere() -> None:
        from PySide6.QtWidgets import QFileDialog

        from .paths import store_dir
        where = QFileDialog.getExistingDirectory(None, "Where her large files go: models, picture databases, the record", str(store_dir()))
        if where:
            assistant.research.obey(Command("store", where))

    menu.addAction("Put large files on another drive…", elsewhere)
    first = QAction("Before other programs when the computer is busy", menu, checkable=True, checked=assistant.priority.on)

    def go_first(on: bool) -> None:
        settings.setValue("first", on)
        assistant.set_first(on)

    first.triggered.connect(go_first)
    menu.addAction(first)
    if assistant.updater:
        updater = assistant.updater
        update = menu.addAction(updater.words(), updater.go)
        update.setProperty("quick", False)       # there it has a button of its own
        by_itself = QAction("Install updates by yourself when nothing is going on", menu, checkable=True, checked=updater.automatic)

        def alone(on: bool) -> None:
            updater.automatic = on
            settings.setValue("auto_update", on)

        by_itself.triggered.connect(alone)
        menu.addAction(by_itself)

        def name_update() -> None:
            update.setText(updater.words())
            update.setEnabled(updater.state not in ("checking", "downloading", "verifying", "installing"))

        updater.changed.connect(name_update)

    def show_choices() -> None:
        instruments.setChecked(assistant._wants_visor)
        street_maps.setChecked(assistant.guide.foresight.streets)

    assistant.changed.connect(show_choices)

    def keep(name: str, value) -> None:
        settings.setValue(name, value)
        assistant.changed.emit()

    assistant.guide.keep = keep
    choices("Bring things up by yourself", {"off": "Only when I ask", "show": "Maps, dates and what a task needs", "think": "That, and speak up when something connects"},
            lambda: assistant.guide.level, assistant.set_foresight)
    if (theirs := [feature for feature in assistant.features.all.values() if feature.title]):
        extras = menu.addMenu("Abilities")
        switches = {}
        for feature in theirs:
            switches[feature.key] = one = QAction(feature.title, extras, checkable=True, checked=feature.on)
            one.triggered.connect(lambda on, key=feature.key: assistant.features.switch(key, on))
            extras.addAction(one)
        assistant.changed.connect(lambda: [one.setChecked(assistant.features[key].on) for key, one in switches.items()])
    choices("Think with", {"auto": "A model on this computer, if there is one", "claude": "Claude (sends what you ask about to Anthropic)", "ollama": "Ollama on this computer",
                           "none": "No model"}, lambda: assistant.brain_choice, think)
    choices("Do without asking", {name: f"{name.capitalize()}: {words}" for name, words in AUTONOMY.items()}, lambda: assistant.operator.autonomy, free)
    choices("Voice", {"natural": "Aurelia's own (fetched once)", "system": "The computer's"}, lambda: assistant.voice_choice, assistant.set_voice)
    from ..mind import natural
    choices("How she sounds", {name: f"{name.capitalize()}: {words}" for name, (words, _) in natural.VOICES.items()}, lambda: natural.style.name, assistant.set_style)
    paces = {"1.0": "Calm", "1.1": "Lively", "1.2": "Quick", "1.35": "Very quick"}
    choices("How fast she speaks", paces, lambda: min(paces, key=lambda pace: abs(float(pace) - natural.style.pace)), lambda pace: assistant.set_style(pace=float(pace)))
    choices("Microphone", {"off": "Off", "hold": "While the command bar is open", "open": "Always, when called by name"}, lambda: assistant.listen, listen)


def main(argv: Optional[list[str]] = None) -> int:
    from .. import faults
    from . import themes
    from .wire_bus import DEFAULT_PORT
    from .. import __version__

    faults.watch()
    parser = argparse.ArgumentParser(prog="python -m aurelia.spatial", description="The Aurelia storyline HUD.")
    parser.add_argument("--theme", default=None, help=f"{', '.join(themes.THEMES)}, or the path of a token file")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="the scene bus port on this computer (default 8765)")
    parser.add_argument("--join", action="store_true", help="plug into a bus that is already running rather than hosting one")
    parser.add_argument("--mute", action="store_true", help="captions only, no voice")
    parser.add_argument("--talk-over-calls", action="store_true", help="keep her voice while another program uses the microphone (she keeps to captions then, otherwise)")
    parser.add_argument("--quiet", type=_quiet_hours, metavar="HH:MM-HH:MM", help="hours when storylines wait in the dock")
    parser.add_argument("--no-motion", action="store_true", help="no animation; also when the system asks for less motion")
    parser.add_argument("--no-journal", action="store_true", help="do not keep the story-so-far file")
    parser.add_argument("--demo", nargs="?", const="story", choices=list(DEMOS), metavar="NAME",
                        help=f"play a sample storyline once the HUD is up: {', '.join(DEMOS)} (default story)")
    parser.add_argument("--verbose", action="store_true")
    helper = parser.add_argument_group("the assistant")
    helper.add_argument("--assistant", action="store_true", help="put the reticle in place of the pointer, keep a live storyboard, talk and act")
    helper.add_argument("--profile", choices=["auto", "lite", "balanced", "full"], default="auto", help="how hard it may work this computer (default: it finds out)")
    helper.add_argument("--brain", choices=["auto", "claude", "ollama", "openai", "none"], help="auto uses a model on this computer when Ollama is running")
    helper.add_argument("--brain-model", default="", help="the model to use instead of the usual one")
    helper.add_argument("--brain-url", default="", help="the address of an OpenAI-compatible server; its key goes in AURELIA_BRAIN_KEY")
    helper.add_argument("--effort", choices=["low", "medium", "high"], default="medium", help="how long Claude thinks: low answers fastest")
    helper.add_argument("--autonomy", choices=["observer", "advisor", "assistant", "operator"], help="how much it does without asking (default assistant)")
    helper.add_argument("--pace", choices=["careful", "normal", "fast"], default="normal", help="how fast it moves the pointer")
    helper.add_argument("--listen", choices=["off", "hold", "open"], help="the microphone: never, while the command bar is open, or always (call it by name)")
    helper.add_argument("--private", action="append", default=[], metavar="WORD", help="never look at windows with this word in their name (can be given again)")
    helper.add_argument("--touch", choices=["auto", "on", "off"], default="auto", help="mark what is tapped instead of following a pointer (auto: when a finger is used, on Windows)")
    helper.add_argument("--calendar", action="append", default=[], metavar="FILE_OR_ADDRESS", help="an iCalendar file or private address to read your schedule from; kept for next time")
    helper.add_argument("--foresight", choices=["auto", "off", "show", "think"], help="what it brings up by itself: nothing; maps, dates and what a task needs; or also a remark of the model's (auto: that with a model on this computer)")
    helper.add_argument("--streets", action="store_true", help="street maps from OpenStreetMap, which then sees the area you look at")
    helper.add_argument("--no-research", action="store_true", help="look nothing up on the internet by herself")
    helper.add_argument("--no-record", action="store_true", help="keep no record of what she saw and did for a later check")
    helper.add_argument("--voice", choices=["natural", "system"], help="natural: Aurelia's own voice, fetched once; this is the default; system: the computer's")
    helper.add_argument("--no-sounds", action="store_true", help="no sound effects; also in the tray menu")
    helper.add_argument("--chatty", action="store_true", help="she says aloud what she finds by herself; without it she speaks when spoken to, and shows the rest")
    helper.add_argument("--no-visor", action="store_true", help="no instruments around the edge of the screen")
    helper.add_argument("--priority", choices=["first", "normal"], default="first", help="first: before other programs when the computer is busy")
    helper.add_argument("--no-updates", action="store_true", help="do not ask GitHub whether there is a newer version")
    helper.add_argument("--stay", action="store_true", help="stay over full-screen apps, whatever was chosen in the menu (the usual way)")
    helper.add_argument("--step-aside", action="store_true", help="hide while another app fills the screen, and give it the graphics card")
    helper.add_argument("--here", action="store_true", help="stay in this terminal and end with it (on Windows she otherwise runs apart from it)")
    helper.add_argument("--keep-pointer", action="store_true", help="show the system's pointer together with the reticle")
    options = parser.parse_args(argv)
    kept = bool(os.environ.get("AURELIA_KEPT"))         # someone reads this later, so it says when
    logging.basicConfig(level=logging.INFO if options.verbose else logging.WARNING, format="%(asctime)s %(name)s: %(message)s" if kept else "%(name)s: %(message)s")

    try:
        from PySide6.QtCore import QSettings, QTimer
        from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
        from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon
    except ImportError:
        print("The HUD needs PySide6:  python -m pip install \"PySide6-Essentials>=6.8\" websockets pydantic", file=sys.stderr)
        return 2
    from .briefing import BriefingPolicy
    from .comfort import less_motion
    from .journal import Journal
    from .narrator import default_voice
    from .scene_manager import SceneManager
    from .wire_client import WireClient

    faults.held("Python and what she is made of")
    app = QApplication(sys.argv[:1])
    faults.held("Qt")
    app.setApplicationName("Aurelia HUD")
    app.setOrganizationName("Aurelia")
    app.setQuitOnLastWindowClosed(False)
    settings = QSettings()
    theme = options.theme or settings.value("theme", "aurelia")
    try:
        themes.resolve(theme)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    policy = BriefingPolicy(muted=options.mute or settings.value("muted", False, type=bool))
    if options.quiet:
        policy.quiet_from, policy.quiet_to = options.quiet
    if options.assistant:
        from ..mind import card
        from .paths import store_dir
        card.prepare(store_dir() / "abilities" / "card")        # before anything loads the library her voice and her networks run in
    # Aurelia's own voice, when it was chosen and is on this computer; chosen anew, it is fetched below.
    wanted_voice = options.voice or settings.value("voice", "natural")
    own_voice = False
    if options.assistant and wanted_voice == "natural":
        from ..mind.natural import choose, installed, ready
        choose(str(settings.value("voice_name", "")), float(settings.value("voice_pace", 0) or 0))
        own_voice = ready()
        if not options.voice and not installed():
            wanted_voice = "system"     # nobody chose it, so nobody is told that it is missing
    manager = SceneManager(theme, policy=policy, voice=default_voice(own_voice), journal=Journal(enabled=not options.no_journal), motion=not (options.no_motion or less_motion()))
    client = WireClient(host_bus=not options.join, port=options.port)
    faults.held("the windows' manager")
    assistant = None
    if options.assistant:
        from ..hud.assistant import Assistant, outside_only
        faults.held("the assistant's parts being read")
        assistant = Assistant(
            manager, stored=lambda name, default: settings.value(name, default, type=bool), profile=options.profile, brain=options.brain or settings.value("brain", "auto"), brain_model=options.brain_model, brain_url=options.brain_url,
            effort=options.effort, autonomy=options.autonomy or settings.value("autonomy", "assistant"), pace=options.pace,
            listen=options.listen or settings.value("listen", "hold"), private=tuple(options.private), replace_cursor=not options.keep_pointer, touch=options.touch,
            step_aside=options.step_aside or not options.stay and settings.value("hide_for_full_screen", False, type=bool),
            keep_story=not options.no_journal, visor=not options.no_visor and settings.value("visor", True, type=bool),
            foresight=options.foresight or settings.value("foresight", "auto"), street_maps=options.streets or settings.value("streets", False, type=bool),
            calendars=tuple(options.calendar), first=options.priority != "normal" and settings.value("first", True, type=bool),
            updates="off" if options.no_updates else "auto" if settings.value("auto_update", True, type=bool) else "ask", natural_voice=own_voice, research=settings.value("research", True, type=bool) and not options.no_research, record=settings.value("record", True, type=bool) and not options.no_record, sounds=settings.value("sounds", True, type=bool) and not options.no_sounds, quiet=settings.value("quiet", True, type=bool) and not options.chatty, wakes=True, quit=app.quit)
        assistant.mind_calls = not options.talk_over_calls
        if wanted_voice == "natural" and not own_voice:
            QTimer.singleShot(3000, lambda: assistant.set_voice("natural"))
        client.message.connect(lambda message: outside_only(message) and manager.handle(message))
        manager.outbound.connect(lambda message: outside_only(message) and client.send(message))
    else:
        client.message.connect(manager.handle)
        manager.outbound.connect(client.send)
    client.refused.connect(lambda reason: print(f"The scene bus refused the HUD: {reason}", file=sys.stderr))
    client.start()

    pixmap = QPixmap(64, 64)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QColor("#00f0ff"))
    painter.setBrush(QColor("#0a0e14"))
    painter.drawEllipse(6, 6, 52, 52)
    painter.setBrush(QColor("#00f0ff"))
    painter.drawEllipse(24, 24, 16, 16)
    painter.end()
    tray = None
    if assistant or QSystemTrayIcon.isSystemTrayAvailable():       # the quick menu shows it too, where there is no tray
        menu = QMenu()
        menu.addAction("Brief me on the story so far", manager.brief_me)
        mute = QAction("Voice off", menu, checkable=True, checked=policy.muted)

        def set_muted(muted: bool) -> None:
            manager.set_muted(muted)
            settings.setValue("muted", muted)

        mute.toggled.connect(set_muted)
        menu.addAction(mute)
        menu.addAction("Snooze for 30 minutes", lambda: manager.snooze(30))
        theme_menu = menu.addMenu("Theme")

        def set_theme(name: str) -> None:
            manager.set_theme(name)
            settings.setValue("theme", name)
            if assistant:
                assistant.set_theme()

        for name in themes.THEMES:
            theme_menu.addAction(name.capitalize(), lambda name=name: set_theme(name))
        menu.addAction("Clear the storyline journal", manager.journal.clear)
        if assistant:
            _assistant_menu(menu, assistant, settings)
        menu.addSeparator()
        menu.addAction("Quit Aurelia HUD", app.quit)
        if assistant:
            assistant.with_menu(menu)
    if QSystemTrayIcon.isSystemTrayAvailable():
        tray = QSystemTrayIcon(QIcon(pixmap), app)
        tray.setContextMenu(menu)
        tray.setToolTip(f"Aurelia {__version__}")
        if assistant:           # a click opens the quick menu, the other button the plain one
            tray.activated.connect(lambda how: how == QSystemTrayIcon.ActivationReason.Trigger and assistant.quick.toggle())
        tray.show()

    if options.demo:
        fixtures = Path(__file__).resolve().parents[2] / "wire" / "scene" / "v1" / "fixtures"
        first, later = DEMOS[options.demo]
        try:
            scene = json.loads((fixtures / first).read_text(encoding="utf-8"))
            update = json.loads((fixtures / later).read_text(encoding="utf-8")) if later else None
        except (OSError, ValueError):
            print(f"The sample storyline was not found in {fixtures}.", file=sys.stderr)
        else:
            scene.pop("anchor", None)  # open around the pointer, wherever it is
            QTimer.singleShot(900, lambda: manager.handle({**scene, "provider": "demo"}))
            if update:
                # A newer version of two cards, to show them change where they stand.
                QTimer.singleShot(DEMO_UPDATE_MS, lambda: manager.handle({**update, "provider": "demo"}))

    if assistant:
        QTimer.singleShot(0, assistant.start)

    def shutdown() -> None:
        if assistant:
            assistant.close()
        manager.shutdown()
        client.stop()

    app.aboutToQuit.connect(shutdown)
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    wake = QTimer()
    wake.start(250)
    wake.timeout.connect(lambda: None)  # lets Ctrl+C reach Python while Qt's loop runs
    if faults.NOTE:
        from PySide6.QtCore import QTimer as _Later
        for after in (0, 2, 5, 10, 20, 30):
            _Later.singleShot(after * 1000 + 50, lambda after=after: faults.held(f"{after} s of running", 2.0))
    return app.exec()


def assistant_main() -> int:
    """The ``aurelia`` command."""
    if sys.platform == "win32" and not {"--here", "-h", "--help", "--verbose"} & set(sys.argv[1:]):
        from ..keeper import launch
        return launch(sys.argv[1:])
    return main(["--assistant", *sys.argv[1:]])


if __name__ == "__main__":
    if sys.platform == "win32" and sys.argv[1:2] == ["--assistant"] and os.environ.get("AURELIA_RECEIPT") and not os.environ.get("AURELIA_KEPT"):
        from ..keeper import main as keep       # put in by an update from a version that knew of no keeper
        sys.exit(keep(sys.argv[2:]))
    sys.exit(main())
