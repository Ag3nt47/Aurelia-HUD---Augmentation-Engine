"""The picture of a glance, and what may have been overlooked, told without a model."""

import io
from types import SimpleNamespace

from PIL import Image

from aurelia.mind.glance import compose, listed, overlooked, overview_size, secret_lines, sharp_box, tiles, wants
from aurelia.sense.snap import Target


def look(width, height, left, top, scale, colour, hidden=0):
    out = io.BytesIO()
    Image.new("RGB", (width, height), colour).save(out, "JPEG", quality=95)
    return SimpleNamespace(jpeg=out.getvalue(), left=left, top=top, scale=scale, width=width * scale, height=height * scale, hidden=hidden)


def test_when_a_glance_is_wanted():
    assert wants("What am I missing here?") == "missing" and wants("explain this") == "explain" and wants("Okay, take a look") == "missing"
    assert not wants("what is this") and not wants("explain this contract to my boss in a mail") and not wants("what did I miss")


def test_the_sharp_piece_stays_on_its_screen():
    assert sharp_box((5, 5), (0, 0, 1920, 1080)) == (0, 0, 1024, 640)
    left, top, wide, tall = sharp_box((3800, 1000), (1920, 0, 1920, 1080))
    assert left + wide == 3840 and top + tall == 1080
    around = sharp_box((5, 5), (0, 0, 1920, 1080), (900, 500, 100, 50))
    assert around[0] < 900 and around[0] + around[2] > 1000
    assert overview_size((0, 0, 1920, 1080)) == 768 and overview_size((0, 0, 5760, 1080)) == 1280


def test_one_picture_of_both_with_secrets_painted_out():
    whole, words = compose(look(480, 270, 0, 0, 4.0, "white"), look(1024, 640, 0, 0, 1.0, "white", hidden=1), (100, 50), [(40, 40, 200, 20)])
    picture = Image.open(io.BytesIO(whole))
    assert picture.size == (1024, 270 + 10 + 640)
    assert max(picture.getpixel((25, 12))) < 80 and max(picture.getpixel((140, 280 + 50))) < 80 and min(picture.getpixel((600, 600))) > 200
    assert "100,330" in words and "private" in words


def test_lines_with_a_key_are_known():
    line = lambda text, y: Target("line", (0, y, 100, 10), label=text)
    read = [line("password=hunter22", 0), line("hello", 20), line("-----BEGIN RSA PRIVATE KEY-----", 40), line("MIIEabc", 60), line("-----END RSA PRIVATE KEY-----", 80), line("bye", 100)]
    assert [r[1] for r in secret_lines(read)] == [0, 40, 60, 80]


def test_what_was_overlooked():
    field = lambda label, text="", **how: Target("field", (10, 400, 200, 20), label=label, text=text, source="access", **how)
    things = [Target("line", (10, 10, 300, 20), label="Your card was declined."), field("Email *"), field("Name *", "Sam"), field("PIN *", private=True),
              Target("control", (10, 500, 80, 20), label="Submit", role="push button", states=("disabled",)), Target("line", (10, 600, 300, 20), label="Build finished with 0 errors.")]
    says = [one.says for one in overlooked(things, (900, 900))]
    assert "It says: “Your card was declined”." in says and "“Email” has to be filled in, and is empty." in says and "“Submit” is greyed out." in says
    assert not any("PIN" in s or "Name" in s or "0 errors" in s for s in says)
    assert overlooked([Target("line", (0, 0, 10, 10), label="All is well here.")]) == []


def test_what_is_read_for_a_model_without_eyes_holds_no_secret():
    things = [Target("line", (0, 0, 100, 10), label="token: sk-abc123def456ghi789jkl012mno345"), Target("line", (0, 30, 100, 10), label="Hello there"), Target("field", (0, 60, 100, 10), label="PIN", text="1234", private=True)]
    text = listed(things, "")
    assert "Hello there" in text and "sk-abc123" not in text and "1234" not in text


def test_a_password_is_known_where_the_reader_lost_a_sign_or_the_value():
    line = lambda text: [Target("line", (10, 10, 100, 10), label=text)]
    assert secret_lines(line("api_key Zx81kkPPqq77")) and secret_lines(line("password hunter22Tiger"))
    assert secret_lines(line("Password:"))[0][2] > 300                      # where the value would stand
    assert not secret_lines(line("Forgot your password")) and not secret_lines(line("The secret garden opens at 10")) and not secret_lines(line("password reset"))


def test_the_screens_are_read_in_pieces_that_leave_nothing_out():
    for screen in ((0, 0, 1366, 768), (1920, -200, 1920, 1080), (0, 0, 3840, 2160)):
        pieces = tiles(screen)
        assert all(w <= 1680 and h <= 1080 for _, _, w, h in pieces)
        for x in range(screen[0], screen[0] + screen[2] - 300, 97):         # a line of 300 pixels stands whole in one of them
            for y in range(screen[1], screen[1] + screen[3] - 40, 61):
                assert any(a <= x and x + 300 <= a + w and b <= y and y + 40 <= b + h for a, b, w, h in pieces), (screen, x, y)
