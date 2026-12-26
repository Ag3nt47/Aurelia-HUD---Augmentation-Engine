"""Builds ``aurelia/data/things.npz``: the things Aurelia can recognise in a picture, by name.

    python tools/build_things.py FOLDER

FOLDER holds the word side of SigLIP 2 (``text_model_fp16.onnx`` and ``tokenizer.json`` of
onnx-community/siglip2-base-patch16-224-ONNX) and the lists named in ``aurelia/data/README.md``. Needs
``onnxruntime`` and ``tokenizers``. Only the finished table is shipped: 768 small numbers for each name.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np

CARS = """Audi A4|Audi R8|Audi TT|Audi Q7|Audi e-tron|BMW 3 Series|BMW M3|BMW M5|BMW X5|BMW i8|BMW Z4|BMW Isetta|Mercedes-Benz C-Class|Mercedes-Benz S-Class|Mercedes-Benz G-Class|Mercedes-Benz SLS AMG|Mercedes-Benz 300 SL|Porsche 911|Porsche 918 Spyder|Porsche Cayenne|Porsche Taycan|Porsche Boxster|Porsche Panamera|Porsche 356|Volkswagen Golf|Volkswagen Beetle|Volkswagen Type 2|Ferrari F40|Ferrari Enzo|Ferrari LaFerrari|Ferrari 458|Ferrari 488|Ferrari Testarossa|Ferrari 250 GTO|Lamborghini Aventador|Lamborghini Huracán|Lamborghini Countach|Lamborghini Urus|Lamborghini Diablo|Lamborghini Miura|Bugatti Veyron|Bugatti Chiron|McLaren F1|McLaren P1|McLaren 720S|Aston Martin DB5|Aston Martin DB11|Aston Martin Vantage|Jaguar E-Type|Jaguar F-Type|Bentley Continental GT|Rolls-Royce Phantom|Rolls-Royce Ghost|Mini Cooper|Lotus Elise|Land Rover Defender|Range Rover|Ford Mustang|Ford Model T|Ford GT|Ford F-150|Ford Focus|Ford Bronco|Ford Explorer|Chevrolet Corvette|Chevrolet Camaro|Chevrolet Impala|Chevrolet Silverado|Chevrolet Bel Air|Dodge Challenger|Dodge Charger|Dodge Viper|Ram pickup|Jeep Wrangler|Jeep Grand Cherokee|Cadillac Escalade|Cadillac Eldorado|Hummer H2|GMC Hummer EV|Lincoln Continental|Pontiac Firebird|Tesla Model S|Tesla Model 3|Tesla Model X|Tesla Model Y|Tesla Cybertruck|Tesla Roadster|Rivian R1T|Lucid Air|Toyota Corolla|Toyota Camry|Toyota Prius|Toyota Supra|Toyota Land Cruiser|Toyota RAV4|Toyota GR86|Toyota Hilux|Honda Civic|Honda Accord|Honda CR-V|Honda NSX|Honda S2000|Nissan GT-R|Nissan 370Z|Nissan Leaf|Nissan Skyline|Mazda MX-5|Mazda RX-7|Subaru Impreza WRX|Subaru Outback|Mitsubishi Lancer Evolution|Lexus LFA|Lexus RX|Hyundai Ioniq 5|Kia EV6|Kia Stinger|Volvo XC90|Fiat 500|Alfa Romeo Giulia|Alfa Romeo 4C|Maserati GranTurismo|Pagani Huayra|Koenigsegg Agera|Koenigsegg Jesko|Citroën 2CV|Citroën DS|Renault 5|Peugeot 205|DeLorean|Smart Fortwo|Formula One car|NASCAR race car|rally car|hot rod|muscle car|vintage car|electric car|sedan|hatchback|station wagon|coupe"""
DOGS = """German Shepherd|Golden Retriever|Labrador Retriever|French Bulldog|Bulldog|Poodle|Beagle|Rottweiler|Dachshund|Pembroke Welsh Corgi|Cardigan Welsh Corgi|Australian Shepherd|Yorkshire Terrier|Boxer dog|Cavalier King Charles Spaniel|Dobermann|Great Dane|Miniature Schnauzer|Siberian Husky|Bernese Mountain Dog|Shih Tzu|Boston Terrier|Pomeranian dog|Havanese dog|English Springer Spaniel|Shetland Sheepdog|Brittany dog|Pug|Border Collie|Rough Collie|Chihuahua dog|Maltese dog|Weimaraner|Vizsla|Akita dog|Shiba Inu|Samoyed|Dalmatian dog|Greyhound|Whippet|Basset Hound|Bloodhound|Bull Terrier|Staffordshire Bull Terrier|American Pit Bull Terrier|Saint Bernard dog|Newfoundland dog|Alaskan Malamute|Chow Chow|Shar Pei|Rhodesian Ridgeback|Papillon dog|Bichon Frise|West Highland White Terrier|Scottish Terrier|Jack Russell Terrier|Airedale Terrier|Irish Setter|Afghan Hound|Borzoi|Cane Corso|Goldendoodle|Labradoodle|Cockapoo|Belgian Malinois|Old English Sheepdog|Great Pyrenees|Irish Wolfhound|Xoloitzcuintle|puppy"""
CATS = """Persian cat|Siamese cat|Maine Coon|Ragdoll cat|Bengal cat|Sphynx cat|British Shorthair|Scottish Fold|Abyssinian cat|Russian Blue|Birman|Norwegian Forest cat|Turkish Angora|Munchkin cat|tabby cat|tuxedo cat|calico cat|black cat|orange cat|kitten"""
BUGS = """monarch butterfly|swallowtail butterfly|blue morpho butterfly|painted lady butterfly|peacock butterfly|red admiral butterfly|cabbage white butterfly|luna moth|atlas moth|hawk moth|death's-head hawkmoth|caterpillar|chrysalis|honey bee|bumblebee|carpenter bee|wasp|hornet|Asian giant hornet|bee hive|ant|fire ant|leafcutter ant|termite|ladybird|ladybug|stag beetle|rhinoceros beetle|Hercules beetle|dung beetle|scarab beetle|jewel beetle|Colorado potato beetle|Japanese beetle|ground beetle|longhorn beetle|firefly|weevil|cockroach|praying mantis|orchid mantis|stick insect|leaf insect|grasshopper|locust|cricket insect|katydid|cicada|aphid|shield bug|stink bug|assassin bug|bed bug|water strider|leafhopper|spotted lanternfly|dragonfly|damselfly|mayfly|lacewing|antlion|housefly|fruit fly|hoverfly|mosquito|crane fly|horsefly|flea|louse|silverfish|earwig|centipede|millipede|woodlouse|scorpion|tarantula|jumping spider|black widow spider|garden spider|orb-weaver spider|wolf spider|huntsman spider|crab spider|spider web|tick|mite|snail|slug|earthworm|leech"""
ANIMALS = """African elephant|Asian elephant|giraffe|white rhinoceros|hippopotamus|lion|tiger|white tiger|leopard|snow leopard|jaguar animal|cheetah|cougar|lynx|bobcat|serval|gray wolf|red fox|arctic fox|fennec fox|coyote|African wild dog|hyena|brown bear|grizzly bear|polar bear|American black bear|giant panda|red panda|raccoon|skunk|badger|honey badger|otter|sea otter|beaver|capybara|guinea pig|hamster|gerbil|chinchilla|rat|mouse animal|squirrel|chipmunk|marmot|porcupine|hedgehog|rabbit|hare|bat animal|sloth|armadillo|anteater|koala|kangaroo|wallaby|wombat|Tasmanian devil|platypus|echidna|chimpanzee|gorilla|orangutan|bonobo|baboon|mandrill|macaque|lemur|horse|donkey|zebra|cow|highland cattle|bison|water buffalo|yak|sheep|lamb|goat|mountain goat|ibex|pig|wild boar|deer|elk|moose|reindeer|antelope|gazelle|camel|llama|alpaca|blue whale|humpback whale|orca|beluga whale|narwhal|bottlenose dolphin|manatee|seal animal|sea lion|walrus|great white shark|hammerhead shark|whale shark|manta ray|stingray|clownfish|goldfish|koi|betta fish|pufferfish|lionfish|seahorse|tuna|salmon|swordfish|eel|octopus|squid|cuttlefish|jellyfish|starfish|sea urchin|crab|hermit crab|lobster|shrimp|coral reef|sea turtle|tortoise|crocodile|alligator|iguana|chameleon|gecko|bearded dragon|Komodo dragon|king cobra|rattlesnake|python snake|frog|tree frog|poison dart frog|toad|salamander|axolotl|bald eagle|golden eagle|peregrine falcon|hawk|osprey|vulture|barn owl|snowy owl|great horned owl|raven|crow|magpie|blue jay|northern cardinal|American robin|European robin|sparrow|swallow|finch|hummingbird|kingfisher|woodpecker|toucan|macaw|cockatoo|budgerigar|parrot|pigeon|dove|seagull|albatross|pelican|puffin|emperor penguin|penguin|swan|goose|mallard|duck|flamingo|heron|stork|crane bird|ibis|peacock|turkey bird|chicken|rooster|chick|ostrich|emu|cassowary|kiwi bird|Tyrannosaurus|Triceratops|Stegosaurus|Velociraptor|dinosaur skeleton|trilobite|mammoth"""
SKY = """Moon|full moon|crescent moon|Sun|Earth|Mercury planet|Venus|Mars|Jupiter|Saturn|Uranus|Neptune|Pluto|solar eclipse|lunar eclipse|comet|asteroid|meteor shower|Milky Way|spiral galaxy|nebula|black hole|star field|constellation|supernova|aurora borealis|International Space Station|Hubble Space Telescope|James Webb Space Telescope|Space Shuttle|SpaceX Falcon 9|SpaceX Starship|Saturn V rocket|satellite|astronaut|space suit|Mars rover|lunar module|rocket launch|space capsule|observatory|telescope|cloud|thunderstorm|lightning|tornado|hurricane|rainbow|sunset|sunrise|fog|snow|night sky"""
PLACES = """torii gate|Itsukushima Shrine|Fushimi Inari-taisha|Kinkaku-ji|Himeji Castle|Tokyo Tower|Tokyo Skytree|Shibuya Crossing|Mount Fuji|pagoda|Great Wall of China|Forbidden City|Terracotta Army|Oriental Pearl Tower|Petronas Towers|Marina Bay Sands|Merlion|Angkor Wat|Taj Mahal|Golden Temple|Burj Khalifa|Burj Al Arab|Petra|Great Pyramid of Giza|Great Sphinx of Giza|Hagia Sophia|Blue Mosque|Parthenon|Santorini|Colosseum|Leaning Tower of Pisa|Trevi Fountain|St. Peter's Basilica|Venice canal|Florence Cathedral|Eiffel Tower|Arc de Triomphe|Louvre Pyramid|Notre-Dame de Paris|Palace of Versailles|Mont-Saint-Michel|Sagrada Família|Alhambra|Neuschwanstein Castle|Brandenburg Gate|Cologne Cathedral|Big Ben|Tower Bridge|London Eye|Buckingham Palace|Stonehenge|Edinburgh Castle|Atomium|windmill|Matterhorn|Saint Basil's Cathedral|Moscow Kremlin|Statue of Liberty|Empire State Building|Chrysler Building|One World Trade Center|Times Square|Brooklyn Bridge|Central Park|White House|United States Capitol|Lincoln Memorial|Washington Monument|Golden Gate Bridge|Alcatraz Island|Hollywood Sign|Space Needle|Gateway Arch|Willis Tower|Mount Rushmore|Grand Canyon|Monument Valley|Yosemite Valley|Old Faithful geyser|Niagara Falls|CN Tower|Las Vegas Strip|Chichen Itza|Machu Picchu|Christ the Redeemer|Sugarloaf Mountain|Moai|Sydney Opera House|Sydney Harbour Bridge|Uluru|Mount Everest|Mount Kilimanjaro|Table Mountain|Victoria Falls|snowy mountain|mountain range|volcano|erupting volcano|desert|sand dune|oasis|canyon|cliff|cave|waterfall|river|lake|beach|tropical island|lagoon|ocean wave|glacier|iceberg|forest|bamboo forest|rainforest|jungle|cherry blossom|autumn leaves|meadow|lavender field|rice terrace|vineyard|hill|valley|harbor|city skyline|skyscraper|castle|cathedral|church|mosque|temple|shrine|palace|bridge|lighthouse|stadium|airport terminal|train station|shopping mall|supermarket|restaurant|cafe|library|classroom|office|kitchen|living room|bedroom|bathroom|swimming pool|street|highway|alley|park|garden|farm|barn|greenhouse"""
VEHICLES = """flying wing aircraft|bomber aircraft|propeller airplane|jet fighter|cargo aircraft|seaplane|business jet|bicycle|mountain bike|motorcycle|Harley-Davidson motorcycle|sport motorcycle|Vespa scooter|electric scooter|city bus|double-decker bus|school bus|taxi|ambulance|police car|fire engine|garbage truck|semi-trailer truck|pickup truck|van|camper van|recreational vehicle|minivan|SUV|sports car|convertible|limousine|race car|go-kart|golf cart|tractor|combine harvester|bulldozer|excavator|crane machine|forklift|train|steam locomotive|Shinkansen|TGV|subway train|tram|monorail|cable car|airliner|Boeing 747|Airbus A380|Concorde|fighter jet|F-22 Raptor|F-35 Lightning II|SR-71 Blackbird|B-2 Spirit|Spitfire aircraft|biplane|propeller plane|private jet|glider|helicopter|Apache helicopter|drone quadcopter|hot air balloon|airship|sailboat|yacht|cruise ship|container ship|aircraft carrier|submarine|speedboat|kayak|canoe|gondola|ferry|rowboat|tank vehicle|spaceship"""
FOOD = """sushi|sashimi|ramen|tempura|bento|onigiri|takoyaki|matcha|pizza|hamburger|cheeseburger|hot dog|sandwich|taco|burrito|nachos|spaghetti|lasagna|macaroni and cheese|risotto|paella|curry|biryani|naan|dumpling|dim sum|spring roll|fried rice|noodles|pad thai|pho|kimchi|bibimbap|steak|barbecue ribs|roast chicken|fried chicken|bacon|sausage|salad|soup|french fries|omelette|fried egg|pancakes|waffle|croissant|bagel|baguette|bread|pretzel|donut|cupcake|birthday cake|cheesecake|apple pie|chocolate cake|macaron|ice cream|cookie|chocolate bar|cheese|butter|honey|apple|banana|orange fruit|lemon|lime|grapes|strawberry|blueberry|raspberry|cherry|peach|pear|pineapple|mango|watermelon|kiwi fruit|avocado|coconut|dragon fruit|pomegranate|tomato|potato|carrot|onion|garlic|broccoli|cauliflower|cabbage|lettuce|spinach|cucumber|eggplant|bell pepper|chili pepper|corn|pumpkin|mushroom|peas|beans|rice|coffee|espresso|cappuccino|tea|orange juice|smoothie|milk|wine|beer|cocktail|champagne|soda can|water bottle"""
PLANTS = """rose|tulip|sunflower|daisy|orchid|lily|lotus flower|iris flower|daffodil|lavender|hibiscus|peony|poppy|dandelion|carnation|chrysanthemum|marigold|hydrangea|magnolia|cactus|succulent plant|aloe vera|bonsai tree|palm tree|oak tree|pine tree|maple tree|maple leaf|willow tree|redwood tree|baobab|bamboo|fern|moss|ivy|grass|clover|four-leaf clover|Venus flytrap|fly agaric mushroom|seaweed|houseplant|bouquet of flowers|tree|leaf|flower"""
THINGS = """urinal|protractor|raclette grill|laptop|desktop computer|computer monitor|computer keyboard|computer mouse|graphics card|computer motherboard|CPU chip|circuit board|hard disk drive|USB flash drive|smartphone|iPhone|tablet computer|smartwatch|headphones|earbuds|microphone|loudspeaker|television|remote control|game controller|PlayStation console|Xbox console|Nintendo Switch|Game Boy|VR headset|camera|camera lens|digital camera|video camera|tripod|printer|robot|humanoid robot|robot arm|3D printer|wristwatch|pocket watch|wall clock|alarm clock|digital clock|sunglasses|eyeglasses|hat|baseball cap|cowboy hat|helmet|crown|necklace|ring jewelry|diamond|gemstone|earrings|handbag|backpack|suitcase|wallet|umbrella|T-shirt|dress|suit clothing|jacket|jeans|kimono|sneakers|boots|high heels|book|newspaper|magazine|notebook|pen|pencil|paintbrush|scissors|ruler|calculator|globe|world map|map|flag|envelope|postage stamp|banknote|coin|gold bar|credit card|passport|key|padlock|hammer|screwdriver|wrench|drill|saw|toolbox|flashlight|candle|light bulb|lamp|chandelier|fireplace|campfire|sofa|chair|office chair|table|desk|bookshelf|bed|mirror|window|door|carpet|vase|teapot|coffee mug|wine glass|plate|fork|knife|spoon|frying pan|refrigerator|microwave oven|toaster|washing machine|vacuum cleaner|toilet|bathtub|toothbrush|soap|perfume bottle|lipstick|teddy bear|doll|Lego|toy car|Rubik's Cube|chess board|chess piece|playing cards|dice|jigsaw puzzle|guitar|electric guitar|piano|violin|cello|drum kit|trumpet|saxophone|flute|harp|accordion|vinyl record|turntable|soccer ball|basketball|baseball|tennis ball|tennis racket|golf ball|American football|volleyball|bowling ball|ice skates|skateboard|surfboard|snowboard|skis|dumbbell|trophy|medal|sword|katana|shield|suit of armour|cannon|bow and arrow|anchor|compass|binoculars|microscope|test tube|stethoscope|syringe|pill|DNA helix|human skeleton|human skull|brain|heart|X-ray image|statue|Buddha statue|bust sculpture|painting|Mona Lisa|The Starry Night|The Great Wave off Kanagawa|graffiti|stained glass|origami|mask|Christmas tree|Santa Claus|snowman|jack-o'-lantern|fireworks|balloon|gift box|wind turbine|solar panel|power line|nuclear power plant|oil rig|traffic light|stop sign|street lamp|fire hydrant|bench|fountain|tent|ladder|rope|barrel|basket|trash can|shopping cart|baby stroller|wheelchair|crutches"""
SCREEN = """folder icon|recycle bin icon|document icon|settings gear icon|web browser logo|Google Chrome logo|Firefox logo|Microsoft Edge logo|Windows logo|Apple logo|Android logo|Linux penguin logo|GitHub logo|YouTube logo|Facebook logo|Instagram logo|WhatsApp logo|X logo|TikTok logo|Discord logo|Steam logo|Spotify logo|Netflix logo|Amazon logo|Nvidia logo|Python logo|OpenAI logo|Tesla logo|BMW logo|Mercedes-Benz logo|Ferrari logo|Toyota logo|Nike logo|Adidas logo|Starbucks logo|McDonald's logo|Coca-Cola logo|warning sign|QR code|barcode|bar chart|line chart|pie chart|diagram|flowchart|table of numbers|spreadsheet|source code on a screen|computer terminal window|web page|text document|handwriting|sheet music|calendar|mathematical equation|blueprint|video game screenshot|map of a city|weather map|user profile icon|play button|search icon|shopping cart icon|heart icon|star icon|arrow icon|envelope icon|triangle|circle|square|star shape|abstract pattern|plain colour|gradient|company logo|cartoon character|anime character|emoji|drawing of a mountain|person|man|woman|child|baby|crowd|face|hand|eye"""
SCENES = """cyclist|skier|snowboarder|surfer|marathon runner|soccer match|basketball game|tennis match|skateboarder|rock climber|horse riding|scuba diver|astronaut|firefighter|orchestra|rock concert|wedding|street market|traffic jam|city street|city skyline|living room|kitchen|bedroom|bathroom interior|office desk|classroom|supermarket aisle|restaurant table|airport terminal|train station|harbour with boats|sandy beach|forest path|waterfall|canyon|desert dunes|rice field|vineyard|farm|garden|snowy landscape|sunset over the sea|construction site|car race|parade"""
OWN = {"scene": SCENES, "car": CARS, "dog": DOGS, "cat": CATS, "bug": BUGS, "animal": ANIMALS, "sky": SKY, "place": PLACES, "vehicle": VEHICLES, "food": FOOD, "plant": PLANTS,
       "thing": THINGS, "screen": SCREEN}
DROP = re.compile(r"clothing$|^human |^(mammal|animal|food|fruit|vegetable|plant|vehicle|land vehicle|weapon|tool|toy|furniture|invertebrate|reptile|carnivore|fashion accessory|"
                  r"sports equipment|kitchen appliance|home appliance|tableware|drink|snack|dessert|baked goods|seafood|marine mammal|marine invertebrates|musical instrument|"
                  r"office supplies|personal care|cosmetics|medical equipment|building|house|bird|fish|insect|dog|cat|car|auto part|wheel|tire|vehicle registration plate|kitchenware|"
                  r"kitchen utensil|plumbing fixture|bathroom accessory|container|boy|girl|clothing|swimwear|footwear|jacamar|web site|jersey|comic book|crossword|menu|packet|plate|book jacket|rays and skates|moths and butterflies)$", re.I)


def names(folder: Path) -> list[tuple[str, str]]:
    """Every name once, with what sort of thing it is. The own lists come first and decide."""
    out: dict[str, tuple[str, str]] = {}

    def add(name: str, sort: str) -> None:
        name = " ".join(re.sub(r"_", " ", re.sub(r"\s*\(.*?\)", "", name)).split())
        if 1 < len(name) < 40:
            out.setdefault(re.sub(r"[^a-z0-9]", "", name.lower()), (name, sort))
    for sort, words in OWN.items():
        for name in words.split("|"):
            add(name, sort)
    pets = json.loads((folder / "bench.json").read_text())
    dogs = {"flowers": "plant"}
    for sort, group in dogs.items():
        for name in pets[sort]:
            add(name if re.search(r"rose|lily|flower|iris", name) else f"{name} flower", group)
    simple = json.loads((folder / "in1k.json").read_text())
    for number, name in enumerate(simple):
        if not DROP.search(name):
            add(name, "animal" if number < 151 else "dog" if number < 269 else "animal" if number < 398 else "thing")
    for line in (folder / "oi.csv").read_text().splitlines():
        name = line.split(",", 1)[1].strip('"')
        if not DROP.search(name):
            add(name, "thing")
    return sorted(out.values())


#: Animals whose sexes look different enough to tell in a picture: the name, the male, the female, the young.
SEXES = """lion|male lion with a big mane|lioness without a mane|lion cub
white-tailed deer|buck with antlers|doe without antlers|spotted fawn
red deer|stag with antlers|hind without antlers|deer calf
elk|bull elk with antlers|cow elk without antlers|elk calf
moose|bull moose with antlers|cow moose without antlers|moose calf
peacock|peacock with a long train|peahen|peachick
mallard|drake mallard with a green head|brown female mallard|duckling
rooster|rooster|hen|chick
cattle|bull|cow with udder|calf
sheep|ram with curled horns|ewe|lamb
northern cardinal|bright red male cardinal|brown female cardinal|young cardinal
orangutan|male orangutan with cheek pads|female orangutan|baby orangutan
gorilla|silverback gorilla|female gorilla|baby gorilla
mandrill|male mandrill with a bright face|female mandrill|baby mandrill
stag beetle|male stag beetle with large jaws|female stag beetle with small jaws|beetle larva
pheasant|colourful male pheasant|brown female pheasant|pheasant chick
elephant seal|male elephant seal with a trunk|female elephant seal|elephant seal pup
turkey|male turkey with a fan tail|female turkey|turkey poult"""
#: Everything else that lives: grown or young.
YOUNG = """dog|puppy
cat|kitten
tiger|tiger cub
bear|bear cub
elephant|elephant calf
horse|foal
giraffe|giraffe calf
zebra|zebra foal
giant panda|panda cub
penguin|fluffy grey penguin chick
wolf|wolf pup
fox|fox kit
goat|goat kid
pig|piglet
rabbit|baby rabbit
kangaroo|joey
monkey|baby monkey
leopard|leopard cub
cheetah|cheetah cub
polar bear|polar bear cub
hippopotamus|baby hippopotamus
seal|seal pup"""

ASKED = ("a photo of {}.", "{}", "an illustration of {}.")


def main(folder: Path) -> None:
    import onnxruntime
    from tokenizers import Tokenizer
    words = Tokenizer.from_file(str(folder / "tokenizer.json"))
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 4
    net = onnxruntime.InferenceSession(str(folder / "text_model_fp16.onnx"), options)
    known = names(folder)

    def table(lines: list[str]) -> np.ndarray:
        ids = np.zeros((len(lines), 64), np.int64)
        for row, line in enumerate(lines):
            found = words.encode(line.lower()).ids
            found = [i for i in found if i != 2][:63]            # without the start mark, which this model does not know
            found = found if found and found[-1] == 1 else [*found, 1]
            ids[row, :len(found)] = found
        rows = []
        for start in range(0, len(ids), 64):
            rows.append(net.run(["pooler_output"], {"input_ids": ids[start:start + 64]})[0])
        got = np.concatenate(rows)
        return got / np.linalg.norm(got, axis=1, keepdims=True)

    total = sum(table([ask.format(name) for name, _ in known]) for ask in ASKED)
    total /= np.linalg.norm(total, axis=1, keepdims=True)
    traits = [(name, what, text) for name, *each in (line.split("|") for line in SEXES.splitlines()) for what, text in zip(("male", "female", "young"), each)]
    traits += [(name, what, text) for name, young in (line.split("|") for line in YOUNG.splitlines()) for what, text in (("grown", f"adult {name}"), ("young", young))]
    looks = table([f"a photo of a {text}." for _, _, text in traits])
    scale = 127 / np.abs(total).max()
    target = Path(__file__).resolve().parent.parent / "aurelia" / "data" / "things.npz"
    np.savez_compressed(target, names=np.array(["\t".join(pair) for pair in known]), table=np.round(total * scale).astype(np.int8),
                        traits=np.array(["\t".join(t) for t in traits]), looks=np.round(looks * 127 / np.abs(looks).max()).astype(np.int8))
    print(len(known), "names,", round(target.stat().st_size / 1e6, 1), "MB")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
