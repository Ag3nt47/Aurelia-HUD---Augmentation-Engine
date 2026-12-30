"""Short words after an answer: "go deeper", "map it", "the weather there", "how do I get there", "shorter", "close it".

None of them names what it is about. Each stands for an order she knows already, about what the talk is on now: the
thing under the reticle, the place she found for it, the article in front, what she said last. Nothing here acts, and
nothing here looks at the screen. It is told what is around (``Around``) and says which order is meant, or which plainer
words say the same, or that this is no such word. The orders her other patterns know come first: this is asked only
about what they did not take.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from .commands import Command


@dataclass(frozen=True)
class Around:
    """What the talk can be about, at the moment something is said."""

    named: bool = False         # she found what the reticle is on, or what stands from the last look, to be something
    picture: bool = False       # that is a picture
    place: bool = False         # she knows a place for it: named under the reticle, found, worked out, or the playing video's
    article: bool = False       # an article is at hand: the reticle is in its text
    text: bool = False          # the reticle is in a text worth reading
    said: bool = False          # she said something a moment ago
    own: bool = False           # the pointer is on a window of hers
    reading: bool = False       # she is part of the way through reading something out


@dataclass(frozen=True)
class Meant:
    order: Optional[Command] = None
    words: str = ""             # the same thing in words her talk knows


_IT = r"(?:it|this|that|this one|that one)"
_THERE = r"(?:there|over there|in (?:that|this) (?:place|city|town|country|village|area))"
_END = r"[?.!\s]*"
_PLEASE = r"(?:(?:please|now|then|okay|ok|can you|could you|would you|will you)[,\s]+)*"


def _pattern(body: str) -> re.Pattern:
    return re.compile(rf"{_PLEASE}(?:{body})(?:,? please)?{_END}", re.IGNORECASE)


_DEEPER = _pattern(rf"(?:go|dig|look|delve|drill|get)(?: a (?:bit|little))?(?: in| down)? (?:deeper|further)(?: (?:into|on) {_IT})?|deeper|further|keep (?:digging|going)(?: deeper)?|dig in(?:to {_IT})?|"
                   rf"(?:give me |show me |i want |i need )?(?:(?:some )?more|all the|the|every) details?(?: (?:on|about|of) {_IT})?|in (?:more |greater )?detail|more detail|(?:the |a )?(?:long|longer|full) version|"
                   rf"(?:give me |tell me |show me )?everything(?: you (?:have|know|can find|have got))?(?: (?:on|about) {_IT})?|(?:research|investigate|study) {_IT}(?: (?:further|more|deeper|in depth))?|"
                   rf"look {_IT} up|look into {_IT}|find out more(?: (?:on|about) {_IT})?|what more (?:is there|can you find|do you (?:have|know))(?: (?:on|about) {_IT})?")
_MAP_IT = _pattern(rf"map {_IT}|map there|(?:show|tell) me where (?:{_IT}|that place|this place) is|where(?:'s| is|’s) (?:that|it|that place|that one)|where(?:'s| is|’s) {_IT} on (?:a|the) map|"
                   rf"(?:show|put|find|pull up|bring up|see|mark|pin|plot)(?: me)?(?: {_IT})? on (?:a|the|my) map|on (?:a|the) map|(?:show me|open|pull up|bring up|give me|get me) (?:a|the) map(?: of (?:{_IT}|there|here))?|"
                   rf"where exactly(?: is {_IT})?|whereabouts(?: is {_IT})?")
_WAY = _pattern(rf"how (?:do|can|would|could|should|might) (?:i|we|you|one) get (?:{_THERE}|to (?:{_IT}|that place|this place))|"
                rf"(?:give me |get me |show me |i need |find(?: me)? |pull up |bring up |open )?(?:the |some )?directions(?: (?:{_THERE}|to (?:{_IT}|there|that place|this place)))?|take me there|"
                rf"(?:show me |what(?:'s| is|’s) |find(?: me)? |plot )?(?:the |a )(?:way|route|best way|fastest way|quickest way|best route|fastest route)(?: {_THERE}| to (?:{_IT}|there|that place))?|"
                rf"(?:route|navigate|drive|walk|the way) (?:{_THERE}|to (?:{_IT}|there|that place))|how (?:do|would) (?:i|we) reach (?:{_IT}|that place)")
_TIME_THERE = _pattern(rf"(?:what(?:'s| is|’s) the (?:local )?time|what time is it|what time(?: is it)?|the (?:local )?time|and the time)(?: right)?(?: now)? {_THERE}(?: (?:right )?now)?")
_WEATHER_THERE = _pattern(rf"(?:what(?:'s| is|’s) the weather(?: like)?|how(?:'s| is|’s) the weather(?: like)?|(?:and )?the weather|is it (?:raining|snowing|cold|warm|hot|sunny|windy)|how (?:cold|warm|hot) is it)"
                          rf"(?: (?:right )?now| today)? {_THERE}(?: (?:right )?now| today)?")
_WEATHER_HERE = _pattern(r"(?:what(?:'s| is|’s) the weather(?: like)?|how(?:'s| is|’s) the weather(?: like)?|the weather)(?: (?:right )?now| today)? (?:here|outside|at home)(?: (?:right )?now| today)?")
_SHORTER = _pattern(r"shorter|(?:that(?:'s| is| was|’s) )?(?:too|way too|a bit|much too) (?:long|much|wordy)|(?:say|put|give me) (?:that|it|this)(?: again)?(?: but)? (?:shorter|short|more briefly|briefly|in (?:one|a|a single) sentence|in short|in a few words)|"
                    r"(?:give me |just )?(?:the |a )?(?:short|shorter|brief|quick) (?:version|answer)|in (?:one|a|a single) sentence|in a few words|in brief|briefly|(?:keep|make) (?:it|that) (?:short|shorter|brief)|"
                    r"cut (?:it|that) short|get to the point|(?:just )?the (?:headline|bottom line|upshot|short of it)|what(?:'s| is|’s) the (?:bottom line|upshot)")
_SUM = _pattern(rf"summari[sz]e|sum(?:mari[sz]e)? (?:{_IT} )?up|(?:give me |i want |i need )?(?:a |the )?(?:summary|recap|gist|rundown|run-?down|overview|digest)(?: of {_IT})?|recap(?: {_IT})?|"
                rf"in a nutshell|boil (?:{_IT} )down(?: for me)?|(?:give me |what are )?the (?:main|key) points?(?: of {_IT})?|what(?:'s| is|’s) the (?:main|key) point(?: of {_IT})?")
_CLOSE_IT = _pattern(rf"(?:close|shut|dismiss|hide|remove|kill) {_IT}(?: (?:down|again))?|(?:put|take) {_IT} away|get rid of {_IT}|{_IT} can go(?: away)?|(?:you can )?close (?:this|that)(?: one)? now|i(?:'m| am|’m) done with (?:{_IT}|this window)")
_NEWS_AGAIN = _pattern(r"(?:go |take me |get )?back to (?:the |today's )?(?:news|headlines)|(?:the )?(?:news|headlines) again|(?:show|bring up|pull up)(?: me)? (?:the )?(?:news|headlines) again|other (?:news|headlines|stories)")
_READ_PAGE = _pattern(r"(?:read|read out|read aloud)(?: me| us)? (?:the|this|that)(?: whole| entire| full)? (?:article|story|piece|report|post|page|news)(?: (?:out(?: loud)?|aloud|to me|for me))*|read (?:it |this |that )?(?:all|the whole thing)(?: to me| out)?")
_GO_ON = _pattern(r"go on|continue|carry on|keep (?:going|reading)|read on|(?:and )?(?:the )?(?:next|rest)(?: (?:part|bit|paragraph|of it))?|more|and then")
_ENOUGH = _pattern(r"(?:that(?:'s| is|’s) )?enough(?: of that| reading)?|stop reading|(?:you can )?stop there|that will do")


def meant(text: str, around: Around) -> Optional[Meant]:
    """What a short word after an answer stands for, with what is around now. None when it is no such word."""
    said = " ".join(text.split())
    if not said or len(said) > 90:
        return None
    if around.reading and _GO_ON.fullmatch(said):
        return Meant(Command("read_on", said))
    if around.reading and _ENOUGH.fullmatch(said):
        return Meant(Command("read_off", said))
    if _DEEPER.fullmatch(said):
        if around.article or around.named:
            return Meant(Command("story", "this"))      # an article is gone into; anything else she found is looked up in full
        return Meant(words="tell me more")
    if _WAY.fullmatch(said):
        return Meant(Command("directions", "there"))
    if _TIME_THERE.fullmatch(said):
        return Meant(Command("time_in", "there"))
    if _WEATHER_THERE.fullmatch(said):
        return Meant(Command("weather", "there"))
    if _WEATHER_HERE.fullmatch(said):
        return Meant(Command("weather", ""))
    if _MAP_IT.fullmatch(said):
        if not around.place and around.picture:
            return Meant(Command("where_taken", said))  # of a photo, where it is has to be worked out first
        return Meant(Command("map", "there"))
    if _SHORTER.fullmatch(said):
        if around.said:
            return Meant(Command("shorter", said))
        return Meant(words="in short") if around.text or around.named else Meant(Command("shorter", said))
    if _SUM.fullmatch(said):
        return Meant(words="in short")
    if _CLOSE_IT.fullmatch(said):
        return Meant(Command("close_mine", said)) if around.own else Meant(Command("close_window", "window"))
    if _NEWS_AGAIN.fullmatch(said):
        return Meant(Command("news", "show me the news"))
    if _READ_PAGE.fullmatch(said):
        return Meant(words="read this") if around.text and not around.article else Meant(Command("read_page", said))
    return None


def first_sentence(lines: list[str]) -> str:
    """The short of what was said: its first sentence, without what led up to it."""
    whole = " ".join(line.strip() for line in lines if line.strip())
    first = re.split(r"(?<=[.!?])\s+(?=[A-Z“\"'(])", whole, maxsplit=1)[0].strip() if whole else ""
    first = re.sub(r"^(?:In short|Well|So|Now|Right|Briefly)[:,]\s+", "", first)
    return first[:1].upper() + first[1:] if first else ""
