"""How long a thread that draws is held up while a network reads and the processor is full, by how the reading thread is put behind.

``apart``: the networks run in a process of their own. ``level``: in this one, by a thread that is never put behind."""

import subprocess
import sys
import threading
import time

import numpy

from aurelia import quiet
from aurelia.mind import apart
from aurelia.mind.abilities import Abilities
from aurelia.mind.nets import Nets

BURN = "import time,sys\nn=0\nend=time.time()+float(sys.argv[1])\nwhile time.time()<end:\n    for _ in range(20000): pass\n    n+=1\nprint(n)"


def one(way, abilities, picture, seconds):
    mine, apart.ON = quiet.mine, way != "level"
    apart.LEVELS = {True: 1, False: {"low": -2, "lower": -1}.get(way, 0)}
    nets, over, reads, gaps = Nets(abilities, 2), threading.Event(), [0, 0], []

    def read(k):
        while not over.is_set():
            nets.writing(picture, 0.6, longest=1280)
            reads[k] += 1
    nets.writing(picture, 0.6, longest=1280)
    house = apart._houses[False]
    if house._child is not None:
        import ctypes
        kernel = ctypes.WinDLL("kernel32")
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.GetPriorityClass.argtypes = [ctypes.c_void_p]
        print("STALLS its class", hex(kernel.GetPriorityClass(kernel.OpenProcess(0x1000, False, house._child.pid))), flush=True)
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
    nets.rest(0)
    time.sleep(3)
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
        for way in ("apart", "low", "lower", "level"):
            one(way, abilities, picture, 20)
