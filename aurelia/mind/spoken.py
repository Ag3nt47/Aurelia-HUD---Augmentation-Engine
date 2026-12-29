"""What people say to a computer, and what it comes down to: keys, a page, a search, a thing to click by its name.

One table for all apps, because browsers, editors and Windows itself share these keys. Several orders in one breath are
taken apart and done one after the other: "open Word and type Dear Sam, then press enter".
"""

from __future__ import annotations

import re
from typing import Callable, Optional
from urllib.parse import quote_plus

_NUMBERS = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
_NUMBERS |= {"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "to": 2, "for": 4}
_WINDOW = r"(?:(?:this|that|the|it|my)(?: (?:window|app|program|browser|page))?|window)"

#: What is said, the keys for it one after the other, and what she says of it. "|" parts keys pressed after each other.
KEYS = (
    (r"(?:go |take me )?back(?: (?:a|one) (?:page|step))?|(?:the )?(?:previous|last) page(?: again)?|page back", "alt+left", "the page before"),
    (r"(?:go )?forward(?: (?:a|one) page)?|page forward", "alt+right", "the page after"),
    (r"(?:refresh|reload)(?: (?:this|the|that|it))?(?: page| tab| site)?", "f5", "the page loaded again"),
    (r"(?:open )?(?:a )?new tab", "ctrl+t", "a new tab"),
    (r"(?:open )?(?:a )?new window", "ctrl+n", "a new window"),
    (r"(?:go to |switch to )?(?:the )?next tab", "ctrl+tab", "the next tab"),
    (r"(?:go to |switch to )?(?:the )?(?:previous|last) tab", "ctrl+shift+tab", "the tab before"),
    (r"(?:reopen|bring back|restore) (?:the |that |my )?(?:closed |last )*tab", "ctrl+shift+t", "the closed tab opened again"),
    (r"(?:go |scroll |jump )?to the (?:very )?(?:top|start|beginning)(?: of (?:the|this) (?:page|document|file))?", "ctrl+home", "the start of it"),
    (r"(?:go |scroll |jump )?to the (?:very )?(?:bottom|end)(?: of (?:the|this) (?:page|document|file))?", "ctrl+end", "the end of it"),
    (rf"(?:maximi[sz]e|enlarge)(?: {_WINDOW})?|make {_WINDOW} (?:big|bigger|full size)", "win+up", "the window made as large as it goes"),
    (rf"minimi[sz]e(?: {_WINDOW})?|(?:hide|put down) {_WINDOW}", "alt+space|n", "the window put down"),
    (r"(?:show|go to)(?: me)? (?:the |my )?desktop|(?:minimi[sz]e|hide) (?:everything|all(?: (?:the )?windows)?)", "win+d", "the desktop"),
    (rf"(?:snap|move|put|dock) {_WINDOW} (?:to |on )?(?:the )?left(?: (?:side|half))?", "win+left", "the window on the left half"),
    (rf"(?:snap|move|put|dock) {_WINDOW} (?:to |on )?(?:the )?right(?: (?:side|half))?", "win+right", "the window on the right half"),
    (r"(?:go |make it |enter |exit |leave )?full ?screen(?: mode)?(?: (?:on|off))?", "f11", "full screen on or off"),
    (r"(?:switch|next|flip|change|swap) windows?|(?:go )?back to the (?:last|previous|other) (?:window|app)", "alt+tab", "the other window"),
    (r"(?:open |show )?(?:the )?start(?: menu)?|open start", "win", "the Start menu"),
    (r"(?:open |show )?(?:the )?task ?view|(?:show )?all my windows", "win+tab", "all windows"),
    (r"(?:save|store)(?: (?:this|that|my work|my changes))?(?: now)?", "ctrl+s", "what is in front saved"),
    (r"copy|copy what (?:is|i) (?:have )?selected", "ctrl+c", "the selection copied"),
    (r"(?:go to |show me )?(?:the )?next page|turn (?:the|this) page", "pagedown", "the next page"),
    (r"new line|next line", "enter", "a new line"),
    (r"new paragraph|next paragraph", "enter|enter", "a new paragraph"),
    (r"(?:delete|erase|remove|scratch) (?:the )?(?:last|previous) word", "ctrl+backspace", "the last word taken out"),
    (r"(?:delete|erase|remove|scratch) (?:the )?(?:last|this|previous) line", "shift+home|backspace", "the line taken out"),
    (r"paste(?: (?:it|that|this))?(?: here| in)?", "ctrl+v", "what was copied put in"),
    (r"cut(?: the)? selection", "ctrl+x", "the selection cut"),
    (r"copy(?: the)? selection", "ctrl+c", "the selection copied"),
    (r"print(?: (?:this|it|that|the (?:page|document)))?", "ctrl+p", "the print window"),
    (r"(?:bookmark|add) (?:this|it)(?: (?:page|to (?:my |the )?(?:favou?rites|bookmarks)))?", "ctrl+d", "a bookmark"),
    (r"(?:open|show)(?: me)? (?:my |the )?(?:browser |browsing )?history", "ctrl+h", "the history"),
    (r"(?:open|show)(?: me)? (?:my |the )?(?:clipboard|clipboard history)", "win+v", "the clipboard"),
    (r"(?:lock|lock up) (?:the |my )?(?:computer|pc|machine)", "win+l", "the computer locked"),
    (r"(?:take|make) a screen ?shot|screen ?shot(?: this)?", "win+shift+s", "the screenshot tool"),
    (r"(?:pause|play|resume|stop|start)(?: (?:the|this|that))? (?:video|clip|film|movie)", "space", "the video"),
    (r"(?:next|play the next) (?:video|slide)", "shift+n", "the next one"),
    (r"(?:cancel|close|dismiss|leave) (?:the |this |that )?(?:menu|dialog|pop ?up|box|list)", "escape", "that closed"),
)
_KEYS = tuple((re.compile(pattern, re.IGNORECASE), keys, said) for pattern, keys, said in KEYS)
SOUND = (
    (re.compile(r"(?:turn (?:the |my )?(?:volume|sound) up|volume up|louder|make it louder|turn up the (?:volume|sound)|turn it up)(?: a (?:bit|little|lot))?", re.IGNORECASE), "up"),
    (re.compile(r"(?:turn (?:the |my )?(?:volume|sound) down|volume down|quieter|make it quieter|turn down the (?:volume|sound)|turn it down)(?: a (?:bit|little|lot))?", re.IGNORECASE), "down"),
    (re.compile(r"(?:un)?mute the (?:sound|volume|computer|speakers?|video)|(?:turn|switch) (?:off|on) the volume", re.IGNORECASE), "mute"),
)

_TLD = r"(?:com|org|net|edu|gov|int|mil|io|ai|app|dev|info|news|tv|me|co|uk|us|ca|au|nz|ie|de|fr|es|it|nl|be|ch|at|se|no|dk|fi|pl|pt|gr|cz|ua|in|jp|kr|cn|sg|za|br|mx|ar|eu)"
_SITE = re.compile(rf"(?:https?://)?(?:[a-z0-9-]+\.)+{_TLD}(?:/\S*)?", re.IGNORECASE)
#: Names of pages that people say without their ending.
SITES = {"youtube": "https://www.youtube.com/", "wikipedia": "https://en.wikipedia.org/", "google": "https://www.google.com/", "google maps": "https://www.google.com/maps", "google earth": "https://earth.google.com/web/",
         "gmail": "https://mail.google.com/", "my mail": "https://mail.google.com/", "google docs": "https://docs.google.com/", "google drive": "https://drive.google.com/", "google news": "https://news.google.com/", "bbc": "https://www.bbc.com/",
         "bbc news": "https://www.bbc.com/news", "cnn": "https://www.cnn.com/", "reuters": "https://www.reuters.com/", "the guardian": "https://www.theguardian.com/", "reddit": "https://www.reddit.com/", "github": "https://github.com/",
         "amazon": "https://www.amazon.com/", "ebay": "https://www.ebay.com/", "netflix": "https://www.netflix.com/", "openstreetmap": "https://www.openstreetmap.org/", "translate": "https://translate.google.com/", "google translate": "https://translate.google.com/"}
SEARCH = {"": "https://www.google.com/search?q={}", "youtube": "https://www.youtube.com/results?search_query={}", "wikipedia": "https://en.wikipedia.org/w/index.php?search={}", "amazon": "https://www.amazon.com/s?k={}",
          "google maps": "https://www.google.com/maps/search/{}", "maps": "https://www.google.com/maps/search/{}", "images": "https://www.google.com/search?udm=2&q={}", "google images": "https://www.google.com/search?udm=2&q={}", "github": "https://github.com/search?q={}"}
#: Programs whose own name is not what people call them.
APPS = {"word": "winword", "microsoft word": "winword", "excel": "excel", "powerpoint": "powerpnt", "outlook": "outlook", "calculator": "calc", "paint": "mspaint", "file explorer": "explorer", "explorer": "explorer", "my files": "explorer",
        "settings": "ms-settings:", "the settings": "ms-settings:", "windows settings": "ms-settings:", "wifi settings": "ms-settings:network-wifi", "bluetooth settings": "ms-settings:bluetooth", "sound settings": "ms-settings:sound",
        "display settings": "ms-settings:display", "task manager": "taskmgr", "control panel": "control", "command prompt": "cmd", "terminal": "wt", "powershell": "powershell", "edge": "msedge", "chrome": "chrome", "google chrome": "chrome",
        "the browser": "https://www.google.com/", "my browser": "https://www.google.com/", "browser": "https://www.google.com/", "a browser": "https://www.google.com/", "the calendar": "outlookcal:", "camera": "microsoft.windows.camera:",
        "the recycle bin": "shell:RecycleBinFolder", "recycle bin": "shell:RecycleBinFolder"}
_FOLDER = re.compile(r"(?:my |the )?(downloads?|documents?|desktop|pictures|photos|music|videos|home)(?: folder)?", re.IGNORECASE)
_CLICK = re.compile(r"(?P<how>double[- ]click|right[- ]click|click|press|push|hit|tap|choose|select|pick)(?: on)?(?: the| that)? (?P<name>.{2,60}?)(?P<kind> (?:button|link|tab|menu|icon|field|box|checkbox|option|item|entry|heading|headline|picture|image))?", re.IGNORECASE)
_NOT_A_NAME = re.compile(r"(?:this|that|it|here|there|now|all|everything|(?:number |no\.? ?)?\d+)\b|(?:the )?(?:word|line|sentence|paragraph)\b", re.IGNORECASE)
_NEW_TAB = re.compile(r"(?:open|show) (?:this|that|it|the link)(?: link| page| story| article)? in (?:a |another )?(?:new |background )?tab", re.IGNORECASE)
_OPEN_IT = re.compile(r"(?:open|follow|go into|launch|start) (?:this|that|it)(?: (?:link|page|one|story|article|result|file|folder|app|icon|video|picture|mail|email|message|window))?", re.IGNORECASE)
_FIND = re.compile(r"(?:find|search for|look for|where does it say|jump to) (?:the word |the words )?[\"“']?(.{2,80}?)[\"”']? (?:on|in) (?:this|the) (?:page|document|doc|text|article|file|site)", re.IGNORECASE)
_WEB = re.compile(r"(?:search|look)(?: (?:on|in))?(?: the| my)? (web|internet|net|google|youtube|wikipedia|amazon|google maps|maps|google images|images|github)(?: up)? for (.{2,160})|(?:search|look) online for (.{2,160})|google (?!maps\b|earth\b|docs\b|drive\b|chrome\b|news\b)(.{2,160})|"
                  r"search for (.{2,160}?) (?:on|in) (?:the )?(web|internet|google|youtube|wikipedia|amazon|google maps|google images|github)|search (youtube|wikipedia|amazon|google maps|google images|github) (?!for\b)(.{2,160})|(?:do a )?(?:web )?search for (.{2,160})", re.IGNORECASE)
_BY_WORDS = (
    (re.compile(r"(?:replace|change|swap|correct) (?:the words? )?[\"“']?(?!(?:this|that|it)\b)(.{1,80}?)[\"”']? (?:with|to|into) [\"“']?(.{1,200}?)[\"”']?", re.IGNORECASE), "replace"),
    (re.compile(r"(?:delete|remove|erase|take out) (?:the )?words? [\"“']?(.{1,80}?)[\"”']?", re.IGNORECASE), "delete"),
    (re.compile(r"(?:select|highlight) (?:the )?words? [\"“']?(.{1,80}?)[\"”']?", re.IGNORECASE), "select"),
    (re.compile(r"(?:make|turn) (?:the words? )?[\"“']?(?!(?:this|that|it)\b)(.{1,80}?)[\"”']? (bold|italic|italics|underlined)", re.IGNORECASE), "style"),
)
_DICTATE = re.compile(r"(?:start|begin|take)(?: a)? (?:dictation|dictating)|dictation(?: mode)?(?: on)?|take this down|write (?:down )?what i say|type what i say", re.IGNORECASE)
_DICTATE_OFF = re.compile(r"(?:stop|end|finish)(?: the)? (?:dictation|dictating|typing|writing)|dictation off|that's all|that is all", re.IGNORECASE)
_WINDOWS = re.compile(r"(?:what|which) (?:windows|apps|programs) (?:are|do i have) open|(?:show|list)(?: me)? (?:the |my |all )*(?:open )?(?:windows|apps)(?: that are open)?|what (?:is|do i have) (?:open|running)(?: right now)?", re.IGNORECASE)
_TIDY = re.compile(r"(?:please |can you |could you |would you |now |just |then |and |also |ok |okay )+", re.IGNORECASE)
_LAST = re.compile(r"(?: please| now| for me| aurelia)*[.!?\s]*$", re.IGNORECASE)


def tidy(text: str) -> str:
    text = _TIDY.sub("", text.strip(), count=1) if _TIDY.match(text.strip()) else text.strip()
    return _LAST.sub("", text)


def site(text: str) -> str:
    """The address meant by "bbc dot com", "bbc.com/news" or "YouTube", or nothing."""
    text = re.sub(r"^(?:the )?(?:website|site|page|web ?site) (?:of )?", "", text.strip(), flags=re.IGNORECASE)
    text = re.sub(r" (?:website|web ?site|homepage|home page)$", "", text, flags=re.IGNORECASE)
    plain = re.sub(r"\s*\bdot\b\s*", ".", re.sub(r"\s*\bslash\b\s*", "/", text, flags=re.IGNORECASE), flags=re.IGNORECASE)
    if _SITE.fullmatch(plain):
        return plain if plain.lower().startswith("http") else f"https://{plain}"
    return SITES.get(text.lower(), "")


def numbers(text: str) -> str:
    """"number twenty three" is number 23."""
    def one(found: re.Match) -> str:
        words = [_NUMBERS[w] for w in re.split(r"[ -]", found[2].lower())]
        return found[1] + str(sum(words) if len(words) == 2 and words[0] >= 20 and words[1] < 10 else words[0])
    names = "|".join(w for w in _NUMBERS if w not in ("to", "for"))
    text = re.sub(rf"((?:number|story|headline|article|option|step) )((?:{names})(?:[ -](?:{names}))?)\b", one, text, flags=re.IGNORECASE)
    text = re.sub(rf"^((?:lock on to|lock on|go to|snap to|click|pick|take|choose) )((?:{names})(?:[ -](?:{names}))?)$", one, text, flags=re.IGNORECASE)
    return re.sub(rf"^()((?:{names})(?:[ -](?:{names}))?)$", one, text, flags=re.IGNORECASE)


# -- dictation
_MARKS = (("new paragraph", "\n\n"), ("next paragraph", "\n\n"), ("new line", "\n"), ("next line", "\n"), ("full stop", "."), ("question mark", "?"), ("exclamation mark", "!"), ("exclamation point", "!"), ("semicolon", ";"),
          ("open quote", " “"), ("close quote", "”"), ("open bracket", " ("), ("close bracket", ")"), ("comma", ","), ("colon", ":"), ("period", "."), ("dash", " –"), ("hyphen", "-"))


def written(text: str, start: bool = True) -> str:
    """Spoken words as they are written: "dear sam comma new line" becomes "Dear sam," and a line's end."""
    for said, mark in _MARKS:
        # "a period of rest" and "the colon" are words; a mark stands where no article or "of" is around it
        text = re.sub(rf"(?<!\ba)(?<!\bthe)(?<!\ban)(?<!\bthis)(?<!\bthat)[,.]?\s*\b{said}\b[,.]?(?! of\b)", mark, text, flags=re.IGNORECASE)
    text = re.sub(r"[ \t]*\n[ \t]*", "\n", text)
    text = re.sub(r"([“(])\s+", r"\1", text)
    text = re.sub(r"([.!?]\s+|\n)([a-z])", lambda m: m[1] + m[2].upper(), text)
    text = re.sub(r"\bi\b(?=['’ ]|$)", "I", text)
    text = re.sub(r"([,;:.!?])\1+", r"\1", text)
    return text[:1].upper() + text[1:] if start else text


def _place(text: str) -> bool:
    """Whether this is a place, as it is said: Tokyo, the Eiffel Tower."""
    from .places import _named, find
    if any(p.people > 20_000 for p in _named(text)):
        return True
    words = " ".join(w if w.lower() in ("the", "of", "de", "la", "in", "and") else w[:1].upper() + w[1:] for w in text.split())
    found = find(words)
    return len(found) >= 1 and len(found[0].name) >= 0.4 * len(re.sub(r"(?i)^the ", "", text))


# -- one order
def understand(text: str) -> Optional[tuple[str, str]]:
    """The name of the order and what it takes, or None."""
    text = tidy(text)
    if not text or len(text) > 400:
        return None
    if _DICTATE.fullmatch(text):
        return "dictate", "on"
    if _DICTATE_OFF.fullmatch(text):
        return "dictate", "off"
    if _WINDOWS.fullmatch(text):
        return "windows", ""
    for pattern, keys, said in _KEYS:
        if pattern.fullmatch(text):
            return "keys", f"{keys} {said}"
    for pattern, way in SOUND:
        if pattern.fullmatch(text):
            return "sound", f"{way} {'much' if 'lot' in text.lower() else ''}".strip()
    if _NEW_TAB.fullmatch(text):
        return "click", "middle click this"
    if _OPEN_IT.fullmatch(text):
        return "open_it", text
    if found := re.fullmatch(r"(?:go to|open|visit|browse to|navigate to|take me to|show me|pull up|bring up)(?: up)? (.{2,200})", text, re.IGNORECASE):
        if address := site(found[1]):
            return "visit", address
        if folder := _FOLDER.fullmatch(found[1]):
            return "folder", folder[1].lower().rstrip("s").replace("photo", "picture")
        if app := APPS.get(found[1].lower()):
            return ("visit" if app.startswith("https:") else "start"), app if app.startswith("https:") else f"{app} {found[1]}"
    if (found := re.fullmatch(r"(?:take me|fly me|fly|go|navigate|bring me)(?: over)? to (.{2,60})", text, re.IGNORECASE)) and _place(found[1]):
        return "take_me", found[1]
    if found := _FIND.fullmatch(text):
        return "find_text", found[1]
    if found := _WEB.fullmatch(text):
        where = next((g.lower() for g in found.group(1, 6, 7) if g), "")
        what = next(g for g in (found[2], found[3], found[4], found[5], found[8], found[9]) if g)
        return "visit", SEARCH.get(where, SEARCH[""]).format(quote_plus(what))
    for pattern, how in _BY_WORDS:
        if found := pattern.fullmatch(text):
            return "by_words", "\t".join((how, *found.groups()))
    if (found := re.fullmatch(r"(?:close|quit|exit) (?:the )?(.{2,40}?)(?: (?:window|app|program))?", text, re.IGNORECASE)) and not re.match(r"(?:this|that|it|all|every|your|these|window|tab|app|menu|dialog|card|panel|map|board|story|visor|detail|eyes)", found[1], re.IGNORECASE):
        return "quit", found[1]
    if (found := _CLICK.fullmatch(text)) and not _NOT_A_NAME.match(found["name"]) and (found["how"].lower().endswith("click") or found["how"].lower() == "tap" or found["kind"]):
        kind = (found["kind"] or "").strip().lower()
        return "click_on", "\t".join((("double" if "double" in found["how"].lower() else "right" if "right" in found["how"].lower() else ""), found["name"].strip("\"“”'"), kind))
    return None


# -- several in one breath
_VERB = (r"(?:open|close|go|scroll|type|write|press|hit|click|double|right|search|google|find|replace|make|select|delete|copy|paste|cut|save|undo|zoom|pan|show|read|research|tell|switch|minimi[sz]e|maximi[sz]e|snap|move|put|lock|scan|play|pause|"
         r"set|start|stop|refresh|reload|visit|take|compare|summari[sz]e|plan|look|new|next|dig|bring|pull|turn|bold|underline|what|where|which|how)")
_THEN = re.compile(rf",?\s+(?:and )?(?:then|after that)\s+(?={_VERB}\b)|;\s*(?={_VERB}\b)", re.IGNORECASE)
_AND = re.compile(rf",\s*(?:and )?(?={_VERB}\b)|\s+and\s+(?={_VERB}\b)", re.IGNORECASE)
_FREE = re.compile(r"(?:type|write|note|jot|remember|remind|say|ask|tell|dictate|search|google|look up|have noca|let noca|add|replace|change)\b", re.IGNORECASE)     # what follows is the person's own words


def split(text: str, known: Callable[[str], bool]) -> list[str]:
    """The orders in one sentence, in turn. The sentence as it is when it is one, or when a part of it is not understood."""
    whole = tidy(text)
    parts: list[str] = []
    for piece in _THEN.split(whole):
        left = piece
        while not _FREE.match(tidy(left)) and (cut := _AND.search(left)):
            parts.append(left[:cut.start()])
            left = left[cut.end():]
        parts.append(left)
    parts = [tidy(p) for p in parts if tidy(p)]
    return parts if 2 <= len(parts) <= 8 and all(known(p) for p in parts) else [text]
