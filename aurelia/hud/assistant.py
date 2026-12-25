"""Ties the assistant to the HUD: senses, reticle, storyboard, conversation, voice and hands.

Everything drawn is touched on Qt's thread only. The senses, the operator, the conversation and the
listener each run elsewhere and reach this object through signals.
"""

from __future__ import annotations

import logging
import math
import os
import threading
import time
from typing import Any, Optional

from PySide6.QtCore import QObject, QRectF, QTimer, Signal
from PySide6.QtGui import QCursor

from ..control.ledger import Ledger
from ..control.operator import Ask, Operator
from ..control.policy import AUTONOMY
from ..mind.braid import Braid, topic
from ..mind.brain import BrainError, choose_brain
from ..mind.commands import Command, called, understand
from ..mind.consilium import Answer, Consilium
from ..mind.conversation import SMALL_SYSTEM, SYSTEM, Conversation
from ..mind.tools import ESSENTIAL, Hands, Memory, definitions
from ..mind.understanding import Attention, attend
from ..mind.voice import Hearing, Microphone, Speaker, open_ear
from ..reticle import space
from ..reticle.annotate import Marks
from ..reticle.motion import Timing
from ..reticle.window import Reticle
from ..sense.privacy import Privacy
from ..sense.process import Senses
from ..sense.profile import Profile, pick
from ..sense.watch import Focus
from ..spatial.comfort import less_motion, on_motion_change
from ..spatial.narrator import SilentVoice, default_voice
from ..spatial.paths import data_dir
from ..spatial.scene_manager import SceneManager
from ..spatial.schema import SceneError, accept
from ..spatial.storyteller import Story
from .ask import Asker
from .bar import CommandBar
from .fullscreen import open_fullscreen
from .hotkeys import Hotkeys
from .storyboard import Storyboard

log = logging.getLogger("aurelia.hud")
OWN = "aurelia-"                 # storylines the HUD opens itself; no provider may use such an id
DWELL_S = 0.9                    # resting this long on something is reading it
INSIGHT_EVERY_S = 18.0
_DEICTIC = ("this", "that", "these", "those", "here", "screen", "see", "look", "it ", "it?", "window", "page", "picture", "image", "what")


class Assistant(QObject):
    _focus = Signal(object)
    _tell = Signal(str, object)
    _doing = Signal(str, object)
    _question = Signal(object, object)
    _mark = Signal(str, object, str, str)
    _scene = Signal(object)
    _heard = Signal(str, bool)
    _began = Signal()
    _level = Signal(float)
    _warp = Signal(int, int)
    #: The brain, the level of freedom or the profile changed: the menu shows it.
    changed = Signal()

    def __init__(self, manager: SceneManager, *, profile: str = "auto", brain: str = "auto", brain_model: str = "", brain_url: str = "", effort: str = "medium",
                 autonomy: str = "assistant", pace: str = "normal", listen: str = "hold", private: tuple[str, ...] = (), replace_cursor: bool = True, touch: str = "auto",
                 step_aside: bool = True, keep_story: bool = True, voice=None, make_brain=None, hotkeys: bool = True, fullscreen=None) -> None:
        super().__init__(manager)
        self.manager, self.profile = manager, pick(profile) if not isinstance(profile, Profile) else profile
        self.privacy = Privacy(private)
        self.brain_choice, self._model, self._url, self._effort, self._make_brain = brain, brain_model, brain_url, effort, make_brain
        tokens, home = manager.tokens, data_dir()
        self._boxes: list[tuple[int, int, int, int]] = []       # everything drawn, for pictures
        self._marked: list[tuple[int, int, int, int]] = []
        self._solid: list[tuple[int, int, int, int]] = []       # what takes clicks, for the operator
        self.braid = Braid(home / "storyboard.json" if keep_story else None)
        self.memory = Memory(home / "memory.md")
        self.reticle = Reticle(tokens, hz=self.profile.pointer_hz, motion=manager.motion, replace_cursor=replace_cursor, touch=touch,
                               timing=Timing(ghosts=self.profile.ghosts))
        self.marks = Marks(tokens, self, self._redraw)
        self.board = Storyboard(self.braid, tokens)
        self.bar = CommandBar(tokens)
        self.asker = Asker(tokens)
        self.senses = Senses(self.profile, on_focus=self._focus.emit, own=lambda: self._boxes, hide=private)
        self.operator = Operator(ledger=Ledger(home / "ledger.jsonl"), ask=self._ask_person, autonomy=autonomy, pace=pace, look=self._picture_of,
                                 identify=self.senses.what, tell=self._doing.emit, own=lambda: self._solid, own_pids={os.getpid()}, privacy=self.privacy,
                                 glide=self._glide)
        self.consilium = Consilium(home / "consilium", ask_person=self._ask_share)
        self.hands = Hands(self.operator, self.braid, self.memory, mark=self._mark.emit, show=self._show_card, consult=self._consult,
                           sees=lambda: bool(self.talk.brain and self.talk.brain.sees))
        self.talk = Conversation(None, self.hands, context=self._context, tell=self._tell.emit)
        self._real_voice, self._no_voice = voice or default_voice(), SilentVoice()
        self.speaker = Speaker(self, started=self._speaking, quiet=self._fell_silent)
        self.hearing = Hearing(lambda: open_ear(self.profile.hearing_model, self.profile.threads), heard=self._heard.emit, began=self._began.emit, level=self._level.emit)
        self.listen = listen
        self.microphone: Optional[Microphone] = None
        self.keys = Hotkeys() if hotkeys else None
        self.step_aside = step_aside            # for games and other full-screen apps
        self.fullscreen = fullscreen or open_fullscreen()
        self.aside = 0                          # the full-screen window it has made way for
        self._stay_with = 0                     # the one it was called back over
        self._was_on = self._board_was = False
        self._away = False                      # asked not to look
        self._beats = self._quarters = 0

        self.attention: Optional[Attention] = None
        self._bar_about: Optional[tuple] = None  # what was under the reticle when the bar opened
        self._meant: Optional[tuple] = None
        self._on: Optional[Focus] = None
        self._since = 0.0
        self._woven: Optional[tuple] = None
        self._answers: dict[int, tuple[threading.Event, list]] = {}
        self._asked: Optional[Ask] = None
        self._told: set[tuple] = set()
        self._last_insight = 0.0
        self._brief_from = time.time()
        self._cards = 0
        self._held_tour = False
        self._sent_braid = -1
        self._sent_picture = ""
        self._shown_things: dict[str, str] = {}

        self._focus.connect(self._on_focus)
        self._tell.connect(self._on_tell)
        self._doing.connect(self._on_doing)
        self._question.connect(self._on_question)
        self._mark.connect(lambda kind, rect, note, tone: self.marks.add(kind, rect, text=note, severity=tone))
        self._scene.connect(self._on_scene)
        self._heard.connect(self._on_heard)
        self._began.connect(self._on_began)
        self._level.connect(self._on_level)
        self._warp.connect(lambda x, y: QCursor.setPos(space.from_pixels((x, y, 0, 0)).topLeft().toPoint()))
        self.reticle.moved.connect(self._on_moved)
        self.reticle.placed.connect(self._drawn)
        self.reticle.clicked.connect(self.senses.clicked)
        on_motion_change(lambda: self.reticle.set_motion(manager.motion and not less_motion()))
        self.bar.said.connect(self._typed)
        self.bar.closed.connect(lambda: self._listening(False))
        self.board.chosen.connect(lambda name: self.hear(f"Tell me where “{name}” stands.", typed=True))
        manager.outbound.connect(self._on_outbound)
        if self.keys:
            self.keys.pressed.connect(self.key)
        self._slow = QTimer(self)
        self._slow.setInterval(250)
        self._slow.timeout.connect(self._tick)
        self._rare = QTimer(self)
        self._rare.setInterval(3000)
        self._rare.timeout.connect(self._tidy)

    # -- on and off ----------------------------------------------------------------------------------
    def start(self) -> None:
        self.set_brain(self.brain_choice)
        self.reticle.start()
        self._redraw()          # before the first look, or the reticle would lock onto itself
        self.senses.start()
        self.talk.start()
        self._slow.start()
        self._rare.start()
        if self.keys:
            self.keys.start()
            if "stop" in self.keys.missing:
                self.say("Other apps hold my stop keys. Say or type stop, or use the menu.")
        self.changed.emit()
        if self.listen == "open":
            self.set_listening("open")
        lost = self.operator.ledger.unfinished
        if lost:
            self.say(f"I was cut off last time while I was about to {lost[-1]['kind'].replace('_', ' ')} something. I do not know whether it happened, so please check.")
        self._welcome()

    def close(self) -> None:
        """Gives the pointer back first: whatever else goes wrong, the computer can be used."""
        self.reticle.close()
        self._slow.stop()
        self._rare.stop()
        self.talk.close()
        self._release_all("no")
        self.speaker.stop()
        self.hearing.stop()
        if self.microphone:
            self.microphone.close()
        if self.keys:
            self.keys.stop()
        self.senses.stop()
        self.operator.close()
        self.braid.save()
        for piece in (self.board, self.bar):
            piece.hide()
        self.marks.clear()

    def set_theme(self) -> None:
        tokens = self.manager.tokens
        for piece in (self.reticle, self.board, self.bar):
            piece.set_tokens(tokens)
        self.marks.tokens = self.asker.tokens = tokens

    # -- choices ------------------------------------------------------------------------------------------
    def set_brain(self, choice: str) -> bool:
        small = self.profile.name != "full"
        try:
            local = choice in ("auto", "ollama")
            system, tools = (SMALL_SYSTEM, definitions(ESSENTIAL)) if local and small else (SYSTEM, definitions())
            system += "\n\n" + self._card_guide(short=local and small)
            kept = self.memory.lines()
            if kept:
                system += "\n\nWhat they asked you to remember:\n" + "\n".join(f"- {line}" for line in kept[-40:])
            brain = self._make_brain(system, tools) if self._make_brain else choose_brain(choice, system, tools, self.profile, model=self._model, base_url=self._url, effort=self._effort)
        except BrainError as error:
            self.say(str(error))
            return False
        self.talk.brain, self.brain_choice, self._sent_braid = brain, choice, -1
        self.changed.emit()
        return True

    @staticmethod
    def _card_guide(short: bool) -> str:
        if short:
            return ("Cards for show are written in OpenUI Lang, one statement a line, for example:\n"
                    'root = Scene("Costs", [w])\nw = Window("costs", "Costs", body)\n'
                    'body = EntityCard("generic", "Falcon", "due Friday", [EntityField("budget", "Budget", "$5,900"), EntityField("owner", "Owner", "Priya")])\n'
                    "Other bodies: Timeline([TimelineEvent(id, time, label)]), Table, Steps, Chart. An error message tells you what to put right.")
        from ..openui import scene_prompt
        guide = scene_prompt()
        # The language's own guide says the whole answer is a program; here only the card is.
        start = guide.find("## Syntax")
        return "The ui given to show is written in OpenUI Lang. Only that input is; your spoken words are plain.\n\n" + guide[max(0, start):]

    def set_autonomy(self, level: str) -> None:
        self.operator.autonomy = level
        self.say({"observer": "I will only look.", "advisor": "I will ask before every step.", "assistant": "I will do the routine and ask before anything that matters.",
                  "operator": "I will ask only before what cannot be undone or reaches other people."}[level])
        self.changed.emit()

    def set_listening(self, how: str) -> None:
        """``off``, ``hold`` (only while the bar is open) or ``open`` (always, by name)."""
        self.listen = how
        self._listening(how == "open")

    def _listening(self, on: bool) -> bool:
        if not on and self.listen != "open":
            self.hearing.hold(False)
            self.hearing.mode = "off"
            if self.microphone:
                self.microphone.close()
            return False
        if self.listen == "off":
            return False
        try:
            self.hearing.start()
            if self.hearing.problem:
                return False
            if self.microphone is None:
                self.microphone = Microphone(self.hearing.feed)
            self.microphone.open()
            self.hearing.mode = "open"
            return True
        except Exception as error:
            log.info("There is no listening: %s", error)
            return False

    # -- saying ----------------------------------------------------------------------------------------------
    def say(self, sentence: str) -> None:
        self.speaker.say(sentence)

    # The speaker's voice: the real one unless the HUD is muted.
    def speak(self, text: str, done, hold_ms: Optional[int] = None) -> None:
        loud = not self.manager.policy.muted and getattr(self._real_voice, "spoken", False)
        (self._real_voice if loud else self._no_voice).speak(text, done, hold_ms)

    def _speaking(self, sentence: str) -> None:
        if self.manager.director.active and not self.manager.director.paused:
            self.manager.director.toggle_pause()  # one voice at a time; it goes on afterwards
            self._held_tour = True
        self.hearing.detector.guard = 2.6
        self.hearing.spoken.append(sentence)
        self.manager.caption.say(sentence, footnote=self._sent_picture, controls=False)

    def _fell_silent(self) -> None:
        self.hearing.detector.guard = 1.0
        self.hearing.exchange()
        self._sent_picture = ""
        if self._held_tour:
            self._held_tour = False
            if self.manager.director.active and self.manager.director.paused:
                self.manager.director.toggle_pause()
                return
        caption = self.manager.caption
        if not self.manager.director.active and not caption.controls:
            caption.say(caption.sentence, footnote=caption.footnote, controls=False, linger_ms=4500)
            caption._typed = len(caption.sentence)

    def stop(self) -> None:
        self._no_voice.stop()
        self._real_voice.stop()

    def _welcome(self) -> None:
        """Once, the first time: a reticle alone does not say what it is for."""
        seen = data_dir() / "welcomed"
        if seen.exists():
            return
        try:
            seen.parent.mkdir(parents=True, exist_ok=True)
            seen.touch()
        except OSError:
            pass
        self.help(f"Hello, I am Aurelia. Rest on anything and I will keep track of it. Press {self.words('talk') or 'the icon in the tray'} to talk to me.")

    def words(self, name: str) -> str:
        """The keys that do this, or nothing."""
        return self.keys.words[name] if self.keys else ""

    def help(self, sentence: str = "These are my keys, and what you can say.") -> None:
        rows = {"Talk or type": "talk", "Stop everything": "stop", "Hold on to it": "pin", "Wider": "widen", "Narrower": "narrow",
                "Storyboard": "board", "Reticle": "reticle"}
        rows = {label: self.words(name) or "in the menu" for label, name in rows.items()}
        rows |= {"“Brief me”": "the story so far", "“Compare these”": "what disagrees", "“Note that …”": "kept on the board", "“Look away”": "I stop looking"}
        rows["Thinking"] = self.talk.brain.name if self.talk.brain else "no model yet"
        self._scene.emit(Story(f"{OWN}help", "Aurelia", ttl_seconds=90).entity("help", "What I answer to", "generic", "Aurelia", rows).build())
        self.say(sentence)

    # -- hearing ----------------------------------------------------------------------------------------------
    def _on_level(self, level: float) -> None:
        self.reticle.set_level(level if self.hearing.detector.speaking else 0.0)
        if self.bar.isVisible():
            self.bar.set_level(level)

    def _on_began(self) -> None:
        """Someone starts to speak: Aurelia gives way at once."""
        self._make_ready()
        self.reticle.set_state("listen")
        cut = self.speaker.stop()
        if cut is not None:
            self.talk.cut_off(cut)

    def _on_heard(self, text: str, addressed: bool) -> None:
        self.reticle.set_state("seek" if not self.talk.busy else "think")
        in_bar = self.bar.isVisible()
        if not (addressed or in_bar):
            return
        self.bar.heard(text)
        if in_bar:
            self._meant = self._bar_about
        self.hear(text, typed=False)
        if in_bar:
            QTimer.singleShot(500, self.bar.dismiss)

    def _typed(self, text: str) -> None:
        self._meant = self._bar_about
        self.hear(text, typed=True)

    def hear(self, text: str, *, typed: bool) -> None:
        """Something the person said or typed: an order to the HUD, or something to think about."""
        text = called(text)[1]
        order = understand(text)
        if order is not None and self._obey(order, typed):
            return
        if not text:
            self.say("Yes?")
            return
        cut = self.speaker.stop()
        if cut is not None:
            self.talk.cut_off(cut)
        if self.talk.brain is None and self.brain_choice == "auto":
            self.set_brain("auto")  # Ollama may have been started since
        self.reticle.set_state("think")
        self.talk.hear(text)

    def _make_ready(self) -> None:
        brain = self.talk.brain
        if brain is not None and not self.talk.busy:
            threading.Thread(target=brain.warm, name="aurelia-warm", daemon=True).start()

    def _obey(self, order: Command, typed: bool) -> bool:
        name = order.name
        if name in ("yes", "no"):
            if self.asker.card is None:
                return False
            if name == "yes" and self._asked and self._asked.risk == "high" and not typed:
                self.say("That one needs a click or a typed yes.")
                return True
            self.asker.card.answer("once" if name == "yes" else "no")
        elif name == "stop":
            self.stop_everything(quiet=self.speaker.current is not None and not self.talk.busy)
        elif name == "help":
            self.help()
        elif name == "brief":
            self.brief()
        elif name == "what":
            if self.talk.brain is not None:
                return False
            self.say(f"That is {self.attention.line()}." if self.attention else "The reticle is on nothing I can name.")
        elif name == "compare":
            found = self.braid.notable()
            if self.talk.brain is not None:
                return False
            for line in [self.braid.say(c) for c in found[:4]] or ["I see nothing yet that belongs together. Rest on both things for a moment."]:
                self.say(line)
        elif name in ("pin", "unpin"):
            self.senses.ask(name)
        elif name in ("widen", "narrow"):
            self.senses.ask("climb", 1 if name == "widen" else -1)
        elif name == "away":
            self.look_away(True)
        elif name == "back":
            self.look_away(False)
        elif name == "board":
            self.toggle_board()
        elif name == "forget":
            self.braid.clear()
            self._told.clear()
            self.say("The storyboard is clear.")
        elif name == "clear_marks":
            self.marks.clear()
        elif name in ("mute", "unmute"):
            self.manager.set_muted(name == "mute")
            self.say("Captions only." if name == "mute" else "I am back.")
        elif name == "note":
            where = self.attention.subject if self.attention and self.attention.subject else topic(order.text)
            made = self.braid.add(where, order.text, kind="said")
            self.say(" ".join(["Noted.", *(self.braid.say(c) for c in made if c.kind in ("conflict", "change"))]))
        elif name == "remember":
            self.memory.add(order.text)
            self.say("I will remember that.")
        elif name == "consult":
            question = order.text or (self.attention.line() if self.attention else "What should I look at next?")
            threading.Thread(target=lambda: self._tell.emit("say", self._consult(question, self.braid.words(4, 4))[1]), daemon=True).start()
        elif name == "autonomy":
            level = order.text.lower()
            order_of = list(AUTONOMY)
            if order_of.index(level) > order_of.index(self.operator.autonomy) and not typed:
                self.say("To give me more freedom, type it or use the menu.")  # a voice on the radio must not
            else:
                self.set_autonomy(level)
        else:
            return False
        return True

    def key(self, name: str) -> None:
        if self.aside and name in ("talk", "reticle"):
            self.come_back(stay=True)
            if name == "reticle":
                return
        if name == "talk":
            if self.bar.isVisible():
                self.bar.dismiss()
            else:
                self._make_ready()
                about = self._on.target.rect if self._on and self._on.target else None
                self._bar_about = (self.attention, self._on)  # what "this" means, though the bar may now cover it
                self.bar.open(self.attention.thing if self.attention else "", self._listening(True), space.from_pixels(about) if about else None)
                self._redraw()
        elif name == "pin":
            self.senses.ask("unpin" if self._on and self._on.pinned else "pin")
        elif name in ("widen", "narrow"):
            self.senses.ask("climb", 1 if name == "widen" else -1)
        elif name == "board":
            self.toggle_board()
        elif name == "reticle":
            self.toggle_reticle()
        elif name == "stop":
            self.stop_everything()

    def toggle_board(self) -> None:
        self.board.hide() if self.board.isVisible() else self.board.show_board()
        self._redraw()

    def toggle_reticle(self) -> None:
        self.reticle.stop() if self.reticle.on else self.reticle.start()
        self._redraw()
        self.changed.emit()

    # -- out of the way --------------------------------------------------------------------------------------
    def _mind_games(self) -> None:
        """Makes way for a full-screen app, and comes back when it is gone from the front."""
        front = self.fullscreen.window() if self.step_aside else 0
        if self.aside:
            if not front:
                self.come_back()
            return
        if not front:
            self._stay_with = 0
        elif front != self._stay_with and not self.talk.busy and self.asker.card is None and not self.bar.isVisible():
            self.make_way(front)

    def make_way(self, window: int) -> None:
        """No reticle, no looking, and the graphics card's memory back. Its keys still work."""
        self.aside, self._was_on = window, self.reticle.on
        self.reticle.stop()
        self.senses.pause(True)
        self._board_was = self.board.isVisible()
        self.board.hide()
        self.marks.clear()
        self.manager.tuck(True)
        self._on_focus(Focus(None))
        self._redraw()
        if self.talk.brain is not None:
            threading.Thread(target=self.talk.brain.release, name="aurelia-release", daemon=True).start()
        self.changed.emit()

    def come_back(self, stay: bool = False) -> None:
        self._stay_with, self.aside = self.aside if stay else 0, 0
        self.manager.tuck(False)
        if self._board_was:
            self.board.show_board()
        if self._was_on:
            self.reticle.start()
        self._redraw()
        self.senses.pause(self._away)
        self.changed.emit()

    @property
    def looks_away(self) -> bool:
        return self._away

    def set_step_aside(self, on: bool) -> None:
        self.step_aside = on
        self._mind_games()

    def look_away(self, away: bool) -> None:
        self._away = away
        self.senses.pause(away or bool(self.aside))
        self.attention = self._on = None
        if away:
            self.reticle.show_focus(Focus(None))
        self.say("I am not looking." if away else "I am looking again.")
        self.changed.emit()

    def stop_everything(self, quiet: bool = False) -> None:
        busy = self.talk.busy
        self.speaker.stop()
        if quiet:
            return
        self.talk.stop()
        self._release_all("no")
        self.reticle.set_state("stopped")
        QTimer.singleShot(1200, self, lambda: self.reticle.set_state("seek"))
        self.manager.caption.say("Stopped." if busy else "Nothing is running.", controls=False, linger_ms=1800)

    def brief(self) -> None:
        """The story so far. A model tells it when there is one; without one it is told here."""
        if self.talk.brain is not None:
            self.reticle.set_state("think")
            self._sent_braid = -1
            self.talk.hear("Brief me on where things stand: what matters, what disagrees or changed, and what is still open. Three or four sentences.")
        else:
            for line in self.braid.brief():
                self.say(line)
        if any(story.state == "open" for story in self.manager.stories.values()) and self.talk.brain is None:
            self.manager.brief_me()

    # -- looking ------------------------------------------------------------------------------------------------
    def _on_moved(self, x: int, y: int) -> None:
        self._drawn(tell=False)
        self.senses.point(x, y)  # takes the boxes along: one message for each frame, not two
        self.operator.person_moved()

    def _drawn(self, tell: bool = True) -> None:
        """The reticle was drawn somewhere else. Now and then in a long move the rest is looked at too."""
        self._beats += 1
        if self._beats % 6 == 0:
            self._redraw(tell)
            return
        self._boxes = self._solid + self.reticle.boxes() + self._marked
        if tell:
            self.senses.drawn()

    def _redraw(self, tell: bool = True) -> None:
        """Where Aurelia draws now. Told to the senses before the next picture is taken."""
        solid = [piece for piece in (*self.manager.surfaces(), self.board, self.bar, self.asker.card) if piece is not None and piece.isVisible()]
        self._solid = [space.rect_to_pixels(QRectF(piece.geometry())) for piece in solid if piece is not self.manager.overlay]
        self._marked = self.marks.boxes()
        self._boxes = self._solid + self.reticle.boxes() + self._marked
        if tell:
            self.senses.drawn()
        if self._on and self._on.target and self._covered(self._on.point):
            self._on_focus(self._on)  # one of Aurelia's windows opened over what was locked

    def _covered(self, point: tuple[int, int]) -> bool:
        return any(x <= point[0] < x + w and y <= point[1] < y + h for x, y, w, h in self._solid)

    def _on_focus(self, focus: Focus) -> None:
        if self._covered(focus.point):
            focus = Focus(None, point=focus.point)  # over one of Aurelia's own windows
        before = self._on
        self._finish_look(before)
        same = before and focus.target and before.target and before.target.key() == focus.target.key()
        self._on = focus
        self.attention = attend(focus)
        if not same:
            self._since = time.monotonic()
        if self.reticle.on:
            self.reticle.show_focus(focus)

    def _finish_look(self, focus: Optional[Focus]) -> None:
        """Weaves what was rested on, once for each rest."""
        if focus is None or focus.target is None or not focus.locked or self.attention is None:
            return
        rested = time.monotonic() - self._since
        key = (focus.target.key(), self._since)
        if rested < DWELL_S or key == self._woven:
            return
        self._woven = key
        self._notice(self.braid.look(self.attention, rested))
        self.board.refresh()

    def _tick(self) -> None:
        self._quarters = (self._quarters + 1) % 4
        if self._quarters == 0:
            self._mind_games()
        if self.aside:
            return
        self._finish_look(self._on)
        self.board.refresh()
        self._redraw()

    def _tidy(self) -> None:
        self.braid.save()
        self.consilium.tidy()
        for answer in self.consilium.collect():
            self._on_answer(answer)

    def _notice(self, crossings: list) -> None:
        """Says at once what a person would want to be told: a contradiction or a change."""
        now = time.monotonic()
        for crossing in crossings:
            if crossing.kind not in ("conflict", "change") or crossing.slot() in self._told:
                continue
            if self.talk.busy or self.speaker.current or now - self._last_insight < INSIGHT_EVERY_S:
                return
            self._told.add(crossing.slot())
            self._last_insight = now
            self.say(self.braid.say(crossing))
            if not self.board.isVisible():
                self.board.show_board()

    def _context(self, text: str) -> tuple[str, Optional[bytes]]:
        """What goes with the person's words to a model. Runs on the conversation's thread."""
        parts = []
        meant, self._meant = self._meant, None
        attention, focus = meant if meant and meant[0] else (self.attention, self._on)
        if self.aside:
            parts.append("A full-screen app is in front and you are not looking at the screen")
        elif self.senses.paused:
            parts.append("They asked you not to look at the screen just now.")
        elif attention:
            parts.append(f"The reticle is {'held ' if focus and focus.pinned else ''}on {attention.line()}")
        else:
            parts.append("The reticle is on nothing with a name")
        if self.braid.version != self._sent_braid:
            self._sent_braid = self.braid.version
            few = self.profile.name != "full" and bool(self.talk.brain and self.talk.brain.local)
            parts.append("The storyboard now:\n" + self.braid.words(3 if few else 6, 3 if few else 6))
        picture = None
        if self.talk.brain and self.talk.brain.sees and focus and focus.target and attention and any(word in f"{text.lower()} " for word in _DEICTIC):
            window = next((r.rect for r in reversed(focus.rungs) if r.kind == "window"), None)
            box = tuple(int(v) for v in window) if window else (focus.point[0] - 450, focus.point[1] - 300, 900, 600)
            look = self._picture_of(box)
            if look:
                picture = look.jpeg
                x, y, w, h = focus.target.rect
                spot = tuple(round(v) for v in ((x - look.left) / look.scale, (y - look.top) / look.scale, w / look.scale, h / look.scale))
                parts.append(f"The picture is of that window; what the reticle is on is at {spot[0]},{spot[1]} and {spot[2]} by {spot[3]} pixels in it")
        return ". ".join(parts), picture

    def _picture_of(self, box) -> Any:
        """A picture for the model. When it leaves this computer, the caption says so."""
        look = self.senses.look(box)
        brain = self.talk.brain
        if look and brain and not brain.local:
            self._sent_picture = f"A picture of this window went to {brain.name}"
        return look

    # -- what the conversation reports ---------------------------------------------------------------------------
    def _on_tell(self, what: str, data: Any) -> None:
        if what == "say":
            self.say(data)
        elif what == "note":
            self.manager.caption.say(data, tag="WORKING", footnote=self._sent_picture, controls=False)
        elif what == "state":
            self.reticle.set_state({"thinking": "think", "acting": "act"}.get(data, "seek"))
        elif what == "trouble":
            self.say(data)

    def _on_doing(self, what: str, more: dict) -> None:
        if what == "waiting":
            self.manager.caption.say(more["text"], tag="WAITING", controls=False, linger_ms=3000)
        elif what == "acting":
            self.manager.caption.say(more["text"], tag="DOING", footnote=f"{self.words('stop')} stops everything" if self.words("stop") else "Say stop to stop everything", controls=False)
            if more.get("rect"):
                self.marks.add("box", more["rect"], severity="warning", seconds=1.6)
        elif what == "acted" and more["ok"]:
            self.braid.add("What I did", more["text"], kind="did")

    def _glide(self, x: int, y: int, milliseconds: int) -> None:
        """Moves the pointer where the next click goes, on a path a person can follow."""
        here = space_now(self.reticle)
        steps = max(1, min(60, int(milliseconds / 16)))
        far = math.hypot(x - here[0], y - here[1])
        if far > 4:
            for step in range(1, steps + 1):
                if self.operator.stopped:
                    return
                t = step / steps
                ease = t * t * (3 - 2 * t)
                self._warp.emit(round(here[0] + (x - here[0]) * ease), round(here[1] + (y - here[1]) * ease))
                time.sleep(milliseconds / steps / 1000)
        time.sleep(0.06)

    # -- questions to the person ----------------------------------------------------------------------------------
    def _ask_person(self, ask: Ask) -> str:
        """Runs on the operator's thread and waits there."""
        event, answer = threading.Event(), []
        self._answers[ask.id] = (event, answer)
        self._question.emit(ask, lambda given: (answer.append(given), event.set()))
        event.wait(200)
        self._answers.pop(ask.id, None)
        return answer[0] if answer else "no"

    def _on_question(self, ask: Ask, answered) -> None:
        self._asked = ask
        self.reticle.set_state("listen")

        outline = self.marks.add("box", ask.rect, severity="critical" if ask.risk == "high" else "warning", seconds=120) if ask.rect else None

        def done(given: str) -> None:
            self._asked = None
            self.speaker.skip("May I?")
            if outline is not None:
                self.marks.drop(outline)
            self.reticle.set_state("act" if self.talk.busy else "seek")
            answered(given)

        self.asker.show(ask, done)
        self._redraw()
        self.say(f"May I? {ask.title}." if len(ask.title) < 90 else "May I? The details are on the card.")

    def _release_all(self, answer: str) -> None:
        self.asker.dismiss()
        for event, given in list(self._answers.values()):
            given.append(answer)
            event.set()

    def _ask_share(self, question: str, whole: str) -> bool:
        ask = Ask(-int(time.time() * 1000) % 10**9, "Share this with Consilium", "medium", "it leaves Aurelia for the discussion room", whole,
                  ("Why I ask: this text leaves Aurelia for the discussion room.", "Only what is shown here is shared, once."), "What was read cannot be unread.", "", False)
        return self._ask_person(ask) == "once"

    def _consult(self, question: str, context: str) -> tuple[bool, str]:
        app = self.attention.app if self.attention else "Aurelia"
        good, text = self.consilium.consult(question, context, app)
        if good:
            self.braid.add("Consilium", question, kind="question")
        return good, text

    # -- cards ------------------------------------------------------------------------------------------------------
    def _show_card(self, title: str, ui: str) -> tuple[bool, str]:
        """OpenUI Lang to linked windows. Runs on the conversation's thread; nothing in the text is run as code."""
        from ..openui import SceneStream
        self._cards += 1
        story = f"{OWN}card-{self._cards}"
        stream = SceneStream(story, title=title)
        try:
            messages = [*stream.push(ui), *stream.finish()]
            if messages:
                accept(messages[0])  # what the HUD would refuse is told to the model, not claimed as shown
        except SceneError as error:
            return False, f"Nothing could be shown: {error}"
        except Exception as error:
            log.exception("A card could not be read")
            return False, f"The card could not be read: {error}"
        for message in messages:
            self._scene.emit(message)
        problems = " ".join(stream.problems[:8])
        if not messages:
            return False, f"Nothing could be shown. {problems}"
        self._shown_things[story] = title
        return True, "It is on the HUD." + (f" Left out: {problems}" if problems else "")

    def _on_scene(self, message: dict) -> None:
        message = {**message, "provider": "aurelia"} if message.get("type") == "SCENE_SPAWN" else message
        scripted = bool((message.get("briefing") or {}).get("beats"))
        if not self.manager.handle(message, narrate=scripted):
            log.warning("A card of its own was refused.")
        self._redraw()

    def _on_outbound(self, message: dict) -> None:
        """An answer on one of Aurelia's own cards becomes the person's next words."""
        title = self._shown_things.get(message.get("storyline_id", ""))
        if title and message.get("type") == "USER_ACTION":
            given = message.get("payload")
            self.talk.hear(f"[On the card “{title}” they chose “{message['action_id']}”{f' with {given}' if given else ''}.]")

    def _on_answer(self, answer: Answer) -> None:
        self._cards += 1
        story = Story(f"{OWN}consilium-{self._cards}", f"Consilium: {answer.question[:80]}", ttl_seconds=1800)
        rows = {"Asked": answer.question[:200], "Answer": answer.summary[:400]}
        rows |= {card["title"][:60]: ", ".join(f"{key}: {value}" for key, value in list(card["data"].items())[:4])[:300] for card in answer.cards[:5]}
        rows |= {f"Proposal {n}": p["title"] for n, p in enumerate(answer.proposals[:4], 1)}
        story.entity("answer", "What Consilium says", "discussion", "Consilium", rows)
        self._scene.emit(story.build())
        self.braid.add("Consilium", answer.summary, kind="said", more=answer.summary)
        self.board.refresh()
        self.say(f"Consilium has answered. {answer.summary.split('. ')[0].rstrip('.')}.")
        if answer.proposals and self.talk.brain is not None:
            self.say("It proposes something I could do. Tell me if you want it.")


def space_now(reticle: Reticle) -> tuple[int, int]:
    """Where the pointer is, as the drawing thread last saw it."""
    return space.to_pixels(reticle._at)


def outside_only(message: dict) -> bool:
    """Whether a message from the bus may be shown. Ids that start with ``aurelia-`` are the HUD's
    own: an app that used one could change a card the person takes for Aurelia's."""
    return not str(message.get("storyline_id", "")).startswith(OWN)
