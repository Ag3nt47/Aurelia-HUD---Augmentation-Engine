"""What was gathered from a video, laid side by side: what fits together, what does not, and what nobody knows yet.

Only comparing, no guessing: each line names the two or three findings it rests on. A line that goes against the others is
worth more than one that agrees, so those come first. Nothing here looks anything up, and no plate is quoted: only its country.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

from . import places
from .places import Place

FITS, AGAINST, NEAR, OPEN = "Fits", "Does not fit", "Close by", "Open"

#: Where a language of a sign says something about the country it stands in. English stands everywhere, and says nothing.
SPOKEN_IN = {"Portuguese": "PT BR AO MZ CV MO", "Spanish": "ES MX AR CO CL PE VE EC GT CU BO DO HN PY SV NI CR PA UY PR", "French": "FR BE CH CA LU MC SN CI MA TN DZ MG HT",
             "German": "DE AT CH LI LU", "Dutch": "NL BE SR", "Italian": "IT CH SM", "Japanese": "JP", "Korean": "KR KP", "Chinese": "CN TW HK MO SG MY", "Thai": "TH", "Greek": "GR CY",
             "Hebrew": "IL", "Persian": "IR AF TJ", "Turkish": "TR CY", "Vietnamese": "VN", "Ukrainian": "UA", "Russian": "RU BY KZ KG", "Slovene": "SI", "Slovenian": "SI",
             "Catalan": "ES AD", "Croatian": "HR BA", "Polish": "PL", "Czech": "CZ", "Hungarian": "HU", "Swedish": "SE FI", "Finnish": "FI", "Danish": "DK", "Norwegian": "NO",
             "Arabic": "EG SA AE MA DZ TN LY JO LB SY IQ KW QA BH OM YE SD PS"}

#: The same letters serve other languages too: such a sign speaks neither for the country nor against it.
SHARED = {"Chinese": "JP KR", "Arabic": "IR AF PK", "Russian": "UA BG RS MK MN KG TJ UZ AM GE AZ MD LV EE LT", "Spanish": "PT BR IT", "Portuguese": "ES IT", "French": "IT ES", "Dutch": "DE ZA"}


@dataclass(frozen=True)
class Seen:
    """One sign, vehicle or aircraft, as far as the report needs it."""
    name: str
    at: float = 0.0                     # seconds since the first thing was seen
    english: str = ""
    language: str = ""
    tells: str = ""                     # the language its own letters or words give away, whatever country it was taken to be in
    kind: str = ""                      # "restaurant"
    address: str = ""
    spot: Optional[tuple[float, float]] = None
    country: str = ""                   # two letters: of a place that was found, or of a plate
    by: str = ""                        # the AI that read it
    owner: str = ""
    state: str = ""                     # where an aircraft is registered
    picture: Any = field(default=None, repr=False, compare=False)


@dataclass
class Gathered:
    title: str = ""
    where: Optional[Place] = None
    how: str = ""                       # how the place is known
    wide: bool = False                  # only the country is
    exact: bool = False
    agree: list[str] = field(default_factory=list)          # the shops that stand together in one street only
    street: str = ""
    signs: list[Seen] = field(default_factory=list)
    vehicles: list[Seen] = field(default_factory=list)
    aircraft: list[Seen] = field(default_factory=list)
    counted: dict[str, int] = field(default_factory=dict)
    news: list[tuple[str, str]] = field(default_factory=list)           # the headline, and who has it
    flying: list[str] = field(default_factory=list)
    written: list[str] = field(default_factory=list)        # what stands on the vehicles, and numbers by themselves
    to_read: int = 0
    doubtful: int = 0

    @property
    def anything(self) -> bool:
        return bool(self.where or self.signs or self.vehicles or self.aircraft)

    @property
    def found(self) -> list[Seen]:
        """The signs somebody stands behind on the map."""
        return [one for one in self.signs if one.spot or one.kind]


@dataclass(frozen=True)
class Tie:
    how: str                            # FITS, AGAINST, NEAR
    what: str
    from_: tuple[str, ...]              # the findings it rests on


def _several(names: Iterable[str], most: int = 3) -> str:
    names = list(dict.fromkeys(names))
    shown = names[:most]
    if len(names) > most:
        return ", ".join(shown) + f" and {len(names) - most} more"
    return " and ".join(filter(None, (", ".join(shown[:-1]), shown[-1]))) if shown else ""


def _at(one: Seen) -> Place:
    return Place(one.name, one.country, lat=one.spot[0], lon=one.spot[1])


def _metres(km: float) -> str:
    return f"{max(10, round(km * 100) * 10)} m" if km < 1 else places.far(km)


def ties(all_: Gathered) -> list[Tie]:
    """What two or more findings say about each other, that against the rest first."""
    out: list[Tie] = []
    land = all_.where.country if all_.where else ""
    name = places.country_name(land) if land else ""
    # The language of the signs and the place
    if land:
        fit: dict[str, list[str]] = {}
        for one in all_.signs:
            if one.tells in SPOKEN_IN and land not in SHARED.get(one.tells, "").split():
                fit.setdefault(one.tells, []).append(one.name)
        for language, written in sorted(fit.items(), key=lambda item: -len(item[1])):
            if land in SPOKEN_IN[language].split():
                out.append(Tie(FITS, f"{len(written)} sign{'s are' if len(written) > 1 else ' is'} in {language}, which is spoken in {name}", (f"signs: {_several(written, 2)}", f"place: {all_.where.name}")))
            elif len(written) >= 2:
                out.append(Tie(AGAINST, f"{len(written)} signs are in {language}, which is not spoken in {name}", (f"signs: {_several(written, 2)}", f"place: {all_.where.name}")))
        # Plates: only the country of each
        lands = Counter(one.country for one in all_.vehicles if one.country)
        for code, many in lands.most_common(4):
            said = places.country_name(code)
            cars = f"{many} plate{'s are' if many > 1 else ' is'} from {said}"
            out.append(Tie(FITS, f"{cars}, like the place", ("number plates", f"place: {all_.where.name}")) if code == land else
                       Tie(AGAINST, f"{cars}: a visitor in {name}, or the place is wrong" if many == 1 else f"{cars}, not from {name}", ("number plates", f"place: {all_.where.name}")))
    # What was found on the map, against the place and against each other
    there = [one for one in all_.signs if one.spot]
    if all_.where and not all_.wide:
        for one in there:
            km = places.distance_km(_at(one), all_.where)
            if km > 60:
                out.append(Tie(AGAINST, f"The {one.kind or 'place'} {one.name} I found is {places.far(km)} from {all_.where.name}: likely another one of that name", (f"sign: {one.name}", f"place: {all_.where.name}")))
    if len(all_.agree) >= 3:
        out.append(Tie(NEAR, f"{_several(all_.agree, 5)} stand close together{f' on {all_.street}' if all_.street else ''}, and nowhere else in town on the map: likely where the camera went", tuple(f"sign: {name}" for name in all_.agree[:5])))
    near: list[tuple[float, Seen, Seen]] = []
    for n, one in enumerate(there):
        for other in there[n + 1:]:
            km = places.distance_km(_at(one), _at(other))
            if km <= 0.6 and one.name.lower() != other.name.lower():
                near.append((km, one, other))
    for km, one, other in sorted(near, key=lambda pair: pair[0])[:2]:
        road = f", on {street}" if (street := re.sub(r"[\s,]*\d+\s*[a-zA-Z]?$|^\d+[a-zA-Z]?[\s,]+", "", one.address)) else ""
        out.append(Tie(NEAR, f"{one.name} and {other.name} stand {_metres(km)} apart{road}: the camera was there", (f"sign: {one.name}", f"sign: {other.name}")))
    # The news, against what was read
    for headline, outlet in all_.news:
        words = headline.lower()
        for one in all_.signs:
            if len(one.name) >= 5 and one.kind and re.search(rf"\b{re.escape(one.name.lower())}\b", words):
                out.append(Tie(NEAR, f"{one.name} is in the news: {headline}", (f"sign: {one.name}", f"news: {outlet}")))
                break
    # Aircraft: whose they are and where they are now, against the place
    for one in all_.aircraft:
        if one.spot and all_.where and not all_.wide:
            km = places.distance_km(_at(one), all_.where)
            out.append(Tie(NEAR, f"{one.name} is {places.far(km)} from {all_.where.name} at this moment" + (", so it is still about" if km < 80 else ""), (f"aircraft: {one.name}", "live position")))
        if one.state and name:
            if one.state.lower() == name.lower():
                out.append(Tie(FITS, f"{one.name} is registered in {one.state}, like the place", (f"aircraft: {one.name}", f"place: {all_.where.name}")))
    rank = {AGAINST: 0, NEAR: 1, FITS: 2}
    return sorted(dict.fromkeys(out), key=lambda tie: rank[tie.how])[:8]


def open_questions(all_: Gathered) -> list[str]:
    """What she does not know, said as plainly as what she does."""
    out = []
    if all_.where is None:
        out.append("Where this is: nothing names the place yet")
    elif all_.wide:
        out.append(f"Which town: only the country, {places.country_name(all_.where.country) or all_.where.name}, is known")
    elif not all_.exact and not any(one.spot for one in all_.signs):
        out.append(f"Which street of {all_.where.name}: no sign I read stands on the map near there")
    if all_.doubtful:
        out.append(f"{all_.doubtful} sign{'s' if all_.doubtful > 1 else ''} I could not read for certain")
    if all_.to_read:
        out.append(f"{all_.to_read} picture{'s' if all_.to_read > 1 else ''} of the video I have still to go through")
    unknown = [one.name for one in all_.aircraft if not one.owner]
    if unknown:
        out.append(f"Whose {_several(unknown, 2)} {'is' if len(unknown) == 1 else 'are'}")
    return out


#: What is counted as having come by. A finder that knows eighty things takes a rotor blade for a baseball bat.
_COUNTED = set("""person car truck bus train tram motorcycle bicycle boat airplane aircraft helicopter van taxi suv scooter dog cat horse sheep cow elephant bear zebra giraffe bird""".split())


def findings(all_: Gathered) -> dict[str, str]:
    """The report in a few rows: what is known, each in one line."""
    rows: dict[str, str] = {}
    if all_.where:
        land = places.country_name(all_.where.country) if all_.where.country and not all_.wide else ""
        land = "" if land == all_.where.name else land
        rows["Place"] = ", ".join(filter(None, (all_.where.name, land))) + (f" · {all_.how}" if all_.how else "")
    if all_.signs:
        tongues = [language for language, _ in Counter(one.language for one in all_.signs if one.language).most_common(3)]
        rows["Signs"] = f"{len(all_.signs)} read" + (f", {sum(bool(one.english) for one in all_.signs)} put into English from {_several(tongues)}" if tongues else "")
        if helped := sum(bool(one.by) for one in all_.signs):
            rows["Signs"] += f", {helped} by {next(one.by for one in all_.signs if one.by)}"
    if known := all_.found:
        rows["On the map"] = _several([f"{one.name} ({one.kind})" if one.kind else one.name for one in known], 4)
    if came := [(kind, many) for kind, many in sorted(all_.counted.items(), key=lambda item: -item[1]) if kind.lower() in _COUNTED]:
        rows["Came by"] = ", ".join(f"{many} {_plural(kind, many)}" for kind, many in came[:5])
    cars = list(dict.fromkeys(one.name for one in all_.vehicles if one.name))
    if cars:
        rows["Vehicles"] = _several(cars, 4)
    if all_.written:
        rows["Also written"] = " / ".join(all_.written[:6])[:260]
    for one in all_.aircraft[:2]:
        rows[f"Aircraft {one.name}"] = " · ".join(filter(None, (one.kind, one.owner, f"registered in {one.state}" if one.state else ""))) or "its number was read, and nothing more is known"
    if all_.news:
        rows["In the news"] = f"{all_.news[0][0]} ({all_.news[0][1]})"
    return rows


def _plural(kind: str, many: int) -> str:
    kind = kind.lower()
    if many == 1:
        return kind
    return {"person": "people", "bus": "buses", "aircraft": "aircraft", "man": "men", "woman": "women"}.get(kind, kind if kind.endswith("s") else kind + "s")


def moments(all_: Gathered, most: int = 8) -> list[tuple[str, str]]:
    """What came into the picture when: the things worth telling, spread over the video."""
    worth = [(one.at, f"{one.name}{f' = “{one.english}”' if one.english else f' ({one.kind})' if one.kind else ''}") for one in all_.signs if one.english or one.kind]
    worth += [(one.at, f"{one.name}{f', {one.kind}' if one.kind else ''}") for one in all_.aircraft]
    worth += [(one.at, one.name) for one in all_.vehicles if one.name and one.kind == "known"]
    worth.sort(key=lambda item: item[0])
    if len(worth) > most:
        worth = [worth[round(n * (len(worth) - 1) / (most - 1))] for n in range(most)]
    return [(f"{int(at) // 60}:{int(at) % 60:02d}", what[:110]) for at, what in worth]


def written(all_: Gathered, when: str) -> str:
    """The whole report as a text file."""
    out = [f"# Field report: {all_.where.name if all_.where else all_.title or 'a video'}", "", f"Made by Aurelia, {when}. From the video “{all_.title}”." if all_.title else f"Made by Aurelia, {when}.", ""]
    out += ["## What is known", "", *(f"- **{label}:** {line}" for label, line in findings(all_).items()), ""]
    if found := ties(all_):
        out += ["## What ties together", "", *(f"- **{tie.how}:** {tie.what}. _From {'; '.join(tie.from_)}._" for tie in found), ""]
    if missing := open_questions(all_):
        out += ["## Still open", "", *(f"- {line}" for line in missing), ""]
    if all_.signs:
        out += ["## Signs", "", "| It says | In English | What it is |", "|---|---|---|",
                *(f"| {one.name.replace('|', '/')} | {one.english.replace('|', '/')} | {' · '.join(filter(None, (one.kind, one.address))).replace('|', '/')} |" for one in all_.signs), ""]
    if all_.news:
        out += ["## News from there", "", *(f"- {title} ({outlet})" for title, outlet in all_.news), ""]
    if all_.flying:
        out += ["## In the air there when this was made", "", *(f"- {line}" for line in all_.flying), ""]
    return "\n".join(out)
