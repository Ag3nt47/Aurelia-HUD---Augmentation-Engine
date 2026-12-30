"""Talking without a model: quick, to the point, and about what is in front of the person.

A model reasons. This does not: it answers from what she has. The box of text the pointer is in, the word it
is on, what she found out about the thing, what she said a moment ago, the storyboard and the schedule. It
takes up a follow-up ("and when?", "tell me more", "say that again"), asks back when "this" points at
nothing, and says plainly when a question is beyond it, with what she can do in its place. With a model
in the conversation only the things that need no thought are answered here, at once.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from . import mood, reading, sums
from .commands import Command
from .understanding import _sentences

Row = tuple[str, str, str]


@dataclass
class Scene:
    """What she has to go on when something is said."""

    thing: str = ""                     # what the reticle is on, in its own words
    kind: str = ""
    sentence: str = ""                  # the line around it
    box: str = ""                       # the box of text it is in
    subject: str = ""                   # the document, page or window
    name: str = ""                      # what she found it to be
    rows: tuple[Row, ...] = ()          # and what she has on it
    text: str = ""                      # the write-up she found
    clashes: tuple[str, ...] = ()       # what disagrees on the storyboard, as sentences
    next_plan: str = ""
    looking: bool = True
    model: bool = False
    mood: str = ""                      # how what is in front of her feels: grave, glad, playful or calm
    now: Optional[datetime] = None


@dataclass
class Reply:
    say: list[str] = field(default_factory=list)
    do: Optional[Command] = None        # something to carry out as well
    offer: Optional[Command] = None     # what a yes to her question would mean


_HELLO = re.compile(r"(?:hi|hello|hey|good (?:morning|afternoon|evening|day)|morning|evening|yo|greetings)(?: there| aurelia)?[.!\s]*", re.IGNORECASE)
_THANKS = re.compile(r"(?:thanks?(?: you)?(?: (?:a lot|very much|so much|aurelia))?|cheers|much appreciated|ta|thx|great,? thanks|perfect,? thanks)[.!\s]*", re.IGNORECASE)
_PRAISE = re.compile(r"(?:(?:well|nicely) done|good (?:job|work|girl|one)|nice(?: one| work)?|great(?: job| work)?|perfect|awesome|brilliant|excellent|you(?:'re| are) (?:the best|great|amazing|good)|love it|impressive)[.!\s]*", re.IGNORECASE)
_HOW = re.compile(r"(?:how are you(?: doing| today)?|how(?:'s| is) it going|are you (?:ok|okay|alright)|you (?:ok|okay)|how do you feel)[?.!\s]*", re.IGNORECASE)
_THERE = re.compile(r"(?:are you (?:there|awake|with me|listening|ready|up)|you there|(?:can|do) you hear me|is (?:this|the microphone) (?:thing )?on|testing|ready)[?.!\s]*", re.IGNORECASE)
_GREETS = re.compile(r"((?:hi|hello|hey|good (?:morning|afternoon|evening|day)|morning|evening)(?: there)?)[,.!]\s+(.{3,})", re.IGNORECASE)
_WHO = re.compile(r"(?:who|what) are you|what(?:'s| is) your name|introduce yourself|tell me about yourself", re.IGNORECASE)
_BYE = re.compile(r"(?:bye|goodbye|good ?night|see you(?: later)?|that(?:'s| is| will be) all(?: for now)?|i(?:'m| am) done(?: for (?:now|today))?|later)[.!\s]*", re.IGNORECASE)
_SORRY = re.compile(r"(?:sorry|my bad|oops|never ?mind|forget it|ignore that)[.!\s]*", re.IGNORECASE)
_AGAIN = re.compile(r"(?:(?:say|repeat) (?:that|it)(?: again)?|(?:come|say) again|again|what(?: did you say| was that)?|pardon(?: me)?|sorry\?|i (?:didn'?t|did not) (?:catch|hear|get) that|once more|repeat)[?.!\s]*", re.IGNORECASE)
_MORE = re.compile(r"(?:(?:tell me |say |give me )?(?:some |a bit |a little )?more(?: about (?:it|this|that))?|go on|continue|and\??|what else(?: is there| do you (?:have|know))?|anything else|keep going|and then)[?.!\s]*", re.IGNORECASE)
_WHY = re.compile(r"(?:why(?: is that| so| not)?|how come|how do you know(?: that)?|says who|where (?:is|did) (?:that|this|it) (?:from|come from)|what(?:'s| is) your source)[?.!\s]*", re.IGNORECASE)
_READ = re.compile(r"(?:read|read out|read aloud) (?:this|that|it|the (?:text|paragraph|box|note|mail|email|message|page|article|story|caption|write-?up))(?: (?:out(?: loud)?|aloud|to me|for me))*[.!\s]*|read (?:to me|it to me|me (?:this|that))[.!\s]*", re.IGNORECASE)
_GIST = re.compile(r"(?:what does (?:this|that|it|the (?:text|paragraph|box|note|mail|email|message|article|page|story)) say|what(?:'s| is) (?:this|that|it|the (?:text|paragraph|note|mail|email|message)) (?:about|saying)|"
                   r"(?:summari[sz]e|sum up|gist of|give me the gist of|short version of|shorten|explain) (?:this|that|it|(?:the|this) (?:text|paragraph|box|note|mail|email|message|article|page|story))|tl;?dr|"
                   r"what(?:'s| is) (?:the gist|the point|it about|in (?:this|that|here))|sum(?: it)? up|in short)[?.!\s]*", re.IGNORECASE)
_WANTS = re.compile(r"what (?:does|do) (?:this|that|it|they|he|she) (?:ask|want|need)(?: (?:of|from) me| me to do)?|what (?:am i|do i have) (?:supposed |meant )?to do|is there anything (?:to do|i (?:must|should|have to) do)|what(?:'s| is) (?:asked|needed|wanted)", re.IGNORECASE)
_WORD = re.compile(r"what (?:does|is) (?:this|that) word(?: mean)?(?: here)?|what does (?:this|that|it) mean(?: here)?|(?:explain|define) (?:this|that)(?: word)?|what(?:'s| is) the meaning of (?:this|that|it)", re.IGNORECASE)
_JOKE = re.compile(r"(?:(?:tell|give) (?:me|us) (?:a|another|one more) joke|(?:another|one more) (?:joke|one)|make me (?:laugh|smile)|say something funny|(?:do you )?know (?:a|any) jokes?|cheer me up|joke)[?.!\s]*", re.IGNORECASE)
_FEEL = re.compile(r"(?:how do you feel(?: about (?:all )?(?:this|that|it|of (?:this|that|it)))?|how are you feeling|what(?:'s| is) your mood|are you (?:happy|sad|ok(?:ay)?)|how does (?:this|that|it) make you feel)[?.!\s]*", re.IGNORECASE)
_OPINION = re.compile(r"(?:what do you (?:think|make)(?: (?:of|about) (?:this|that|it))?|(?:do )?you like (?:this|that|it)|is(?:n't| not)? (?:this|that|it) (?:sad|awful|terrible|great|good|nice|wonderful|lovely)|thoughts)[?.!\s]*", re.IGNORECASE)
_COUNT = "zero|none|one|two|three|four|five|six|seven|eight|nine|ten"
_SCORE = re.compile(rf"(?:(?:that(?:'s| was| is| makes)|you (?:got|scored|had)|so,?|score:?) )?(\d{{1,3}}|{_COUNT}) (?:out )?of (\d{{1,3}}|{_COUNT})(?: (?:right|correct|countries|photos|points))*[.!\s]*", re.IGNORECASE)
_ALIVE = re.compile(r"(?:are you (?:alive|real|human|a (?:person|robot|machine|computer|program)|conscious|sentient)|do you (?:have|feel) (?:feelings|emotions|anything)|can you feel)[?.!\s]*", re.IGNORECASE)
_STATES = (("bored", re.compile(r"i(?:'m| am) (?:so |really |a bit )?bored[.!\s]*", re.IGNORECASE)), ("tired", re.compile(r"i(?:'m| am) (?:so |really |a bit )?(?:tired|exhausted|worn out|sleepy)[.!\s]*", re.IGNORECASE)),
           ("sad", re.compile(r"i(?:'m| am) (?:so |really |a bit |feeling )?(?:sad|down|upset|lonely|stressed|anxious|having a bad day)[.!\s]*", re.IGNORECASE)),
           ("fond", re.compile(r"(?:i (?:love|like|adore) you|you(?:'re| are) (?:the best|my favou?rite|amazing|wonderful|lovely|sweet|cute|funny))[.!\s]*", re.IGNORECASE)),
           ("rude", re.compile(r"(?:you(?:'re| are) (?:wrong|stupid|dumb|useless|slow|annoying)|that(?:'s| is| was) (?:wrong|stupid|dumb|rubbish|nonsense)|shut up)[.!\s]*", re.IGNORECASE)))
_ABOUT_IT = re.compile(r"\b(?:this|that|it|its|here|these|those|they)\b", re.IGNORECASE)
_QUESTION = re.compile(r"^(?:who|whom|whose|what|when|where|which|why|how|is|are|was|were|do|does|did|can|could|will|would|should|has|have)\b|\?\s*$", re.IGNORECASE)
_THINKS = re.compile(r"\b(?:why|should i|do you think|would you|what if|how (?:do|would|should|can) (?:i|we)|is it (?:worth|good|bad|true|right|wrong|safe)|better|best|recommend|advice|opinion|explain|compare|difference)\b", re.IGNORECASE)
#: Words of a question, and the rows of what she found that answer them.
_ASKS_FOR = (
    (r"how (?:big|large|long|tall|high|wide|small)|what size|\bsize\b|\blength\b|\bheight\b|dimension", ("size", "length", "height", "wingspan", "width", "diameter", "area", "tall", "long")),
    (r"how (?:heavy|much (?:does|do) (?:it|they) weigh)|\bweigh", ("weight", "mass", "weighs")),
    (r"how old|what age|when (?:was|were|did)|what year|how long ago|\bbuilt\b|\bfounded\b|\bborn\b|\breleased\b", ("age", "year", "built", "born", "founded", "first", "made in", "released", "introduced", "when", "since", "from")),
    (r"how fast|top speed|\bspeed\b", ("speed", "fast", "knots", "mph")),
    (r"where (?:is|are|does|do|was|were)|what (?:country|place|city)|\blocat|live|\bfrom\b|\bfound\b|habitat|range", ("where", "lives", "found in", "habitat", "range", "country", "place", "location", "home", "from", "origin", "base", "at")),
    (r"who (?:made|makes|built|builds|owns|wrote|painted|created|designed|runs|operates|flies)|\bmaker\b|\bowner\b|\bmanufacturer\b|\bauthor\b|\boperator\b", ("made by", "maker", "manufacturer", "owner", "author", "by", "operator", "airline", "company", "who")),
    (r"how much|\bprice\b|\bcost|\bworth\b|for sale", ("price", "cost", "new", "used", "worth", "value")),
    (r"how many|\bnumber of\b|population", ("number", "count", "population", "left", "seats", "built")),
    (r"what (?:kind|sort|type|species|breed|model|make)|what is it(?: exactly)?|which (?:one|kind|model)", ("this is", "kind", "type", "species", "breed", "family", "class", "model", "make", "looks like", "is")),
    (r"what (?:does|do) (?:it|they) eat|\bdiet\b|\bfood\b", ("eats", "diet", "food")),
    (r"(?:is|are) (?:it|they) (?:dangerous|endangered|rare|safe|protected)|\bstatus\b|\bendangered\b", ("status", "conservation", "danger", "safety", "rating")),
)


def asks_about_text(text: str) -> bool:
    """"Read this to me", "sum it up": answered from the text under the reticle, without a model."""
    return bool(_READ.fullmatch(text) or _GIST.fullmatch(text))


def _a(name: str) -> str:
    """With its article, where it takes one: a lion, an owl, the Moon as it is."""
    if not name or name[0].isupper() or name.split()[0].lower() in ("a", "an", "the", "some") or name.endswith("s") and not name.endswith("ss"):
        return name
    from .scholar import a_or_an
    return f"{a_or_an(name)} {name}"


def _first(sentences: list[str], most: int = 2) -> list[str]:
    return [s if s.endswith((".", "!", "?", "…")) else s + "." for s in sentences[:most]]


def _count(said: str) -> int:
    return int(said) if said.isdigit() else max(0, _COUNT.split("|").index(said.lower()) - 1) if said.lower() != "zero" else 0


def _scored(right: int, of: int) -> str:
    """What she makes of a score she is told: glad of a good one, and plain about a poor one and why."""
    words = ("None", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten")
    count = f"{words[right] if right < len(words) else right} of {words[of].lower() if of < len(words) else of}"
    if right == of:
        return f"{count}. A clean sheet. I will take it."
    if right * 3 >= of * 2:
        return f"{count}. I am pleased with that. Where I was wrong, I had the land to go by and nothing written."
    if right * 2 >= of:
        return f"{count}. About what I expect from roads with nothing written on them. Give me a sign, and I do better."
    return f"{count}. That is poor, and I will not dress it up. A road with no sign and no landmark leaves me the land alone, and the land repeats itself."


class Chat:
    """Remembers a little of the talk: what she said last, what she has told of a thing already, and what she offered."""

    def __init__(self) -> None:
        self.last: list[str] = []           # what she said in her last turn
        self.before: str = ""               # what the person said before this
        self.told: dict[str, int] = {}      # how far into a write-up she has got, by what it is about
        self.offer: Optional[Command] = None
        self._turn = 0
        self._jokes = -1
        self._speaking: list[str] = []

    # -- what the talk leaves behind
    def said(self, sentence: str) -> None:
        self._speaking.append(sentence)

    def _vary(self, *ways: str) -> str:
        """Not the same words each time."""
        self._turn += 1
        return ways[self._turn % len(ways)]

    def turn(self) -> None:
        """Something is said to her: what she said since the last time is her last turn now. An order is answered without a
        word of this talk, so the turns are counted here and not by the replies."""
        if self._speaking:
            self.last, self._speaking = self._speaking, []

    def shorter(self) -> Optional[str]:
        """What she said in her last turn, in one sentence. None when she said nothing, or no more than that."""
        from .followups import first_sentence
        said = self._speaking or self.last
        short = first_sentence(said)
        return short if short and len(short) < len(" ".join(said).strip()) else None

    def taken(self) -> Optional[Command]:
        """A yes to what she offered."""
        offer, self.offer = self.offer, None
        return offer

    def reply(self, text: str, scene: Scene) -> Optional[Reply]:
        """What to say to this, or None when it is for a model, or for nobody."""
        said, self.last, self._speaking = (self._speaking or self.last), (self._speaking or self.last), []
        text = " ".join(text.split())
        answer = self._reply(text, scene, said)
        self.before = text
        if answer is not None:
            self.offer = answer.offer
        return answer

    # -- the replies
    def _reply(self, text: str, scene: Scene, said: list[str]) -> Optional[Reply]:
        now = scene.now or datetime.now()
        if _AGAIN.fullmatch(text):
            return Reply(said[-3:] if said else [self._vary("I have not said anything yet.", "Nothing to repeat yet.")])
        feels = scene.mood or mood.of(f"{scene.sentence} {scene.box} {scene.text}")
        if _THANKS.fullmatch(text):
            return Reply([self._vary("Any time.", "You are welcome.", "Glad to.", "Of course.", *(mood.QUIPS["thanks"] if mood.may_joke(feels) else ()))])
        if _JOKE.fullmatch(text):           # hers, with a model or without: a joke is part of who she is
            if not mood.may_joke(feels) and scene.looking:
                return Reply([self._vary(*mood.NOT_NOW)])
            self._jokes += 1
            return Reply([mood.JOKES[self._jokes % len(mood.JOKES)]])
        if scene.looking or not _ABOUT_IT.search(text):
            worked_out = sums.answer(text, scene.thing, scene.sentence, scene.box, now)
            if worked_out:
                return Reply(worked_out)    # figures are worked out, with a model or without: a model guesses at them
        if scene.model:
            return None                 # the rest a model does better
        if _HELLO.fullmatch(text):
            part = "morning" if now.hour < 12 else "afternoon" if now.hour < 18 else "evening"
            lead = self._vary(f"Good {part}.", "Hello.", f"Good {part}. I am here.")
            follow = f"Next for you: {scene.next_plan}." if scene.next_plan else (f"Your reticle is on {self._on(scene)}." if self._on(scene) and scene.looking else "")
            return Reply([lead, *([follow] if follow else [])])
        if _PRAISE.fullmatch(text):
            return Reply([self._vary("Glad it helped.", "Thank you.", "Good to hear.", *(mood.QUIPS["praise"] if mood.may_joke(feels) else ()))])
        if _FEEL.fullmatch(text):
            return Reply([mood.FEELS[feels]])
        if (score := _SCORE.fullmatch(text)) and 0 < _count(score[2]) >= _count(score[1]):
            return Reply([_scored(_count(score[1]), _count(score[2]))])
        if _ALIVE.fullmatch(text):
            return Reply([mood.QUIPS["alive"][0]])
        if _OPINION.fullmatch(text) and mood.THINKS.get(feels):
            return Reply([mood.THINKS[feels]])
        for name, pattern in _STATES:
            if pattern.fullmatch(text):
                return Reply([self._vary(*mood.QUIPS[name])], offer=Command("joke", "tell me a joke") if name == "bored" else None)
        if _THERE.fullmatch(text):
            return Reply([self._vary("I am here, and I hear you.", "Here, and listening.", "With you. Go ahead.")])
        if (both := _GREETS.fullmatch(text)) and _THERE.fullmatch(both[2]):
            return Reply([f"Good {'morning' if now.hour < 12 else 'afternoon' if now.hour < 18 else 'evening'}. I am here, and I hear you."])
        if (both := _GREETS.fullmatch(text)) and (rest := self._reply(both[2], scene, said)) is not None and (first := self._reply(both[1], scene, said)) is not None:
            return Reply([*first.say[:1], *rest.say], rest.do, rest.offer)
        if _HOW.fullmatch(text):
            return Reply([{mood.GRAVE: "Quiet, over what is on this page. Otherwise well.", mood.GLAD: "Very well, with good news in front of me.", mood.PLAYFUL: "In a good mood."}.get(feels, self._vary("Well, thank you.", "All good here."))],
                         Command("vitals", "how are you"))
        if _WHO.search(text) and len(text) < 48:
            return Reply(["I am Aurelia, the heads-up display on this computer.", "I see what your reticle is on, read what it is in, look things up, keep the story of what you do, and work the computer when you ask."])
        if _BYE.fullmatch(text):
            return Reply([self._vary("I am here when you need me.", "Until later.", "I will keep watch.")])
        if _SORRY.fullmatch(text):
            return Reply([self._vary("No harm done.", "All right.", "Forgotten.")])
        if _MORE.fullmatch(text):
            return self._more(scene)
        if _WHY.fullmatch(text):
            return self._why(scene, said)
        if not scene.looking and _ABOUT_IT.search(text):
            return Reply(["I am not looking at the screen just now. Say look again, and ask me once more."])
        if _READ.fullmatch(text):
            if not reading.worth_reading(scene.box):
                if scene.name and (written := _sentences(scene.text)):       # on a picture there is no text to read: what she found on it is read
                    self.told[scene.name or scene.subject] = min(len(written), 4)
                    return Reply(_first(written, 4))
                return self._nothing_to_read(scene)
            return Reply(_first(_sentences(scene.box), 12))
        if _GIST.fullmatch(text) or _WANTS.search(text) and reading.worth_reading(scene.box):
            if not reading.worth_reading(scene.box):
                return self._nothing_to_read(scene) if not scene.name else self._more(scene, again=True)
            return self._gist(scene, asked_what_it_wants=bool(_WANTS.search(text)))
        if _WORD.fullmatch(text.rstrip("?.! ")):
            return self._word(scene)
        if _QUESTION.search(text):
            return self._question(text, scene)
        return None

    @staticmethod
    def _on(scene: Scene) -> str:
        return _a(scene.name) or (f"“{scene.thing[:60]}”" if scene.thing else "") or scene.subject

    def _nothing_to_read(self, scene: Scene) -> Reply:
        if scene.thing:
            return Reply([f"That is only “{scene.thing[:80]}”. Rest the reticle in a text, and I read all of it."])
        return Reply([self._vary("The reticle is on no text. Rest it in the paragraph you mean.", "Which text? Put the reticle in it and ask again.")])

    def _gist(self, scene: Scene, asked_what_it_wants: bool = False) -> Reply:
        read = reading.read(scene.box)
        if asked_what_it_wants:
            return Reply(_first(list(read.asks), 2) if read.asks else ["It asks nothing of you that I can find."])
        out = [f"In short: {read.gist}" if read.gist else "It says little."]
        if read.asks and read.asks[0] != read.gist:
            out.append(f"It asks: {read.asks[0]}")
        extra = [f"when: {read.days[0]}" if read.days else "", f"where: {', '.join(read.places[:2])}" if read.places else "", f"amounts: {', '.join(read.amounts[:2])}" if read.amounts else ""]
        if any(extra):
            out.append(("Also " + "; ".join(e for e in extra if e) + ".").replace("Also when", "When").replace("Also where", "Where").replace("Also amounts", "Amounts"))
        return Reply(out)

    def _word(self, scene: Scene) -> Reply:
        if not scene.thing or scene.kind not in ("word", "link"):
            return Reply(["Which word? Rest the reticle on it."])
        rows = dict((name, value) for name, value, _ in reading.word_rows(scene.thing, scene.sentence, scene.box or scene.sentence))
        out = [f"“{scene.thing}” is {rows['Is']}." if "Is" in rows else f"“{scene.thing}” here stands in: {scene.sentence[:200]}" if scene.sentence else f"I only have the word “{scene.thing}” itself."]
        if "Also" in rows:
            out.append(f"The text also says: {rows['Also']}")
        if "Is" not in rows:
            return Reply(out + ["Shall I look it up?"], offer=Command("look_up", scene.thing))
        return Reply(out)

    def _more(self, scene: Scene, again: bool = False) -> Reply:
        key = scene.name or scene.subject
        sentences = _sentences(scene.text)
        at = 0 if again else self.told.get(key, 1 if sentences else 0)
        if sentences and at < len(sentences):
            self.told[key] = at + 2
            return Reply(_first(sentences[at:], 2))
        facts = [f"{name}: {value}." for name, value, _ in scene.rows if name not in ("This is", "Looks", "Looks like", "Status", "How sure", "Window", "App") and value]
        shown = self.told.get(key + "#rows", 0)
        if facts[shown:shown + 2]:
            self.told[key + "#rows"] = shown + 2
            return Reply(facts[shown:shown + 2])
        if reading.worth_reading(scene.box):
            return self._gist(scene)
        if scene.name:
            return Reply([self._vary(f"That is all I have on {scene.name}. Shall I dig deeper?", f"I have told you what I have on {scene.name}. Shall I look further?")], offer=Command("look_up", scene.name))
        return Reply([self._vary("More about what? Rest the reticle on it.", "Point me at it, and I tell you what I have.")])

    def _why(self, scene: Scene, said: list[str]) -> Reply:
        if scene.clashes:
            return Reply([scene.clashes[0], "Nothing I have read says which is right."])
        if said and scene.name:
            return Reply([f"That is from what I looked up on {scene.name}. I pass it on; I cannot reason about the why of it without a model."])
        if said and reading.worth_reading(scene.box):
            return Reply(["Because the text says so. I read it; I do not judge it."])
        return Reply(["I cannot reason about why without a model. I can look it up, or read you what is there."])

    def _question(self, text: str, scene: Scene) -> Optional[Reply]:
        low = text.lower()
        if scene.rows and (scene.name or _ABOUT_IT.search(low)):
            for asked, names in _ASKS_FOR:
                if re.search(asked, low):
                    row = next(((name, value) for name, value, _ in scene.rows for key in names if key == name.lower() or key in name.lower().split() or name.lower().startswith(key)), None)
                    if row:
                        lead = f"{'This is' if row[0] == 'This is' else 'It looks like'} {_a(row[1])}" if row[0] in ("This is", "Looks like") else f"{row[0]}: {row[1]}"
                        return Reply([lead if lead.endswith(".") else lead + "."])
                    break
        for source, lead in ((scene.box, "It says: "), (scene.text, "")):
            if source and (found := reading.answer(text, source)):
                return Reply([lead + found])
        topic = self._topic(text, scene)
        if _THINKS.search(low) and not topic:
            return Reply(["That takes reasoning, and I have no model to think with yet. Start Ollama with a model, or choose Claude in the menu, and ask me again."])
        if _ABOUT_IT.search(low) and not (scene.thing or scene.name or scene.box):
            return Reply([self._vary("Which one do you mean? Rest the reticle on it and ask again.", "I am on nothing I can name. Point at it, and ask again.")])
        if topic:
            return Reply([self._vary(f"I do not have that yet. Shall I look up {topic}?", f"That is not in what I have here. Want me to look up {topic}?")], offer=Command("look_up", topic))
        return None

    @staticmethod
    def _topic(text: str, scene: Scene) -> str:
        """What a question is about, when it names it."""
        if _ABOUT_IT.search(text) and (scene.name or scene.kind in ("word", "link") and scene.thing):
            return scene.name or scene.thing
        whole = re.match(r"(?:what|who|where)(?:'s| is| are| was| were)\s+(?:an? )?(.{3,60}?)\s*\??$", text.strip(), re.IGNORECASE)
        found = whole or re.search(r"(?:about|is|are|was|were|of|does|do|did)\s+(?:an? |the )?([A-Z][\w'’-]+(?: [A-Z0-9][\w'’-]*){0,3}|[a-z][\w'’-]{3,}(?: [a-z][\w'’-]{3,}){0,2})\s*\??$", text.strip())
        topic = found.group(1) if found else ""
        if _ABOUT_IT.search(topic):
            return ""
        return "" if topic.lower() in ("this", "that", "there", "here", "going", "happening", "wrong", "right", "next", "new") else topic
