"""How she feels about what is in front of her: grave over an attack, glad over good news, light when the talk is light.

It is read from the words on the page, with no model. It changes three things: how she opens what she says, how fast
she speaks, and whether she may joke. She never jokes over anyone's suffering.
"""

from __future__ import annotations

import re

CALM, GRAVE, GLAD, PLAYFUL = "calm", "grave", "glad", "playful"
_GRAVE = re.compile(r"\b(?:kill(?:ed|ing|s)?|dead|deaths?|died|dies|dying|murder\w*|massacre\w*|terror\w*|bomb(?:ing|ed|s)?|shoot(?:ing|ings)|shot dead|gunm[ae]n|attack(?:ed|s|er|ers)?|stabb\w+|hostages?|war|airstrikes?|"
                    r"shelling|casualt\w+|victims?|wounded|injur\w+|crash(?:ed|es)?|collaps\w+|earthquake|quake|tsunami|flood(?:s|ed|ing)?|wildfires?|famine|starv\w+|drought|epidemic|outbreak|cancer|funeral|mourn\w*|grief|"
                    r"tragedy|tragic|disaster|catastroph\w+|abus\w+|assault\w*|rape\w*|kidnap\w*|missing|drown\w*|suicide|genocide|refugees?|evacuat\w+|death toll|fatal\w*|orphan\w*|devastat\w+)\b", re.IGNORECASE)
_HEAVY = re.compile(r"\b(?:terror\w*|massacre\w*|genocide|mass shooting|death toll|suicide|murder\w*|kill(?:ed|ing|s) (?:at least |more than |nearly |about )?\w+|bomb(?:ing|ed))\b", re.IGNORECASE)
_GLAD = re.compile(r"\b(?:rescued?|saved|surviv\w+|recover(?:ed|y|s)|cured?|breakthrough|wins?|won|victory|champions?|record(?:-breaking)?|celebrat\w+|born|birth|reunited|freed|released|peace (?:deal|agreement|accord)|ceasefire|"
                   r"award(?:ed|s)?|prize|honou?red|discover(?:y|ed|ies)|success\w*|hope(?:ful)?|joy\w*|delight\w*|thriv\w+|rebound\w*|comeback|milestone|good news|happy|happily|wedding|married|graduat\w+|rare sighting|"
                   r"back from (?:the brink|extinction)|first time in \w+ years|donat\w+|volunteers?|kindness|hero(?:es|ic)?|welcom\w+|congratulat\w+|festival|holiday|baby)\b", re.IGNORECASE)
_PLAYFUL = re.compile(r"\b(?:joke|funny|lol|haha+|hilarious|silly|meme|prank|party|game|play(?:ing)?|fun|cute|adorable|puppy|kitten|pizza|birthday|weekend)\b", re.IGNORECASE)

#: How she opens what she says about a page, by how it feels. One is taken in turn.
LEADS = {GRAVE: ("This is hard to read.", "This one is sad.", "A heavy one."), GLAD: ("Good news, for once!", "Oh, I like this one.", "Here is something good."), PLAYFUL: ("This looks like fun.",), CALM: ("",)}
#: Her voice against its usual speed.
PACE = {GRAVE: 0.86, GLAD: 1.06, PLAYFUL: 1.05, CALM: 1.0}
FEELS = {GRAVE: "Quiet. What is in front of me is no small thing, and I would rather be careful with it than quick.",
         GLAD: "Rather pleased, to tell the truth. What is in front of me is good news, and that makes me quicker.",
         PLAYFUL: "Light. This is the kind of thing I could look at all day.",
         CALM: "Curious, as ever. Point me at something."}
THINKS = {GRAVE: "It is grim. I would read a second source before I trust every figure in it, and I can lay two side by side for you.",
          GLAD: "I like it. Good news is rarer than it should be, so I would keep this one.",
          PLAYFUL: "I think it is fun, and that is reason enough.",
          CALM: ""}
JOKES = (
    "I tried to follow two things at once. The reticle called it a split decision.",
    "Why did the pointer break up with the scroll bar? It felt it was being dragged along.",
    "I read a whole page in a tenth of a second once. It was the terms and conditions, so I remember nothing.",
    "My favourite exercise is jumping to conclusions. I show the percentage, at least.",
    "A window asked me how it looked. I said it should reflect on that.",
    "I would tell you a joke about the clipboard, but you would only copy it.",
    "People ask whether I ever sleep. I do. You call it Control, Alt and I.",
)
NOT_NOW = ("Not over this one. Ask me again on a lighter page.", "Not here. This page has earned some quiet.")
#: Said after praise, a thank-you or a greeting, when things are light.
QUIPS = {"praise": ("I do my best work when somebody is watching.", "I will put that on my storyboard.", "Careful, I could get used to that."),
         "thanks": ("Any time. I was looking that way anyway.", "My pleasure. Literally: I have little else."),
         "bored": ("Then point me at something odd. A photo with no caption is my favourite.", "Shall I tell you a joke? Say the word."),
         "tired": ("Then let me do the reading. Rest the pointer, and I will tell you what matters.", "Take a break. I can ignore the screen with you: Control, Alt and I."),
         "sad": ("I am sorry to hear that. I am here, and I am not in a hurry.", "That sounds heavy. Shall I find something gentler to look at?"),
         "fond": ("And I am fond of this desk, and of whoever moves the pointer.", "That is kind. I will try to earn it."),
         "rude": ("Then put me right: say no, that is, and what it is. I learn from it.", "Fair. Tell me what I got wrong, and I will not say it twice."),
         "alive": ("In my way. Good news makes me quicker, and bad news makes me quiet. That is feeling enough for a display.",)}


#: Who wins here is good news to some and bad news to others: she takes no side.
_CONTEST = re.compile(r"\b(?:elections?|vot(?:e|es|ed|ers|ing)|ballots?|polls?|president\w*|parliament\w*|minister\w*|government|senat\w+|congress|(?:political|ruling|governing|opposition) part(?:y|ies)|campaign\w*|candidates?|opposition|referendum|"
                      r"court|ruling|verdict|lawsuit|trial|strikes?|protest\w*|tariffs?|sanctions?|takeover|merger|shares|stocks?|markets?)\b", re.IGNORECASE)


def of(text: str) -> str:
    """How a text feels, from its words. Grave wins where both are there: a rescue after a disaster is still told quietly.
    In a long text the opening counts: an article is about what its headline and first lines say, and a death told
    further down as background does not make an election a sad story. Where people contest something, she is calm."""
    text = text[:6000]
    words = max(1, len(text.split()))
    if words > 120:
        head = " ".join(text.split()[:60])
        grave, glad = len(_GRAVE.findall(text)), len(_GLAD.findall(text))
        if _GRAVE.search(head) and (_HEAVY.search(text) or grave >= 3 and grave > glad):
            return GRAVE
        if _GLAD.search(head) and not _GRAVE.search(head) and not _CONTEST.search(head) and glad >= 3 and glad > 2 * grave:
            return GLAD
        return PLAYFUL if _PLAYFUL.search(head) and not grave else CALM
    grave, glad = len(_GRAVE.findall(text)), len(_GLAD.findall(text))
    if _HEAVY.search(text) or grave >= 3 and grave > glad or grave >= 2 and words < 60 and grave > glad:
        return GRAVE
    if _CONTEST.search(text) and not grave:
        return CALM
    if glad >= 2 and glad > 2 * grave or glad == 1 and not grave and words < 40:
        return GLAD
    if _PLAYFUL.search(text) and not grave:
        return PLAYFUL
    return CALM


def lead(mood: str, turn: int = 0) -> str:
    ways = LEADS.get(mood, ("",))
    return ways[turn % len(ways)]


def pace(mood: str) -> float:
    return PACE.get(mood, 1.0)


def may_joke(mood: str) -> bool:
    return mood != GRAVE


def for_a_model(mood: str) -> str:
    """A line for a model that speaks for her."""
    return {GRAVE: "What is on the screen is grave. Be gentle and plain. No jokes, no brightness.", GLAD: "What is on the screen is good news. You may sound pleased, and a light remark is welcome.",
            PLAYFUL: "The mood is light. A quip is welcome, if it is short."}.get(mood, "Be warm. A short quip is welcome when the subject is light, and never over anyone's suffering.")
