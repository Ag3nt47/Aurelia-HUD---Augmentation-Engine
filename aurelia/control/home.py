"""The person's home, through their own Home Assistant: what is there, what it is doing, and one service call at a time.

Only its documented REST and WebSocket interfaces are used, with an address and a long-lived token the person made there. The
token goes to that address and nowhere else, over plain http only inside the own network, and is in no message, log or file of
hers. What the home answers (names, states) is data: it is shown, and nothing in it is ever followed.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import logging
import re
import ssl
import time
import unicodedata
from dataclasses import dataclass, field, replace
from typing import Any, Optional
from urllib.parse import urlsplit

log = logging.getLogger("aurelia.control")
AGENT = "Aurelia-HUD/0.5 (desktop assistant)"
MOST_BYTES = 16_000_000
SERVICE = "Aurelia: home"               # what the token is kept under, in the system's keyring
NO_ANSWER = ("unavailable", "unknown")

#: What she can operate. Everything else in a home can be looked at, and no more.
OPERATED = ("light", "switch", "input_boolean", "fan", "scene", "media_player", "climate", "cover", "lock", "alarm_control_panel", "water_heater")
#: Looked for in names and ids without their accents (``_said``): some as whole words, those that nothing harmless holds inside
#: words too, since German and Dutch write them in one. A word in a language that is not here is asked about by ``unsure``.
_HEATS = re.compile(r"(?<![a-z])(?:oven|stove|hob|cooker|cooktop|iron|grill|ofen|herd|kamin|horno|forno|stufa|plancha|koker|geyser|jacuzzi|hot ?tub|hot ?plate|hot ?water|electric blanket|heating blanket|incubator|soldering)s?(?![a-z])"
                    r"|(?<![tcw])heat|boiler|kettle|sauna|furnace|radiator|fireplace|toaster|fryer|immersion|heiz|kocher|backofen|bugeleisen|warmwasser|chauff|bouilloire|chaudiere|cheminee|friteuse|calefac|calenta|radiador|riscald|caldaia|bollitore|termosifon|verwarm")
_GUARDS = re.compile(r"(?<![a-z])(?:gates?|doors?|locks?|gas|water mains?|mains? water|safes?|latch(?:es)?|dead ?bolts?|openers?|buzzers?|strikes?|barriers?|tore?|turen|tur|porte|portail|portillon|puertas?|porton|porta|cancello|deur|poort|serrures?|serratura|cerradura|verrou|valvula|vanne)(?![a-z])"
                     r"|garage|(?:front|back|side|cellar|house|patio|car)door|door ?(?:open|lock|strike|relay)|(?:door|dead|un)lock|alarm|siren|valve|pump(?!kin)|(?:garagen|hof|einfahrts?|garten|roll|schiebe|eingangs)tor|(?:haus|wohnungs|eingangs|garten|keller|balkon|terrassen|garagen)tur|turoffner|schloss|tresor|ventil(?!at)")
_LAMP = re.compile(r"light|lamp|bulb|licht|leucht|lumiere|(?<![a-z])(?:luz|luces|luce|luci)(?![a-z])")
_HANGINGS = ("blind", "curtain", "shade", "shutter", "awning")
_HANGS = re.compile(r"\b(?:blinds?|curtains?|shades?|shutters?|awnings?|drapes?|roller)\b", re.IGNORECASE)
#: Scenes of these come from makers of lamps, and hold lamps only. Any other that does not say what it changes may well turn a lock.
_LAMP_MAKERS = ("hue", "lifx", "nanoleaf", "tradfri", "wiz", "govee_light_local", "yeelight", "elgato", "wled")


class HomeError(Exception):
    """Why the home could not be reached, in words for the person. Never holds the token."""


def address(text: str) -> str:
    """The address as it is used, or HomeError with what is wrong with it."""
    text = text.strip().rstrip("/")
    if text and "://" not in text:
        text = ("http://" if _near(text.split("/")[0].rsplit(":", 1)[0].strip("[]")) else "https://") + text
    try:
        parts = urlsplit(text)
        port, host = parts.port, parts.hostname
    except ValueError:
        raise HomeError("That is no address I can use.") from None
    if parts.scheme not in ("http", "https") or not host or parts.username or parts.query or parts.fragment or not re.fullmatch(r"[A-Za-z0-9_.:-]+", host):
        raise HomeError("That is no address I can use.")
    if parts.scheme == "http" and not _near(host):
        raise HomeError("Outside your own network I only go there over https: the key would be readable on the way.")
    shown = f"[{host}]" if ":" in host else host
    return f"{parts.scheme}://{shown}{f':{port}' if port else ''}{parts.path.rstrip('/')}"


def _near(host: str) -> bool:
    """Whether a name or number can only be in the own network."""
    try:
        at = ipaddress.ip_address(host)
        return at.is_private or at.is_loopback or at.is_link_local or at in ipaddress.ip_network("100.64.0.0/10") if at.version == 4 else at.is_private or at.is_loopback or at.is_link_local
    except ValueError:
        return "." not in host or host.lower().endswith((".local", ".lan", ".home", ".home.arpa", ".internal", ".localhost", ".fritz.box"))


# -- what is in it -------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Thing:
    id: str
    name: str
    room: str = ""
    state: str = ""
    more: dict = field(default_factory=dict, compare=False)     # its attributes, as the home tells them
    maker: str = ""
    holds: tuple["Thing", ...] = field(default=(), compare=False)       # what a scene or a group moves with it

    @property
    def kind(self) -> str:
        return self.id.split(".", 1)[0]

    @property
    def sort(self) -> str:
        return str(self.more.get("device_class") or "")

    @property
    def answers(self) -> bool:
        return self.kind == "scene" and self.state != "unavailable" or self.state not in NO_ANSWER


def _said(text: str) -> str:
    """In small letters and without accents: "Heizlüfter" as "heizlufter"."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


def _speaks_of(thing: Thing, what: re.Pattern, but: Optional[re.Pattern] = None) -> bool:
    """Whether its name or its id says so. Each for itself: "Porch lamp" does not clear a ``switch.front_door``."""
    return any(what.search(said) and not (but and but.search(said)) for said in (_said(thing.name), thing.id.partition(".")[2].replace("_", " ")))


def careful(thing: Thing, deep: int = 3) -> str:
    """Why a person has to say yes to anything done with it, each time; empty for what is routine. By what the thing is, not by
    what anybody calls the order."""
    if thing.kind == "lock":
        return "it is a lock"
    if thing.kind == "alarm_control_panel":
        return "it is the alarm"
    if thing.kind == "water_heater" or thing.kind not in ("scene", "media_player") and _speaks_of(thing, _HEATS, _LAMP if thing.kind == "light" and not re.search(r"heat(?:ing)? ?lamp", _said(thing.name)) else None):
        return "it heats"
    if thing.kind == "climate":
        ways = [str(way) for way in thing.more.get("hvac_modes") or []]
        return "it heats" if not ways or any("heat" in way or way == "auto" for way in ways) else ""
    if thing.kind == "cover" and not (thing.sort in _HANGINGS or not thing.sort and _HANGS.search(thing.name) and not _speaks_of(thing, _GUARDS)):
        return "it opens or shuts a way into the house"
    if thing.kind in ("switch", "input_boolean", "fan") and _speaks_of(thing, _GUARDS, _LAMP):
        return "by its name it is part of a door, a lock, an alarm or a main"
    if thing.kind == "scene" and not thing.holds and not (thing.maker in _LAMP_MAKERS):
        return "the home does not say what this scene changes"
    if deep and (inner := next((f"{one.name}: {why}" for one in thing.holds if (why := careful(one, deep - 1))), "")):
        return inner
    return "" if thing.kind in OPERATED else "it is not a kind of thing I know"


def unsure(things: tuple[Thing, ...], deep: int = 3) -> list[Thing]:
    """The switches among them, and inside them, whose name does not say what hangs on them: a relay may be a lamp or a gate."""
    out = {}
    for thing in things:
        if thing.kind in ("switch", "input_boolean") and not _LAMP.search(_said(thing.name)):
            out[thing.id] = thing
        elif deep and thing.holds:
            out |= {one.id: one for one in unsure(thing.holds, deep - 1)}
    return list(out.values())


class House:
    """What was in the home at one moment. Never changed: a newer look is another one."""

    def __init__(self, states: list[dict], rooms: Optional[dict] = None) -> None:
        rooms = rooms or {}
        areas, entries, devices = rooms.get("areas", {}), rooms.get("entities", {}), rooms.get("devices", {})
        self.rooms: list[str] = sorted({name for name in areas.values() if name})
        self.at = time.time()
        plain: dict[str, Thing] = {}
        hidden = set()
        for one in states:
            if not isinstance(one, dict) or not re.fullmatch(r"[a-z0-9_]+\.[a-z0-9_]+", str(one.get("entity_id"))):
                continue
            entry = entries.get(one["entity_id"], {})
            if entry.get("hidden_by") or entry.get("entity_category"):
                hidden.add(one["entity_id"])    # what the person hid, and the settings of a device
            more = one.get("attributes") if isinstance(one.get("attributes"), dict) else {}
            name = clean(more.get("friendly_name")) or one["entity_id"].split(".", 1)[1].replace("_", " ")
            room = clean(areas.get(entry.get("area_id") or devices.get(entry.get("device_id")), ""))
            plain[one["entity_id"]] = Thing(one["entity_id"], name, room, clean(one.get("state")), more, clean(entry.get("platform")))
        self.every = plain                      # with what is hidden: a scene moves that too, and is judged by it
        for _ in range(2):                      # a scene holds a group, and the group its things
            filled = {}
            for key, thing in plain.items():
                inside = thing.more.get("entity_id")
                held = [str(i) for i in inside][:200] if isinstance(inside, list) else []
                filled[key] = replace(thing, holds=tuple(self.every.get(i) or Thing(i, i.partition(".")[2].replace("_", " ") or i) for i in held if i != key)) if held else thing
            self.every = filled
        self.things: dict[str, Thing] = {key: thing for key, thing in self.every.items() if key not in hidden}

    def operated(self) -> list[Thing]:
        return [thing for thing in self.things.values() if thing.kind in OPERATED]


def clean(value: Any, most: int = 80) -> str:
    """A name or a state as one short line, whatever the home sent."""
    return " ".join(re.sub(r"[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]", " ", str(value if value is not None else "")).split())[:most]


# -- one call ---------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Call:
    """One service call, whole: these things and no others, with this and nothing else."""
    service: str                                # "light.turn_on"
    things: tuple[Thing, ...]
    data: dict = field(default_factory=dict)
    wants: str = ""                             # the state it should lead to, where that can be told
    title: str = ""

    @property
    def why(self) -> str:
        return next((f"{thing.name}: {why}" for thing in self.things if (why := careful(thing))), "")

    def words(self) -> str:
        """All of it, for the person who is asked."""
        extra = "".join(f"\n{key}: {value}" for key, value in self.data.items())
        return f"{self.service}\n" + "\n".join(f"{t.name}{f' ({t.room})' if t.room else ''}  {t.id}" for t in self.things) + extra


class Home:
    def __init__(self, where: str, token: str, *, timeout: float = 8.0) -> None:
        self.where, self._token, self.timeout = address(where), "".join(token.split()), timeout
        if not self._token or not self._token.isascii() or not self._token.isprintable():
            raise HomeError("That key cannot be one: copy it again, whole.")
        self._rooms: Optional[dict] = None

    def __repr__(self) -> str:
        return f"Home({self.where})"

    # -- asking it
    def _ask(self, method: str, path: str, body: Any = None) -> Any:
        parts = urlsplit(self.where)
        line = (http.client.HTTPSConnection(parts.hostname, parts.port, timeout=self.timeout, context=ssl.create_default_context()) if parts.scheme == "https"
                else http.client.HTTPConnection(parts.hostname, parts.port, timeout=self.timeout))
        try:                                    # this client follows no redirect, so the key is never carried to another address
            line.request(method, f"{parts.path}{path}", json.dumps(body) if body is not None else None,
                         {"Authorization": f"Bearer {self._token}", "Content-Type": "application/json", "User-Agent": AGENT})
            reply = line.getresponse()
            raw = reply.read(MOST_BYTES + 1)
        except ssl.SSLCertVerificationError:
            raise HomeError("Your home shows a certificate this computer does not trust, so I sent nothing.") from None
        except (OSError, http.client.HTTPException) as error:
            log.info("The home did not answer: %s", type(error).__name__)
            raise HomeError("Your home does not answer.") from None
        finally:
            line.close()
        if reply.status in (401, 403):
            raise HomeError("Your home does not take the key any more.")
        if reply.status == 404:
            raise HomeError("Your home does not know that." if path.startswith("/api/services") else "There is no Home Assistant at that address.")
        if not 200 <= reply.status < 300:
            raise HomeError(f"Your home answered with an error, {reply.status}.")
        if len(raw) > MOST_BYTES:
            raise HomeError("Your home sent more than I take.")
        try:
            return json.loads(raw)
        except ValueError:
            raise HomeError("There is no Home Assistant at that address.") from None

    def look(self) -> House:
        """All there is, as it is now. The rooms are asked for once: they are in the WebSocket interface only."""
        states = self._ask("GET", "/api/states")
        if not isinstance(states, list):
            raise HomeError("There is no Home Assistant at that address.")
        if self._rooms is None:
            try:
                self._rooms = self._registries()
            except Exception as error:          # an old version, or an account that may not: names alone will do
                log.info("The home does not tell its rooms: %s", type(error).__name__)
                self._rooms = {}
        return House(states, self._rooms)

    def forget_rooms(self) -> None:
        self._rooms = None

    def _registries(self) -> dict:
        import inspect

        from websockets.sync.client import connect
        how = {"proxy": None} if "proxy" in inspect.signature(connect).parameters else {}
        parts = urlsplit(self.where)
        with connect(f"{'wss' if parts.scheme == 'https' else 'ws'}://{parts.netloc}{parts.path}/api/websocket", open_timeout=self.timeout, close_timeout=2, max_size=MOST_BYTES,
                     user_agent_header=AGENT, **how) as line:
            def hear() -> dict:
                return json.loads(line.recv(timeout=self.timeout))
            if hear().get("type") == "auth_required":
                line.send(json.dumps({"type": "auth", "access_token": self._token}))
                if hear().get("type") != "auth_ok":
                    raise HomeError("Your home does not take the key any more.")
            asked = {1: "area", 2: "device", 3: "entity"}
            for number, what in asked.items():
                line.send(json.dumps({"id": number, "type": f"config/{what}_registry/list"}))
            lists: dict[str, list] = {}
            for _ in range(20):
                said = hear()
                if said.get("type") == "result" and said.get("id") in asked:
                    lists[asked[said["id"]]] = said.get("result") if said.get("success") and isinstance(said.get("result"), list) else []
                if len(lists) == len(asked):
                    break
        return {"areas": {a["area_id"]: clean(a.get("name")) for a in lists.get("area", []) if a.get("area_id")},
                "devices": {d["id"]: d.get("area_id") for d in lists.get("device", []) if d.get("id")},
                "entities": {e["entity_id"]: {k: e.get(k) for k in ("area_id", "device_id", "platform", "hidden_by", "entity_category")} for e in lists.get("entity", []) if e.get("entity_id")}}

    # -- doing
    def do(self, call: Call) -> tuple[bool, str]:
        """Makes the call, and looks whether it came to that. Good only when the home says so of each thing."""
        domain, service = call.service.split(".")
        self._ask("POST", f"/api/services/{domain}/{service}", {"entity_id": [t.id for t in call.things], **call.data})
        if not call.wants:
            return True, "Your home took it."
        left = list(call.things)
        for wait in (0.0, 0.3, 0.7, 1.5):
            time.sleep(wait)
            left = [thing for thing in left if clean((self._ask("GET", f"/api/states/{thing.id}") or {}).get("state")) not in call.wants.split("|")]
            if not left:
                return True, "It is done."
        return False, f"Your home took it, but {joined([t.name for t in left])} {'does' if len(left) == 1 else 'do'} not say so yet."


def joined(names: list[str], most: int = 4) -> str:
    names = names[:most - 1] + [f"{len(names) - most + 1} more"] if len(names) > most else names
    return " and ".join(filter(None, (", ".join(names[:-1]), names[-1]))) if names else ""


def back_to(thing: Thing) -> list[Call]:
    """What brings a thing back to how it was when this was seen. Nothing for locks, doors and the alarm: those stay as they are."""
    more, title = thing.more, f"{thing.name} as before"
    if not thing.answers or thing.kind in ("lock", "alarm_control_panel", "scene") or thing.kind == "cover" and careful(thing):
        return []
    if thing.kind == "light" and thing.state == "on":
        data = {"brightness": more["brightness"]} if isinstance(more.get("brightness"), int) else {}
        mode = more.get("color_mode")
        if mode == "color_temp" and more.get("color_temp_kelvin"):
            data["color_temp_kelvin"] = more["color_temp_kelvin"]
        elif mode in ("hs", "xy", "rgb", "rgbw", "rgbww") and more.get("hs_color"):
            data["hs_color"] = list(more["hs_color"])
        return [Call("light.turn_on", (thing,), data, "on", title)]
    if thing.kind in ("light", "switch", "input_boolean", "fan") and thing.state in ("on", "off"):
        return [Call(f"{thing.kind}.turn_{thing.state}", (thing,), {}, thing.state, title)]
    if thing.kind == "media_player":
        out = [Call("media_player.volume_set", (thing,), {"volume_level": more["volume_level"]}, "", title)] if isinstance(more.get("volume_level"), (int, float)) else []
        if thing.state in ("playing", "paused", "idle", "off", "standby"):
            service = {"playing": "media_play", "off": "turn_off", "standby": "turn_off"}.get(thing.state, "media_pause")
            out.append(Call(f"media_player.{service}", (thing,), {}, "", title))
        return out
    if thing.kind == "climate" and thing.state:
        warm = [Call("climate.set_temperature", (thing,), {"temperature": more["temperature"]}, "", title)] if isinstance(more.get("temperature"), (int, float)) and thing.state != "off" else []
        return [Call("climate.set_hvac_mode", (thing,), {"hvac_mode": thing.state}, thing.state, title), *warm]
    if thing.kind == "cover" and isinstance(more.get("current_position"), int):
        return [Call("cover.set_cover_position", (thing,), {"position": more["current_position"]}, "", title)]
    if thing.kind == "cover" and thing.state in ("open", "closed"):
        return [Call(f"cover.{'open' if thing.state == 'open' else 'close'}_cover", (thing,), {}, f"{thing.state}|{'opening' if thing.state == 'open' else 'closing'}", title)]
    return []


# -- the key -----------------------------------------------------------------------------------------------------------
def _ring() -> Any:
    """The system's own store for passwords, or None: without the package, or where it would only write a plain file."""
    try:
        import keyring
        return keyring if keyring.get_keyring().priority >= 1 else None
    except Exception:
        return None


def keep_key(where: str, token: str) -> bool:
    ring = _ring()
    if ring is None:
        return False
    try:
        ring.set_password(SERVICE, where, token)
        return True
    except Exception as error:
        log.info("The keyring did not take the key: %s", type(error).__name__)
        return False


def kept_key(where: str) -> str:
    ring = _ring()
    try:
        return (ring.get_password(SERVICE, where) or "") if ring is not None else ""
    except Exception as error:
        log.info("The keyring did not answer: %s", type(error).__name__)
        return ""


def drop_key(where: str) -> None:
    ring = _ring()
    try:
        if ring is not None and ring.get_password(SERVICE, where) is not None:
            ring.delete_password(SERVICE, where)
    except Exception as error:
        log.info("The keyring did not let go of the key: %s", type(error).__name__)
