"""What of a model's words is said aloud: the conclusion first, at most two short sentences, and no list.

A model is asked to be brief and is not always. ``Spoken`` stands between its sentences and her voice while they arrive: it
passes on what an answer needs, drops the small talk around it, and keeps the rest for a card. What must not be lost to
brevity is not: a caveat right behind what was said ("But it deletes the old one"), and a question she needs answered.
"""

from __future__ import annotations

import re
from typing import Callable

SENTENCES, WORDS = 2, 45                        # aloud, unless they asked for more
FULLER, FULLER_WORDS = 7, 160                   # when they did

_MORE = re.compile(r"\b(?:in (?:more |full |great(?:er)? )?(?:detail|depth|full)|at length|step by step|(?:tell|give|show) me (?:more|everything|all|the (?:whole|full|details?))|go (?:on|deeper|into)|more (?:detail|about)|the (?:long|longer|full) (?:version|story|answer)|elaborate|everything (?:about|you)|"
                   r"walk me through|talk me through|explain (?:fully|thoroughly|properly)|long(?:er)? answer|keep going|the rest|continue)\b|^(?:more|and\?|and then\??|why\??|go on)[.!?\s]*$", re.IGNORECASE)
_ALOUD = re.compile(r"\b(?:read (?:(?:it|this|that|them|me)\b|(?:the|my) .{2,40}? (?:to me|aloud|out)|out|aloud)|recite|dictate|list (?:them|all|the|every)|tell me a (?:story|joke|poem)|sing|translate|word for word|say (?:it|this) (?:all|aloud)|spell)\b", re.IGNORECASE)

#: Said for politeness, and tells nothing. Only as a whole sentence.
_FILLER = re.compile(r"(?:sure(?: thing)?|certainly|of course|absolutely|definitely|okay|ok|alright|all right|right|great|got it|understood|no problem|happy to(?: help)?(?: with that)?|i(?:'d|’d| would) be (?:happy|glad) to(?: help)?(?: (?:you )?with (?:that|this))?|gladly|with pleasure|"
                     r"(?:that(?:'s|’s| is) (?:a|an) )?(?:great|good|excellent|interesting|fair|fantastic) (?:question|point|idea)(?: to ask)?|thanks for (?:asking|sharing)(?: that| this)?|as an ai\b.*|"
                     r"(?:okay|ok|sure|right|alright|well)?,? ?(?:so,? )?(?:let me|let(?:'s|’s| us)|i(?:'ll|’ll| will)|i(?:'m|’m| am) going to) (?:take a (?:quick |closer )?look|have a look|look|check|see|think|break (?:it|this|that) down|explain|walk you through|go through|start|begin|help|pull (?:it|that|this) up)\b[^.!?:]*|"
                     r"(?:okay|ok|sure|well)?,? ?here(?:'s|’s| is| are) (?:what i (?:found|see|can see|have|think)|(?:a|the|your|some|my) [\w -]{0,40}?(?:summary|overview|breakdown|answer|list|rundown|explanation|steps|points|details|results))(?: (?:of|for|on|in|about) [^.!?:]{1,60})?|"
                     r"looking at (?:this|that|it|the screen|your screen|the picture|the image))[,.!:… ]*", re.IGNORECASE)
_CLOSING = re.compile(r"(?:(?:is there|was there|do you need|need|can i help(?: you)? with)? ?any(?:thing|one)? ?(?:else|more)(?: (?:i can|you(?:'d|’d| would)? (?:like|need|want))[^.!?]*)?|(?:please )?(?:just )?(?:let me know|feel free to|don(?:'|’)?t hesitate|do not hesitate|tell me if you (?:want|need|would like))\b[^.!?]*|"
                      r"(?:i )?hope (?:this|that|it) helps?[^.!?]*|(?:would|do) you (?:like|want) (?:me to (?:explain|go into|elaborate|tell you|provide|give you|continue)|(?:some |any )?more (?:detail|information))\b[^.!?]*|(?:happy|glad) to (?:help|explain|go|tell)[^.!?]*|"
                      r"(?:want|shall i|should i) (?:me to )?(?:explain|go into|elaborate|continue|tell you more)[^.!?]*|if you (?:have|need|want|would like) (?:any |more |further )[^.!?]*let me know[^.!?]*)[.!? ]*", re.IGNORECASE)
_CAVEAT = re.compile(r"(?:but|however|except|unless|though|careful|be careful|note that|warning|only if|that said|it cannot be undone|this cannot be undone|do not|don['’]t)\b", re.IGNORECASE)
_STEPPING = re.compile(r"(?:now |next,? |first,? |then,? )?(?:i(?:'ll|’ll| will)|i(?:'m|’m| am) (?:going to|now)|let me|now)\b", re.IGNORECASE)
_ITEM = re.compile(r"\s*(?:[-*•–]\s+|\(?\d{1,2}[.)]\s+|[a-h][.)]\s+|\|)")
_NUMBER = re.compile(r"\s*\(?(\d{1,2})[.)]\s*")
_POINTS_ON = re.compile(r"(?:here (?:is|are)|these are|the following|as follows|below)\b", re.IGNORECASE)


def allowance(asked: str) -> tuple[int, int]:
    """How many sentences and words may be said in answer to this. Zero sentences: no bound, they asked to have it read or told."""
    asked = asked.split("\n[")[0][:400]         # behind that is material given along, and nobody's wish
    if _ALOUD.search(asked):
        return 0, 0
    return (FULLER, FULLER_WORDS) if _MORE.search(asked) else (SENTENCES, WORDS)


def plain(sentence: str) -> str:
    """Calm: she does not exclaim, and a line that leads to a list ends where she stops."""
    sentence = re.sub(r"!+(?=[\"”')\]]*$)", ".", sentence.strip())
    return re.sub(r"\s*[:–—-]$", ".", sentence)


class Spoken:
    """For one answer. ``add`` gets each sentence as the model wrote it, marks and all; ``end`` says what became of it.
    ``clean`` takes the marks off. ``working``: she is in the middle of a task, where "Now I will click Save" is seen and need
    not be heard. ``more`` holds what was not said, for a card."""

    def __init__(self, say: Callable[[str], None], clean: Callable[[str], str], most: tuple[int, int] = (SENTENCES, WORDS), working: bool = False, card: bool = True) -> None:
        self._say, self._clean, (self._most, self._words), self._working = say, clean, most, working
        self._card = card                       # whether what is left goes on one
        self.more: list[str] = []
        self.said = 0
        self._count = 0
        self._held: list[str] = []              # said only if nothing better comes
        self._code = self._list = self._limited = False
        self._number, self._counted = "", 0     # "1." comes as a sentence of its own; the list has got this far
        self._cut = False                       # the last sentence was kept back

    def add(self, raw: str) -> None:
        if raw.lstrip().startswith("```"):
            self._code = not self._code if raw.count("```") % 2 else self._code
            return
        if self._code:
            self._keep(raw.rstrip())
            return
        if re.fullmatch(r"[\s|:\-=_*#]*", raw):
            return                              # a rule, or the line under a table's head
        if (number := _NUMBER.fullmatch(raw)) and int(number[1]) == self._counted + 1 and self._most:
            self._number = raw.strip()          # the next of a list; "14." is the answer to how many
            self._counted += 1
            return
        item, self._number = bool(self._number) or bool(_ITEM.match(raw)), ""
        text = self._clean(raw.strip().strip("|").replace(" | ", ", ") if raw.lstrip().startswith("|") else raw)
        if not any(char.isalnum() for char in text):
            return
        if self._most == 0:
            self._out(text)
            return
        if raw.lstrip().startswith("#"):
            return                              # a heading over what comes
        if item:
            self._list = True
            self._keep(text)
            return
        if _CLOSING.fullmatch(text):
            return
        if not self.said and (_FILLER.fullmatch(text) or text.endswith(":") and _POINTS_ON.search(text) or self._working and _STEPPING.match(text)):
            self._held.append(text)
            return
        words, room = len(text.split()), self.said < self._most
        if room and (not self.said or self._count + words <= self._words) and not (self._cut and not self._list):
            self._out(text)
        elif not self._cut and not self._limited and _CAVEAT.match(text):
            self._limited = True                # what limits the answer belongs to it
            self._out(text)
        else:
            self._keep(text)

    def _keep(self, text: str) -> None:
        self.more.append(text)
        self._cut = True

    def _out(self, text: str) -> None:
        self.said += 1
        self._count += len(text.split())
        self._say(text if self._most == 0 else plain(text))

    def end(self, over: bool = True) -> None:
        """All of it is there. ``over``: no more steps follow, so what was held is said now or never."""
        if self._number and not self.said:      # it was no list: "how many?" - "1."
            self._out(self._number)
        if not over:
            return
        if self._most and self.more and not self._list and self.more[-1].rstrip().endswith("?"):
            question = self.more.pop()          # she needs an answer: that is not left on a card
            self._out(question)
        if not self.said and self.more:
            first = "" if (self._list or self._held) and self._card else self.more.pop(0)
            self._out(first or "It is on the card.")
        elif not self.said and self._held:
            self._out(self._held[-1])
        self._held = []
