"""What people say about their home, and which things in it they mean: "dim the kitchen to 30", "is the front door locked?".

First the words alone (``read``), which needs no home; then, with a look at the home (``House``), the things meant (``meant``)
and the calls it comes to (``plan``). Nothing is done here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Iterable, Optional

from ..control.home import OPERATED, Call, House, Thing, careful, clean, joined

COLOURS = ("red", "orange", "yellow", "green", "blue", "purple", "violet", "pink", "magenta", "cyan", "turquoise", "gold", "lime", "indigo", "lavender", "salmon", "teal")
WHITES = {"warm white": 2700, "warm": 2700, "cosy": 2400, "candlelight": 2000, "neutral white": 4000, "neutral": 4000, "white": 4000, "cool white": 5000, "cold white": 5500, "cool": 5000, "daylight": 6000}

#: The words for a kind of thing, and what it is in the home.
KINDS = (("light", r"lights?|lamps?|lighting"), ("cover", r"blinds?|curtains?|shades?|shutters?|awnings?|drapes?|garage(?: door)?|gate"), ("media_player", r"speakers?|tv|television|music|radio|stereo|sound ?bar|playlist|songs?|tracks?|media"),
         ("climate", r"heating|thermostats?|air ?con(?:ditioning)?|ac|temperature|climate|radiators?"), ("fan", r"fans?"), ("lock", r"locks?"), ("scene", r"scenes?"), ("alarm_control_panel", r"alarm(?: system)?"))
_KIND = tuple((kind, re.compile(rf"\b(?:{words})\b", re.IGNORECASE)) for kind, words in KINDS)
#: These speak of a home whoever hears them. The rest is a home's only when something there is called so.
_PLAIN = re.compile(r"\b(?:lights?|lamps?|blinds?|curtains?|shutters?|thermostats?|heating|air ?con(?:ditioning)?|garage door|front door|back door|house alarm|ceiling fan)\b", re.IGNORECASE)
_SMALL = {"the", "my", "our", "a", "an", "all", "of", "in", "on", "at", "to", "every", "both", "please", "s", "here", "room's", "up", "down"}
_THE = r"(?:(?:the|my|our) )?"
_HERS = re.compile(r"(?:pause|stop|freeze|halt|cancel)(?: (?:it|that|all|it all|everything|now))*", re.IGNORECASE)        # said of herself, whatever plays at home
_WHOLE = re.compile(r"\b(?:everything|everywhere|at home|in the (?:whole )?house)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Wish:
    do: str             # on off dim brighter dimmer colour white scene open close stop lock unlock arm disarm play pause next previous louder quieter source degrees warmer cooler ask which house
    what: str = ""
    value: str = ""

    @property
    def plain(self) -> bool:
        """Whether it speaks of a home for certain."""
        return bool(_PLAIN.search(self.what)) or self.do in ("scene", "arm", "disarm", "house") or self.do == "which" and bool(_PLAIN.search(self.what))


_W = r"(?P<what>.{2,70}?)"
_READ = tuple((do, re.compile(pattern, re.IGNORECASE)) for do, pattern in (
    ("house", r"(?:show me |how(?:'s| is) |what(?:'s| is) (?:going on|on|happening) (?:at|in) |the state of )(?:my |the )?(?:home|house)(?: doing)?(?: right now)?|(?:what(?:'s| is)|is anything|is something) (?:still )?(?:on|open) (?:at home|in the house)"),
    ("which", r"(?:which|what|are any|are there any) (?P<what>lights?|lamps?|doors?|windows?|locks?|speakers?|blinds?|curtains?)(?: in the house| at home)? (?:are |is )?(?:still )?(?P<value>on|off|open|closed|locked|unlocked|playing)(?: at home| in the house| right now)?"),
    ("ask", rf"(?:is|are) {_THE}{_W} (?:still )?(?P<value>on|off|open|closed|shut|locked|unlocked|armed|disarmed|playing|running)(?: right now| now)?"),
    ("ask", r"(?:what(?:'s| is)|how (?P<high>high|low) is) the (?P<value>temperature|humidity)(?: like)? (?:in|of) (?:the |my )?(?P<what>.{2,60}?)(?: right now| now)?"),
    ("ask", r"how (?P<value>warm|cold|hot|humid) is (?:it in )?(?:the |my )?(?P<what>.{2,60}?)(?: right now| now)?"),
    ("disarm", r"(?:disarm|turn off|switch off) (?:the |my )?(?P<what>(?:house |home |burglar )?alarm(?: system)?)"),
    ("arm", r"(?:arm|set|turn on|switch on) (?:the |my )?(?P<what>(?:house |home |burglar )?alarm(?: system)?)(?: (?:to|for) )?(?: ?(?P<value>away|home|night))?"),
    ("scene", r"(?:activate|set|start|turn on|switch to|use|run|put on)? ?(?:the |my )?(?P<what>.{2,50}?) (?:light(?:ing)? )?scene|(?:activate|set|start|use) (?:the )?scene (?P<what2>.{2,50}?)"),
    ("dim", rf"(?:dim|set|turn|bring|put|change|open|close|raise|lower) {_THE}{_W}(?: volume| brightness)?(?: down| up)? (?:to |at )(?P<value>\d{{1,3}}) ?(?:percent|per cent|%)|{_THE}(?P<what2>.{{2,60}}?) (?:to |at )?(?P<value2>\d{{1,3}}) ?(?:percent|per cent|%)"),
    ("dim", rf"(?:set|turn|bring|put|dim) {_THE}{_W} (?:down |up )?to (?P<value>half|full|the minimum|minimum|the maximum|maximum)(?: brightness)?"),
    ("degrees", rf"(?:set|turn|bring|put|change|heat|cool) {_THE}{_W}(?: temperature)?(?: up| down)? (?:to |at )(?P<value>\d{{1,2}}(?:[.,]\d)?) ?(?:degrees?|°)(?: ?(?:c|celsius|f|fahrenheit))?"),
    ("warmer", rf"(?:make|turn) {_THE}{_W} (?:a (?:bit|little) )?warmer|turn up {_THE}(?P<what2>heating|thermostat)|turn {_THE}(?P<what3>heating|thermostat) up"),
    ("cooler", rf"(?:make|turn) {_THE}{_W} (?:a (?:bit|little) )?(?:cooler|colder)|turn down {_THE}(?P<what2>heating|thermostat)|turn {_THE}(?P<what3>heating|thermostat) down"),
    ("brighter", rf"(?:make|turn) {_THE}{_W} (?:a (?:bit|little) )?brighter|brighten(?: up)? {_THE}(?P<what2>.{{2,60}}?)(?: a (?:bit|little))?|turn (?:up {_THE}(?P<what3>.{{0,50}}?(?:lights?|lamps?))|{_THE}(?P<what4>.{{0,50}}?(?:lights?|lamps?)) up)"),
    ("dimmer", rf"(?:make|turn) {_THE}{_W} (?:a (?:bit|little) )?(?:dimmer|darker)|dim {_THE}(?P<what2>.{{2,60}}?)(?: a (?:bit|little))?|turn (?:down {_THE}(?P<what3>.{{0,50}}?(?:lights?|lamps?))|{_THE}(?P<what4>.{{0,50}}?(?:lights?|lamps?)) down)"),
    ("colour", rf"(?:set|make|turn|change|switch|put) {_THE}{_W} (?:to )?(?P<value>{'|'.join(COLOURS)})"),
    ("white", rf"(?:set|make|turn|change|switch|put) {_THE}{_W} (?:to )?(?P<value>{'|'.join(sorted(WHITES, key=len, reverse=True))})"),
    ("off", rf"(?:turn|switch|shut|put) off {_THE}{_W}|(?:turn|switch|shut|put) {_THE}(?P<what2>.{{2,70}}?) off|{_THE}(?P<what3>(?:[\w' -]{{1,40}} )?(?:lights?|lamps?)) (?:off|out)"),
    ("on", rf"(?:turn|switch|put) on {_THE}{_W}|(?:turn|switch|put) {_THE}(?P<what2>.{{2,70}}?) on|{_THE}(?P<what3>(?:[\w' -]{{1,40}} )?(?:lights?|lamps?)) on"),
    ("unlock", rf"unlock {_THE}{_W}"),
    ("lock", rf"lock(?: up)? {_THE}{_W}"),
    ("open", rf"(?:open|raise|pull up|draw back|roll up) {_THE}{_W}"),
    ("close", rf"(?:close|shut|lower|draw|roll down) {_THE}{_W}"),
    ("next", rf"(?:next|skip(?: this)?) (?:song|track)(?: (?:in|on) {_THE}{_W})?"),
    ("previous", rf"(?:previous|last) (?:song|track)(?: (?:in|on) {_THE}{_W})?"),
    ("louder", rf"(?:make|turn) {_THE}{_W} (?:louder|up)(?: a (?:bit|little))?|(?:louder|turn it up) (?:in|on) {_THE}(?P<what2>.{{2,60}}?)"),
    ("quieter", rf"(?:make|turn) {_THE}{_W} (?:quieter|softer|down)(?: a (?:bit|little))?|(?:quieter|turn it down) (?:in|on) {_THE}(?P<what2>.{{2,60}}?)"),
    ("pause", rf"(?:pause|stop) (?:the |my )?(?:music|radio|playback|song)(?: (?:in|on) {_THE}{_W})?|(?:pause|stop) {_THE}(?P<what2>.{{2,60}}?)"),
    ("play", rf"(?:play|resume|continue|unpause) (?:the |my )?music(?: (?:in|on) {_THE}{_W})?|(?:resume|continue|unpause) {_THE}(?P<what2>.{{2,60}}?)"),
    ("source", rf"(?:play|put on) (?P<value>.{{2,60}}?) (?:in|on) {_THE}{_W}"),
))


def read(text: str) -> Optional[Wish]:
    """The wish in these words, or None. Whether there is such a thing at home is not known here."""
    text = " ".join(re.sub(r"[’]", "'", text).split()).rstrip(".!? ")
    text = re.sub(r"^(?:(?:please|now|then|and|can you|could you|would you)\s+)+|(?:,? (?:please|for me|again|now))+$", "", text, flags=re.IGNORECASE)
    if not 4 <= len(text) <= 120 or _HERS.fullmatch(text):
        return None
    for do, pattern in _READ:
        if found := pattern.fullmatch(text):
            given = found.groupdict()
            part = lambda name, given=given: next((v for k, v in given.items() if v and k.rstrip("0123456789") == name), "").strip()       # noqa: E731
            return Wish(do, re.sub(r"^(?:the|my|our) ", "", part("what"), flags=re.IGNORECASE), part("value").lower())
    return None


# -- which things ------------------------------------------------------------------------------------------------------
class Unclear(Exception):
    """What to ask or tell the person instead of guessing."""

    def __init__(self, words: str, rooms: tuple[str, ...] = ()) -> None:
        super().__init__(words)
        self.rooms = rooms


def _words(text: str) -> list[str]:
    out = []
    for word in re.findall(r"[^\W_]+", re.sub(r"['’]s\b", "", text.lower())):
        out.append(word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word)
    return out


_FITS = {"on": ("light", "switch", "input_boolean", "fan", "media_player", "climate", "water_heater", "scene"), "off": ("light", "switch", "input_boolean", "fan", "media_player", "climate", "water_heater"),
         "dim": ("light", "media_player", "cover", "fan"), "brighter": ("light",), "dimmer": ("light",), "colour": ("light",), "white": ("light",), "scene": ("scene",), "open": ("cover",), "close": ("cover",),
         "lock": ("lock",), "unlock": ("lock",), "arm": ("alarm_control_panel",), "disarm": ("alarm_control_panel",), "degrees": ("climate", "water_heater"), "warmer": ("climate",), "cooler": ("climate",)} \
    | dict.fromkeys(("next", "previous", "louder", "quieter", "pause", "play", "source"), ("media_player",))
_ASKED = {"locked": ("lock",), "unlocked": ("lock",), "open": ("cover", "binary_sensor", "lock"), "closed": ("cover", "binary_sensor", "lock"), "shut": ("cover", "binary_sensor", "lock"), "armed": ("alarm_control_panel",), "disarmed": ("alarm_control_panel",),
          "playing": ("media_player",), "running": ("switch", "fan", "climate", "input_boolean", "binary_sensor"), "on": ("light", "switch", "fan", "input_boolean", "media_player", "climate", "binary_sensor"),
          **dict.fromkeys(("temperature", "warm", "cold", "hot"), ("sensor", "climate")), **dict.fromkeys(("humidity", "humid"), ("sensor",))}
_ASKED["off"] = _ASKED["on"]
_WAYS_IN = ("door", "garage_door", "window", "opening", "garage", "gate")


def _fit(thing: Thing, wish: Wish) -> bool:
    kinds = _ASKED.get(wish.value, ()) if wish.do in ("ask", "which") else _FITS.get(wish.do, ())
    if thing.kind not in kinds:
        return False
    if thing.kind == "sensor":
        return thing.sort == ("humidity" if wish.value.startswith("humid") else "temperature")
    if thing.kind == "binary_sensor":
        return thing.sort in _WAYS_IN if wish.value in ("open", "closed", "shut") else thing.sort not in _WAYS_IN
    return True


def meant(wish: Wish, house: House, here: str = "") -> list[Thing]:
    """The things a wish is about. ``here`` is the room this computer stands in. Raises Unclear rather than take one of several."""
    fitting = [thing for thing in house.things.values() if _fit(thing, wish)]
    everything = bool(re.search(r"\beverything\b", wish.what, re.IGNORECASE))
    said = [w for w in _words(_WHOLE.sub(" ", wish.what)) if w not in _SMALL]
    exact = [thing for thing in fitting if _words(thing.name) == _words(wish.what) or thing.id == wish.what]
    if exact and not (wish.do == "ask" and exact[0].kind == "lock" and "lock" not in wish.value):
        return exact if len(exact) == 1 else _one(exact, wish)
    room = next((r for r in sorted(house.rooms, key=len, reverse=True) if _words(r) and _inside([w for w in _words(r) if w not in _SMALL], said)), "")
    rest = [w for w in said if w not in _words(room)]
    if " and " in wish.what.lower():            # "the lamp and the fan"
        both = [meant(replace(wish, what=part), house, here) for part in re.split(r"(?:,| and)+ (?:the )?", wish.what, flags=re.IGNORECASE) if part.strip()]
        return list({thing.id: thing for part in both for thing in part}.values()) if all(both) else []
    kind = next((kind for kind, pattern in _KIND if any(pattern.fullmatch(w) or pattern.fullmatch(w + "s") for w in rest) or pattern.fullmatch(wish.what)), "")
    if kind == "cover":                         # a garage is not among the blinds, nor they with it
        way_in = bool(re.search(r"\b(?:garage|gate)\b", wish.what, re.IGNORECASE))
        fitting = [thing for thing in fitting if thing.kind != "cover" or bool(careful(thing)) == way_in]
    left = [w for w in rest if not any(pattern.fullmatch(w) or pattern.fullmatch(w + "s") for _, pattern in _KIND)]
    named = [thing for thing in fitting if said and all(w in _words(f"{thing.name} {thing.room}") for w in said)]
    several = bool(re.search(r"(?:lights|lamps|blinds|curtains|shades|shutters|speakers|fans|locks|doors|windows)$|\b(?:all|every|both)\b", wish.what, re.IGNORECASE)) or wish.do == "which"
    if wish.do == "ask" and wish.value in ("open", "closed", "shut") and any(thing.kind != "lock" for thing in named):
        named = [thing for thing in named if thing.kind != "lock"]      # its contact knows that; the lock only whether it is locked
    if left:                                    # a name, or a part of one
        return named if len(named) == 1 or several and named else _one(named, wish) if named else []
    of_kind = [thing for thing in fitting if not kind or thing.kind == kind or kind == "light" and thing.kind == "switch" and re.search(r"\b(?:lights?|lamps?)\b", thing.name, re.IGNORECASE)]
    if wish.do in ("on", "off") and not kind:   # "turn off the kitchen": its lamps, and with "everything" what plays and turns too; never what asks
        of_kind = [thing for thing in of_kind if (thing.kind == "light" or everything and wish.do == "off" and thing.kind in ("fan", "media_player", "switch")) and not careful(thing)]
    if room:
        inside = [thing for thing in of_kind if thing.room == room] or [thing for thing in of_kind if _inside(_words(room), _words(thing.name))]
        if wish.do in ("scene",) or wish.do == "ask" and not kind and len(inside) > 1 and wish.value in ("on", "off"):
            return inside
        return inside if several or everything or len(inside) <= 1 or kind == "light" or not kind and wish.do in ("on", "off", "dim", "brighter", "dimmer", "colour", "white") and all(t.kind == inside[0].kind for t in inside) else _one(_lamps_first(inside, wish), wish)
    if everything and wish.do == "off" and re.search(r"at home|in the (?:whole )?house|everywhere", wish.what, re.IGNORECASE):
        return of_kind
    if not kind and wish.do not in ("next", "previous", "pause", "play", "ask"):
        return []
    if wish.do in ("which",):
        return of_kind
    if wish.do in ("next", "previous", "pause", "louder", "quieter") and (playing := [thing for thing in of_kind if thing.state == "playing"]):
        return playing
    if len(of_kind) <= 1 or re.search(r"\ball\b|\bevery", wish.what, re.IGNORECASE) or _WHOLE.search(wish.what):
        return of_kind
    if here and (near := [thing for thing in of_kind if thing.room == here]):
        return near if several or len(near) == 1 or kind == "light" else _one(near, wish)
    rooms = sorted({thing.room for thing in of_kind if thing.room})
    if len(rooms) <= 1 and (several or kind == "light"):
        return of_kind
    raise Unclear(f"Which room: {joined(rooms, 6)}?" if len(rooms) > 1 else f"Which one: {joined(sorted(t.name for t in of_kind), 5)}?", tuple(rooms))


def _lamps_first(things: list[Thing], wish: Wish) -> list[Thing]:
    """"The kitchen to 30 percent" is about its lamps, not its loudspeaker."""
    lamps = [thing for thing in things if thing.kind == "light"]
    return lamps if lamps and wish.do == "dim" else things


def _one(things: list[Thing], wish: Wish) -> list[Thing]:
    if len(things) == 1 or things and all(thing.kind == "light" for thing in things) and wish.do == "dim":
        return things
    if wish.do == "on" and len(real := [thing for thing in things if thing.kind != "scene"]) == 1:
        return real
    raise Unclear(f"Which one: {joined(sorted({t.name if [o.name for o in things].count(t.name) == 1 or not t.room else f'{t.name} in the {t.room}' for t in things}), 5)}?")


def _inside(short: list[str], long: list[str]) -> bool:
    return bool(short) and any(long[i:i + len(short)] == short for i in range(len(long) - len(short) + 1))


def names_it(wish: Wish, house: Optional[House]) -> bool:
    """Whether these words are about this home, as far as is known already. Quick, for every sentence that is said."""
    if wish.plain:
        return True
    if house is None:
        return False
    if wish.do in ("next", "previous", "play", "pause") and not wish.what:
        return any(thing.kind == "media_player" for thing in house.things.values())
    try:
        return bool(meant(wish, house))
    except Unclear:
        return True


# -- what it comes to ------------------------------------------------------------------------------------------------------
_ON = {"light": "on", "switch": "on", "input_boolean": "on", "fan": "on"}


def plan(wish: Wish, things: Iterable[Thing]) -> list[Call]:
    """The calls for it, one for each kind of thing. Raises Unclear when it cannot be done."""
    things = list(things)
    if silent := [thing for thing in things if not thing.answers]:
        if len(silent) == len(things):
            raise Unclear(f"{joined([t.name for t in silent])} {'does' if len(silent) == 1 else 'do'} not answer.")
        things = [thing for thing in things if thing.answers]
    out: list[Call] = []
    for kind in dict.fromkeys(thing.kind for thing in things):
        out += _calls(wish, kind, tuple(thing for thing in things if thing.kind == kind))
    return out


def _number(value: str) -> float:
    return {"half": 50.0, "full": 100.0, "the maximum": 100.0, "maximum": 100.0, "the minimum": 1.0, "minimum": 1.0}.get(value) or float(value.replace(",", ".") or 0)


def _calls(wish: Wish, kind: str, things: tuple[Thing, ...]) -> list[Call]:
    do, names = wish.do, joined([thing.name for thing in things])
    call = lambda service, title, wants="", **data: [Call(f"{kind}.{service}", things, data, wants, title)]        # noqa: E731
    if do == "scene" or kind == "scene":
        return call("turn_on", f"Set the scene {names}")
    if do in ("on", "off"):
        if kind == "climate" and do == "on" and any("heat" in (t.more.get("hvac_modes") or []) for t in things):
            return call("set_hvac_mode", f"Turn on {names}", "heat", hvac_mode="heat")
        return call(f"turn_{do}", f"Turn {do} {names}", _ON.get(kind, "") and do or ("off" if kind == "climate" and do == "off" else ""))
    if do == "dim":
        much = min(100.0, max(0.0, _number(wish.value)))
        if kind == "media_player":
            return call("volume_set", f"Set {names} to volume {much:.0f}", volume_level=round(much / 100, 2))
        if kind == "cover":
            return call("set_cover_position", f"Open {names} to {much:.0f}%", position=round(much))
        if kind == "fan":
            return call("set_percentage", f"Set {names} to {much:.0f}%", percentage=round(much))
        return call("turn_on", f"Set {names} to {much:.0f}%", "on", brightness_pct=round(much)) if much else call("turn_off", f"Turn off {names}", "off")
    if do in ("brighter", "dimmer"):
        return call("turn_on", f"Make {names} {do}", "" if do == "dimmer" else "on", brightness_step_pct=20 if do == "brighter" else -20)
    if do == "colour":
        return call("turn_on", f"Make {names} {wish.value}", "on", color_name=wish.value)
    if do == "white":
        return call("turn_on", f"Make {names} {wish.value}", "on", color_temp_kelvin=WHITES[wish.value])
    if do in ("open", "close"):
        return call(f"{do}_cover", f"{do.capitalize()} {names}", "open|opening" if do == "open" else "closed|closing")
    if do in ("lock", "unlock"):
        if any(thing.more.get("code_format") for thing in things):
            raise Unclear(f"{names} wants its code, and that is for you to type in.")
        return call(do, f"{do.capitalize()} {names}", f"{do}ed|{do}ing")
    if do in ("arm", "disarm"):
        if any(thing.more.get("code_format") and (do == "disarm" or thing.more.get("code_arm_required", True)) for thing in things):
            raise Unclear("The alarm wants its code, and that is for you to type in.")
        how = wish.value or "away"
        return call(f"alarm_arm_{how}", f"Arm the alarm, {how}", f"armed_{how}|arming|pending") if do == "arm" else call("alarm_disarm", "Disarm the alarm", "disarmed")
    if do in ("degrees", "warmer", "cooler"):
        out = []
        for thing in things:
            now, step = thing.more.get("temperature"), thing.more.get("target_temp_step") or 0.5
            low, high = thing.more.get("min_temp", 5), thing.more.get("max_temp", 35)
            if do != "degrees" and not isinstance(now, (int, float)):
                raise Unclear(f"{thing.name} is set to no temperature I could change. Tell me the degrees.")
            to = _number(wish.value) if do == "degrees" else now + (1 if do == "warmer" else -1) * max(1.0, step)
            if not low <= to <= high:
                raise Unclear(f"{thing.name} goes from {low:g} to {high:g} degrees.")
            out.append(Call(f"{kind}.set_temperature", (thing,), {"temperature": to}, "", f"Set {thing.name} to {to:g} degrees"))
        return out
    if do in ("louder", "quieter"):
        return [Call("media_player.volume_set", (t,), {"volume_level": round(min(1.0, max(0.0, t.more["volume_level"] + (0.1 if do == "louder" else -0.1))), 2)}, "", f"Turn {t.name} {'up' if do == 'louder' else 'down'}")
                for t in things if isinstance(t.more.get("volume_level"), (int, float))]
    if do == "source":
        thing = things[0]
        lists = [str(one) for one in thing.more.get("source_list") or []]
        name = next((one for one in lists if _words(one) == _words(wish.value)), None) or next((one for one in lists if _inside(_words(wish.value), _words(one))), None)
        if name is None:
            raise Unclear(f"{thing.name} knows no “{wish.value}”." + (f" It has {joined([clean(one) for one in lists], 5)}." if lists else ""))
        return [Call("media_player.select_source", (thing,), {"source": name}, "", f"Play {clean(name)} on {thing.name}")]
    service = {"next": "media_next_track", "previous": "media_previous_track", "pause": "media_pause", "play": "media_play"}[do]
    return call(service, {"next": f"Skip to the next track on {names}", "previous": f"Go back a track on {names}", "pause": f"Pause {names}", "play": f"Play on {names}"}[do], {"pause": "paused|idle|off|standby", "play": "playing|buffering"}.get(do, ""))


def done(wish: Wish, things: list[Thing]) -> str:
    """Said when it came to that: short, for a thing off the screen."""
    if not things:
        return "Done."
    kinds = {thing.kind for thing in things}
    rooms = {thing.room for thing in things}
    many = len(things) > 1
    who = (f"The {(next(iter(rooms)) + ' ').lower() if len(rooms) == 1 and next(iter(rooms)) else ''}lights" if many and kinds == {"light"} else joined([thing.name for thing in things], 3))
    are = "are" if many else "is"
    said = {"on": f"{are} on", "off": f"{are} off", "open": f"{are} opening", "close": f"{are} closing", "lock": f"{are} locked", "unlock": f"{are} unlocked", "arm": f"{are} armed", "disarm": f"{are} disarmed"}.get(wish.do)
    if wish.do == "dim":
        said = f"{are} at {_number(wish.value):.0f}"
    if wish.do == "colour":
        said = f"{are} {wish.value}"
    if wish.do == "degrees":
        said = f"{are} set to {_number(wish.value):g} degrees"
    return f"{who} {said}." if said and "scene" not in kinds else "Done."


# -- telling --------------------------------------------------------------------------------------------------------------------
_OPEN = {"on": "open", "off": "closed"}


def state(thing: Thing) -> str:
    """How it is, in a word or two."""
    now, more = thing.state, thing.more
    if not thing.answers:
        return "not answering"
    if thing.kind == "binary_sensor" and thing.sort in _WAYS_IN:
        return _OPEN.get(now, now)
    if thing.kind == "light" and now == "on" and isinstance(more.get("brightness"), int):
        return f"on, {more['brightness'] / 2.55:.0f}%"
    if thing.kind == "climate":
        warm = more.get("current_temperature")
        return ", ".join(filter(None, (f"{warm:g}°" if isinstance(warm, (int, float)) else "", f"set to {more['temperature']:g}°" if isinstance(more.get("temperature"), (int, float)) else "", now.replace("_", " "))))
    if thing.kind == "sensor":
        return clean(f"{now} {more.get('unit_of_measurement') or ''}")
    if thing.kind == "media_player" and now == "playing" and more.get("media_title"):
        return f"playing {clean(more['media_title'], 50)}"
    return now.replace("_", " ")


def answer(wish: Wish, house: House, here: str = "") -> str:
    """One sentence on what was asked about the home."""
    wanted = "closed" if wish.value == "shut" else wish.value
    things = meant(wish, house, here)
    if not things:
        return "I know of nothing at home by that name."
    is_so = lambda thing: state(thing).split(",")[0] == wanted or wanted in ("on", "running") and thing.kind in ("media_player", "climate") and thing.state not in ("off", "standby", "idle", *("unavailable", "unknown")) \
        or wanted == "armed" and thing.state.startswith("armed") or wanted == "open" and thing.state in ("opening",) or wanted == "closed" and thing.kind == "lock" and thing.state == "locked"        # noqa: E731
    if wish.do == "which":
        so = [thing for thing in things if is_so(thing)]
        return f"{joined(sorted(t.name for t in so), 6)}." if so else f"None that I can see{'' if all(t.answers for t in things) else ', though some do not answer'}."
    if wish.value in ("temperature", "warm", "cold", "hot", "humidity", "humid"):
        thing = next((t for t in things if t.kind == "sensor"), things[0])
        if thing.kind == "climate" and not isinstance(thing.more.get("current_temperature"), (int, float)):
            return f"{thing.name} does not say how warm it is."
        value = state(thing) if thing.kind == "sensor" else f"{thing.more['current_temperature']:g}°"
        return f"{value} in the {thing.room}." if thing.room else f"{thing.name}: {value}."
    if len(things) == 1:
        now = state(things[0])
        if not things[0].answers:
            return f"{things[0].name} does not answer, so I cannot say."
        return f"Yes, {things[0].name} is {now}." if is_so(things[0]) else f"No, {things[0].name} is {now}."
    so = [thing for thing in things if is_so(thing)]
    return f"All {len(things)} are." if len(so) == len(things) else f"No, none of the {len(things)}." if not so else f"Only {joined([t.name for t in so])}."


def overview(house: House) -> dict[str, str]:
    """The home in a few lines, for a window: what is on, what is open, how warm it is. What asks for attention comes first."""
    things = list(house.things.values())
    pick = lambda test: joined(sorted(t.name for t in things if test(t)), 6)        # noqa: E731
    warm = [f"{t.room or t.name} {state(t)}" for t in things if t.kind == "sensor" and t.sort == "temperature" and t.answers and t.room][:5]
    rows = {"Unlocked": pick(lambda t: t.kind == "lock" and t.state in ("unlocked", "open", "jammed")),
            "Open": pick(lambda t: t.kind == "binary_sensor" and t.sort in _WAYS_IN and t.state == "on" or t.kind == "cover" and t.sort not in ("blind", "curtain", "shade", "shutter", "awning") and t.state in ("open", "opening") and bool(careful(t))),
            "Alarm": pick(lambda t: False) or next((state(t) for t in things if t.kind == "alarm_control_panel"), ""),
            "Lights on": pick(lambda t: t.kind == "light" and t.state == "on" and not t.holds) or ("none" if any(t.kind == "light" for t in things) else ""),
            "Playing": joined([f"{t.name}: {state(t).removeprefix('playing ')}" for t in things if t.kind == "media_player" and t.state == "playing"], 3),
            "Heating": joined([f"{t.name} {state(t)}" for t in things if t.kind == "climate" and t.answers], 4),
            "Warmth": ", ".join(warm),
            "Not answering": pick(lambda t: t.kind in OPERATED and not t.answers)}
    return {label: value[:155] for label, value in rows.items() if value}


def listing(house: House, words: str = "", most: int = 60) -> str:
    """Names and states for a model, as data."""
    wanted = [w for w in _words(words) if w not in _SMALL]
    lines = [f"{t.id} | {t.name}{f' | {t.room}' if t.room else ''} | {state(t)}{' | asks the person each time' if t.kind in OPERATED and careful(t) else ''}" for t in house.things.values()
             if t.kind not in ("automation", "script", "update", "person", "device_tracker", "zone", "sun", "event", "camera", "image", "tts", "stt", "conversation", "todo", "calendar") and (t.kind != "sensor" or t.sort in ("temperature", "humidity") or wanted)
             and all(w in _words(f"{t.name} {t.room} {t.kind.replace('_', ' ')}") for w in wanted)]
    return "\n".join(lines[:most]) + (f"\n… and {len(lines) - most} more; ask with a room or a name." if len(lines) > most else "") if lines else "Nothing there fits."


def with_room(wish: Wish, room: str) -> Wish:
    return replace(wish, what=f"{room} {wish.what}".strip())
