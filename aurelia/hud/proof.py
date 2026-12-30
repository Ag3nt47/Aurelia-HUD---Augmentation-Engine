"""Six ways to get to the bottom of a picture, on stills and in a playing video: where else it appears, whether it was
changed, where it was taken, what is different beside another one, where each fact comes from, and "that is wrong".

A picture leaves this computer only when a person says so, each time. Everything else is worked out here.
"""

from __future__ import annotations

import base64
import html
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices

from ..mind import eyes as sight
from ..mind import articles, case, document, evidence, scenes
from ..mind.commands import Command
from ..mind.dive import OUTSIDE
from ..mind.eyes import PEOPLE as PERSONS
from ..mind.lookup import brief
from ..mind.origins import origin, table
from ..mind.places import country_name
from ..mind.scholar import Look, _an
from ..mind.sureness import doubt, with_doubt
from ..sense.snap import distance
from ..spatial.paths import data_dir
from ..spatial.storyteller import Story
from .newsdesk import ORDERS as NEWS
from .newsdesk import NewsDesk
from .whereabouts import Whereabouts
from .earth import ORDERS as EARTH, Earth

if TYPE_CHECKING:
    from .research import Research

log = logging.getLogger("aurelia.hud")
STORY = "aurelia-proof"
#: Where a picture can be looked for on the web: the address, the field it goes in, and what else is asked along with it.
SEARCHES = {
    "google": ("Google Lens", "https://lens.google.com/v3/upload?hl=en&ep=ccm&st={ms}", "encoded_image", {}),
    "bing": ("Bing", "https://www.bing.com/images/search?view=detailv2&iss=sbiupload&FORM=SBIIDP&sbisrc=ImgPicker&idpbck=1", "", {"cbir": "sbi", "imageBin": "{base64}"}),
    "tineye": ("TinEye", "https://tineye.com/search", "image", {}),
}
ORDERS = ("globe", "globe_about", "globe_consilium", "globe_stop", "where_else", "is_it_real", "where_taken", "how_know", "side_by_side", "what_changed", "sources", "wrong", "was_right", "articles", "relates", "case", "document", "news", "write_up", "story", "headline")
FRAMES = 6                                      # so many pictures of a video are checked and compared


@dataclass
class Subject:
    """What an order is about: a picture, or one thing in a playing video."""

    name: str
    picture: Any
    look: Optional[Look] = None
    more: list = field(default_factory=list)    # further pictures of the same, from a video
    video: bool = False
    number: Optional[int] = None                # of the thing in the video


def first(name: str) -> str:
    return re.split(r" or |, ", name)[0]


def _jpeg(picture: Any, longest: int = 1000, quality: int = 86) -> bytes:
    import cv2
    ratio = min(1.0, longest / max(picture.shape[:2]))
    small = cv2.resize(picture, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA) if ratio < 1 else picture
    return cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()


def _short(title: str) -> str:
    return re.sub(r"\s*\(.*?\)|\.\w{3,4}$", "", title)[:80]


def _uri(data: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(data).decode()


def _region(key: str, label: str, box: tuple, size: tuple[int, int], severity: str) -> dict:
    """A place in a picture, as shares of it."""
    x, y, w, h = box
    left, top = min(0.99, max(0.0, x / size[0])), min(0.99, max(0.0, y / size[1]))
    return {"id": key, "label": label, "x": left, "y": top, "w": max(0.01, min(1 - left, w / size[0])), "h": max(0.01, min(1 - top, h / size[1])), "severity": severity}


def beside(a: Any, b: Any, longest: int = 760) -> tuple[Any, tuple[float, float, float], tuple[float, float, float], tuple[int, int]]:
    """The two on one sheet, wide ones one above the other: the sheet, how each got there (its size, left, top), and how large the sheet is."""
    import cv2
    import numpy as np
    stacked = a.shape[1] / a.shape[0] + b.shape[1] / b.shape[0] > 2.3
    ways, put, along = [], [], 0
    for picture in (a, b):
        ratio = longest / picture.shape[1] if stacked else longest / 1.5 / picture.shape[0]
        put.append(cv2.resize(picture, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA if ratio < 1 else cv2.INTER_CUBIC))
        ways.append((ratio, 0, along) if stacked else (ratio, along, 0))
        along += (put[-1].shape[0] if stacked else put[-1].shape[1]) + 12
    across = min(p.shape[1 if stacked else 0] for p in put)
    put = [p[:, :across] if stacked else p[:across] for p in put]
    gap = np.full((12, across, 3) if stacked else (across, 12, 3), (24, 18, 10), np.uint8)
    sheet = (np.vstack if stacked else np.hstack)([put[0], gap, put[1]])
    return sheet, ways[0], ways[1], (sheet.shape[1], sheet.shape[0])


def sending_page(picture: bytes, where: str) -> str:
    """A page that hands the picture to one search, from the person's own browser: nothing goes by way of anybody else."""
    called, address, name, more = SEARCHES[where]
    data = base64.b64encode(picture).decode()
    hidden = "".join(f'<input type="hidden" name="{html.escape(k)}" value="{data if v == "{base64}" else html.escape(v)}">' for k, v in more.items())
    put = f"""const raw=atob("{data}"),bytes=new Uint8Array(raw.length);for(let i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i);
const all=new DataTransfer();all.items.add(new File([bytes],"picture.jpg",{{type:"image/jpeg"}}));document.getElementById("f").files=all.files;""" if name else ""
    file = f'<input type="file" id="f" name="{name}" hidden>' if name else ""
    return f"""<!doctype html><meta charset="utf-8"><title>Searching {called}</title>
<body style="background:#0a1218;color:#9fe8f5;font:16px system-ui;padding:3em">Handing the picture to {called}…
<form id="go" method="post" enctype="multipart/form-data" action="{html.escape(address.format(ms=int(time.time() * 1000)))}">{file}{hidden}</form>
<script>{put}document.getElementById("go").submit();</script>"""


def _plain(value: str) -> str:
    """As it is said: without "by the look of it" twice in one sentence."""
    return value.replace(", by the look of it", "")


class Proof(QObject):
    _open_file = Signal(str)
    _evidence = Signal(object)                  # what a step goes by, marked on the picture: [(rect on the screen, its number)]

    def __init__(self, research: "Research") -> None:
        super().__init__(research)
        self.research, self.host = research, research.host
        self.scenes = scenes.Scenes()
        self.whereabouts = Whereabouts(self)
        self.earth = Earth(self)
        self._marked: list = []
        self._evidence.connect(self._mark)
        self.desk = NewsDesk(self)
        self._held: Optional[bytes] = None      # the picture a search was offered for
        self._held_name = ""
        self._over = ""
        self._up = ""                           # the story of the last answer
        self._case_told: tuple = ((), -1e9)     # the case as she last went through it aloud, and when
        self._links: dict[str, tuple[str, str]] = {}
        self._open_file.connect(lambda path: QDesktopServices.openUrl(QUrl.fromLocalFile(path)))

    # -- what is meant
    def subject(self, of: Any = None) -> Optional[Subject]:
        """What the reticle is on, or was a moment ago. In a playing video the one locked on to, else the picture there now.
        `of` is the look whose window a button was pressed in: by then the reticle is on the button."""
        research = self.research
        if research.follower.on:
            picture, views, track = research.follower.views()
            if picture is not None:
                look = next((l for l in (research.scholar.standing,) if l is not None and track is not None and l.track == track.number), None)
                if track is not None and views:
                    return Subject(look.name if look else research.follower.words(track), views[0], look, views[1:], True, track.number)
                now = research.scholar.look
                return Subject("this video", picture, now if now and now.moving else None, [], True)
        look, standing = of or research.scholar.look or research.scholar.standing, research.scholar.standing
        if look is None:
            return None
        if (look.whole or look).picture is None and standing is not None and distance(standing.target.rect, *look.target.centre) == 0:
            look = standing                     # on a speck within the picture that was looked at
        if look.detail is not None and look.detail.crop is not None:
            return Subject(look.name, look.detail.crop, look)
        look = look.whole or look
        if look.picture is None:
            return None
        sharp = research.scholar.diver.sharp(look) if research.scholar.diver is not None and look is research.scholar.look and not look.moving else None
        return Subject(look.name or "this picture", sharp.picture if sharp is not None else look.picture, look)

    def _whole(self, subject: Subject) -> Subject:
        """The photo that the thing pointed at is in."""
        look, diver = subject.look, self.research.scholar.diver
        whole = look.whole if look is not None and look.detail is not None else None
        if whole is None or whole.picture is None or subject.number is not None:
            return subject
        sharp = diver.sharp(whole) if diver is not None and not whole.moving else None
        return Subject(whole.name or "this picture", sharp.picture if sharp is not None else whole.picture, whole)

    def _show(self, story: Story) -> None:
        """One answer at a time: the last one makes room."""
        self._up, before = story.id, self._up
        if before and before != story.id:
            self.host._back.emit(before)
        self._over = self._under()
        self.host._scene.emit(story.build())

    def _mark(self, marks: list) -> None:
        """Numbered boxes on the picture, each around something a step of her reasoning goes by. The last ones make room."""
        for old in self._marked:
            self.host.marks.drop(old)
        self._marked = [self.host.marks.add("box", rect, text=text, severity="info", seconds=60) for rect, text in marks]

    def _under(self) -> str:
        there = self.host.beneath
        return there.window if there is not None else ""

    def moved(self) -> None:
        """Another window is there now: the answer was about the last one."""
        if self._up and self._over and (now := self._under()) and now != self._over:
            self.leave()

    def leave(self) -> None:
        """On to something else: the answer about the last picture goes, unless somebody took hold of it."""
        story = self.host.manager.stories.get(self._up)
        if story is not None and story.state == "open" and not any(f.by_hand for f in story.frames.values()) and self.host.manager._focus.get("lock", ("",))[0] != self._up:
            self.host._back.emit(self._up)
        self._up = ""
        self._mark([])

    def frames(self, subject: Subject) -> list:
        """More pictures of a playing video, a moment apart. Runs off the drawing thread."""
        if not subject.video or subject.more:
            return subject.more
        out = []
        for _ in range(FRAMES - 1):
            time.sleep(0.45)
            picture, _, _ = self.research.follower.views()
            if picture is not None:
                out.append(picture)
        return out

    # -- in words
    def obey(self, order: Command, of: Any = None) -> bool:
        name, text = order.name, order.text.strip()
        if name == "sources":
            return self.sources()
        if name == "how_know":
            return self.whereabouts.why()       # of anything else the talk knows better
        if name in EARTH:
            return self.earth.obey(order)
        if name == "wrong":
            return self.wrong()
        if name == "was_right":
            return self.was_right()
        if name in NEWS:
            return self.desk.obey(order)
        if name == "articles":
            return self.articles()
        if name == "relates":
            return self.desk.affects(text) or self.relates()
        if name == "case":
            return self.case(guilt=bool(re.match(r"who\b", text, re.IGNORECASE)))
        if name == "document":
            return self.document()
        subject = self.subject(of)
        if name == "side_by_side":
            if self._on_article() and re.search(r"\b(?:last|previous|other|first|before|earlier) ?(?:one|article|story|report|page)?[?.!\s]*$", text, re.IGNORECASE):
                return self.articles()
            return self.side_by_side(subject, text)
        if subject is None:
            self.host.say("Rest on a picture first.")
            return True
        if name != "where_else":                # where it was taken and whether it was changed are about the photo, not the patch of water pointed at
            subject = self._whole(subject)
        work = {"where_else": self.where_else, "is_it_real": self.is_it_real, "where_taken": self.where_taken, "what_changed": self.what_changed}[name]
        if name == "where_else" and re.search(r"\b(google|lens|bing|tineye|web|internet|online)\b", text, re.IGNORECASE):
            where = next((k for k in SEARCHES if k in text.lower()), "google")
            self.research._on_scholar(lambda: self._send(subject, where, ask=True))
            return True
        self.host.reticle.set_state("think")
        self.host.sounds.play("scan")
        self.research._told.emit("examining", subject.look)      # until _done
        self.research._on_scholar(lambda: work(subject))
        return True

    def pressed(self, action: str) -> None:
        if action == "globe":
            self.research._on_scholar(self.earth.show)
            return
        if action in SEARCHES and self._held:
            picture, name = self._held, self._held_name
            self.research._on_scholar(lambda: self._hand_over(picture, name, action))       # the button says that it sends the picture
        elif action in self._links:
            self.host.guide._open([self._links[action][1]])

    # -- 1: where else it appears
    def where_else(self, subject: Subject) -> None:
        """First what can be found without giving the picture away: copies of it among the open pictures of that name."""
        said, look = self.research._say.emit, subject.look
        self._held, self._held_name = _jpeg(subject.picture, 1200, 90), subject.name
        twins: list[dict] = []
        named = look is not None and look.name and look.sure != "no" and first(look.name).lower() not in PERSONS
        if named and self.research.scholar.online:
            for one in self.research.scholar.lookup.open_pictures(first(look.name), look.sort, 40):
                if evidence.same_picture(subject.picture, one["picture"]):
                    twins.append(one)
        self.research.record.add("searched", what="copies", name=subject.name, found=[t["title"] for t in twins], of=look.record if look else "")
        story = Story(f"{STORY}-else", "Where else it appears", ttl_seconds=300)
        self._links = {}
        if twins:
            best = twins[0]
            rows = {"Called": best["title"], **({"By": best["by"]} if best["by"] else {}), **({"Taken": best["when"]} if best["when"] else {}), **({"Licence": best["licence"]} if best["licence"] else {}), "Copies": f"{len(twins)} on Wikimedia Commons"}
            story.card("found", "image_canvas", "The same picture", {"alt": best["title"][:110], "image": _uri(_jpeg(best["picture"], 700)), "caption": "Found on Wikimedia Commons. Your picture was not sent anywhere.", "regions": []}, slot="primary_left")
            story.entity("whose", best["title"][:110], "generic", best["title"][:110], rows, subtitle="The same photo, not just the same thing", slot="secondary_right")
            self._links["page"] = ("Open its page", best["page"])
        else:
            story.entity("whose", "Not among the open pictures", "generic", subject.name[:110], {"Looked through": "Wikimedia Commons" if named else "nothing yet: I cannot name it", "Sent": "nothing"}, slot="secondary_right")
        story.actions("web", "Search the web with it (sends the picture)", {**{k: v[0] for k, v in self._links.items()}, **{k: f"Send to {v[0]}" for k, v in SEARCHES.items()}})
        self._show(story)
        if twins:
            said(f"I found the same photo on Wikimedia Commons: {_short(twins[0]['title'])}" + (f", by {twins[0]['by']}" if twins[0]["by"] else "") + ".")
        else:
            said("It is not among the open pictures I can look through. I can search the web with it, if you let me send it.")
        self._done()

    def _send(self, subject: Subject, where: str, ask: bool = False) -> None:
        picture = _jpeg(subject.picture, 1200, 90)
        called = SEARCHES[where][0]
        if ask and not self.research._allow(called, f"Send this picture ({subject.name}, {len(picture) // 1024} KB) to {called}, to find where else it appears."):
            self.research._say.emit("Then it stays here.")
            return
        self._hand_over(picture, subject.name, where)

    def _hand_over(self, picture: bytes, name: str, where: str) -> None:
        path = data_dir() / "send.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(sending_page(picture, where), encoding="utf-8")
        self.research.record.add("sent", what="picture", to=SEARCHES[where][0], name=name, bytes=len(picture))
        self._open_file.emit(str(path))
        self.research._say.emit(f"I am giving the picture to {SEARCHES[where][0]}.")
        threading.Timer(60.0, lambda: path.unlink(missing_ok=True)).start()     # it is not kept

    # -- 2: was it changed
    def is_it_real(self, subject: Subject) -> None:
        import numpy as np
        eyes, look, picture = self.research.eyes, subject.look, subject.picture
        others = self.frames(subject)
        twice = evidence.copied(picture)
        rows, says, bad = [], [], False
        height, width = picture.shape[:2]
        if twice:
            bad = True
            rows.append(["A piece is in it twice", f"{len(twice)} found", "strong: marked in the picture"])
            says.append("A piece of it stands there twice, down to the grain. I marked both." if len(twice) == 1 else f"{len(twice)} pieces of it stand there twice. I marked them.")
        else:
            rows.append(["A piece is in it twice", "none found", "weak: there are other ways to change a picture"])
        chance, spread = None, 0
        if sight.ready() and evidence.can_tell():
            chances = [evidence.made(eyes.numbers(p)) for p in [picture, *others]]
            chance, spread = round(float(np.median(chances))), evidence.jumps(chances)
            rows.append(["Looks made by an AI", ("yes" if chance >= 80 else (doubt(chance) or "perhaps") if chance > 35 else "no") + (f", over {len(chances)} pictures of the video" if len(chances) > 1 else ""), evidence.weight(chance)])
            if len(chances) > 1:
                rows.append(["The same all along", "yes" if spread < 35 else f"no: from {min(chances)} to {max(chances)} %", "weak" if spread < 35 else "medium: a fake often slips"])
            bad = bad or chance >= 80
        tells = (look.file if look else {}) or {}
        for label in ("Made by AI", "Changed with", "Software", "Careful"):
            if tells.get(label):
                rows.append([label, tells[label][:110], "what the file says, not what I see"])
        self.research.record.add("checked", name=subject.name, copied=[[t.first, t.second, t.alike] for t in twice], made=chance, spread=spread, frames=1 + len(others), of=look.record if look else "")
        story = Story(f"{STORY}-real", "Is it real?", ttl_seconds=300)
        marks = [_region(f"a{n}{side}", f"{n + 1}{'' if side == 'x' else ' again'}", box, (width, height), "critical") for n, t in enumerate(twice) for side, box in (("x", t.first), ("y", t.second))]
        story.card("checked", "image_canvas", "What I checked", {"alt": subject.name[:110], "image": _uri(_jpeg(picture)), "caption": "Marked: what stands in it twice" if twice else "Nothing to mark", "regions": marks}, slot="primary_left", severity="critical" if bad else "info")
        story.card("signs", "table", "Signs of editing", {"columns": ["Sign", "What I see", "How much it tells"], "rows": rows, "caption": "Signs, not proof. Finding nothing means only that."}, slot="secondary_right")
        self._show(story)
        if chance is not None and chance >= 80:
            says.append("It looks made by an AI.")
        elif chance is not None and not twice:
            says.append("I see no sign that it was changed, and none that an AI made it." if chance <= 35 else "I cannot settle it. By the look of it, an AI may have made it" + (f": {chance} percent." if doubt(chance) else "."))
        elif not twice:
            says.append("I see no sign that a piece was copied within it. That is all I can check.")
        self.research._say.emit(" ".join(says) + (" That is a sign, not a proof." if bad else ""))
        self.host._sounding.emit("warning" if bad else "done")
        self._done()

    # -- 3: where it was taken
    def where_taken(self, subject: Subject) -> None:
        research, look = self.research, subject.look
        eyes, lookup = research.eyes, research.scholar.lookup
        if not sight.ready():
            research._say.emit("I need my eyes for that. I am getting them.")
            return
        pictures = [subject.picture] if subject.number is None else []
        if subject.number is not None:          # the street, and not the car in it
            now, _, _ = research.follower.views()
            pictures = [now] if now is not None else [subject.picture]
        if subject.video:
            pictures += [p for p in self.frames(Subject("", pictures[0], video=True)) if p is not None]
        if look is not None and look.about == "map":
            research._say.emit(f"This is a map. The middle of it is at {look.spot[0]:.3f}, {look.spot[1]:.3f}: {look.name}.")
            self._done()
            return
        numbers = [eyes.numbers(p) for p in pictures]
        seen = eyes.judge(numbers[0])
        setting = eyes.notice(numbers[0], "setting", least=1.5).get("setting", "")
        no = scenes.may_place(look.sort if look else "", (look.name if look else "") or (seen.best.name if seen.best else ""), setting, 0)
        if no:
            research._say.emit(no)
            self._done()
            return
        found = None
        if look is not None and look.sort == "place" and look.sure == "sure" or seen.best is not None and seen.best.sort == "place" and seen.sure == "sure":
            name, chance = (first(look.name), look.chance) if look is not None and look.sort == "place" else (seen.best.name, seen.chance)
            about = look.found if look is not None and look.sort == "place" and look.found else lookup.about(name, "place", news=False) if research.scholar.online else None
            found = scenes.Scenes.landmark(name, chance or 90, about.spots if about else ())
        if found is None and self.whereabouts.tell(subject, pictures, (look.name if look else "") or (seen.best.name if seen.best else ""), setting):
            self._done()
            return
        if found is None:
            words = []
            if research.abilities.has("reader"):
                words = [w.text for p in pictures[:3] for w in research.nets.writing(p, 0.75)]
            found = self.scenes.lands(numbers, words)
        if found.spot is not None:              # a landmark: said at once, and then from where it was seen
            research._say.emit(scenes.sentence(found) + self._read_of(country_name(found.spot.country)))
            self.whereabouts.landmark(found.best[0], found.spot, found.best[1], subject, pictures[0])
            self._done()
            return
        name, chance = found.best
        research.record.add("placed", name=name, chance=chance, guesses=found.guesses, clues=found.clues, frames=found.looks, of=look.record if look else "")
        story = Story(f"{STORY}-where", "Where it was taken", ttl_seconds=300)
        rows = [[n, doubt(c) or "most likely"] for n, c in found.guesses] or [["Anywhere", "–"]]
        caption = "; ".join(f"{k.lower()}: {v}" for k, v in found.clues[:4]) or f"By how it looks{f', {found.looks} pictures of the video' if found.looks > 1 else ''}"
        if setting in OUTSIDE:
            caption += f"; {setting}"
        story.card("guess", "table", "Where it was taken", {"columns": ["Perhaps", "How likely"], "rows": rows, "caption": caption[:240]}, slot="secondary_right")
        pins = self._pins(found)
        if pins:
            story.card("map", "map_pin", "On the map", {"pins": pins, "region": ""}, slot="primary_left")
        self._show(story)
        research._say.emit(scenes.sentence(found) + self._read_of(name))
        if look is not None and chance >= 50 and look.about == "picture":
            look.deeper["Place"] = with_doubt(name, chance, ", ")
        self.host._sounding.emit("found" if chance >= scenes.LEAST else "fail")
        self._done()

    def _read_of(self, name: str) -> str:
        """What the person read about is in the same country: their trip, for one."""
        from ..mind.places import country_name
        atlas = self.host.guide.foresight.atlas
        near = next((s for held in list(atlas.seen.values()) for s in held if name in (country_name(s.place.country), s.place.name)), None)
        return f" {near.place.name}, in {brief(near.subject)}, is in {name} too." if near else ""

    @staticmethod
    def _pins(found: scenes.Whereabouts) -> list[dict]:
        from ..mind.places import heart_of
        if found.spot is not None:
            return [{"id": "p0", "label": found.spot.name[:60], "lat": found.spot.lat, "lon": found.spot.lon, "severity": "info"}]
        out = []
        for n, (name, chance) in enumerate(found.guesses[:3]):
            if (spot := heart_of(name)) is not None:
                out.append({"id": f"p{n}", "label": with_doubt(name, chance, " "), "lat": spot.lat, "lon": spot.lon, "severity": "info" if n == 0 else "neutral"})
        return out

    # -- 4: beside another one
    def side_by_side(self, subject: Optional[Subject], text: str) -> bool:
        """With the one before, or with a thing that is named."""
        research = self.research
        if subject is None and not research.scholar._dived:
            if self.host.talk.brain is not None:
                return False
            self.host.say("I have looked at no picture yet that I could lay beside another. Rest on one, then on the other, and ask again.")
            return True
        named = re.sub(r"^(?:the |an? )", "", text.strip(" .?!"), flags=re.IGNORECASE)
        vague = not named or re.match(r"(?:compare|put|lay|hold|side by side)\b", named, re.IGNORECASE) is not None or re.fullmatch(r"(?:(?:last|previous|first|other|one|before|earlier|thing|picture|photo|image|that|i looked at|we saw|saw|listing|for sale) ?)+", named, re.IGNORECASE) is not None
        other: Optional[Subject] = None
        if vague:
            here = subject.look if subject else None
            now = (here.whole or here) if here is not None else None
            earlier = [l for l in [*reversed(research.scholar._dived), *self._were()] if l is not here and l.picture is not None and l.name and l.detail is None
                       and (now is None or l.record != now.record and not self._one_photo(l, now))]
            before = next((l for l in earlier if l.found is not None or l.settled), earlier[0] if earlier else None)     # one that was looked at, rather than passed by
            if before is None:
                words = self._texts()
                if words:
                    self._two_texts(*words)
                    return True
                self.host.say("There is nothing before this to lay beside it. Rest on the other one first.")
                return True
            other = Subject(before.name, before.picture, before)
            if here is not None and here.detail is not None and here.whole is not None and here.whole.picture is not None:
                subject = Subject(here.whole.name or "this picture", here.whole.picture, here.whole)      # photo with photo, and not one door handle with a car
        if subject is None:
            return False
        self.host.reticle.set_state("think")
        self.host.sounds.play("scan")
        self.research._told.emit("examining", subject.look)      # until _done
        research._on_scholar(lambda: self._compare(subject, other, named))
        return True

    # -- two articles
    def _on_article(self) -> Optional[Look]:
        scholar = self.research.scholar
        return next((l for l in (scholar.look, scholar.standing) if l is not None and l.page is not None and l.page.kind == "article"), None)

    def articles(self) -> bool:
        """The article under the reticle beside the one read before on the same story, or else beside the last one."""
        scholar = self.research.scholar
        read, look = scholar.articles_read(), self._on_article()
        if len(read) < 2:
            self.host.say("I have read no article yet. Rest on the text of one, then of another, and ask again." if not read else "I have read one article so far. Open another, rest on its text, and ask again.")
            return True
        page = look.page if look is not None else read[-1]
        both = look.beside if look is not None and look.beside is not None else scholar.beside(page, any_story=True)
        if both is None:
            self.host.say("I have nothing to lay beside this article.")
            return True
        ties = scholar.relations(look) if look is not None else []
        story = Story(f"{STORY}-beside", "Side by side", ttl_seconds=300)
        one, two = (both.one.site or "This one")[:40], (both.two.site or "The other")[:40]
        if one == two:
            one, two = f"{one}, this one"[:40], f"{two}, before"[:40]
        story.card("articles", "table", f"{articles._short(both.one.title)[:52]} | {articles._short(both.two.title)[:52]}", {"columns": ["What", one, two], "rows": both.rows()[:14], "caption": "From both articles, word for word. What only one says is not thereby wrong."},
                   slot="primary_left")
        if ties:
            story.card("ties", "steps", "What it has to do with yours", {"steps": [{"id": f"t{n}", "title": tie[:110]} for n, tie in enumerate(ties[:5])]}, slot="secondary_right")
        self._show(story)
        scholar.record.add("laid beside", one=both.one.address.split("?")[0], two=both.two.address.split("?")[0], alike=both.alike, differ=[list(d) for d in both.differ[:5]], agree=[list(a) for a in both.agree[:5]], asked=True)
        for piece in articles.spoken(both.words())[:3]:
            self.host.say(piece)
        if ties:
            self.host.say(f"And it touches something of yours: {ties[0]}."[:300])
        return True

    def document(self) -> bool:
        """The document the reticle is on, read through: how it is built, what it names, its figures, and what is open."""
        from ..sense import files
        host, look = self.host, self.research.scholar.look
        target, attention = (look.target if look else None), host.attention
        name, text, exact = (attention.subject if attention else ""), "", False
        label = target.label if target is not None and target.kind in ("control", "link") else ""
        named = files.NAME.search(label) or files.NAME.search(name or "")
        if named and Path(named.group()).suffix.lower() in document.READS and not self.research.scholar.eyes_only:
            path = files.find(label, target.window if target else "", look.address if look else "")
            if path is not None:
                text = document.text_of(path)
                name, exact = (name or path.name), bool(text.strip())
        shown = max(((host.box.text if host.box is not None else ""), (attention.text if attention else "")), key=len)
        if len(shown) > len(text) * 0.9 and not exact:
            text = shown
        if len(text.split()) < 12:
            host.say("Rest on the document first, or on its file. I read what is there." if not text.strip() else "There is too little text there to go through.")
            return True
        found = document.analyse(text, brief(re.sub(r" [-–—|] [^-–—|]+$", "", name)) if name else "")
        crossings = host.braid.add(name or "A document", found.first, kind="read", app=attention.app if attention else "", more=text, exact=exact)
        self.research.record.add("document", name=name, words=found.words, outline=found.outline[:12], open=found.open[:8], figures=found.figures[:8])
        story = Story(f"{STORY}-document", "The document", ttl_seconds=600)
        story.card("read", "table", (name or "This document")[:110], {"columns": ["What", "In it"], "rows": [[a or "–", b] for a, b in found.rows()], "caption": "Read from the text, word for word. Nothing is added."}, slot="primary_left")
        if found.open:
            story.card("open", "steps", "Still open in it", {"steps": [{"id": f"o{n}", "title": line[:160]} for n, line in enumerate(found.open[:8])]}, slot="secondary_right")
        self._show(story)
        for line in found.say():
            host.say(line[:300])
        for crossing in crossings[:2]:
            host.say(host.braid.say(crossing)[:300])
        return True

    def case(self, guilt: bool = False) -> bool:
        """Who was where and when, from all that was read, and what does not fit together. It names no culprit: asked
        who did it, she says so first, and then what she would look at."""
        braid, scholar = self.host.braid, self.research.scholar
        with braid._lock:
            sources = [(brief(name), text) for name, text in braid.texts.items()]
        sources += [(page.site or brief(page.title), f"{page.title}\n{page.text}") for page in scholar._read.values() if page is not None and getattr(page, "text", "")]
        found = case.build(sources)
        scholar.record.add("case", sources=[name for name, _ in sources][:12], moments=len(found.events), clashes=[[c.kind, c.text] for c in found.clashes[:8]], window=list(found.window) if found.window else None)
        if not found.events:
            self.host.say(found.words()[0])
            return True
        story = Story(f"{STORY}-case", "The case", ttl_seconds=600)
        story.timeline("timeline", "Who was where, and when", found.timeline(), slot="primary_left")
        if found.clashes:
            story.card("clashes", "table", "What does not fit", {"columns": ["About", "What does not fit"], "rows": [[c.who[:60] or "–", c.text[:200]] for c in found.clashes[:8]], "caption": "A record can be wrong, and so can a memory. This is where to look, and no proof."},
                       slot="secondary_right", severity="warning")
        if found.window and found.during:
            story.card("during", "table", f"Between {case.clock(found.window[0])} and {case.clock(found.window[1])}", {"columns": ["Who", "What places them"], "rows": [[who[:60], what[:200]] for who, what in found.during[:10]]}, slot="secondary_right")
        self._show(story)
        words, heard = found.words(), time.monotonic() - self._case_told[1] < 180 and self._case_told[0] == found.words()
        if guilt:
            self.host.say("That I cannot tell you, and I will not guess. Papers show what does not fit. They do not show who did it.")
            if heard:                               # she has just gone through it: where she would look is enough
                self.host.say(" ".join(words[-2:])[:300] if len(words) > 2 else "What does not fit is on the card.")
                return True
        self._case_told = (words, time.monotonic())
        for line in words[1 if guilt else 0:]:
            self.host.say(line[:300])
        return True

    def relates(self) -> bool:
        """What this has to do with what else was read, planned or looked at."""
        scholar = self.research.scholar
        look = next((l for l in (scholar.look, scholar.standing) if l is not None and l.name), None)
        if look is None:
            if self.host.talk.brain is not None:
                return False
            self.host.say("Rest on what you mean first: then I say what it has to do with the rest.")
            return True
        ties = scholar.relations(look)
        if not ties:
            if self.host.talk.brain is not None:
                return False
            self.host.say(f"I see nothing yet that ties {first(look.name)[:60]} to what you read or looked at before.")
            return True
        story = Story(f"{STORY}-ties", "How it hangs together", ttl_seconds=300)
        story.card("ties", "steps", f"{articles._short(look.name)[:70]} and what you looked at"[:110], {"steps": [{"id": f"t{n}", "title": tie[:110]} for n, tie in enumerate(ties[:5])]}, slot="secondary_right")
        self._show(story)
        self.host.say(f"{'It touches' if len(ties) == 1 else f'It touches {len(ties)} things of yours. First'}: {ties[0]}."[:300])
        return True

    @staticmethod
    def _one_photo(one: Look, two: Look) -> bool:
        """The same photo in the same place, looked at once more: that is not "the last one"."""
        import cv2
        import numpy as np
        if one.picture is None or two.picture is None or max(abs(a - b) for a, b in zip(one.target.rect, two.target.rect)) > 25:
            return False
        small = [cv2.resize(cv2.cvtColor(p[..., :3], cv2.COLOR_BGR2GRAY), (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32) for p in (one.picture, two.picture)]
        if float(np.median(np.abs(small[0] - small[1]))) > 3:
            return False
        apart = evidence.differences(one.picture, two.picture)          # one that was edited is another one
        return apart.same and not apart.first

    def _were(self) -> list[Look]:
        standing = self.research.scholar.standing
        return [standing] if standing is not None else []

    def _compare(self, one: Subject, two: Optional[Subject], named: str) -> None:
        research = self.research
        if two is None:
            found = research.scholar.lookup.about(named, "", news=False) if research.scholar.online else None
            pictures = research.scholar.lookup.open_pictures(named, "", 3) if research.scholar.online else []
            if not pictures:
                research._say.emit(f"I found no picture of {named} to lay beside it.")
                self._done()
                return
            two = Subject(found.title or named if found else named, pictures[0]["picture"])
            two.look = Look(one.look.target if one.look else None, ("asked", named), 0.0, name=two.name, found=found, rows=dict(found.facts) if found else {}, about="picture")     # type: ignore[arg-type]
        apart = evidence.differences(one.picture, two.picture)
        sheet, a, b, size = beside(one.picture, two.picture)
        story = Story(f"{STORY}-beside", "Side by side", ttl_seconds=300)
        marks = [_region(f"{side}{n}", str(n + 1), (box[0] * way[0] + way[1], box[1] * way[0] + way[2], box[2] * way[0], box[3] * way[0]), size, "warning") for side, way, boxes in (("a", a, apart.first), ("b", b, apart.second)) for n, box in enumerate(boxes)]
        alike = self._alike(one, two)
        if apart.same and 0 < alike < 40:
            apart = evidence.Compared(False)            # some spots fit by chance, but nobody would take these for one scene
            marks = []
        names = (first(one.name)[:34] or "This one", first(two.name)[:34] or "The other")
        caption = f"{len(apart.first)} places differ, marked in both" if apart.first else "The same scene: nothing differs" if apart.same else f"Two different pictures, {alike}% alike" if alike else "Two different pictures"
        story.card("both", "image_canvas", f"{names[0]} | {names[1]}"[:110], {"alt": f"{names[0]} beside {names[1]}"[:110], "image": _uri(_jpeg(sheet, 1500)), "caption": caption, "regions": marks[:24]}, slot="primary_left")
        rows = evidence.rows_apart(self._facts(one), self._facts(two), ("How sure", "Tip", "In short"))
        if rows:
            other = names[1] if names[1] != names[0] else f"{names[1]} (the other)"[:60]
            story.card("facts", "table", "What is different", {"columns": ["Fact", names[0], other], "rows": rows[:14]}, slot="secondary_right")
        self._show(story)
        research.record.add("compared_two", names=[one.name, two.name], same=apart.same, places=len(apart.first), alike=alike)
        research._say.emit(self._in_words(one, two, apart, alike, rows))
        self.host._sounding.emit("found")
        self._done()

    def _alike(self, one: Subject, two: Subject) -> int:
        """How much alike the two look, 0 to 100. Two photos of one model of car come to about 80."""
        if not sight.ready():
            return 0
        close = float(self.research.eyes.numbers(one.picture) @ self.research.eyes.numbers(two.picture))
        return round(100 * min(1.0, max(0.0, (close - 0.45) / 0.5)))

    @staticmethod
    def _facts(one: Subject) -> dict[str, str]:
        look = one.look
        if look is None:
            return {}
        return {k: str(v) for k, v in {**look.rows, **look.deeper}.items() if v}

    @staticmethod
    def _in_words(one: Subject, two: Subject, apart: evidence.Compared, alike: int, rows: list[list[str]]) -> str:
        if apart.same:
            many = len(apart.first)
            return "They show the same thing, and I see no difference." if not many else f"They show the same scene. {'One place is' if many == 1 else f'{many} places are'} different. I marked {'it' if many == 1 else 'them'} in both."
        a, b = first(one.name), first(two.name)
        said = f"Both are {_an(a)}." if a.lower() == b.lower() else f"{a[:1].upper() + a[1:]} on the left, {b} on the right."
        for label, x, y in rows:
            m, n = evidence.number_in(x), evidence.number_in(y)
            if m and n and m != n and "–" not in (x, y) and re.sub(r"[\d.,\s-]", "", x) == re.sub(r"[\d.,\s-]", "", y):
                return f"{said} {label}: {_plain(x)} against {_plain(y)}."
        apart_in = next((r for r in rows if "–" not in r[1:] and r[1] != r[2]), None)
        return f"{said} {apart_in[0]}: {_plain(apart_in[1])} against {_plain(apart_in[2])}."[:300] if apart_in else said + (f" They look {alike} percent alike." if alike else "")

    def _texts(self) -> Optional[tuple]:
        """The two pages or notes that were read last."""
        with self.host.braid._lock:
            read = sorted((t for t in self.host.braid.threads.values() if sum(len(b.text) for b in t.beads) > 60), key=lambda t: -max((b.at for b in t.beads), default=0))[:2]
            return tuple((t.name, "\n".join(b.text for b in t.beads)) for t in read) if len(read) == 2 else None

    def _two_texts(self, one: tuple[str, str], two: tuple[str, str]) -> None:
        apart = evidence.changes(two[1], one[1], 20)
        if not apart:
            self.host.say("They say the same.")
            return
        story = Story(f"{STORY}-beside", "Side by side", ttl_seconds=300)
        story.card("texts", "diff", "What is different", {"subject": f"{two[0]} | {one[0]}"[:200], "changes": [{"id": f"c{n}", "before": a[:600], "after": b[:600]} for n, (a, b) in enumerate(apart)]}, slot="primary_left")
        self._show(story)
        self.host.say(f"{len(apart)} lines differ between {two[0]} and {one[0]}." if len(apart) > 1 else f"One line differs between {two[0]} and {one[0]}.")

    def what_changed(self, subject: Subject) -> None:
        """The same place on the screen, when it was first looked at and now."""
        look = subject.look
        now = self.research._see(look.area) if look is not None else None
        if look is None or look.picture is None or now is None:
            self.research._say.emit("I have nothing earlier of this to go by.")
            return
        self._compare(Subject("Before", look.picture), Subject("Now", now[0]), "")

    # -- 5: who says so
    def sources(self) -> bool:
        look = next((l for l in (self.research.scholar.look, self.research.scholar.standing) if l is not None and l.name), None)
        if look is None:
            self.host.say("Nothing I have said yet needs a source. Rest on something first.")
            return True
        facts = {**look.rows, **look.deeper}
        rows = table(look, facts)
        if not rows:
            self.host.say(f"That it is {_an(look.name, look.sort)} is what I see. I have looked nothing up yet.")
            return True
        story = Story(f"{STORY}-sources", "Who says so", ttl_seconds=300)
        story.card("list", "table", f"Where it comes from: {first(look.name)}"[:110], {"columns": ["Fact", "It says", "Who says so", "How old"], "rows": rows[:24], "caption": "What I see myself can be wrong. What others say can be out of date."}, slot="primary_left")
        self._show(story)
        whose = list(dict.fromkeys(origin(look, label)[0] for label in facts))
        self.host.say(f"That comes from {', '.join(whose[:-1])}{' and ' if len(whose) > 1 else ''}{whose[-1]}.")
        return True

    # -- 6: "that is wrong"
    def wrong(self) -> bool:
        """One press. The name goes, the next guess comes, and she keeps it in mind."""
        scholar, follower = self.research.scholar, self.research.follower
        track = follower.locked if follower.on else None
        if track is not None and (scholar.standing is None or scholar.standing.track != track.number):
            called = follower.words(track)
            follower.corrected(track.number, called, "", 0)
            self.host.sounds.play("fail")
            self.host.say(f"Not {_an(called)}, then. If you know what it is, say: this is, and its name.")
            self.research.record.add("corrected", name=called, by="the person", video=True)
            return True
        if track is None and (look := scholar.unnamed()) is not None:
            best = look.sight.best if look.sight else None
            self.host.sounds.play("ask")
            self.host.say("I have not said what this is." + (f" The nearest I know is {_an(best.name, best.sort)}, at only {look.sight.chance} percent." if best and look.sight.chance >= 8 else "") + " If you know, say: this is, and its name.")
            return True
        done = scholar.wrong()
        if done is None:
            self.host.say("I have named nothing here that could be wrong. Rest on it, and press again.")
            return True
        look, before = done
        was = look.refused[-1][1]
        self.host.sounds.play("fail")
        if look.track is not None:
            follower.corrected(look.track, before, look.name, look.chance)
            follower.called(with_doubt(look.name, look.chance, " ") if look.name else "NOT NAMED")
        if self.research._up == look.story:
            self.host._back.emit(look.story)
        if look.name:
            look.story = f"{look.story.split('_')[0]}_{len(look.refused)}"
            self.host.say(f"Not {_an(before, was)}, then. My next guess is {_an(first(look.name), look.sort)}" + (f", {look.chance} percent." if doubt(look.chance) else "."))
            scholar.again(look)
        else:
            self.host.say(f"Not {_an(before, was)}, then. I have no better guess. If you know what it is, say: this is, and its name.")
            self.host.visor.sync()
        return True

    def was_right(self) -> bool:
        look = self.research.scholar.right()
        if look is None:
            return False
        if look.track is not None:
            self.research.follower.right(look.track, first(look.name), look.chance)
        look.story = f"{look.story.split('_')[0]}_r{time.monotonic_ns() % 10000}"
        self.host.say(f"Good: {_an(first(look.name), look.sort)} it is.")
        self.research.scholar.again(look)
        return True

    def _done(self) -> None:
        self.research._told.emit("state", Look(None, (), 0.0, state="ready"))       # type: ignore[arg-type]
