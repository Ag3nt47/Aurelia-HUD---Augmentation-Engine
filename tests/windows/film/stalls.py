"""How long a thread that draws is held up while a network reads and the processor is full, by how the reading thread is put behind.

``now``: put behind for all of the reading, as quiet.counting does. ``tight``: only for the network's own run. ``level``: never, only the
network's helpers are."""

import ctypes
import subprocess
import sys
import threading
import time

import numpy

from aurelia import quiet
from aurelia.mind.abilities import Abilities
from aurelia.mind.nets import Nets

BURN = "import time,sys\nn=0\nend=time.time()+float(sys.argv[1])\nwhile time.time()<end:\n    for _ in range(20000): pass\n    n+=1\nprint(n)"


class Tight:
    kernel = ctypes.PyDLL("kernel32")           # keeps Python's lock: two calls right beside the run

    def __init__(self, net):
        self.net, self.get_inputs = net, net.get_inputs
        self.kernel.GetCurrentThread.restype = ctypes.c_void_p
        self.kernel.SetThreadPriority.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.me = self.kernel.GetCurrentThread()

    def run(self, wanted, given):
        put, me, run = self.kernel.SetThreadPriority, self.me, self.net.run
        put(me, -2)
        try:
            return run(wanted, given)
        finally:
            put(me, 0)


def one(way, abilities, picture, seconds):
    mine, make = quiet.mine, Nets._net
    if way != "now":
        quiet.mine = lambda level: None if level != quiet.HIGHEST else mine(level)
    if way == "tight":
        Nets._net = lambda self, *a, **k: Tight(make(self, *a, **k))
    nets, over, reads, gaps = Nets(abilities, 2), threading.Event(), [0, 0], []

    def read(k):
        while not over.is_set():
            nets.writing(picture, 0.6, longest=1280)
            reads[k] += 1
    nets.writing(picture, 0.6, longest=1280)
    burners = [subprocess.Popen([sys.executable, "-c", BURN, str(seconds + 1)], stdout=subprocess.PIPE) for _ in range(4)]
    readers = [threading.Thread(target=read, args=(k,), daemon=True) for k in range(2)]
    for thread in readers:
        thread.start()
    mine(quiet.HIGHEST)
    end = last = time.perf_counter()
    end += seconds
    while last < end:
        time.sleep(0.016)
        for _ in range(8000):
            pass
        now = time.perf_counter()
        gaps.append(now - last)
        last = now
    mine(quiet.NORMAL)
    over.set()
    others = sum(int(b.communicate()[0]) for b in burners)
    for thread in readers:
        thread.join()
    quiet.mine, Nets._net = mine, make
    print(f"STALLS {way:6} longest {max(gaps):.2f} s; over 0.1 s: {sum(g > 0.1 for g in gaps)}, over 0.5 s: {sum(g > 0.5 for g in gaps)}; "
          f"drawn {len(gaps) / seconds:.0f} a second; read {sum(reads)}; the others did {others}", flush=True)


if __name__ == "__main__":
    abilities = Abilities()
    if not abilities.has("reader"):
        abilities.fetch("reader")
    rng = numpy.random.default_rng(1)
    import cv2
    picture = (rng.random((1080, 1920, 3)) * 60 + 90).astype(numpy.uint8)
    for n in range(24):
        cv2.putText(picture, f"HOTEL {n} CAFE", (60 + 460 * (n % 4), 120 + 150 * (n // 4)), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (250, 250, 250), 4)
    for _ in range(2):
        for way in ("now", "tight", "level"):
            one(way, abilities, picture, 25)
