"""Reads a document through: how it is built, who and what it names, its figures and days, and what in it is still open.

The text comes from what the app shows, or, when asked, from the file itself: plain text, Markdown, Word (.docx),
OpenDocument (.odt) and rich text (.rtf), read here with nothing but the standard library. Nothing in it is run.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree

from . import articles

READS = (".txt", ".md", ".markdown", ".text", ".log", ".csv", ".docx", ".odt", ".rtf")
MOST = 400_000                  # characters: more than that is not read through

_OPEN = re.compile(r"^\s*(?:[-*•]\s*)?(?:\[ \]|to ?do\b|todo\b|tbd\b|open\b|fixme\b|action\b|next\b)[:\s-]*(.+)|(.*\b(?:need to|needs to|must|have to|has to|don't forget|do not forget|remember to|still (?:need|have) to|to be (?:decided|confirmed|done)|"
                   r"not yet (?:booked|paid|decided|done|sent|signed))\b.*)|(.*\?\s*)$", re.IGNORECASE)
_DAY = re.compile(r"\b(?:\d{1,2}(?:st|nd|rd|th)? (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?(?: \d{4})?|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.? \d{1,2}(?:st|nd|rd|th)?(?:,? \d{4})?|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4})\b")
_WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def text_of(path: Path) -> str:
    """The words in a file, a paragraph to a line, with a heading marked by ``# `` where the file says it is one. Empty if it cannot be read."""
    kind = path.suffix.lower()
    try:
        if kind == ".docx":
            with zipfile.ZipFile(path) as file:
                if file.getinfo("word/document.xml").file_size > 40_000_000:
                    return ""
                root = ElementTree.fromstring(file.read("word/document.xml"))
            lines = []
            for paragraph in root.iter(f"{_WORD}p"):
                style = paragraph.find(f"{_WORD}pPr/{_WORD}pStyle")
                words = "".join(node.text or "" if node.tag == f"{_WORD}t" else "\t" if node.tag == f"{_WORD}tab" else "\n" if node.tag == f"{_WORD}br" else "" for node in paragraph.iter())
                head = style is not None and re.match(r"(?:heading|title|berschrift)", style.get(f"{_WORD}val", ""), re.IGNORECASE)
                lines.append(f"# {words}" if head and words.strip() else words)
            return "\n".join(lines)[:MOST]
        if kind == ".odt":
            with zipfile.ZipFile(path) as file:
                root = ElementTree.fromstring(file.read("content.xml"))
            return "\n".join(("# " if node.tag.endswith("}h") else "") + "".join(node.itertext()) for node in root.iter() if node.tag.endswith(("}p", "}h")))[:MOST]
        raw = path.read_bytes()[:MOST * 2]
        text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8", "replace")
        if kind == ".rtf":
            text = re.sub(r"\\par[d]?\b", "\n", text)
            text = re.sub(r"\{\\\*[^{}]*\}|\\'[0-9a-f]{2}|\\[a-z]+-?\d* ?|[{}]", "", text)
        return text[:MOST]
    except (OSError, KeyError, ValueError, zipfile.BadZipFile, ElementTree.ParseError):
        return ""


@dataclass
class Analysis:
    name: str
    words: int
    minutes: int                                    # to read, at two hundred words a minute
    outline: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    figures: list[str] = field(default_factory=list)
    days: list[str] = field(default_factory=list)
    open: list[str] = field(default_factory=list)
    first: str = ""

    def rows(self) -> list[list[str]]:
        rows = [["Length", f"{self.words:,} words, about {self.minutes} minute{'s' if self.minutes != 1 else ''} to read"]]
        rows += [["Built of", "; ".join(self.outline[:8])[:200]]] if self.outline else []
        rows += [["Names", ", ".join(self.names[:8])[:200]]] if self.names else []
        rows += [["Figures", "; ".join(self.figures[:6])[:200]]] if self.figures else []
        rows += [["Days", ", ".join(self.days[:8])[:200]]] if self.days else []
        rows += [[f"Open ({len(self.open)})" if n == 0 else "", line[:200]] for n, line in enumerate(self.open[:6])]
        return rows

    def say(self) -> list[str]:
        said = [f"{re.sub(r'[.][A-Za-z0-9]{1,5}$', '', self.name) or 'This'} has {self.words:,} words" + (f" in {len(self.outline)} parts" if len(self.outline) > 1 else "") + (f", and names {articles._list(self.names[:3])}." if self.names else ".")]
        if self.figures:
            said.append(f"Its figures: {', '.join(re.sub(r' [(].*$', '', f) for f in self.figures[:4])}.")
        if self.open:
            said.append(f"{'One point is' if len(self.open) == 1 else f'{len(self.open)} points are'} still open. The first: {self.open[0][:160]}")
        return said


def analyse(text: str, name: str = "") -> Analysis:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    plain = "\n".join(re.sub(r"^#+\s*", "", line) for line in lines)
    words = len(re.findall(r"[^\W_]+(?:['’-][^\W_]+)*", plain))
    out = Analysis(name, words, max(1, round(words / 200)))
    for place, line in enumerate(lines):
        head = line.startswith("#") or re.match(r"(?:\d+(?:\.\d+)*[.)]?|[IVX]+\.)\s+\S", line) and len(line) < 70 and not line.endswith((".", ",", ";")) \
            or len(line) < 60 and not re.search(r"[.,;:!?]$", line) and len(line.split()) <= 8 and line[:1].isupper() and place + 1 < len(lines) and len(lines[place + 1]) > len(line) and not _DAY.search(line) and not re.search(r"\d{3}", line)
        if head and len(out.outline) < 30:
            out.outline.append(re.sub(r"^#+\s*", "", line)[:80])
    out.outline = out.outline[1:] if out.outline and lines and lines[0] == out.outline[0] and len(out.outline) > 1 else out.outline     # the first line is its title, unless the file calls it a heading
    found = articles.names_in(plain)
    heads = {h.lower() for h in out.outline}
    out.names = [n for n, _ in sorted(found.items(), key=lambda item: -item[1] * (2 if " " in item[0] else 1)) if n.lower() not in heads][:10]
    seen: set[str] = set()
    for figure in articles.figures_in(plain):
        if figure.said not in seen and len(out.figures) < 10:
            seen.add(figure.said)
            about = re.sub(r"\s+", " ", figure.sentence).strip()
            out.figures.append(f"{figure.said} ({about[:60].rstrip()}{'…' if len(about) > 60 else ''})" if figure.unit in ("money", "percent") else figure.said)
    out.days = list(dict.fromkeys(match.group() for match in _DAY.finditer(plain)))[:12]
    for line in (piece for whole in lines for piece in re.split(r"(?<=[.!?])\s+(?=[A-Z\[])", whole)):
        hit = _OPEN.match(re.sub(r"^#+\s*", "", line))
        if hit and len(line) > 8 and len(out.open) < 20:
            out.open.append(re.sub(r"\s+", " ", hit[1] or hit[2] or hit[3]).strip()[:200])
    out.first = next((line for line in lines if len(line) > 60), lines[0] if lines else "")[:240]
    return out
