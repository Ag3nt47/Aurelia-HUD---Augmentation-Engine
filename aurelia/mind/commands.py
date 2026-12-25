"""What can be asked of the HUD itself. These are understood here, at once, with or without a model."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

CALLED = re.compile(r"^\s*(?:hey |ok(?:ay)? |hi )?(?:aurelia|orelia|aurellia|aurelia's)\b[\s,.!:?-]*", re.IGNORECASE)

#: Each is the whole of what was said, not a word inside it: "stop" is an order, "stop the server
#: from crashing" is a request.
_PATTERNS: tuple[tuple[str, str], ...] = (
    ("stop", r"(stop|halt|abort|freeze|cancel( that| it)?|enough|stop (it|that|everything|now|talking)|never ?mind|be quiet|quiet|shut up|hush)"),
    ("help", r"(help( me)?|what can (you|i) (do|say|ask)( here)?|(show me |what are )?(the |your |my )?(keys|commands|shortcuts)|how do(es)? (this|you) work)"),
    ("brief", r"(brief me|give me (a |the )?(brief|briefing|rundown|summary)|catch me up|what('s| is) (the story|going on|happening)( so far)?|where (are|were) we|status( report)?|sitrep)"),
    ("what", r"(what('s| is) (this|that|here)|what am i (looking at|pointing at|on))"),
    ("compare", r"(compare( (this|these|them|both))?|what('s| is) (different|the difference)|what (changed|has changed)|do (they|these) (agree|match))"),
    ("pin", r"(lock( on)?( to)?( (this|that|it|here))?|pin (this|that|it)|hold (this|that|it))"),
    ("unpin", r"(unlock|unpin|let go|release( (this|that|it))?)( (this|that|it))?"),
    ("widen", r"(wider|widen|zoom out|bigger|expand|the whole (thing|line|paragraph|window))"),
    ("narrow", r"(narrower|narrow|zoom in|smaller|just the word)"),
    ("away", r"(look away|stop (looking|watching)|close your eyes|privacy( mode)?|don'?t look|pause (watching|looking))"),
    ("back", r"(look (back|again)|open your eyes|start (looking|watching)|resume (watching|looking)|you can look)"),
    ("board", r"(show|open|hide|close)( me)? the (story ?board|story|braid|board)"),
    ("forget", r"(clear|forget|erase|wipe) the (story ?board|story|braid|board)"),
    ("clear_marks", r"(clear|remove|hide) (the |your |all )*(marks|drawings|annotations|arrows)"),
    ("mute", r"(mute|voice off|stop speaking|go silent)"),
    ("unmute", r"(unmute|voice on|speak( up)?|talk to me)"),
    ("yes", r"(yes|yeah|yep|approve(d)?|go ahead|do it|allow( it)?|confirm(ed)?|proceed)"),
    ("no", r"(no|nope|reject(ed)?|deny|denied|don'?t( do (it|that))?|refuse)"),
)
_COMPILED = tuple((name, re.compile(rf"(?:please |can you |could you |now |just )*{pattern}(?: please| now| for me| aurelia)*[.!?\s]*", re.IGNORECASE)) for name, pattern in _PATTERNS)
_WITH = (
    ("note", re.compile(r"(?:note|write down|add to the (?:story ?board|story|board))(?: that)?[:,]?\s+(.{3,300})", re.IGNORECASE)),
    ("remember", re.compile(r"remember(?: that)?[:,]?\s+(.{3,300})", re.IGNORECASE)),
    ("consult", re.compile(r"(?:ask|take (?:this|it) to|discuss (?:this )?with|consult) (?:the )?consilium(?: (?:about|whether|if|for))?[:,]?\s*(.{0,1500})", re.IGNORECASE | re.DOTALL)),
    ("autonomy", re.compile(r"(?:switch to |go to |set |be (?:an? )?|act as (?:an? )?)(observer|advisor|assistant|operator)(?: mode)?[.!\s]*|(observer|advisor|assistant|operator) mode[.!\s]*", re.IGNORECASE)),
)


@dataclass(frozen=True)
class Command:
    name: str
    text: str = ""


def called(text: str) -> tuple[bool, str]:
    """Whether Aurelia was addressed by name, and what was said without it."""
    found = CALLED.match(text)
    return (True, text[found.end():].strip()) if found else (False, text.strip())


def understand(text: str) -> Optional[Command]:
    """The command this is, or None when it is something to think about."""
    text = called(text)[1]
    for name, pattern in _COMPILED:
        if pattern.fullmatch(text):
            return Command(name, text)
    for name, pattern in _WITH:
        found = pattern.fullmatch(text)
        if found:
            return Command(name, next((part for part in found.groups() if part), "").strip())
    return None
