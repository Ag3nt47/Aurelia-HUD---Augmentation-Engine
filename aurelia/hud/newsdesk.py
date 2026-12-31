"""The news on the HUD: today's headlines, and one story in depth.

"Open the news" brings up the headlines and the page. "Research this story further" gathers what other outlets write about
the story the reticle is on: who reports it, what happened when and where, what they differ on, what it has to do with the
other windows and with what was read before, and what may come next. What may come is always shown and said as such.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import TYPE_CHECKING, Optional
from urllib.parse import quote

from .. import quiet
from ..mind import articles, fetch, newsroom
from ..mind.articles import Article
from ..mind.scholar import BROWSERS, OWN_DEEDS
from ..mind.commands import Command
from ..mind.lookup import brief
from ..spatial.storyteller import Story

if TYPE_CHECKING:
    from .proof import Proof

log = logging.getLogger("aurelia.hud")
ORDERS = ("news", "story", "headline", "write_up")
FRONT = "https://news.google.com/home?hl=en-US&gl=US&ceid=US:en"
SEARCH = "https://news.google.com/search?q={}&hl=en-US&gl=US&ceid=US:en"
STORY = "news"
PATIENCE_S = 0.4                                #: how long a story waits for the names of the open windows, once it is ready
_NTH = {w: n for n, w in enumerate("first second third fourth fifth sixth seventh eighth".split(), 1)}
_KNOWN = {"announced": "Announced", "expected": "Expected", "estimate": "My estimate"}


def clean(text: str, most: int) -> str:
    """Printable and short enough for a cell."""
    return newsroom.cut("".join(c for c in text.replace("\xa0", " ") if c.isprintable()), most) or "–"


class NewsDesk:
    def __init__(self, proof: "Proof") -> None:
        self.proof, self.research, self.host = proof, proof.research, proof.host
        self.room = newsroom.Newsroom(self.research.scholar.lookup.raw)
        self.shown: list[newsroom.Report] = []      # the headlines on the screen, as they are numbered there
        self.topic = ""                             # what the person asked the news about
        self.last_at = 0.0
        self.last: Optional[newsroom.Briefing] = None
        self._turn = 0

    # -- in words
    def obey(self, order: Command) -> bool:
        if order.name == "headline":
            return self._open_one(order.text)
        if order.name == "write_up":
            return self._write_up()
        if not self.research.scholar.online:
            self.host.say("My research is off, so I cannot fetch the news. Say turn on research, and ask again.")
            return True
        if order.name == "news":
            found = re.search(r"\b(?:about|on|from|regarding) (?!(?:the|my|this) (?:screen|web|internet)\b)(.{2,80}?)[.?!\s]*$", order.text, re.IGNORECASE)
            topic = found[1].strip() if found else ""
            opens = bool(re.match(r"\W*(?:(?:please|can you|could you|now) )*(?:open|go to|pull up|bring up)\b", order.text, re.IGNORECASE))
            self._go(lambda: self.headlines(topic, opens))
        else:
            topic, article = order.text.strip(), None
            plain = bool(re.fullmatch(r"this|that|it", topic, re.IGNORECASE))
            if not topic or plain or re.fullmatch(r"(?:this|that|it|the)(?: news)?(?: (?:story|article|report|news))?", topic, re.IGNORECASE):
                topic, article = "", self._at_hand(near=plain)
                on = self.research.scholar.look
                if article is None and plain and on is not None and on.name:
                    return self.research.obey(Command("look_up", re.split(r" or |, ", on.name)[0]))     # "research this" on a car is about the car
                if article is None:
                    if self.host.talk.brain is not None and not re.search(r"\b(?:news|story|article|report)\b", order.text, re.IGNORECASE):
                        return False
                    self.host.say("Rest on the text of an article first, or tell me which story you mean.")
                    return True
            self.host.say(f"Looking at what others write about {topic or 'this'}.")
            self._go(lambda: self.in_depth(article, topic))
        return True

    def _go(self, work) -> None:
        self._turn += 1
        turn = self._turn
        self.host.reticle.set_state("think")
        self.host.sounds.play("scan")

        def run() -> None:
            try:
                work()
            except Exception as error:
                log.exception("The news could not be gathered")
                self.research.record.add("error", where="news", error=f"{type(error).__name__}: {error}")
                if turn == self._turn:
                    self.research._say.emit("I could not gather the news. I made a note of why.")
        quiet.start(threading.Thread(target=run, name="aurelia-news", daemon=True))

    # -- the headlines
    def headlines(self, topic: str = "", opens: bool = False) -> None:
        turn, began = self._turn, time.monotonic()
        if opens:
            self.host.guide._open([SEARCH.format(quote(topic)) if topic else FRONT])
        if topic:
            reports = self.room.about(newsroom.names_of(topic), topic, most=0)
        else:                                   # the first of each outlet, then the second: no outlet fills the list
            latest, lap = self.room.latest(), {}
            ranked = []
            for n, report in enumerate(latest):
                lap[report.outlet] = lap.get(report.outlet, 0) + 1
                ranked.append((lap[report.outlet], n, report))
            reports, told = [], []
            for _, _, report in sorted(ranked, key=lambda r: r[:2]):
                stems = newsroom._stems(report.article.title)
                if all(len(stems & other) < 3 for other in told):       # one story once, whoever tells it
                    reports.append(report)
                    told.append(stems)
        if turn != self._turn:
            return
        reports = reports[:8]
        if not reports and fetch.unreached(began):
            self.research._say.emit(fetch.cannot("fetch the news"))
            return
        if not reports:
            self.research._say.emit(f"I find no report on {topic} in the latest news." if topic else "The news did not answer.")
            return
        self.shown, self.topic = reports, topic
        story = Story(f"{STORY}-headlines", "The news", ttl_seconds=600)
        story.card("headlines", "table", clean(f"News on {topic}" if topic else "The news now", 110),
                   {"columns": ["No.", "Headline", "From"], "rows": [[n, clean(r.article.title, 150), clean(r.outlet, 40)] for n, r in enumerate(reports, 1)], "caption": "Say open the second story, or research one further."}, slot="primary_left")
        self.proof._show(story)
        self.research.record.add("headlines", topic=topic, titles=[r.article.title[:120] for r in reports])
        said = [f"{newsroom.cut(r.article.title, 130).rstrip('.')}, from {r.outlet}." for r in reports[:3]]
        self.research._say.emit(f"{'On ' + topic if topic else 'The news now'}. {' '.join(said)}"[:420])

    def _write_up(self) -> bool:
        """What she found on the story goes into the document in front, where the cursor is: with her hands, through her rules."""
        if self.last is None or not self.last.happenings:
            self.host.say("I have no story to write up yet. Ask me to research one first.")
            return True
        text = newsroom.report(self.last)
        self.host.say("Writing it up, with who says what.")
        self.host.by_hand("type", self.last.topic, do=lambda hand: self._typed(hand, text))
        return True

    @staticmethod
    def _typed(hand, text: str):
        seen = hand.see("screen", picture=False)
        if not seen.ok or seen.view is None:
            return seen
        return hand.type_text(seen.view.id, text, intent="the story written up where the cursor is, as the person said")

    def _open_one(self, text: str) -> bool:
        low = text.lower()
        n = next((n for word, n in _NTH.items() if re.search(rf"\b{word}\b", low)), 0) or next((int(d) for d in re.findall(r"\b\d{1,2}\b", low)), 0) or (len(self.shown) if "last" in low else 0)
        if not self.shown or not 1 <= n <= len(self.shown):
            if not self.shown and self.host.talk.brain is not None:
                return False
            self.host.say(f"There are {len(self.shown)} headlines. Which one?" if self.shown else "No headlines are up. Say open the news first.")
            return True
        report = self.shown[n - 1]
        if re.search(r"\b(?:research|further|depth|deeper|dig)\b", low):
            self._go(lambda: self.in_depth(None, "", report))
        else:
            self.host.guide._open([report.article.address])
            self.host.say(f"Opening {newsroom.cut(report.article.title, 90)}, from {report.outlet}.")
        return True

    # -- one story
    def _at_hand(self, near: bool = False) -> Optional[Article]:
        """The article the reticle is on, or was on last. Without its page, the text that is seen there. ``near`` takes only what is there now."""
        look = self.proof._on_article()
        if look is not None:
            return self.research.scholar.article_of(look.page)
        text = max((self.host.box.text if self.host.box is not None else "", self.host.attention.text if self.host.attention else ""), key=len)
        title = re.sub(r"(?: [-–—|] [^-–—|]+)+$", "", self.host.attention.subject) if self.host.attention else ""
        browsing = self.host.attention is not None and re.sub(r"\.exe$", "", self.host.attention.app.lower()) in BROWSERS
        if (len(text.split()) >= 60 or browsing and len(title.split()) >= 4) and len(newsroom.topic_of(Article(title if browsing else "", text=text))) >= 2:
            return Article(title or text[:80], "", "", "", text)
        read = [] if near else self.research.scholar.articles_read()
        return self.research.scholar.article_of(read[-1]) if read else None

    def in_depth(self, article: Optional[Article], topic: str = "", report: Optional[newsroom.Report] = None) -> None:
        turn, began = self._turn, time.monotonic()
        windows = self._open_windows()          # asked for now, while the reports are being read
        if report is not None:
            article = self.room._whole(report) or report.article
        found, alone = self.room.brief(article, topic), ""
        if report is not None and len(found.reports) < 2 and self.topic:
            # Only one newsroom has that story: what the person asked the news about is gone into, with that report in it.
            wider = self.room.brief(None, self.topic)
            if len(wider.reports) >= 2:
                found, alone = wider, f"Only {report.outlet} has that story so far. On {self.topic}, as a whole:"
        found.ties = self._ties(found, article, windows)
        if turn != self._turn:
            return
        if not found.reports and fetch.unreached(began):
            self.research._say.emit(fetch.cannot("read what others write about it"))
            return
        self.last, self.last_at = found, time.monotonic()
        self.research.record.add("story", topic=found.topic, names=found.names, outlets=found.outlets, read=sum(r.whole for r in found.reports), happenings=len(found.happenings), differ=[what for what, _ in found.differ],
                                 outlook=[[o.kind, o.chance, o.what[:160], o.rests] for o in found.outlook], ties=found.ties, ms=round((time.monotonic() - began) * 1000))
        for r in found.reports:                 # kept on the storyboard, so that later questions can go back to it
            if r.whole and r.article is not article:
                self.host.braid.add(r.article.title[:80], r.article.text[:600], kind="read", app=r.outlet)
        if len(found.reports) >= 2:
            self.proof._show(self.scene(found))
        for piece in articles.spoken(" ".join([alone, *newsroom.words(found)]).strip(), 300):
            self.research._say.emit(piece)

    def affects(self, text: str) -> bool:
        """"How does this affect the convoy?", after a story was gone into: the places of the story and of what may come,
        against the places in what the person read about the thing they name. Nothing is made up: where none meet, she says so."""
        asked = re.search(r"\b(?:affect|mean for|matter (?:to|for)|bear on|impact|change for|touch)\w*\s+(?:on\s+)?(?:the|my|our|this|that)?\s*([\w' -]{3,40}?)[\s.?!]*$", text, re.IGNORECASE)
        if asked is None or self.last is None or time.monotonic() - self.last_at > 900:
            return False
        word = asked[1].strip().lower()
        braid = self.host.braid
        with braid._lock:
            mine = [(t.name, " ".join(b.text for b in t.beads[-12:])) for t in braid.threads.values() if t.name != OWN_DEEDS and word in f"{t.name} {' '.join(b.text for b in t.beads[-12:])}".lower()]
        mine = [(name, body) for name, body in mine if not any(name[:60] == r.article.title[:60] for r in self.last.reports)]
        if not mine:
            return False
        from ..mind.places import find
        there = {p.name: p for _, body in mine for p in find(body, 12)}
        hit: dict[str, newsroom.Happening] = {}
        for place, _, happening in newsroom.pins(self.last, 40):
            near = next((name for name, p in there.items() if name == place.name or abs(p.lat - place.lat) < 0.35 and abs(p.lon - place.lon) < 0.5), None)
            if near and near not in hit:
                hit[near] = happening
        ahead = [o for o in self.last.outlook if any(re.search(rf"\b{re.escape(name[:7])}", o.what, re.IGNORECASE) for name in there)]
        source = brief(mine[0][0])
        if not hit and not ahead:
            self.host.say(f"Nothing in these reports is at a place that {source} names: {articles._list(list(there)[:4]) or 'it names none'}. So I see no effect on the {word} in them.")
            return True
        said = []
        if hit:
            newest = max(hit.values(), key=lambda h: h.day)
            said.append(f"{source} names {articles._list(list(hit)[:3])}, and the reports have {newest.kind.lower()}s there, the latest on {newsroom._said(newest.day)}, from {articles._list(newest.outlets[:2])}.")
        for o in ahead[:1]:
            said.append(f"{o.chance.capitalize()}, and not certain: {newsroom.cut(o.what, 140).rstrip('.')}. That rests on {o.rests}.")
        clear = [name for name in there if name not in hit and not any(re.search(rf"\b{re.escape(name[:7])}", o.what, re.IGNORECASE) for o in ahead)]
        if clear:
            said.append(f"Nothing in them about {articles._list(clear[:3])}.")
        self.research.record.add("affects", what=word, source=mine[0][0][:80], places=list(hit), ahead=[o.what[:120] for o in ahead[:2]], clear=clear[:4])
        for piece in articles.spoken(" ".join(said), 300):
            self.host.say(piece)
        return True

    def _open_windows(self):
        """Gives a way to ask for the open windows later. The helper that knows them takes seconds to start the first
        time, and a story does not wait for that: after ``PATIENCE_S`` it is told without them."""
        titles: list[str] = []
        done = threading.Event()

        def ask() -> None:
            try:
                titles.extend(w["title"] for w in self.host.operator.windows() if not w["private"])
            except Exception as error:          # no hands on this computer
                log.info("The windows are not known: %s", error)
            done.set()
        quiet.start(threading.Thread(target=ask, name="aurelia-windows", daemon=True))
        return lambda: list(titles) if done.wait(PATIENCE_S) else []

    def _ties(self, found: newsroom.Briefing, article: Optional[Article], windows) -> list[str]:
        """What the story has to do with the other open windows, and with what was read, planned or looked at."""
        whole = Article(found.topic, text=" ".join(r.article.whole[:4000] for r in found.reports[:6]))
        mine = {r.article.title[:80] for r in found.reports} | ({article.title[:80]} if article is not None else set())
        out = []
        for title in windows():
            if article is not None and articles._short(article.title)[:40].lower() in title.lower():
                continue
            both = [n for n in found.names[:6] if re.search(rf"\b{re.escape(n)}\b", title, re.IGNORECASE)]
            if both:
                out.append(f"Your open window {brief(title)}: it names {articles._list(both[:2])}")
        braid = self.host.braid
        with braid._lock:
            threads = [(brief(t.name), list(t.names)) for t in braid.threads.values() if t.name not in mine and t.name != OWN_DEEDS]
        seen = [n.name for n in self.research.scholar.knowledge.about(whole.text[:3000], 8) if n.sort not in ("page", "game", "")]
        return list(dict.fromkeys([*out, *articles.relate(whole, threads, seen)]))[:5]

    @staticmethod
    def scene(found: newsroom.Briefing) -> Story:
        story = Story(f"{STORY}-depth", clean(found.topic, 100), ttl_seconds=900)
        if found.happenings:
            told = found.happenings[-10:]
            story.timeline("when", "What happened when", [{"id": f"h{n}", "ts": f"{h.day.day} {h.day:%b}", "label": clean(f"{h.kind}: {h.said}", 150), **({"severity": "warning"} if h.kind in ("Attack", "Nature") else {})} for n, h in enumerate(told)], slot="primary_left")
        spots = newsroom.pins(found)
        if spots:
            story.map("where", "Where", [{"id": f"p{n}", "label": clean(said, 60), "lat": place.lat, "lon": place.lon, **({"severity": "warning"} if h.kind == "Attack" else {})} for n, (place, said, h) in enumerate(spots)],
                      region="The latest reported at each place", slot="secondary_right")
        if found.outlook:
            rows = [[clean(f"{_KNOWN[o.kind]}, {o.chance}: {o.rests if o.kind == 'estimate' else f'{articles._list(o.outlets[:2])}, {o.rests}'}", 110), clean(o.what, 155)] for o in found.outlook]
            story.card("next", "table", "What may come, none of it certain", {"columns": ["How it is known", "What may come"], "rows": rows,
                                                                              "caption": "My estimates count what was reported lately and carry it forward. They know nothing else, and can be wrong."}, slot="secondary_right")
        rows = [[f"Differs: {what}"[:60], clean("; ".join(f"{o}: {v}" for o, v in who.items()), 150)] for what, who in found.differ[:4]]
        rows += [[f"Agree: {what}"[:60], clean(f"{figure} ({articles._list(who[:3])})", 150)] for what, figure, who in found.agree[:3]]
        rows += [[f"Only {outlet}"[:60], clean(said, 150)] for outlet, said in found.alone[:2]]
        rows += [[clean(r.outlet, 40), clean(r.article.title, 150)] for r in found.reports[:8]]
        story.card("who", "table", f"{len(found.outlets)} outlets side by side", {"columns": ["Who", "What"], "rows": rows, "caption": "Word for word from the reports."}, slot="primary_left")
        if found.ties:
            story.card("ties", "steps", "What it has to do with yours", {"steps": [{"id": f"t{n}", "title": clean(tie, 110)} for n, tie in enumerate(found.ties[:5])]}, slot="secondary_right")
        return story
