"""Short answers: of what a model says, the conclusion is spoken and the rest stands on a card at the edge.

What is said and what is kept is decided in ``aurelia.mind.brevity``, sentence by sentence as they arrive.
"""

from __future__ import annotations

import re

from ...mind.commands import Command
from ...spatial.storyteller import Story
from . import Feature

CELL = 158                  # as much as one row of a card takes
MOST = 14


def rows(sentences: list[str]) -> dict[str, str]:
    """The rest as rows of a card. "Cost: 40 euros" names its own row; a long one runs over several."""
    out: dict[str, str] = {}
    for number, sentence in enumerate(sentences, 1):
        head, _, body = sentence.partition(": ")
        name = head if body and len(head) <= 32 and head not in out else str(number)
        words = body if name == head and body else sentence
        while words and len(out) < MOST:
            cut = words if len(words) <= CELL else words[:CELL].rsplit(" ", 1)[0]
            out[name] = cut
            words, name = words[len(cut):].strip(), f"{name[:32]} …"
            while name in out:
                name += "…"
    return out


class Brevity(Feature):
    key, title, names = "brevity", "Short answers", ("brevity", "brief answers", "being brief")
    orders = (("rest", r"(?:read me |tell me |say |give me |what(?:'s| is) )?(?:the rest(?: of (?:it|that))?|what is on the card)(?: to me)?"),)
    prompts = ("I keep it short. The rest goes on a card.", "I say all of it from now on.")

    def setup(self) -> None:
        self.left: list[str] = []

    def start(self) -> None:
        self.hud.talk.rest = lambda asked, more: self._done.emit(self._keep, (asked, list(more)))

    def stop(self) -> None:
        self.hud.talk.rest = None
        self.left = []

    def heard(self, text: str) -> None:
        if not re.search(r"\brest\b|\bcard\b", text, re.IGNORECASE):
            self.left = []                      # the talk has gone on

    def _keep(self, given: tuple[str, list[str]]) -> None:
        asked, self.left = given
        title = " ".join(asked.split("\n")[0].split())
        title = "The rest of it" if title.startswith("[") or not title else title[:80]
        story = Story(self.story_id(), title, ttl_seconds=240)
        story.entity("rest", "The rest of it", "generic", title, rows(self.left))
        self.show(story)

    def obey(self, order: Command, typed: bool) -> bool:
        if not self.left:
            return False                        # nothing of hers is left over: it means something else
        self.take_back()
        for sentence in self.left:
            self.say(sentence)
        self.left = []
        return True
