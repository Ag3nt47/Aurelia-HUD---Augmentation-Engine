"""What was on the screen and can be found again: the text of windows, with app, title, address and time, in one SQLite file.

Nothing gets in here by itself: the feature that is switched on hands over what the senses have read (``add``). Secrets are
struck out on the way in, and an address keeps only what is needed to find the page. A window that says much the same as when
it was kept last is not kept twice: it only gets another visit. Bounded by days and megabytes. What is forgotten is
overwritten in the file and not merely marked as gone.

Found again by words (FTS5, or a plain search where this SQLite has none), by what kind of thing it was ("the terminal
error"), by when, and by likeness of spelling: each telling word of a window is a small vector of hashed
pieces of it. No model is needed.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import sqlite3
import threading
import unicodedata
import zlib
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit

import numpy as np

from ..sense.privacy import redact
from . import articles, sidebyside
from .code import ERROR
from .understanding import subject_of
from .workspace import path_in

log = logging.getLogger("aurelia.mind")

DAYS, MEGABYTES = 30, 60
MOST_TEXT = 12_000                      # characters of one window
LEAST_TEXT = 40                         # less than that says nothing worth finding
SAME_VISIT_S = 1800.0                   # back at the same window within this time: it is the same visit
NEAR_S = 600.0                          # looked at within this time of each other: they may belong together
WIDE, TOLD = 96, 24                     # numbers in a word's vector, and how many words of a window have one
ALIKE = 0.68                            # so near in spelling that it is taken for the same word

#: What kind of thing a window is, and the words by which one asks for it.
KINDS = {
    "terminal": ("terminal console shell command line prompt", re.compile(r"\bterminal|konsole|xterm|\bcmd\b|powershell|windowsterminal|^wt$|alacritty|kitty|\bbash\b|conhost|\btmux\b|command prompt", re.IGNORECASE)),
    "mail": ("mail email inbox letter", re.compile(r"\bmail\b|gmail|outlook|thunderbird|\binbox\b", re.IGNORECASE)),
    "pdf": ("pdf document paper", re.compile(r"\.pdf\b|acrobat|evince|okular|foxit|sumatra", re.IGNORECASE)),
    "spreadsheet": ("spreadsheet sheet table excel", re.compile(r"\bexcel\b|\bcalc\b|google sheets|\.xlsx?\b|\.ods\b|\.csv\b", re.IGNORECASE)),
    "document": ("document doc text", re.compile(r"\bword\b|winword|\bwriter\b|google docs|\.docx?\b|\.odt\b|\.md\b|\.txt\b", re.IGNORECASE)),
    "slides": ("slides presentation deck", re.compile(r"powerpoint|powerpnt|impress|google slides|\.pptx?\b", re.IGNORECASE)),
    "code": ("code source program editor", re.compile(r"visual studio|\bcode\b|pycharm|intellij|sublime|\bvim\b|\.(?:py|js|ts|c|cpp|h|rs|go|java|cs|rb|sh)\b", re.IGNORECASE)),
    "chat": ("chat message conversation", re.compile(r"\bslack\b|discord|whatsapp|telegram|\bteams\b|\bsignal\b|messenger", re.IGNORECASE)),
    "video": ("video film clip", re.compile(r"youtube|vimeo|\bvlc\b|\bmpv\b|twitch|netflix", re.IGNORECASE)),
}
_FAILED = re.compile(r"^Traceback|\bexception\b|\bfatal\b|\bcommand not found\b|\bpermission denied\b|\bexit (?:code|status) [1-9]|\bbuild failed\b|\bFAILED\b", re.MULTILINE)
#: Words of a question that say nothing about what is looked for.
_EMPTY = frozenset("""a an the that this these those it its i me my we us our you your he she they of in on at to for from with by about and or but is are was were be been had has have having did do does what which who where when how why
can could would please show find pull bring dig get give open up back again looking looked look reading read saw see seen seeing watching watched writing wrote written working worked doing did opened visited visiting something anything thing things
stuff some any all one ones there here then before earlier ago while said says say called named regarding related front just last recall remember screen window tell know i'd i've""".split())
#: What a window can always be called: such a word helps where it fits, and does no harm where it does not.
_LOOSE = frozenset("page article story site website web file document doc text post tab table sheet list note notes program app".split())
#: And these must fit: who asks for an error in the terminal is not helped with a terminal without one.
_FIRM = frozenset("terminal console mail email pdf error exception crash traceback spreadsheet video".split())
_WORD = re.compile(r"[^\W_]+(?:['’.\-][^\W_]+)*")
_FILE = re.compile(r"(?<![\w/\\@.])[\w][\w()+-]{0,60}(?:\.[\w()+-]{1,30})?\.(?:pdf|docx?|xlsx?|pptx?|odt|ods|odp|csv|tsv|txt|md|py|ipynb|js|ts|tsx|jsx|html|css|json|ya?ml|toml|rs|go|java|cpp|cs|rb|sh|ps1|sql|zip|png|jpe?g|svg|mp4|log|blend|psd|stl|dwg)\b", re.IGNORECASE)
_TITLE_FILE = re.compile(r"^[*●•]?\s*([^\\/:*?\"<>|–—]{1,100}?\.(?:pdf|docx?|xlsx?|pptx?|odt|ods|odp|csv|txt|md))\b", re.IGNORECASE)
_SITE = re.compile(r"https?://(?:www\.)?([a-z0-9-]+(?:\.[a-z0-9-]+)+)", re.IGNORECASE)
_EDITED = re.compile(r"^[*●•]?\s*[\w.() -]+\.\w{1,6}\s+[-–—]\s+([\w. -]{2,40}?)(?:\s+\[[^\]]*\])?\s+[-–—]\s+(?:Visual Studio Code|VSCodium|Code|Cursor|Sublime Text.*)$")
_HOLDERS = frozenset("documents document desktop downloads download home users user tmp temp src source pictures music videos onedrive dropbox work projects project files my".split())
_NOISE = frozenset("file edit view help window tools format insert home settings search menu close open save undo redo sign log new next back previous share print copy paste ok cancel error warning info note notes page pages traceback".split())


def bare(text: str) -> str:
    """In small letters and without accents: how two spellings of one name are compared."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold().strip()


def stem(word: str) -> str:
    """The beginning a word shares with its other forms: "invoices" and "invoiced" are both "invoic"."""
    word = re.sub(r"['’]s$", "", bare(word))
    return re.sub(r"(?:ies|ing|ed|es|s|e|y)$", "", word) if len(word) > 4 else word.rstrip("s") if len(word) > 3 else word


def words_in(text: str) -> list[str]:
    return [found.group() for found in _WORD.finditer(text)]


def asked_for(question: str) -> list[str]:
    """The words of a question that say what is looked for."""
    return list(dict.fromkeys(bare(w) for w in words_in(question) if bare(w) not in _EMPTY and (len(w) > 1 or w.isdigit())))


def vectors(words: Iterable[str]) -> np.ndarray:
    """Each word as a row of numbers: its pieces of two and three letters, thrown into a fixed number of places. Words written
    nearly alike share most of their pieces, so a slip of the keyboard or another form of the word is still near."""
    words = list(words)
    out = np.zeros((len(words), WIDE), np.float32)
    for row, word in zip(out, words):
        padded = f"^{bare(word)}$"
        for size in (2, 3):
            for n in range(len(padded) - size + 1):
                place = zlib.crc32(padded[n:n + size].encode("utf-8"))
                row[place % WIDE] += 1.0 if place & 0x80000000 else -1.0
    return out / np.maximum(1e-6, np.linalg.norm(out, axis=1, keepdims=True))


def _shingles(text: str) -> set[int]:
    words = [bare(w) for w in words_in(text)]
    return {hash(tuple(words[n:n + 3])) for n in range(max(1, len(words) - 2))} if words else set()


def likeness(old: str, new: str) -> str:
    """How two readings of one window stand to each other: "same", "grown" (the new one has the old and more), or "other"."""
    a, b = _shingles(old), _shingles(new)
    if not a or not b:
        return "same" if a == b else "other"
    both = len(a & b)
    if both / len(b) >= 0.9:
        return "same"
    if both / len(a) >= 0.9:
        return "grown"
    return "same" if both / len(a | b) >= 0.8 else "other"


def address_of(address: str) -> str:
    """An address without what is nobody's business: who is signed in, keys, and where on the page one was."""
    try:
        parts = urlsplit(address.strip())
        host = parts.hostname or ""
        port = f":{parts.port}" if parts.port else ""
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or not host:
        return ""
    kept = [(k, v[:60]) for k, v in parse_qsl(parts.query) if k in ("v", "q", "query", "search", "page", "p", "list") and "[redacted]" not in redact(v)]
    path, digits = parts.path, lambda piece: sum(c.isdigit() for c in piece)
    if any(len(piece) >= 20 and digits(piece) >= 4 and re.fullmatch(r"[\w=-]+", piece) and len(re.findall(r"[-_]", piece)) < 4 for piece in path.split("/")):
        path, kept = "/", []                # a long key in the path, as in a private link. Half an address leads nowhere: the site alone does
    return redact(f"{parts.scheme}://{host}{port}{path}" + (f"?{urlencode(kept)}" if kept else ""))[:500]


def on_site(address: str, site: str) -> bool:
    """Whether an address is of this site, or of a part of it."""
    found = re.match(r"https?://(?:www\.)?([^/:]+)", address)
    return found is not None and (found[1].lower() == site.lower() or found[1].lower().endswith(f".{site.lower()}"))


def _like(text: str) -> str:
    return "%" + re.sub(r"([%_^])", r"^\1", text) + "%"


def kinds_of(app: str, title: str, address: str, text: str) -> list[str]:
    name = f"{app} | {title}"
    out = [kind for kind, (_, pattern) in KINDS.items() if pattern.search(app) or pattern.search(name) or kind in ("video", "mail") and pattern.search(address)]
    if "terminal" in out:
        out = [kind for kind in out if kind in ("terminal", "code")]
    if ERROR.search(text) or _FAILED.search(text):
        out.append("error")
    if address:
        out.append("web")
    if "spreadsheet" not in out and len([row for row in sidebyside.rows_of(text) if row.numbers]) >= 3:
        out.append("table")
    return out


_ASKED = {**{kind: words for kind, (words, _) in KINDS.items()}, "error": "error failure exception crash problem bug", "web": "web page site website article", "table": "table list figures"}


def names_of(app: str, title: str, address: str, file: str, text: str, kinds: Iterable[str] = ()) -> dict[tuple[str, str], str]:
    """What a window names: places, files, sites, projects and other names, as (kind, bare name) and how it was written.
    Who a name belongs to is not guessed: a name is a person only when the one she works for said so."""
    out: dict[tuple[str, str], str] = {}

    def put(kind: str, name: str) -> None:
        name = " ".join(name.split()).strip(" .,;:")
        if 2 < len(name) <= 80 and "redacted" not in name:
            out.setdefault((kind, bare(name)), name)

    if site := re.match(r"https?://(?:www\.)?([^/:]+)", address):
        put("site", site[1])
    for found in _SITE.finditer(text[:MOST_TEXT]):
        put("site", found[1])
    if file:
        put("file", re.split(r"[\\/]", file)[-1])
    if found := _TITLE_FILE.match(title):
        put("file", found[1])
    for found in list(_FILE.finditer(f"{title}\n{text}"))[:40]:
        put("file", found.group())
    folder = re.split(r"[\\/]", file)[-2] if len(re.split(r"[\\/]", file)) > 2 else ""
    if found := _EDITED.match(title):
        folder = found[1]
    if folder and bare(folder) not in _HOLDERS and not folder.endswith(":") and not re.match(r"(?:/|~|[A-Za-z]:)[^/\\]*$", folder) and re.split(r"[\\/]", file)[:2] != ["", "tmp"]:
        put("project", folder)
    if not {"terminal", "code"} & set(kinds):               # the capital letters of a program's output name nobody
        from . import places
        there = places.find(f"{title}. {text}"[:6000], most=8)
        for place in there:
            put("place", place.name)
        taken = {key for _, key in out} | {bare(place.said) for place in there if getattr(place, "said", "")}
        for name, count in sorted(articles.names_in(f"{text}").items(), key=lambda item: -item[1])[:24]:
            if bare(name) not in taken and bare(name) not in _NOISE and not _FILE.fullmatch(name):
                put("name", name)
    return dict(list(out.items())[:40])


@dataclass(frozen=True)
class Page:
    """One window as it was kept, and the time it was looked at that is meant."""

    id: int
    app: str
    title: str
    address: str
    file: str
    text: str
    kinds: tuple[str, ...]
    at: float
    until: float
    line: str = ""                      # the piece of it that was asked about
    score: float = 0.0

    @property
    def subject(self) -> str:
        return subject_of(self.title, self.app) or self.app or "a window"

    @property
    def seconds(self) -> float:
        return max(0.0, self.until - self.at)


@dataclass
class Belongs:
    name: str
    kind: str                                               # project, person, place, file, site, name, or nothing
    told: list[tuple[str, str]] = field(default_factory=list)               # what the person said belongs to it, and what kind that is
    ties: dict[str, list[tuple[str, int]]] = field(default_factory=dict)    # by kind: a name, and on how many windows with it
    pages: list[Page] = field(default_factory=list)
    on: dict[str, list[int]] = field(default_factory=dict)      # a name, and the pages it stands on

    def __bool__(self) -> bool:
        return bool(self.told or self.ties or self.pages)


#: What the person can say something is, and the kind it is kept under.
SORTS = {"project": "project", "person": "person", "colleague": "person", "friend": "person", "client": "person", "customer": "person", "boss": "person", "teacher": "person", "manager": "person", "place": "place", "file": "file", "site": "site", "website": "site"}


class Rules:
    """How long, how much, and what is never kept. In a small file of its own, so that it outlives what is forgotten."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.days, self.megabytes, self.paused, self.never = DAYS, MEGABYTES, False, []
        try:
            told = json.loads(path.read_text(encoding="utf-8"))
            self.days, self.megabytes = min(365, max(1, int(told.get("days", DAYS)))), min(2000, max(1, int(told.get("megabytes", MEGABYTES))))
            self.paused, self.never = bool(told.get("paused")), [str(w)[:200] for w in told.get("never", [])][:200]
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"days": self.days, "megabytes": self.megabytes, "paused": self.paused, "never": self.never}), encoding="utf-8")

    def spares(self, app: str, title: str, address: str) -> bool:
        """Whether this window is one that is never to be kept."""
        return any(word in (bare(app), bare(subject_of(title, app))) or on_site(address, word) for word in self.never)


class Recollection:
    """The file and what can be asked of it. May be used from any thread; each call is whole."""

    FILE = "seen.sqlite3"

    def __init__(self, folder: Path, *, days: int = DAYS, megabytes: float = MEGABYTES, fts: bool = True) -> None:
        self.path = Path(folder) / self.FILE
        self.days, self.megabytes, self._fts_wanted = days, megabytes, fts
        self.fts = False
        self.anew = False                       # the file could not be read and was begun again
        self._lock = threading.RLock()
        self._base: Optional[sqlite3.Connection] = None
        self._since_tidy = 0

    # -- the file --------------------------------------------------------------------------------------------
    def open(self) -> "Recollection":
        with self._lock:
            if self._base is None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    self._open()
                except sqlite3.OperationalError:        # locked or no room: nothing wrong with what is in it
                    self.close()
                    raise
                except sqlite3.DatabaseError:
                    log.warning("What was kept from the screen could not be read, and is begun anew.")
                    self.close()
                    self._unlink()
                    self.anew = True
                    self._open()
        return self

    def _open(self) -> None:
        if not self.path.exists():
            os.close(os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600))         # nobody else on this computer reads it
        self._base = base = sqlite3.connect(self.path, timeout=5, check_same_thread=False, isolation_level=None)
        base.execute("pragma auto_vacuum=incremental")
        base.execute("pragma journal_mode=wal")
        base.execute("pragma synchronous=normal")
        base.execute("pragma secure_delete=on")
        base.execute("pragma journal_size_limit=1000000")
        base.execute("pragma foreign_keys=on")
        base.executescript("""
            create table if not exists pages(id integer primary key, app text, subject text, title text, address text, file text, text text, tags text, kinds text, vector blob);
            create index if not exists page_of on pages(app, subject);
            create table if not exists visits(page integer not null references pages(id) on delete cascade, at real not null, until real not null);
            create index if not exists visit_at on visits(at);
            create index if not exists visit_page on visits(page);
            create table if not exists names(page integer not null references pages(id) on delete cascade, kind text, key text, said text);
            create index if not exists name_key on names(key);
            create index if not exists name_page on names(page);
            create table if not exists told(key text, said text, kind text, to_key text, to_said text, at real, primary key(key, to_key));
        """)
        self.fts = False
        if self._fts_wanted:
            try:
                base.executescript("""
                    create virtual table if not exists words using fts5(title, text, tags, content='pages', content_rowid='id', tokenize='unicode61 remove_diacritics 2');
                    create trigger if not exists page_in after insert on pages begin insert into words(rowid, title, text, tags) values (new.id, new.title, new.text, new.tags); end;
                    create trigger if not exists page_out after delete on pages begin insert into words(words, rowid, title, text, tags) values ('delete', old.id, old.title, old.text, old.tags); end;
                """)
                self.fts = True
            except sqlite3.OperationalError:        # a SQLite made without it: the plain search does
                log.info("This SQLite has no full-text search. The plain one is used.")

    def _unlink(self) -> None:
        for end in ("", "-wal", "-shm", "-journal"):
            Path(f"{self.path}{end}").unlink(missing_ok=True)

    def close(self) -> None:
        with self._lock:
            if self._base is not None:
                self._base.close()
                self._base = None

    def erase(self) -> None:
        """All of it, and the file. What is still on its way in finds nothing to go into."""
        with self._lock:
            self.close()
            try:                                # overwritten first: a file that is only deleted can be read off the disk
                with open(self.path, "r+b") as file:
                    for _ in range(0, os.path.getsize(self.path), 1 << 20):
                        file.write(bytes(1 << 20))
                    file.flush()
            except OSError:
                pass
            self._unlink()

    @property
    def is_open(self) -> bool:
        return self._base is not None

    def _ask(self, question: str, given: Iterable[Any] = ()) -> list[tuple]:
        with self._lock:
            return [] if self._base is None else self._base.execute(question, tuple(given)).fetchall()

    # -- in --------------------------------------------------------------------------------------------------
    def add(self, app: str, title: str, text: str, at: float, until: float, *, address: str = "") -> Optional[int]:
        """Keeps what a window said from ``at`` to ``until``. Its number when it was kept anew, None when it says too little or
        much the same as before: then that one is only seen once more."""
        text = redact(re.sub(r"[ \t]{3,}", "  ", re.sub(r"\n{3,}", "\n\n", text.replace("\x00", "").replace("\r", "\n"))).strip())[:MOST_TEXT]
        title, app, address = redact(" ".join(title.split()))[:300], app[:80], address_of(address)
        if len(text) < LEAST_TEXT or not self.is_open:
            return None
        subject = bare(subject_of(title, app))
        with self._lock:
            if self._base is None:
                return None
            page = None
            for number, old in self._ask("select id, text from pages where app=? and subject=? order by id desc limit 4", (app, subject)):
                how = likeness(old, text)
                if how == "other":
                    continue
                visits = self._ask("select rowid, until from visits where page=? order by until desc", (number,))
                here = visits and at - visits[0][1] <= SAME_VISIT_S
                if how == "grown" and not (here and len(visits) == 1):
                    break                       # it says more on another day: what it said then stays as it was
                if here:
                    self._base.execute("update visits set until=max(until, ?) where rowid=?", (until, visits[0][0]))
                else:
                    self._base.execute("insert into visits values (?, ?, ?)", (number, at, until))
                if how == "same":
                    return None
                page = number
                break
            file = redact(path_in(title))
        kinds = kinds_of(app, title, address, text)             # not under the lock: a question need not wait for it
        names = names_of(app, title, address, file, text, kinds)
        tags = " ".join(_ASKED[kind] for kind in kinds)
        counted = Counter(bare(w) for w in words_in(text))
        telling = [bare(w) for w in [*words_in(title), *(w for name in names.values() for w in words_in(name)), *(w for w, _ in counted.most_common(80))]]
        telling = [w for w in dict.fromkeys(telling) if 3 < len(w) < 30 and not w.isdigit() and w not in _EMPTY][:TOLD]
        row = (app, subject, title, address, file, text, tags, " ".join(kinds), np.round(vectors(telling) * 127).astype(np.int8).tobytes())
        with self._lock:
            if self._base is None:              # switched off meanwhile
                return None
            self._base.execute("begin")
            try:
                if page is not None:
                    visits = self._ask("select at, until from visits where page=?", (page,))
                    self._base.execute("delete from pages where id=?", (page,))
                else:
                    visits = [(at, until)]
                if not visits:                  # forgotten meanwhile, and so is what it grew to
                    self._base.execute("rollback")
                    return None
                number = self._base.execute("insert into pages(app, subject, title, address, file, text, tags, kinds, vector) values (?,?,?,?,?,?,?,?,?)", row).lastrowid
                self._base.executemany("insert into visits values (?, ?, ?)", [(number, *visit) for visit in visits])
                self._base.executemany("insert into names values (?, ?, ?, ?)", [(number, kind, key, said) for (kind, key), said in names.items()])
                self._base.execute("commit")
            except sqlite3.Error:
                self._base.execute("rollback")
                raise
            self._since_tidy += 1
            if self._since_tidy >= 50:
                self.tidy(until)
        return number

    def tell(self, thing: str, to: str = "", kind: str = "", at: float = 0.0) -> None:
        """What the person said themselves: that one thing belongs to another, or what it is."""
        with self._lock:
            if self._base is not None:
                self._base.execute("insert or replace into told values (?, ?, ?, ?, ?, ?)", (bare(thing), thing[:80], kind, bare(to), to[:80], at))

    # -- out -------------------------------------------------------------------------------------------------
    def bytes(self) -> int:
        (pages,), (free,), (size,) = (self._ask(f"pragma {what}")[0] if self.is_open else (0,) for what in ("page_count", "freelist_count", "page_size"))
        return (pages - free) * size

    def tidy(self, now: float) -> None:
        """What is too old goes, and then the oldest until it is small enough."""
        with self._lock:
            if self._base is None:
                return
            self._since_tidy = 0
            before = self._base.total_changes
            self._base.execute("delete from visits where until < ?", (now - self.days * 86400,))
            self._orphans()
            most = self.megabytes * 1_000_000
            while self.bytes() > most and (count := self._ask("select count(*) from pages")[0][0]):
                self._base.execute("delete from pages where id in (select page from visits group by page order by max(until) limit ?)", (max(1, count // 8),))
                if self.fts:
                    self._base.execute("insert into words(words) values ('optimize')")
                if self._ask("select count(*) from pages")[0][0] == count:
                    break
            if self._base.total_changes != before:
                self._base.execute("pragma incremental_vacuum").fetchall()

    def _orphans(self) -> int:
        return self._base.execute("delete from pages where id not in (select page from visits)").rowcount

    def forget(self, since: float = 0.0, until: float = math.inf, *, app: str = "", subject: str = "", site: str = "") -> int:
        """Whatever was looked at in this time goes, also what was already open before it: too much is better than too little.
        With an app, a window's subject or a site, only that. How many windows were forgotten."""
        with self._lock:
            if self._base is None:
                return 0
            before = self._ask("select count(*) from pages")[0][0]
            if app or subject or site:
                for number, its, name, address in self._ask("select id, app, subject, address from pages"):
                    if app and bare(its) == bare(app) or subject and name == bare(subject) or site and on_site(address, site):
                        self._base.execute("delete from pages where id=?", (number,))
            else:
                self._base.execute("delete from visits where until >= ? and at <= ?", (since, until))
                self._base.execute("delete from told where at >= ? and at <= ?", (since, until))
                self._orphans()
            gone = before - self._ask("select count(*) from pages")[0][0]
            self._scrub()
            return gone

    def drop(self, number: int) -> None:
        """One window, whenever it was looked at."""
        with self._lock:
            if self._base is not None:
                self._base.execute("delete from pages where id=?", (number,))
                self._scrub()

    def _scrub(self) -> None:
        """Out of the index, out of the file, and out of the file beside it."""
        try:
            if self.fts:
                self._base.execute("insert into words(words) values ('optimize')")
            self._base.execute("vacuum")
            self._base.execute("pragma wal_checkpoint(truncate)").fetchall()
        except sqlite3.OperationalError as error:       # no room to rewrite it: it is deleted all the same, and overwritten where it stood
            log.warning("The file was not rewritten: %s", error)

    def size(self) -> tuple[int, Optional[float]]:
        """How many windows are kept, and since when."""
        rows = self._ask("select (select count(*) from pages), (select min(at) from visits)")
        return rows[0] if rows else (0, None)

    def _page(self, number: int, since: float = 0.0, until: float = math.inf, line: str = "", score: float = 0.0) -> Optional[Page]:
        rows = self._ask("select app, title, address, file, text, kinds from pages where id=?", (number,))
        seen = self._ask("select at, until from visits where page=? and until >= ? and at <= ? order by until desc limit 1", (number, since, min(until, 1e12)))
        if not rows or not seen:
            return None
        app, title, address, file, text, kinds = rows[0]
        return Page(number, app, title, address, file, text, tuple(kinds.split()), seen[0][0], seen[0][1], line, score)

    def between(self, since: float, until: float, most: int = 12) -> list[Page]:
        """What was looked at in this time, the longest first."""
        rows = self._ask("select page, sum(min(until, ?) - max(at, ?)) from visits where until >= ? and at <= ? group by page order by 2 desc, page desc limit ?", (min(until, 1e12), since, since, min(until, 1e12), most))
        return [page for number, _ in rows if (page := self._page(number, since, until)) is not None]

    def _candidates(self, words: list[str]) -> list[int]:
        if self.fts:
            told = " OR ".join(f'"{part}"*' for word in words for part in _WORD.findall(stem(word).replace('"', " ")) if part)
            # The newest among those that fit: what is asked for is mostly not long ago.
            return [n for n, in self._ask("select rowid from words where words match ? order by bm25(words, 4.0, 1.0, 2.0) limit 150", (told,))] if told else []
        likes = [_like(stem(word)) for word in words]
        return [n for n, in self._ask("select id from pages where " + " or ".join(["title || ' ' || text || ' ' || tags like ? escape '^'"] * len(likes)) + " order by id desc limit 400", likes)] if likes else []

    def _near(self, words: list[str], inside: set[int]) -> dict[int, list[float]]:
        """By spelling: how near the telling words of each window come to each of these words. Windows with half of them."""
        rows = [(n, blob) for n, blob in self._ask("select id, vector from pages") if n in inside and blob and len(blob) % WIDE == 0]
        if not rows:
            return {}
        table = np.frombuffer(b"".join(blob for _, blob in rows), np.int8).reshape(-1, WIDE).astype(np.float32) / 127.0
        likes = table @ vectors(words).T
        likes[:, [len(w) < 4 or any(c.isdigit() for c in w) for w in words]] = 0.0          # short words are all alike, and a number is another one with one figure changed
        begins = np.cumsum([0, *(len(blob) // WIDE for _, blob in rows)])[:-1]
        best = np.maximum.reduceat(likes, begins, axis=0)
        fits = (best >= ALIKE).sum(axis=1)
        order = [place for place in np.argsort(-best.sum(axis=1), kind="stable")[:400] if fits[place] * 2 >= len(words)]
        return {rows[place][0]: [float(v) for v in best[place]] for place in order[:40]}

    def find(self, question: str, since: float = 0.0, until: float = math.inf, most: int = 8, kind: str = "") -> list[Page]:
        """The windows that fit a question, the best first, looked at in this time. Empty when none does: a guess is no memory."""
        words = asked_for(question)
        inside = {n for n, in self._ask("select distinct page from visits where until >= ? and at <= ?", (since, min(until, 1e12)))}
        if kind:
            inside &= {n for n, kinds in self._ask("select id, kinds from pages") if kind in kinds.split()}
        if not words or not inside:
            return []
        firm = [w for w in words if w not in _LOOSE] or words
        near = self._near(firm, inside)
        by_words = [n for n in self._candidates(words) if n in inside]
        out = []
        for number in dict.fromkeys([*by_words, *near]):            # near: only those with half the words, or words written alike
            page = self._page(number, since, until)
            if page is None:
                continue
            tags = {stem(w) for kind_ in page.kinds for w in _ASKED.get(kind_, "").split()}
            title, body = [stem(w) for w in words_in(page.title)], Counter(stem(w) for w in words_in(page.text))
            whole, firmly = 0.0, True
            likes = near.get(number) or [0.0] * len(firm)
            for word, like in zip(firm, likes):
                key = stem(word)
                in_title = any(w.startswith(key) for w in title)
                hits = sum(n for w, n in body.items() if w.startswith(key)) if len(key) > 2 else body.get(key, 0)
                whole += 1.0 if in_title or key in tags else min(0.95, 0.75 + 0.05 * hits) if hits else 0.8 * like if like >= ALIKE else 0.0
                firmly = firmly and (word not in _FIRM or in_title or key in tags or hits > 0)
            share = whole / len(firm)
            if share < 0.45 or not firmly:
                continue
            loose = sum(stem(w) in tags for w in words if w in _LOOSE) * 0.1
            score = share + loose + min(0.1, page.seconds / 6000)
            out.append((score, page.until, page))
        best = max((score for score, _, _ in out), default=0.0)
        out = [one for one in out if one[0] >= best - 0.45]         # what fits far worse than the best is no answer beside it
        # Of two that fit about as well the later one is meant.
        out.sort(key=lambda one: (round(one[0] * 8), one[1]), reverse=True)
        return [Page(**{**page.__dict__, "line": line_of(page, words), "score": score}) for score, _, page in out[:most]]

    # -- what belongs together ----------------------------------------------------------------------------------
    def belongs(self, name: str, most: int = 6) -> Belongs:
        """What stands on the windows that name this, or was looked at around them; what is on every window says little."""
        key = bare(re.sub(r"^(?:the|my|our) ", "", name.strip(" ?.!\"“”"), flags=re.IGNORECASE))
        out = Belongs(name.strip(" ?.!\"“”"), "")
        if len(key) < 2 or not self.is_open:
            return out
        said_kinds = {k: kind for k, kind in self._ask("select key, kind from told where to_key='' and kind<>''")}
        for thing, thing_said, kind, to, to_said in self._ask("select key, said, kind, to_key, to_said from told where key=? or to_key=? order by at", (key, key)):
            if to == key:
                out.told.append((thing_said, said_kinds.get(thing, kind)))
                out.name = to_said
            elif to:
                out.told.append((to_said, said_kinds.get(to, "")))
                out.name = thing_said
            else:
                out.name = thing_said
        rows = self._ask("select page, kind, said from names where key=?", (key,)) or \
            self._ask("select page, kind, said from names where key like ? escape '^' limit 200", (_like(key),))
        out.kind = said_kinds.get(key) or (Counter(kind for _, kind, _ in rows).most_common(1)[0][0] if rows else "")
        if rows and not out.told:
            out.name = Counter(said for _, _, said in rows).most_common(1)[0][0] if any(bare(said) == key for _, _, said in rows) else out.name
        there = {page for page, _, _ in rows}
        phrase = re.compile(rf"(?<!\w){re.escape(key)}(?!\w)")
        for number in self._candidates([w for w in words_in(key)]):         # it may stand there in small letters, or in a program's output
            page = self._page(number)
            if page is not None and phrase.search(bare(f"{page.title}\n{page.text}")):
                there.add(number)
        if not there:
            return out
        visits = self._ask("select page, at, until from visits")
        mine = [(at, until) for page, at, until in visits if page in there]
        beside = Counter()                      # looked at around how many of those times
        for page, at, until in visits:
            if page not in there:
                beside[page] += sum(at <= b + NEAR_S and until >= a - NEAR_S for a, b in mine[-200:])
        total, spread = len({page for page, _, _ in visits}), Counter()
        weigh: dict[tuple[str, str], float] = {}
        together: Counter = Counter()
        written: dict[tuple[str, str], Counter] = {}
        for page, kind, other, said in self._ask("select page, kind, key, said from names"):
            spread[other] += 1
            if other == key or page not in there and not beside[page]:
                continue
            kind = said_kinds.get(other, kind)
            weigh[kind, other] = weigh.get((kind, other), 0.0) + (1.0 if page in there else 0.3 * min(4, beside[page]))
            together[kind, other] += page in there
            written.setdefault((kind, other), Counter())[said] += 1
            if page in there:
                out.on.setdefault(said, []).append(page)
        ranked = sorted(weigh, key=lambda one: -weigh[one] * (0.4 + math.log((total + 1) / spread[one[1]])))
        known = {bare(said) for said, _ in out.told}
        for kind, other in ranked:
            if other in known or not together[kind, other] and (weigh[kind, other] < 0.59 or kind == "name"):        # near in time once is chance
                continue
            if len(out.ties.setdefault(kind, [])) < most:
                out.ties[kind].append((written[kind, other].most_common(1)[0][0], together[kind, other]))
        out.ties = {kind: ties for kind, ties in out.ties.items() if ties}
        out.pages = sorted((page for number in there if (page := self._page(number)) is not None), key=lambda page: -page.until)[:most]
        return out


def line_of(page: Page, words: list[str], most: int = 240) -> str:
    """The piece of a window that a question is about: the line with most of its words, or the error itself."""
    keys = [stem(w) for w in words]
    lines = [" ".join(line.split()) for line in page.text.split("\n") if line.strip()]
    if "error" in page.kinds and any(key in {stem(w) for w in _ASKED["error"].split()} for key in keys):
        failed = [line for line in lines if ERROR.search(line) or _FAILED.search(line) and not line.startswith("Traceback")]
        others = [key for key in keys if key not in {stem(w) for w in f"{_ASKED['error']} {_ASKED['terminal']}".split()}]
        if failed:                              # the last one, unless another has more of what was said
            return max(enumerate(failed), key=lambda one: (sum(key in bare(one[1]) for key in others), one[0]))[1][:most]
    best, most_hits = "", 0
    for line in lines:
        said = [stem(w) for w in words_in(line)]
        hits = sum(any(w.startswith(key) for w in said) for key in keys)
        if hits > most_hits:
            best, most_hits = line, hits
    if len(best) > most:                        # a paragraph: from a little before the word on
        at = min((place for key in keys if (place := bare(best).find(key)) >= 0), default=0)
        begins = best.rfind(" ", 0, max(0, at - 60)) + 1 if at > 80 else 0
        best = ("…" if begins else "") + best[begins:begins + most].rstrip() + "…"
    return best
