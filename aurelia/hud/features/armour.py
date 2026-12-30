"""Offline armour: she goes on when the internet or the chosen model's service drops, with a model on this computer, and goes
back when it is steady again. "Are you online?", "work offline", "go back online", "what works offline?".

The switching itself is ``aurelia/mind/armour.py``. Here is what is seen and heard of it: one falling chime and one line, a
word beside the time for as long as it lasts, and one silent line when it is over."""

from __future__ import annotations

import time
from typing import Any, Optional

from ...mind import fetch, natural
from ...mind.armour import Armour, Spare, find_spare, reaches
from ...mind.brain import OpenBrain
from ...mind.commands import Command
from ...mind.lookup import WIKI
from ...mind.voice import ears_here
from ...spatial.storyteller import Story
from . import Feature

SEARCH_S = 300.0        # between two looks for a model on this computer while she has none at all
_LINE = r"(?:the |an? |your )?(?:line|internet|connection|network|net)"


class OfflineArmour(Feature):
    key, title, names = "armour", "Carry on when the line drops", ("offline armour", "armour", "armor", "offline armor")
    always = True               # the line comes back in the quiet states too; nothing is shown in them
    prompts = ("If the line drops I carry on with a model on this computer.", "I no longer step in when the line drops. If I was working offline, that is over too.")
    orders = (
        ("online", rf"are (?:you|we) (?:still |back )?(?:on|off)line(?: (?:right )?now| again| yet)?|is {_LINE} (?:up|down|there|back|working|dead|ok(?:ay)?|steady)(?: again| yet| now)?|"
                   rf"(?:do|have) (?:you|we) (?:have |got |still have )?{_LINE}(?: now)?|how is {_LINE}|(?:what|which) (?:model |brain )?(?:are|do) you (?:thinking|think|using to think)(?: with)?(?: now)?"),
        ("hold", r"(?:work|go|stay|run|be|keep|switch to)(?: (?:completely|fully|entirely))? offline(?: mode)?(?: from now on| for now| now)?|(?:turn |switch )?offline mode(?: on)?|turn on offline mode|(?:stay|keep) off the internet"),
        ("free", r"(?:go|come|get|be|work|switch)(?: back)? online(?: again| now)?|back online|(?:stop working|stop being|leave|end|exit|turn off) offline(?: mode)?|offline mode off|you (?:can|may) (?:go|use) (?:back )?(?:online|the internet)(?: again)?"),
        ("works", rf"what (?:still )?(?:works|can you(?: still)? do|do you have|is left)(?: (?:while|when) (?:you are |we are )?)? ?(?:offline|without {_LINE})|(?:are you|could you) (?:ready|able) to (?:work|go) offline"),
    )

    def setup(self) -> None:
        self.armour: Optional[Armour] = None
        self._other: Optional[Spare] = None         # a model on this computer that "auto" does not know of by itself
        self._quiet = False
        self._looking: Optional[Armour] = None      # the one whose line is being looked at just now
        self._searched = -1e9
        self._waits = ""                            # a line that is shown once nothing else is
        self.reach, self.find = reaches, find_spare

    def start(self) -> None:
        if self.hud.features._stored("offline", False):
            fetch.held = True
            self._waits = "I am still working offline, as you asked."
        if self.hud.talk.brain is not None:         # switched on in the middle of a talk: it goes on
            self._think_with(self.brain(self.hud.talk.brain, self.hud.brain_choice))

    def stop(self) -> None:
        armour, self.armour = self.armour, None
        fetch.held, self._looking = False, None     # what is still being looked at comes back to nobody
        if not self.hud.features._stored(f"feature_{self.key}", self.on_by_default):      # switched off, not closed: this ends working offline for good
            self.hud.guide.keep("offline", False)
        self._waits, self.hud.talk.without = "", ""
        if armour is not None and self.hud.talk.brain in (armour, None):
            self.hud.talk.brain = armour.undone()

    # -- what she thinks with
    def brain(self, brain: Any, choice: str) -> Any:
        before = self.armour
        if brain is None and choice == "auto" and self._other is not None:
            brain = self._make(self._other)
        if brain is None:
            self.armour, self.hud.talk.without = None, ""
            return None
        self.armour = armour = Armour(brain, self._spare, lambda what, more: self._done.emit(self._report, (what, more)), reach=lambda address: self.reach(address), before=before)
        if fetch.held and not brain.local:
            armour.held = True
            self.work(lambda: armour.hold(True), lambda _: armour is self.armour and self._think_with(armour))
            self.hud.talk.without = "I am working offline, and still looking for a model on this computer. Ask me again in a moment."
            return None
        self.hud.talk.without = armour.words() if armour.alone else ""
        return None if armour.alone else armour

    def _think_with(self, armour: Optional[Armour]) -> None:
        self.hud.talk.brain = None if armour is None or armour.alone else armour
        self.hud.talk.without = armour.words() if armour is not None and armour.alone else ""
        self.hud._sent_braid = -1                   # whoever thinks now has not seen the storyboard
        self.hud.changed.emit()

    def _spare(self) -> Optional[OpenBrain]:
        """A model on this computer besides the chosen one. On the conversation's thread, or one of its own."""
        found = self.find(self.hud.profile, self.armour.main.address if self.armour is not None else "")
        return self._make(found) if found is not None else None

    def _make(self, spare: Spare) -> OpenBrain:
        profile = self.hud.profile
        tokens = min(spare.tokens or profile.context_tokens, profile.context_tokens)
        system, tools = self.hud.instructions(small=profile.name != "full" or tokens < 12000)
        return OpenBrain(system, tools, model=spare.model, base_url=spare.url, sees=spare.sees, context_tokens=tokens)

    def _report(self, told: tuple[str, dict]) -> None:
        """What happened on the conversation's thread."""
        (what, more), armour = told, self.armour
        if armour is None:
            return
        if what == "back":
            self._waits = f"{more['name']} answers again, so I am back with it."
            return
        if what == "alone":                         # the sentence itself comes as the end of the turn
            self.hud.sounds.play("fallback")
            self._think_with(armour)
            return
        self.hud._sent_braid = -1
        self.hud.changed.emit()
        if more["again"]:                           # it was tried, and is still gone: nothing the person needs to hear
            return
        self._waits = ""
        said = ("The model I was thinking with has stopped. Another one here carries on." if armour.main.local else "The line is down. I carry on from here." if armour.why == "line" else
                f"{more['name']} {'has no room for me just now' if armour.why == 'busy' else 'does not answer'}. I carry on from here.")
        if more["asked"]:
            self.hud.sounds.play("fallback")
            self.hud.say(said)
        else:
            self.note(said)

    # -- looking after it
    def tick(self, now: float) -> None:
        armour = self.armour
        if self._waits and not self._quiet and not self.hud.talk.busy and self.hud.speaker.current is None:
            said, self._waits = self._waits, ""
            self.note(said)
        if armour is not None and armour.due():
            self._look(armour)
        elif self.hud.talk.brain is None and armour is None and self.hud.brain_choice == "auto" and now - self._searched > SEARCH_S:
            self._search(now)

    def heard(self, text: str) -> None:
        armour, now = self.armour, time.monotonic()
        if armour is not None and armour.alone and armour.why == "line":
            self._look(armour)                      # somebody waits: the next question may find it back already
        elif self.hud.talk.brain is None and armour is None and self.hud.brain_choice == "auto" and now - self._searched > 10:
            self._search(now)

    def _look(self, armour: Armour) -> None:
        if self._looking is armour:
            return
        self._looking = armour

        def looked(found: Optional[str]) -> None:
            if self._looking is armour:
                self._looking = None
            if armour is not self.armour or not found:
                return
            self._think_with(armour)
            if found == "back":
                self._waits = f"The line is steady again. I am back with {armour.main.name}." if not armour.main.local else f"I am back with {armour.main.name}."
        self.work(armour.look, looked)

    def _search(self, now: float) -> None:
        """Nothing chosen and no Ollama: another server on this computer may have a model."""
        self._searched = now

        def found(other: Optional[Spare]) -> None:
            self._other = other
            if other is not None and self.hud.talk.brain is None and self.hud.brain_choice == "auto":
                self.hud.set_brain("auto")
        self.work(lambda: self.find(self.hud.profile), found)

    def quieted(self, quiet: bool) -> None:
        self._quiet = quiet

    def tag(self) -> str:
        armour = self.armour
        if fetch.held:
            return "WORKING OFFLINE"
        return "" if armour is None or not armour.why else "NO MODEL" if armour.alone else "LINE DOWN" if armour.why == "line" and not armour.main.local else "SPARE MODEL"

    def context(self) -> str:
        out = fetch.held or self.armour is not None and self.armour.why == "line" and not self.armour.main.local
        return "The internet is out of reach just now: nothing can be looked up, and if they ask for that, say so plainly" if out else ""

    # -- in words
    def obey(self, order: Command, typed: bool) -> bool:
        if order.name == "online":
            self.work(self._state, lambda said: self.hud.say(said or "I could not find that out."))
        elif order.name == "hold":
            self._hold()
        elif order.name == "free":
            self._free()
        else:
            self.work(self._what_works, lambda found: found and self._show_works(*found))
        return True

    def _hold(self) -> None:
        armour = self.armour
        if fetch.held:
            self.hud.say("I am working offline already.")
            return
        fetch.held = True                           # from this moment nothing goes out, also what was begun
        self.hud.guide.keep("offline", True)
        if armour is not None:
            armour.held = True

        def held(_: Any) -> None:
            if not fetch.held or armour is not self.armour:     # they thought better of it meanwhile
                return
            if armour is not None:
                self._think_with(armour)
            thinks = (f"I think with {armour.active.name}, and look nothing up." if armour is not None and not armour.alone else
                      "There is no model on this computer, so what needs thinking has to wait. My own orders, my eyes and what I have kept go on working.")
            self.hud.say(f"I work offline now. {thinks}")
        self.work(lambda: armour is not None and armour.hold(True), held)

    def _free(self) -> None:
        armour = self.armour
        if not fetch.held:
            if armour is not None and armour.why:
                armour.hold(False)
                self._think_with(armour)
                self.hud.say(f"I try {armour.main.name} again with your next question.")
            else:
                self.hud.say("I am not working offline.")
            return
        fetch.held = False
        self.hud.guide.keep("offline", False)
        stays = armour is not None and not armour.main.local and any(turn.private for turn in armour.log)
        if armour is not None:
            armour.hold(False)
            self._think_with(armour)
        self.hud.changed.emit()
        self.hud.say("I may use the line again." + (f" I think with {armour.main.name}." if armour is not None and not armour.main.local else "") +
                     (" What we said meanwhile stays on this computer." if stays else ""))

    def _state(self) -> str:
        """Whether she is online, looked up now. On a thread of its own."""
        armour = self.armour
        with_ = f"I think with {armour.active.name}." if armour is not None and not armour.alone else "I have no model to think with."
        if fetch.held:
            return f"No. I am working offline, as you asked. {with_} Say go back online to change that."
        far = armour is not None and not armour.main.local
        theirs = far and self.reach(armour.main.address)
        if not theirs and not self.hud.research.scholar.online:
            return f"{armour.main.name} cannot be reached. {with_}" if far else f"I do not use the internet: my research is off. {with_}"
        if not (theirs or self.reach(WIKI)):
            return f"No, the line is down. {with_ if armour is None or armour.why or not far else 'My own orders, my eyes and what I have kept go on working.'}"
        if far and armour.why:
            rest = "It has to be steady for a moment before I go back." if armour.why == "line" else "I will try it again shortly."
            return f"The line is up, but {armour.main.name} {'only just came back' if armour.why == 'line' and theirs else 'has no room for me just now' if armour.why == 'busy' else 'does not answer'}. {with_} {rest}"
        return f"The line is up, but {armour.main.name} cannot be reached." if far and not theirs else f"Yes, the line is up. {with_}"

    def _what_works(self) -> tuple[str, list[list[str]]]:
        """What she could do with no internet, looked up now rather than promised."""
        hud, armour = self.hud, self.armour
        if armour is not None and (armour.main.local or armour.spare is not None):
            model = armour.main.name if armour.main.local else armour.spare.name
        else:
            found = self.find(hud.profile)
            model = f"{found.model} on this computer" if found is not None else ""
        ears = ears_here(hud.profile.hearing_model)
        hears = {"good": "here", "rough": "here, but only roughly", "fetch": "not yet: my hearing is fetched the first time you talk to me with the line up"}.get(ears, "not without the assistant extra")
        voice = "my own voice, here" if hud.voice_choice == "natural" and natural.ready() else "the computer's voice" if getattr(hud._real_voice, "spoken", False) else "captions only"
        kept = sum(1 for _ in hud.research.scholar.lookup._path("about").parent.glob("about-*.json"))
        rows = [["Thinking", model or f"no model here yet. In a terminal: ollama pull {hud.profile.chat_model}"], ["Hearing you", hears], ["Knowing my name", hears if ears != "good" else "here: I find it in what I hear"], ["Speaking", voice],
                ["Seeing the screen, and my hands", "here"], ["Orders, sums, timers, your schedule", "here"], ["Looking things up", f"only what I kept: {kept} thing{'' if kept == 1 else 's'}"],
                ["News, weather, aircraft, the globe", "not without the line"], ["Street maps", "only the areas looked at this week"]]
        can = [f"think with {model}"] * bool(model) + ["hear you"] * (ears in ("good", "rough")) + ["see and act"]
        lacks = [] if model else ["thinking needs a model here"]
        lacks += [] if ears in ("good", "rough") else ["my hearing is not here yet, so you would have to type"]
        said = f"Offline I can {', '.join(can[:-1]) + ' and ' if len(can) > 1 else ''}{can[-1]}." + (f" But {', and '.join(lacks)}." if lacks else "")
        return said, rows

    def _show_works(self, said: str, rows: list[list[str]]) -> None:
        story = Story(self.story_id("works"), "Without the line", ttl_seconds=120)
        story.card("works", "table", "What works without the internet", {"columns": ["What", "How it stands"], "rows": rows}, slot="secondary_right")
        self.show(story)
        self.hud.say(said)
