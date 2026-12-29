

def test_one_stray_sign_of_a_script_is_no_writing():
    import re
    from aurelia.mind.scenes import SCRIPTS
    said = lambda text: [language for pattern, _, language in SCRIPTS if re.search(pattern, text, re.IGNORECASE | re.DOTALL)]
    assert said("6 bench 乙 person") == [] and said("出口 EXIT 中山路") == ["Chinese characters"] and said("ആലപ്പുഴ ബോട്ട്") == ["Malayalam"]


def test_any_street_is_no_landmark():
    from aurelia.mind.scenes import Scenes
    assert Scenes.landmark("street", 96, [{"lat": 51.5, "lon": -0.1}]) is None
    assert Scenes.landmark("Tower Bridge", 96, [{"lat": 51.505, "lon": -0.075}]).spot.exact
