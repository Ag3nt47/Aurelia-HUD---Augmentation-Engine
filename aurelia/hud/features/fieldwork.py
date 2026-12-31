"""The field report: everything she gathered from the video in front, laid side by side in one board, when asked for it.

By word, or by the button under the video's map. It stays on the right while she goes on looking, and is brought up to date
as more is found. "Save the report" writes it to a file; nothing of it leaves the computer.
"""

from __future__ import annotations

import re
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QTimer
from PySide6.QtCore import QPointF

from ...mind import fieldreport as fr
from ...mind import lettering, places, tongues
from ...mind.commands import Command
from ...mind.sightings import CALLSIGN, SIGN, VEHICLE, everyday
from ...spatial.micro import small
from ...spatial.paths import data_dir
from ...spatial.storyteller import Story
from ..linkboard import LinkBoard
from . import Feature

AGAIN_S = 6.0               # so often at most a report that is up is made anew


class FieldReport(Feature):
    key = "report"
    orders = (
        ("show", r"(?:(?:show|give|make|bring up|open|get)(?: me)? )?(?:a |the |your |my )?(?:field|intelligence|intel|full) (?:report|briefing)(?: (?:on|of|about) (?:this|that|it|the video))?"),
        ("show", r"what (?:have|did) you (?:gather(?:ed)?|found out|find out|learn(?:ed)?|collect(?:ed)?)(?: so far)?(?: (?:from|about|in) (?:this|that|it|the video|here))?"),
        ("show", r"(?:what|how does (?:it|this|that) all) (?:ties|tie|fits|fit|links|link)(?: (?:all )?(?:this|it|that))? together"),
        ("save", r"(?:save|export|write down|keep) (?:the |that |this |your )?(?:field |intelligence |intel )?report"),
        ("away", r"(?:close|hide|put away) (?:the |that |this |your )?(?:field |intelligence |intel )?report"),
    )

    def setup(self) -> None:
        self._up, self._made, self._last, self._pictures = False, 0.0, None, {}
        self.board: Optional[LinkBoard] = None
        self._gone = 0.0

    def stop(self) -> None:
        self._down()

    def quieted(self, quiet: bool) -> None:
        if quiet and self.board is not None:
            self.board.clear()
            self._last = None                   # it is put up anew with the next look

    def pieces(self) -> list:
        return [self.board] if self.board is not None and self.board.isVisible() else []

    def _down(self) -> None:
        self._up = False
        if self.board is not None:
            self.board.clear()

    def _put(self, all_: fr.Gathered) -> None:
        """The windows, and the drawing of what ties them together."""
        self.show(self.story(all_))
        ties = fr.ties(all_)
        if self.board is None:
            if not ties:
                return
            manager = self.hud.manager
            self.board = LinkBoard(manager.tokens, manager.tidy, still=not small.on)
            manager.guests.append(self.board)
        if ties:
            self.board.show_ties("What ties together", ties, self._pictures, QPointF(self.hud.manager._pointer()))
        else:
            self.board.clear()

    def minds(self, order: Command) -> bool:
        """"Save the report" may be about a document of the person's: it is hers only while hers is up."""
        return order.name == "show" or self._up

    def gather(self) -> fr.Gathered:
        research = self.hud.research
        ambient, sightings, where = research.ambient, research.sightings, research.ambient.where
        album = sightings.album
        self._pictures = pictures = {}
        out = fr.Gathered(title=re.sub(r"\s*[-–|]\s*(?:Video|YouTube)\b.*$", "", ambient.title or "")[:90])
        if where is not None:
            out.where = places.Place(where.name, where.country, lat=where.lat, lon=where.lon, exact=where.exact)
            out.how, out.wide, out.exact = where.how, where.wide, where.exact
        with album.lock:
            signs, vehicles, numbers = album.known(SIGN), album.known(VEHICLE), album.known(CALLSIGN)
            began = min((one.first for one in (*signs, *vehicles, *numbers)), default=0.0)
            for one in signs:
                if not one.sure:
                    out.doubtful += len(one.text) >= 4
                    continue
                found, tells = one.found, next(filter(None, (tongues.tongue(line) for line in (one.text, *one.lines))), "")
                if not (one.told or everyday(one.text) or one.by):
                    continue
                spot = (found.lat, found.lon) if found is not None and (found.lat or found.lon) else None
                pictures[f"sign: {one.title}"] = sightings._picture(one)
                out.signs.append(fr.Seen(one.title, one.first - began, one.english, one.language, tongues.NAMES.get(tells, ""), getattr(found, "kind", "") or everyday(one.text),
                                         getattr(found, "address", ""), spot, getattr(found, "country", ""), one.by))
            for one in sightings._apart(one for one in vehicles if one.views and not one.nothing and (one.done or one.last - one.first > 1.0)):
                plate, _, land = sightings.plate(one)
                code = next((code for code, said in places._countries().items() if said == land), "") if plate and land else ""
                out.vehicles.append(fr.Seen(one.title, one.first - began, kind="known" if one.name else "", country=code))
            for one in numbers:
                pictures[f"aircraft: {one.text}"] = sightings._picture(one)
                out.aircraft.append(fr.Seen(one.text, one.first - began, kind=one.name, spot=one.spot, owner=one.rows.get("Owner", ""), state=one.rows.get("Registered in", "")))
        out.agree, out.street = list(sightings.agree), sightings.street
        out.counted = {kind: many for kind, many in dict(research.follower.counted).items() if many > 0}
        out.news = [(title, outlet) for title, outlet, _ in ambient.headlines]
        out.flying = list(ambient.flying)
        out.to_read = sightings.to_read
        out.written = [f"{says} ({on})" for says, on in lettering.lines(sightings._written_on_vehicles(), sightings.lettering.by_themselves())]
        return out

    def story(self, all_: fr.Gathered) -> Story:
        story = Story(self.story_id(), f"Field report: {all_.where.name if all_.where else 'this video'}"[:60], ttl_seconds=900)
        rows = fr.findings(all_)
        if missing := fr.open_questions(all_):
            rows["Still open"] = "; ".join(line[:1].lower() + line[1:] for line in missing[:3])
        story.entity("known", "WHAT I KNOW", "generic", (all_.where.name if all_.where else "This video")[:60], rows, slot="secondary_right")
        if events := fr.moments(all_):
            story.timeline("when", "WHAT CAME BY WHEN", [{"id": f"m{n}", "ts": when, "label": what} for n, (when, what) in enumerate(events)], slot="secondary_right")
        story.actions("do", "THE REPORT", {"save": "Save it as a file"}, slot="secondary_right")
        return story

    def open(self) -> bool:
        all_ = self.gather()
        if not all_.anything:
            return False
        self._up, self._made, self._last, self._gone = True, time.monotonic(), all_, 0.0 if self.hud.research.follower.on else float("inf")      # asked for after the video: it stays
        self.hud.research.make_room()               # the report takes the right side: what stood there about one thing in the video is in it
        self._put(all_)
        self.hud.research.record.add("field report", ties=len(fr.ties(all_)), signs=len(all_.signs), vehicles=len(all_.vehicles), aircraft=len(all_.aircraft), open=len(fr.open_questions(all_)))
        return True

    def tick(self, now: float) -> None:
        if not self._up or now - self._made < AGAIN_S:
            return
        story = self.hud.manager.stories.get(self.story_id())
        if story is None or story.state != "open":
            self._down()
            return
        playing = self.hud.research.follower.on
        if not playing and self._gone != float("inf"):       # the video is closed: what was up about it goes too. "Field report" brings it back
            self._gone = self._gone or now
            if now - self._gone > 4:
                self._down()
                self.take_back()
            return
        self._gone = 0.0 if playing else self._gone
        all_ = self.gather()
        if self._last is not None and all_.title != self._last.title and playing:      # another video: the report was about the one before
            self._down()
            self.take_back()
            return
        if all_ != self._last:
            self._made, self._last = now, all_
            self._put(all_)

    def save(self) -> Optional[Path]:
        if self._last is None:
            return None
        now = datetime.now()
        folder = data_dir() / "reports"
        folder.mkdir(parents=True, exist_ok=True)
        name = re.sub(r"[^\w-]+", "-", (self._last.where.name if self._last.where else self._last.title) or "video").strip("-")[:40]
        path = folder / f"{now:%Y-%m-%d-%H%M%S}-{name}.md"
        path.write_text(fr.written(self._last, f"{now:%d %B %Y, %H:%M}"), encoding="utf-8")
        return path

    def _saved(self) -> None:
        try:
            path = self.save()
        except OSError:
            path = None
        self.say(f"Saved: {path}" if path is not None else "I could not write the file.")

    def pressed(self, message: dict) -> bool:
        if message.get("type") == "USER_ACTION" and message.get("action_id") == "save":
            self._saved()
            QTimer.singleShot(1500, self.hud, lambda: self.hud.manager.again(self.story_id(), "do"))
        elif message.get("type") == "WINDOW_CLOSED" and message.get("window_id", "") in ("", "known"):
            self._down()
        return True

    def obey(self, order: Command, typed: bool) -> bool:
        if order.name == "show":
            if not self.open():
                self.say("I have gathered nothing yet. Play a video, and I note its signs, vehicles and where it is.")
                return True
            found = fr.ties(self._last)
            self.say(f"{found[0].what}." if found else "Here is what I have so far.")
        elif order.name == "save":
            self._saved()
        else:
            self._down()
            self.take_back()
        return True
