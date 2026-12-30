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
