"""The last reader: no number and no word is left without a meaning.

What the readers before this one did not know comes here, in any language and in any figures. What it is, is told by its shape
("10:30", "+351 ..."), by what stands beside it ("Gleis" 7) and by what it stands on. What cannot be told is a number or a word,
with the English for it, and says so: ``sure`` is False.

A telephone number tells the country and the town, and never whose it is. Mobile numbers, mail addresses, names of accounts and
whatever could be a number plate are shown, put down nowhere, and never looked up.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from html import unescape
from typing import Any, Callable, Iterable, NamedTuple, Optional
from urllib.parse import quote

from .deduce import _CALLS, _ENDS
from .intel import Finding, Piece, Tools
from .lettering import PLATED, is_plate
from .places import _table as _towns_known, country_name, look_up, plain
from .signs import _STREET
from .sums import _turn
from .tongues import ENGLISH, NAMES, bare, script, table, only_by_place, tongue

WORDS = "https://en.wiktionary.org/api/rest_v1/page/definition/"
READ_WELL, READ_FAIR = 0.9, 0.75        # so well must a word be read to be looked up; and so well, to stand by what it is
LONGEST = 60
LARGE_TOWN = 100_000                    # a smaller one far away bears many a word for a name

#: Town by the figures that follow the country's own. Only what is the same for the whole town. "" is a country where the first figures say nothing of a town.
_AREAS = {"DE": "30 Berlin|40 Hamburg|89 Munich|69 Frankfurt|221 Cologne|211 Düsseldorf|711 Stuttgart|341 Leipzig|351 Dresden|511 Hanover|421 Bremen|911 Nuremberg", "AT": "1 Vienna|316 Graz|732 Linz|662 Salzburg|512 Innsbruck",
          "CH": "44 Zurich|43 Zurich|22 Geneva|31 Bern|61 Basel|21 Lausanne|41 Lucerne|91 Ticino", "GB": "20 London|121 Birmingham|131 Edinburgh|141 Glasgow|151 Liverpool|161 Manchester|113 Leeds|114 Sheffield|117 Bristol|29 Cardiff|28 Northern Ireland",
          "FR": "1 the Paris region|2 the north-west of France|3 the north-east of France|4 the south-east of France|5 the south-west of France", "ES": "91 Madrid|81 Madrid|93 Barcelona|95 Andalusia|96 Valencia", "PT": "21 Lisbon|22 Porto|239 Coimbra|289 Faro|291 Madeira|253 Braga",
          "IT": "06 Rome|02 Milan|011 Turin|010 Genoa|055 Florence|041 Venice|051 Bologna|081 Naples", "NL": "20 Amsterdam|10 Rotterdam|70 The Hague|30 Utrecht", "BE": "2 Brussels|3 Antwerp or Leuven", "CZ": "2 Prague|5 the east or south of Moravia", "PL": "22 Warsaw|12 Kraków|71 Wrocław|61 Poznań|58 Gdańsk",
          "HU": "1 Budapest", "GR": "210 Athens|231 Thessaloniki", "TR": "212 Istanbul, the European side|216 Istanbul, the Asian side|312 Ankara|232 Izmir|242 Antalya|224 Bursa", "IR": "21 Tehran|31 Isfahan|51 Mashhad|71 Shiraz|41 Tabriz", "FI": "9 Helsinki", "SE": "8 Stockholm|31 Gothenburg|40 Malmö", "DK": "",
          "RU": "495 Moscow|499 Moscow|812 Saint Petersburg", "UA": "44 Kyiv|32 Lviv|48 Odesa", "RO": "21 Bucharest|31 Bucharest", "BG": "2 Sofia", "RS": "11 Belgrade", "HR": "1 Zagreb", "SI": "1 Ljubljana", "SK": "2 Bratislava", "IE": "1 Dublin|21 Cork", "EG": "2 Cairo|3 Alexandria",
          "CN": "10 Beijing|20 Guangzhou|21 Shanghai|22 Tianjin|23 Chongqing|24 Shenyang|25 Nanjing|27 Wuhan|28 Chengdu|29 Xi'an|571 Hangzhou|512 Suzhou|755 Shenzhen|532 Qingdao|592 Xiamen", "JP": "3 Tokyo|6 Osaka|75 Kyoto|45 Yokohama|52 Nagoya|11 Sapporo|92 Fukuoka", "KR": "2 Seoul|51 Busan", "TW": "2 Taipei|4 Taichung|7 Kaohsiung",
          "TH": "2 Bangkok", "VN": "24 Hanoi|28 Ho Chi Minh City", "IN": "11 Delhi|22 Mumbai|33 Kolkata|44 Chennai", "NP": "1 the Kathmandu valley", "MY": "3 Kuala Lumpur", "ID": "21 Jakarta", "AU": "2 New South Wales or Canberra|3 Victoria or Tasmania|7 Queensland|8 the west or the middle of Australia",
          "BR": "11 São Paulo|21 Rio de Janeiro|31 Belo Horizonte|41 Curitiba|51 Porto Alegre|61 Brasília|71 Salvador|81 Recife|85 Fortaleza|92 Manaus", "AR": "11 Buenos Aires", "CL": "2 Santiago", "PE": "1 Lima", "MX": "55 Mexico City|33 Guadalajara|81 Monterrey",
          "US": "212 New York|718 New York|213 Los Angeles|310 Los Angeles|415 San Francisco|312 Chicago|305 Miami|202 Washington|617 Boston|702 Las Vegas|206 Seattle"}
#: How a mobile number goes on after the country's figures.
_MOBILE = {"DE": "1[567]", "AT": "6[4-9]", "CH": "7[4-9]", "GB": "7[1-9]", "FR": "[67]", "ES": "[67]", "PT": "9[1236]", "IT": "3", "NL": "6", "BE": "4[5-9]", "CZ": "[67]", "SK": "9", "PL": "4[5]|5[0137]|6[069]|7[2389]|88", "HU": "[2357]0", "GR": "69", "TR": "5", "IR": "9", "FI": "4|50", "SE": "7[02369]",
           "NO": "[49]", "RU": "9", "UA": "39|50|6[3678]|73|9", "RO": "7", "IE": "8[35679]", "CN": "1[3-9]", "JP": "[789]0", "KR": "10", "TW": "9", "TH": "[689]", "VN": "[35789]", "IN": "[6-9]", "NP": "9[78]", "AU": "4", "BR": r"[1-9]\d9\d{8}$", "EG": "1[0125]", "CL": "9", "PE": "9", "HR": "9", "SI": "[3-7][01]", "BG": "[89][789]", "RS": "6"}
#: Free to call, or the same for the whole country: a firm's.
_FIRMS = {"DE": "800|180", "GB": "800|808|3\\d\\d|84[45]", "US": "8(?:00|88|77|66|55|44|33)", "CN": "400|800", "FR": "80", "IT": "800", "ES": "900|90[12]", "PT": "800|808|707", "CZ": "800", "NL": "800|900", "AT": "800", "CH": "800|84", "PL": "80[01]", "AU": "1?800|1300", "BR": "800|400[34]", "TR": "850|444", "JP": "120"}
_TRUNK = frozenset("DE AT CH GB FR NL BE TR IR FI SE UA RO BG RS HR SI SK IE EG CN JP KR TW TH VN IN NP MY ID AU BR".split())      # a 0 stands before the town at home
_LENGTH = {"ES": 9, "PT": 9, "CZ": 9, "PL": 9, "NO": 8, "DK": 8, "GR": 10}        # and here every number has as many figures, without a 0 before it
_NANP = re.compile(r"(?:\+?1[ .-]?)?(\([2-9]\d\d\)\s?|[2-9]\d\d[ .-])[2-9]\d\d[ .-]\d{4}")
_CALLED = re.compile(r"(?:\b(?:tel|phone|telephone|telefon|telefono|teléfono|telefone|téléphone|tél|ph|call|mob(?:ile)?|fax|hotline|whatsapp|тел|τηλ|gsm)\b\.?|☎|✆|📞|电话|電話|热线|熱線|订购|전화|โทร\.?|تلفن|هاتف|טל)\s*[:：]?\s*", re.IGNORECASE)
_PHONE = re.compile(r"(?<![\w.,/])(?:(?:\+|00)\s?[1-9]|\(?0|\(|[1-9])[\d()\s./–-]{6,20}\d(?![\w%°:：]|[.,]\d)")

#: "¥" and "$" are of several countries: the first is the one by itself, the others where the place is known.
_COINS: tuple[tuple[str, str, str], ...] = (
    (r"R\$", "Brazilian reais", "BR"), (r"(?:US|U\.S\.)\s?\$|USD", "US dollars", "US"), (r"HK\$|HKD", "Hong Kong dollars", "HK"), (r"NT\$|NTD|TWD", "Taiwan dollars", "TW"), (r"S\$|SGD", "Singapore dollars", "SG"), (r"(?:A|AU)\$|AUD", "Australian dollars", "AU"),
    (r"(?:C|CA)\$|CAD", "Canadian dollars", "CA"), (r"€|EUR(?:OS?)?", "euros", ""), (r"£|GBP", "pounds", "GB"), (r"₹|Rs\.?|INR|NPR", "rupees", ""), (r"₺|TL|TRY", "Turkish lira", "TR"), (r"₽|руб\.?|RUB", "roubles", "RU"), (r"₴|грн\.?|UAH", "hryvnia", "UA"), (r"₩|원|KRW", "won", "KR"),
    (r"฿|บาท|THB", "baht", "TH"), (r"₫|đ|VND", "dong", "VN"), (r"₪|ILS", "shekels", "IL"), (r"Kč|CZK", "Czech koruna", "CZ"), (r"zł|PLN", "zloty", "PL"), (r"Ft|HUF", "forint", "HU"), (r"CHF|Fr\.", "Swiss francs", "CH"), (r"RM|MYR", "ringgit", "MY"), (r"Rp\.?|IDR", "rupiah", "ID"),
    (r"元|人民币|RMB|CNY", "yuan", "CN"), (r"円|JPY", "yen", "JP"), (r"تومان", "toman", "IR"), (r"ریال", "rials", "IR"), (r"¥|￥", "yuan or yen", "CN JP"), (r"kr\.?|SEK|NOK|DKK", "crowns", "SE NO DK IS"), (r"\$", "dollars", "US"))
_DOLLARS = {"US": "US dollars", "CA": "Canadian dollars", "AU": "Australian dollars", "NZ": "New Zealand dollars", "SG": "Singapore dollars", "HK": "Hong Kong dollars", "TW": "Taiwan dollars", "MX": "Mexican pesos", "AR": "Argentine pesos", "CL": "Chilean pesos", "CO": "Colombian pesos", "CU": "Cuban pesos", "UY": "Uruguayan pesos"}
_CROWNS = {"SEK": "Swedish kronor", "NOK": "Norwegian kroner", "DKK": "Danish kroner", "SE": "Swedish kronor", "NO": "Norwegian kroner", "DK": "Danish kroner", "IS": "Icelandic krónur", "CZ": "Czech koruna"}
_COIN = "|".join(f"(?:{sign})" for sign, _, _ in _COINS)
_AMOUNT = r"\d{1,3}(?:[ .,'’]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,3})?"
_PRICE = re.compile(rf"(?<![\w.,])(?:(?P<before>{_COIN})\s?(?P<a>{_AMOUNT})(?:[.,]?[-–—]{{1,2}})?|(?P<b>{_AMOUNT})(?:[.,]?[-–—]{{1,2}})?\s?(?P<after>{_COIN}))(?![^\W\d_]|\d)")
_FUEL = re.compile(r"\b(?:diesel|gasoil|gasóleo|nafta|natural 95|unleaded|super ?(?:95|98|plus)?|e10|e5|sp ?9[58]|benzin[ae]?|gasolina|lpg|petrol)\b|[铝#号]?9[258]#|柴油|汽油", re.IGNORECASE)

_MONTHS = {word: n for n, words in enumerate("""jan january januar janvier enero janeiro gennaio leden ledna ocak января styczeń stycznia|feb february februar février fevrier febrero fevereiro febbraio únor února şubat февраля luty lutego
    mar march märz maerz mars marzo março brezen března mart марта marzec marca|apr april avril abril aprile duben dubna nisan апреля kwiecień kwietnia|may mai mayo maio maggio květen května mayıs мая maj maja|jun june juni juin junio junho giugno červen června haziran июня czerwiec czerwca
    jul july juli juillet julio julho luglio červenec července temmuz июля lipiec lipca|aug august août aout agosto srpen srpna ağustos августа sierpień sierpnia|sep sept september septembre septiembre setembro settembre září eylül сентября wrzesień września|oct october oktober octobre octubre outubro ottobre říjen října ekim октября październik października
    nov november novembre noviembre novembro listopad listopadu kasım ноября listopada|dec december dezember décembre decembre diciembre dezembro dicembre prosinec prosince aralık декабря grudzień grudnia""".replace("\n", "|").split("|"), 1) for word in words.split()}
_MONTH_SAID = ("", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
_MONTH = "|".join(sorted(map(re.escape, _MONTHS), key=len, reverse=True))
_TIME = re.compile(r"(?<![\d.:,+-])([01]?\d|2[0-4])\s?[:：hH时時]\s?([0-5]\d)(?:\s?[:：]\s?[0-5]\d)?\s?([ap]\.?m\b\.?)?(?![\d:])", re.IGNORECASE)
_TWELVE = re.compile(r"(?<![\d.:])(1[0-2]|[1-9])\s?([ap]\.?m)\b\.?", re.IGNORECASE)
_TO = r"\s*(?:-|–|—|~|to|bis|à|a|às|until|至|から|до)\s*"
_HOURS = re.compile(rf"(?<![\d.:,+])(\d{{1,2}}(?:[:：.]\d{{2}})?\s?(?:[ap]\.?m\.?)?){_TO}(\d{{1,2}}(?:[:：.]\d{{2}})?\s?(?:[ap]\.?m\.?)?)(?![\d:%])", re.IGNORECASE)
_UNITS = {"km/h": "speed", "kmh": "speed", "kph": "speed", "mph": "speed", "公里/小时": "speed", "km": "length", "公里": "length", "км": "length", "کیلومتر": "length", "m": "length", "米": "length", "м": "length", "ft": "length", "mi": "length", "miles": "length", "mile": "length", "yd": "length", "yds": "length", "cm": "length", "mm": "length",
          "t": "weight", "吨": "weight", "kg": "weight", "公斤": "weight", "кг": "weight", "g": "weight", "克": "weight", "lb": "weight", "lbs": "weight", "oz": "weight", "l": "volume", "ml": "volume", "cl": "volume", "litre": "volume", "litres": "volume"}
_PLAIN_UNIT = {"kmh": "km/h", "公里/小时": "km/h", "公里": "km", "км": "km", "کیلومتر": "km", "米": "m", "м": "m", "yds": "yd", "吨": "t", "公斤": "kg", "кг": "kg", "克": "g"}
_MEASURE = re.compile(rf"(?<![\w.,/])(\d{{1,3}}(?:[ ,]\d{{3}})+|\d+(?:[.,]\d+)?)\s?({'|'.join(sorted(map(re.escape, _UNITS), key=len, reverse=True))})(?![^\W\d_]|\d)", re.IGNORECASE)
_OTHER_UNIT = re.compile(r"(?<![\w.,/])(\d+(?:[.,]\d+)?)\s?(kWh|MWh|kW|MW|hp|PS|CV|kV|V|W|Hz|kHz|MHz|GHz|mAh|Ah|GB|TB|MB|dB|bar|psi|cc|cm³|ccm|m²|m2|㎡|ha|kcal|kJ|rpm)(?![^\W\d_]|\d)")
_MEASURES = {"kwh": "energy", "mwh": "energy", "kw": "power", "mw": "power", "hp": "power", "ps": "power", "cv": "power", "kv": "voltage", "v": "voltage", "w": "power", "hz": "frequency", "khz": "frequency", "mhz": "frequency", "ghz": "frequency", "mah": "battery charge", "ah": "battery charge",
             "gb": "storage", "tb": "storage", "mb": "storage", "db": "loudness", "bar": "pressure", "psi": "pressure", "cc": "engine size", "cm³": "engine size", "ccm": "engine size", "m²": "area", "m2": "area", "㎡": "area", "ha": "area", "kcal": "food energy", "kj": "food energy", "rpm": "turns a minute"}
_HEAT = re.compile(r"(?<![\w.,])([+\-−–]?\d{1,3}(?:[.,]\d)?)\s?(?:°\s?([CF])?|º\s?([CF])|℃|(℉))(?!\w)")
_SHARE = re.compile(r"(?<![\w.,])([+\-−–]?)\s?(\d{1,3}(?:[.,]\d+)?)\s?[%％٪]\s?(off|rabatt|sleva|descuento|dto|desconto|sconto|de réduction|indirim|скидка)?", re.IGNORECASE)
_TENTHS = re.compile(r"(?<![\d.])(\d(?:\.\d)?)\s?折")
_SALE = re.compile(r"\b(?:off|sale|soldes|saldi|rebajas|rabatt|sleva|výprodej|descuento|desconto|promo\w*|sconto|discount|indirim|скидк\w*|akce)\b|优惠|特价|打折|割引|تخفیف|חצי מחיר", re.IGNORECASE)
_WEB = re.compile(r"(?<![\w@.])(?:https?://)?((?:[a-z0-9](?:[a-z0-9-]{0,40}[a-z0-9])?\.)+([a-z]{2,10}))((?:/[\w./?=&%#~+-]*)?)(?![\w@])", re.IGNORECASE)
_MAIL = re.compile(r"[\w.+-]+\s?@\s?((?:[a-z0-9-]+\.)+[a-z]{2,10})\b", re.IGNORECASE)
_ACCOUNT = re.compile(r"(?<![\w.])@[a-z0-9_](?:[a-z0-9_.]{1,28}[a-z0-9_])", re.IGNORECASE)
#: What an address may end in where nothing else shows that it is one: "Dr.No" is none.
_ENDINGS = frozenset("com org net edu gov int info biz shop store online site app dev tv travel museum aero eu asia london berlin paris amsterdam brussels wien tokyo nyc taxi hotel bar cafe restaurant club".split()) | (_ENDS.keys() - {"is", "no", "it", "at", "be", "in", "my", "us", "do", "la", "id", "de", "es"}) | {"io", "ai", "co", "me"}
_WORDY_ENDS = frozenset("is no it at be in my us do la id de es me bar club hotel taxi".split())      # also words: an address only with "www" before, or written small

_LABELLED: tuple[tuple[str, str, str], ...] = (       # what it is called, the words before, the words or signs after
    ("Platform", r"platforms?|plat|gleis|bahnsteig|voie|quai|and[eé]n|v[ií]a|binario|n[aá]stupi[sš]t[eě]|peron|plataforma|laituri|raide|perron|spoor|путь|платформа|سکو|ชานชาลา", r"站台|月台|番線|번\s?홈|platform"),
    ("Exit", r"exit|ausgang|ausfahrt|sortie|salida|sa[ií]da|uscita|v[yý]chod|výjezd|[cç]ıkış|wyj[sś]cie|uitgang|utg[aå]ng|выход|خروجی|ทางออก|出口", r"号出?口|號出?口|番出口|번\s?출구|出口|exit"),
    ("Gate", r"gate|flugsteig|porte|puerta|port[aã]o|登机口|登機口|گیت", r"号登机口|號登機口|番ゲート|번\s?게이트"),
    ("Room", r"room|rm|zimmer|raum|chambre|habitaci[oó]n|quarto|sala|salle|pokoj|m[ií]stnost|каб\.?|اتاق|ห้อง", r"号?室|號?室|号房|호실"),
    ("Floor", r"floor|level|etage|étage|piso|piano|patro|kat|stock|stockwerk|kerros|våning|этаж|طبقه|ชั้น|地下(?=\d)", r"(?:st|nd|rd|th)?\s?floor|\.?\s?(?:stock|stockwerk|etage|og|patro|kat|kerros|piętro)|(?:er|e|ème)\s?étage|[ºo°]\s?(?:piso|piano|andar)|层|層|楼|樓|階|층"),
    ("Line", r"line|linie|ligne|l[ií]nea|linha|linka|linea|linia|linja|линия|маршрут|خط|สาย", r"号线|號線|路公交|번\s?버스|호선"),
    ("Carriage", r"carriage|coach|wagen|voiture|coche|carruagem|carrozza|vůz|vagon|вагон|واگن", r"号车厢?|號車廂?|号車|호차"),
    ("Seat", r"seat|sitz(?:platz)?|place|asiento|lugar|posto|sedadlo|koltuk|место|صندلی", r"号?座|番席|번\s?좌석"),
    ("Track section", r"section|abschnitt|sector|sektor", r"(?!)"), ("Table", r"table|tisch|mesa|tavolo|st[uů]l|masa", r"号桌|番テーブル"), ("Page", r"page|seite|página|pagina|strana", r"页|頁"),
    ("Kilometre stone", r"(?<!\d)km", r"(?!)"), ("Serial number", r"s/n|sn|serial(?:\s?(?:no|number))?\.?|ser\.?\s?no\.?|fabrik(?:\s?-?\s?)nr\.?|works?\s?no\.?|výr\.?\s?č(?:ís)?\.?|序列号|編號|编号|製造番号", r"(?!)"),
    ("Model", r"model|modell|modèle|modelo|型号|型號|type|typ", r"型"), ("House number", r"house\s?n?o?\.?|hausnummer|پلاک|門牌", r"号(?!线|口|车|楼|登|室)|號(?!線|口|車|樓|登|室)|弄|番地"))
_COUNTED, _MIXED = r"[A-Z]?\d{1,4}[A-Z]?", r"[A-Z0-9][A-Z0-9./-]*\d[A-Z0-9./-]*"
_ID = rf"(?:{_COUNTED}|[A-Z](?![^\W\d_]))"
_LABELS = tuple((what, re.compile(rf"(?<![^\W\d_])(?:{before})[\s.:：#№-]{{0,3}}(?P<n>{_MIXED if what in ('Serial number', 'Model') else _ID})(?![\w%])", re.IGNORECASE),
                 re.compile(rf"(?<![\w.,])(?P<n>{_COUNTED}|[A-Z](?=号|號|번|出口))\s?(?:{after})(?![a-z\d])", re.IGNORECASE)) for what, before, after in _LABELLED)
_LABEL_ALONE = tuple((what, re.compile(rf"\W*(?:{before})\W*", re.IGNORECASE)) for what, before, _ in _LABELLED if what != "Kilometre stone")
_LIMIT = re.compile(r"\b(?:max(?:imum|\.)?|limit|höchst\w*|límite|limite|nejvýš)\b|限速|限重|限高|限宽|最高|最大|حداکثر", re.IGNORECASE)
_CLEAR = re.compile(r"\b(?:height|clearance|headroom|durchfahrtsh[öo]he|altura|hauteur|altezza|výška)\b|限高|高さ", re.IGNORECASE)
_SINCE = re.compile(r"\b(?:since|est\.?|established|founded|built|anno|seit|gegr\.?|depuis|fond[ée]e?|desde|fundad[ao]|dal|dal 1|fondat[ao]|zal(?:oženo)?\.?|od roku|kuruluş|c\. ?(?=\d))\b|始于|創業|创立|创于|تأسیس|©", re.IGNORECASE)
_STREET_HERE = re.compile(r"[\u4e00-\u9fff]{1,8}(?:路|街|大道|巷|弄|胡同|通り|丁目)|(?:[가-힣]+(?:로|길)\b)|(?:خیابان|کوچه|بلوار|شارع)|\b(?:ulice|náměstí|nám\.|třída|ul\.|улица|ул\.|sokak|caddesi|sok\.|cad\.|katu|tie)\b|\w{3,}(?:katu|gatan|straße|strasse)\b", re.IGNORECASE)
_ON_SCREEN = re.compile(r"\b(?:ft|ht|half|final|score|set|goals?|home|guest|away|quarter|q[1-4]|overtime)\b|比分", re.IGNORECASE)

#: Emergency numbers, by country: only where a word beside says what it is about.
_HELP = {"112": "the emergency number in all of Europe and in many countries beyond", "911": "the emergency number in North America", "999": "the emergency number in Britain and some other countries", "000": "the emergency number in Australia"}
_HELP_IN = {("CN", "110"): "the police", ("CN", "120"): "the ambulance", ("CN", "119"): "the fire brigade", ("JP", "110"): "the police", ("JP", "119"): "the fire brigade and the ambulance", ("KR", "112"): "the police", ("KR", "119"): "the fire brigade and the ambulance", ("IR", "110"): "the police", ("IR", "115"): "the ambulance",
            ("IR", "125"): "the fire brigade", ("TR", "112"): "all emergencies", ("BR", "190"): "the police", ("BR", "192"): "the ambulance", ("BR", "193"): "the fire brigade", ("DE", "110"): "the police", ("CZ", "158"): "the police", ("CZ", "155"): "the ambulance", ("CZ", "150"): "the fire brigade",
            ("FR", "15"): "the ambulance", ("FR", "17"): "the police", ("FR", "18"): "the fire brigade", ("RU", "102"): "the police", ("RU", "103"): "the ambulance", ("RU", "101"): "the fire brigade", ("IN", "100"): "the police", ("NP", "100"): "the police", ("TH", "191"): "the police"}
_HELP_WORD = re.compile(r"\b(?:sos|emergency|notruf|police|policie|polizei|pol[ií]c[ií]a|polis|polizia|fire|feuerwehr|hasiči|ambulance|urgence\w*|emerg[eê]ncia|bombeiros|полиция|call|samu)\b|报警|急救|公安|警察|消防|救急|اورژانس|پلیس|آتش", re.IGNORECASE)

#: Short signs that mean the same nearly everywhere. Those that mean more than one thing are in doubt by themselves.
_SHORT = {"wc": ("Toilets", True), "sos": ("Call for help", True), "atm": ("Cash machine", True), "cctv": ("Cameras watch here", True), "wifi": ("Wireless internet", True), "wi-fi": ("Wireless internet", True), "vip": ("For guests of honour", True), "taxi": ("Taxis", True), "ev": ("Electric vehicles", False),
          "p": ("Parking", False), "i": ("Information", False), "h": ("Hospital, hotel or stop", False), "m": ("Underground railway, or men", False), "u": ("Underground railway, where German is spoken", False), "s": ("Suburban railway, where German is spoken", False), "t": ("Tram or tunnel", False), "w": ("Women, or west", False),
          "n": ("North", False), "e": ("East, or an exit", False), "nr": ("Number", False), "no": ("Number, or no", False), "xl": ("Extra large", True), "xxl": ("Very large", True), "l": ("Large, or left", False), "ok": ("All right", True), "24h": ("Open day and night", True), "24/7": ("Open day and night, every day", True), "24小时": ("Open day and night", True),
          "fm": ("Radio, on very short waves", False), "tv": ("Television", True), "ac": ("Air conditioning, or alternating current", False), "ltd": ("A company with limited liability", True), "gmbh": ("A company with limited liability, in German", True), "s.r.o": ("A company with limited liability, in Czech", True), "vat": ("Tax on sales", True),
          "eur": ("Euros", True), "usd": ("US dollars", True), "led": ("Lamps of light-emitting diodes", True), "diy": ("Do it yourself", True)}
_WEEKDAYS = {word: day for day, words in {"Monday": "monday mon montag lundi lunes segunda-feira lunedì pondělí pazartesi понедельник 星期一 周一 月曜日 دوشنبه", "Tuesday": "tuesday tue dienstag mardi martes terça-feira martedì úterý salı вторник 星期二 周二 火曜日 سه‌شنبه", "Wednesday": "wednesday wed mittwoch mercredi miércoles quarta-feira mercoledì středa çarşamba среда 星期三 周三 水曜日 چهارشنبه",
                                            "Thursday": "thursday thu donnerstag jeudi jueves quinta-feira giovedì čtvrtek perşembe четверг 星期四 周四 木曜日 پنجشنبه", "Friday": "friday fri freitag vendredi viernes sexta-feira venerdì pátek cuma пятница 星期五 周五 金曜日 جمعه", "Saturday": "saturday sat samstag samedi sábado sabato sobota cumartesi суббота 星期六 周六 土曜日 شنبه",
                                            "Sunday": "sunday sonntag dimanche domingo domenica neděle pazar воскресенье 星期日 星期天 周日 日曜日 یکشنبه"}.items() for word in words.split()}
#: Who gave out the number under the bars. It says where the firm is registered, and not where the thing was made.
_BARS = ((0, 19, "the United States or Canada"), (30, 37, "France"), (40, 44, "Germany"), (45, 45, "Japan"), (49, 49, "Japan"), (46, 46, "Russia"), (50, 50, "the United Kingdom"), (54, 54, "Belgium or Luxembourg"), (57, 57, "Denmark"), (64, 64, "Finland"), (69, 69, "China"), (70, 70, "Norway"), (73, 73, "Sweden"),
         (76, 76, "Switzerland"), (80, 83, "Italy"), (84, 84, "Spain"), (87, 87, "the Netherlands"), (90, 91, "Austria"), (93, 93, "Australia"), (94, 94, "New Zealand"))
_BARS_THREE = {"471": "Taiwan", "489": "Hong Kong", "520": "Greece", "560": "Portugal", "590": "Poland", "594": "Romania", "599": "Hungary", "626": "Iran", "729": "Israel", "750": "Mexico", "789": "Brazil", "790": "Brazil", "779": "Argentina", "780": "Chile", "859": "the Czech Republic", "858": "Slovakia", "868": "Turkey", "869": "Turkey",
               "880": "South Korea", "885": "Thailand", "888": "Singapore", "890": "India", "893": "Vietnam", "899": "Indonesia", "955": "Malaysia", "383": "Slovenia", "385": "Croatia", "380": "Bulgaria", "539": "Ireland", "622": "Egypt"}


class _Part(NamedTuple):
    """One thing that a text says, where it stands in there, and how telling it is."""
    weight: int
    span: tuple[int, int]
    finding: Finding


def figures(text: str) -> str:
    """Every figure as 0 to 9: also "۱۲۳" and "１２３"."""
    return "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in unicodedata.normalize("NFKC", text))


def _number(said: str) -> float:
    """"1.299,50", "1,299.50" and "12 000" are what they say: a mark with three figures behind it parts thousands."""
    said = re.sub(r"[ '’]", "", said)
    marks = re.findall(r"[.,]", said)
    if len(set(marks)) == 2:
        last = max(said.rfind("."), said.rfind(","))
        return float(re.sub(r"[.,]", "", said[:last]) + "." + said[last + 1:])
    if marks and (len(marks) > 1 or re.fullmatch(r"[1-9]\d{0,2}[.,]\d{3}", said)):
        return float(re.sub(r"[.,]", "", said))
    return float(said.replace(",", "."))


def _sum_said(said: str) -> str:
    """An amount of money as it is written in English."""
    return f"{_number(said):,.2f}".removesuffix(".00")


def _plain(value: float) -> str:
    shown = f"{value:,.1f}" if abs(value) < 100 else f"{value:,.0f}"
    return shown.removesuffix(".0")


def _for(country: str) -> str:
    name = country_name(country)
    return f"the {name}" if re.match(r"United|Netherlands|Philippines", name) else name


# -- each kind by its shape
def _phones(text: str, piece: Piece) -> Iterable[_Part]:
    for match in _PHONE.finditer(text):
        said = match.group().strip(" .-/")
        called = _CALLED.search(text[max(0, match.start() - 16):match.start()] + "\0")
        labelled = bool(called) and not text[max(0, match.start() - 16):match.start()][called.end():].strip(" :：.+(") or any(_CALLED.fullmatch(one.strip() + " ") for one in piece.beside)
        found = _phone(said, piece, labelled)
        if found is not None:
            yield _Part(90, match.span(), found)
    for match in _CALLED.finditer(text):            # "Tel 110": too short for a shape
        short = re.match(r"(\d{3,6})(?![\d\s.-]*\d)", text[match.end():])
        if short:
            yield _Part(60, (match.start(), match.end() + short.end()), Finding("Phone number", short[1], rows={"It is": "a short number, good in this country only"}))


def _phone(said: str, piece: Piece, labelled: bool = False) -> Optional[Finding]:
    """The country and the town, by how it begins. None when it is no telephone number, as far as can be told."""
    digits = re.sub(r"\D", "", said)
    if not 7 <= len(digits) <= 15 or re.fullmatch(r"\d{4}[-./]\d{1,2}[-./]\d{1,2}|\d{1,2}[-./]\d{1,2}[-./]\d{2,4}|(?:19|20)\d\d\s?[-–]\s?(?:19|20)\d\d", said):
        return None
    land, rest, sure = "", "", True
    if said.startswith("+") or re.match(r"00\s?[1-9]", said):
        after = digits[2:] if said.startswith("00") else digits
        size = next((n for n in (3, 2) if after[:n] in _CALLS), 0)
        if size:
            land, rest = _CALLS[after[:size]], after[size:]
        elif after[0] == "7" and len(after) == 11:
            land, rest = ("RU" if after[1] not in "67" else "KZ"), after[1:]
        elif after[0] == "1" and len(after) == 11:
            land, rest = "US", after[1:]
        elif said.startswith("00") and not labelled:
            return None
        else:
            return Finding("Phone number", said, rows={"It is": "with a country's own number before it"}, sure=False, kept=False)
        rest = rest if land == "IT" else rest.lstrip("0")
        if not 7 <= len(rest) <= 12:
            sure = False
    elif piece.country in ("US", "CA") and _NANP.fullmatch(said):
        land, rest = "US", digits[-10:]
    elif piece.country == "CN" and re.fullmatch(r"(?:1[3-9]\d{9}|[48]00\d{7})", digits):
        land, rest = "CN", digits
    elif piece.country in _LENGTH and len(digits) == _LENGTH[piece.country] and (labelled or re.fullmatch(r"\d{2,4}(?:[ .-]\d{2,4}){2,4}", said)):
        land, rest = piece.country, digits
    elif piece.country == "IT" and digits[0] in "03" and 9 <= len(digits) <= 11:
        land, rest = "IT", digits
    elif digits[0] == "0" and digits[1] != "0" and 9 <= len(digits) <= 12 and (piece.country in _TRUNK or re.match(r"\(?0\d{1,4}[)\s/-]", said)):
        land, rest = (piece.country if piece.country in _TRUNK else ""), digits[1:]
    elif not (labelled or re.fullmatch(r"\(\d{2,4}\)\s?\d{3,4}[ -]\d{3,4}", said)):
        return None
    else:
        land = ""
    if not land:
        return Finding("Phone number", said, rows={"Country": "not said in the number"}, sure=labelled, kept=False)
    found = Finding("Phone number", said, rows={"Country": "United States or Canada" if land == "US" else country_name(land)}, sure=sure, kept=False)
    firm, mobile = re.match(_FIRMS.get(land, "(?!)"), rest), re.match(_MOBILE.get(land, "(?!)"), rest)
    where = "" if firm or mobile else next((town for code, town in sorted((one.split(" ", 1) for one in _AREAS.get(land, "").split("|") if one), key=lambda one: -len(one[0])) if rest.startswith(code)), "")
    if firm:
        found.rows["It is"] = "one number for the whole country, as firms have"
    elif mobile:
        found.rows["It is"] = "a mobile telephone"
    elif where:
        found.rows["Town"] = where
        found.line = f"The figures after the country's are those of {where}."
    # A firm's number on a sign is public. A mobile, or a number on somebody's car, may be a person's: it is shown, and kept nowhere.
    found.kept = bool((firm or where) and piece.on not in ("car", "motorcycle"))
    return found


def _webs(text: str, piece: Piece) -> Iterable[_Part]:
    for match in _MAIL.finditer(text):
        host = match[1].lower()
        yield _Part(95, match.span(), Finding("Mail address", re.sub(r"\s", "", match.group()), rows={"Kept by": host}, line="It may be a person's, so nothing is looked up about it.", kept=False))
    for match in _WEB.finditer(text):
        host, end = match[1], match[2].lower()
        shown = match.group().lower().startswith(("http", "www."))
        if not shown and (end not in _ENDINGS and end not in _WORDY_ENDS or (end in _WORDY_ENDS or len(host) < 6) and host != host.lower() or host.replace(".", "").isdigit()):
            continue
        host = host.lower()
        name = host.removeprefix("www.")
        found = Finding("Web address", name + match[3].rstrip("/."), site=f"https://{host}", links=[(name, f"https://{host}{match[3]}")], sure=shown or end in _ENDINGS)
        if end in _ENDS and end not in ("co", "io", "ai", "tv", "me"):
            found.rows["Ends in"] = f".{end}, {_for(_ENDS[end])}"
        elif end in ("gov", "edu", "museum", "aero"):
            found.rows["Ends in"] = {"gov": ".gov, an office of the United States", "edu": ".edu, a university, mostly American", "museum": ".museum, a museum", "aero": ".aero, a firm in aviation"}[end]
        yield _Part(92, match.span(), found)
    for match in _ACCOUNT.finditer(text):
        yield _Part(88, match.span(), Finding("Account name", match.group(), line="The name of an account on a social network. Whose it is, is not looked up.", kept=False))


def _year_said(year: int, country: str) -> str:
    """The year as it is counted elsewhere, for the calendars that stand on signs."""
    if country == "IR" and 1300 <= year <= 1420:
        return f"{year + 621} to {year + 622}"
    if country == "TH" and 2440 <= year <= 2600:
        return str(year - 543)
    return ""


def _dates(text: str, piece: Piece) -> Iterable[_Part]:
    def made(match: re.Match, year: Optional[int], month: int, day: Optional[int], sure: bool = True) -> Iterable[_Part]:
        if not 1 <= month <= 12 or day is not None and not 1 <= day <= 31 or year is not None and not 1500 <= year <= 2100:
            return
        said = " ".join(filter(None, (str(day) if day else "", _MONTH_SAID[month], str(year) if year else "")))
        yield _Part(80, match.span(), Finding("Date", match.group().strip(" ."), rows={"That is": said}, sure=sure, **({"line": "Day and month could be the other way round."} if not sure else {})))
    for match in re.finditer(r"(?<!\d)((?:19|20)\d\d)\s?[-./年]\s?(\d{1,2})\s?(?:[-./月]\s?(\d{1,2})\s?日?|月)(?![\d.,-]*\d)", text):
        yield from made(match, int(match[1]), int(match[2]), int(match[3]) if match[3] else None)
    for match in re.finditer(r"(?<![\d.])(\d{1,2})月(\d{1,2})日", text):
        yield from made(match, None, int(match[1]), int(match[2]))
    for match in re.finditer(r"(?<![\d.,/-])(\d{1,2})\s?([./-])\s?(\d{1,2})\s?\2\s?((?:19|20)?\d\d)(?![\d.,/-]*\d)", text):
        a, b, year = int(match[1]), int(match[3]), int(match[4])
        if len(match[4]) == 2 and match[2] == "-":
            continue                                    # "12-34-56" is a number of some kind
        year += (1900 if year > 60 else 2000) if year < 100 else 0
        american = piece.country == "US"
        day, month = (b, a) if american and a <= 12 or b > 12 else (a, b)
        yield from made(match, year, month, day, sure=a > 12 or b > 12 or a == b or bool(piece.country) or match[2] == ".")
    for match in re.finditer(rf"(?<!\w)(?:(\d{{1,2}})(?:st|nd|rd|th|\.|º)?\s?(?:de\s|of\s)?)?({_MONTH})\b\.?(?:\s?(\d{{1,2}})(?:st|nd|rd|th)?(?![\d:.]))?(?:,?\s?(?:de\s)?((?:19|20)\d\d))?(?!\w)", text, re.IGNORECASE):
        if match[1] or match[3] or match[4]:             # "may" alone is a word
            yield from made(match, int(match[4]) if match[4] else None, _MONTHS[match[2].lower()], int(match[1] or match[3]) if match[1] or match[3] else None)
    for match in re.finditer(r"(?<![\w.,:/+-])(1[1-9]\d\d|20\d\d|2[45]\d\d)\s?(?:([–-])\s?(1[1-9]\d\d|20\d\d))?(?![\w:/%]|[.,-]\d)", text):
        year, until = int(match[1]), int(match[3]) if match[3] else 0
        since = bool(_SINCE.search(text[:match.start()]) or any(_SINCE.fullmatch(one.strip()) for one in piece.beside)) or text[match.end():match.end() + 1] == "年"
        other = _year_said(year, piece.country)
        if until > year:
            yield _Part(70, match.span(), Finding("Years", f"{year} to {until}", rows={"Apart": f"{until - year} years"}, sure=since))
        elif since and 1100 <= year <= 2100:
            yield _Part(72, match.span(), Finding("Year", str(year), rows={"It says": "since that year" if text[match.end():match.end() + 1] != "年" else "the year"}))
        elif other or 1700 <= year <= 2035:
            yield _Part(20, match.span(), Finding("Perhaps a year" if not other else "Year", str(year), rows={"Elsewhere": other} if other else {}, line=f"By the calendar used there it is {other} elsewhere." if other else "", sure=False))
    for match in re.finditer(r"(?<!\w)(?:AD|ANNO|A\.D\.)?\s?(M{1,2}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3}))(?!\w)", text):
        year = _roman(match[1])
        if len(match[1]) >= 4 and 1400 <= year <= 2100:
            yield _Part(70, match.span(), Finding("Year", match[1], rows={"That is": str(year)}, line=f"It is the year {year} in Roman figures, as builders put it on a house."))


def _roman(said: str) -> int:
    worth = [dict(zip("IVXLCDM", (1, 5, 10, 50, 100, 500, 1000)))[c] for c in said]
    return sum(-a if a < b else a for a, b in zip(worth, [*worth[1:], 0]))


def _clock(said: str) -> Optional[int]:
    """Minutes after midnight."""
    found = re.fullmatch(r"(\d{1,2})(?:[:：.](\d{2}))?\s?([ap])?.*", said.strip(), re.IGNORECASE)
    if not found or int(found[1]) > 24 or int(found[2] or 0) > 59 or found[3] and not 1 <= int(found[1]) <= 12:
        return None
    hour = int(found[1]) % 12 + 12 * (found[3].lower() == "p") if found[3] else int(found[1])
    return 60 * hour + int(found[2] or 0)


def _times(text: str, piece: Piece) -> Iterable[_Part]:
    for match in _HOURS.finditer(text):
        a, b = _clock(match[1]), _clock(match[2])
        marked = re.search(r"[:：]|[ap]\.?m", match.group(), re.IGNORECASE)
        if a is None or b is None or a == b or not (marked or re.search(r"\.\d\d\D+\d+\.\d\d", match.group()) and re.search(r"open|geöffnet|otevřeno|ouvert|abierto|aberto|aperto|营业|hodin", text, re.IGNORECASE)):
            continue
        long = (b - a) % 1440
        yield _Part(78, match.span(), Finding("Hours", re.sub(r"\s+", " ", match.group().strip()), rows={"From": f"{a // 60:02}:{a % 60:02}", "To": f"{b // 60:02}:{b % 60:02}", "That is": f"{_plain(long / 60)} hours"}))
    for match in re.finditer(r"(?<![\d.:,+-])24\s?(?:h|hrs?|hours?|hodin|horas|heures|ore|stunden|std\.?|saat|小时|小時|時間|시간|ساعته)(?![^\W\d_])", text, re.IGNORECASE):
        yield _Part(79, match.span(), Finding("Hours", match.group(), rows={"Open": "day and night"}))
    for match in _TIME.finditer(text):
        at = _clock(f"{match[1]}:{match[2]} {match[3] or ''}")
        if at is not None and at <= 1440:
            wall = not re.search(r"[^\W\d_]", text.replace(match.group(), "")) and not piece.on
            yield _Part(75, match.span(), Finding("Time", match.group().strip(), rows={"That is": f"{at // 60 % 24:02}:{at % 60:02}"} if match[3] else {"It is": "a clock, or a time of departure"} if wall else {}))
    for match in _TWELVE.finditer(text):
        at = _clock(match.group())
        yield _Part(74, match.span(), Finding("Time", match.group().strip(), rows={"That is": f"{at // 60:02}:{at % 60:02}"}))


def _prices(text: str, piece: Piece) -> Iterable[_Part]:
    for match in _PRICE.finditer(text):
        sign, said = match["before"] or match["after"], match["a"] or match["b"]
        name, lands = next((name, lands) for pattern, name, lands in _COINS if re.fullmatch(pattern, sign))
        if name == "dollars":
            name = _DOLLARS.get(piece.country, "dollars")
        elif name == "yuan or yen":
            name = {"CN": "yuan", "JP": "yen"}.get(piece.country, name)
        elif name == "crowns":
            name = _CROWNS.get(sign.rstrip("."), "") or _CROWNS.get(piece.country, name)
        elif name == "rupees" and piece.country in ("IN", "NP", "LK", "PK"):
            name = {"IN": "Indian", "NP": "Nepalese", "LK": "Sri Lankan", "PK": "Pakistani"}[piece.country] + " rupees"
        found = Finding("Price", match.group().strip(), rows={"That is": f"{_sum_said(said)} {name}"})
        per = re.match(r"\s?/\s?(kg|l|g|100 ?g|h|hod|std|day|night|noc|person|os|m²?)\b", text[match.end():], re.IGNORECASE)
        if per:
            found.rows["For each"] = {"h": "hour", "hod": "hour", "std": "hour", "l": "litre", "noc": "night", "os": "person"}.get(per[1].lower(), per[1])
        if name in ("toman", "rials") and _number(said) >= 1000:
            found.rows["Note"] = "1 toman is 10 rials"
        if sign in ("Fr.", "TL", "RM", "Rs", "đ", "Ft") and lands and piece.country and piece.country not in lands.split():
            found.sure = False
        yield _Part(82, (match.start(), match.end() + (per.end() if per else 0)), found)
    for match in re.finditer(r"(?<![\d.,])([0-3][.,]\d{2}[0-9⁹]?)(?![\d%])", text):
        if _FUEL.search(" ".join((text, *piece.beside))):
            yield _Part(66, match.span(), Finding("Price of fuel", match.group(), rows={"For each": "litre"}, sure=False))


def _shares(text: str, piece: Piece) -> Iterable[_Part]:
    around = " ".join((text, *piece.beside))
    for match in _SHARE.finditer(text):
        said = match[2].replace(",", ".")
        cheaper = bool(match[3]) or match[1] in tuple("-−–") and match[1] or bool(_SALE.search(around))
        if cheaper and float(said) <= 100:
            yield _Part(76, match.span(), Finding("Discount", match.group().strip(), rows={"Left to pay": f"{_plain(100 - float(said))}%"}))
        else:
            vol = re.search(r"\b(?:vol|alc)\b", around, re.IGNORECASE)
            yield _Part(70, match.span(), Finding("Strength" if vol else "Share", match.group().strip(), rows={"It is": "how much of it is alcohol"} if vol else {}))
    for match in _TENTHS.finditer(text):
        value = float(match[1])
        if 0 < value < 10:
            yield _Part(76, match.span(), Finding("Discount", match.group(), english=f"{_plain(100 - 10 * value)}% off", rows={"Left to pay": f"{_plain(10 * value)}%"}, line="Chinese shops write how many tenths are left to pay."))


def _measures(text: str, piece: Piece) -> Iterable[_Part]:
    around = " ".join((text, *piece.beside))
    for match in _HEAT.finditer(text):
        value = float(re.sub("[−–]", "-", match[1]).replace(",", "."))
        scale = (match[2] or match[3] or ("F" if match[4] else "")).upper()
        said = "Temperature" if scale or "℃" in match.group() else "Degrees"
        scale = scale or ("F" if piece.country == "US" else "C")
        other = _turn(value, scale, "F" if scale == "C" else "C")
        if -60 <= value <= 250:
            yield _Part(77, match.span(), Finding("Temperature", match.group().strip(), rows={"That is": f"{round(other[0])} {other[2]}"}, sure=said == "Temperature"))
    for match in _MEASURE.finditer(text):
        unit = match[2].lower()
        kind, unit = _UNITS[unit], _PLAIN_UNIT.get(unit, unit)
        if match[2] in ("M", "T", "G", "L") and not _LIMIT.search(around) and unit != "l":
            continue                                    # "20 M" in capitals is as often a line or a size
        value = _number(match[1])
        target = {"km/h": "mph", "kph": "mph", "mph": "km/h", "km": "mi", "m": "ft", "ft": "m", "mi": "km", "mile": "km", "miles": "km", "yd": "m", "cm": "inch", "mm": "inch", "t": "lb", "kg": "lb", "g": "oz", "lb": "kg", "lbs": "kg", "oz": "g", "l": "gal", "ml": "", "cl": "ml"}.get(unit, "")
        other = _turn(value, unit, target) if target else None
        limit, height = bool(_LIMIT.search(around)), bool(_CLEAR.search(around))
        if kind == "speed":
            what = "Speed limit" if limit else "Speed"
        elif kind == "weight":
            what = "Weight limit" if limit and unit in ("t", "kg") else "Weight"
        elif height and unit in ("m", "ft", "cm"):
            what = "Clearance"
        else:
            what = {"length": "Distance" if unit in ("km", "m", "mi", "mile", "miles", "yd", "ft") else "Size", "volume": "Volume"}[kind]
        yield _Part(68, match.span(), Finding(what, match.group().strip(), rows={"That is": f"{_plain(other[0])} {other[2]}"} if other and other[0] >= 0.1 else {}))
    for match in _OTHER_UNIT.finditer(text):
        of = _MEASURES[match[2].lower()]
        yield _Part(64, match.span(), Finding("Measure", match.group().strip(), rows={"It is": of}, sure=match[2] not in ("V", "W", "PS", "CV")))
    for match in re.finditer(r"(?<!\w)(?:P?)(1[3-9]5|[23]\d5)\s?/\s?([2-9][05])\s?Z?R\s?(1\d|2[0-4])(?!\d)", text, re.IGNORECASE):
        yield _Part(84, match.span(), Finding("Tyre size", match.group(), rows={"Wide": f"{match[1]} mm", "High": f"{match[2]}% of that", "Wheel": f"{match[3]} inches"}))


def _counters(text: str, piece: Piece) -> Iterable[_Part]:
    """What stands behind "Gleis", or before "号口"."""
    for what, before, after in _LABELS:
        for pattern in (before, after):
            for match in pattern.finditer(text):
                number = match["n"].upper()
                if number.isalpha() and (match["n"].islower() or what not in ("Exit", "Gate", "Track section", "Carriage", "Platform", "Line")) or what in ("Serial number", "Model") and len(number) < 3:
                    continue                            # "exit a building"
                found = Finding(what, number)
                if script(match.group()) or not match.group().lower().startswith(what.lower()):
                    found.english = f"{what} {number}"
                if what == "Floor":
                    _floor(found, number, match.group(), piece)
                elif what == "House number" and "弄" in match.group():
                    found.what, found.english = "Lane number", f"Lane {number}"
                elif what == "House number":
                    _house(found, piece, text)
                yield _Part(63, match.span(), found)
    for match in re.finditer(r"(?<![\w.,])(?:([1-9]\d?)\s?/?\s?F|(B[1-9]|[1-9]\d?/F)|(?:地下|B)([1-9])[层層階]?)(?![\w.])", text):
        number = match[1] or match[2] or f"B{match[3]}"
        found = Finding("Floor", match.group().strip(), english=f"Basement {number.strip('B')}" if number.startswith("B") else f"Floor {number.removesuffix('/F')}", sure=bool(match[1]) and not piece.on or "地下" in match.group() or bool(re.search(r"楼|层|層|階", text)))
        _floor(found, number, match.group(), piece)
        yield _Part(62, match.span(), found)
    for match in re.finditer(r"(?:\bN[oº°r]\.?|№|#)\s?(\d{1,7}[A-Z]?)(?!\w|[.,]\d)", text, re.IGNORECASE):
        found = Finding("A number", match[1], rows={"It says": "number"}, sure=False)
        if _in_street(piece, text):
            found.what, found.sure = "House number", True
            _house(found, piece, text)
        yield _Part(40, match.span(), found)


def _floor(found: Finding, number: str, said: str, piece: Piece) -> None:
    digits = re.sub(r"\D", "", number)
    below = number.startswith("B") or "地下" in said
    if below:
        found.english = found.english or f"Basement {digits}"
        found.rows["Where"] = "below the street"
    elif digits and piece.country in ("CN", "JP", "KR", "TW", "US", "CA", "RU") and digits != "1":
        found.rows["Counted"] = "the one at the street is floor 1 there"
    elif digits and piece.country in ("GB", "DE", "FR", "ES", "IT", "PT", "CZ", "AT", "CH", "NL", "BE", "BR", "IN", "HK"):
        found.rows["Counted"] = "the one at the street is floor 0 there"


def _in_street(piece: Piece, text: str) -> str:
    """The name of a street that stands on the same thing. On a vehicle there is none."""
    if piece.on:
        return ""
    for one in (*piece.beside, text):
        if (_STREET.fullmatch(one.strip()) or _STREET_HERE.search(one)) and re.search(r"[^\W\d_]{2}|[\u4e00-\u9fff]", one):
            return re.sub(r"\d+\s?[号號]?", "", one).strip(" ,.")
    return ""


def _house(found: Finding, piece: Piece, text: str) -> None:
    street = _in_street(piece, text)
    if street:
        found.rows["Street"] = street[:40]
    if street and piece.town:
        found.links.append(("On the map", "https://www.google.com/maps/search/?api=1&query=" + quote(f"{street} {found.name}, {piece.town}")))


def _codes(text: str, piece: Piece) -> Iterable[_Part]:
    """Long numbers that carry a check of their own, and mixed ones."""
    for match in re.finditer(r"(?<![\d.,+])\d(?:[ -]?\d){11,13}(?![\d.,]*\d)", text):
        found = _bars(re.sub(r"\D", "", match.group()))
        if found is not None:
            yield _Part(91, match.span(), found)
    for match in re.finditer(r"(?<![A-Z0-9])([A-Z]{3}[UJZ])\s?(\d{6})\s?-?(\d)(?!\d)", text):
        if _container(match[1] + match[2]) == int(match[3]):
            yield _Part(91, match.span(), Finding("Shipping container", f"{match[1]} {match[2]} {match[3]}", rows={"Owner's letters": match[1][:3], "Check figure": "right"}, line="The first three letters are the firm's that owns it, and the last figure proves the reading."))


def _bars(digits: str) -> Optional[Finding]:
    """The number under a bar code: the last figure tells whether it is one."""
    if len(digits) not in (12, 13) or len(set(digits)) < 3:
        return None
    full = digits.zfill(13)
    if (10 - sum(int(c) * (3 if n % 2 else 1) for n, c in enumerate(full[:12])) % 10) % 10 != int(full[12]):
        return None
    if full[:3] in ("978", "979"):
        return Finding("Book number", full, rows={"It is": "an ISBN, one for each edition"}, links=[("The book", f"https://openlibrary.org/isbn/{full}")])
    land = _BARS_THREE.get(full[:3]) or next((land for low, high, land in _BARS if low <= int(full[:2]) <= high), "")
    found = Finding("Bar code number", full, links=[("The product", f"https://world.openfoodfacts.org/product/{full}")])
    if full[0] == "2":
        found.rows["It is"], found.links = "given by the shop itself", []
    elif land:
        found.rows["Firm registered in"] = land
        found.line = "It says where the firm is registered, and not where the thing was made."
    return found


def _container(code: str) -> int:
    """ISO 6346: letters count from 10, and no multiple of 11 is used."""
    worth = {c: n + 10 + (n + 9) // 10 for n, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ")}
    return sum((worth[c] if c.isalpha() else int(c)) << n for n, c in enumerate(code)) % 11 % 10


def _helps(text: str, piece: Piece) -> Iterable[_Part]:
    if not _HELP_WORD.search(" ".join((text, *piece.beside))):
        return
    for match in re.finditer(r"(?<![\w.,:+-])\d{2,3}(?![\w.,:%°-])", text):
        who = _HELP_IN.get((piece.country, match.group()), "")
        if who or match.group() in _HELP:
            yield _Part(85, match.span(), Finding("Emergency number", match.group(), rows={"Calls": who} if who else {}, line="" if who else f"It is {_HELP[match.group()]}."))


def _scores(text: str, piece: Piece) -> Iterable[_Part]:
    if re.fullmatch(r"\s*\d{1,3}\s?[:–-]\s?\d{1,3}\s*", text) or _ON_SCREEN.search(text):
        for match in re.finditer(r"(?<![\w.,:/-])(\d{1,3})\s?[:–-]\s?(\d{1,3})(?![\w.,:/-])", text):
            told = bool(_ON_SCREEN.search(" ".join((text, *piece.beside))))
            yield _Part(50, match.span(), Finding("Score" if told else "Two numbers", match.group(), rows={} if told else {"It may be": "a score, or a range"}, sure=told))


_SHAPES: tuple[Callable[[str, Piece], Iterable[_Part]], ...] = (_webs, _codes, _phones, _helps, _prices, _dates, _times, _shares, _measures, _counters, _scores)


def _all(text: str, piece: Piece) -> list[_Part]:
    """What the text says, without one lying over the other: of two the more telling one."""
    out: list[_Part] = []
    for part in sorted((part for shape in _SHAPES for part in shape(text, piece)), key=lambda part: (-part.weight, part.span[0] - part.span[1])):
        if all(part.span[1] <= other.span[0] or part.span[0] >= other.span[1] for other in out):
            out.append(part)
    return out


#: How the name of a firm or a house ends in Chinese. Old signs, and some new ones, are written from the right to the left.
_ENDS_ZH = ("公司", "酒店", "飯店", "饭店", "商店", "大廈", "大厦", "銀行", "银行", "藥房", "药房", "茶樓", "茶楼", "酒樓", "酒楼", "書局", "书局", "書店", "书店", "商場", "商场", "醫院", "医院", "學校", "学校", "會館", "会馆", "戲院", "戏院")


def right_way(text: str) -> str:
    """A Chinese sign that is written from the right to the left, the way it is read: what would be its last word stands first, and backwards."""
    bare = re.sub(r"\s", "", text)
    if re.fullmatch(r"[\u4e00-\u9fff]{3,10}", bare) and bare[:2][::-1] in _ENDS_ZH and bare[-2:] not in _ENDS_ZH:
        return bare[::-1]
    return text


# -- what has no shape
def _bare_number(number: str, piece: Piece, text: str) -> Finding:
    """A number by itself: only what it stands on and beside can tell what it is."""
    for what, pattern in _LABEL_ALONE:
        label = next((one for one in piece.beside if pattern.fullmatch(one.strip())), "")
        if label and re.fullmatch(_ID, number, re.IGNORECASE):
            return Finding(what, number, english=f"{what} {number}", rows={"Beside it": label.strip()})
    if piece.on and "traffic light" in piece.on and re.fullmatch(r"\d{1,3}", number):
        return Finding("Countdown", number, rows={"It is": "seconds until the light changes"})
    if piece.on:
        return Finding("A number", number, rows={"On": f"{'an' if (piece.carrier_is or piece.on)[0] in 'aeiou' else 'a'} {piece.carrier_is or piece.on}" if not (piece.carrier_is or "")[:1].isupper() else piece.carrier_is, "It may be": {"tram": "its line or its own number", "bus": "its line or its own number", "train": "its class, line or own number", "boat": "its registration",
                       "airplane": "part of its registration", "truck": "the firm's number for it"}.get(piece.on, "a start number, or the firm's own")}, sure=False)
    street = _in_street(piece, text)
    if street and re.fullmatch(r"[1-9]\d{0,3}[A-Za-z]?", number):
        found = Finding("House number", number)
        _house(found, piece, text)
        return found
    if re.fullmatch(r"[A-Z]{1,2}[ -]?\d{1,4}", number):
        return Finding("A number", number, rows={"It may be": "a road, a line or a bay"}, sure=False)
    if len(re.sub(r"\D", "", number)) >= 9 and re.match(r"[01+(]|\d{2,4}[\s/-]", number):
        return Finding("A number", number, rows={"It may be": "a telephone number"}, line="It is not looked up.", sure=False, kept=False)
    return Finding("A number", number, sure=False)


#: Alone on a thing the last word in a name is no town: what places are looked for among is only what is large, or in the country of the video.
def _place(word: str, piece: Piece) -> Optional[Finding]:
    if script(word) or len(word) < 4 or plain(word) in ENGLISH or plain(word) in table() or bare(word) in table():
        return None
    name = word.title() if word.isupper() or word.islower() else word
    land = _lands().get(plain(word))
    if land:
        return Finding("Country", country_name(land), line="Named on the sign.")
    known = _towns_known().get(plain(word))
    place = look_up(name) if known else None
    if place is None or plain(place.name) != plain(word) and not known or place.people < LARGE_TOWN and place.country != piece.country:
        return None
    here = place.country == piece.country
    return Finding("Town", place.name, rows={"Country": country_name(place.country), "People": f"{place.people:,}"}, spots=[{"lat": place.lat, "lon": place.lon, "label": place.name}], sure=here)


@lru_cache(maxsize=1)
def _lands() -> dict[str, str]:
    from .places import _countries
    return {plain(name): code for code, name in _countries().items()}


def _meaning(word: str, land: str, tools: Tools) -> tuple[str, str, str]:
    """What a dictionary for all languages says of one word: in short, its language, and its page. Empty when it does not know, or when it is a family's or a person's name."""
    if tools.web is None or not tools.online or not re.fullmatch(r"[^\W\d_]{1,20}", word):
        return "", "", ""
    page = word.lower() if word.isupper() or word.istitle() else word
    spoken = tongue(word, land) or "en"
    try:
        answer = tools.web(WORDS + quote(page), {})
    except (OSError, ValueError):
        return "", "", ""
    if not isinstance(answer, dict):
        return "", "", ""
    for code in dict.fromkeys((spoken, "en")):
        for sense in answer.get(code) or ():
            if not isinstance(sense, dict) or sense.get("partOfSpeech") in ("Proper noun", "Letter", "Symbol"):
                continue
            for one in sense.get("definitions") or ():
                said = " ".join(unescape(re.sub(r"<style.*?</style>|<[^>]+>", "", str(one.get("definition", "")) if isinstance(one, dict) else "", flags=re.DOTALL)).split())
                if said and not re.search(r"\b(?:surname|given name|vulgar|offensive|slur|alternative|misspelling)\b", said, re.IGNORECASE):
                    return (said if len(said) <= 110 else said[:110].rsplit(" ", 1)[0] + " ..."), str(sense.get("language") or NAMES.get(code, "")), f"https://en.wiktionary.org/wiki/{quote(page)}"
    return "", "", ""


def _words(text: str, piece: Piece, tools: Tools) -> Finding:
    """A word, or several: the English for it, where it is known."""
    turned = right_way(text)
    if turned != text:
        found = _words(turned, piece, tools)
        found.rows["Written"] = "from the right to the left"
        return found
    low = text.strip(" .,:;!?").lower()
    if low in _SHORT:
        means, sure = _SHORT[low]
        return Finding("Sign", text, rows={"Means": means}, sure=sure)
    if low in _WEEKDAYS:
        day = _WEEKDAYS[low]
        return Finding("Day of the week", text, english="" if low == day.lower() else day)
    if low in _MONTHS and len(low) > 3:
        return Finding("Month", text, english="" if low == _MONTH_SAID[_MONTHS[low]].lower() else _MONTH_SAID[_MONTHS[low]])
    one = len(text.split()) == 1
    said = tools.translator.english(text, piece.country, read=piece.score or 1.0) if tools.translator is not None else None
    # A translator makes something of half a word too, and of a name: only what was read well is given to it, and it is told for what it is.
    if said is not None and (said.exact or (piece.score or 1.0) >= READ_WELL):
        found = Finding("A word" if one else "Words", text, english=said.english, sure=said.exact, line="" if said.exact else "Translated word for word: it may be a name.")
        if said.language:
            found.rows["Language"] = said.language
        return found
    known = table().get(plain(text)) or table().get(bare(text))
    if known:
        found = Finding("A word" if one else "Words", text, english=known)
        spoken = tongue(text, piece.country)
        language = "" if only_by_place(text, spoken) else NAMES.get(spoken, "")
        if language:
            found.rows["Language"] = language
        return found
    letters = re.sub(r"[\W\d_]", "", text)
    sign = bool(re.search(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]", letters))      # one of these is a word by itself
    if len(letters) == 1 and len(text.strip()) == 1 and not sign:
        return Finding("A letter", text, sure=False)
    if one and (place := _place(text, piece)) is not None:
        return place
    if one and (piece.score or 1.0) >= READ_WELL and (len(letters) >= 3 or sign):
        means, language, page = _meaning(text, piece.country, tools)
        if means:
            return Finding("A word", text, english="" if language == "English" else means, rows={"Language": language} if language else {}, line=means if language == "English" else "", links=[("Dictionary", page)], sources=["Wiktionary"])
    english = all(word in ENGLISH or plain(word) in _meanings() for word in plain(text).split())
    found = Finding("A word" if one else "Words", text, sure=english)
    written = NAMES.get(script(text), "")
    if english:
        found.rows["Language"] = "English"
    elif written:
        found.rows["Language"] = {"Russian": "in Cyrillic letters", "Arabic": "in Arabic letters", "Chinese": "in Chinese characters"}.get(written, written)
    return found


@lru_cache(maxsize=1)
def _meanings() -> frozenset[str]:
    return frozenset(plain(one) for one in table().values())


# -- codes to be read by a machine
def code_in(picture: Any) -> str:
    """What a square code in the picture holds. "" when there is none, or it is too small."""
    if picture is None or getattr(picture, "ndim", 0) != 3 or min(picture.shape[:2]) < 40 or max(picture.shape[:2]) > 2000:
        return ""
    import cv2
    try:
        return cv2.QRCodeDetector().detectAndDecode(picture[..., :3])[0]
    except cv2.error:
        return ""


def square(held: str) -> Finding:
    """What a square code is for. It is never opened, and what may be somebody's is not shown."""
    web = re.match(r"https?://([^/\s?#:@]+)(?=[/?#:\s]|$)", held, re.IGNORECASE)
    if web and "." in web[1]:
        host = web[1].lower()
        pays = re.search(r"(?:^|\.)(?:qr\.alipay\.com|wxp|u\.wechat\.com|weixin\.qq\.com|wa\.me|line\.me|t\.me|paypal\.(?:me|com)|venmo\.com)$", host)
        if pays:
            return Finding("Square code", "To pay or to write to somebody", rows={"Leads to": host}, line="Whose it is, is not looked up.", kept=False)
        return Finding("Square code", host.removeprefix("www."), rows={"Leads to": host}, line="Nothing was opened.", site=f"https://{host}", links=[(host, f"https://{host}")])
    kind = next((kind for start, kind in (("wifi:", "the way into a wireless network"), ("begin:vcard", "somebody's visiting card"), ("mecard", "somebody's visiting card"), ("tel:", "a telephone number"), ("mailto:", "a mail address"), ("geo:", "a place on the map"), ("wxp:", "a payment"), ("bitcoin:", "a payment"), ("smsto:", "a message to send"))
                 if held.lower().startswith(start)), "")
    return Finding("Square code", "Holds " + (kind or "some text"), line="What it holds is not shown: it may be somebody's." if kind else "", kept=False)


# -- the reader
def look(piece: Piece, tools: Tools) -> Optional[Finding]:
    """Always an answer, except for a number plate and for what has neither a letter nor a figure."""
    if piece.plate:
        return None
    # "限速60": without the gap a figure behind a Chinese letter would be taken for the end of a word.
    text = re.sub(r"(?<=[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af])(?<![年月下第])(?=\d)", " ", " ".join(figures(" ".join(piece.lines) or piece.text).split()))
    shown = " ".join((piece.text or text).split())
    held = code_in(piece.picture) if piece.picture is not None and len(re.findall(r"\w", text)) < 24 else ""
    if held:
        return square(held)
    if not re.search(r"\w", text):
        return None
    if piece.on in PLATED and is_plate(text) and not re.search(r"\s\w+\s\w+\s\w+", text) and not _MEASURE.fullmatch(text):
        return Finding("Letters and figures", shown, rows={"On": f"{'an' if piece.on[0] in 'aeiou' else 'a'} {piece.on}"}, line="It may be a number plate, so it is not looked up.", sure=False, kept=False)
    parts = _all(text, piece) if re.search(r"\d|@|\.\w|[MDCLXVI]{4}|(?i:exit|gate|line|ausgang|出口|号|號)", text) else []
    if parts:
        found = parts[0].finding
        rest = " ".join(_left(text, parts).split())
        for part in parts[1:]:
            if part.finding.what not in found.rows and len(found.rows) < 4:
                found.rows[part.finding.what] = part.finding.name
            found.kept = found.kept and part.finding.kept       # a card with a mobile number in one of its rows goes into no file either
        if len(re.sub(r"[\W\d_]", "", rest)) >= 2 and len(found.rows) < 4 and not any(one.fullmatch(rest) for one in (_CALLED, _SINCE, _LIMIT, _SALE)):
            means = _words(rest, piece, Tools(translator=tools.translator, online=False))
            found.rows.setdefault("With it", (f"{rest} ({means.english})" if means.english else rest)[:LONGEST])
    elif text.lower() in _SHORT:
        found = _words(shown, piece, tools)
    elif number := re.fullmatch(r"\W*(\d[\d\s.,'’/-]*[A-Za-z]?|[A-Z]{1,2}[ -]?\d{1,4}|\d{1,4}[A-Z]{1,3})\W*", text):
        found = _bare_number(number[1].strip(" .,-/"), piece, text)
    elif re.search(r"\d", text) and re.search(r"[^\W\d_]", text) and " " not in text and not script(text):
        like_plate = is_plate(text)                     # on a sign by itself too: a plate whose car was not seen
        found = Finding("Letters and figures", shown[:LONGEST], rows={"It may be": "a serial number, or a model"}, sure=False, kept=not like_plate)
    elif (address := re.sub(r"[\s,]*\b\d{1,4}[a-zA-Z]?\b[\s,]*", " ", text, count=1).strip()) != text and _STREET.fullmatch(address) and len(address) > 6 and not piece.on:
        found = Finding("Address", shown, rows={"Street": address[:40], "House number": re.search(r"\d{1,4}[a-zA-Z]?\b", text).group()})
        if piece.town:
            found.links.append(("On the map", "https://www.google.com/maps/search/?api=1&query=" + quote(f"{shown}, {piece.town}")))
    elif re.search(r"\d", text):
        found = _words(re.sub(r"\d+", " ", text).strip() or text, piece, tools)
        found.name = shown[:LONGEST]
        if found.what == "A letter":
            found.what, found.rows = "Letters and figures", {}
        found.rows.setdefault("Number", " ".join(re.findall(r"\d[\d.,]*", text)[:3]))
    else:
        found = _words(shown, piece, tools)
    found.name = found.name[:LONGEST]
    if text.replace(" ", "") != "".join(unicodedata.normalize("NFKC", shown).split()) and re.search(r"\d", text) and not piece.lines and len(found.rows) < 4:
        found.rows["As it stands"] = shown[:LONGEST]
    if piece.score and piece.score < READ_FAIR:
        found.sure = False
    return found


def _left(text: str, parts: Iterable[_Part]) -> str:
    kept = list(text)
    for part in parts:
        for n in range(*part.span):
            kept[n] = " "
    return "".join(kept)


__all__ = ["look", "figures", "right_way", "code_in", "square"]
