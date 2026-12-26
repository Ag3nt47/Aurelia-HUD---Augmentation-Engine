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
    ("visor_on", r"(show|open|turn on)( me)?( the| your)? (visor|instruments|gauges|hud)"),
    ("visor_off", r"(hide|close|turn off)( the| your)? (visor|instruments|gauges|hud)"),
    ("update", r"(update( yourself| now| aurelia)?|check for( an| any)? updates?|(are you|is there)( up to date| an(y)? updates?| a new(er)? version))"),
    ("details_on", r"(show|turn on|open)( me)?( the| your)? (details?|detail box(es)?|info box(es)?)"),
    ("details_off", r"(hide|turn off|close|no)( the| your)? (details?|detail box(es)?|info box(es)?)"),
    ("scan", r"(scan( (the|my|this))?( (screen|desktop|everything|all))?|what('s| is) on (the|my|this) screen|(show|mark|number|find) (me )?everything( (you (can )?see|on (the|my) screen))?|what (can|do) you see)"),
    ("forget", r"(clear|forget|erase|wipe) the (story ?board|story|braid|board)"),
    ("clear_marks", r"(clear|remove|hide) (the |your |all )*(marks|drawings|annotations|arrows)"),
    ("voice_natural", r"(use|speak with|give me|turn on) (your|the|a) (own|natural|real|nice(r)?|better) voice"),
    ("voice_system", r"use the (computer'?s|system'?s?|old)( own)? voice"),
    ("mute", r"(mute|voice off|stop speaking|go silent)"),
    ("unmute", r"(unmute|voice on|speak( up)?|talk to me)"),
    ("agenda", r"(what('s| is) (next|on( today| tomorrow)?|coming up|on my (schedule|calendar|agenda)( today| tomorrow)?|today|tomorrow)|(show me |what('s| is) |open )?my (schedule|calendar|agenda|day)( today| tomorrow)?( look like)?|what do i have (today|tomorrow|this week|next|on))"),
    ("streets_on", r"(show|turn on|load|use)( me)?( the)? (streets|street maps?)"),
    ("streets_off", r"(hide|turn off|no|stop)( the)? (streets|street maps?)"),
    ("yes", r"(yes|yeah|yep|approve(d)?|go ahead|do it|allow( it)?|confirm(ed)?|proceed)"),
    ("no", r"(no|nope|reject(ed)?|deny|denied|don'?t( do (it|that))?|refuse)"),
)
_COMPILED = tuple((name, re.compile(rf"(?:please |can you |could you |now |just )*{pattern}(?: please| now| for me| aurelia)*[.!?\s]*", re.IGNORECASE)) for name, pattern in _PATTERNS)
_WITH = (
    ("go", re.compile(r"(?:(?:lock|snap|jump|go|point|move)(?: on)?(?: ?to)? |select |pick |take )?(?:the )?(?:number |no\.? ?|#)?(\d{1,3})[.!\s]*", re.IGNORECASE)),
    ("find", re.compile(r"(?:where(?:'s| is)|find|locate|lock on ?to|snap to|point (?:at|to|me to)|show me|go to) (?:the |a |an |my )?(.{2,60}? (?:button|link|field|box|icon|menu|tab|checkbox|setting))(?: on (?:the|my|this) screen)?[?.!\s]*|(?:where(?:'s| is)|find|locate|show me) (?:the |a |an |my )?(.{2,60}?) on (?:the|my|this) screen[?.!\s]*", re.IGNORECASE)),
    ("remind", re.compile(r"(?:remind me (?:to |about |of |that )?|i have (?:an? |my )?|put on my (?:schedule|calendar|agenda)[:,]?\s*|(?:add|schedule) (?=.{3,200} (?:on|at|for|by|tomorrow|today)\b))(.{3,300})", re.IGNORECASE)),
    ("home", re.compile(r"(?:(?:my )?home is|i live in|i am based in|i'm based in)\s+(?:in )?(.{2,80}?)[.!\s]*", re.IGNORECASE)),
    ("route", re.compile(r"(?:(?:show|give|plot|map|bring up|pull up|find)(?: me)? )?(?:the |a |my )?(?:flight|route|way|trip|journey|path|distance)(?: path| route)?\s+((?:from|between)\s+.{2,140}?)[?.!\s]*|how far is(?: it)?\s+((?:from\s+)?.{2,60}?\s(?:from|to)\s.{2,80}?)[?.!\s]*", re.IGNORECASE)),
    ("trip", re.compile(r"(?:plan|build|make|create|put together|draw up|work out|organi[sz]e|book)(?: me| us)? ((?:the |my |our |an? )?(?:(?:(?:[\w'-]+ ){0,3}(?:itinerary|trip|journey|holiday|vacation|travels?|visit|weekend))\b.{0,120}?))[?.!\s]*", re.IGNORECASE)),
    ("pages", re.compile(r"((?:open|show|pull up|bring up|find|get|book)(?: me| us)? (?:(?:the|a|my|some|our) )*(?:hotels?|trains?|flights?)(?:(?:,| and|,? and) (?:the |my |a )?(?:hotels?|trains?|flights?))*(?: (?:web ?)?(?:pages?|sites?|tickets?|bookings?))?(?: (?:in|to|for|from) .{2,80}?)?)[?.!\s]*", re.IGNORECASE)),
    ("map", re.compile(r"(?:where(?:'s| is)|show me|show|open|pull up|bring up)\s+(?:a |the )?(?:map of|on (?:a|the) map)\s+(.{2,120}?)[?.!\s]*|(?:where(?:'s| is)|(?:what(?:'s| is)|show me) (?:at )?(?=-?\d{1,2}\.\d))\s*(.{2,80}?)(?: on (?:a|the) map)?[?.!\s]*|(?:map|(?:show|put|pull up) (?=(?:this|that|it)\b))\s*(.{2,80}?)(?: on (?:a|the) map)[?.!\s]*", re.IGNORECASE)),
    ("save_workspace", re.compile(r"(?:save|remember|keep) (?:this|these|these windows|this setup|what is open)(?: windows)? as (?:my |the )?(.{2,40}?)(?: work ?space| set ?up)?[.!\s]*", re.IGNORECASE)),
    ("prepare", re.compile(r"(?:prepare|set up|get (?:me )?ready|open what i need|get (?:my )?things ready|set me up)(?: for| my| me for)?(?: (?:the|my|some))?\s+(.{3,120}?)[.!\s]*", re.IGNORECASE)),
    ("finished", re.compile(r"(?:i(?:'ve| have)? (?:finished|completed)|i am done with|i'm done with|mark)\s+(?:my |the )?(.{3,120}?)(?: as done| is done)?[.!\s]*", re.IGNORECASE)),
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
