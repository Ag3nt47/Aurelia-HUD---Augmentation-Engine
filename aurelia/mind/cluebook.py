"""What gives a place away, and where in the world it is found: trees, soil, houses, roads and what stands beside them.

Each clue has the words the recogniser looks for and the lands it is found in, by their two letters. A clue says
where a picture may be from, and never where it must be: palms are planted far from home, and a red telephone box
stands in many a foreign garden. How much each one is worth was measured, see ``tools/build_clues.py``.
"""

from __future__ import annotations

from dataclasses import dataclass

_GROUPS = {
    "NORDIC": "NO SE FI DK IS", "BALTIC": "EE LV LT", "BRITISH": "GB IE", "BENELUX": "NL BE LU", "GERMANIC": "DE AT CH", "ALPS": "AT CH DE IT FR SI LI",
    "IBERIA": "ES PT", "BALKANS": "HR BA RS ME MK AL BG GR SI XK RO", "EAST": "PL CZ SK HU RO UA BY MD BG", "MED": "ES PT IT GR HR TR CY MT FR IL LB TN MA DZ AL ME",
    "GULF": "AE SA QA KW OM BH YE", "LEVANT": "IL PS JO LB SY", "MAGHREB": "MA DZ TN LY EG", "STANS": "KZ KG UZ TM TJ", "SEASIA": "TH VN KH LA MY SG ID PH MM BN TL",
    "INDIAN": "IN PK BD LK NP", "CARIB": "CU DO JM HT PR BS BB TT AW CW LC GD AG DM VC KN GP MQ VI KY TC", "CENTAM": "MX GT BZ SV HN NI CR PA",
    "ANDES": "PE BO EC CO CL AR", "CONE": "AR CL UY PY", "SOUTHAM": "BR AR CL UY PY PE BO EC CO VE GY SR GF", "EASTAF": "KE TZ UG RW BI ET SO", "SOUTHAF": "ZA NA BW ZW ZM MZ SZ LS MW AO MG",
    "WESTAF": "NG GH SN ML CI BF BJ TG GN SL LR GM NE MR CM GA CG CD", "PACIFIC": "FJ PG SB VU WS TO NC PF GU", "ANGLO": "US CA", "OZ": "AU NZ",
}
_GROUPS["EUROPE"] = " ".join(_GROUPS[g] for g in ("NORDIC", "BALTIC", "BRITISH", "BENELUX", "GERMANIC", "IBERIA", "BALKANS", "EAST")) + " FR IT MT CY RU AD MC SM"
_GROUPS["AFRICA"] = " ".join(_GROUPS[g] for g in ("EASTAF", "SOUTHAF", "WESTAF")) + " SD SS TD CF ER DJ MU RE SC"
_GROUPS["TROPICS"] = " ".join(_GROUPS[g] for g in ("SEASIA", "CARIB", "CENTAM", "WESTAF", "EASTAF", "PACIFIC", "INDIAN")) + " BR CO VE EC PE GY SR GF MG MZ"

#: Where one drives on the left.
LEFT = frozenset("""GB IE MT CY AU NZ JP IN PK BD LK NP BT TH MY SG ID BN HK MO TL ZA NA BW ZW ZM MZ SZ LS MW KE TZ UG MU SC JM BS BB TT LC GD AG DM VC KN VI KY TC GY SR
    FJ PG SB WS TO MV BM FK""".split())


@dataclass(frozen=True)
class Clue:
    key: str
    kind: str                       # tree, plant, land, house, road, thing
    said: str                       # "saguaro cacti", as she says it
    looks: tuple[str, ...]          # how it is described to the recogniser
    lands: frozenset[str]
    box: tuple[float, float, float, float] | None = None       # south, west, north, east: narrower than the lands
    note: str = ""                  # what it says, in a few words


def _lands(text: str) -> frozenset[str]:
    return frozenset(code for word in text.split() for code in _GROUPS.get(word, word).split())


def _c(key: str, kind: str, said: str, looks: str, lands: str, box=None, note: str = "") -> Clue:
    return Clue(key, kind, said, tuple(part.strip() for part in looks.split("|")), _lands(lands), box, note)


CLUES: tuple[Clue, ...] = (
    # -- trees
    _c("saguaro", "tree", "saguaro cacti", "a saguaro cactus in the desert | saguaro cacti beside a road", "US MX", (26, -116, 36, -108), "they grow wild only in the Sonoran Desert"),
    _c("joshua", "tree", "Joshua trees", "a Joshua tree | a desert with Joshua trees", "US", (33.5, -119, 38, -112.5), "they grow only around the Mojave Desert"),
    _c("redwood", "tree", "giant redwoods", "giant redwood trees | a road between giant sequoia trees", "US", (35.5, -124.6, 42.5, -118), "they grow wild only in California and just north of it"),
    _c("baobab", "tree", "baobabs", "a baobab tree | baobab trees beside a road", "AFRICA AU", None, "a tree of Africa, Madagascar and north-western Australia"),
    _c("acacia", "tree", "flat-topped acacias", "an umbrella acacia tree on the savanna | flat topped acacia trees on dry grassland", "EASTAF SOUTHAF", None, "the tree of the African savanna"),
    _c("eucalyptus", "tree", "eucalyptus trees", "eucalyptus trees along a road | a gum tree with peeling bark", "AU PT ES UY BR ZA CL ET MG US", None, "at home in Australia, and planted in Portugal, Uruguay and South Africa"),
    _c("bush", "tree", "Australian bush", "the australian bush with gum trees and dry grass", "AU"),
    _c("ponga", "tree", "tree ferns", "tree ferns in a damp forest | a silver fern tree", "NZ AU", None, "a mark of New Zealand's forests"),
    _c("monkeypuzzle", "tree", "monkey puzzle trees", "a monkey puzzle tree | araucaria trees in the mountains", "CL AR BR", None, "araucarias grow wild in Chile, Argentina and the south of Brazil"),
    _c("umbrellapine", "tree", "umbrella pines", "umbrella pine trees along a road | stone pines with a flat round crown", "IT ES PT GR TR FR", None, "a tree of the Mediterranean"),
    _c("cypress", "tree", "slender cypresses", "a row of tall slender cypress trees | cypress trees on a hill", "MED", None, "typical of Tuscany and the Mediterranean"),
    _c("olive", "tree", "olive groves", "an olive grove on dry soil | rows of olive trees", "MED", None, "olives are grown around the Mediterranean"),
    _c("corkoak", "tree", "cork oaks", "cork oak trees with stripped trunks", "PT ES MA", None, "cork is stripped mostly in Portugal and Spain"),
    _c("birch", "tree", "birches", "a birch forest with white trunks | birch trees along a road", "NORDIC BALTIC RU BY UA PL CA KZ", None, "a tree of the cold north"),
    _c("taiga", "tree", "spruce forest", "a dense spruce forest along a road | endless conifer forest", "NORDIC BALTIC RU CA ALPS CZ SK PL US", None, "northern forest, or high mountains"),
    _c("poplars", "tree", "rows of poplars", "a row of tall lombardy poplars along a road", "FR IT ES TR KG KZ TJ UZ AR CL HU", None, ""),
    _c("coconut", "tree", "coconut palms", "coconut palm trees by the sea | coconut palms beside a village road", "TROPICS", None, "they need the tropics"),
    _c("oilpalm", "tree", "an oil palm plantation", "an oil palm plantation", "MY ID TH CO EC HN GT NG GH CI CM PG", None, "mostly Malaysia and Indonesia"),
    _c("fanpalm", "tree", "tall fan palms", "very tall thin fan palms along a street | mexican fan palms in a city street", "US MX ES MA", None, "street trees of southern California"),
    _c("datepalm", "tree", "date palms", "date palms in the desert | an oasis with date palms", "GULF MAGHREB LEVANT IR IQ PK", None, "date country: North Africa and the Middle East"),
    _c("banana", "plant", "banana plants", "banana plants beside a house | a banana plantation", "TROPICS", None, "a warm and wet climate"),
    _c("cherry", "tree", "cherry blossom", "cherry blossom trees in a japanese street", "JP KR", None, ""),
    _c("bamboo", "plant", "bamboo", "a bamboo forest | tall bamboo beside a road", "CN JP TW KR SEASIA IN BT NP", None, "at home in East and South-East Asia"),
    _c("jacaranda", "tree", "jacarandas", "jacaranda trees with purple flowers along a street", "ZA AR AU PT MX ZW", None, ""),
    _c("rubber", "tree", "a rubber plantation", "a rubber tree plantation with cups on the trunks", "TH MY ID VN KH LK IN", None, "South-East Asia grows most of the world's rubber"),
    # -- other plants and fields
    _c("tea", "plant", "tea fields", "tea plantation on hills", "LK IN CN JP KE ID VN TW BD MY RW", None, ""),
    _c("rice", "plant", "rice paddies", "flooded rice paddies | green rice fields", "SEASIA INDIAN CN JP KR TW MG", None, "Asia, most likely"),
    _c("terraces", "land", "rice terraces", "rice terraces on a mountainside", "PH ID VN CN NP", None, ""),
    _c("agave", "plant", "agaves", "agave plants in a field | prickly pear and agave beside a road", "MX US ES ZA IT", None, "a plant of Mexico"),
    _c("vineyard", "plant", "vineyards", "vineyards on rolling hills", "FR IT ES PT DE AT CH HU US AU NZ CL AR ZA MD GE", None, "between 30 and 50 degrees north, or its mirror in the south"),
    _c("sunflowers", "plant", "sunflower fields", "a field of sunflowers", "UA RU RO BG HU FR ES AR US MD TR RS", None, ""),
    _c("heather", "plant", "heather moor", "a moor with purple heather | peat moorland with a narrow road", "GB IE", None, "a mark of Scotland and Ireland"),
    _c("tussock", "plant", "tussock grass", "tussock grassland on hills", "NZ AR CL FK", None, ""),
    # -- the land
    _c("laterite", "land", "red earth", "a red dirt road in the tropics | bright red laterite soil beside a road", "AFRICA BR PY KH LA VN MG IN", None, "iron-rich soil of the tropics"),
    _c("outback", "land", "outback desert", "the red desert of the australian outback with a straight road", "AU", None, ""),
    _c("sahara", "land", "sand desert", "large sand dunes beside a road | the sahara desert", "GULF MAGHREB NA TD NE ML MR IR CN", None, ""),
    _c("steppe", "land", "open steppe", "an endless grass steppe without trees | mongolian steppe with yurts", "MN KZ KG RU CN", None, "Central Asia"),
    _c("altiplano", "land", "high Andean plain", "the altiplano high plateau with sparse yellow grass and volcanoes | llamas on a high plateau", "BO PE CL AR EC", None, "the high Andes"),
    _c("fjord", "land", "a fjord", "a fjord with steep mountains and a small village", "NO IS CL NZ GL FO", None, ""),
    _c("lava", "land", "mossy lava fields", "a moss covered lava field | black volcanic desert with moss", "IS", None, "found like this in Iceland"),
    _c("alps", "land", "alpine meadows", "green alpine meadows with wooden chalets and peaks", "ALPS", None, "the Alps"),
    _c("karst", "land", "limestone towers", "limestone karst towers rising from flat land", "CN VN TH LA PH MY", None, "South China and South-East Asia"),
    _c("redrock", "land", "red rock mesas", "red sandstone mesas and buttes beside a highway", "US", (31, -115, 41, -104), "the Colorado Plateau"),
    _c("prairie", "land", "flat prairie", "flat prairie farmland with a grid of straight roads and grain elevators", "US CA", None, "the plains of North America"),
    _c("polder", "land", "polders", "flat green polder with ditches and cows", "NL BE DE", None, "land won from the sea"),
    _c("hedgerows", "land", "hedgerows", "a narrow country lane between tall hedgerows | green fields divided by hedges", "GB IE FR", None, "typical of England, Wales and Ireland"),
    _c("drystone", "land", "dry-stone walls", "green hills divided by dry stone walls", "GB IE", None, "northern England, Scotland and Ireland"),
    # -- houses
    _c("chalet", "house", "chalets", "a wooden alpine chalet with flower boxes", "ALPS", None, ""),
    _c("falured", "house", "falu-red wooden houses", "a red wooden house with white corners | red wooden cottages", "SE NO FI", None, "the paint comes from the copper mine at Falun"),
    _c("halftimber", "house", "half-timbered houses", "half timbered houses in an old town", "DE FR CH AT GB DK", None, "Germany and Alsace above all"),
    _c("canalhouse", "house", "Dutch brick houses", "dutch brick houses with stepped gables | brick row houses with large windows and bicycles", "NL BE", None, ""),
    _c("terraced", "house", "brick terraced houses", "a street of british brick terraced houses with chimneys", "GB IE", None, "typical of Britain and Ireland"),
    _c("haussmann", "house", "Haussmann buildings", "haussmann buildings with grey zinc roofs and iron balconies", "FR", None, "Paris and French cities"),
    _c("azulejo", "house", "tiled fronts", "a house front covered with blue azulejo tiles", "PT", None, "azulejos: Portugal"),
    _c("whitecubes", "house", "white cube houses", "whitewashed cube houses with blue doors", "GR ES TN MA PT", None, "the Cyclades, Andalusia or Tunisia"),
    _c("terracotta", "house", "terracotta roofs", "old houses with orange terracotta roof tiles on a hill", "MED BALKANS", None, "southern Europe"),
    _c("panel", "house", "panel blocks", "soviet concrete panel apartment blocks | grey prefabricated apartment buildings", "RU UA BY BALTIC EAST STANS MD GE AM MN RS", None, "built across the former Eastern Bloc"),
    _c("onion", "house", "onion domes", "an orthodox church with golden onion domes", "RU UA BY KZ EE LV", None, ""),
    _c("orthodox", "house", "a Byzantine church", "a small orthodox church with a red tiled dome", "GR CY BG RS MK RO AL", None, ""),
    _c("minaret", "house", "minarets", "a mosque with thin pointed minarets", "TR BA AL MK CY EG SY XK GULF MAGHREB PK MY ID", None, ""),
    _c("pagodatemple", "house", "a Thai temple", "a thai buddhist temple with a golden pointed roof", "TH LA KH MM", None, ""),
    _c("torii", "house", "Japanese houses", "japanese suburban houses with grey tiled roofs and narrow street | a torii gate", "JP", None, ""),
    _c("hanok", "house", "Korean houses", "a traditional korean hanok house | korean apartment towers with numbers on the wall", "KR", None, ""),
    _c("ranch", "house", "American suburbs", "an american suburban house with a driveway and a wide lawn | american suburban street", "US CA", None, "North America"),
    _c("clapboard", "house", "clapboard houses", "a white clapboard house with a porch | new england wooden houses", "US CA", None, ""),
    _c("queenslander", "house", "Queenslander houses", "a wooden queenslander house on stilts with a veranda", "AU", None, ""),
    _c("corrugated", "house", "tin roofs", "small houses with corrugated iron roofs beside a dirt road", "AFRICA INDIAN SEASIA CARIB PACIFIC CENTAM", None, ""),
    _c("adobe", "house", "adobe houses", "adobe mud brick houses", "PE BO MX MA YE IR AF", None, ""),
    _c("rebar", "house", "unfinished brick upper floors", "unfinished red brick houses with rebar sticking out of the roof", "PE BO CO EG BR EC MX", None, ""),
    _c("riad", "house", "ochre walls", "an old medina with ochre mud walls | a moroccan street with ochre buildings", "MA DZ TN", None, ""),
    _c("stilt", "house", "houses on stilts", "wooden houses on stilts beside water", "SEASIA BN PG", None, ""),
    _c("yurt", "house", "yurts", "a white yurt on grassland", "MN KG KZ CN", None, ""),
    # -- on the road
    _c("yellowbus", "road", "a yellow school bus", "a yellow american school bus", "US CA", None, "North America"),
    _c("diamond", "road", "yellow diamond signs", "a yellow diamond shaped road warning sign", "US CA MX AU NZ JP TH MY ID CENTAM ANDES BR IE", None, "warning signs are yellow diamonds in the Americas, Australia and Ireland, and red triangles elsewhere"),
    _c("redtriangle", "road", "red triangle signs", "a triangular road warning sign with a red border", "EUROPE TR IN ZA CN EG LEVANT GULF AFRICA", None, ""),
    _c("greenhighway", "road", "green overhead signs", "a green highway sign over a wide american freeway", "US CA MX", None, ""),
    _c("woodpoles", "road", "wooden utility poles", "wooden utility poles with transformers and many wires along a street", "US CA JP KR TH PH AU BR", None, ""),
    _c("tangled", "road", "tangled cables", "a huge tangle of black electric cables above a street", "TH VN IN PH NP BD ID", None, ""),
    _c("tuktuk", "road", "tuk-tuks", "an auto rickshaw in the street | tuk tuks", "INDIAN TH KH LA EG ET KE TZ PE GT MG", None, "above all India and its neighbours"),
    _c("mopeds", "road", "streets full of mopeds", "a street crowded with motor scooters", "VN TH ID TW KH LA PH IN", None, ""),
    _c("kei", "road", "kei cars", "a small boxy japanese kei car | a japanese kei truck", "JP", None, ""),
    _c("londonbus", "road", "a red double-decker", "a red double decker bus | a black london taxi", "GB HK", None, ""),
    _c("trams", "road", "old yellow trams", "an old yellow tram on a steep cobbled street", "PT", None, ""),
    _c("jeepney", "road", "jeepneys", "a colourful jeepney", "PH", None, "the Philippines"),
    _c("matatu", "road", "minibus taxis", "white minibus taxis on a dusty african road", "AFRICA", None, ""),
    _c("cubacars", "road", "American cars of the fifties", "classic 1950s american cars in a street with crumbling colonial buildings", "CU", None, "Cuba"),
    _c("pickups", "road", "big pickup trucks", "large pickup trucks on a wide road", "US CA MX AU", None, ""),
    _c("roadtrain", "road", "a road train", "a road train truck with several trailers", "AU", None, "the outback"),
    _c("ladas", "road", "old Ladas", "old lada cars in a street", "RU UA AM GE KZ BY AZ CU UZ", None, ""),
    _c("bikes", "road", "bicycles everywhere", "a red bicycle path beside a road | many parked bicycles at a brick street", "NL BE DK DE", None, ""),
    # -- other things
    _c("postred", "thing", "a red pillar box", "a red british pillar post box | a red telephone box", "GB IE MT CY", None, ""),
    _c("kangaroo", "thing", "a kangaroo sign", "a kangaroo road sign | a kangaroo", "AU", None, "Australia"),
    _c("moose", "thing", "a moose sign", "a moose warning road sign", "SE NO FI CA US BALTIC RU", None, ""),
    _c("llama", "thing", "llamas", "llamas or alpacas", "PE BO CL AR EC", None, "the Andes"),
    _c("sheep", "thing", "sheep on the road", "sheep on green hills beside a single track road", "GB IE NZ IS FO NO", None, ""),
    _c("camels", "thing", "camels", "camels beside a desert road", "GULF MAGHREB LEVANT EASTAF IN MN KZ PK AU", None, ""),
    _c("zebu", "thing", "humped cattle", "zebu cattle on a road", "IN BR MG AFRICA NP PK BD", None, ""),
    _c("lanterns", "thing", "red lanterns", "red chinese lanterns above a street", "CN TW MY SG VN HK", None, ""),
    _c("prayerflags", "thing", "prayer flags", "colourful tibetan prayer flags in the mountains", "NP BT CN IN", None, "the Himalaya"),
    _c("watertanks", "thing", "water tanks on the roofs", "flat roofs with black water tanks and solar water heaters", "IL PS JO CY GR TR MX PE EG IN LB", None, ""),
    _c("vending", "thing", "vending machines in the street", "a row of vending machines in a japanese street", "JP", None, ""),
    _c("windpump", "thing", "a wind pump", "an old metal wind pump on a farm", "US AU ZA AR NA", None, ""),
)
BY_KEY = {clue.key: clue for clue in CLUES}
