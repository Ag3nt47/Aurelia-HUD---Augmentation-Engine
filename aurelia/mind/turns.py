"""Who has the floor: what somebody means who speaks while she does. No Qt and no model.

"Mm-hm" and "right" mean: go on. "Stop" means: be silent. "Yeah, skip that, just show the graph" means both that she is to be
silent and what to do instead. "Hold on" keeps her place until "go on".
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_END = r"[\s,.!?…;:-]*"
_SOUNDS = r"(?:m+[\s-]?h?m+(?:[\s-]?h?m+)*|mhm+|hm+|h+m+|uh[\s-]?huh|ah+|oh+|aha|huh|wow)"
_AGREE = (rf"(?:{_SOUNDS}|yeah|yep|yup|yes|ye|right|ok(?:ay)?|sure|true|exactly|absolutely|indeed|good|great|nice|cool|fine|interesting|all ?right|alright|of course|i see|got it|gotcha|"
          r"i know|makes sense|that makes sense|fair enough|no way|really|very good|thanks|thank you)")
_ONLY_AGREE = re.compile(rf"{_END}{_AGREE}(?:{_END}(?:and |oh |so )?{_AGREE}){{0,3}}{_END}", re.IGNORECASE)
_LEAD = re.compile(rf"{_END}(?:(?:{_AGREE}|no(?:pe)?|actually|well|so|and|but|please|sorry|hey)\b{_END})+", re.IGNORECASE)
#: What tells that a new request begins, where the listener wrote no comma.
_NEXT = (r"(?:just|and|then|instead|but|please|now|only|rather|let|let's|show|tell|open|close|give|find|read|search|play|make|put|take|bring|write|type|scan|explain|compare|go|do|is|are|was|did|does|can|could|"
         r"would|what|where|who|when|how|why|which|i)\b")
_STOP = re.compile(r"(?:(?:drop|leave|forget|ignore)(?: about)?(?: (?:that|it|this|the rest|all that|all of that))(?: (?:part|bit|one|out))?(?=\s*[,.!?…;:-]|\s*$|\s+(?:and|but|just|then|instead|please|now)\b)|"      # "leave it open" and "forget it is raining" are whole sentences
                   r"skip(?: about)?(?: (?:that|it|this|the rest|all that|all of that))(?: (?:part|bit|one|out))?|skip|stop(?: (?:it|that|everything|talking|there|speaking|reading))?|never ?mind(?: (?:that|it))?|"
                   r"(?:that(?:'s| is) )?enough(?: (?:of that|now))?|(?:be )?quiet|shut up|sh+|hush|cancel(?: (?:that|it))?|not (?:that|now)|"
                   r"i (?:don'?t|do not) (?:need|want|care about) (?:that|this|it|all that))"
                   rf"(?=\s*[,.!?…;:-]|\s*$|\s+{_NEXT})", re.IGNORECASE)
_WAIT = re.compile(rf"{_END}(?:(?:{_AGREE}|no|please|just){_END})?(?:wait|hold on|hang on|pause|(?:give me )?(?:one|a) (?:second|sec|moment|minute))(?:{_END}(?:wait|hold on|hang on|please|there|(?:for )?(?:one|a) (?:second|sec|moment|minute)))*{_END}", re.IGNORECASE)
_JUST = re.compile(rf"^(?:{_END}(?:just|only|and|then|instead|please|now|but|rather|can you just|could you just)\b)*{_END}", re.IGNORECASE)
_WAITED = re.compile(rf"{_END}(?:wait|hold on|hang on)\b{_END}", re.IGNORECASE)
#: A sentence that ends like this is not over yet.
_OPEN_END = re.compile(r"\b(?:and|or|but|so|to|the|a|an|of|for|from|with|in|on|at|by|my|your|his|her|their|our|if|when|because|that|which|then|than|is|are|was|um+|uh+|er+|like|about|into|versus|not|also|please|named|called)\W*$", re.IGNORECASE)


@dataclass(frozen=True)
class Turn:
    kind: str               # "agree", "stop", "wait" or "words"
    rest: str = ""          # what is asked for besides


def meant(text: str) -> Turn:
    """What is said into her sentence, her name already taken off."""
    text = text.strip()
    if not re.search(r"\w", text) or _ONLY_AGREE.fullmatch(text):
        return Turn("agree")
    if _WAIT.fullmatch(text):
        return Turn("wait")
    rest, stopped = text, False
    if (waited := _WAITED.match(rest)) and waited.end() < len(rest):            # "wait, show me that again"
        rest = rest[waited.end():]
    while True:
        lead = _LEAD.match(rest)
        found = _STOP.match(rest, lead.end() if lead else 0) or _STOP.match(rest)
        if not found:
            break
        stopped, rest = True, rest[found.end():]
    if not stopped:
        return Turn("words", rest)
    rest = _JUST.sub("", rest).strip()
    if _ONLY_AGREE.fullmatch(rest) or not re.search(r"\w", rest):
        rest = ""
    return Turn("stop", re.sub(r"\s+instead(?=[.!?]*$)", "", rest))


def finished(text: str, understood: bool = False) -> bool:
    """Whether a sentence sounds complete after a short rest: then nobody need wait for a longer one. ``understood``: it is an
    order of hers as it stands."""
    if not re.search(r"\w", text) or text.rstrip().endswith(("...", "…", ",", "-")) or _OPEN_END.search(text):
        return False
    return understood or text.rstrip()[-1] in ".!?" or meant(text).kind != "words"
