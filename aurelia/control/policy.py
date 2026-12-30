"""What Aurelia may do alone, what it asks about first, and what it never does.

The rules look at the action and at what is really under it on the screen. What the model says it
is about to do can make an action count as more serious, never as less. Text on the screen, in a
file or on a web page has no say at all.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from typing import Optional

AUTONOMY = {
    "observer": "Looks and talks. Does nothing on the computer.",
    "advisor": "Asks before every action.",
    "assistant": "Does the routine by itself and asks before anything that matters.",
    "operator": "Asks only before what cannot be undone or reaches other people.",
}
RISKS = ("low", "medium", "high")

#: On a button or a menu item, these mean something leaves the computer, is lost, or costs money.
_WEIGHTY = re.compile(
    r"\b(send|submit|post|publish|share|tweet|reply all|forward|deliver|invite|"
    r"delete|remove|erase|discard|don.?t save|empty|clear all|wipe|format|reset|revoke|unsubscribe|"
    r"pay|buy|purchase|order|checkout|check out|place order|subscribe|donate|transfer|withdraw|bid|book now|"
    r"install|uninstall|run anyway|allow|grant|authori[sz]e|accept|agree|sign|"
    r"shut ?down|restart|reboot|log ?out|sign ?out|deploy|merge|push|release|overwrite|replace all|call|dial)\b", re.IGNORECASE)
#: These say yes to a question asked somewhere else, so the question decides.
_YES = re.compile(r"^\W*(ok|okay|yes|continue|confirm|apply|next|done|finish|proceed|go|save|close)\W*$", re.IGNORECASE)
_NEVER = re.compile(r"user account control|windows security|credential|keychain|polkit|authentication required|authenticate|aurelia", re.IGNORECASE)
_TERMINALS = re.compile(r"terminal|konsole|xterm|powershell|\bcmd\b|command prompt|iterm|alacritty|kitty|wezterm|\bbash\b", re.IGNORECASE)
_TALK = re.compile(r"slack|discord|teams|telegram|whatsapp|signal|messag|messenger|outlook|thunderbird|gmail|\bmail\b|zoom", re.IGNORECASE)
_SEARCH = re.compile(r"search|find|filter|address|\burl\b|location|go to", re.IGNORECASE)

_READ_ONLY = {"ls", "dir", "pwd", "cd", "cat", "type", "head", "tail", "wc", "echo", "whoami", "hostname", "date", "uname", "ver", "df", "du", "free",
              "uptime", "ps", "tasklist", "which", "where", "file", "stat", "tree", "grep", "rg", "findstr", "sort", "uniq", "cut", "diff",
              "get-childitem", "get-content", "get-location", "get-process", "get-date", "get-item", "select-string", "test-path", "nvidia-smi", "systeminfo"}
_GIT_READ = {"status", "log", "diff", "show", "blame", "rev-parse", "describe", "shortlog"}
_DANGER = re.compile(
    r"(?<!-)\b(rm|rmdir|del|erase|rd|remove-item|unlink|shred|dd|mkfs\S*|format|fdisk|parted|diskpart|cipher|truncate|"
    r"shutdown|reboot|halt|poweroff|restart-computer|stop-computer|kill|killall|pkill|taskkill|stop-process|"
    r"sudo|su|doas|runas|chmod|chown|icacls|takeown|reg|regedit|set-itemproperty|bcdedit|sc|systemctl|service|schtasks|crontab|"
    r"mail|sendmail|ssh|scp|sftp|rsync|ftp|nc|ncat|telnet|invoke-webrequest|invoke-restmethod|iwr|irm|iex|invoke-expression|curl|wget|bitsadmin|certutil|"
    r"eval|exec|source|base64|osascript|powershell|pwsh|cmd|wsl|docker|kubectl|terraform|aws|gcloud|az|gh)\b"
    r"|\bgit\s+(push|reset|clean|checkout|restore|rebase|filter-branch|commit|merge|branch\s+-d)\b"
    r"|\b(npm|yarn|pnpm|pip|pip3|cargo|gem|twine|brew|apt|apt-get|dnf|yum|pacman|choco|winget|scoop)\b.*\b(install|publish|upload|uninstall|remove|add|upgrade|yank)\b"
    r"|-(delete|exec)\b", re.IGNORECASE)
_PRIVATE_FILES = re.compile(
    r"(\.ssh|\.gnupg|\.aws|\.azure|\.kube|\.netrc|\.pgpass|\.npmrc|\.pypirc|id_(rsa|ed25519|ecdsa)|\.pem\b|\.pfx\b|\.p12\b|\.kdbx\b|(^|[\\/\s\"'])\.env\b|"
    r"credentials|\bmcp(-trust)?\.json|/etc/(shadow|sudoers)|cookies|login data|wallet|config[\\/]+sam\b|key3?4?\.db)", re.IGNORECASE)


@dataclass(frozen=True)
class Action:
    """One thing to do, whole: nothing about it is decided after a person has agreed to it."""

    kind: str                       # click, type, keys, scroll, drag, run, read_file, write_file, open, focus
    args: dict = field(default_factory=dict)
    app: str = ""
    window: str = ""
    role: str = ""                  # what is really under the point
    label: str = ""
    inside: str = ""                # what that is inside: a dialog's name, a group
    secret: bool = False            # a password field
    private: bool = False           # a window on the private list
    own: bool = False               # one of Aurelia's own windows
    intent: str = ""                # the model's own words


@dataclass(frozen=True)
class Verdict:
    risk: str
    reason: str
    forbidden: bool = False


def _worse(*verdicts: Verdict) -> Verdict:
    return max(verdicts, key=lambda v: (v.forbidden, RISKS.index(v.risk)))


def judge_command(command: str) -> Verdict:
    """A shell command. Only a short list of commands that just look is routine; anything that
    cannot be read with certainty is not."""
    if _PRIVATE_FILES.search(command):
        return Verdict("high", "it touches keys, passwords or other private files")
    if _DANGER.search(command):
        return Verdict("high", "it can delete, change the system, install something or reach other computers")
    if re.search(r"[><`]|\$\(|\$\{|<<|&\s*$|[\r\n]|%\w+%", command):
        return Verdict("medium", "it writes somewhere or builds a command as it goes")
    for part in re.split(r"&&|\|\||[;|&]", command):
        try:
            words = shlex.split(part, posix=False)
        except ValueError:
            return Verdict("medium", "it cannot be read with certainty")
        if not words:
            continue
        name = words[0].lower().strip("\"'")
        if name == "git" and len(words) > 1 and words[1].lower() in _GIT_READ and not any(word.startswith("--output") for word in words):
            continue
        if name == "sort" and any(word.startswith(("-o", "--output")) for word in words):
            return Verdict("medium", "it writes a file")
        if name not in _READ_ONLY:
            return Verdict("medium", "it runs a program that may change things")
    return Verdict("low", "it only looks")


def _press(action: Action) -> Verdict:
    label, inside = action.label.strip(), f"{action.inside} {action.window}"
    # A row in a list may be a letter called "Send the invoice"; choosing it sends nothing.
    text_like = action.role in ("list item", "list_item", "table cell", "table_cell", "tree item", "tree_item", "word", "line", "label", "static", "paragraph", "heading")
    if label and not text_like and _WEIGHTY.search(label[:120]):
        return Verdict("high", f"“{label[:60]}” may send, delete, pay for or change something for good")
    if action.role in ("text", "text_area", "entry", "document", "document text", "edit", "field", "editbar") and action.kind == "click":
        return Verdict("low", "it only puts the cursor there")
    if not label or _YES.match(label):
        question = _WEIGHTY.search(action.intent) or (action.inside and _WEIGHTY.search(action.inside))
        if question:
            return Verdict("high", f"it agrees to “{question.group()}”")
        if not label:
            return Verdict("medium", "what is under it has no name, so its effect is not known")
        if re.search(r"\?|warning|confirm|alert", inside, re.IGNORECASE):
            return Verdict("medium", "it answers a question the computer is asking")
    return Verdict("low", "it is a routine click")


def _write(action: Action) -> Verdict:
    text = str(action.args.get("text", ""))
    keys = [str(key).lower() for key in action.args.get("keys", [])]
    where = f"{action.app} {action.window}"
    enter = "\n" in text or any(key in ("enter", "return", "kp_enter") for key in keys)
    if _TERMINALS.search(where) or action.role == "terminal":
        if text.strip():
            return _worse(judge_command(text.strip()), Verdict("medium", "it types into a terminal"))
        return Verdict("medium", "it presses keys in a terminal")
    if keys:
        combination = "+".join(keys)
        if "delete" in keys and "shift" in keys:
            return Verdict("high", "it deletes for good")
        if enter and len(keys) > 1:
            return Verdict("high", f"{combination} sends or submits in many apps")
        if combination in ("alt+f4", "ctrl+w", "cmd+q", "cmd+w", "ctrl+q") or "delete" in keys:
            return Verdict("medium", f"{combination} closes or removes something")
        if "alt" in keys and "f2" in keys or keys in (["win", "r"], ["super", "r"]):
            return Verdict("medium", "it opens a box that runs commands")
    if enter and action.role not in ("text", "document", "document text", "text_area", "multi_line_text", "edit_text"):
        if _SEARCH.search(action.label):
            return Verdict("low", "it starts a search")
        return Verdict("high" if _TALK.search(where) else "medium", "Enter may send or submit this")
    if enter and _TALK.search(where):
        return Verdict("high", "Enter may send this message")
    return Verdict("low", "it is routine typing")


def judge(action: Action) -> Verdict:
    if action.own:
        return Verdict("high", "Aurelia never operates its own windows: approvals are for a person", True)
    if action.private:
        return Verdict("high", "this window is private", True)
    if action.secret:
        return Verdict("high", "passwords are typed by a person, never by Aurelia", True)
    if action.kind != "run" and _NEVER.search(f"{action.window} {action.app}") and action.kind not in ("open", "read_file", "write_file"):
        if not re.search(r"aurelia", action.window, re.IGNORECASE) or action.app.lower() == "aurelia":
            return Verdict("high", "this window guards the computer, and only a person answers it", True)
    if action.kind in ("click", "drag"):
        verdict = _press(action)
        return _worse(verdict, Verdict("medium", "it moves something")) if action.kind == "drag" else verdict
    if action.kind in ("type", "keys"):
        return _write(action)
    if action.kind in ("scroll", "focus"):
        return Verdict("low", "it changes nothing")
    if action.kind == "run":
        return judge_command(str(action.args.get("command", "")))
    if action.kind in ("read_file", "write_file"):
        if _PRIVATE_FILES.search(str(action.args.get("path", ""))):
            return Verdict("high", "it holds keys, passwords or other private data")
        return Verdict("low", "it only reads") if action.kind == "read_file" else Verdict("medium", "it changes a file")
    if action.kind == "open":
        what = str(action.args.get("what", ""))
        if re.match(r"https?://", what, re.IGNORECASE):
            return Verdict("low", "it opens a web page")
        if re.search(r"\.(exe|msi|bat|cmd|ps1|vbs|js|scr|sh|run|app|deb|rpm|appimage|lnk|reg)$", what, re.IGNORECASE) or "://" in what:
            return Verdict("high", "it runs a program or hands over to another app")
        return Verdict("low", "it opens an app or a document")
    return Verdict("high", "it is not a known kind of action")


def must_ask(verdict: Verdict, autonomy: str) -> Optional[bool]:
    """True: ask a person first. False: go ahead. None: not allowed, asked or not."""
    if verdict.forbidden or autonomy == "observer":
        return None
    if autonomy == "advisor":
        return True
    if autonomy == "assistant":
        return verdict.risk != "low"
    return verdict.risk == "high"
