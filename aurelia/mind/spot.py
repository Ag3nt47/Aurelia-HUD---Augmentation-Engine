"""The last steps to a place: where the names in a picture come together, and which way the camera looked.

A street and a shop, or a road's number and a town: each is found in many places, and together in one. OpenStreetMap is
asked for the names, and for nothing else; the picture stays here. Then photos that others took around that spot are
fetched and laid beside this one. Where enough of the same corners and edges are found in both, it is the same place,
and the angle between the two pictures tells where the camera looked.

Only called when the person asks where a picture was taken, and never for a person or a home (``deduce.may_go_closer``).
"""

from __future__ import annotations

import json
import logging
import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional, Sequence

import numpy as np

from .fetch import get, get_json
from .places import Place, distance_km

SEARCH = "https://nominatim.openstreetmap.org/search"
NEAR = "https://overpass-api.de/api/interpreter"
VIEWS = "https://api.panoramax.xyz/api/search"
COMMONS = "https://commons.wikimedia.org/w/api.php"
TOGETHER_KM = 0.35              # names this near to each other are of one scene
SAME, SURE = 18, 35             # corners two pictures must share to be of one place, and to be so beyond doubt
log = logging.getLogger("aurelia.mind")
Get = Callable[..., Any]


@dataclass
class Meeting:
    """Where the names come together."""

    lat: float
    lon: float
    names: list[str]                            # which of them were found there
    others: int = 0                             # how many other places would do as well
    road: str = ""


@dataclass
class View:
    """A photo that somebody else took there."""

    lat: float
    lon: float
    picture: str                                # its address
    source: str
    heading: Optional[float] = None             # degrees from north, of its middle
    wide: float = 70.0                          # degrees from its left edge to its right
    page: str = ""
    by: str = ""


@dataclass
class Match:
    view: View
    shared: int                                 # corners found in both
    heading: Optional[float] = None             # where this picture's camera looked
    others: list = field(default_factory=list)  # further photos that show the same place


def _where(lat: float, lon: float) -> Place:
    return Place("", lat=lat, lon=lon, exact=True)


def _apart(a: tuple[float, float], b: tuple[float, float]) -> float:
    return distance_km(_where(*a), _where(*b))


def candidates(names: Sequence[str], country: str, ask: Get = get_json) -> dict[str, list[dict]]:
    """Everywhere in the country that each name is found."""
    out: dict[str, list[dict]] = {}
    for name in list(dict.fromkeys(names))[:5]:
        try:
            found = ask(SEARCH, {"q": name, "countrycodes": country.lower(), "format": "jsonv2", "limit": 30, "dedupe": 1}, pause=1.1)
        except (OSError, ValueError) as error:
            log.info("The map was not reached: %s", error)
            continue
        out[name] = [{"lat": float(f["lat"]), "lon": float(f["lon"]), "name": str(f.get("display_name", ""))[:160], "kind": f"{f.get('category', '')}/{f.get('type', '')}"}
                     for f in found if isinstance(f, dict) and "lat" in f and "lon" in f][:30]
    return out


def meet(found: dict[str, list[dict]], near: Optional[Place] = None, within: float = 0.0, together: float = 1.5) -> Optional[Meeting]:
    """The place where the most of the names are close to each other, nearest to where it should be."""
    spots = [(name, f["lat"], f["lon"]) for name, all_ in found.items() for f in all_]
    if near is not None and within:
        spots = [s for s in spots if _apart((s[1], s[2]), (near.lat, near.lon)) <= max(within, 5) * 1.5]
    ranked = []
    for _, lat, lon in spots:
        here = {name: min(((_apart((lat, lon), (a, b)), a, b) for other, a, b in spots if other == name), default=(9e9, 0, 0)) for name in found}
        close = {name: v for name, v in here.items() if v[0] <= together}
        ranked.append((-len(close), sum(v[0] for v in close.values()), lat, lon, tuple(close), tuple(v[1:] for v in close.values())))
    if not ranked:
        return None
    ranked.sort(key=lambda r: r[:2])
    most, _, _, _, names, points = ranked[0]
    lat, lon = (sum(p[n] for p in points) / len(points) for n in (0, 1))
    others: list[tuple[float, float]] = []
    for r in ranked[1:]:
        if r[0] == most and _apart((r[2], r[3]), (lat, lon)) > 2 * together and all(_apart((r[2], r[3]), o) > 2 * together for o in others):
            others.append((r[2], r[3]))
    return Meeting(lat, lon, list(names), len(others))


_SAFE = re.compile(r"[^\w\s'’.&-]")


def narrow(meeting: Meeting, names: Sequence[str], radius_m: int = 1500, ask: Get = get) -> Meeting:
    """The very corner: the names once more, with the shape of every street, around where they come together."""
    said = [n for n in (_SAFE.sub(" ", n).strip() for n in names) if len(n) > 2][:5]
    if not said:
        return meeting
    each = "".join(f'nwr["{key}"~"^{re.escape(n).replace(chr(92) + " ", " ")}$",i](around:{radius_m},{meeting.lat:.5f},{meeting.lon:.5f});' for n in said for key in ("name", "ref"))
    try:
        reply = json.loads(ask(NEAR, {"data": f"[out:json][timeout:12];({each});out tags geom 120;"}, pause=1.0, timeout=15.0))
    except (OSError, ValueError) as error:
        log.warning("The streets were not reached: %s", error)
        return meeting
    points: dict[str, list[tuple[float, float]]] = {}
    road = ""
    for thing in reply.get("elements", []):
        tags = thing.get("tags", {})
        name = next((n for n in said if n.lower() in (str(tags.get("name", "")).lower(), str(tags.get("ref", "")).lower())), None)
        if name is None:
            continue
        shape = [(p["lat"], p["lon"]) for p in thing.get("geometry", []) if p] or ([(thing["lat"], thing["lon"])] if "lat" in thing else [])
        points.setdefault(name, []).extend(_closer(shape))
        if tags.get("highway"):
            road = road or str(tags.get("name") or tags.get("ref"))
    if not points:
        return meeting
    if len(points) == 1:
        all_ = next(iter(points.values()))
        if max(_apart(all_[0], p) for p in all_) > 0.3:         # a long street, and nothing says where on it
            return Meeting(meeting.lat, meeting.lon, meeting.names, meeting.others, road)
        return Meeting(*all_[0], list(points), meeting.others, road)
    few = min(points, key=lambda n: len(points[n]))
    best = min(points[few], key=lambda p: sum(min(_apart(p, q) for q in points[n]) for n in points if n != few))
    near = [min(points[n], key=lambda q: _apart(best, q)) for n in points]
    if max(_apart(best, q) for q in near) > TOGETHER_KM:
        return Meeting(meeting.lat, meeting.lon, meeting.names, meeting.others, road)
    return Meeting(sum(p[0] for p in near) / len(near), sum(p[1] for p in near) / len(near), list(points), meeting.others, road)


def _closer(shape: list[tuple[float, float]], step_km: float = 0.03) -> list[tuple[float, float]]:
    """A street's line as points no further than 30 m apart."""
    out = shape[:1]
    for a, b in zip(shape, shape[1:]):
        parts = min(60, max(1, math.ceil(_apart(a, b) / step_km)))
        out += [(a[0] + (b[0] - a[0]) * n / parts, a[1] + (b[1] - a[1]) * n / parts) for n in range(1, parts + 1)]
    return out


# -- photos taken around there
def views(lat: float, lon: float, radius_m: int = 120, most: int = 24, ask: Get = get_json) -> list[View]:
    """Street pictures from Panoramax, which know where they looked, and photos from Wikimedia Commons, some of which do."""
    out: list[View] = []
    up, side = radius_m / 111_320, radius_m / (111_320 * max(0.1, math.cos(math.radians(lat))))
    try:
        found = ask(VIEWS, {"bbox": f"{lon - side:.6f},{lat - up:.6f},{lon + side:.6f},{lat + up:.6f}", "limit": 60})
        for f in found.get("features", []):
            says, files = f.get("properties", {}), f.get("assets", {})
            address = (files.get("sd") or files.get("hd") or {}).get("href", "")
            if not address.startswith("https://"):
                continue
            field_ = (says.get("pers:interior_orientation") or {}).get("field_of_view")
            by = next((str(p.get("name", "")) for p in f.get("providers", []) if p.get("name")), "")
            out.append(View(float(f["geometry"]["coordinates"][1]), float(f["geometry"]["coordinates"][0]), address, "Panoramax", says.get("view:azimuth"), float(field_ or 70), by=by[:60]))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        log.info("No street pictures: %s", error)
    try:
        found = ask(COMMONS, {"action": "query", "format": "json", "generator": "geosearch", "ggscoord": f"{lat:.6f}|{lon:.6f}", "ggsradius": max(150, radius_m), "ggslimit": 30, "ggsnamespace": 6,
                              "ggsprimary": "all", "prop": "imageinfo|coordinates", "iiprop": "url|mime|user", "iiurlwidth": 1024, "coprop": "type|name"})
        for page in (found.get("query", {}).get("pages", {}) or {}).values():
            info, at = (page.get("imageinfo") or [{}])[0], (page.get("coordinates") or [{}])[0]
            if str(info.get("mime", "")) == "image/jpeg" and info.get("thumburl", "").startswith("https://") and "lat" in at:
                out.append(View(float(at["lat"]), float(at["lon"]), info["thumburl"], "Wikimedia Commons", None, 60.0, info.get("descriptionurl", ""), str(info.get("user", ""))[:60]))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        log.info("No photos from there: %s", error)
    # some of every direction, and not twenty from one drive past
    kept: list[View] = []
    for view in sorted(out, key=lambda v: _apart((v.lat, v.lon), (lat, lon))):
        twin = any(v.source == view.source and v.heading is not None and view.heading is not None and abs((v.heading - view.heading + 180) % 360 - 180) < 20
                   and _apart((v.lat, v.lon), (view.lat, view.lon)) < 0.006 for v in kept)
        if not twin:
            kept.append(view)
    return kept[:most]


def _corners(picture: np.ndarray, longest: int) -> tuple[Any, Any, tuple[int, int]]:
    import cv2
    ratio = min(1.0, longest / max(picture.shape[:2]))
    small = cv2.resize(picture[..., :3], None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA) if ratio < 1 else picture[..., :3]
    points, looks = cv2.SIFT_create(4000, contrastThreshold=0.02).detectAndCompute(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), None)
    if looks is not None:                       # their roots compare better than the numbers themselves
        looks = np.sqrt(looks / np.maximum(1e-6, looks.sum(1, keepdims=True)))
    return points, looks, small.shape[:2]


def _bearing(x: np.ndarray, width: float, wide: float) -> np.ndarray:
    """Degrees to the right of a picture's middle. A picture that goes all the way round is flat in degrees."""
    share = x / width - 0.5
    return share * wide if wide > 180 else np.degrees(np.arctan(2 * share * math.tan(math.radians(wide / 2))))


def plain_view(whole: np.ndarray, turned: float, wide: float = 90.0, size: tuple[int, int] = (1000, 750), up: float = 0.0) -> np.ndarray:
    """What a plain camera sees in a picture that goes all the way round, so many degrees to the right of its middle."""
    import cv2
    w, h = size
    f = w / 2 / math.tan(math.radians(wide / 2))
    x, y = np.meshgrid(np.arange(w) - w / 2, np.arange(h) - h / 2)
    side = np.degrees(np.arctan2(x, f)) + turned
    high = np.degrees(np.arctan2(y, np.hypot(x, f))) - up
    each = whole.shape[1] / 360
    return cv2.remap(whole, (((side / 360 + 0.5) % 1) * whole.shape[1]).astype(np.float32), (whole.shape[0] / 2 + high * each).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def _pairs(looks: np.ndarray, theirs: np.ndarray, points: Any, others: Any) -> tuple[np.ndarray, np.ndarray]:
    import cv2
    one_each: dict[int, Any] = {}
    for m, *n in cv2.BFMatcher().knnMatch(looks.astype(np.float32), theirs.astype(np.float32), k=2):
        if n and m.distance < 0.78 * n[0].distance and (m.trainIdx not in one_each or m.distance < one_each[m.trainIdx].distance):
            one_each[m.trainIdx] = m
    pairs = list(one_each.values())
    return np.float32([points[m.queryIdx].pt for m in pairs]).reshape(-1, 2), np.float32([others[m.trainIdx].pt for m in pairs]).reshape(-1, 2)


def _turn(a: np.ndarray, b: np.ndarray, size: tuple[int, int], their_size: tuple[int, int], wide: float, their_wide: float) -> Optional[tuple[float, int]]:
    """How far to the right this camera was turned from the other one, in degrees, and how many corners say so. What is near
    shifts when one takes a step to the side, and what is far does not: the two are told apart by the geometry of the pair."""
    import cv2
    rays = []
    for points, (height, width), open_ in ((a, size, wide), (b, their_size, their_wide)):
        f = width / 2 / math.tan(math.radians(open_ / 2))
        rays.append(((points - np.array([width / 2, height / 2], np.float32)) / f).astype(np.float64))
    if len(a) < 12:
        return None
    way, good = cv2.findEssentialMat(rays[0], rays[1], np.eye(3), method=cv2.USAC_MAGSAC, prob=0.999, threshold=0.004)
    if way is None or way.shape != (3, 3):
        return None
    many, turned, _, good = cv2.recoverPose(way, rays[0], rays[1], np.eye(3), mask=good)
    ahead = turned @ np.array([0.0, 0.0, 1.0])      # where this camera looked, as the other one sees it
    same, flat = cv2.findHomography(rays[0], rays[1], cv2.USAC_MAGSAC, 0.004)
    if same is not None and flat is not None and int(flat.sum()) > 0.75 * max(1, many):       # both stood on one spot, or all of it is one wall: then the middle says it
        there = same @ np.array([0.0, 0.0, 1.0])
        if there[2] > 0 and abs(there[0] / there[2]) < 3 and int(many) < 0.6 * int(flat.sum()):
            return math.degrees(math.atan2(there[0], there[2])), int(flat.sum())
    return (math.degrees(math.atan2(ahead[0], ahead[2])), int(many)) if many >= 10 else None


def compare(ours: tuple, view: View, theirs: np.ndarray, wide: float = 68.0) -> Match:
    """Lays a photo from there beside this one: how many corners they share, and where this one's camera looked."""
    import cv2
    points, looks, size = ours
    width = size[1]
    others, their_looks, their_size = _corners(theirs, 2048 if view.wide > 180 else 1100)
    if looks is None or their_looks is None or len(others) < 8 or len(points) < 8:
        return Match(view, 0)
    a, b = _pairs(looks, their_looks, points, others)
    if len(a) < 8:
        return Match(view, 0)
    _, good = cv2.findFundamentalMat(a, b, cv2.USAC_MAGSAC, 2.5, 0.999, 5000)
    if good is None:
        return Match(view, 0)
    good = good.ravel() > 0
    # what fits by chance lies on few spots: the shared corners have to be spread over the picture
    cells = {(int(x // (width / 8)), int(y // (width / 8))) for x, y in a[good]}
    shared = int(good.sum()) if len(cells) >= 5 else 0
    if not shared:
        return Match(view, 0)
    heading = None
    if view.heading is not None and shared >= SAME:
        if view.wide > 180:                     # look again, straight at it: a plain picture lets the angle be worked out
            at = np.radians(_bearing(b[good, 0], their_size[1], view.wide) - _bearing(a[good, 0], width, wide))
            middle = math.degrees(math.atan2(float(np.median(np.sin(at))), float(np.median(np.cos(at)))))
            others, their_looks, their_size = _corners(plain_view(theirs, middle), 1100)
            if their_looks is not None and len(others) >= 8:
                turn = _turn(*_pairs(looks, their_looks, points, others), size, their_size, wide, 90.0)
                heading = (view.heading + middle + turn[0]) % 360 if turn is not None and abs(turn[0]) < 60 else None
        else:
            turn = _turn(a, b, size, their_size, wide, view.wide)
            heading = (view.heading + turn[0]) % 360 if turn is not None and abs(turn[0]) < 90 else None
    return Match(view, shared, heading)


def agreed(matches: Sequence[Match]) -> Optional[float]:
    """The direction that two photos give, or one that shares a great deal. The compass in a camera is often off."""
    told = [m for m in matches if m.heading is not None]
    best: list[Match] = []
    for m in told:
        same = [o for o in told if abs((o.heading - m.heading + 180) % 360 - 180) <= 25]
        if sum(o.shared for o in same) > sum(o.shared for o in best):
            best = same
    if not best or len(best) < 2 and best[0].shared < 3 * SURE:
        return None
    x, y = (sum(o.shared * way(math.radians(o.heading)) for o in best) for way in (math.cos, math.sin))
    return math.degrees(math.atan2(y, x)) % 360


def beside(picture: np.ndarray, others: Iterable[View], fetch: Get = get, enough: Callable[[], bool] = lambda: False) -> Optional[Match]:
    """The photo from there that shows the same thing, or nothing."""
    import cv2
    from concurrent.futures import ThreadPoolExecutor

    def bring(view: View) -> Optional[tuple[View, np.ndarray]]:
        try:
            held = cv2.imdecode(np.frombuffer(fetch(view.picture, most=6_000_000, timeout=12.0), np.uint8), cv2.IMREAD_COLOR)
        except (OSError, ValueError, cv2.error):
            return None
        return (view, held) if held is not None else None

    ours, found = _corners(picture, 1100), []
    with ThreadPoolExecutor(4) as pool:
        for came in pool.map(bring, list(others)):
            if enough():
                break
            if came is None:
                continue
            match = compare(ours, *came)
            if match.shared >= SAME:
                found.append(match)
                if len(found) >= 3 and max(m.shared for m in found) >= SURE and agreed(found) is not None:
                    break
    if not found:
        return None
    found.sort(key=lambda m: -m.shared)
    best = found[0]
    return Match(best.view, best.shared, agreed(found), found[1:])
