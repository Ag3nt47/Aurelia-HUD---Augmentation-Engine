"""Uniforms, what stands on them, and what is carried; and that no name and nothing about who it is gets told."""

import numpy as np

from aurelia.mind import clothes, outfit
from aurelia.mind.nets import Seen
from aurelia.mind.outfit import carried, same, service, told, uniform_of

BODY = (20, 10, 160, 480)


def as_seen(which, *wanted):
    names, table = outfit._table(which)
    found = sum(share * table[names.index(name)] for name, share in wanted)
    return found / np.linalg.norm(found)


def test_the_table_was_built_from_these_very_names():
    for which, rows in outfit.rows().items():
        assert outfit._table(which)[0] == [name for name, _ in rows]


def test_a_uniform_stands_out_and_everyday_clothes_are_none():
    assert uniform_of(as_seen("uniform", ("fire", 1.0))).said == "firefighter's gear"
    assert uniform_of(as_seen("uniform", ("", 1.0))) is None
    assert uniform_of(None, ["POLICE"]) is None


def test_the_word_on_it_says_which_one_it_is():
    found = uniform_of(as_seen("uniform", ("police", 1.0)), ["Q34", "POLICE MED"])
    assert found.kind == "police" and found.read == "POLICE"
    assert uniform_of(as_seen("uniform", ("", 1.0)), ["POLICE"]) is None             # a word on a shirt makes no uniform


def test_services_are_known_in_other_languages():
    assert [service(word) for word in ("POLICÍA", "FEUERWEHR", "Coast Guard", "Guardia Civil", "SEGURIDAD", "Firestone", "MARTIN")] == ["police", "fire", "military", "police", "security", "", ""]


def test_a_name_on_a_uniform_is_not_told():
    assert told(["MCKENZIE", "US ARMY", "J. Martin", "POLICE Smith"], "US") == ["US ARMY", "POLICE"]
    assert told(["The North Face"], "US") == ["The North Face"]
    assert told(["Grace May", "0612345678"], "GB") == []


def test_what_is_carried_has_to_be_seen_twice():
    guitar, knife = Seen("guitar", 0.5, (60, 200, 80, 100)), Seen("knife", 0.6, (60, 300, 40, 20))
    sees = {guitar.box: as_seen("carried", ("guitar", 1.0)), knife.box: as_seen("carried", ("", 1.0))}
    assert [name for name, _ in carried([knife, guitar], BODY, [], sees.__getitem__)] == ["guitar"]
    assert same("trumpet", as_seen("carried", ("trombone", 1.0))) == "trombone" and same("hammer", as_seen("carried", ("trombone", 1.0))) == ""


def test_what_somebody_beside_them_carries_is_not_theirs():
    guitar = Seen("guitar", 0.5, (130, 200, 40, 60))
    assert not carried([guitar], BODY, [(100, 10, 100, 480)], lambda box: as_seen("carried", ("guitar", 1.0)))


def test_no_shop_for_a_weapon():
    assert clothes.Piece(clothes.HELD, "rifle", (0, 0, 5, 5)).shop == "" and "guitar" in clothes.Piece(clothes.HELD, "guitar", (0, 0, 5, 5)).shop


def test_it_is_said_in_one_line():
    worn = clothes.Worn([clothes.Piece("over", "jacket", (0, 0, 5, 5)), clothes.Piece(clothes.HELD, "trombone", (0, 0, 5, 5))], ["a beard"], outfit.Uniform("police", "a police uniform", "POLICE"), ["POLICE"])
    assert worn.said() == "A police uniform. On it: POLICE. Carries: trombone. Also to be seen: a beard"


def test_nothing_is_described_that_says_who_somebody_is():
    asked = " ".join(line for rows in outfit.rows().values() for _, line in rows).lower()
    assert not {"race", "ethnic", "skin", "asian", "african", "european", "arab", "religious", "hijab", "turban", "old man", "disabled", "wheelchair"} & set(asked.split())
