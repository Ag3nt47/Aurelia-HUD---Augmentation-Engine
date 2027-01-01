

def test_two_videos_with_other_things_in_them_do_not_disagree():
    from aurelia.mind.braid import Braid
    braid = Braid()
    for video, things in (("A bus in London, England", ("white umbrella", "grey truck")), ("Trams in Budapest, Hungary", ("yellow tram", "street in London, England"))):
        for thing in things:
            braid.add(video, f"A video with {thing} in it", kind="seen", app="chrome")
    assert not [c for c in braid.crossings if c.kind in ("conflict", "change")]
