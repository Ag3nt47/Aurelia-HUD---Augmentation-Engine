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
