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

#: A few words more behind a set phrase. Without a comma, a colon or a figure: what has one of these tells something.
_TAIL = r"(?: [a-z'’-]+){0,5}"
_IT = r"(?:this|that|it|them|(?:the|your|my) (?:screen|page|picture|image|window|file|code|text|log|logs|question))"
#: Said for politeness, and tells nothing. Only as a whole sentence, and only in its bare form: "Let me check" is one, "Let's
#: start with the budget, which is short" is the answer.
_FILLER = re.compile(rf"(?:sure(?: thing)?|certainly|of course|absolutely|definitely|okay|ok|alright|all right|right|great|got it|understood|no problem|happy to(?: help)?(?: with that)?|i(?:'d|’d| would) be (?:happy|glad) to(?: help)?(?: (?:you )?with (?:that|this))?|gladly|with pleasure|"
                     rf"(?:that(?:'s|’s| is) (?:a|an) )?(?:great|good|excellent|interesting|fair|fantastic) (?:question|point|idea)(?: to ask)?|thanks for (?:asking|sharing)(?: that| this)?|as an ai(?: language model| model| assistant)?,? i (?:do not|don['’]t|cannot|can['’]t) (?:have|feel|hold){_TAIL}|"
                     rf"(?:okay|ok|sure|right|alright|well)?,? ?(?:so,? )?(?:let me|let(?:'s|’s| us)|i(?:'ll|’ll| will)|i(?:'m|’m| am) going to) (?:(?:take a (?:quick |closer )?look|have a (?:quick |closer )?look|look|check|see|think)(?: (?:at|into|through|about|on))?(?: {_IT})?|break {_IT} down|explain(?: {_IT})?|walk you through(?: {_IT})?|go through(?: {_IT})?|(?:start|begin)(?: with the basics| (?:at|from) the beginning)?|help(?: you)?(?: with {_IT})?|pull (?:it|that|this) up)(?: (?:for you|first|now|here|again|quickly|step by step))*|"
                     rf"(?:okay|ok|sure|well)?,? ?here(?:'s|’s| is| are) (?:what i (?:found|see|can see|have|think)|(?:a|the|your|some|my) [\w -]{{0,40}}?(?:summary|overview|breakdown|answer|list|rundown|explanation|steps|points|details|results))(?: (?:of|for|on|in|about){_TAIL})?|"
                     rf"looking at (?:this|that|it|the screen|your screen|the picture|the image))[,.!:… ]*", re.IGNORECASE)
_AT_THE_END = r"(?: (?:today|now|right now|at all|for you|here))?"
_HELP = r"(?:anything|something|(?:any|some|more|further|additional|other)(?: (?:more|other|further|additional))? (?:help|questions?|details?|information|info|assistance|clarification|context)|help|assistance|clarification|to know (?:more|anything)|me to (?:explain|elaborate|go into|go over|tell you more))"
_CLOSING = re.compile(rf"(?:(?:is there |was there |do you need |need |can i help (?:you )?with )?any(?:thing|one)? ?(?:else|more)(?: (?:that )?(?:i can (?:do|help)(?: you)?(?: with)?|you(?:'d|’d| would)? (?:like|need|want)(?: (?:to know|help with|me to do|from me))?))?{_AT_THE_END}|"
                      rf"(?:please )?(?:just )?(?:let me know|tell me|just ask) if (?:you(?:'d|’d| would)? (?:have|need|want|like) {_HELP}{_TAIL}|(?:this|that|it) (?:helps|works|makes sense){_AT_THE_END})|let me know(?: how (?:it goes|that goes|you get on))?|"
                      rf"(?:please )?(?:just )?(?:feel free to|(?:don['’]?t|do not) hesitate to) (?:reach out|get in touch|come back|ask(?: me)?)(?: (?:anytime|any time|again|away))?(?: (?:if you(?:'d|’d| would)? (?:have|need|want|like|get|run)|with|for|about) (?:any|more|further|anything|help|other){_TAIL}|(?: me)? (?:anything|any|more|further|follow-up){_TAIL})?|"
                      rf"(?:i )?hope (?:this|that|it) helps?(?: you)?(?: out| a bit| a little)?|(?:would|do) you (?:like|want) (?:me to (?:explain|go into|elaborate|tell you more|(?:provide|give you) (?:more|further|some more)){_TAIL}|(?:some |any )?more (?:detail|details|information))|"
                      rf"(?:i(?:'m|’m| am|'d be|’d be| would be) )?(?:always )?(?:happy|glad) to (?:help|explain|elaborate|go into|tell you more)(?: (?:with|if|further|more|any){_TAIL})?|(?:want|shall i|should i) (?:me to )?(?:explain|go into|elaborate|tell you more){_TAIL}|"
                      rf"if you(?:'d|’d| would)? (?:have|need|want|like) {_HELP}{_TAIL},? (?:please )?(?:just )?(?:let me know|ask|reach out))[.!? ]*", re.IGNORECASE)
#: The same words are the answer itself where it was asked whether, or this or that: "Left or right?" - "Right."
_ANSWER = re.compile(r"(?:sure|certainly|of course|absolutely|definitely|okay|ok|right|no problem|great)[.! ]*", re.IGNORECASE)
_WHETHER = re.compile(r"^(?:(?:so|and|but|well|okay|ok|then|hey|aurelia)[, ]+)*(?:is|are|am|was|were|do|does|did|should|shall|must|may|might|has|have|had|(?:can|could|will|would)(?! you\b)|(?:is|are|was|were|do|does|did|should|has|have|can|could|will|would)n['’]t)\b|\bor\b|, (?:right|yes|no|ok|okay|correct)\?", re.IGNORECASE)
_CAVEAT = re.compile(r"(?:but|however|except|unless|though|careful|be careful|note that|warning|only if|that said|it cannot be undone|this cannot be undone|do not|don['’]t)\b", re.IGNORECASE)
_STEPPING = re.compile(r"(?:now |next,? |first,? |then,? )?(?:i(?:'ll|’ll| will)|i(?:'m|’m| am) (?:going to|now)|let me(?! know)|now)\b", re.IGNORECASE)
_ITEM = re.compile(r"\s*(?:[-*•–]\s+|\(?\d{1,2}[.)]\s+|[a-h][.)]\s+|\|)")
_NUMBER = re.compile(r"\s*\(?(\d{1,2})[.)]\s*")
_POINTS_ON = re.compile(r"(?:here (?:is|are)|these are|the following|as follows|below)\b", re.IGNORECASE)


def allowance(asked: str) -> tuple[int, int]:
    """How many sentences and words may be said in answer to this. Zero sentences: no bound, they asked to have it read or told."""
    asked = asked.split("\n[")[0][:400]         # behind that is material given along, and nobody's wish
    if _ALOUD.search(asked):
        return 0, 0
    return (FULLER, FULLER_WORDS) if _MORE.search(asked) else (SENTENCES, WORDS)


def whether(asked: str) -> bool:
    """A question that a mere "Right." or "Sure." answers."""
    return bool(_WHETHER.search(asked.split("\n[")[0][:400].strip()))


def plain(sentence: str) -> str:
    """Calm: she does not exclaim, and a line that leads to a list ends where she stops."""
    sentence = re.sub(r"!+(?=[\"”')\]]*$)", ".", sentence.strip())
    return re.sub(r"\s*[:–—-]$", ".", sentence)


class Spoken:
    """For one answer. ``add`` gets each sentence as the model wrote it, marks and all; ``end`` says what became of it.
    ``clean`` takes the marks off. ``working``: she is in the middle of a task, where "Now I will click Save" is seen and need
    not be heard. ``already``: she has said something of this answer before, so a politeness at its end can go. ``more`` holds what
    was not said, for a card."""

    def __init__(self, say: Callable[[str], None], clean: Callable[[str], str], most: tuple[int, int] = (SENTENCES, WORDS), working: bool = False, card: bool = True, asked: str = "", already: bool = False) -> None:
        self._say, self._clean, (self._most, self._words), self._working = say, clean, most, working
        self._card = card                       # whether what is left goes on one
        self._whether, self._already = whether(asked), already
        self.more: list[str] = []
        self.said = 0
        self._count = 0
        self._held: list[str] = []              # said only if nothing better comes
        self._closing = ""                      # and this only if there is not even that: she never ends with nothing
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
            self._closing = text
            return
        if not self.said and self._whether and _ANSWER.fullmatch(text):
            self._whether = False
            self._most += 1                     # one word does not take the place of a sentence
            self._out(text)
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
        elif not self.said and not self._already and (self._held or self._closing):
            self._out(self._held[-1] if self._held else self._closing)
        self._held, self._closing = [], ""
