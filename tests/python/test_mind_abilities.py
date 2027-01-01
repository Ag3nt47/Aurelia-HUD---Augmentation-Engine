"""Things she fetches when she needs them."""

import pytest

from aurelia.mind.abilities import Abilities, OnItsWay


def test_two_who_need_the_same_thing_at_once_do_not_make_a_failure_of_it(tmp_path):
    """Two Hungarian signs at once, and she said that she could not get what she was just getting."""
    abilities = Abilities(folder=tmp_path, allowed=lambda: True)
    told = []
    abilities._tell = told.append
    abilities.getting["translate_hu"] = 10
    with pytest.raises(OnItsWay):
        abilities.fetch("translate_hu")
    assert abilities._bring("translate_hu") is False and told == []
    assert "translate_hu" not in abilities._failed and abilities.getting["translate_hu"] == 10
