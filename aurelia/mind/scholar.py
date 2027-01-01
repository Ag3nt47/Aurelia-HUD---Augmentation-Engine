"""From "what is that?" to knowing it: analysing, naming, researching, linking, and learning what was missing.

The longer the pointer rests on a thing, the further she goes:

1. **a glance** names it: what a picture shows, which app it is, whose aircraft, where a map is looking;
2. **a rest** looks it up: a picture, the facts, the best page, and what of it was met before;
3. **a longer rest** digs: where it lives on a map, the news, the parts of the picture, every kind of it.

When a name is only a kind ("a helicopter") she gets the list of all of them, makes a database of it, and looks
again. Each step says so on the screen. Everything here runs on a thread of its own; ``tell`` and ``show`` carry
results to the HUD. A step that is no longer wanted, because the person went on, is not begun.
"""

from __future__ import annotations

import base64
import logging
import re
import threading
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Optional

from .. import quiet
from ..sense import apps, files
from ..sense.shapes import WordReader, like_a_photo
from ..sense.snap import Target, overlap
from ..spatial.storyteller import Story
from .braid import Braid
from .eyes import FLIES, KINDS_ONLY, OF_SCREENS, PEOPLE, PLAIN, Eyes, Guess, Sight, fitting, ready
from . import articles, code, context, games, mood, pages, signs
from .knowledge import Knowledge
from .origins import age, footnotes
from .lookup import TAIL, Found, Lookup, brief, same_story, sentences, shop_links, spoken, spot_in_address
from .places import Place, distance_km, find, heading, nearest, sights
from .record import Record
from .sureness import doubt, with_doubt
from .understanding import subject_of, tells_nothing

log = logging.getLogger("aurelia.mind")
STORY = "aurelia-found"
ASKED = "you asked"
ICON = "it is a file on the desktop or in a folder"
MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
REST_S, DIG_S = 0.6, 2.4
QUICK_AFTER = 6                 # so many pictures looked at, and she gets the quicker form of her eyes
#: A name that is only a kind. More is learned about which one it is.
KINDS = {"helicopter", "airplane", "airliner", "aircraft", "fighter jet", "beetle", "butterfly", "moth", "spider", "bird", "fish", "snake", "lizard", "frog", "mushroom", "tree", "flower",
         "motorcycle", "truck", "tank", "ship", "boat", "sailboat", "steam locomotive", "locomotive", "train", "tractor", "submarine", "rocket", "satellite", "telescope", "castle", "bridge", "guitar", "camera", "smartphone",
         "shark", "whale", "owl", "duck", "parrot", "monkey", "turtle", "crab", "bee", "ant", "fly", "wasp", "dragonfly", "cheese", "bread", "wine", "cactus", "rifle", "sword", "dinosaur"}
#: Things one buys: the page that sells and the page that judges it are worth having.
#: Makers whose names stand on what riders, runners and photographers carry.
MAKER_NAMES = ("Giro", "Uvex", "Bell", "POC", "Kask", "MET", "Specialized", "S-Works", "Lazer", "Smith", "Oakley", "Fox", "Abus", "Scott", "Limar", "Bontrager", "Trek", "Cannondale", "Bianchi", "Pinarello", "Colnago",
               "Giant", "Merida", "Cervelo", "Canyon", "Shimano", "Campagnolo", "Mavic", "Zipp", "Nike", "Adidas", "Puma", "Asics", "Reebok", "Brooks", "Garmin", "Canon", "Nikon", "Sony", "Fujifilm", "Leica", "Michelin", "Pirelli", "Bridgestone")
_MAKER_WORDS = {m.lower() for m in MAKER_NAMES} | set(MAKER_NAMES)
_STUFF = {"grass", "snow", "wool", "fur", "leather", "wood", "metal", "glass", "sand", "gravel", "ice", "rice", "bread", "cheese", "water", "coffee", "tea", "pasta", "sushi", "guacamole",
          "fog", "lightning", "brass", "asparagus", "horse riding", "riding", "equipment", "cabinetry", "furniture", "cattle", "luggage", "clothing", "jewelry", "jewellery", "popcorn",
          "bacon", "bamboo", "broccoli", "butter", "cabbage", "corn", "dough", "garlic", "hay", "honey", "ice cream", "ivy", "lasagna", "lettuce", "milk", "moss", "juice", "seaweed", "spaghetti",
          "spinach", "velvet", "wine", "soap", "syrup", "curry", "soup", "perfume", "cream", "candy", "chicken", "salmon", "tuna", "shrimp"}
#: Stuff as food, and one of them as an animal: fried chicken, but a chicken.
_ALSO_ONE = {"chicken", "salmon", "tuna", "shrimp"}
_HERDS = {"cattle", "equipment", "furniture", "clothing", "jewelry", "jewellery", "luggage"}        # never one, whatever kind of thing it is
MAKERS = re.compile(r"(?<![A-Za-z])(" + "|".join(re.escape(m) for m in MAKER_NAMES) + r")(?![A-Za-z])", re.IGNORECASE)
WARES = {"thing", "vehicle", "car"}
#: What nobody shops for, though it is a thing: no "where to buy" and no reviews for a cathedral or a tram.
NOT_WARES = set(part.strip() for part in """dome, cathedral, church, chapel, mosque, temple, synagogue, pagoda, palace, castle, fortress, tower, bell tower, clock tower,
lighthouse, windmill, bridge, viaduct, aqueduct, dam, monument, memorial, statue, obelisk, fountain, triumphal arch, arch, building, skyscraper, house, barn, stadium, pier, dock,
harbor, harbour, tram, streetcar, trolley, train, locomotive, subway train, bus, ferry, cruise ship, ship, airliner, airplane, aircraft, helicopter, street, road, crosswalk,
traffic light, traffic sign, street sign, sign, billboard, street light, lamp post, fire hydrant, mountain, volcano, glacier, waterfall, cliff, rock, tree""".replace("\n", " ").split(","))
SHOWN = {"car": "Car", "dog": "Dog", "cat": "Cat", "bug": "Insect or spider", "animal": "Animal", "sky": "Sky", "place": "Place", "vehicle": "Vehicle", "food": "Food", "plant": "Plant", "thing": "Object", "screen": "Icon or screen", "own": "Yours"}


#: The thread of the storyboard with what she did herself. That she opened a page about something is no news of it.
OWN_DEEDS = "What I did"


def alike(one: Any, two: Any) -> bool:
    """Whether two looks at one spot show the same photo, though a window may lie over some of it now."""
    import cv2
    import numpy as np
    small = [cv2.resize(cv2.cvtColor(p[..., :3], cv2.COLOR_BGR2GRAY), (24, 24), interpolation=cv2.INTER_AREA).astype(np.int16) for p in (one, two)]
    return float((np.abs(small[0] - small[1]) > 20).mean()) < 0.45


@dataclass(eq=False)
class Look:
    """One thing being looked at, and what has come of it."""

    target: Target
    key: tuple
    began: float
    about: str = ""                         # picture, app, aircraft, map, words
    state: str = "analyzing"                # analyzing, named, researching, ready, nothing
    name: str = ""
    sort: str = ""
    sure: str = ""
    trait: str = ""
    sight: Optional[Sight] = None
    same: bool = False                      # looked at a moment ago already
    picture: Any = None
    jpeg: bytes = b""
    found: Optional[Found] = None
    rows: dict[str, str] = field(default_factory=dict)
    links: list[tuple[str, str]] = field(default_factory=list)
    ties: list[str] = field(default_factory=list)
    origins: dict[str, tuple[str, float]] = field(default_factory=dict)     # where a fact comes from, when that is not plain
    spot: tuple[float, float] = (0.0, 0.0)  # where the map in the browser is
    parts: list[tuple[Guess, tuple[int, int, int, int]]] = field(default_factory=list)
    record: str = ""
    depth: int = 0
    address: str = ""
    page: Optional[pages.Page] = None
    mood: str = ""                                              # how it feels: grave, glad, playful, or nothing in particular
    beside: Optional[articles.Compared] = None                 # the article laid beside one that was read before
    frame: Optional[tuple] = None           # the whole window it is in
    around: Optional[tuple] = None           # the whole picture, where what was cut out is only a piece of it
    drawn: bool = False                     # a drawing, a cartoon: flat colours, and nothing to look into for craters or a make
    context: str = ""                       # what around it said what it is, where that named it
    story: str = STORY
    # -- the deep dive (aurelia.mind.dive)
    details: list = field(default_factory=list)                 # what she locked on to in the picture
    deeper: dict[str, str] = field(default_factory=dict)        # what the layers found
    doing: str = ""                                             # the layer she is at
    settled: bool = False                                       # there is no deeper to go
    layers: set = field(default_factory=set)                    # the layers of the dive that are done, for when she comes back to it
    asked_for: str = ""                                         # the name it was looked up under
    dug: bool = False                                           # the news and its parts were looked for
    sharp: Any = None                                           # the first good look at all of it, before any window of hers was over it
    moving: bool = False                                        # it is a video
    spots: list = field(default_factory=list)                   # where in it the pointer rested, already looked at
    told: list[str] = field(default_factory=list)               # sentences that were said about it
    unsaid: list[str] = field(default_factory=list)
    whole: Optional["Look"] = None                              # what this is a detail of
    detail: Any = None
    better: int = 0                                             # how sure she is since a closer look, in percent
    noted: bool = False                                         # quiet: its name was put up in one line already
    slow: bool = False                                          # only a word: it takes a long rest to mean it
    refused: list[tuple] = field(default_factory=list)          # what it was called before the person said that this is wrong
    track: Optional[int] = None                                 # its number in a playing video
    file: dict[str, str] = field(default_factory=dict)          # what the file says about itself, which she did not see
    why_file: str = ""
    saying: str = ""                                            # what is said of it, where "this is a …" would not do

    @property
    def chance(self) -> int:
        """In percent, how likely the name is right. 0 where it is not a matter of guessing."""
        if self.detail is not None:
            return self.detail.chance
        if self.better:
            return self.better
        if self.context:
            return 0                            # named by what stands around it: the model's guess at the thing alone no longer counts
        return self.sight.chance if self.sight and self.about == "picture" and self.sort != "own" and self.sure in ("sure", "likely") else 0

    @property
    def area(self) -> tuple:
        """Where on the screen the picture is that she studies."""
        return self.around or self.target.rect


FURTHER = ("article", "product", "video", "event", "recipe")        # pages that others have more on
#: Scenes that are no place to ask "where was this taken" about.
INDOORS = {"kitchen", "bedroom", "living room", "bathroom interior", "office desk", "classroom", "supermarket aisle", "rock concert", "wedding", "library", "gym"}
BROWSERS = {"chrome", "msedge", "firefox", "brave", "opera", "vivaldi", "chromium", "chromium-browser", "google-chrome"}


def photo_of_a_place(look: "Look") -> bool:
    """A photo that was taken somewhere out of doors, as far as she can tell: one that can be asked where."""
    if look.about == "sign":
        return True                             # a street's or a road's sign in a photo: that was taken somewhere
    if getattr(look, "whole", None) is not None:
        return photo_of_a_place(look.whole)     # on a billboard in a street: the question is about the photo it is in
    if look.about != "picture" or look.picture is None or min(look.picture.shape[:2]) < 240:
        return False
    from .dive import OUTSIDE
    where = str(look.deeper.get("Where", "")).replace(", by the look of it", "")
    if getattr(look, "sort", "") == "place" and getattr(look, "sure", "") != "no":
        return True                             # a harbour, a square, a street: what she takes it for is a place already
    sight = getattr(look, "sight", None)
    if sight is not None and any(g.sort in ("place", "scene") and g.score >= 0.08 and g.name.lower() not in INDOORS for g in sight.guesses[:5]):
        return True                             # a tram in what looks like a street: she need not have studied the surroundings first
    return where in OUTSIDE or any(look.deeper.get(row) for row in ("Place", "Street sign", "Road sign", "Sign", "Named places in sight"))


def picture_like(target: Target) -> bool:
    """Whether what it shows matters more than what it is called."""
    x, y, w, h = target.rect
    return min(w, h) >= 36 and max(w, h) <= 2600 and (target.kind == "image" or target.kind == "shape" and min(w, h) >= 60 or target.source == "vision")


def holds_a_picture(target: Target) -> bool:
    x, y, w, h = target.rect
    return target.kind in ("link", "control") and target.source == "access" and min(w, h) >= 80 and max(w, h) <= 1400


#: What everybody knows: it is named and shown, and neither explained aloud nor followed by news of its kind.
EVERYDAY = frozenset(("power line", "utility pole", "fence", "sidewalk", "crosswalk", "road", "sky", "cloud", "grass", "wall", "house", "roof")) | frozenset("""car|truck|bus|van|taxi|bicycle|motorcycle|street|road|highway|motorway|street light|traffic light|traffic sign|stop sign|car mirror|sidewalk|pavement|
crosswalk|fence|wall|door|window|roof|house|building|tree|grass|sky|cloud|field|parking lot|parking meter|bench|chair|table|couch|bed|desk|lamp|bottle|cup|fork|knife|spoon|bowl|
book|clock|vase|keyboard|mouse|laptop|television|cell phone|backpack|umbrella|handbag|suitcase|power line|utility pole|bridge|person|pickup truck|minivan|jeep|sedan|
sports car|convertible|trailer truck|garbage truck|tow truck|police van|moving van|limousine|station wagon|cab|streetcar|tram|sign|pole|curb|lane|intersection|driveway""".replace("\n", "").split("|"))


#: Of these a plain name is in the news for its own sake: lions, the Moon.
OWN_NEWS = {"animal", "bird", "bug", "plant", "dog", "cat", "sky", "game"}


class Scholar:
    """``see(rect)`` gives (blue-green-red pixels, JPEG) of a place on the screen, or None.
    ``tell(what, look)`` with what one of state, say, notice; ``show(scene)`` puts windows up."""

    later: Callable[[], bool] = staticmethod(lambda: False)         # whether something else has the first call on the processor

    def __init__(self, *, eyes: Eyes, lookup: Lookup, knowledge: Knowledge, braid: Braid, record: Record, see: Callable[[tuple], Optional[tuple[Any, bytes]]],
                 tell: Callable[[str, Any], None], show: Callable[[dict], None], online: bool = True, rest: tuple[float, float] = (REST_S, DIG_S), projects: Callable[[], list[str]] = list) -> None:
        self.town: Callable[[], str] = lambda: ""          # where the video plays that is being watched, once that is known
        self.eyes, self.lookup, self.knowledge, self.braid, self.record = eyes, lookup, knowledge, braid, record
        self.resting: Callable[[], None] = lambda: None             # now and then while there is nothing to do
        self.followed: Callable[[], bool] = lambda: False           # whether the things in this video are followed one by one
        self._see, self._tell, self._show, self.online, self._projects = see, tell, show, online, projects
        self.rest_s, self.dig_s = rest
        self.look: Optional[Look] = None
        self.standing: Optional[Look] = None            # what the windows on the screen are about
        self._wake, self._lock = threading.Condition(), threading.Lock()
        self._next: Optional[tuple[Target, str]] = None
        self._thread: Optional[threading.Thread] = None
        self._open, self._read = True, {}               # pages that were read: address -> page
        self._dug: set[str] = set()                     # those whose windows came up: once is enough
        self._count = 0
        self.point: tuple[float, float, float] = (-1, -1, 0.0)      # where the pointer is, and since when
        self.diver: Any = None                          # goes on from where the digging ends
        self._dived: list[Look] = []                    # the last few, so that coming back to one starts nothing anew
        self.reader: Optional[WordReader] = None
        self.fetching = ""
        self.eyes_only = False                          # no file is read, whatever happens
        self._last: Optional[tuple["Look", float]] = None
        self.is_up: Callable[[str], bool] = lambda story: False         # whether the windows of a story are still there
        self._lately: dict[tuple[str, str], float] = {} # what was said of which window, so as not to say it twice
        self._said: dict[str, float] = {}               # each sentence of hers and when, so that a second look does not repeat the first
        self.hold_until = 0.0                           # while she works on a question that was asked, what nobody asked for is shown and not said
        self.quiet = True                               # she speaks when spoken to: what she finds by herself is shown, and noted in one line
        self._asked: tuple[Optional[Look], float] = (None, 0.0)     # what the person asked about, and until when she may speak of it

    def close(self) -> None:
        with self._wake:
            self._open = False
            self._wake.notify_all()

    # -- asked from outside
    def asked_about(self, look: Optional[Look] = None, seconds: float = 40.0) -> None:
        """The person spoke of what is looked at: what she finds on it now is said aloud, also where she is quiet."""
        self._asked = (look or self.standing or self.look, time.monotonic() + seconds)

    def aloud(self, look: Optional[Look]) -> bool:
        """Whether a sentence nobody asked for is spoken. Quiet: only about what was asked about, for a while."""
        if not self.quiet:
            return True
        about, until = self._asked
        return about is not None and time.monotonic() < until and (look is about or look is not None and (look.whole is about or about.whole is look))

    def _voice(self, look: Look, sentence: str) -> None:
        """Said, or where she is quiet put up as one line without a sound."""
        if self.aloud(look):
            self._tell("speak", (look, sentence))
        elif not look.noted:                    # one line for each thing, and no more: the rest stands in its windows
            look.noted = True
            self._tell("note", (look, sentence))

    def on(self, target: Optional[Target], address: str = "", frame: Optional[tuple] = None) -> None:
        """The reticle locked on to this, or left."""
        if target is not None and picture_like(target) and "detail" not in target.extra and self.look is None and self.later():
            return                              # it is offered again as long as the pointer rests there
        with self._wake:
            key = (*target.key(), target.extra.get("turn", 0)) if target else None
            def elsewhere(look: Look) -> bool:          # another page, with a photo of the same size in the same place
                return bool(address and look.address and look.about == "picture" and not look.moving and re.split(r"[?#]", address)[0] != re.split(r"[?#]", look.address)[0])
            moved_on = self.look is not None and elsewhere(self.look)
            if key and not moved_on and (one := next((l for l in (self.look, *self._dived[::-1]) if l is not None and self._same_place(l, target, key) and not elsewhere(l)), None)) is not None:
                target, key = one.target, one.key       # its edge was found a little differently, often because a window of hers is over it
            if self.look and self.look.key == key and not moved_on:
                return
            if self.look and key and self.look.moving and self.look.key[:-1] == key[:-1]:
                self.look.key = key             # the same video, further on
                return
            self._next = (target, address) if target and not target.private else None
            self._count += 1
            whole = self.look.whole or self.look if self.look else None
            before = next((l for l in self._dived if (l.key == key or key and l.moving and l.key[:-1] == key[:-1]) and time.monotonic() - l.began < 300 and not moved_on and not elsewhere(l)), None)
            self.look = None
            if self._next:
                self.look = before or Look(target, key, time.monotonic(), address=address, frame=frame, story=f"{STORY}-{self._count}")
                self.look.target = target
                if before is None and (picture_like(target) or holds_a_picture(target)) and (eyes := getattr(self, "eyes", None)) is not None:
                    eyes.warm()            # read while the pointer comes to rest, not after it has
                number = target.extra.get("detail")
                if number is not None and before is None:           # the pointer went to one of the things she had found in it
                    owner = next((l for l in ([whole] if whole else []) + self._dived[::-1] if l.story == target.extra.get("of")), None)
                    if owner and number < len(owner.details):
                        self.look.whole, self.look.detail = owner, owner.details[number]
            if self._thread is None and self._next:
                self._thread = threading.Thread(target=self._run, name="aurelia-scholar", daemon=True)
                quiet.start(self._thread)
            self._wake.notify_all()

    @staticmethod
    def _same_place(look: Look, target: Target, key: tuple) -> bool:
        """The same picture, though not to the pixel. What was cut out of it, and the next one in its place, are others."""
        return (target.kind == "image" and not target.extra.get("video") and look.about == "picture" and not look.moving and look.detail is None and look.target.kind == "image" and time.monotonic() - look.began < 300
                and "detail" not in target.extra and not target.extra.get("around") and not look.target.extra.get("around")
                and look.key[-1] == key[-1] and look.target.window == target.window and overlap(look.target.rect, target.rect) > 0.9)

    def rows(self) -> tuple[tuple[str, str, str], ...]:
        """What the box beside the reticle says of it now."""
        look = self.look
        if look is None:
            return ()
        if look.state == "nothing" and look.sure == "no":
            best = look.sight.best if look.sight and look.about == "picture" else None
            return (("Looks", "I cannot name this yet. Say “this is …” and I will know it.", "change"), *([("Nearest", with_doubt(best.name, look.sight.chance), "")] if best and look.sight.chance >= 8 else []))
        if not look.about:
            return ()
        if look.about == "page" and not look.rows:
            return ()
        if look.detail is not None:
            rows = [("This is", look.name[:110], "agree"), *([("How sure", doubt(look.chance), "")] if doubt(look.chance) else []), *((k, str(v)[:160], "") for k, v in list(look.rows.items())[:5])]
            return tuple([*rows, *([("Status", "RESEARCHING…", "change")] if look.state == "researching" else []), ("Part of", re.split(r" or |, ", look.whole.name)[0][:110], "agree")])
        if look.state == "analyzing":
            return (("Looks", "ANALYZING…", "change"),)
        if not look.name:
            return ()
        head = with_doubt(look.name, look.chance) if look.chance else look.name + (f"  ({look.sure})" if look.sure == "likely" else "")
        if look.about in ("page", "error", "code", "game"):
            rows = [({"page": "Page", "error": "Error", "code": "Code", "game": "Game"}[look.about], look.name[:120], "conflict" if look.about == "error" else "")]
            rows += [(k, v[:160], "agree" if k == "Best move" else "") for k, v in list(look.rows.items())[:5]]
            return tuple(rows + ([("Linked to", look.ties[0][:160], "agree")] if look.ties else []))
        rows = [("This is" if look.sure != "likely" else "Looks like", head[:120], "agree" if look.sure != "likely" else "")]
        if look.trait:
            rows.append(("It is", look.trait, ""))
        rows += [(k, v[:160], "") for k, v in list(look.rows.items())[:3 if look.deeper else 5]]
        rows += [(k, v[:160], "") for k, v in list(look.deeper.items())[-3:]]
        if look.found and look.found.sources and look.state == "ready":
            rows.append(("From", f"{look.found.sources[0]}, {age(look.found.at)}"[:160], ""))
        if look.state == "researching" or look.doing:
            rows.append(("Status", f"{look.doing.upper()}…" if look.doing else "RESEARCHING…", "change"))
        if look.ties:
            rows.append(("Linked to", look.ties[0][:160], "agree"))
        return tuple(rows)

    def pointer(self, x: float, y: float) -> None:
        """The pointer went here. Within a thing that is locked on to this tells which part of it is meant."""
        a, b, _ = self.point
        if abs(x - a) > 3 or abs(y - b) > 3:
            self.point = (x, y, time.monotonic())

    # -- the work
    def _nap(self, seconds: float) -> None:
        with self._wake:
            self._wake.wait(seconds)

    def _still(self, look: Look) -> bool:
        if not self._open or self.look is not look:
            return False
        if self._next is not None and threading.current_thread() is self._thread:
            with self._wake:                    # it was left and come back to in the middle of this: it goes on, if it is the same one still
                back, self._next = self._next, None
            if back is not None and self._replaced(look) and self._anew(look, *back) is not None:
                with self._wake:
                    self._next = self._next or back
                return False
        return self.look is look

    def _wait(self, look: Look, seconds: float) -> bool:
        """Until the pointer has rested so long. False when it went on."""
        with self._wake:
            while self._still(look) and (left := look.began + seconds - time.monotonic()) > 0:
                self._wake.wait(left)
        return self._still(look)

    def _run(self) -> None:
        while self._open:
            with self._wake:
                if self._open and self._next is None:
                    self._wake.wait(30)
                if not self._open:
                    return
                (target, address), self._next = self._next or (None, ""), None
                look = self.look
            if target is None:                  # nothing to do: memory is given back, and never with the lock held. The HUD needs it when
                self.eyes.rest()                # the reticle moves on, and stood still for 13 s once while a network was being read in
                if self.diver is not None:
                    self.diver.nets.rest()
                    self.resting()
                continue
            if look is None or look.target is not target:
                continue
            if look in self._dived and self._replaced(look):
                look = self._anew(look, target, address)
                if look is None:
                    continue
            if look.settled:                    # back on it: all is there still
                self._state(look, "ready")
                if look.told and not self.is_up((look.whole or look).story) and not self.is_up(look.story):
                    self._put(look)             # her windows about it had gone meanwhile: they come again, and nothing is said twice
                if self.diver is not None and look.picture is not None:
                    self.diver.stay(look)
                continue
            try:
                if look.moving and look.name and look.picture is not None:      # back on a video: it goes on
                    self._state(look, "ready" if look.found else "named")
                    self._watch_it(look)
                    continue
                self._study(look, address)
            except Exception as error:      # a study that fails must not end the thread
                log.exception("A study failed")
                self.record.add("error", where="scholar", error=f"{type(error).__name__}: {error}", of=look.record)

    def _replaced(self, look: Look) -> bool:
        """Back at the same spot, but another photo is there now: the next one in a viewer, or on another tab."""
        if look.picture is None or look.moving or look.detail is not None or look.about != "picture" or look.around is not None:
            return False
        got = self._see(look.target.rect)
        return got is not None and not alike(look.picture, got[0])

    def _anew(self, old: Look, target: Target, address: str) -> Optional[Look]:
        """What was known of the photo that was there stays with that photo."""
        with self._wake:
            if self.look is not old:
                return None
            self._count += 1
            fresh = Look(target, old.key, time.monotonic(), address=address, frame=old.frame, story=f"{STORY}-{self._count}")
            old.key = ("replaced", *old.key)
            self.look = fresh
            return fresh

    def _state(self, look: Look, state: str) -> None:
        look.state = state
        if self._still(look):
            self._tell("state", look)

    def _of_detail(self, look: Look) -> None:
        """One of the things in a picture, looked at by itself: what is known of it, then an article on it."""
        detail, whole = look.detail, look.whole
        look.about, look.name, look.sort, look.sure = "detail", detail.name, detail.sort, "sure" if detail.chance >= 75 or not detail.chance else "likely"
        look.rows, look.links, look.record = dict(detail.rows), list(detail.links), self.record.add("saw_detail", name=detail.name, of=whole.record)
        self._state(look, "named")
        if not self._wait(look, self.rest_s) or not self.online or detail.sort == "number":
            return
        if detail.sort == "words" and not re.search(r"[^\W\d_]{2}", detail.name):
            return                              # bare figures read off a picture: a tram's number is no year to look up
        self._state(look, "researching")
        ask = f"{detail.name} (crater)" if detail.rows.get("What") == "crater" else detail.name
        found = self.lookup.about(ask, "sky" if detail.how == "atlas" else detail.sort, news=False)
        if found.empty and ask != detail.name:
            found = self.lookup.about(detail.name, "sky", news=False)
        look.found, look.settled = found, True
        look.rows |= {**({"In short": found.line} if found.line else {}), **found.facts}
        look.links = list(dict.fromkeys([*look.links, *found.links]))
        look.ties = self._ties(look)
        self.knowledge.met(look.name, look.sort, sentences(found.text), look.target.window)
        self.record.add("looked_up", name=look.name, sources=found.sources, title=found.title, empty=found.empty, of=look.record)
        self._state(look, "ready")
        if self._still(look) and not found.empty:
            self.standing = look
            self._put(look)

    def _study(self, look: Look, address: str) -> None:
        if look not in self._dived:
            self._dived = [*self._dived, look][-6:]
        if look.detail is not None:
            self._of_detail(look)
            return
        if look.target.extra.get("video") and not look.moving:
            look.moving = True
            self._tell("moving", look)
        if self._goes_on(look):
            self._state(look, "ready" if look.found else "named")
        elif not self._name(look, address):
            if look.moving and look.picture is not None and self._still(look):
                self._watch_it(look)
                return
            look.about, look.state = "", "nothing"
            if self._still(look):
                self._tell("state", look)
            # Looking did not tell. Only now the file itself is asked, where there is one.
            if self._stands_for_a_file(look) and self._wait(look, self.rest_s):
                self.read_file(look, ICON if look.target.kind == "control" else "looking did not tell me")
            return
        if look.slow and not self._wait(look, self.dig_s):
            return
        look.ties = self._ties(look)
        self._go_on(look)
        self._state(look, "named")
        self.record.add("named", name=look.name, sort=look.sort, sure=look.sure, trait=look.trait, about=look.about, of=look.record,
                        guesses=[[g.name, round(g.score, 3)] for g in look.sight.guesses] if look.sight else None, ms=round((time.monotonic() - look.began) * 1000))
        if look.sort == "screen" and look.about == "picture" or not self._wait(look, self.rest_s):
            return
        if look.about == "game":
            self._play_along(look)
            return
        if look.about == "page" and not self._read_page(look):
            return
        if look.moving and look.about == "picture":     # its picture is another one by now: what it shows is watched, not dived into
            if look.sure == "sure" and look.sort not in ("place", "scene", "screen", "sky"):
                self._research(look)
            if self._still(look):
                self._watch_it(look)
            return
        if self.diver is not None and look.picture is not None and look.about == "picture":
            found = self.diver.pointed(look, fetch=False)   # the hat, before all there is to know of its wearer
            if found and look.sure == "likely" and look.sort in ("car", "vehicle", "thing") and found.sort == look.sort and found.chance >= max(75, look.chance + 25):
                self._better_name(look, found)
        self._research(look)
        if self._wait(look, self.dig_s):
            self._dig(look)
            if self.diver is not None and look.picture is not None and self._still(look):
                self.diver.dive(look)
            if look.picture is not None and self._still(look):
                self._watch_it(look)
                if look.sure == "likely" and self._still(look) and not look.moving:
                    self.read_file(look, "I was not sure of what I saw")
                if self.diver is not None:
                    self.diver.stay(look)

    @staticmethod
    def _goes_on(look: Look) -> bool:
        """The pointer left this picture in the middle of a study and is back: what is known of it is not found out again."""
        return look.about == "picture" and bool(look.name) and look.sure != "no" and look.picture is not None and not look.moving

    def _go_on(self, look: Look) -> None:
        """The same thing as a moment ago, looked at anew: its windows stay, and what was said of it is not said again."""
        now, last = time.monotonic(), self._last
        if last is not None and now - last[1] < 90 and self.is_up(last[0].story) and look.about == last[0].about and look.target.window == last[0].target.window:
            old = last[0]
            first, before = (re.split(r" or |, ", l.name)[0].lower() for l in (look, old))
            shared = {w for w in re.findall(r"[\w-]{4,}", first)} & {w for w in re.findall(r"[\w-]{4,}", before)}
            if first == before or shared and overlap(look.target.rect, old.target.rect) > 0.5:
                look.story, look.told, look.same = old.story, old.told, True
        if look.about in ("picture", "aircraft", "map", "app", "page"):
            self._last = (look, now)

    def _better_name(self, look: Look, found: Any) -> None:
        """The whole was a guess, and what the pointer rests on in it is all but certain: that is what it is."""
        self.record.add("named", name=found.name, sort=found.sort, sure="sure", trait="", about=look.about, of=look.record, instead_of=look.name)
        look.name, look.sort, look.sure, look.trait, look.rows, look.links = found.name, found.sort, "sure", "", {}, []
        look.better = found.chance
        look.details = [d for d in look.details if d is not found]
        self._tell("state", look)

    # -- 1: naming
    def _name(self, look: Look, address: str) -> bool:
        target, spot = look.target, spot_in_address(address)
        label = " ".join(f"{target.label} {target.text}".split())[:400]
        look.record = self.record.add("saw", label=target.label, sort=target.kind, app=target.app, window=target.window, source=target.source, rect=[round(v) for v in target.rect])
        if spot and target.kind in ("image", "shape", "window", "panel"):
            near = nearest(*spot)
            look.about, look.name, look.sort, look.sure = "map", near.full if near else f"{spot[0]:.3f}, {spot[1]:.3f}", "place", "sure"
            look.spot, look.rows = spot, {"At": f"{spot[0]:.4f}, {spot[1]:.4f}"}
            return True
        if app := self._app(target):
            look.about, look.name, look.sort, look.sure, look.rows = "app", app.pop("App"), "screen", "sure", app
            return True
        if (game := games.known(target.window)) and target.kind != "window":
            look.about, look.name, look.sort, look.sure = "game", game, "game", "sure"
            look.rows = {"Tip": games.TIPS[game][0]}
            return True
        if target.kind in ("shape", "image", "panel") and min(target.rect[2:]) >= 150 and (game := games.seen(self._sharp(target.rect))):
            look.about, look.name, look.sort, look.sure = "game", game, "game", "sure"      # told by its build: the page may call it anything
            look.rows = {"Tip": games.TIPS[game][0], "Known by": "how it is built, and not by its name"}
            return True
        if holds_a_picture(target) and ready() and (got := self._see(target.rect)) is not None and like_a_photo(got[0]):
            if self._picture(look, label, got):         # a link or a button that is a photo: what is on it, and not what it does
                return True
            look.about, look.name, look.sure = "", "", "sure"
        if picture_like(target) and ready():
            return self._picture(look, label)
        if target.kind in ("word", "line") and target.source == "ocr" and self._on_a_sign(look):
            return True
        number = TAIL.search(label) if len(label) < 80 else None
        if number and re.search(r"\d", number.group()) and target.kind in ("word", "line", "link"):
            look.about, look.name, look.sort, look.sure = "aircraft", number.group(), "aircraft", "likely"
            return True
        if wrong := code.error_in(label):
            look.about, look.name, look.sort, look.sure, look.rows, look.links = "error", wrong[0], "error", "sure", wrong[1], wrong[2]
            return True
        if not address and target.app.lower().removesuffix(".exe") not in BROWSERS and (file := code.outline(target.window, target.text or target.label)):
            look.about, look.name, look.sort, look.sure, look.rows = "code", file[0], "code", "sure", file[1]
            return True
        note = self.knowledge.get(target.label.strip(" .,:;")) if target.kind in ("word", "link") else None
        if note:
            look.about, look.name, look.sort, look.sure = "words", note.name, note.sort, "sure"
            return True
        if target.kind == "word" and ready() and (thing := self.eyes.kind_called(target.label)):
            look.about, look.name, look.sort, look.sure, look.slow = "words", *thing, "sure", True
            return True
        if address and target.kind != "control" and pages.public(address):
            look.about, look.name, look.sort, look.sure = "page", target.window, "page", "sure"
            return True
        return False

    def _quicker(self) -> None:
        """Pictures are looked at often here, and a look takes long on this computer: the form of the model that many
        processors run in little more than half the time is worth its size on the disk. Fetched once, with a word
        about it. Where looks are quick already it would bring nothing, and is left."""
        diver = getattr(self, "diver", None)
        if diver is None or self.eyes.looks < QUICK_AFTER or self.eyes.quick or not self.eyes.slow:
            return
        diver.abilities.want("quick_eyes")

    def _on_a_sign(self, look: Look) -> bool:
        """The pointer is on one word of a sign in a photo: all that the sign says is meant."""
        if self.nets is None or self.diver is None:
            return False
        x, y, w, h = look.target.rect
        reach = max(w * 1.3, h * 6), h * 5
        view = self.diver.around((max(0.0, x + w / 2 - reach[0]), max(0.0, y + h / 2 - reach[1]), 2 * reach[0], 2 * reach[1]))
        if view is None:
            return False
        middle = (x + w / 2 - view.left) / view.scale, (y + h / 2 - view.top) / view.scale
        for rows in signs.whole([one for one in self.nets.writing(view.picture, 0.5) if signs.sound(one)]):
            near = any(one.box[0] - 4 <= middle[0] <= one.box[0] + one.box[2] + 4 and one.box[1] - 4 <= middle[1] <= one.box[1] + one.box[3] + 4 for row in rows for one in row)
            if near and (read := signs.read_whole(rows)) is not None:
                name = read.rows.get("Street") or (f"exit {read.rows['Exit']}" if "Exit" in read.rows else f"road sign to {read.rows['Leads to']}" if "Leads to" in read.rows else f"road sign “{read.text}”")
                look.about, look.name, look.sort, look.sure, look.rows, look.links = "sign", name, "sign", "sure", {read.kind: read.text, **read.rows}, list(read.links)
                look.saying = signs.said([read])
                return True
        return False

    def _picture(self, look: Look, label: str, got: Optional[tuple] = None) -> bool:
        target, look.about = look.target, "picture"
        self._state(look, "analyzing")
        got = got or self._see(target.rect)
        if got is None or float(got[0].std()) < 6:      # nothing is on it
            return False
        look.picture, look.jpeg = got
        look.sight = self.eyes.see(look.picture)
        self._quicker()
        if target.extra.get("around") and (wide := self._see(target.extra["around"])):
            other = self.eyes.see(wide[0])          # what was cut out may be only a piece of it: some fur is no fur coat
            look.around = target.extra["around"]    # and it is the whole that tells the place, the light and what is written
            if look.sight.best is None or look.sight.chance < 75 or other.best and other.best.score > look.sight.best.score:
                look.picture, look.jpeg, look.sight = *wide, other
        if (diver := getattr(self, "diver", None)) is not None:
            diver.keep(look)
        self.record.add("looked", picture=look.jpeg, of=look.record, ms=round(look.sight.ms))
        best = look.sight.best
        if self._in_context(look):
            return True
        number = None
        if best and (FLIES.search(" ".join(g.name for g in look.sight.guesses[:3])) or best.sort in self.eyes.packs):
            number = TAIL.search(label.upper()) or self._painted(look.picture)
        if number:
            look.about, look.name, look.sort, look.sure = "aircraft", number.group(), "aircraft", "sure"
            return True
        if best is None or best.name.lower() in PLAIN or best.name.lower() in PEOPLE or best.name.lower() in OF_SCREENS:
            return False
        if look.sight.chance < 75 and (told := self._caption(look, label)):
            look.sight, best = told, told.best
        if look.sight.sure == "no" and self._lettered(look):
            return True
        if look.sight.sure == "no" and (main := self._main(look)):
            return main
        if look.sight.sure == "no":
            self.knowledge.need(f"what is in {target.window or target.app or 'this picture'}", "I looked and could not name it", "know")
            look.name, look.sure = "", "no"
            return False
        look.name, look.sort, look.sure = best.name if look.sight.sure == "sure" else look.sight.words(), best.sort, look.sight.sure
        look.trait = self.eyes.traits(look.sight) or ("in a drawing" if look.drawn else "")
        return True

    @staticmethod
    def _more_exact(look: Look) -> str:
        """A close second guess that is a kind of the first: "red fox" for "fox"."""
        if look.sight is None or not look.sight.guesses:
            return ""
        first = look.sight.guesses[0]
        word = re.split(r" or |, ", look.name)[0].lower()
        return next((g.name for g in look.sight.guesses[1:5] if first.score - g.score < 0.03 and g.name.lower() != word and re.search(rf"\b{re.escape(word)}$", g.name.lower())), "")

    def _in_context(self, look: Look) -> bool:
        """What stands around it says what it is: a bright disc in a dark sky is the Moon, and in flat colours it is a drawn one."""
        x, y, w, h = look.target.rect
        view = None
        if (diver := getattr(self, "diver", None)) is not None and look.around is None:
            try:
                view = diver.around((max(0.0, x - w), max(0.0, y - h), 3.0 * w, 3.0 * h))
            except Exception as error:              # without the wider view she has the thing itself, as before
                self.record.add("error", where="the wider view", error=f"{type(error).__name__}: {error}", of=look.record)
        box = None if view is None else (round((x - view.left) / view.scale), round((y - view.top) / view.scale), round(w / view.scale), round(h / view.scale))
        seen = context.read(look.picture, None if view is None else view.picture, box)
        look.drawn = seen.drawn
        if not seen.name:
            return False
        look.name, look.sort, look.sure, look.context = seen.name, "sky", "sure", seen.why
        look.trait = f"in a drawing of a {seen.sky} sky" if seen.drawn else f"going by the {seen.sky} sky around it"
        self.record.add("in context", name=seen.name, why=seen.why, drawn=seen.drawn, of=look.record)
        return True

    def _lettered(self, look: Look) -> bool:
        """She cannot name the picture, but it is mostly lettering: a sign. What it says is what it is about, and a street's
        plaque is that street."""
        nets = self.nets
        if nets is None or look.picture is None:
            return False
        try:
            found = [one for one in nets.writing(look.picture, 0.6, 1280) if signs.sound(one) and len(one.text) > 1]
        except Exception as error:              # without the reader it stays what it was: something she cannot name
            self.record.add("error", where="reading a picture she could not name", error=f"{type(error).__name__}: {error}", of=look.record)
            return False
        tall, wide = look.picture.shape[:2]
        large = [one for one in found if one.size[1] >= 0.045 * tall]
        if not large or sum(one.size[0] * one.size[1] for one in large) < 0.03 * tall * wide:
            return False
        boards = sorted(signs.whole(large), key=lambda rows: -sum(one.size[0] * one.size[1] for row in rows for one in row))
        read = signs.read_whole(boards[0]) or signs.read(" ".join(one.text for row in boards[0] for one in row))
        says = " / ".join(" ".join(one.text for one in row) for rows in boards[:2] for row in rows)[:120]
        if read is not None and read.kind == signs.STREET:
            look.name, look.sort, look.sure, look.trait = read.rows.get("Street", read.text), "place", "sure", "by the street sign in the picture"
            look.deeper["Street sign"] = look.name
            look.links += list(read.links)
        else:
            look.name, look.sort, look.sure, look.trait = "sign", "thing", "sure", ""
        look.rows["It says"] = says
        self.record.add("lettered", name=look.name, says=says, sign=read.kind if read else "", of=look.record)
        return True

    def _main(self, look: Look) -> bool:
        """The largest thing in it, when the whole has no name."""
        try:
            main = self.diver.main_thing(look.picture) if self.diver is not None else None
        except Exception as error:                      # a finder that fails leaves her with what she had
            self.record.add("error", where="the main thing", error=f"{type(error).__name__}: {error}", of=look.record)
            return False
        if main is None:
            return False
        look.name, look.sort, score, seen = main
        named = seen.best is not None and look.name in (seen.best.name, seen.words())
        look.sight = replace(seen, numbers=look.sight.numbers)
        look.better = seen.chance if named else round(100 * min(0.95, score))
        look.sure = "sure" if look.better >= 75 else "likely"
        look.rows["Seen in it"] = "the largest thing in the picture"
        return True

    def _caption(self, look: Look, label: str) -> Optional[Sight]:
        """She is not sure by looking alone, but the words on the picture name something that it does look like."""
        if self.eyes_only or not label or look.sight.numbers is None:
            return None
        words = f" {re.sub(r'[^a-z0-9]+', ' ', label.lower())} "
        more = self.eyes.judge(look.sight.numbers, 40).guesses
        named = next((g for g in more if g.sort not in ("screen", "scene") and g.name.lower() not in KINDS_ONLY and len(g.name) > 2 and f" {re.sub(r'[^a-z0-9]+', ' ', g.name.lower())} " in words and g.score > look.sight.guesses[0].score - 0.03), None)
        if named is None or named is look.sight.guesses[0]:
            return None
        look.rows["The caption says"] = named.name
        first = Guess(named.name, named.sort, max(look.sight.guesses[0].score, named.score))
        return replace(look.sight, guesses=(first, *(g for g in look.sight.guesses if g.name != named.name)))

    @property
    def nets(self) -> Any:
        return self.diver.nets if self.diver is not None and self.diver.abilities.has("reader") else None

    def _painted(self, picture: Any) -> Any:
        """The registration on an aircraft, read off the picture of it."""
        try:
            if self.nets:
                for one in self.nets.writing(picture, 0.6):
                    if hit := TAIL.fullmatch(re.sub(r"[^A-Z0-9-]", "", one.text.upper())):
                        return hit
            self.reader = self.reader or WordReader()       # made on the thread that uses it
            words = [t.label.upper() for t in self.reader.read(picture[..., ::-1].copy(), (0, 0)) if t.kind == "word"]
        except Exception as error:
            log.info("The picture could not be read: %s", error)
            return None
        return next((hit for word in words if (hit := TAIL.fullmatch(word.strip(" .,:;|'\"")))), None)

    def _made_by(self, picture: Any, guess: Any, box: tuple[int, int, int, int]) -> Any:
        """The maker's name, where it can be read on the thing: "Giro Bicycle helmet" finds the very one in a shop."""
        import cv2
        if guess.sort not in WARES:
            return guess
        x, y, width, height = box
        piece = picture[y:y + height, x:x + width]
        try:
            self.reader = self.reader or WordReader()
            for scale, tilt in ((3, 0), (2, 0), (3, 15), (3, -15), (3, 30), (3, -30)) if self.reader.kind == "windows" else ((3, 0), (2, 0)):
                turn = cv2.getRotationMatrix2D((width / 2, height / 2), tilt, scale)
                turn[:, 2] += ((scale - 1) * width / 2, (scale - 1) * height / 2)
                large = cv2.warpAffine(piece, turn, (width * scale, height * scale), flags=cv2.INTER_CUBIC)[..., ::-1].copy()
                said = " ".join(t.label for t in self.reader.read(large, (0, 0)) if t.kind == "word")
                brand = MAKERS.search(said)
                if brand:
                    name = next(m for m in MAKER_NAMES if m.lower() == brand[1].lower())
                    return replace(guess, name=f"{name} {guess.name}")
        except Exception as error:
            log.info("The part could not be read: %s", error)
        return guess

    # -- the page in the browser
    def _read_page(self, look: Look) -> bool:
        """From its source. Once for each page: the next word on it brings nothing up again."""
        address = pages.public(look.address)
        if not self.online or address in self._read:
            look.page = self._read.get(address)
            if look.page:
                look.name, look.rows = look.page.title, self._of_page(look.page)
                look.ties = self._ties_of_page(look)
                if look.page.kind == "article":         # looked at again: what it was laid beside, and how it reads, hold
                    look.mood = mood.of(f"{look.page.title}. {look.page.about} {look.page.text[:2500]}")
                    look.beside = self.beside(look.page)
                    if look.beside is not None:
                        both = look.beside
                        look.rows = {"Also read": f"{both.two.site}: {('differs on ' + articles.plain(both.differ[0][0])) if both.differ else ('agrees on ' + articles.plain(both.agree[0][0])) if both.agree else 'the same story'}"[:110], **look.rows}
                self._state(look, "ready")
            return bool(self.online and look.page and look.page.kind in FURTHER and address not in self._dug)
        began = time.monotonic()
        try:
            look.page = pages.read_page(address, self.lookup.raw)
        except (OSError, ValueError) as error:
            log.info("The page could not be read: %s", error)
        self._read[address] = look.page
        self.record.add("read", address=address.split("?")[0], title=look.page.title if look.page else "", kind_of=look.page.kind if look.page else "", ms=round((time.monotonic() - began) * 1000), of=look.record)
        if look.page is None:
            return False
        page = look.page
        look.name, look.rows = page.title, self._of_page(page)
        self.braid.add(page.title[:80], ". ".join(filter(None, (page.about, *page.headings[:3])))[:600] or page.title, kind="read", app=look.target.app)
        if page.kind == "game":
            look.about, look.name, look.sort = "game", games.known(page.title) or re.split(r" [|–—:-] ", page.title)[0], "game"
            self._play_along(look)
            return False
        look.ties = self._ties_of_page(look)
        if page.kind == "article":
            look.mood = mood.of(f"{page.title}. {page.about} {page.text[:2500]}")
            look.beside = self.beside(page)
            if look.beside is not None:
                both = look.beside
                look.rows = {"Also read": f"{both.two.site}: {('differs on ' + articles.plain(both.differ[0][0])) if both.differ else ('agrees on ' + articles.plain(both.agree[0][0])) if both.agree else 'the same story'}"[:110], **look.rows}
                self.record.add("laid beside", one=page.address.split("?")[0], two=both.two.address.split("?")[0], alike=both.alike, differ=[list(d) for d in both.differ[:5]], agree=[list(a) for a in both.agree[:5]], of=look.record)
        self._state(look, "ready")
        return page.kind in FURTHER

    # -- two articles
    @staticmethod
    def article_of(page: pages.Page) -> articles.Article:
        return articles.Article(page.title, page.site, page.at, page.by, page.text or page.about, page.address)

    def articles_read(self) -> list[pages.Page]:
        """In the order in which they were read."""
        return [p for p in self._read.values() if isinstance(p, pages.Page) and p.kind == "article" and len(p.text or p.about) > 200]

    def beside(self, page: pages.Page, any_story: bool = False) -> Optional[articles.Compared]:
        """The article that was read before on the same story. With ``any_story``, the last one, whatever it is about."""
        mine, best = self.article_of(page), None
        for other in reversed([p for p in self.articles_read() if p is not page and p.address != page.address][-6:]):
            found = articles.compare(mine, self.article_of(other))
            if found.same_story and (best is None or not best.same_story or found.alike > best.alike):
                best = found
            elif best is None and any_story:
                best = found
        return best

    def relations(self, look: Optional[Look]) -> list[str]:
        """What the thing under the reticle has to do with what else was read, planned or looked at."""
        if look is None:
            return []
        if look.page is None:
            return list(look.ties)
        told = {p.title[:80] for p in self.articles_read() if look.beside is not None and p.address in (look.beside.one.address, look.beside.two.address)}      # the same story told twice is no tie
        with self.braid._lock:
            threads = [(brief(t.name), list(t.names)) for t in self.braid.threads.values() if t.name not in look.target.window and t.name != look.page.title[:80] and t.name != OWN_DEEDS and t.name not in told]
        seen = [n.name for n in self.knowledge.about(f"{look.page.title} {look.page.about} {look.page.text[:3000]}", 8) if n.sort not in ("page", "game", "") and n.name != look.name]
        return articles.relate(self.article_of(look.page), threads, seen)

    @staticmethod
    def _of_page(page: pages.Page) -> dict[str, str]:
        return {k: v for k, v in {"From": page.site, "By": page.by, "Published": page.at, **page.facts, "In short": page.about}.items() if v}

    def _ties_of_page(self, look: Look) -> list[str]:
        """What else on the storyboard is about the same: at least two names in common, or one rare one."""
        text, out = f"{look.page.title} {look.page.about} {look.page.text[:3000]}", []
        with self.braid._lock:
            for thread in self.braid.threads.values():
                if thread.name in look.target.window or thread.name == look.page.title[:80]:
                    continue
                both = [n for n in thread.names if len(n) > 3 and re.search(rf"\b{re.escape(n)}\b", text)]
                if len(both) > 1 or both and both[0] in look.page.title:
                    out.append(f"{brief(thread.name)}: {_and(both[:3])}")
        return out[:4]

    # -- a game
    def _sharp(self, rect: tuple) -> Any:
        """The place as sharp as it is on the screen, or as she sees it where there is no closer look."""
        view = self.diver._view(rect, 2600) if self.diver is not None else None
        got = None if view is not None else self._see(rect)
        return view.picture if view is not None else got[0] if got else None

    def _play_along(self, look: Look) -> None:
        """What is known of the game and its guides. Each helper of hers tries itself on what is there, whatever the game
        is called: where one fits, it advises for as long as one looks. Where none does, the page's own rules are told."""
        if look.name not in ("minesweeper", "2048") and (built := games.seen(self._sharp(look.frame or look.target.rect))):
            look.rows = {**look.rows, "Plays like": built}
            look.name = built
        look.links = games.guides(look.name)
        tips = games.TIPS.get(look.name, ())
        if not tips and look.page is not None and (rules := games.rules_in(look.page.text)):
            look.rows = {**look.rows, "The page says": rules[0][:200], **({"And": rules[1][:200]} if len(rules) > 1 else {})}
            self.record.add("rules read", game=look.name, rules=rules, of=look.record)
            self._state(look, "ready")
        if self.online and look.name not in self._read:
            self._read[look.name] = None
            look.found = self.lookup.about(look.name, "game", news=False)
            look.rows = {**({"Tip": tips[0]} if tips else {}), **({"In short": look.found.line} if look.found.line else {})}
            look.links = games.guides(look.name) + look.found.links[:1]
            self.knowledge.met(look.name, "game", sentences(look.found.text), look.target.window)
            look.ties = self._ties(look)
            self._state(look, "ready")
            if self._still(look):
                self.standing = look
                self._put(look)
        last, told = None, set()
        while self._still(look) and look.name == "minesweeper":
            view = self.diver._view(look.frame or look.target.rect, 2600) if self.diver is not None else None          # as sharp as the screen: its lines are one pixel wide
            read = games.read_mines(view.picture) if view is not None else None
            if read and read[0] != last:
                last, (left, top, wide, _) = read[0], read[1]
                safe, mines = games.solve_mines(last)
                look.rows = {**games.advise_mines(last), **({"Tip": tips[0]} if tips and not any(v >= 0 for row in last for v in row) else {})}
                self.record.add("advised", game="minesweeper", field=[list(row) for row in last], safe=sorted(safe)[:20], mines=sorted(mines)[:20], of=look.record)
                size = wide / len(last[0])
                where = lambda p: view.on_screen((left + p[1] * size + 3, top + p[0] * size + 3, size - 6, size - 6))      # noqa: E731,B023
                self._tell("squares", (look, [(where(p), "success") for p in sorted(safe)[:12]] + [(where(p), "critical") for p in sorted(mines)[:12]]))
                self._state(look, "ready")
                new = set(safe) - told                   # the marks say the rest: she speaks when there is something new to open
                if new:
                    first = sorted(new)[0]
                    self._voice(look, (f"{games.square(first).capitalize()} is safe" + (f", and {len(safe) - 1} more. I have marked them." if len(safe) > 1 else ". I have marked it.")))
                elif mines and not safe and ("mine", sorted(mines)[0]) not in told:
                    told.add(("mine", sorted(mines)[0]))
                    self._voice(look, (f"There is a mine at {games.square(sorted(mines)[0])}. Nothing else is certain yet."))
                elif not safe and not mines and any(v >= 0 for row in last for v in row) and "Nothing is certain" in look.rows and "nothing" not in told:
                    told.add("nothing")
                    self._voice(look, (look.rows["Nothing is certain"]))
                told |= set(safe)
            with self._wake:
                self._wake.wait(0.7)
        while self._still(look) and look.name == "2048":
            got = self._see(look.frame or look.target.rect)
            read = games.read_2048(got[0]) if got else None
            if read and read[0] != last:
                last = read[0]
                way = games.best_move(last)
                look.rows = {"Best move": f"{way.upper()}: {games.why(last, way)}" if way else "none is left", "Largest": str(max(map(max, last))), **({"Tip": tips[0]} if tips else {})}
                self.record.add("advised", game="2048", board=[list(row) for row in last], move=way, of=look.record)
                self._state(look, "ready")
            with self._wake:
                self._wake.wait(0.6)

    def _app(self, target: Target) -> Optional[dict[str, str]]:
        """An icon on the desktop, in the Start menu or on the taskbar stands for an app."""
        if target.kind not in ("control", "link", "image") or not target.label or not (target.extra.get("over") or target.window in ("Desktop", "Taskbar", "Start", "Search")):
            return None
        return apps.about(target.label)

    # -- the last resort: the file itself
    def _stands_for_a_file(self, look: Look) -> bool:
        """An icon in a folder or on the desktop, or a picture in a window that is named after its file."""
        target = look.target
        if target.kind == "control":
            return target.window in ("Desktop", "Program Manager") or target.app.lower().removesuffix(".exe") == "explorer" and target.window not in ("Taskbar", "Start", "Search")
        return target.kind in ("image", "shape", "panel") and bool(look.address.lower().startswith("file:") or files.NAME.search(target.window) and target.app.lower().removesuffix(".exe") not in BROWSERS)

    def read_file(self, look: Look, why: str, full: bool = False) -> bool:
        """What the file says about itself, beside what she saw and never instead of it. ``why`` is told with it."""
        if self.eyes_only or look.file:
            return bool(look.file)
        target = look.target
        try:
            path = files.find(target.label if target.kind in ("control", "link") else "", target.window, look.address)
            look.file = files.read(path, full) if path else {}
            if not look.file and why == ASKED:
                look.file = self._file_of_page(look)
        except Exception as error:              # a file is written by anybody
            log.info("The file could not be read: %s", type(error).__name__)
        self.record.add("read_file", why=why, found=sorted(look.file), of=look.record)       # which things it told, not what they were
        if not look.file:
            return False
        look.why_file = why
        if not look.name:
            look.about, look.name, look.sort, look.sure = "file", look.file["File"], "file", "sure"
            look.rows = {k: v for k, v in look.file.items() if k != "File"}
        if spot := files.spot_of(look.file):
            near = nearest(*spot)
            look.file = {**look.file, "Where": near.full if near and distance_km(near, Place("here", lat=spot[0], lon=spot[1])) < 60 else "far from any town"}
        self._state(look, "ready")
        if self._still(look) or why == ASKED:
            self.standing = look
            self._put(look)
        return True

    def _file_of_page(self, look: Look) -> dict[str, str]:
        """A picture on a public page, when she is asked for it: the picture itself is fetched and read."""
        import tempfile
        from html import unescape
        from pathlib import Path
        from urllib.parse import urljoin, urlsplit
        address = pages.public(look.address)
        if not address or not self.online:
            return {}
        if not re.search(r"\.(?:jpe?g|png|webp|gif|tiff?|avif|heic)$", urlsplit(address).path, re.IGNORECASE):
            label, hits = " ".join(look.target.label.split()).lower(), []
            for tag in re.findall(r"<img\b[^>]{1,4000}>", self.lookup.raw(address).decode("utf-8", "replace"), re.IGNORECASE):
                said = {k.lower(): unescape(a or b) for k, a, b in re.findall(r"([\w-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')", tag)}
                if label and " ".join(said.get("alt", "").split()).lower() == label and said.get("src"):
                    hits.append(urljoin(address, said["src"]))
            address = pages.public(hits[0]) if len(set(hits)) == 1 else ""
        body = self.lookup.raw(address) if address else b""
        if not body:
            return {}
        with tempfile.TemporaryDirectory(prefix="aurelia-") as folder:
            path = Path(folder) / re.sub(r"[^\w.-]", "_", address.rsplit("/", 1)[-1])[-80:]
            path.write_bytes(body)
            said = files.read(path)
        return {k: v for k, v in said.items() if k not in ("Changed", "Made", "Downloaded from")} | {"From": urlsplit(address).hostname or ""}

    def _ties(self, look: Look) -> list[str]:
        """Where this was met before: on the storyboard, on another page, in what was learned."""
        out, here = [], look.target.window
        first = re.split(r" or |, ", look.name)[0]
        note = self.knowledge.get(first)
        with self.braid._lock:
            for thread in self.braid.threads.values():
                if thread.name in here or tells_nothing(thread.name) or thread.name == OWN_DEEDS:
                    continue
                said = next((b.text for b in reversed(thread.beads) if re.search(rf"\b{re.escape(first)}s?\b", b.text, re.IGNORECASE)), "")
                title, words = re.sub(r"\W+", " ", thread.name).strip().lower(), re.sub(r"\W+", " ", said).strip().lower()
                if words and title and (words in title or title in words and len(words) < len(title) + 30):
                    continue                    # the window's own title, read there: that links nothing to anything
                if said or first.casefold() in (n.casefold() for n in thread.names):
                    out.append(f"{brief(thread.name)}: “{said[:110]}”" if said else brief(thread.name))
        if note and not out:
            out += [w for w in note.where if w not in here][:2]
        return out[:4]

    def _ties_of_spot(self, look: Look) -> list[str]:
        """What was read before is about this part of the world: which of it, and how far from here."""
        here, out = Place("here", lat=look.spot[0], lon=look.spot[1]), []
        with self.braid._lock:
            said = [(thread.name, " ".join(b.text for b in thread.beads)[:8000]) for thread in self.braid.threads.values() if thread.name not in look.target.window and not tells_nothing(thread.name) and thread.name != OWN_DEEDS]
        for name, text in said:
            near = sorted((distance_km(here, place), place) for place in find(text))[:1] if text else []
            if near and near[0][0] < 800:
                km, place = near[0]
                if km < 15 and place.name.lower() in name.lower():
                    continue                    # "One day in Istanbul: Istanbul is right here"
                out.append((km, f"{name}: {place.name} is {'right here' if km < 15 else f'{km:,.0f} km {heading(here, place)} of here'}"))
        return [words for _, words in sorted(out)][:3]

    # -- 2: looking it up
    def _research(self, look: Look) -> None:
        if look.about == "picture" and look.found is not None and not look.found.empty and look.asked_for == look.name:
            self._state(look, "ready")          # back on it: that was looked up already
            if self._still(look):
                self.standing = look
                self._put(look)
            return
        look.asked_for = look.name
        known = self.knowledge.get(look.name)
        if look.about in ("page", "error", "code", "sign") or look.name == "sign":      # nobody needs to be told what a sign is, only what it says
            pass
        elif look.about == "app":
            look.links = [("Its page", f"https://www.google.com/search?q={look.name.replace(' ', '+')}+official+site"), ("What is new", f"https://www.google.com/search?q={look.name.replace(' ', '+')}+release+notes")]
        elif self.online:
            self._state(look, "researching")
            if known is None and look.about == "picture":
                self._tell("notice", f"New to me: {look.name}. Researching it.")
            began = time.monotonic()
            look.found = self.lookup.aircraft(look.name) if look.about == "aircraft" else self.lookup.about(re.split(r" or |, ", look.name)[0], look.sort, news=False)
            if look.found.empty and look.about == "picture" and (exact := self._more_exact(look)):
                # "fox" is a family, a film studio and a river: the red fox she all but saw is one thing
                again = self.lookup.about(exact, look.sort, news=False)
                if not again.empty:
                    look.found = again
                    look.rows["Asked as"] = exact
            self.record.add("looked_up", name=look.name, sources=look.found.sources, title=look.found.title, empty=look.found.empty, ms=round((time.monotonic() - began) * 1000), of=look.record)
            if look.about == "map" and (around := self.lookup.around(*look.spot)):
                look.rows["Around here"] = ", ".join(around)
            if look.found.empty:
                self.knowledge.need(look.name, "I found nothing about it", "know")
            else:
                look.rows = {**look.rows, **({"In short": look.found.line} if look.found.line else {}), **look.found.facts}
                look.links += look.found.links
                self.knowledge.settle(look.name)
        else:
            self.knowledge.need(look.name, "Looking things up is turned off", "know")
        self.knowledge.met(look.name, look.sort, sentences(look.found.text) if look.found else "", look.target.window)
        if look.about not in ("page", "code") and look.sure != "likely":        # a guess is nothing to build on
            self.braid.add(subject_of(look.target.window, look.target.app) or look.target.app or "The desktop", f"{look.name}{f', {look.trait}' if look.trait else ''}", kind="seen", app=look.target.app)
        look.ties, look.depth = look.ties if look.about == "page" else (self._ties_of_spot(look) if look.about == "map" else []) + self._ties(look), 1
        self._state(look, "ready")
        if look.about == "page" and look.page.kind == "article":
            return                          # its windows come with what others wrote, after a longer rest
        if not self._still(look):
            return
        if not (look.found and not look.found.empty or look.rows):
            if look.about == "picture" and look.name and not look.told:      # nothing to show for it: she still says what she takes it for
                look.told.append(said := self._called(look))
                self._voice(look, (said))
            return
        self.standing = look
        self._put(look)

    @staticmethod
    def _called(look: Look) -> str:
        """What she takes it for, in a sentence, and how sure she is where that is in doubt."""
        name = look.name
        many = look.sort == "thing" and _PLURAL.search(name) is not None and name[1:].islower()
        said = f"{('These are' if many else 'This is') if look.sure != 'likely' else 'These look like' if many else 'This looks like'} {name.lower() if many else _an(name, look.sort)}" + (f", {look.trait}" if look.trait else "") + "."
        return said                             # "looks like" says that she is not sure. The figure stands in the box, and is said when asked for

    # -- 3: digging
    def _dig(self, look: Look) -> None:
        if look.dug and look.about == "picture":
            return
        kind = next((k for k in KINDS if look.about == "picture" and re.fullmatch(rf"(.* )?{k}", look.name.lower())), "")
        if kind and self.online:
            self._learn_kinds(look, kind)
        name = re.split(r" or |, ", look.name)[0]
        asked = None
        if look.found and look.about == "picture" and self.online and self._still(look) and not (look.sort in ("thing", "food") and name[1:].islower()):
            # A box or a hat is in no news worth telling. Asked while her eyes go over the picture: the one waits for
            # the network and the other for the processor.
            asked = threading.Thread(target=self._news_of, args=(look, name), name="aurelia-news", daemon=True)
            asked.start()
        if look.picture is not None and self._still(look) and (self.diver is None or not self.diver.abilities.has("finder")):
            def early(parts: list) -> None:
                """What the large pieces showed is up while the small ones are still being looked at."""
                if self.standing is look and self._still(look):
                    look.parts = [(self._made_by(look.picture, guess, box), box) for guess, box in parts]
                    self._put(look)
                    self._tell("state", look)
            look.parts = [(self._made_by(look.picture, guess, box), box) for guess, box in self.eyes.parts(look.picture, look.sight, still=lambda: self._still(look), first=early)]
        if asked is not None:
            asked.join(12)
        if look.about == "page" and self.online:
            self._dug.add(pages.public(look.address))
            look.found = Found(look.name, "page", look.name, look.page.about, text=look.page.text or look.page.about, page=look.page.address, sources=[look.page.site])
            look.found.news = [n for n in self.lookup.news(look.page.topic) if n["title"][:30].lower() != look.page.title[:30].lower() and same_story(n["title"], f"{look.page.title} {look.page.topic} {look.page.about}")] if look.page.topic else []
            if self._still(look):
                self.standing = look
        look.depth = 2
        if self.standing is look and self._still(look):
            self.record.add("dug", name=look.name, parts=[g.name for g, _ in look.parts], news=len(look.found.news) if look.found else 0, spots=len(look.found.spots) if look.found else 0, of=look.record)
            self._put(look)
            self._tell("state", look)
        look.dug = self._still(look)

    def _news_of(self, look: Look, name: str) -> None:
        try:
            if name.islower() and look.sort not in OWN_NEWS:       # what is written about cars or harbours anywhere is not about this one
                town = self.town()
                news = [n for n in self.lookup.news(f'"{name}" "{town}"', only=name) if town.lower() in n["title"].lower()] if town else []
            else:
                news = self.lookup.news_of(name, look.sort)
        except Exception as error:      # a thread of its own: nothing catches it further up
            log.debug("No news of %s: %s", name, error)
            return
        if look.found:
            look.found.news = news

    def _watch_it(self, look: Look) -> None:
        """A picture that moves is a video. What comes by in it is noted, for as long as one watches."""
        import cv2
        small = lambda picture: cv2.resize(cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY), (32, 32), interpolation=cv2.INTER_AREA).astype("float32")
        last, seen, still, moves = small(look.picture), [look.name], 0, 0
        while still < 4 and len(seen) < 12:
            with self._wake:
                self._wake.wait(6.0 if self.followed() else 1.3)      # where each thing in it is followed, that comes first
            got = self._see(look.area) if self._still(look) else None
            if got is None or not self._still(look):
                return
            now = small(got[0])
            moved, last = float(abs(now - last).mean()), now
            still = 0 if moved > 3 else still + 1
            moves = moves + 1 if moved > 3 else 0
            if moves < 2:                   # once is the next picture of a slide show
                continue
            if not look.moving:
                look.moving = True
                self._tell("moving", look)
            sight = self.eyes.see(got[0])
            name = sight.best.name if sight.sure == "sure" else ""
            if name and name.lower() not in PLAIN | PEOPLE and name not in seen:
                seen.append(name)
                look.rows = {"In the video": " → ".join(seen[-6:]), **{k: v for k, v in look.rows.items() if k != "In the video"}}
                self.record.add("watched", name=name, picture=got[1], of=look.record)
                self.braid.add(subject_of(look.target.window, look.target.app) or "A video", f"A video with {name} in it", kind="seen", app=look.target.app)
                self._tell("state", look)

    def _learn_kinds(self, look: Look, kind: str) -> None:
        """A database for this one kind of thing, got by herself, and a second look with it."""
        if kind.replace(" ", "-") not in self.eyes.packs:
            self._tell("notice", f"I know this is a {kind}, but not which. Getting every {kind} there is.")
            self.fetching = kind
            began = time.monotonic()
            try:
                names = self.lookup.kinds(kind, look.sort)
                if len(names) >= 8 and not self.eyes.can_name():
                    self.eyes.fetch_naming()
                added = self.eyes.add_pack(kind, names) if len(names) >= 8 else 0
            except (OSError, ValueError) as error:
                log.info("No names for %s: %s", kind, error)
                added = 0
            finally:
                self.fetching = ""
            self.record.add("learned", kind_of=kind, names=added, ms=round((time.monotonic() - began) * 1000), of=look.record)
            if not added:
                self.knowledge.need(f"kinds of {kind}", "I could not get a list of them", "names")
                return
            self._tell("notice", f"I can tell {added} kinds of {kind} apart now.")
        again = self.eyes.judge(look.sight.numbers)
        better = next((g for g in again.guesses if g.name.lower() != kind), None)
        if better and better.score > look.sight.guesses[0].score - 0.01:
            look.sight, look.name, look.sort, look.sure = again, better.name, "vehicle" if look.sort == "vehicle" else look.sort, "likely"
            self.record.add("named", name=look.name, sort=look.sort, sure="likely", after="learning", guesses=[[g.name, round(g.score, 3)] for g in again.guesses], of=look.record)
            look.found, look.rows = self.lookup.about(better.name, "", news=False), {}
            look.rows = {**({"In short": look.found.line} if look.found.line else {}), **look.found.facts}
            look.links = look.found.links
            self.knowledge.met(look.name, look.sort, sentences(look.found.text), look.target.window)
            self._state(look, "ready")

    # -- the windows
    def _put(self, look: Look) -> None:
        """Puts up what is known. The first time it is told window by window; what comes later is said when she is free."""
        self._show(self.scene(look))
        for sentence in look.unsaid:
            self._voice(look, (sentence))
        look.unsaid = []

    def scene(self, look: Look) -> dict:
        """Everything found so far, as windows. Sent again as more is found; those already there stay where they are."""
        found, name = look.found, look.name
        story = Story(look.story, name[:100], ttl_seconds=240)
        again = bool(look.told)

        def tell(sentence: str, window: str, beat: str = "", first: bool = False) -> None:
            if sentence in look.told:
                return
            look.told.append(sentence)
            at = time.monotonic()
            heard, self._said = at - self._said.get(sentence, -1e9) < 150, {**{k: t for k, t in self._said.items() if at - t < 150}, sentence: at}
            if heard and not first:                     # the same words a moment ago, from another look at the same thing: once is enough
                return
            if again:
                look.unsaid.append(sentence)
            elif not self.aloud(look):
                if first and not look.noted:
                    look.noted = True
                    self._tell("note", (look, sentence))     # quiet: what it is, in one line and without a sound. The rest stands in its window
            elif at < self.hold_until and not first or everyday and window in ("facts", "news") and not first:
                pass                                    # a question is being answered, or it is a car: what a car is, nobody needs to be told. It stands in the window
            else:
                story.say(sentence, window, beat) if beat else story.say(sentence, window)
        picture = found.picture if found and found.picture else ""
        guess = 0 < look.chance < 60                    # then nothing is built on it: no lecture, and no news
        everyday = look.about == "picture" and name.lower() in EVERYDAY
        said = self._called(look)
        if look.sort == "words" and look.detail is not None:
            said = f"It says {name.strip('“”')}."
        elif look.about == "words":
            said = f"Here is what I have on {_an(name, look.sort)}."
        elif look.saying:
            said = look.saying
        elif "Now" in look.rows:
            said = f"It is {look.rows['Now']}."
        elif look.about == "file":
            kind = look.file.get("Kind", "file")
            first = kind.split()[0] if kind.split() else ""
            an = first[:1].upper() in "AEFHILMNORSX" if first.isupper() and len(first) > 1 else first[:1].lower() in "aeio"
            said = f"This is {name}, {'a text file' if kind == 'TXT file' else ('an ' if an else 'a ') + kind}."
            if look.why_file == ICON:           # an icon says no more than this by itself: it is no answer that was looked up
                said = f"{said[:-1]}, {_size_of(look.file)}."
        seen, now = (brief(look.target.window) if look.about != "map" else "a map", name), time.monotonic()
        lately = look.same or not again and look.detail is None and now - self._lately.get(seen, -1e9) < (240 if look.about == "map" else 60)
        self._lately = {**{k: t for k, t in self._lately.items() if now - t < 240}, seen: now}
        if picture:
            story.card("picture", "image_canvas", (found.title or name)[:110], {"alt": (found.title or name)[:110], "image": picture, "caption": found.line[:200], "regions": []}, slot="primary_left")
        rows = {**({"How sure": doubt(look.chance)} if doubt(look.chance) else {}), **({"Or perhaps": look.sight.guesses[1].name} if look.sight and 0 < look.chance < 75 and len(look.sight.guesses) > 1 else {}), **{k[:60]: _clip(v) for k, v in list(look.rows.items())[:9]}}
        if look.whole:
            rows["Part of"] = _clip(look.whole.name)
        if look.trait:
            rows = {"It is": look.trait, **rows}
        if look.about == "game" and name in games.TIPS:
            story.card("tips", "steps", f"How to win at {name}"[:110], {"steps": [{"id": f"t{n}", "title": tip[:110]} for n, tip in enumerate(games.TIPS[name])]}, slot="primary_left")
            rows.pop("Tip", None)
        if look.ties:
            rows["Linked to"] = _clip("; ".join(look.ties))
        text = sentences(found.text, 2) if found and look.about != "page" else ""
        rows = {**({"About": _clip(text)} if text else {}), **rows}
        marks, notes = footnotes(look, rows)
        story.entity("facts", name[:110], "generic", name[:110], rows, subtitle=SHOWN.get(look.sort, look.sort.title())[:100], slot="secondary_right", severity="info", marks=marks, tags=notes)
        focus = "picture" if picture else "facts"
        if look.about == "map":
            place = Place("here", lat=look.spot[0], lon=look.spot[1])
            near = nearest(*look.spot)
            km = distance_km(place, near) if near else 0
            sight = next((s for s in sights() if distance_km(place, s) < 4), None)     # a place one goes to see is named before the town next to it
            said = f"This is {name}." if km < 12 else f"This is {km:,.0f} kilometres {heading(near, place)} of {name}."
            if sight is not None and sight.name != name:
                said = f"This is {sight.name}, {km:,.0f} kilometres {heading(near, place)} of {name}." if km >= 12 else f"This is {sight.name}, in {name}."
            if look.rows.get("Around here"):
                said += f" Around it: {_and(look.rows['Around here'].split(', ')[:2])}."
        if look.about == "page":
            said = f"I read the page. {(lambda called: called[:1].upper() + called[1:])(articles.site_name(look.page.site))} wrote this{f' on {_day(look.page.at)}' if look.page.at else ''}." if look.page.kind == "article" else f"I read the page: {name}."[:300]
            said = f"{mood.lead(look.mood, len(self._read))} {said}".strip()
        elif look.about == "error":
            said = f"That is a {name}. {look.rows.get('Means', '')}".strip()
        elif look.about == "code":
            said = f"This is {rows.get('Language', '')} code. " + (f"There is a problem in {rows['Problem']}." if "Problem" in rows else f"In it: {rows['In it']}." if "In it" in rows else "")
        elif look.about == "game":
            said = f"This is the game {name}. " + (games.TIPS[name][0] if name in games.TIPS else "I have its guides ready.")
        if lately:                                      # said a moment ago, of the same thing: the windows are enough
            look.told.append(said[:300])
            tell = lambda sentence, window, beat="", first=False: look.told.append(sentence)        # noqa: E731
        tell(said[:300], focus, first=True)
        if look.beside is not None:
            both = look.beside
            story.card("beside", "table", f"{both.one.site or 'This one'} | {both.two.site or 'The other'}"[:110], {"columns": ["What", (both.one.site or "This one")[:40], (both.two.site or "The other")[:40]], "rows": both.rows()[:14],
                                                                                                           "caption": "From both articles, word for word. What only one says is not thereby wrong."}, slot="primary_left")
            for piece in articles.spoken(both.words())[:3]:
                tell(piece, "beside")
        if text and not guess:
            tell(spoken(found.text), "facts")
        elif look.about == "app":
            tell(" ".join(f"{label} {_day(rows[key])}." for key, label in (("Made by", "Made by"),) if key in rows)[:300] or said, "facts")     # when it was installed and updated stands in its window: nobody wants that read out
        if look.file:
            self._file_window(look, story, tell)
        if found and found.spots:
            pins = [{"id": f"p{n}", "label": str(s["label"])[:60], "lat": s["lat"], "lon": s["lon"], "severity": "warning"} for n, s in enumerate(found.spots[:36])]
            routes = [{"from_pin": "p1", "to_pin": "p2", "label": ""}] if look.about == "aircraft" and len(pins) == 3 else []
            title = "Where it lives" if found.facts.get("Seen in") else "In the air now" if found.facts.get("In the air now") else "Where it is"
            story.card("where", "map_pin", title, {"pins": pins, "region": found.facts.get("Seen in", "")[:200], **({"routes": routes} if routes else {})}, slot="primary_left")
            if found.facts.get("Seen in"):
                tell(f"It has been seen in {_and(found.facts['Seen in'].split(', ')[:3])}.", "where")
        if look.ties and look.beside is None:           # two articles on one story: the comparison has said it
            tell(f"{'This touches something you read' if look.about in ('page', 'map') else 'You met this before'}: {look.ties[0].replace('“', '').replace('”', '')}."[:300], "facts")
        if found and found.news:
            story.timeline("news", ("Others on this" if look.about == "page" else f"In the news: {name}")[:110], [{"id": f"n{n}", "ts": (row["at"] or "lately")[:40], "label": f"{row['title']}  ·  {row['source']}"[:160], "severity": "info"} for n, row in enumerate(found.news[:5])], slot="secondary_right")
            if not guess:
                tell(f"{'Others on this' if look.about == 'page' else 'In the news'}: {found.news[0]['title'].rstrip('.')}, says {found.news[0]['source']}."[:300], "news", "n0")
        if look.deeper:
            more = {k[:60]: _clip(str(v)) for k, v in list(look.deeper.items())[:12]}
            marks, notes = footnotes(look, more)
            story.entity("deeper", "Going deeper", "generic", "Going deeper", more, subtitle="the longer you look", slot="secondary_right", severity="info", marks=marks, tags=notes)
        if look.parts and look.jpeg and not look.details:
            height, width = look.picture.shape[:2]
            regions = [{"id": f"r{n}", "label": g.name[:60], "x": x / width, "y": y / height, "w": min(w / width, 1 - x / width), "h": min(h / height, 1 - y / height)} for n, (g, (x, y, w, h)) in enumerate(look.parts)]
            story.card("parts", "image_canvas", "What is in it", {"alt": "What is in it", "image": "data:image/jpeg;base64," + base64.b64encode(look.jpeg).decode(), "caption": ", ".join(g.name for g, _ in look.parts)[:200], "regions": regions}, slot="float_anchor")
            tell(f"In the picture I also see {_and([_an(g.name) for g, _ in look.parts[:4]])}.", "parts")
        actions = self.actions(look)
        # A photo can be asked where it was taken with one press, and not only in words.
        asks = {"where_taken": "Where was this taken?"} if photo_of_a_place(look) else {}
        if actions or asks:
            story.actions("do", "Go further", {**{key: label for key, (label, _) in list(actions.items())[:5 if asks else 6]}, **asks}, primary=next(iter(actions), "where_taken"))
        for source in (found.sources if found else ["This computer"]):
            story.source(source[:100])
        return story.build()

    def _file_window(self, look: Look, story: Story, tell: Callable) -> None:
        """Kept apart from what she saw, and marked as what it is."""
        rows = {k: v for k, v in look.file.items() if k not in ("File",)}
        if look.about != "file":
            story.entity("file", look.file["File"][:110], "generic", "What the file says", {k[:60]: _clip(v) for k, v in [*list(rows.items())[:11], ("Read because", look.why_file)]}, subtitle="from the file, not from looking", slot="secondary_right", severity="info")
        where, when = look.file.get("Where"), look.file.get("Taken") or look.file.get("Recorded")
        parts = [*([f"on {when[:10]}"] if when and re.match(r"\d{4}-\d\d-\d\d", when) else []), *([f"near {where}"] if where and not where.startswith("far") else []), *([f"with a {look.file['Camera']}"] if look.file.get("Camera") else [])]
        if look.why_file == ICON and not where and not when:
            return
        lead = {ICON: "It says", ASKED: "The file says", "looking did not tell me": "Looking did not tell me, so I read the file. It says"}.get(look.why_file, "I was not sure, so I read the file as well. It says")
        window = "facts" if look.about == "file" else "file"
        if parts:
            tell(f"{lead} this was made {' '.join(parts)}."[:300], window)
        elif title := look.file.get("Title") or look.file.get("Description"):
            agrees = look.sight is not None and any(g.name.lower() in title.lower() for g in look.sight.guesses[:3])
            tell(f"{lead} {title[:120]}." + (" That fits what I saw." if agrees else ""), window)
        else:
            tell(f"{lead}: {look.file.get('Kind', 'file')}, {look.file.get('Measures') or look.file.get('Length') or look.file.get('Pages', '') and look.file['Pages'] + ' pages' or look.file.get('Lines', '') and look.file['Lines'] + ' lines' or look.file['Size']}, changed {look.file.get('Changed', 'at an unknown time')[:10]}."[:300], window)
        if look.file.get("Made by AI", "").startswith("yes"):
            tell("The file says that an AI made this picture.", window)
        if look.file.get("Careful"):
            tell(look.file["Careful"], window)
        if (spot := files.spot_of(look.file)) and not (look.found and look.found.spots):
            story.card("where", "map_pin", "Where the file says it was made", {"pins": [{"id": "p0", "label": look.file.get("Where", "")[:60] or "here", "lat": spot[0], "lon": spot[1], "severity": "warning"}], "region": ""}, slot="primary_left")

    def of_window(self, story: str) -> Optional[Look]:
        """The look a window of hers is about, whatever the reticle is on by now."""
        return next((l for l in (self.look, self.standing, *self._dived[::-1]) if l is not None and l.story == story and (l.whole or l).picture is not None), None)

    @staticmethod
    def actions(look: Look) -> dict[str, tuple[str, str]]:
        """What can be opened: an id, its label and the address."""
        news = [("Read the news", look.found.news[0]["link"])] if look.found and look.found.news else []
        wares = [g.name for g, _ in look.parts if g.sort in WARES][:1] or ([look.name] if look.sort in WARES and look.about == "picture" else [])
        wares = [w for w in wares if not any(piece.strip().lower() in NOT_WARES for piece in re.split(r" or |, ", w))]
        links = list({label: (label, address) for label, address in look.links[::-1]}.values())[::-1]       # each once, though two sources gave it
        links = [*links[:6 - len(news) - 2 * len(wares)], *news]
        for ware in wares:
            links += [(f"{label}: {ware}"[:46], address) for label, address in shop_links(ware)]
        return {f"go{n}": (label, address) for n, (label, address) in enumerate(links[:6]) if address.startswith("https://")}

    # -- learning from the person
    def call_it(self, name: str) -> bool:
        """The person says what this is. It is known by that name from now on."""
        # On the door handle of a car "that is a BMW" names the car.
        look = next((l for l in (self.look, self.look.whole if self.look else None, self.standing, self.standing.whole if self.standing else None) if l is not None and l.sight), None)
        if look is None or look.sight is None or look.sight.numbers is None:
            return False
        self.eyes.learn(name, look.sight.numbers)
        self.knowledge.met(name, "own", f"You told me this is {name}.", look.target.window).keep = "asked"
        self.record.add("taught", name=name, before=look.name, of=look.record)
        if look.name and look.name.lower() != name.lower():
            self.eyes.refuse(re.split(r" or |, ", look.name)[0], look.sight.numbers)
        look.name, look.sort, look.sure = name, "own", "sure"
        self._state(look, "named")
        return True

    def corrected(self) -> Optional[Look]:
        """The one a correction is about: what is looked at, or else what the windows are about."""
        look = self.look if self.look and self.look.name else self.standing
        return look if look is not None and look.name else None

    def unnamed(self) -> Optional[Look]:
        """The picture that is looked at now, when she has not said what it shows: then no earlier answer is meant."""
        look = self.look
        return look if look is not None and look.about in ("picture", "") and look.picture is not None and not look.refused and (look.sure == "no" or not look.name) else None

    def wrong(self) -> Optional[tuple[Look, str]]:
        """"That is wrong." The name goes, and does not come back for this picture; the next guess takes its place.
        Gives what it was called before, or None when there is nothing to correct."""
        look = self.corrected()
        if look is None or look.about not in ("picture", "aircraft", "detail"):
            return None
        before = look.name
        first = re.split(r" or |, ", before)[0]
        look.refused.append((before, look.sort, look.sure, look.trait, dict(look.rows), list(look.links), look.found, look.better, look.about, look.sight))
        self.record.add("corrected", name=before, chance=look.chance, by="the person", of=look.record)
        self.knowledge.need(first, "You told me that I had this wrong", "know")
        if look.detail is not None:
            look.detail.vain, look.detail.chance = True, 0
            look.name, look.sure, look.rows, look.links, look.found = "", "no", {}, [], None
            return look, first
        sight = look.sight
        if sight is None or sight.numbers is None:
            look.name, look.sure = "", "no"
            return look, first
        self.eyes.refuse(first, sight.numbers)
        said = {r[0] for r in look.refused} | {re.split(r" or |, ", r[0])[0] for r in look.refused}
        again = self.eyes.judge(sight.numbers, 12)
        if look.track is not None:              # it is a car all the same
            again = fitting(again, look.target.extra.get("kind", ""))
        left = tuple(g for g in again.guesses if g.name not in said and g.name.lower() not in PLAIN | PEOPLE | OF_SCREENS)
        look.sight = replace(again, guesses=left[:5])
        look.about, look.better, look.rows, look.links, look.found, look.ties, look.origins = "picture", 0, {}, [], None, [], {}
        look.details, look.deeper, look.told, look.unsaid, look.parts, look.trait = [], {}, [], [], [], ""
        look.layers, look.dug = set(), False
        if look.sight.sure == "no" or look.sight.best is None:
            look.name, look.sure = "", "no"
            return look, first
        look.name, look.sort, look.sure = look.sight.best.name, look.sight.best.sort, "likely"      # she was sure before, too
        look.trait = self.eyes.traits(look.sight)
        return look, first

    def right(self) -> Optional[Look]:
        """"It was right." The last correction is taken back."""
        look = next((l for l in (self.look, self.standing) if l is not None and l.refused), None)
        if look is None:
            return None
        before = look.refused.pop()
        look.name, look.sort, look.sure, look.trait, look.rows, look.links, look.found, look.better, look.about, look.sight = before
        first = re.split(r" or |, ", look.name)[0]
        if look.detail is not None:
            look.detail.vain = False
        if look.sight is not None and look.sight.numbers is not None:
            self.eyes.allow(first, look.sight.numbers)
        self.record.add("corrected", name=first, by="the person", back=True, of=look.record)
        look.told = []
        return look

    def again(self, look: Look) -> None:
        """All about it under its new name. On a thread of its own."""
        def work() -> None:
            if look.track is None and look is self.look:
                self._state(look, "researching")
            first = re.split(r" or |, ", look.name)[0]
            if look.found is None and self.online:
                look.found = self.lookup.about(first, look.sort, news=False)
                self.record.add("looked_up", name=first, sources=look.found.sources, empty=look.found.empty, of=look.record)
                look.rows |= {**({"In short": look.found.line} if look.found.line else {}), **look.found.facts}
                look.links = [*look.found.links, *look.links]
                if look.sort == "car" and self.diver is not None:
                    self.diver._car(look)
            look.ties = self._ties(look)
            look.state = "ready"
            if not look.name:                   # the person refused this name too, while it was looked up: there is nothing to show
                return
            self.standing = look
            self._put(look)
            self._tell("state", look)
        quiet.start(threading.Thread(target=work, name="aurelia-again", daemon=True))


def _clip(text: str, most: int = 158) -> str:
    """As much of it as a card's row takes, ending with a word."""
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


#: Earrings, trousers or an overskirt. Not a lens, a bus or a cactus.
_PLURAL = re.compile(r"^(?!.*\b(?:lens|gas|bus|canvas|atlas|chess|tennis|christmas|news)\b)(?:[\w-]+ )*[\w-]+(?<![sui])s(?: or .*)?$", re.IGNORECASE)


_FROM = {"African", "American", "Arctic", "Asian", "Atlantic", "Australian", "Bengal", "Canadian", "Chinese", "Egyptian", "English", "Eurasian", "European", "French", "German",
         "Indian", "Japanese", "Mexican", "Pacific", "Persian", "Siberian", "Common", "Central", "Eastern", "Western", "Northern", "Southern", "Great", "Giant", "Lesser"}


#: Said with "the": there is one of each.
_THE = {"moon": "Moon", "sun": "Sun", "earth": "Earth", "recycle bin": "Recycle Bin", "start menu": "Start menu", "milky way": "Milky Way", "aurora borealis": "aurora borealis",
        "hubble space telescope": "Hubble Space Telescope", "international space station": "International Space Station", "james webb space telescope": "James Webb Space Telescope",
        "space shuttle": "Space Shuttle"}
#: Kinds of which a name with a capital is one of many: a Mercedes Sprinter, a Boeing 747, a Golden Retriever, an Alpine ibex.
_ONE_OF = {"vehicle", "car", "van", "truck", "bus", "train", "tram", "aircraft", "plane", "helicopter", "boat", "ship", "motorcycle", "bicycle", "dog", "cat", "bug", "bird", "thing"}
_NO_ARTICLE = {"Santa Claus"}
#: One thing, though it ends like many.
_ONE = ("lens", "chaos", "compass", "tennis", "cosmos", "series", "class", "pyrenees", "flandres", "bruxellois", "malinois", "asparagus", "cactus", "bus", "rhinoceros", "hippopotamus", "octopus", "platypus")
_YOU = re.compile(r"(?:u(?:ni(?!n|m)|s(?:e|u|a|b)|t(?:i|e|o)|k|ra|ri|ro|bi)|eu|ew|one\b|once\b)", re.IGNORECASE)        # a unicorn, a user, a ukulele, a euro, a one-way sign
_AS_WORDS = {"RAM", "ROM", "SIM", "LAN", "NAS", "NAT", "MAC", "HUD", "SAT", "MOD", "NAV", "HEX", "LIDAR", "RADAR", "LASER", "NASA", "NATO", "FIFA", "MIDI", "SCSI", "RAID", "SWAT", "NASCAR"}
_SILENT = re.compile(r"(?:hour|honest|honou?r|heir)", re.IGNORECASE)


def a_or_an(name: str) -> str:
    """"a" or "an", by how the name begins when it is said: an SUV, an F-22, an hour, a unicorn, a TGV."""
    first = name.split()[0] if name.split() else ""
    head = re.split(r"[-\d]", first)[0]
    if not head and first[:1].isdigit():
        return "an" if re.match(r"8|11(?!\d{3})|18(?!\d{2})", first) else "a"          # an 8-ball, an 11-seater, an 18-wheeler
    if head.isupper() and head not in _AS_WORDS and (len(head) <= 3 or not re.search(r"[AEIOUY]", head[:3])):
        return "an" if head[0] in "AEFHILMNORSX" else "a"          # spelt out, letter by letter: an SUV, an LED, an HDMI cable
    if _SILENT.match(first):
        return "an"
    return "an" if first[:1].lower() in "aeiou" and not _YOU.match(first) else "a"


def _an(name: str, sort: str = "") -> str:
    """With its article, where a name wants one."""
    low = re.sub(r"(?<=\w) planet$", "", name.strip())      # "Mercury planet" is how a list tells it from the metal
    if low.lower() in _THE:
        return f"the {_THE[low.lower()]}"
    last = low.lower().split()[-1] if low.split() else ""
    whole, both = low.lower(), " ".join(low.lower().split()[-2:])
    stuff = whole in _STUFF or both in _STUFF or last in _STUFF and low[1:].replace(" ", "").isalpha() and (sort in ("thing", "food", "plant", "sky", "") or last in _HERDS)
    if last == "glass" and whole != "glass" and both not in ("stained glass", "frosted glass", "broken glass"):
        stuff = False                           # a wine glass is one thing, stained glass is stuff
    if stuff and not (sort == "animal" and last in _ALSO_ONE or " of " in whole):       # a chicken, an ear of corn
        return low.lower()
    if low in _NO_ARTICLE:
        return low
    one = lambda: f"{a_or_an(low)} {low}"       # noqa: E731
    if len(low.split()) > 1 and low.split()[0] in _FROM and " ".join(low.split()[1:]).islower() and not low.endswith("s"):
        return one()                            # an Asian elephant, an African rock python
    if low[1:].islower() and low.split()[0] in _MAKER_WORDS:
        return one()
    if sort == "thing" and low[1:].islower() and re.sub(r"[ -]", "", low).isalpha():
        low = low.lower()                       # "Box" is how a list wrote it
    head = (re.split(r" (?:of|with|in|on) ", low.lower())[0].split() or [last])[-1]       # a chest of drawers is one chest, a harbour with boats one harbour
    several = re.search(r"[^suia]s$", head) is not None and head not in _ONE or head == "maracas"      # a minibus is one, and so is a cactus
    if sort == "car" and low[:1].isupper():
        several = False                         # a BMW 3 Series, a Citroën DS
    if low[:1].isupper() and sort in _ONE_OF and not several:
        return one()
    if low[:1].isupper() and not several and len(low.split()) > 1 and low.split()[-1].islower() and sort in ("animal", "plant", "sky", "food", "scene", "place") and not low.lower().startswith(("the ", "a ", "an ")):
        return one()                            # an Alpine ibex, a Komodo dragon, a Venus flytrap, a Mars rover: named after a place, and one of many
    if low[:1].isupper() and sort in ("animal", "plant") and not several and (len(low.split()) == 1 or sort == "animal" and low.split()[0] in _FROM):
        return one()                            # a Stegosaurus, an Egyptian Mau
    if sort == "sky" and re.match(r"SpaceX |Saturn V\b", low):
        return one()
    if not low or low[0].isupper() or low.lower().startswith(("the ", "a ", "an ")) or several:
        return low
    return one()


def _day(text: str) -> str:
    """"2026-12-14" as one says it."""
    found = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)(?:[ T].*)?", text)
    return f"{int(found[3])} {MONTH_NAMES[int(found[2]) - 1]} {found[1]}" if found and 1 <= int(found[2]) <= 12 else text


def _size_of(file: dict[str, str]) -> str:
    held = next((f"{file[key]}{more}" for key, more in (("Measures", ""), ("Length", ""), ("Pages", " pages"), ("Lines", " lines"), ("Size", "")) if file.get(key)), "")
    return ", ".join(filter(None, [held, f"changed on {_day(file['Changed'])}" if file.get("Changed") else ""]))


def _and(words: list[str]) -> str:
    return " and ".join([", ".join(words[:-1]), words[-1]] if len(words) > 1 else words)
