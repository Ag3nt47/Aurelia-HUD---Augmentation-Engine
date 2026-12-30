"""A mode is a name and a few steps, each a sentence as one would say it: "turn on the workshop lights", "do not disturb".

They stand in ``modes.json``, a plain file the person can write in: {"workshop": ["do not disturb", "open Spotify"]}. What a step
means is worked out here; who does it is the HUD. A mode can arrange things and open them. It cannot make her freer than she is,
nor open an ear or an eye of hers: such a step is refused by its line, and the rest still holds.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from . import home

MOST_STEPS, MOST_MODES = 12, 30
#: Hers from the start. They arrange her own display and nothing else.
BUILT_IN = {"workshop": ["do not disturb", "show the instruments", "theme netrunner"], "calm": ["do not disturb", "hide the instruments"]}
#: No name for a mode: these words mean something else when said with "mode".
TAKEN = {"observer", "advisor", "assistant", "operator", "whisper", "dictation", "offline", "full screen", "fullscreen", "airplane", "this", "that", "the", "a", "new", "which", "what", "no", "every", "my"}
#: And these are how somebody tells her to look away from the screen: nobody who relies on that may get less by it.
HERS = {"focus", "quiet", "movie", "film", "game", "homework", "ignore", "privacy"}

_QUIET = re.compile(r"(?:do not|don't) disturb(?: me)?|(?:be |keep |stay )?(?:quiet|silent)|captions only|no interruptions", re.IGNORECASE)
_VISOR = re.compile(r"(show|hide)(?: me)? (?:the |your )?instruments", re.IGNORECASE)
_THEME = re.compile(r"(?:(?:switch|change|set) (?:to )?)?(?:the |your )?(?:colou?r )?(?:theme|colou?rs) (?:to )?(\w+)|(?:the |your )?(\w+) (?:theme|colou?rs)", re.IGNORECASE)
_RUN = re.compile(r"(run|serve|start the server) (.{2,400}?)(?: in (?:the folder )?((?:~|/|[A-Za-z]:\\)[^\n]{0,200}))?", re.IGNORECASE)
_SHELF = re.compile(r"open (?:my |the )?(.{2,40}?) work ?space", re.IGNORECASE)
_OPEN = re.compile(r"(open|start|launch)(?: up)? (?:the )?(.{2,300})", re.IGNORECASE)
#: What a mode must not reach, whatever else the words may fit.
_FREER = re.compile(r"\b(?:listen(?:ing)?|microphone|camera|gestures?|autonomy|operator mode|assistant mode|approv\w*|permission\w*|without asking|always allow|screen memory|remember|record(?:ing)?|privacy|private|password|key|token|look ?ups?|updates?|research)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Step:
    kind: str               # quiet, visor, theme, home, run, serve, workspace, open
    said: str
    what: str = ""
    folder: str = ""


class Refused(ValueError):
    """Why this line can be no step of a mode."""


def read_step(line: str, themes: Iterable[str] = ()) -> Step:
    """What a line asks for. Raises Refused."""
    said = " ".join(str(line).split()).strip(" .!")
    if not said or len(said) > 400:
        raise Refused("a step is one short sentence")
    if _QUIET.fullmatch(said):
        return Step("quiet", said)
    if found := _VISOR.fullmatch(said):
        return Step("visor", said, "on" if found[1].lower() == "show" else "")
    if found := _RUN.fullmatch(said):           # shown word for word and asked about, each time it can do harm
        return Step("run" if found[1].lower() == "run" else "serve", said, found[2], (found[3] or "").strip())
    if (found := _THEME.fullmatch(said)) and (name := (found[1] or found[2]).lower()) in set(themes):
        return Step("theme", said, name)
    if found := _SHELF.fullmatch(said):
        return Step("workspace", said, found[1].lower())
    if (found := _OPEN.fullmatch(said)) and not re.match(r"(?:it|this|that|everything)\b", found[2], re.IGNORECASE) and not ((wish := home.read(said)) and wish.plain):
        if found[1].lower() != "start" or not _FREER.search(said):
            return Step("open", said, found[2])     # a program's name may be any word
    if _FREER.search(said):
        raise Refused("a mode cannot change what I may do, see or hear")
    if (wish := home.read(said)) is not None and wish.do not in ("ask", "which", "house") :
        return Step("home", said)
    raise Refused("I do not know how to do that")


def split_steps(text: str, themes: Iterable[str] = ()) -> list[str]:
    """The steps in one sentence: parted at ";", "then", and at a comma or "and" where a step stands on either side of it."""
    themes, out = tuple(themes), []

    def is_step(part: str) -> bool:
        try:
            return bool(read_step(part, themes))
        except Refused as error:
            return "cannot change" in str(error)            # it is one, and will be refused by its line
    for piece in re.split(r"\s*(?:;|\n|,?\s*\b(?:and )?then\b)\s*", text):
        bits, held = re.split(r"(\s*,\s*(?:and\s+)?|\s+and\s+)", piece), ""
        for number in range(0, len(bits), 2):
            held += bits[number]
            after = bits[number + 2] if number + 2 < len(bits) else None
            if after is None or is_step(held) and any(is_step("".join(bits[number + 2:end])) for end in range(number + 3, len(bits) + 1, 2)):
                out.append(held.strip())
                held = ""
            else:
                held += bits[number + 1]
    return [step for step in out if step]


def named(name: str) -> str:
    """The name as it is kept, or Refused."""
    name = " ".join(name.lower().split()).removeprefix("the ").removesuffix(" mode")
    if not re.fullmatch(r"[^\W_][\w' -]{1,29}", name) or name in TAKEN:
        raise Refused("that is no name for a mode")
    if name in HERS:
        raise Refused(f"“{name} mode” means something else to me already")
    return name


class Modes:
    """What is in the file, read again when it has changed. A mode of the person's takes the place of a built-in one of that name."""

    def __init__(self, path: Path, themes: Iterable[str] = ()) -> None:
        self.path, self.themes = path, tuple(themes)
        self.wrong = ""                         # what is the matter with the file, if anything
        self._own: dict[str, list[str]] = {}
        self._read_at: Optional[tuple] = None

    def _look(self) -> None:
        try:
            there = self.path.stat()
            stamp = (there.st_mtime_ns, there.st_size)
        except OSError:
            self._own, self._read_at, self.wrong = {}, None, ""
            return
        if stamp == self._read_at:
            return
        self._read_at, self.wrong = stamp, ""
        try:
            if there.st_size > 200_000:
                raise ValueError
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            own = {}
            for name, steps in list(raw.items())[:MOST_MODES]:
                try:
                    own[named(str(name))] = [str(step) for step in steps if isinstance(step, str)][:MOST_STEPS]
                except (Refused, TypeError):
                    self.wrong = f"“{str(name)[:40]}” in modes.json is no mode I can read."
            self._own = own
        except (OSError, ValueError, AttributeError):
            self.wrong = "I cannot read modes.json: a comma or a bracket in it is wrong. I go by what I had."

    def names(self) -> list[str]:
        self._look()
        return sorted({*BUILT_IN, *self._own})

    def own(self, name: str) -> bool:
        self._look()
        return name in self._own

    def lines(self, name: str) -> list[str]:
        self._look()
        return list(self._own.get(name) or BUILT_IN.get(name) or ())

    def steps(self, name: str) -> list[tuple[str, Optional[Step], str]]:
        """Each line, what it means, and why not where it is refused."""
        out = []
        for line in self.lines(name):
            try:
                out.append((line, read_step(line, self.themes), ""))
            except Refused as error:
                out.append((line, None, str(error)))
        return out

    def save(self, name: str, lines: list[str]) -> None:
        """Raises Refused for a name or a line that will not do, OSError when the file cannot be written."""
        name = named(name)
        self._look()
        if self.wrong:
            raise Refused(self.wrong)           # writing now would throw away what the person wrote there
        if not lines or len(lines) > MOST_STEPS:
            raise Refused(f"a mode has 1 to {MOST_STEPS} steps")
        if name not in self._own and len(self._own) >= MOST_MODES:
            raise Refused(f"there are {MOST_MODES} modes already")
        for line in lines:
            try:
                read_step(line, self.themes)
            except Refused as error:
                raise Refused(f"“{line[:60]}”: {error}") from None
        self._write({**self._own, name: lines})

    def delete(self, name: str) -> bool:
        self._look()
        if self.wrong or name not in self._own:
            return False
        self._write({kept: lines for kept, lines in self._own.items() if kept != name})
        return True

    def _write(self, own: dict[str, list[str]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        part = self.path.with_suffix(".part")
        part.write_text(json.dumps(own, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(part, self.path)
        self._read_at = None


def serving(command: str, windows: bool) -> str:
    """The command that starts a server and leaves it running, in the shell of this computer. The person is shown this, not the short form."""
    if windows:
        quoted = command.replace("'", "''")
        return f"Start-Process -WindowStyle Minimized cmd.exe -ArgumentList '/c {quoted}'"
    quoted = command.replace("'", "'\\''")
    return f"nohup sh -c '{quoted}' >/dev/null 2>&1 &"


def outcome(name: str, went_wrong: list[tuple[str, str]]) -> str:
    """The one sentence at the end: what holds, and what does not."""
    title = f"{name.capitalize()} mode"
    if not went_wrong:
        return f"{title} is on."
    first, why = went_wrong[0]
    more = f", and {len(went_wrong) - 1} more" if len(went_wrong) > 1 else ""
    return f"{title} is on, except “{first[:60]}”: {why.rstrip('.')}{more}."
