"""What Aurelia never reads, never sends anywhere and never operates.

A window on this list is not captured, read aloud, described to a model or clicked. The reticle
still moves over it, showing only that it is private.
"""

from __future__ import annotations

import re
from typing import Iterable, Optional

_PRIVATE = re.compile(
    r"1password|bitwarden|keepass|lastpass|dashlane|nordpass|proton ?pass|keychain access|credential manager|"
    r"\bseahorse\b|passwords and keys|authenticator|"
    r"\binprivate\b|\bincognito\b|private browsing|\(private\)|"
    r"\bonline banking\b|\bnetbanking\b|\bbank(ing)? (login|sign|account)|"
    r"\b(chase|wells fargo|bank of america|citibank|capital one|barclays|hsbc|santander|paypal|coinbase|kraken|metamask)\b",
    re.IGNORECASE,
)

#: Text that is a secret whatever window it is in. It is replaced before anything is stored or sent.
_SECRETS = (
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)", re.DOTALL),
    re.compile(r"\b(?:sk|pk|rk|ghp|gho|ghs|github_pat|xox[abprs]|AKIA|AIza|glpat|hf)[-_A-Za-z0-9]{12,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
    re.compile(r"(?i)\b(password|passwd|pwd|passcode|secret|api[ _-]?key|access[ _-]?token)\b\s*[:=]\s*\S+"),
)
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")


def _luhn(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2:
            value = value * 2 - 9 if value > 4 else value * 2
        total += value
    return total % 10 == 0


def redact(text: str) -> str:
    for pattern in _SECRETS:
        text = pattern.sub("[redacted]", text)

    def card(found: re.Match) -> str:
        digits = re.sub(r"\D", "", found.group())
        return "[redacted]" if 13 <= len(digits) <= 19 and _luhn(digits) else found.group()

    return _CARD.sub(card, text)


class Privacy:
    """``extra`` is the person's own list: any window whose app or title holds one of the words."""

    def __init__(self, extra: Iterable[str] = ()) -> None:
        self.extra = [word.lower() for word in extra if word.strip()]

    def private(self, app: Optional[str], title: Optional[str]) -> bool:
        # An editor showing "keepass notes.txt" is private too: hiding too much costs little.
        name = f"{app or ''} | {title or ''}"
        return bool(_PRIVATE.search(name)) or any(word in name.lower() for word in self.extra)
