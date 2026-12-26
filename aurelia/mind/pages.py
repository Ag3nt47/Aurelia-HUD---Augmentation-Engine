"""Reads the page that is open in the browser from its source: faster and more exact than reading its picture.

Only public pages, and without the person's cookies: what comes back is what anyone would get. Pages behind a
sign-in, mail, banks, shops' baskets and anything on this network are left alone, and so is an address that carries
what looks like a key.
"""

from __future__ import annotations

import ipaddress
import json
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any, Callable, Optional
from urllib.parse import urlsplit, urlunsplit

_PRIVATE = re.compile(r"(?:^|\.)(?:mail|webmail|outlook|login|signin|auth|accounts?|sso|id|bank\w*|pay\w*|wallet|my|intranet|vpn|docs|drive|chat|teams|slack|meet|health|patient\w*|localhost|local|internal|lan|home|corp)(?:\.|$)|"
                      r"bank|paypal|claude\.ai|chatgpt|openai\.com$", re.IGNORECASE)
_PRIVATE_PATH = re.compile(r"/(?:login|signin|account|checkout|basket|cart|orders?|inbox|messages?|settings|admin|oauth|reset|invite|share)(?:/|$)", re.IGNORECASE)
#: Pages of results and maps: there is nothing of their own to read.
_SEARCH = re.compile(r"(?:^|\.)(?:google|bing|duckduckgo|yahoo|ecosia|startpage)\.[a-z.]+$", re.IGNORECASE)
_SMALL = set("the a an of in on at to for from by with and or but is are was were be as it its this that after over into how why what who when says say said new amid will has have had not".split())


@dataclass
class Page:
    address: str
    title: str = ""
    site: str = ""
    kind: str = ""                      # article, game, product, video, recipe, event, or nothing
    at: str = ""
    by: str = ""
    about: str = ""
    text: str = ""
    headings: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    facts: dict[str, str] = field(default_factory=dict)

    @property
    def topic(self) -> str:
        """A few words to find what others wrote about the same."""
        words = [w for w in re.findall(r"[A-Za-z0-9][\w'’-]*", re.split(r" [|–—-] ", self.title)[0]) if w.lower() not in _SMALL]
        names = [w for w in words if w[0].isupper() or w.isdigit()]
        return " ".join((names if len(names) in range(3, 7) else words)[:6])


def public(address: str) -> str:
    """The address to ask for, without what follows "?" unless it is needed. Empty when the page is not one to read."""
    try:
        parts = urlsplit(address if "://" in address else f"https://{address}")
        host = (parts.hostname or "").lower()
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or "." not in host or parts.username or parts.port not in (None, 80, 443):
        return ""
    try:
        ipaddress.ip_address(host)
        return ""
    except ValueError:
        pass
    if _PRIVATE.search(host) or _PRIVATE_PATH.search(parts.path) or _SEARCH.search(host):
        return ""
    if re.search(r"[A-Za-z0-9_-]{40,}", parts.path) and not re.search(r"[a-z]+-[a-z]+-[a-z]+", parts.path):
        return ""                       # a key, not words
    query = parts.query if re.fullmatch(r"(?:id|p|v|article|story|page)=[\w-]{1,24}", parts.query) else ""
    return urlunsplit(("https", host, parts.path or "/", query, ""))


class _Reader(HTMLParser):
    SKIP = {"script", "style", "noscript", "nav", "footer", "aside", "form", "svg", "button", "template"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.data: list[str] = []
        self.title, self.headings, self.lines = "", [], []
        self._in: list[str] = []
        self._held: list[str] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        given = dict(attrs)
        if tag == "meta":
            key = (given.get("property") or given.get("name") or given.get("itemprop") or "").lower()
            if key and given.get("content"):
                self.meta.setdefault(key, given["content"].strip())
            return
        if tag == "script" and (given.get("type") or "").lower() == "application/ld+json":
            self._in.append("ld")
            return
        if tag in self.SKIP or tag in ("title", "h1", "h2", "p", "li"):
            self._in.append(tag)
            if tag not in self.SKIP:
                self._held = []

    def handle_endtag(self, tag: str) -> None:
        want = "ld" if tag == "script" and "ld" in self._in else tag
        if want not in self._in:
            return
        while self._in and self._in.pop() != want:
            pass
        text = " ".join("".join(self._held).split())
        if want == "title" and not self.title:
            self.title = text
        elif want in ("h1", "h2") and text:
            self.headings.append(text[:160])
        elif want == "p" and len(text) > 40:
            self.lines.append(text)
        if want in ("title", "h1", "h2", "p", "li"):
            self._held = []

    def handle_data(self, data: str) -> None:
        if not self._in:
            return
        if self._in[-1] == "ld":
            self.data.append(data)
        elif not self.SKIP.intersection(self._in):
            self._held.append(data)


def _things(data: Any) -> list[dict]:
    """Every described thing in the page's own data (schema.org)."""
    if isinstance(data, list):
        return [thing for part in data[:40] for thing in _things(part)]
    if isinstance(data, dict):
        return [data, *_things(data.get("@graph", []))]
    return []


def _name(value: Any) -> str:
    if isinstance(value, list):
        return ", ".join(filter(None, (_name(v) for v in value[:3])))
    return str(value.get("name", "")) if isinstance(value, dict) else str(value or "")


def understand(address: str, source: str) -> Page:
    reader = _Reader()
    reader.feed(source[:2_500_000])
    meta, page = reader.meta, Page(address)
    page.title = (meta.get("og:title") or (reader.headings[0] if reader.headings else "") or reader.title)[:200]
    page.site = (meta.get("og:site_name") or urlsplit(address).hostname.removeprefix("www."))[:60]
    page.about = (meta.get("description") or meta.get("og:description") or "")[:400]
    page.at = (meta.get("article:published_time") or meta.get("date") or "")[:10]
    page.by = (meta.get("author") or "")[:80]
    page.headings, page.text = reader.headings[:12], "\n".join(reader.lines)[:8000]
    page.keywords = [w.strip() for w in (meta.get("news_keywords") or meta.get("keywords") or "").split(",") if w.strip()][:10]
    if meta.get("og:type", "").startswith("article"):
        page.kind = "article"
    for block in reader.data:
        try:
            things = _things(json.loads(block))
        except ValueError:
            continue
        for thing in things:
            kind = _name(thing.get("@type")).lower()
            if "article" in kind or "posting" in kind:
                page.kind, page.at, page.by = "article", (str(thing.get("datePublished") or page.at))[:10], (_name(thing.get("author")) or page.by)[:80]
                named = [str(thing.get(k)) for k in ("headline", "name") if thing.get(k)]
                page.title = next((n for n in named if n.lower()[:40] in f"{reader.title} {' '.join(reader.headings[:2])}".lower()), page.title or (named or [""])[0])[:200]
            elif "product" in kind:
                offer, rating = thing.get("offers") or {}, thing.get("aggregateRating") or {}
                offer = offer[0] if isinstance(offer, list) and offer else offer
                page.kind = "product"
                page.facts.update({k: v[:80] for k, v in {"Make": _name(thing.get("brand")), "Price": f"{offer.get('price') or offer.get('lowPrice') or ''} {offer.get('priceCurrency') or ''}".strip() if isinstance(offer, dict) else "",
                                                          "Rating": f"{rating.get('ratingValue')} from {rating.get('reviewCount') or rating.get('ratingCount') or '?'} reviews" if isinstance(rating, dict) and rating.get("ratingValue") else ""}.items() if v})
            elif "videogame" in kind or kind == "game":
                page.kind = "game"
            elif "recipe" in kind or "event" in kind or kind == "videoobject":
                page.kind = page.kind or {"videoobject": "video"}.get(kind, "recipe" if "recipe" in kind else "event")
    if not page.kind and re.search(r"\bplay\b.{0,80}\bgame|\bgame\b.{0,80}\b(?:play|online|free)\b|\bbrowser game\b", f"{page.title}. {page.about} {' '.join(page.keywords)} {reader.title}", re.IGNORECASE):
        page.kind = "game"
    if urlsplit(address).path.strip("/") in ("", "news", "international", "en", "us", "uk") and page.kind == "article":
        page.kind, page.at = "", ""         # a front page
    return page


def read_page(address: str, raw: Callable[..., bytes]) -> Optional[Page]:
    clean = public(address)
    if not clean:
        return None
    body = raw(clean, most=4_000_000, timeout=10.0)
    head = body[:3000].lower()
    if b"<html" not in head and b"<!doctype html" not in head:
        return None
    found = re.search(rb"charset=[\"']?([\w-]+)", head)
    try:
        source = body.decode(found[1].decode() if found else "utf-8", "replace")
    except LookupError:
        source = body.decode("utf-8", "replace")
    page = understand(clean, source)
    return page if page.title else None
