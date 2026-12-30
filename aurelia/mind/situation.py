"""What the person is doing, as far as a few cheap facts tell: working, reading, watching, playing, in a call or away.

Everything here is rules over what the desktop says anyway: the window in front, when a key was last used, whether a program
has the microphone. Nothing is read off the screen for it, and nothing is written down. It is held as one ``Situation``, which
whoever wants to know whether this is a good moment can read, and which becomes one line at the head of a model's prompt.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, replace
from typing import Optional
from urllib.parse import urlsplit

from .understanding import subject_of

WORKING, READING, WATCHING, PLAYING, CALL, AWAY, UNKNOWN = "working", "reading", "watching", "playing", "in a call", "away", ""
SETTLE_S = 5.0              # another state must hold this long: a glance at another window is no change of what one does
AWAY_S = 180.0              # nothing touched for this long. One who reads a long page scrolls now and then
FILM_S = 3 * 3600.0         # a film is watched with the hands in the lap; after this long nobody is there
WROTE_S = 25.0              # typed so shortly ago that a page in the browser is being written in, not read
COPIED_S = 600.0            # so long a copy is worth a word

_EDITORS = re.compile(r"^(?:code|code - \w+|vscodium|codium|cursor|devenv|rider|idea|clion|goland|webstorm|phpstorm|rubymine|android ?studio|sublime_?text|notepad\+\+|g?vim|nvim|neovide|emacs|zed|spyder|thonny|xcode|eclipse|netbeans|jetbrains.*|pycharm.*|idea\d*)(?:64)?$", re.IGNORECASE)
_TERMINALS = re.compile(r"^(?:console|windowsterminal|cmd|powershell|pwsh|conhost|mintty|alacritty|wezterm(?:-gui)?|x-?term|u?rxvt|gnome-terminal(?:-server)?|konsole|kitty|tilix|terminator|xfce4-terminal|hyper|tabby|ptyxis|ghostty)$", re.IGNORECASE)
_NOTEBOOKS = re.compile(r"\bjupyter|google colab|\bcolab\b|\bcodespaces\b", re.IGNORECASE)
_MAKING = re.compile(r"^(?:winword|excel|powerpnt|onenote|msaccess|visio|soffice(?:\.bin)?|libreoffice.*|wps|obsidian|notion|notepad|gedit|kate|mousepad|blender|photoshop|illustrator|indesign|gimp.*|inkscape|krita|affinity.*|acad|fusion360|freecad|solidworks|sldworks|figma|"
                     r"adobe premiere pro|premiere.*|afterfx|resolve|kdenlive|audacity|ableton.*|reaper|unity|unityhub|unrealeditor|godot.*|obs64|obs|scrivener|texstudio)$", re.IGNORECASE)
_READERS = re.compile(r"^(?:acrord(?:32|64)?|acrobat|sumatrapdf|foxit.*|okular|evince|papers|zathura|xpdf|calibre.*|ebook-viewer|kindle|thunderbird|outlook|olk|hxoutlook|geary)$", re.IGNORECASE)
_BROWSERS = re.compile(r"^(?:chrome|google-chrome|chromium(?:-browser)?|msedge|microsoft-edge|firefox(?:_firefox|-esr)?|brave(?:-browser)?|opera(?:_gx)?|vivaldi(?:-stable)?|arc|safari|librewolf|waterfox|zen)$", re.IGNORECASE)
_PLAYERS = re.compile(r"^(?:vlc|mpv|mpvnet|mpc-(?:hc|be)(?:64)?|potplayer.*|wmplayer|microsoft\.media\.player|video\.ui|kodi|totem|celluloid|smplayer|plex.*|netflix|disney.*|primevideo|iina)$", re.IGNORECASE)
_FILMS = re.compile(r" - youtube\b|\bnetflix\b|\btwitch\b|\bon vimeo\b|\bprime video\b|\bdisney\+|\biplayer\b|\bcrunchyroll\b|\bhbo max\b", re.IGNORECASE)
_FILM_PAGE = re.compile(r"(?:^|//)(?:[\w-]+\.)*(?:youtube\.com/(?:watch|live|shorts)|netflix\.com/watch|twitch\.tv/\w|vimeo\.com/\d|disneyplus\.com/.*(?:play|video)|primevideo\.com/.*(?:detail|watch))", re.IGNORECASE)
_MEETING = re.compile(r"^zoom meeting|^meet [-–—] \S|^meet: |\bin a meeting\b|^meeting (?:with|in|compact view)\b.*microsoft teams|\| meeting\b.*microsoft teams", re.IGNORECASE)

#: How a program is called by a person, where its own name says little.
_CALLED = {"windowsterminal": "the terminal", "console": "the console", "cmd": "the command prompt", "msedge": "Edge", "microsoft-edge": "Edge", "winword": "Word", "powerpnt": "PowerPoint", "excel": "Excel", "code": "VS Code", "devenv": "Visual Studio",
           "acrord32": "the PDF reader", "olk": "Outlook", "explorer": "the file manager", "google-chrome": "Chrome", "soffice": "the office program", "soffice.bin": "the office program"}


def is_tool(app: str, title: str = "") -> bool:
    """An editor, a terminal or a notebook: what stands there in red is the person's own trouble, and not a page about it."""
    return bool(_EDITORS.match(app) or _TERMINALS.match(app) or _BROWSERS.match(app) and _NOTEBOOKS.search(title))


def called(app: str) -> str:
    return _CALLED.get(app.lower(), app[:1].upper() + app[1:])


@dataclass(frozen=True)
class Facts:
    """What is known this moment. ``idle`` is endless where the desktop does not say."""
    app: str = ""
    title: str = ""
    address: str = ""
    private: bool = False
    full: bool = False              # a full-screen app is in front
    film: bool = False              # a video is seen to play
    idle: float = float("inf")
    typing: bool = False            # keys are being used just now
    call: tuple[str, ...] = ()      # who has the microphone


@dataclass(frozen=True)
class Situation:
    state: str = UNKNOWN
    since: float = 0.0
    app: str = ""
    title: str = ""
    address: str = ""               # host and path only: what follows them can hold a key or a name
    private: bool = False
    typing: bool = False
    typed_at: float = -1e9
    idle: float = float("inf")
    call: tuple[str, ...] = ()
    seen_at: float = -1e9

    @property
    def at_work_on(self) -> str:
        return subject_of(self.title, self.app)


def state_of(facts: Facts, wrote: bool) -> str:
    """What these facts say by themselves. ``wrote``: something was typed a moment ago."""
    if facts.call or _MEETING.search(facts.title):
        return CALL
    browser = bool(_BROWSERS.match(facts.app))
    film = facts.film or bool(_PLAYERS.match(facts.app)) or browser and bool(_FILMS.search(facts.title) or _FILM_PAGE.search(facts.address))
    if facts.idle != float("inf") and facts.idle > (FILM_S if film else AWAY_S):
        return AWAY
    if is_tool(facts.app, facts.title) or _MAKING.match(facts.app):
        return WORKING
    if film and not wrote:
        return WATCHING
    if browser or _READERS.match(facts.app):
        return WORKING if wrote else READING
    if facts.full and facts.app and not facts.private:
        return PLAYING              # it fills the screen, and is no player, browser, reader or tool of any kind known here
    return WORKING if wrote else UNKNOWN


class Machine:
    """Turns facts that come every few seconds into a state that does not flicker."""

    def __init__(self) -> None:
        self.now = Situation()
        self._next: tuple[str, float] = (UNKNOWN, 0.0)

    def forget(self) -> None:
        self.__init__()

    def feed(self, facts: Facts, at: Optional[float] = None) -> Situation:
        at = time.monotonic() if at is None else at
        was = self.now
        first = was.seen_at < 0
        typed_at = at if facts.typing else was.typed_at
        found = state_of(facts, at - typed_at < WROTE_S)
        if found != self._next[0] or first:
            self._next = (found, at)
        settled = first or AWAY in (found, was.state) or found == CALL or at - self._next[1] >= SETTLE_S
        state, since = (found, self._next[1]) if found != was.state and settled else (was.state, was.since)
        if first:
            since = at
        self.now = Situation(state, since, facts.app, facts.title, plain_address(facts.address), facts.private, facts.typing, typed_at, facts.idle, facts.call, at)
        return self.now


def plain_address(address: str) -> str:
    """Host and path, without a name, a password, a query or the part behind the hash."""
    if not address.startswith(("http://", "https://")):
        return ""
    try:
        parts = urlsplit(address)
        host = parts.hostname or ""
    except ValueError:
        return ""
    # A long run of letters and digits in a path is a key to a shared document as often as not.
    return host + re.sub(r"/(?=[^/]*\d)[\w-]{20,}", "/…", parts.path.rstrip("/"))[:120] if host else ""


# -- what was copied ---------------------------------------------------------------------------------------------
# Every part of these stays within its line and has a bound: they are tried at each line of whatever was copied.
_TRACE = re.compile(r"Traceback \(most recent call last\)|(?:^[ \t]*at [^\n(]{1,200}\([^\n]{0,300}\)[ \t]*$\n?){2,}|(?:^[ \t]*File \"[^\"]+\", line \d+.*$)|^goroutine \d+ \[|^thread '.*' panicked at", re.MULTILINE)
_CODE = re.compile(r"^[ \t]*(?:(?:async )?def \w+\(|class \w+[(:{ ]|import [\w.{]|from [\w.]+ import |#include\s*[<\"]|using [\w.]+;|(?:export )?(?:const|let|var) \w+ ?=|(?:public|private|static|async) [^\n]{0,300}[({][ \t]*$|function \w*\(|func \w+\(|fn \w+|SELECT .+ FROM |if ?\(.+\) ?\{|for ?\(.+\) ?\{|return .+;$|<\w+[^>\n]{0,200}>[^\n]{0,300}</\w+>)", re.MULTILINE)
_NUMBER = re.compile(r"[-+]?[$€£¥]?\s?\d[\d,.\s]*\s?(?:%|[$€£¥]|[a-zA-Z]{1,3})?")
_LOOKED_AT = 4000            # so much of the beginning and of the end tells what it is; a long log says what went wrong at its end
_LINK = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def kind_of_copy(text: str) -> str:
    """What sort of text it is, in a person's words. "" for what is empty, and for what looks like a secret: of that she
    does not even keep that it was there."""
    from .code import error_in
    from .places import streets_in
    from ..sense.privacy import redact
    text = text[:20_000].strip()
    if not text or redact(text) != text:
        return ""
    if _LINK.fullmatch(text):
        return "a link"
    if _MAIL.fullmatch(text):
        return "a mail address"
    if len(text) <= 24 and _NUMBER.fullmatch(text):
        return "a number"
    text = "\n".join(line.rstrip()[:1000] for line in text.splitlines() if line.strip())      # an empty column of a sheet is thousands of blank lines
    if len(text) > 2 * _LOOKED_AT:
        text = text[:_LOOKED_AT] + "\n" + text[-_LOOKED_AT:]
    if _TRACE.search(text):
        return "a stack trace"
    if len(_CODE.findall(text)) >= (1 if len(text) < 300 else 2):
        return "code"
    if error_in(text) is not None:
        return "an error message"
    if len(text) <= 200 and streets_in(text):
        return "an address"
    return "a text"


def looks_secret(text: str) -> bool:
    """One unbroken run of letters, digits and signs, as a password or a key is."""
    if re.fullmatch(r"\S{8,200}", text) is None or _LINK.fullmatch(text) or _MAIL.fullmatch(text):
        return False
    kinds = sum(bool(re.search(pattern, text)) for pattern in (r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]"))
    return kinds >= 3 or len(text) >= 20 and kinds >= 2 and re.fullmatch(r"[A-Za-z0-9+/=_-]+", text) is not None


#: What a password manager puts beside the text it copies, so that nobody notes it: Windows' own three, and KDE's.
_LEAVE_ALONE = re.compile(r"ExcludeClipboardContentFromMonitorProcessing|CanIncludeInClipboardHistory|CanUploadToCloudClipboard|Clipboard Viewer Ignore|passwordManagerHint|org\.nspasteboard\.(?:Concealed|Transient)", re.IGNORECASE)


def shape_of_copy(formats: list[str]) -> str:
    """What was copied as far as its formats say, without a look at what it holds. "" when it asks to be left alone."""
    if any(_LEAVE_ALONE.search(one) for one in formats):
        return ""
    if any(one.startswith("text/uri-list") for one in formats) or any("FileDrop" in one or "FileNameW" in one for one in formats):
        return "a file"
    if any(one.startswith("text/") for one in formats):
        return "a text"                     # before the picture: a table copied from a sheet comes with one of itself
    return "a picture" if any(one.startswith("image/") or "image" in one for one in formats) else "something"


# -- in words ------------------------------------------------------------------------------------------------------
def daypart(hour: int) -> str:
    return "night" if hour < 5 or hour >= 23 else "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"


def lasting(seconds: float) -> str:
    minutes = int(seconds // 60)
    return "just now" if minutes < 1 else "for a minute" if minutes == 1 else f"for {minutes} minutes" if minutes < 90 else f"for {round(minutes / 60)} hours"


def clip(text: str, most: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most - 1].rstrip() + "…"


def loads(vitals: dict[str, float]) -> str:
    """"processor flat out, memory nearly full"; nothing while all is well."""
    hard = [name for name, key in (("the processor", "cpu"), ("the graphics card", "gpu")) if vitals.get(key, 0) >= 95]
    out = [f"{' and '.join(hard)} flat out"] if hard else []
    out += ["memory nearly full"] if vitals.get("memory", 0) >= 90 else []
    if "battery" in vitals and not vitals.get("charging") and vitals["battery"] <= 20:
        out.append("the battery low")
    return ", ".join(out)


def header(now: Situation, at: float, *, copied: tuple[str, float] = ("", 0.0), vitals: Optional[dict[str, float]] = None, latency: Optional[float] = None, coming: str = "", hour: Optional[int] = None) -> str:
    """The one line at the head of a prompt. Only what there is to say; titles are clipped and marked as what they are."""
    out = []
    if now.private:
        out.append("They have a private window in front, which you do not look into")
    elif now.state == AWAY:
        out.append("They are away from the computer")
    elif now.seen_at >= 0 and (now.app or now.state):
        what = f"They are {now.state}" if now.state else "They are at the computer"
        thing = clip(now.at_work_on, 80)
        where = f" with “{thing}” in front" if thing and thing.lower() != now.app.lower() else ""
        app = f" ({called(now.app)})" if now.app and where else f" in {called(now.app)}" if now.app else ""
        page = f" at {clip(now.address, 80)}" if now.address else ""
        out.append(f"{what}{where}{app}{page}{', ' + lasting(at - now.since) if now.state else ''}")
        if hour is not None and daypart(hour) == "night" and now.state in (WORKING, READING):
            out[-1] += ", at night"
    if copied[0] and at - copied[1] <= COPIED_S:
        out.append(f"they copied {copied[0]} {'just now' if at - copied[1] < 60 else 'a few minutes ago'}")
    if vitals and (hard := loads(vitals)):
        out.append(hard)
    if latency is not None and latency >= 250:
        out.append("the network is slow")
    if coming:
        out.append(coming)
    return "; ".join(out)


def without_place(now: Situation) -> Situation:
    """The same with nothing of the window: for the quiet states, in which she does not look."""
    return replace(now, app="", title="", address="", private=False, typing=False)
