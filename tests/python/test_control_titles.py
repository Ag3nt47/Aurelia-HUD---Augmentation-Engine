"""What she says she does, in words."""
import pytest

from aurelia.control.operator import _in_words


@pytest.mark.parametrize("what,said", [
    ("http://localhost:4173/#v=2&lat=38.7251&lon=-9.1498&alt=9000", "God's Eye View"), ("http://127.0.0.1:8000/x", "a page on this computer"),
    ("https://www.bing.com/search?q=lion", "bing.com"), ("https://en.wikipedia.org/wiki/Lisbon", "en.wikipedia.org"), ("notepad", "notepad")])
def test_a_web_address_is_named_by_its_site(what, said):
    assert _in_words(what) == said
