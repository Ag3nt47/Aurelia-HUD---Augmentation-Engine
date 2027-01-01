"""Road signs: where a road leads, which way and how far, what it is called, and what a driver has to do there.

What a sign says is taken apart without the net: its arrow, distances, road numbers and names, in the letters they stand in and in
Latin ones where the sign gives both. The names are then looked for on the open map near the town the video is in. A place a sign
leads to is not where the sign stands, so the two are told apart: ``Leads to`` has a pin of its own, and only the name of the street
itself says where the camera is. One street is long, so its pin is called sure only where the street is short, or where two streets
that are named on one post meet.
"""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Optional, Sequence

import numpy as np

from . import premises, scripts, signs, tongues
from .intel import Finding, Piece, Tools
from .places import Place, distance_km, far, heading, plain
from .premises import SEARCH

log = logging.getLogger("aurelia.mind")

MEANS, LEADS, STREET, ROAD = "Road sign", "Direction sign", "Street sign", "Road number"
MOST_ASKED = 3                  # names of one sign that are looked for on the map: it answers once a second
SPOT_KM = 0.4                   # a street no longer than this is a spot
NEAR_KM, AWAY_KM = 30.0, 600.0  # a district or a street stands near the town; a city on a sign may be far
CITY = 100_000
ALIKE = 0.66                    # of 1: so much of a shape must be an arrow's to be one

_OUT = "This is the way out"
#: What a driver has to do, as it is written. ``signs`` has more, for English and its neighbours.
_ORDERS = tuple((means, frozenset(scripts.folded(one.strip()) for one in said.split("|"))) for means, said in (
    ("Come to a full stop, and give way", "stop|stoj|stój|σταματα|ایست|قف|توقف|정지|停車|停车|停|止まれ|หยุด|dừng lại"),
    ("Give way to the others", "give way|yield|ustąp pierwszeństwa|dej přednost v jízdě|väjningsplikt|vikeplikt|yol ver|رعایت حق تقدم|افسح الطريق|أفسح الطريق|让|讓|徐行|양보|уступи дорогу|уступите дорогу"),
    ("Do not drive in here", "no entry|do not enter|wrong way|einfahrt verboten|kein durchgang|ingen indkørsel|innkjøring forbudt|zákaz vjezdu|zakaz wjazdu|girilmez|ورود ممنوع|عبور ممنوع|ممنوع الدخول|ممنوع المرور|въезд запрещен|въезд запрещён|проезд закрыт|禁止驶入|禁止通行|進入禁止|車両進入禁止|진입금지|cấm vào|ห้ามเข้า|proibida a entrada|sentido proibido"),
    ("Do not stop or park here", "no stopping|no stopping at any time|no standing|absolutes halteverbot|halteverbot|arrêt interdit|توقف ممنوع|توقف مطلقا ممنوع|ممنوع الوقوف|ممنوع التوقف|остановка запрещена|禁止停车|禁止停車|駐停車禁止|주정차금지|ห้ามจอด"),
    ("Do not park here", "no parking|parkverbot|parken verboten|einfahrt freihalten|ausfahrt freihalten|parkering förbjuden|parkering forbudt|pysäköinti kielletty|zákaz parkování|zakaz parkowania|park yapılmaz|park etmek yasaktır|proibido estacionar|estacionamento proibido|vado permanente|parcheggio vietato|divieto di sosta|passo carrabile|پارک ممنوع|парковка запрещена|не парковаться|駐車禁止|주차금지|cấm đỗ xe"),
    ("Traffic goes one way only", "one way|einbahnstraße|einbahnstrasse|sens unique|sentido único|sentido unico|mão única|senso unico|enkelriktat|envejskørsel|enveiskjøring|yksisuuntainen|eenrichtingsverkeer|jednosměrný provoz|ruch jednokierunkowy|tek yön|یک طرفه|اتجاه واحد|одностороннее движение|一方通行|单行道|單行道|單行路|일방통행"),
    ("Slow down", "slow|slow down|reduce speed|reduce speed now|langsam|langsam fahren|ralentir|ralentissez|despacio|reduzca la velocidad|reduza a velocidade|devagar|rallentare|zpomalte|zwolnij|yavaş|sakta|sakta farten|آهسته|آهسته برانید|تمهل|هدئ السرعة|снизьте скорость|慢|减速慢行|減速慢行|徐行運転|서행|천천히|đi chậm"),
    ("Work on the road: slow down", "road works|roadworks|road work ahead|men at work|baustelle|travaux|chantier|obras|obras na via|lavori in corso|roboty drogowe|práce na silnici|vägarbete|vejarbejde|veiarbeid|tietyö|yol çalışması|wegwerkzaamheden|کارگران مشغول کارند|عملیات عمرانی|أعمال طرق|дорожные работы|前方施工|工事中|공사중"),
    ("Children may cross: slow down", "school zone|school crossing|children crossing|slow children|kinder|spielstraße|zone scolaire|zona escolar|área escolar|okul geçidi|дети|осторожно дети|注意儿童|スクールゾーン|通学路|어린이 보호구역|어린이보호구역"),
    ("People cross here", "pedestrian crossing|ped xing|fußgänger|fussgänger|passage piétons|paso de peatones|passagem de pedestres|عابر پیاده|محل عبور عابر پیاده|عبور المشاة|пешеходный переход|횡단보도|人行横道|横断歩道"),
    ("The speed is measured here", "speed camera|speed cameras|speed control|radarkontrolle|contrôle radar|contrôles automatiques|control de velocidad|fiscalização eletrônica|controllo elettronico della velocità|دوربین کنترل سرعت|کنترل سرعت با دوربین|مراقبة السرعة بالرادار|видеофиксация|фотовидеофиксация|测速|區間測速|단속구간|과속단속|速度取締中"),
    ("This road costs money", "toll road|toll plaza|toll ahead|maut|péage|peaje|pedágio|portagem|pedaggio|mýtné|عوارض|عوارضی|رسوم|платная дорога|收费站|收費站|料金所|톨게이트"),
    ("The road ends", "dead end|no through road|sackgasse|cul-de-sac|impasse|calle sin salida|rua sem saída|strada senza uscita|återvändsgränd|slepá ulice|ślepa ulica|çıkmaz sokak|بن بست|طريق مسدود|тупик"),
    ("Go round another way", "detour|diversion|umleitung|déviation|desvío|desvio|deviazione|objížďka|objazd|omväg|servis yolu|مسیر انحرافی|تحويلة|объезд|绕行|迂回路|우회도로"),
    ("The road is closed", "road closed|gesperrt|route barrée|carretera cortada|estrada interditada|strada chiusa|uzavírka|yol kapalı|راه بسته است|طريق مغلق|дорога закрыта|道路封闭|通行止め|통행금지"),
    ("Keep a distance", "keep distance|keep your distance|abstand halten|gardez vos distances|mantenga la distancia|فاصله را رعایت کنید|соблюдайте дистанцию|保持车距|保持車距|車間距離確保"),
    ("Give way to buses, or keep out of their lane", "bus lane|bus only|busspur|voie bus|carril bus|corredor de ônibus|faixa exclusiva de ônibus|خط ویژه|公交专用|公交车道|公車專用道|버스전용차로"),
    (_OUT, "exit|ausfahrt|sortie|salida|saída|uscita|uitrit|afrit|uit|zjazd|výjezd|udkørsel|avkjørsel|avfart|çıkış|خروجی|مخرج|съезд|出口|나가는 곳")))

#: When it holds, which stands behind it: "NO PARKING 8AM-6PM MON-FRI", "NO STANDING ANYTIME".
_WHEN = re.compile(r"(?<=\w\w)[\s,(]*(?:\d{1,2}(?:[:.]\d{2})?\s*(?:[ap]\.?m\.?|h|uhr)?|[-–,()]|\bto\b|\bany ?time|\b(?:mon|tue|wed|thu|fri|sat|sun|mo|di|mi|do|fr|sa|so)[a-z]{0,6}|\bexcept \w+|\s)+$", re.IGNORECASE)
_COMPASS = re.compile(r"(?:north|south|east|west|nord|sud|süd|ost|ouest|est|norte|sur|sul|este|leste|oeste|[NSEW]B)", re.IGNORECASE)
#: A station bears the name of the street or the square above it. Its sign is not theirs.
_STATION = re.compile(r"(?:[USMHTL]|[USM]\d{1,2})|.*\b(?:u-?bahn|s-?bahn|metro|métro|subway|underground|tram|station|bahnhof|haltestelle|gare|estación|estação|stop|line|linie|ligne|linha)\b.*|.*(?:地铁|地鐵|捷運|站|駅|역|ایستگاه|محطة|метро|станция).*", re.IGNORECASE)

#: What names a street, before its name or after it. The first are words that hardly stand for anything else.
_FIRST = (r"rue|avenue|boulevard|chemin|impasse|quai|via|viale|piazza|piazzale|corso|largo|vicolo|calle|avenida|av\.|avda\.?|carrer|plaza|plaça|paseo|carretera|rua|praça|travessa|estrada|rodovia|alameda|ulica|ul\.|aleja|al\.|plac|"
          r"улица|ул\.?|проспект|пр-т|переулок|бульвар|площадь|шоссе|набережная|вулиця|бул\.|οδός|λεωφόρος|πλατεία|đường|phố|ถนน|ซอย|jalan|jln\.?|خیابان|خ\.|بلوار|کوچه|میدان|بزرگراه|آزادراه|اتوبان|پل|شارع|طريق|ميدان|ساحة|جادة|جسر")
_LAST = r"stra(?:ß|ss)e|allee|gasse|ufer|damm|street|str?\.?|avenue|ave\.?|road|rd\.?|lane|ln\.?|boulevard|blvd\.?|parkway|pkwy\.?|highway|hwy\.?|freeway|fwy\.?|motorway|expressway|expy\.?|exp\.?|sq\.?|crescent|terrace|tce\.?|bridge|улица|проспект|переулок|бульвар|площадь|caddesi|cad\.?|sokak|sokağı|sk\.?|bulvarı|bul\.?|utca|út|útja|tér|körút|náměstí|třída|nábřeží"
_WEAK = r"platz|weg|ring|drive|dr\.?|way|court|ct\.?|place|pl\.?|square|plaza|broadway|close|hill|grove|gardens|circus|row|walk|mews"
_GROWN = r"[^\W\d_]{2,}(?:stra(?:ß|ss)e|str\.|platz|allee|gasse|damm|ufer|gatan|gata|vägen|vej|veien|gade|torget|straat|laan|plein|gracht|katu|tie|tori|gränd)"
_LATIN_STREET = re.compile(rf"(?:(?P<first>(?:{_FIRST}))\s+(?P<a>[^\d\W].{{1,40}})|(?P<b>[\w][\w .,'’-]{{1,40}}?)[\s]+(?P<last>{_LAST}|{_WEAK})(?:\s+[NSEW]{{1,2}})?|(?P<grown>(?:[^\W\d_][\w.'’-]*[ -]){{0,3}}{_GROWN}))", re.IGNORECASE)
_WEAK_ONE = re.compile(rf"(?:{_WEAK})\s*", re.IGNORECASE)
_HAN_STREET = re.compile(r"[\u4e00-\u9fff]{1,8}(?:大道|大街|高速公路|高速|公路|路|街|巷|胡同)(?:[東西南北中东]?[一二三四五六七八九十]?段)?|[\u3040-\u30ff\u4e00-\u9fff]{1,8}(?:通り|街道|大通|坂)|[\uac00-\ud7af0-9]{1,8}(?:대로|번길|로|길)")
_HAN_LANDS = frozenset({"CN", "TW", "HK", "MO", "JP", "KR"})
#: No street's name: a car park, a workplace, a word of praise.
_NO_STREET = re.compile(r"(?:park|arbeits|spiel|sport|sitz|camping|steh|schlaf|lager|ausbildungs|studien|stell|rast|flug)plat?z|(?:high|sub|half|by|no|any|this|our|my|your|the|all the|right of|other|one|give|same|long|only) (?:way|place)|best .*|.*\bfor (?:sale|rent)\b.*", re.IGNORECASE)
_FAST = re.compile(r"\b(?:expressway|expy|exp|motorway|freeway|fwy|highway|hwy|autobahn|autoroute|autostrada|autopista|autov[ií]a|rodovia)\b\.?|بزرگراه|آزادراه|اتوبان|طريق سريع|高速|고속도로", re.IGNORECASE)

_UNIT = r"kilomet(?:er|re)s?|km|کیلومتر|کیلو متر|کم|كم|км|公里|キロ|킬로미터|mi\.?|miles?|meters?|metres?|m|متر|м|米|yds?|yards?|ft|feet"
_FAR = re.compile(rf"(?<![\w.,])(?P<whole>\d{{1,4}}(?:[.,]\d)?)?\s?(?P<part>[¼½¾]|1/4|1/2|3/4)?\s?(?P<unit>{_UNIT})(?![\w])", re.IGNORECASE)
_KM = {"mile": 1.609, "mi": 1.609, "k": 1.0, "کی": 1.0, "کم": 1.0, "كم": 1.0, "км": 1.0, "公": 1.0, "キ": 1.0, "킬": 1.0, "y": 0.000914, "f": 0.000305}
_PART = {"¼": 0.25, "1/4": 0.25, "½": 0.5, "1/2": 0.5, "¾": 0.75, "3/4": 0.75}
#: A road's number as it stands on a sign: A 9, E75, I-95, US 101, BR-116, SP 280, D1, S8, G2, N-340, M25, CA-1.
_ROUTE = re.compile(r"(?<![\w-])(?:(?:I|US|SR|CR|CA|HWY|RTE|ROUTE|INTERSTATE|BR|SP|RJ|MG|BA|PR|SC|RS|CV|AP|VT|SS|SP|SR|RN|NH|SH|AH)[ -]?\d{1,4}[A-Z]?|[ABDEGKLMNRSWZ][ -]?\d{1,3}(?:\(M\))?)(?![\w-])")
_EXIT = re.compile(r"(?:\b(?:exit|junction|jct|ausfahrt|sortie|salida|saída|uscita|afrit|avfart|avkjørsel|udkørsel|zjazd|exit no)|خروجی|مخرج|出口)\.?\s*(?:no\.?\s*)?(\d{1,3}[A-Z]?)(?!\w)", re.IGNORECASE)
_ARROWS = {"←": "left", "⇐": "left", "↑": "ahead", "⇑": "ahead", "→": "right", "⇒": "right", "↖": "half left", "↗": "half right", "↘": "half right", "↙": "half left", "↓": "this lane", "⇓": "this lane"}
_SPEED = re.compile(r"(?:(?:speed limit|speed|limit|max(?:imum)?(?: speed)?|vitesse|velocidad(?: máxima)?|velocidade(?: máxima)?|hastighet|سرعت|حداکثر سرعت|حداکثر سرعت مجاز|السرعة|السرعة القصوى|限速|最高速度|최고속도)\W*(\d{2,3})\W*(km/?h|mph|كم/س|کیلومتر)?|(\d{2,3})\s*(km/?h|mph))", re.IGNORECASE)
_HIGH = re.compile(r"(\d{1,2}[.,]\d{1,2}|\d)\s?m(?:et(?:er|re)s?)?|(\d{1,2})\s?['’′]\s?(\d{1,2})?\s?[\"”″]?|(\d{1,2}[.,]\d{1,2})\s?(?:متر|м|米)", re.IGNORECASE)
_HEAVY = re.compile(r"(\d{1,3}(?:[.,]\d)?)\s?(?:t|tons?|tonnes?|تن|طن|т|吨|噸|톤)", re.IGNORECASE)


@dataclass
class Said:
    """What stands on a sign that names roads or places."""

    names: list[tuple[str, str]] = field(default_factory=list)      # as it is in Latin letters, and in those of the country
    far: list[tuple[str, float]] = field(default_factory=list)      # as it stands there, and in km: of the name in the same place
    roads: list[str] = field(default_factory=list)
    out: str = ""                                                   # the number of an exit
    way: str = ""                                                   # left, right, ahead, half right, this lane
    towards: str = ""                                               # north, as it stands beside the number of a road
    fast: bool = False                                              # it says that one of them is a motorway


# -- what stands there
def lines_of(piece: Piece) -> list[str]:
    """The lines with everybody's figures and the country's own letters, each only once."""
    out: list[str] = []
    all_ = piece.lines or (piece.text,)
    for line in all_:
        if scripts.other(line):                 # the small picture of a motorway beside a name is an "A" to a reader, and an arrow a "K"
            line = re.sub(r"(?<!\S)[A-Za-z](?!\S)", " ", line)
        if len(all_) > 1 and re.fullmatch(r"\W*[^\W\d_]\W*", line):
            continue
        line = scripts.as_written(scripts.figures(" ".join(line.split())), piece.country).strip(" |_*·•'\"`")
        if re.search(r"\w|[←-⇿]", line) and line not in out:
            out.append(line)
    return out


def order(lines: Sequence[str]) -> str:
    """What a driver has to do, where the whole sign says that and nothing else."""
    for n, text in enumerate((" ".join(lines), *(lines if len(lines) < 4 else ()))):
        said = scripts.folded(tongues.plain(text))
        when = _WHEN.sub("", said).strip(" ,.;:-–")
        for form in (said, when if " " in when or scripts.other(when) else said):
            means = next((means for means, those in _ORDERS if form in those), "")
            if means and (form == said and n == 0 or means != _OUT):       # "EXIT 12", and "Exit" above the name of a town, lead there
                return means
    return ""


def limit(lines: Sequence[str], ringed: bool, which: str = "") -> tuple[str, str]:
    """What is limited, and to how much: ("No faster than", "80 km/h"). A number by itself only where it stands in a red ring."""
    text = " ".join(lines)
    if (found := _SPEED.fullmatch(text)) and 5 <= int(found[1] or found[3]) <= 160:
        unit = (found[2] or found[4] or "").lower()
        return "No faster than", f"{found[1] or found[3]} {'mph' if unit == 'mph' else 'km/h' if unit else ''}".strip()
    if found := _HEAVY.fullmatch(text):
        return ("No heavier than", f"{found[1].replace(',', '.')} t") if ringed or re.search(r"[.,]", found[1]) else ("", "")
    if found := _HIGH.fullmatch(text):
        metres = float((found[1] or found[4] or "0").replace(",", ".")) or (int(found[2]) * 0.3048 + int(found[3] or 0) * 0.0254)
        if 1.5 <= metres <= 7 and (ringed or re.search(r"[.,'’′]", text)):
            return f"No {which or 'higher or wider'} than", f"{(found[1] or found[4]).replace(',', '.')} m" if found[1] or found[4] else text
    if ringed and re.fullmatch(r"\d{2,3}", text) and int(text) % 5 == 0 and 5 <= int(text) <= 140:
        return "No faster than", text
    return "", ""


def street_in(line: str, country: str = "") -> tuple[str, bool]:
    """The name of a street, whole, and whether the word for it may as well mean something else ("Place", "Way")."""
    line = line.strip(" ,.;:-")
    if re.search(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]", line):
        return (line, False) if country in _HAN_LANDS and _HAN_STREET.fullmatch(line) else ("", False)
    found = _LATIN_STREET.fullmatch(line)
    if not found or _NO_STREET.fullmatch(line) or len(line.split()) > 7:
        return "", False
    rest = found["a"] or found["b"] or found["grown"]
    if not re.search(r"[^\W\d_]{2}|\d+(?:st|nd|rd|th)\b", rest, re.IGNORECASE) or tongues.ordinary(rest) and not found["grown"]:
        return "", False                        # "HIGH ST" is one all the same; "Coffee Place" names none
    return line, bool(found["last"] and _WEAK_ONE.fullmatch(found["last"]))


def take_apart(lines: Sequence[str]) -> Said:
    """Arrows, distances, numbers and names of a sign, each by itself."""
    said, names = Said(), []
    for line in lines:
        for sign, way in _ARROWS.items():
            if sign in line:
                said.way, line = said.way or way, line.replace(sign, " ")
        if out := _EXIT.search(line):
            said.out, line = said.out or out[1].upper(), line.replace(out[0], " ")
        for road in _ROUTE.findall(line):
            road_ = re.sub(r"^([A-Z]+)[ -]?(\d)", lambda m: f"{m[1]}{'-' if m[1] in ('I', 'BR', 'SP', 'CA') else '' if len(m[1]) == 1 else ' '}{m[2]}", road)
            said.roads += [road_] if road_ not in said.roads else []
        line = _ROUTE.sub(" ", line)
        here = [(found[0].strip(), km) for found in _FAR.finditer(line) if (km := _km(found))]
        line = _FAR.sub(lambda found: " / " if _km(found) else found[0], line)
        bare = re.fullmatch(r"(.*[^\W\d_]{3}.*?)\s+(\d{1,4})", line.strip(" /"))         # "Ostrava 170": no unit, as on any motorway
        if bare and not here:
            line, here = bare[1], [(f"{bare[2]} km", float(bare[2]))]
        elif re.fullmatch(r"\s*\d{1,4}\s*", line) and not here:
            here, line = [(f"{line.strip()} km", float(line))], ""
        said.far += here
        said.fast = said.fast or bool(_FAST.search(line))
        names += [name for part in re.split(r"\s*[/|,]\s*|\s+[-–]\s+", line) if re.search(r"[^\W\d_]{2}", part) and (name := part.strip(" .:;-–()"))]
    if said.roads:                              # "I-95 NORTH": which way round, and no place
        said.towards = next((name.lower() for name in names if _COMPASS.fullmatch(name)), "")
        names = [name for name in names if not _COMPASS.fullmatch(name)]
    said.names = scripts.paired([re.sub(r"\s*\((?:عج|ره|ع|س)\)\s*", " ", name).strip() for name in names])
    return said


def _km(found: re.Match) -> float:
    if not found["whole"] and not found["part"]:
        return 0.0
    unit = found["unit"].lower()
    each = next((km for start, km in _KM.items() if unit.startswith(start)), 0.001)
    return (float((found["whole"] or "0").replace(",", ".")) + _PART.get(found["part"] or "", 0.0)) * each


# -- what is drawn there
def _shapes() -> list[tuple[str, np.ndarray]]:
    """Arrows as they are painted, turned eight ways: a long shaft or a short one, a full head or an open one, and the flat one over a lane."""
    import cv2
    out, ups = [], []
    for shaft, head, tip, hollow, long in ((9, 30, 26, 0, 60), (12, 40, 26, 0, 60), (14, 54, 30, 0, 60), (10, 44, 30, 14, 60), (12, 52, 34, 16, 60), (22, 60, 26, 0, 42), (18, 60, 22, 0, 38), (20, 78, 24, 0, 34), (18, 84, 26, -6, 36)):
        one = np.zeros((128, 128), np.uint8)
        x, top = 64, 64 - long // 2
        cv2.rectangle(one, (x - shaft // 2, top + tip // 2), (x + shaft // 2, top + long), 255, -1)
        wing = [(x, top), (x + head // 2, top + tip)]
        if hollow:
            wing += [(x + head // 2, top + tip + hollow), (x, top + hollow + 4)] if hollow > 0 else [(x, top + tip + hollow)]
        if hollow > 0:
            wing += [(x - head // 2, top + tip + hollow)]
        cv2.fillPoly(one, [np.array([*wing, (x - head // 2, top + tip)], np.int32)], 255)
        ups.append(one)
    for n, way in enumerate(("ahead", "half right", "right", "half right down", "this lane", "half left down", "left", "half left")):
        out += [(way, _fitted(cv2.warpAffine(one, cv2.getRotationMatrix2D((64, 64), -45.0 * n, 1.0), (128, 128)) > 127)) for one in ups]
    return out


def _fitted(shape: np.ndarray, side: int = 32) -> np.ndarray:
    """Cut close and made as large as all others, in its own proportions."""
    import cv2
    ys, xs = np.nonzero(shape)
    cut = shape[ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.uint8) * 255
    scale = side / max(cut.shape)
    small = cv2.resize(cut, (max(1, round(cut.shape[1] * scale)), max(1, round(cut.shape[0] * scale))), interpolation=cv2.INTER_AREA)
    out = np.zeros((side, side), np.uint8)
    top, left = (side - small.shape[0]) // 2, (side - small.shape[1]) // 2
    out[top:top + small.shape[0], left:left + small.shape[1]] = small
    return out > 127


_drawn = lru_cache(1)(_shapes)


def arrow(picture: Any) -> str:
    """Which way the arrow on a sign points, or "". Of several that do not agree, nothing."""
    import cv2
    if picture is None or picture.size == 0 or min(picture.shape[:2]) < 24:
        return ""
    if max(picture.shape[:2]) < 480:
        up = min(4.0, 480 / max(picture.shape[:2]))
        picture = cv2.resize(picture, None, fx=up, fy=up, interpolation=cv2.INTER_CUBIC)
    grey = cv2.cvtColor(picture[..., :3], cv2.COLOR_BGR2GRAY)
    height, width = grey.shape
    found: list[tuple[float, str]] = []
    level, _ = cv2.threshold(grey, 0, 255, cv2.THRESH_OTSU)
    for mask in (grey < min(level, 110), grey > max(level, 150)):
        many, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=4)
        for n in sorted(range(1, many), key=lambda n: -stats[n][4])[:24]:
            x, y, w, h, area = stats[n]
            if min(w, h) < 16 or max(w, h) < 0.08 * min(height, width) or max(w, h) > 3.2 * min(w, h) or w > 0.9 * width or h > 0.9 * height or not 0.14 < area / (w * h) < 0.8:
                continue
            if x == 0 or y == 0 or x + w == width or y + h == height:
                continue
            one = _fitted(labels[y:y + h, x:x + w] == n)
            scores = {}
            for way, like in _drawn():
                scores[way] = max(scores.get(way, 0.0), float((one & like).sum() / (one | like).sum()))
            (best, good), (_, next_) = sorted(scores.items(), key=lambda s: -s[1])[:2]
            if good >= ALIKE and good - next_ >= 0.1:
                found.append((good, best))
    ways = {way for _, way in found}
    return {"half right down": "half right", "half left down": "half left"}.get(one := ways.pop(), one) if len(ways) == 1 else ""


def ring(picture: Any) -> Optional[tuple[int, int, int, int]]:
    """The red ring the lettering stands in, as left, top, width and height: what is limited or forbidden has one nearly everywhere."""
    import cv2
    if picture is None or picture.size == 0 or min(picture.shape[:2]) < 16:
        return None
    hue, strong, light = cv2.split(cv2.cvtColor(picture[..., :3], cv2.COLOR_BGR2HSV))
    red = (((hue < 9) | (hue > 168)) & (strong > 95) & (light > 60)).astype(np.uint8)
    height, width = red.shape
    _, labels, stats, _ = cv2.connectedComponentsWithStats(red)
    for n in sorted(range(1, len(stats)), key=lambda n: -stats[n][4])[:3]:
        x, y, w, h, _ = (int(v) for v in stats[n])
        if min(w, h) < 14 or not 0.6 < w / h < 1.7 or not (x < width / 2 < x + w and y < height / 2 < y + h):
            continue
        one = labels[y:y + h, x:x + w] == n
        if one[round(0.3 * h):round(0.7 * h), round(0.3 * w):round(0.7 * w)].mean() > 0.2:
            continue                            # red all over: a shop, and no ring
        # Outwards from the middle there is red every way, and it is a round thing and no frame.
        turns = 2 * np.pi * np.arange(36) / 36
        far_ = np.linspace(0.45, 0.98, 30)[:, None]
        rows, columns = (h / 2 + far_ * np.sin(turns) * h / 2).astype(int), (w / 2 + far_ * np.cos(turns) * w / 2).astype(int)
        corners = np.mean([one[j, i] for j, i in ((1, 1), (1, w - 2), (h - 2, 1), (h - 2, w - 2))])
        if one[rows, columns].any(0).mean() >= 0.85 and corners < 0.5:
            return x, y, w, h
    return None


def measured(picture: Any) -> str:
    """Whether a ring with two dark wedges in it limits how high one may be, or how wide. "" where that cannot be seen."""
    import cv2
    round_ = ring(picture)
    if round_ is None or min(round_[2:]) < 30:
        return ""
    x, y, w, h = round_
    dark = cv2.resize(cv2.cvtColor(picture[y:y + h, x:x + w, :3], cv2.COLOR_BGR2HSV), (60, 60), interpolation=cv2.INTER_AREA)[..., 2] < 95
    # There are two, one facing the other: a figure that reaches to the ring is on one side only.
    up, across = (float(min(part.mean() for part in two)) for two in ((dark[9:17, 24:36], dark[43:51, 24:36]), (dark[24:36, 9:17], dark[24:36, 43:51])))
    return "higher" if up > 0.12 and up > 2 * across else "wider" if across > 0.12 and across > 2 * up else ""


# -- where it is
@dataclass
class There:
    name: str
    lat: float
    lon: float
    kind: str = ""
    town: str = ""
    long_km: float = 0.0            # from one end of it to the other
    known: bool = True              # from the map, and not only from the table of towns


def _ask(tools: Tools, what: str, near: Optional[tuple[float, float]], country: str, within_km: float) -> list[dict]:
    asked = {"q": what, "format": "jsonv2", "limit": 12, "addressdetails": 1, "extratags": 1, "namedetails": 1, "dedupe": 1, "accept-language": "en"}       # all its names: the answer itself is in English, and the sign is not
    if near is not None:
        up = within_km / 111.0
        side = up / max(0.2, abs(math.cos(math.radians(near[0]))))
        asked |= {"viewbox": f"{near[1] - side:.4f},{near[0] + up:.4f},{near[1] + side:.4f},{near[0] - up:.4f}", "bounded": 1}
    elif country:
        asked["countrycodes"] = country.lower()
    try:
        found = tools.web(SEARCH, asked, pause=1.1)
    except (OSError, ValueError) as error:
        log.info("The map was not reached: %s", error)
        return []
    return [one for one in found if isinstance(one, dict) and "lat" in one and "lon" in one] if isinstance(found, list) else []


_WORDS_OF_STREETS = re.compile(rf"\b(?:{_LAST}|{_WEAK}|{_FIRST})(?!\w)", re.IGNORECASE)


def _bare(name: str) -> str:
    """Only the name: "Vanak Sq." is Vanak, and so is the map's "Vanak Square"."""
    bare = _WORDS_OF_STREETS.sub(" ", scripts.folded(name))
    return re.sub(r"[\W_]+", "", plain(bare)) or re.sub(r"[\W_]+", "", plain(name))


def _on_map(tools: Tools, names: tuple[str, str], near: Optional[tuple[float, float]], country: str, within_km: float = NEAR_KM, streets: bool = False) -> Optional[There]:
    """The road or place of this name near there. The name has to be the same: the map also answers with what only sounds so."""
    if tools.web is None or not tools.online or near is None and not country:
        return None
    for name in filter(None, names[::-1] if streets else names):       # a street's own letters are surer on the map than one of ten ways to write them in Latin ones
        rows = []
        for one in _ask(tools, name, near, country, within_km):
            theirs = {str(one.get("name") or ""), str(one.get("display_name", "")).split(",")[0], *(str(v) for k, v in (one.get("namedetails") or {}).items() if k.startswith("name"))}
            if not any(_bare(name) == _bare(other) or len(_bare(name)) >= 5 and _bare(other).endswith(_bare(name)) for other in theirs if other):
                continue
            sort, kind = str(one.get("category") or one.get("class") or ""), str(one.get("type") or "")
            if sort not in ("highway", "place", "boundary", "railway", "natural", "waterway", "aeroway", "landuse", "bridge", "man_made") or streets and sort not in ("highway", "place"):
                continue                        # a restaurant that is called after the square is not the square
            rows.append((one, sort, kind))
        if not rows:
            continue
        if near is None and any(abs(float(one["lat"]) - float(rows[0][0]["lat"])) > 0.1 or abs(float(one["lon"]) - float(rows[0][0]["lon"])) > 0.1 for one, _, _ in rows[1:]):
            return None                         # the same name in several towns, and nothing says which
        one, sort, kind = rows[0]
        # A long street is many pieces on the map: all that bear the name, taken together, say how long it is.
        boxes = [[float(v) for v in row.get("boundingbox") or ()] for row, other, _ in rows if other == sort]
        boxes = [box for box in boxes if len(box) == 4]
        long = 0.0
        if boxes:
            south, north, west, east = min(b[0] for b in boxes), max(b[1] for b in boxes), min(b[2] for b in boxes), max(b[3] for b in boxes)
            long = 111.2 * math.hypot(north - south, (east - west) * math.cos(math.radians((south + north) / 2)))
        address = one.get("address") or {}
        shown = str(one.get("name") or name)
        called = {"motorway": "motorway", "trunk": "expressway"}.get(kind, "street") if sort == "highway" else {"administrative": "district", "suburb": "district", "neighbourhood": "quarter", "quarter": "quarter"}.get(kind, kind.replace("_", " "))
        return There(shown, float(one["lat"]), float(one["lon"]), called, str(address.get("city") or address.get("town") or address.get("village") or ""), long if boxes else 9.0)
    return None


def _town(name: str, near: Optional[tuple[float, float]], country: str, km: float = 0.0) -> Optional[There]:
    """A town from the table she has, without asking anybody: the nearest of that name, and only within reach of where the video is. One
    that is far off has to be a city, or to be as far as the sign says: a street of a town is often called like a small place elsewhere."""
    from .places import _named
    found = [one for one in _named(name) if not country or one.country == country or near is not None]
    if near is not None:
        here = Place("", lat=near[0], lon=near[1])
        found = sorted((one for one in found if distance_km(here, one) <= (AWAY_KM if km or one.people >= CITY else NEAR_KM)), key=lambda one: distance_km(here, one))
    elif len(found) > 1:
        return None
    return There(found[0].name, found[0].lat, found[0].lon, "town", found[0].name, known=False) if found else None


def _middle(piece: Piece) -> Optional[tuple[float, float]]:
    """Where the video is: the spot, or else the middle of its town."""
    if piece.spot is not None:
        return piece.spot
    town = _town(piece.town, None, piece.country) or next(iter(_nearest_of(piece.town, piece.country)), None) if piece.town else None
    return (town.lat, town.lon) if town else None


def _nearest_of(name: str, country: str) -> list[There]:
    """The largest of that name in the country: a video says "Springfield" and means the one people know."""
    from .places import _named
    found = sorted((one for one in _named(name) if one.country == country), key=lambda one: -one.people) if country else []
    return [There(one.name, one.lat, one.lon) for one in found[:1]]


def _away(spot: Optional[tuple[float, float]], there: There) -> str:
    """"3.2 km to the north" from where the camera is, where that is known."""
    if spot is None:
        return ""
    here, place = Place("", lat=spot[0], lon=spot[1]), Place("", lat=there.lat, lon=there.lon)
    km = distance_km(here, place)
    return f"{far(km)} {heading(here, place)}" if km >= 0.1 else "here"


# -- what it is
def look(piece: Piece, tools: Tools) -> Optional[Finding]:
    """What a road sign means. None for what is none, or may as well be the name of a shop."""
    if piece.plate or piece.on or not re.search(r"\w", piece.text + " ".join(piece.lines)):
        return None                             # what stands on a vehicle is the vehicle's
    lines = lines_of(piece)
    if not lines or sum(map(len, lines)) > 160:
        return None
    if means := order(lines):
        return _told(piece, lines, means)
    round_ = ring(piece.picture) is not None
    what, much = limit(lines, round_, measured(piece.picture) if round_ else "")
    if what:
        return Finding(MEANS, much, rows={"Means": f"{what} {much}"}, line=f"{what} {much}.", sure=round_ or "faster" in what)
    if found := _street(piece, tools, lines):
        return found
    return _leads(piece, tools, lines)


def _told(piece: Piece, lines: Sequence[str], means: str) -> Finding:
    name = " ".join(lines)[:60]
    tongue = tongues.NAMES.get(tongues.tongue(name, piece.country), "")
    return Finding(MEANS, name, english="" if plain(name) in plain(means) or not tongue else means, rows={"Means": means, **({"Written in": tongue} if tongue else {})}, line=f"{means}.", sure=piece.score >= 0.8 or piece.score == 0.0)


def _street(piece: Piece, tools: Tools, lines: Sequence[str]) -> Optional[Finding]:
    """The plate that says what a street is called: one street, or two on one post, and nothing else on it."""
    found = [(line, *street_in(line, piece.country)) for line in lines]
    named = [(name, weak) for _, name, weak in found if name]
    others = [line for line, name, _ in found if not name]
    # On a plate there is the name, once or in two scripts, a house number and the district. With an arrow, a distance or a motorway it is a sign that leads somewhere.
    if any(_STATION.fullmatch(line) for line in (*others, *piece.beside)):
        return None
    if not named or len(named) > 2 or len(others) > 2 or any(_FAST.search(name) for name, _ in named) or any(_FAR.search(line) or _ROUTE.search(line) or _EXIT.search(line) or any(sign in line for sign in _ARROWS) for line in lines) or arrow(piece.picture):
        return None
    latin = [name for name, _ in named if not scripts.other(name)]
    two = len(named) == 2 and len(latin) != 1 and _bare(named[0][0]) != _bare(named[1][0])          # two scripts are one street
    pairs = [(name, "") if name in latin else ("", name) for name, _ in named] if two else [(latin[0] if latin else "", next((name for name, _ in named if name not in latin), ""))]
    near = _middle(piece)
    within = 6.0 if piece.spot is not None else NEAR_KM
    there = [_on_map(tools, pair, near, piece.country, within, streets=True) for pair in pairs]
    if all(weak for _, weak in named) and not any(there):
        return None                             # "Market Place" may be a shop's name, and the map knows no such street here
    shown = [pair[0] or pair[1] for pair in pairs]
    finding = Finding(STREET, " / ".join(signs.named(name) for name in shown), english=_in_english(pairs[0][1]) if pairs[0][1] and not pairs[0][0] else "")
    finding.rows["It is"] = "the corner of two streets" if two else "the name of the street"
    if here := next(filter(None, there), None):
        town = here.town or piece.town
        if town:
            finding.rows["In"] = town
        # Two streets meet in one spot. They do so only if the map has both, and close to each other.
        corner = _corner(tools, pairs, [one for one in there if one]) if two and all(there) else None
        lat, lon = corner or (here.lat, here.lon)
        exact = corner is not None or 0 < here.long_km <= SPOT_KM
        finding.rows["Where"] = "at this corner" if corner else "this spot" if exact else f"somewhere along it, {far(here.long_km)} long" if here.long_km < 9 else "somewhere along it"
        finding.spots = [{"lat": lat, "lon": lon, "label": f"{'Here' if exact else 'On this street'}: {finding.name}"[:60]}]
        finding.line = f"The video is {'at the corner of' if corner else 'in'} {' and '.join(signs.named(n) for n in shown) if two else finding.name}{f', {town}' if town else ''}."
        finding.sources, finding.sure = ["OpenStreetMap"], exact and piece.score >= 0.8 and bool(piece.town or piece.spot)
        if not two and pairs[0][1] and not pairs[0][0] and here.name and not scripts.other(here.name):
            finding.english = here.name         # "Sichuan Middle Road": as the map calls it in English
    else:
        finding.sure = False
    finding.links = [("On the map", signs.on_map(", ".join(filter(None, (shown[0], piece.town)))))]
    return finding


def _corner(tools: Tools, pairs: Sequence[tuple[str, str]], there: Sequence[There]) -> Optional[tuple[float, float]]:
    """Where two streets meet, as the map draws them: a point that belongs to both."""
    from .spot import NEAR
    names = [re.sub(r"[\"\\\[\]^$.*+?(){}|]", ".", one.name) for one in there]
    box = f"{min(t.lat for t in there) - 0.03:.4f},{min(t.lon for t in there) - 0.04:.4f},{max(t.lat for t in there) + 0.03:.4f},{max(t.lon for t in there) + 0.04:.4f}"
    if abs(there[0].lat - there[1].lat) > 0.15 or abs(there[0].lon - there[1].lon) > 0.2:
        return None
    ways = "".join(f'way["highway"][~"^name(:en)?$"~"^{name}$",i]({box})->.w{n};node(w.w{n})->.n{n};' for n, name in enumerate(names))
    try:
        said = tools.web(NEAR, {"data": f"[out:json][timeout:15];{ways}node.n0.n1;out 8;"}, pause=1.0, timeout=20.0)
    except (OSError, ValueError) as error:
        log.info("The map was not reached: %s", error)
        return None
    points = [(float(e["lat"]), float(e["lon"])) for e in (said.get("elements") or [] if isinstance(said, dict) else []) if "lat" in e and "lon" in e]
    if not points or max(abs(a[0] - points[0][0]) + abs(a[1] - points[0][1]) for a in points) > 0.003:
        return None                             # they meet nowhere, or twice
    return sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points)


def _in_english(name: str) -> str:
    """"Street: ..." of a name in other letters, by the table alone."""
    return tongues.by_table(name) if name else ""


_LED = {"left": "to the left", "right": "to the right", "ahead": "straight ahead", "half left": "ahead and to the left", "half right": "ahead and to the right", "this lane": "by the lane below the arrow"}


def _leads(piece: Piece, tools: Tools, lines: Sequence[str]) -> Optional[Finding]:
    """A sign that leads somewhere. It has to show that it is one: an arrow, a distance beside a name, a road's number with a name, an exit's
    number, or a motorway's name. A name alone is anybody's."""
    said = take_apart(lines)
    said.way = said.way or arrow(piece.picture)
    if not said.way and not said.far and any(_STATION.fullmatch(line) for line in (*lines, *piece.beside)):
        return None
    near = _middle(piece)
    # Two names and more in two scripts: so a town writes where its roads lead. One pair may be a bank. A lamp may hide one of the four.
    twice = (len(said.names) >= 2 and all(latin for latin, _ in said.names) and any(scripts.other(line) for line in lines) and not any(tongues.by_table(line) for line in lines)
             and any(street_in(latin)[0] or _town(latin, near, piece.country) for latin, _ in said.names))
    signed = [bool(said.way), bool(said.far and said.names), bool(said.roads and (said.names or said.towards)), bool(said.out), said.fast, twice]
    if not any(signed):
        if said.roads and not said.names and len(lines) == 1 and re.match(r"(?:I|US|BR|HWY|ROUTE)", said.roads[0]):
            return Finding(ROAD, said.roads[0], rows={"It is": "the number of a road"}, links=[("On the map", signs.on_map(" ".join(filter(None, (said.roads[0], piece.country)))))], sure=False)
        return None
    if not said.names and not said.out and not said.roads:
        return None                             # an arrow with nothing beside it
    if sum(signed) == 1 and (said.way or said.far) and not _places_named(said, near, piece):
        return None                             # "Pizza 200 m" and "Toilets →" point somewhere as well, and a shop may have an arrow on it
    there: list[tuple[int, There]] = []
    asked = 0
    for n, (latin, own) in enumerate(said.names[:5]):
        km = said.far[n][1] if len(said.far) == len(said.names) else 0.0
        found = _town(latin, near, piece.country, km) if latin and (near or piece.country) and not street_in(latin)[0] and not _FAST.search(latin) else None
        if asked < MOST_ASKED and (found is None or near is not None and not km and distance_km(Place("", lat=near[0], lon=near[1]), Place("", lat=found.lat, lon=found.lon)) > NEAR_KM):
            asked += 1                          # a district is in no table of towns; and the town of that name far away is not meant when there is a road of it here
            found = _on_map(tools, (latin, own), near, piece.country, max(NEAR_KM, 1.5 * km)) or found
        if found is not None and not (near is not None and km and not _fits(near, found, km)):
            there.append((n, found))
    names = [latin or own for latin, own in said.names]
    finding = Finding(LEADS, " · ".join(names[:3]) or (f"Exit {said.out}" if said.out else f"{said.roads[0]} {said.towards}".strip() if said.roads else ""))
    if said.names and not any(latin for latin, _ in said.names):
        finding.english = " · ".join(filter(None, (_in_english(own) for _, own in said.names[:3])))
    if names:
        finding.rows["Leads to"] = ", ".join(names[:3])
    if said.way:
        finding.rows["Which way"] = _LED[said.way]
    if said.far:
        finding.rows["Still to go"] = ", ".join(f"{text} to {name}" for (text, _), name in zip(said.far, names)) if len(said.far) == len(names) > 1 else said.far[0][0]
    if road := " · ".join(filter(None, (", ".join(said.roads[:3]), f"exit {said.out}" if said.out else ""))):
        finding.rows["Road"] = road
    for n, one in there[:4]:
        finding.spots.append({"lat": one.lat, "lon": one.lon, "label": f"Leads to {names[n]}"[:60]})
    if there and piece.spot is not None and len(finding.rows) < 4:
        finding.rows["From here"] = f"{names[there[0][0]]}: {_away(piece.spot, there[0][1])}"
    kinds = [f"{names[n]} is a {one.kind}{f' in {one.town}' if one.town and plain(one.town) != plain(names[n]) and one.kind != 'town' else ''}" for n, one in there if one.kind and one.known]
    way = f" {_LED[said.way]}" if said.way else ""
    finding.line = f"{kinds[0]}." if kinds else f"The road{way} leads to {' and '.join(names[:2])}." if names else ""
    finding.sources = ["OpenStreetMap"] if any(one.known for _, one in there) else []
    if names:
        finding.links = [("On the map", signs.on_map(", ".join(filter(None, (names[0], piece.town or "")))))]
    finding.sure = (piece.score >= 0.8 or piece.score == 0.0) and (len(there) > 0 or sum(signed) >= 2)
    return finding


def _places_named(said: Said, near: Optional[tuple[float, float]], piece: Piece) -> bool:
    """Whether what the arrow or the distance belongs to is a place or a road, and not what is sold there."""
    for latin, own in said.names:
        name = latin or own
        if _FAST.search(name) or street_in(name, piece.country)[0]:
            return True
        if not tongues.ordinary(name) and premises.says_whose(name) and (own and latin or latin and _town(latin, near, piece.country, next((km for _, km in said.far), 0.0))):
            return True                         # named in two scripts beside an arrow: no shop takes that trouble
    return False


def _fits(near: tuple[float, float], found: There, km: float) -> bool:
    """Whether a town lies about as far away as the sign says, by road from a place that is known only roughly."""
    away = distance_km(Place("", lat=near[0], lon=near[1]), Place("", lat=found.lat, lon=found.lon))
    return away <= 1.3 * km + 30 and away >= 0.35 * km - 30


__all__ = ["look", "arrow", "limit", "measured", "order", "ring", "street_in", "take_apart"]
