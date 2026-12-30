"""A video that plays comes first: her networks take turns, she stands level with other programs, and the boxes glide."""

import threading
import time

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtWidgets import QApplication

from aurelia import quiet
from aurelia.hud import follow, priority
from aurelia.spatial import themes


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def at_once(turns, soon, count=5):
    """How many of these work at the same time."""
    now, most, lock = [0], [0], threading.Lock()

    def work():
        with turns.turn(soon):
            with lock:
                now[0] += 1
                most[0] = max(most[0], now[0])
            time.sleep(0.03)
            with lock:
                now[0] -= 1
    threads = [threading.Thread(target=work) for _ in range(count)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return most[0]


def test_beside_a_video_the_networks_take_turns():
    turns = quiet.Turns(cores=4)
    assert at_once(turns, False) > 1                        # nothing plays: as many as like
    turns.beside_video(True)
    assert at_once(turns, False) == 1 and at_once(turns, True) == 1
    with turns.turn(False), turns.turn(False):              # one within another does not wait for itself
        pass
    began = time.monotonic()
    with turns.turn(False):                                 # what is waited for does not wait for what is not
        thread = threading.Thread(target=lambda: turns.turn(True).__enter__())
        thread.start()
        thread.join(2.0)
        assert not thread.is_alive() and time.monotonic() - began < 1.0
    assert at_once(quiet.Turns(cores=16), False) > 1


def test_when_the_video_ends_those_that_wait_go_on():
    turns = quiet.Turns(cores=4)
    turns.beside_video(True)
    went = threading.Event()
    with turns.turn(False):
        thread = threading.Thread(target=lambda: (turns.turn(False).__enter__(), went.set()))
        thread.start()
        assert not went.wait(0.1)
        turns.beside_video(False)
        assert went.wait(2.0)


def test_beside_a_video_she_stands_level_with_the_program_that_plays_it(monkeypatch):
    calls = []
    monkeypatch.setattr(priority, "comes_back", lambda: True)
    monkeypatch.setattr(priority, "take", lambda level, pid=0: calls.append((level, pid)) or True)
    p = priority.Priority(lambda: 7)
    p.set(True, False)
    p.beside_video(True)
    p.set(True, True)                                       # a game comes to the front
    p.set(True, False)
    p.beside_video(False)
    assert [level for level, pid in calls if not pid] == ["ahead", "video", "behind", "video", "ahead"]
    assert ("video", 7) in calls
    assert priority._CLASS["video"] == 0x20


def test_a_box_goes_on_with_its_thing_between_two_pictures():
    box = QRectF(100, 100, 50, 40)
    assert follow.moved_on(box, (200.0, -40.0), 0.1) == QRectF(120, 96, 50, 40)
    assert follow.moved_on(box, (200.0, 0.0), 9.0).x() == pytest.approx(100 + 200 * follow.GLIDE_S)       # no further than this without a new picture
    assert follow.moved_on(box, (2.0, 1.0), 0.3) == box and follow.moved_on(box, (200.0, 0.0), -1.0) == box


def test_only_what_changed_is_painted_again(app, monkeypatch):
    sheet = follow._Sheet(themes.resolve(None), QRectF(0, 0, 1600, 900))
    asked = []
    monkeypatch.setattr(sheet, "update", lambda *what: asked.append(what))
    still = (1, "white car", QRectF(1200, 600, 100, 60))
    sheet.things = [still, (2, "person", QRectF(200, 300, 40, 90))]
    sheet.renew()
    sheet.things = [still, (2, "person", QRectF(206, 300, 40, 90))]
    sheet.renew()
    region = asked[-1][0].boundingRect()
    assert region.width() < 120 and region.height() < 160 and region.contains(206, 300) and region.contains(199, 300)
    count = len(asked)
    sheet.renew()
    assert len(asked) == count                              # nothing moved: nothing is painted
    sheet.things = [still]
    sheet.renew()
    assert asked[-1][0].boundingRect().contains(210, 340)   # what is gone is wiped away
    sheet.deleteLater()


def test_moving_boxes_leave_no_smears(app):
    """What stands in the window after many small paintings is what one whole painting gives."""
    from PySide6.QtGui import QImage
    sheet = follow._Sheet(themes.resolve(None), QRectF(0, 0, 900, 600))
    sheet.show()

    def there():
        app.processEvents()
        return sheet.screen().grabWindow(sheet.winId()).toImage().convertToFormat(QImage.Format.Format_ARGB32)
    for n in range(25):
        sheet.locked = 2 if n > 8 else None
        sheet.note = "ANALYZING" if n in (12, 13) else ""
        sheet.held = 3 if 15 < n < 19 else None
        sheet.things = [(1, "white car", QRectF(40.4 + 23.3 * n, 200 + 3.7 * n, 120 + n, 70)), (2, "person", QRectF(700 - 17.6 * n, 5 + n, 40, 110))] + ([(3, "bus", QRectF(300, 380, 200, 120))] if n < 20 else [])
        sheet.marks = [("a", "sign", "Bakery, open until six", QRectF(200 - 6.5 * n, 540, 90, 24), n % 7 == 0), ("b", follow.PLATE, "PLATE", QRectF(80 + 23.3 * n, 250, 50, 14), False)]
        sheet.renew()
        app.processEvents()
    small = there()
    sheet.update()
    whole = there()
    assert not small.isNull() and small.width() >= 900 and small.pixelColor(5, 5) == whole.pixelColor(5, 5)
    wrong = [(x, y) for y in range(small.height()) for x in range(small.width()) if small.pixel(x, y) != whole.pixel(x, y)]
    assert not wrong, (len(wrong), wrong[:5])
    assert any(whole.pixel(x, y) != whole.pixel(5, 590) for y in range(0, 600, 3) for x in range(0, 900, 3))       # and it is not merely empty
    sheet.close_all()
