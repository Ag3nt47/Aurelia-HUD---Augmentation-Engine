"""Shows how she works out where a picture was taken: the steps, what each goes by, what is ruled out, and the map.

The first answer comes from the picture alone. If there are names in it, the map is asked where they meet, and photos from
there are laid beside this one. Of a person or a home she says the country or the state, and stops.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import TYPE_CHECKING, Any, Optional, Sequence

from ..mind import deduce, roads, spot
from ..mind.deduce import AREA, COUNTRY, FACING, HALF, ROAD, SPOT, Deduction, Step
from ..mind.hunch import Hunch
from ..mind.places import Place, country_name, nearest
from ..mind.sureness import doubt, with_doubt
from ..spatial.storyteller import Story

if TYPE_CHECKING:
    from .proof import Proof, Subject

log = logging.getLogger("aurelia.hud")
STORY = "aurelia-proof-where"
ASKED_S = 180.0                                 # so long "how do you know?" is about this
WAIT_S = 900.0                                  # so long she waits for what she fetches before she lets it be


class Whereabouts:
    def __init__(self, proof: "Proof") -> None:
        self.proof, self.research, self.host = proof, proof.research, proof.host
        self.hunch = Hunch(self.research.abilities)
        self.book = deduce.Clues()
        self._turn = 0                          # of the last question: an answer to an older one is dropped
        self.last: Optional[tuple[float, Deduction]] = None

    # -- what is there to go by
    def _read(self, pictures: Sequence[Any]) -> list[str]:
        if not self.research.abilities.want("reader", wait=True):
            return []
        read = {n: self.research.nets.writing(p, 0.6) for n, p in enumerate(pictures[:3])}
        first = list(dict.fromkeys(w.text for all_ in read.values() for w in all_ if w.score >= 0.75))
        return roads.tidy([*first, *(line for n, all_ in read.items() for line in self._again(pictures[n], all_))])

    def _again(self, picture: Any, read: Sequence[Any]) -> list[str]:
        """A second look at a small sign, at twice the size: its road number and its distance are the smallest print, and say the most."""
        import cv2
        small = [w for w in read if w.size[1] < 30]
        if not 2 <= len(small) <= 12:
            return []
        x, y = (sorted(w.middle[k] for w in small)[len(small) // 2] for k in (0, 1))
        near = [w for w in small if abs(w.middle[0] - x) < 6 * w.size[1] + w.size[0] / 2 and abs(w.middle[1] - y) < 8 * w.size[1]]
        if len(near) < 2:
            return []
        high = max(w.size[1] for w in near)
        left, right = min(w.middle[0] - w.size[0] / 2 for w in near) - 2 * high, max(w.middle[0] + w.size[0] / 2 for w in near) + 2 * high
        top, bottom = min(w.middle[1] for w in near) - 5 * high, max(w.middle[1] for w in near) + 3 * high
        piece = picture[max(0, int(top)):int(bottom), max(0, int(left)):int(right)]
        if piece.size == 0:
            return []
        return [w.text for w in self.research.nets.writing(cv2.resize(piece, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC), 0.6)]

    def _people(self, picture: Any) -> list[float]:
        """How much of the picture each person in it fills."""
        if not self.research.abilities.has("finder"):
            return []
        whole = picture.shape[0] * picture.shape[1]
        return [s.box[2] * s.box[3] / whole for s in self.research.nets.things(picture, 0.5) if s.name.lower() == "person"]

    def _clues(self, picture: Any, looks: Sequence[Any]) -> list[tuple[Any, float]]:
        """Only what is found in the picture is spoken of: a desert may look like one with cacti and have none."""
        seen = self.book.seen(looks)
        if not seen or not self.research.abilities.has("seeker"):
            return []
        there = {s.name: s.box for s in self.research.nets.seek(picture, [c.said for c, _ in seen], 0.22)}
        return [(c, worth) for c, worth in seen if c.said in there]

    # -- the answer
    def tell(self, subject: "Subject", pictures: Sequence[Any], name: str, setting: str) -> bool:
        """Goes through the steps. False when the trained eye is not here yet: then the caller gives a rough answer."""
        self._turn += 1
        turn, abilities = self._turn, self.research.abilities
        if not self.hunch.ready():
            if abilities.want("places", wait=False):
                return self.tell(subject, pictures, name, setting)
            if "places" in abilities.getting:
                threading.Thread(target=self._later, args=(turn, subject, list(pictures), name, setting), name="aurelia-places", daemon=True).start()
            return False
        began, eyes = time.monotonic(), self.research.eyes
        words = self._read(pictures)
        logs = self.hunch.look(pictures)
        read, looks = deduce.written(words), [eyes.numbers(p) for p in pictures]
        closer = deduce.may_go_closer(name, setting, self._people(pictures[0]))
        world = self.hunch.world()
        found = deduce.deduce(world, logs, read=read, closer=closer)
        self._show(found, subject, len(pictures))
        self.research._say.emit(deduce.sentence(found, self._sure) + self.proof._read_of(found.step(COUNTRY).name if found.step(COUNTRY) else ""))
        found.names = deduce.names_in(words)
        if closer and turn == self._turn and self.research.scholar.online:
            self._closer(found, pictures[0], subject, len(pictures), turn, words)
        if found.step(SPOT) is None and turn == self._turn and (seen := self._clues(pictures[0], looks)) and turn == self._turn:
            before, after = found.step(COUNTRY), deduce.deduce(world, logs, seen, read, closer)     # what grows and stands there, once it is found in the picture
            now, codes = after.step(COUNTRY), deduce._codes()
            if now is not None and (before is None or now.name != before.name or any(codes.get(now.name, "") in c.lands for c, _ in seen)):
                after.names, found = found.names, after         # one that fits nowhere near is more likely misread than telling, and is not told
                self._show(found, subject, len(pictures))
                self.research._say.emit(self._also(seen, before, now))
        self._keep(found, subject, time.monotonic() - began)
        return True

    @staticmethod
    def _also(seen: Sequence[tuple[Any, float]], before: Optional[Step], now: Step) -> str:
        """What the clues add to an answer that was given already."""
        codes = deduce._codes()
        land = codes.get(now.name, "")
        fits = [c for c, _ in seen if land in c.lands]
        said = f"I also see {deduce._and([c.said for c in (fits or [c for c, _ in seen])[:2]])}"
        if before is None or before.name != now.name:
            return f"{said}. That makes it {deduce._the(now.name)}, I think."
        note = next((c.note for c in fits if c.note), "")
        return f"{said}, which fits{f': {note}' if note else ''}." if fits else f"{said}, which is found elsewhere as a rule, but I stay with {deduce._the(now.name)}."

    @staticmethod
    def _sure(chance: int) -> str:
        return f"{chance} percent" if doubt(chance) else ""

    def _later(self, turn: int, subject: "Subject", pictures: list, name: str, setting: str) -> None:
        """Once the trained eye is here, the question is answered again, if it is still the last one."""
        ends = time.monotonic() + WAIT_S
        while "places" in self.research.abilities.getting and time.monotonic() < ends:
            time.sleep(0.5)
        if turn == self._turn and self.hunch.ready():
            try:
                self.hunch.world()              # laid out once, which takes up to a minute
                if turn == self._turn:
                    self.tell(subject, pictures, name, setting)
            except Exception:
                log.exception("Where it was taken could not be worked out")

    def _closer(self, found: Deduction, picture: Any, subject: "Subject", count: int, turn: int, words: Sequence[str] = ()) -> None:
        """The road, the spot and the direction. Each only when something shows it."""
        country = found.step(COUNTRY)
        code = deduce._codes().get(country.name, "") if country else ""
        met: Optional[spot.Meeting] = None
        sign = roads.board(words, code) if code and country.chance >= 50 else None
        if sign is not None and self._from_sign(found, sign, code, subject, count, turn):
            return
        advert = next((s for s in found.steps if s.level == AREA and s.why and s.why[0].startswith("a board gives")), None)
        if advert is not None:
            found.stopped = "the board says where the shop is, and not where the camera stood"
            self.research._say.emit(f"The board gives an address in {found.spot.name}. It says where the shop is, and not where the camera stood, so I leave it at that town.")
            return
        if found.names and code and country.chance >= 50:
            self.research._say.emit(f"There {'is a name' if len(found.names) == 1 else 'are names'} in it: {deduce._and(found.names[:3])}. Checking the map.")
            places = spot.candidates(found.names, code)
            named = found.step(AREA)
            sign = found.spot if named is not None and named.why and named.why[0].startswith("a sign") else None
            met = spot.meet(places, sign, found.within if sign else 0.0)
            if met is not None:
                met = spot.narrow(met, found.names)
        if turn != self._turn:
            return
        if met is not None and (len(met.names) > 1 or not met.others):
            many = len(met.names) > 1
            chance = 95 if many and not met.others else 80 if many else 55
            town = nearest(met.lat, met.lon)
            where = f"near {town.name}" if town else f"{met.lat:.4f}, {met.lon:.4f}"
            if met.road:
                found.steps.append(Step(ROAD, f"{met.road}, {where}", chance, (f"“{met.road}” stands in the picture",)))
            why = f"{deduce._and(met.names[:3])} {'are together only there' if many and not met.others else 'are close to each other there' if many else 'is found once in the country'}"
            found.steps.append(Step(SPOT, where if not met.road else f"{met.lat:.5f}, {met.lon:.5f}", chance, (why,)))
            found.spot, found.within = Place(met.road or met.names[0], code, lat=met.lat, lon=met.lon, exact=True), 0.2
            self._show(found, subject, count)
        if found.spot is None or found.within > 0.6:
            return
        match = spot.beside(picture, spot.views(found.spot.lat, found.spot.lon), enough=lambda: turn != self._turn)
        if match is None or turn != self._turn:
            if met is not None and found.step(SPOT) is not None:
                self.research._say.emit(self._last_words(found, None))
            return
        self._matched(found, match)
        self._show(found, subject, count, match)
        self.research._say.emit(self._last_words(found, match))

    def _from_sign(self, found: Deduction, sign: roads.Board, code: str, subject: "Subject", count: int, turn: int) -> bool:
        """A sign that points somewhere is true in few places: the map says in which, and the land in the picture in which of them."""
        self.research._say.emit(f"There is a road sign: {sign.said()}. I am looking for where that is true.")
        try:
            all_ = roads.stands(sign, roads.roads(sign))
        except (OSError, ValueError) as error:
            log.info("The roads were not reached: %s", error)
            return False
        best = roads.choose(all_, self.hunch.among)
        if best is None or turn != self._turn:
            return turn != self._turn
        town = nearest(best.lat, best.lon)
        road = f"Highway {best.on.split()[-1]}" if code == "US" else f"road {best.on}"
        where = road + (f", near {town.name}" if town else "")
        found.names = [n for n in found.names if n not in {t.name for t in sign.towns}]
        found.steps = [s for s in found.steps if s.level != AREA]
        found.steps.append(Step(ROAD, where, best.chance, (f"the sign: {sign.said()}", f"{best.to} turns off {road} there")))
        found.steps.append(Step(SPOT, f"{best.lat:.5f}, {best.lon:.5f}", best.chance, ((f"of {best.others + 1} places where the sign fits, the land looks most like this one" if best.others else "the only place where the sign is true"),)))
        found.facing = best.heading
        found.steps.append(Step(FACING, f"{deduce.wind(best.heading)}, {round(best.heading)}°", best.chance, (f"from there {best.to} is on the {sign.turn}" if sign.turn else f"on the way to {best.to}",)))
        found.spot, found.within = Place(road[0].upper() + road[1:], code, lat=best.lat, lon=best.lon, exact=True), 0.3
        found.stopped = ""
        self._show(found, subject, count)
        how = "Got it" if best.chance > 60 else "My best guess"
        self.research._say.emit(f"{how}: {where}, just before {best.to} turns off{f' to the {sign.turn}' if sign.turn else ''}. The camera looked {deduce.wind(best.heading)}.")
        return True

    def landmark(self, name: str, at: Place, chance: int, subject: "Subject", picture: Any) -> None:
        """A famous thing is in it, and its place is known. The photos others took around it tell where this one was taken from."""
        self._turn += 1
        turn, land = self._turn, country_name(at.country) if at.country else ""
        near = nearest(at.lat, at.lon)
        land = land or (country_name(near.country) if near else "")
        found = Deduction(steps=[Step(HALF, "Northern hemisphere" if at.lat >= 0 else "Southern hemisphere", chance, (name,))], spot=at, within=0.5)
        if land:
            found.steps.append(Step(COUNTRY, land, chance, (name,)))
        if near is not None:
            found.steps.append(Step(AREA, f"in or near {near.name}", chance, (f"{name} stands there",)))
        self._show(found, subject, 1)
        if not self.research.scholar.online or not deduce.may_go_closer("", "", self._people(picture)):
            return
        match = spot.beside(picture, spot.views(at.lat, at.lon, 450, 32), enough=lambda: turn != self._turn)
        if match is not None and turn == self._turn:
            self._matched(found, match)
            self._show(found, subject, 1, match)
            self.research._say.emit(self._last_words(found, match))

    @staticmethod
    def _matched(found: Deduction, match: spot.Match) -> None:
        """Another photo shows the same thing: the camera stood about there."""
        sure = 97 if match.shared >= spot.SURE else 80
        found.steps = [s for s in found.steps if s.level != SPOT]
        found.steps.append(Step(SPOT, f"{match.view.lat:.5f}, {match.view.lon:.5f}", sure, (f"{match.shared} corners are the same as in a photo taken there ({match.view.source})",)))
        found.spot, found.within = Place(found.spot.name if found.spot else "", lat=match.view.lat, lon=match.view.lon, exact=True), 0.05
        if match.heading is not None:
            found.facing = match.heading
            found.steps.append(Step(FACING, f"{deduce.wind(match.heading)}, {round(match.heading)}°", sure, ("the angle between the two photos",)))

    def _last_words(self, found: Deduction, match: Optional[spot.Match]) -> str:
        at = found.step(ROAD)
        where = at.name if at else (f"near {town.name}" if (town := nearest(found.spot.lat, found.spot.lon)) else "there")
        if match is None:
            step = found.step(SPOT)
            return f"{'Got it' if step.chance > 60 else 'My best guess'}: {where}. " + step.why[0][0].upper() + step.why[0][1:] + "."
        return f"Got it: {where}. A photo somebody else took there shows the same thing" + (f", and the camera looked {deduce.wind(found.facing)}." if found.facing is not None else ".")

    # -- on the screen
    def why(self) -> bool:
        """"How do you know?", soon after: the steps once more, each with its reason."""
        if self.last is None or time.monotonic() - self.last[0] > ASKED_S or not self.last[1].steps:
            return False
        found = self.last[1]
        said = [f"{step.name[0].upper() + step.name[1:]}: {deduce._and(step.why[:2])}." for step in found.steps if step.level != SPOT and step.why][:4]
        self.host.say("Step by step. " + " ".join(said[:2]))
        for one in said[2:]:
            self.host.say(one)
        if found.out:
            self.host.say(f"And not {deduce._the(found.out[0][0])}, because {found.out[0][1]}.")
        return True

    def _show(self, found: Deduction, subject: "Subject", count: int, match: Optional[spot.Match] = None) -> None:
        self.last = (time.monotonic(), found)
        story = Story(STORY, "Where it was taken", ttl_seconds=300)
        rows = [[s.level, with_doubt(s.name, s.chance), deduce._and(s.why[:2])[:110]] for s in found.steps] or [["Anywhere", "–", "nothing to go by"]]
        if found.step(COUNTRY) is None and found.countries:
            rows.append(["Perhaps", ", ".join(with_doubt(n, c, " ") for n, c in found.countries[:3]), "how it looks"])
        note = f"{count} pictures of the video. " if count > 1 else ""
        note += "Names from © OpenStreetMap contributors. " if found.step(ROAD) or found.step(SPOT) else ""
        note += f"Photo beside it: {match.view.source}{f', {match.view.by}' if match and match.view.by else ''}. " if match else ""
        story.card("steps", "table", "Step by step", {"columns": ["Step", "Answer", "Going by"], "rows": rows[:7], "caption": (note + (found.stopped[:1].upper() + found.stopped[1:] if found.stopped else ""))[:240]}, slot="secondary_right")
        if found.clues or found.out:
            rows = [[k, v[:90]] for k, v in found.clues[:6]] + [["Not " + n, why[:90]] for n, why in found.out[:2]]
            story.card("clues", "table", "What gave it away", {"columns": ["Seen", "Says"], "rows": rows, "caption": ""}, slot="secondary_right")
        if pins := self._pins(found):
            story.card("map", "map_pin", "On the map", {"pins": pins, "region": ""}, slot="primary_left")
        self.proof._show(story)

    @staticmethod
    def _pins(found: Deduction) -> list[dict]:
        from ..mind.places import heart_of
        if found.spot is not None:
            exact = found.step(SPOT) is not None
            step = found.step(SPOT) or found.step(AREA)
            label = (found.spot.name or "Here") if exact else f"around {found.spot.name}"
            return [{"id": "p0", "label": with_doubt(label[:60], step.chance if step else 0, " "), "lat": found.spot.lat, "lon": found.spot.lon, "severity": "info"}]
        out = []
        for n, (name, chance) in enumerate(found.countries[:3]):
            if (at := heart_of(name)) is not None:
                out.append({"id": f"p{n}", "label": with_doubt(name, chance, " "), "lat": at.lat, "lon": at.lon, "severity": "info" if n == 0 else "neutral"})
        return out

    def _keep(self, found: Deduction, subject: "Subject", took: float) -> None:
        look, last = subject.look, found.last
        self.research.record.add("placed", steps=[[s.level, s.name, s.chance] for s in found.steps], guesses=found.countries, clues=found.clues, out=found.out, seconds=round(took, 1), of=look.record if look else "")
        if look is not None and look.about == "picture" and (best := found.step(AREA) or found.step(COUNTRY)) is not None and best.chance >= 50:
            land = found.step(COUNTRY)
            look.deeper["Place"] = with_doubt(best.name if best is land else f"{best.name}, {land.name}", best.chance, ", ")
        self.host._sounding.emit("found" if last is not None and last.level != HALF else "fail")

    # -- in passing
    def in_passing(self, picture: Any) -> tuple[str, int]:
        """The country a view looks like, without a word and without the internet, when she has the eye for it."""
        if not self.hunch.ready():
            return "", 0
        found = deduce.deduce(self.hunch.world(), self.hunch.look([picture]), closer=False)
        land = found.step(COUNTRY)
        return (land.name, land.chance) if land is not None else ("", 0)

