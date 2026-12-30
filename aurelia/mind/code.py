"""Reads code and error messages: what language, what is in it, what is wrong, and where it is explained."""

from __future__ import annotations

import ast
import re
from typing import Optional
from urllib.parse import quote_plus

LANGUAGES = {"py": "Python", "js": "JavaScript", "mjs": "JavaScript", "ts": "TypeScript", "tsx": "TypeScript", "jsx": "JavaScript", "cs": "C#", "cpp": "C++", "h": "C++", "c": "C", "java": "Java", "rs": "Rust",
             "go": "Go", "rb": "Ruby", "php": "PHP", "html": "HTML", "css": "CSS", "sql": "SQL", "sh": "Shell", "ps1": "PowerShell", "kt": "Kotlin", "swift": "Swift", "lua": "Lua"}
_FILE = re.compile(rf"([\w.-]+)\.({'|'.join(LANGUAGES)})\b", re.IGNORECASE)
_PARTS = re.compile(r"^\s*(?:export\s+|public\s+|private\s+|static\s+|async\s+|pub\s+)*(?:(?:def|function|func|fn|class|interface|struct|enum|trait)\s+)([A-Za-z_]\w*)", re.MULTILINE)
ERROR = re.compile(r"\b([A-Z]\w*(?:Error|Exception|Warning)|error(?:\[?[A-Z]{1,3}\d{3,5}\]?)|panic|Segmentation fault|npm ERR!)\s*:?\s*([^\n]{3,200})")
MEANS = {
    "NameError": "A name is used that was never set, or is spelt differently.", "TypeError": "A value is of another kind than what is done with it needs.", "KeyError": "The dictionary has no such key.",
    "IndexError": "The list is shorter than the place asked for.", "AttributeError": "The object has no such part, often because it is None.", "ModuleNotFoundError": "The package is not installed where this Python runs.",
    "ImportError": "The module is there, but what is wanted from it is not.", "ValueError": "The kind is right, the value is not.", "ZeroDivisionError": "Something is divided by zero.", "FileNotFoundError": "There is no such file from where the program was started.",
    "SyntaxError": "The code cannot be read: often a bracket, quote or colon is missing just before.", "IndentationError": "The lines are not indented alike.", "RecursionError": "A function calls itself without an end.",
    "PermissionError": "The program may not touch that file, or another has it open.", "UnboundLocalError": "A variable is used in the function before it is set there.", "ReferenceError": "A name is used that does not exist there.",
    "RangeError": "A number is out of its limits, or a function calls itself without an end.", "NullPointerException": "Something is used that is null.", "TimeoutError": "No answer came in time.", "ConnectionRefusedError": "Nothing listens at that address: is the server running?",
    "Segmentation fault": "The program touched memory that is not its own.", "JSONDecodeError": "The text is not JSON; often it is empty or an error page.",
}


def searchable(kind: str, words: str, strict: bool = False) -> str:
    """An error in words others would use for it: nothing of the person's own goes into a search. ``strict``, for a search
    nobody asked for: no quoted name goes along either, and no file, address, long number or name made of several words."""
    plain = re.sub(r"['\"][^'\"]{12,}['\"]|0x[0-9a-f]+|(?:[A-Za-z]:)?[\\/][\w\\/.-]+", "", words)
    if strict:
        plain = re.sub(r"(?<!\w)['\"`‘“][^'\"`’”]*['\"`’”]", "", plain)
        plain = re.sub(r"\S+@\S+|\S+://\S*|\b[\w-]+(?:\.[\w-]+)*\.[a-z]{1,5}\b|\b\w*\d{5,}\w*\b|\b\w+_\w+\b|\b[A-Za-z]*[a-z][A-Z]\w*\b", "", plain)
    return " ".join(f"{kind} {plain}".split())[:120]


def error_in(text: str) -> Optional[tuple[str, dict[str, str], list[tuple[str, str]]]]:
    """The last error named in this text: its name, what is known of it, and where to read on."""
    found = list(ERROR.finditer(text))
    if not found:
        return None
    kind, words = found[-1][1], " ".join(found[-1][2].split())
    rows = {"Says": words[:200]}
    if kind in MEANS:
        rows["Means"] = MEANS[kind]
    line = re.findall(r'File "([^"]+)", line (\d+)|([\w./\\-]+\.\w{1,4}):(\d+)', text)
    if line:
        name, number = (line[-1][0] or line[-1][2]), (line[-1][1] or line[-1][3])
        rows["At"] = re.split(r"[\\/]", name)[-1] + f", line {number}"
    q = quote_plus(searchable(kind, words))
    return kind, rows, [("Others who had it", f"https://stackoverflow.com/search?q={q}"), ("Search for it", f"https://www.google.com/search?q={q}")]


def outline(title: str, text: str) -> Optional[tuple[str, dict[str, str]]]:
    """A file of code in a window: its name, language, parts, and the first thing wrong with it."""
    file = _FILE.search(title)
    parts = list(dict.fromkeys(_PARTS.findall(text)))
    if not file or not parts and len(text) < 40:
        return None
    language = LANGUAGES[file[2].lower()]
    rows = {"Language": language, "Lines": str(text.count("\n") + 1)}
    if parts:
        rows["In it"] = ", ".join(parts[:8]) + (f" and {len(parts) - 8} more" if len(parts) > 8 else "")
    todo = re.findall(r"(?:TODO|FIXME|XXX)[:\s]+([^\n]{3,90})", text)
    if todo:
        rows["To do"] = todo[0]
    if language == "Python" and text.count("\n") > 2:
        try:
            ast.parse(text)
        except SyntaxError as error:
            rows["Problem"] = f"line {error.lineno}: {error.msg}"
        except ValueError:
            pass
    return file[0], rows
