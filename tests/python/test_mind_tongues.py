"""What a sign in another language says in English."""

from types import SimpleNamespace

from aurelia.mind import tongues
from aurelia.mind.tongues import Translator


class Abilities:
    getting: dict = {}

    def __init__(self, *here):
        self.here, self.asked = here, []

    def has(self, key):
        return key in self.here

    def want(self, key, why="", wait=False):
        self.asked.append(key)
        return key in self.here


def test_what_stands_on_signs_everywhere_needs_no_translator():
    t = Translator(Abilities())
    assert t.english("Farmácia", "PT")[:2] == ("Pharmacy", "pt")
    assert t.english("Φαρμακείο", "GR").english == "Pharmacy"
    assert t.english("请上三楼", "CN") is None or t.english("请上三楼", "CN").tongue == "zh"
    assert t.english("SAÍDA DE EMERGÊNCIA", "PT").english == t.english("Saida de emergencia", "PT").english == "Emergency exit"      # as badly as it may be read
    assert t.english("Metzgerei Huber", "DE").english == "Butcher: Huber"      # whose it is stays as it is


def test_a_name_and_an_english_sign_are_left_alone():
    t = Translator(Abilities())
    for text, land in (("Fish and Chips", "GB"), ("Coffee", ""), ("Boots", "GB"), ("", "PT"), ("24", "FR")):
        assert t.english(text, land) is None, text


def test_a_translator_is_asked_for_once_a_sign_needs_it_and_believed_only_when_sure(monkeypatch):
    abilities = Abilities()
    assert Translator(abilities).english("Proibido afixar anúncios", "PT") is None and abilities.asked == [f"translate_{tongues.TRANSLATOR['pt'].lower()}"]
    said = {"sure": ("No posting of adverts.", -0.2), "doubt": ("Stock", -2.0)}
    for how, want in (("sure", "No posting of adverts"), ("doubt", None)):
        t = Translator(Abilities(abilities.asked[0]))
        monkeypatch.setattr(t, "_translate", lambda key, text, how=how: said[how])
        found = t.english("Proibido afixar anúncios", "PT")
        assert (found.english if found else None) == want


def test_every_translator_and_reader_can_be_fetched():
    from aurelia.mind.abilities import BY_KEY
    for key in {f"translate_{one.lower()}" for one in tongues.TRANSLATOR.values()} | {f"reader_{one}" for one in tongues.READER.values()}:
        ability = BY_KEY[key]
        assert ability.files and not ability.listed and all(len(sha) == 64 and size > 1000 for _, size, sha in ability.files.values()), key


def test_nothing_is_made_of_what_was_read_badly_or_is_english_already(monkeypatch):
    from types import SimpleNamespace
    t = Translator(SimpleNamespace(want=lambda *a, **k: True, has=lambda key: True))
    monkeypatch.setattr(t, "_translate", lambda key, text: ("Between yours", -0.1))
    assert t.english("TRA TUOR", "PT", read=0.8) is None and t.english("TICKETS INSIDE commur", "PT") is None
    assert t.english("Subida muito perigosa", "PT", read=0.97).english == "Between yours"
    monkeypatch.setattr(t, "_translate", lambda key, text: ("Delhi with Mur", -0.1))
    assert t.english("Delhi com Mur", "PT") is None                    # the same words again are no translation
    assert t.english("Farmácia", "PT", read=0.7).english == "Pharmacy"  # the table needs no sentence


def test_latin_letters_in_a_country_with_others_are_not_translated(monkeypatch):
    """"NA CARG" on an aircraft in Taiwan became "Nacarg", and "CHINA CARGO" beside the Chinese spoiled that too."""
    t, given = Translator(Abilities("translate_zh")), []
    monkeypatch.setattr(t, "_translate", lambda key, text: given.append(text) or ("China freight air", -0.1))
    assert t.english("NA CARG", "TW") is None and t.english("KEVANI", "JP") is None and given == []
    assert t.english("中國貨運航空CHINA CARGO", "TW").english == "China freight air" and given == ["中國貨運航空"]


def test_what_the_stalls_of_a_night_market_sell():
    """The translator makes nothing of most dishes, or "The octopus"."""
    for text, english in (("豆乳雞塊", "Fried chicken in fermented tofu"), ("章魚小丸子", "Octopus balls"), ("現炸排骨酥", "Fried pork ribs"), ("綠豆沙牛乳", "Mung bean milk"),
                          ("大份50", "Large portion 50"), ("小份 35", "Small portion 35"), ("ワソマン", "Driver only"), ("石板烤香腸", "Stone-slab sausage")):
        assert tongues.by_table(text) == english, text


def test_a_word_read_with_a_letter_that_looks_like_the_right_one():
    """"Childfish burning" stood under a stall that sells octopus balls: one letter was misread, and the translator made the best of it."""
    for text, english in (("童魚燒", "Octopus balls"), ("章鱼小电子", "Octopus balls"), ("石板烤香陽", "Stone-slab sausage"), ("蒜香豆平", "Garlic dried tofu"), ("石頭玉米", "Stone-roasted corn")):
        assert tongues.by_table(text) == english, text
    assert tongues.by_table("羊肉面") != "Beef noodles"             # another word, and no misreading


def test_a_dish_or_the_way_out_is_nobodys_name():
    """Two food stalls side by side are on every night market: they do not say which town it is."""
    assert all(tongues.ordinary(said) for said in ("Donuts", "石板烤肉", "石板烤香腸", "Salida", "章魚燒"))
    assert not any(tongues.ordinary(said) for said in ("Station Road", "The Crown", "Rua Augusta", "Restaurante Velhinho"))


def test_a_sign_without_gaps_is_taken_apart():
    """Whose it is stands first, how it is made next, and what it is last. Either way of writing Chinese is the same word."""
    for text, english, name in (("現烤甜甜圈", "Doughnuts", None), ("老林炸醬麵", "Noodles with bean paste", "老林"), ("炭烤魷魚", "Charcoal-grilled squid", None), ("台南小吃", "Tainan snacks", ""), ("小京都拉麵", "Noodles", "小京都"), ("陳記", "Chen's", "陳記"),
                                ("豚骨ラーメン", "Pork-bone ramen", ""), ("麻辣鸡排", "Spicy fried chicken cutlet", "")):
        apart = tongues.taken_apart(text)
        assert tongues.by_table(text) == english and (name is None or apart.name == name), text
    assert tongues.taken_apart("小京都拉麵").called == "Little Kyoto"
    assert tongues.by_table("豆乳鸡塊") == tongues.by_table("豆乳雞块") == "Fried chicken in fermented tofu"
    assert tongues.taken_apart("今天天氣很好") is None


def test_a_price_says_for_what_it_is_and_in_whose_money():
    for text, land, english in (("一盒75元", "TW", "NT$75 a box"), ("小盒6顆一盒50元·大盒9顆一盒75元", "TW", "Small box of 6: NT$50 a box, large box of 9: NT$75 a box"), ("三串100元", "HK", "HK$100 for 3"), ("500円", "JP", "¥500"), ("3000원", "KR", "₩3000"),
                                ("每份20元", "CN", "¥20 a portion"), ("雞排75元", "TW", "Fried chicken cutlet: NT$75")):
        assert tongues.by_table(text, land) == english, text
    assert tongues.priced("1.2.3.4.5") == tongues.priced("2026年") == tongues.priced("36") == ""


def test_half_a_word_and_the_name_of_a_street_are_not_given_to_the_translator(monkeypatch):
    t = Translator(Abilities("translate_zh"))
    monkeypatch.setattr(t, "_translate", lambda key, text: ("Fish burning", -0.1))
    for text in ("魚燒", "小京都香酥", "青島路", "青島路二段"):
        assert t.english(text, "TW") is None, text
    assert t.english("热肾", "TW", read=0.7) is None and t.english("本週新書介紹", "TW", read=0.7) is not None


def test_a_bank_of_a_countrys_name_is_a_name_and_a_dish_of_a_town_is_none():
    assert not tongues.ordinary("日本銀行") and not tongues.ordinary("陳記牛肉麵") and tongues.ordinary("台南小吃") and tongues.ordinary("藥局")


def test_the_list_of_stalls_is_whole():
    words = tongues.words()
    assert len(words) > 1200 and {one.sort for one in words.values()} == {"dish", "place", "mod", "say", "town"}
    assert all(one.english and "=" not in one.english and "|" not in one.about for one in words.values())
    assert "day" not in words and "push" not in words            # "đẩy" without its marks


def test_a_sign_cut_off_in_its_last_letter_still_says_what_is_sold():
    assert tongues.by_table("現炸排骨白") == "Freshly fried pork ribs" and tongues.by_table("咖啡機") != "Coffee"


def test_an_english_sign_is_not_taken_for_another_language():
    from aurelia.mind.tongues import tongue
    for sign in ("DO NOT ENTER", "We do nails", "Las Vegas Show", "Los Angeles Times", "Van Cleef Arpels", "Die Hard 4"):
        assert tongue(sign) == tongue(sign, "US") == "", sign
    assert tongue("Bitte nicht rauchen", "US") == "de" and tongue("No hay para todos", "US") == "es" and tongue("le pain quotidien") == "fr"
    assert tongue("Vstup na vlastní nebezpečí", "CZ") == "cs"


def test_no_translator_is_fetched_for_one_sign_in_a_language_nobody_expects_there():
    from types import SimpleNamespace
    from aurelia.mind.tongues import Translator
    asked = []
    one = Translator(SimpleNamespace(has=lambda key: False, want=lambda key, wait=False: asked.append(key)))
    one.english("Bitte nicht rauchen Herr", "US")
    one.english("Bitte nicht rauchen Herr", "US")
    assert asked == []
    one.english("Parken für Gäste verboten", "US")
    assert asked == ["translate_de"]
    Translator(one.abilities).english("Betreten der Baustelle verboten", "DE")          # there it is expected: the first one is enough
    assert len(asked) == 2


def test_ordinary_words_on_slovenian_signs_are_known_and_a_name_is_left_alone():
    from aurelia.mind.tongues import by_table, tongue
    assert by_table("ZAPRTO", "SI") == "Closed" and by_table("Mestni avtobus", "SI") == "City bus" and tongue("Razprodaja", "SI") == "sl"
    assert by_table("Pekarna Pečjak", "SI") == "Bakery: Pečjak"
    assert not by_table("Nova Gorica", "SI")


def test_a_piece_of_a_word_is_not_handed_to_the_translator_and_what_is_no_english_is_no_answer(monkeypatch):
    from types import SimpleNamespace
    from aurelia.mind.tongues import Translator, by_table, cut_short
    assert cut_short("TOGRAFI") and cut_short("baj") and cut_short("Peluq") and by_table("FOTOGRAFÍA", "ES") == "Photography"
    for real in ("Abogados", "Descuentos", "Joyería", "Novedades", "Heladería", "Ofertas", "Cerrajería"):
        assert not cut_short(real), real
    made = {"Almoneda": "Auction", "Fotoigrlf": "Photoigrlf"}
    translator = Translator(SimpleNamespace(has=lambda key: True, want=lambda key, wait=False: True))
    monkeypatch.setattr(translator, "_translate", lambda key, text: (made[text], -0.4))
    assert translator.english("Almoneda", "ES").english == "Auction"
    assert translator.english("FOTOIGRLF", "ES") is None
