"""Who goes first at the networks while a video plays."""

import threading
import time

from aurelia.quiet import Turns


def test_old_pictures_let_what_is_asked_now_go_first():
    turns, order, first = Turns(cores=4), [], threading.Event()
    turns.beside_video(True)

    def hold():
        with turns.turn(True):
            first.set()
            time.sleep(0.15)

    def old():
        with turns.patient(), turns.turn(True):
            order.append("old")

    def now():
        with turns.turn(True):
            order.append("now")
    threads = [threading.Thread(target=hold)]
    threads[0].start()
    first.wait(1)
    for work in (old, old, now):
        threads.append(threading.Thread(target=work))
        threads[-1].start()
        time.sleep(0.02)
    for one in threads:
        one.join(3)
    assert order == ["now", "old", "old"] and turns._pressing == 0


def test_one_line_of_lettering_goes_before_looks_at_whole_pictures():
    turns, order, began = Turns(cores=4), [], threading.Event()
    turns.beside_video(True)

    def hold():
        with turns.turn(True):
            began.set()
            time.sleep(0.15)

    def whole():
        with turns.turn(True):
            order.append("whole")

    def line():
        with turns.first(), turns.turn(True):
            order.append("line")
    threads = [threading.Thread(target=hold)]
    threads[0].start()
    began.wait(1)
    for work in (whole, whole, line, line):
        threads.append(threading.Thread(target=work))
        threads[-1].start()
        time.sleep(0.02)
    for one in threads:
        one.join(3)
    assert order == ["line", "line", "whole", "whole"] and turns._short == 0
