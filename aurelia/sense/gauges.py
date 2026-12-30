"""One figure that keeps moving, by its name: the processor, the memory, the graphics card, the battery, the disk, the
network, or what one program takes of the processor or the memory. Read when asked and never by itself."""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional

RESCAN_S = 30.0             # how often it looks which processes a program has: that is the dear part
MOST_KEPT = 4               # programs whose processes are kept between two readings

#: name -> (what it is called on a window, its unit)
SOURCES = {"cpu": ("Processor", "%"), "memory": ("Memory", "%"), "gpu": ("Graphics card", "%"), "vram": ("Graphics memory", "%"), "heat": ("Graphics card heat", "°C"),
           "battery": ("Battery", "%"), "disk": ("Disk in use", "%"), "network": ("Coming in", "MB/s")}
_CALLED = {"cpu": "cpu", "processor": "cpu", "cpu load": "cpu", "memory": "memory", "ram": "memory", "gpu": "gpu", "graphics card": "gpu", "graphics": "gpu", "video card": "gpu", "vram": "vram", "graphics memory": "vram", "gpu memory": "vram",
           "video memory": "vram", "heat": "heat", "temperature": "heat", "gpu temperature": "heat", "graphics card temperature": "heat", "gpu heat": "heat", "battery": "battery", "disk": "disk", "disk space": "disk", "drive": "disk",
           "network": "network", "internet": "network", "download speed": "network", "network speed": "network"}
_NAMES = "|".join(sorted(map(re.escape, _CALLED), key=len, reverse=True))


@dataclass(frozen=True)
class Reading:
    value: float
    unit: str
    percent: Optional[float] = None


def source_of(text: str) -> str:
    """"cpu", "the memory of chrome", "process:blender:cpu": as this file names it. "" for none it knows."""
    said = " ".join(str(text or "").strip().strip(".!?").split())
    if found := re.fullmatch(r"(?:process|proc|app|program)[: ]+(.+?)(?:[:. ](cpu|memory|ram))?", said, re.IGNORECASE):
        return f"process:{found[1].strip().lower()}:{'memory' if (found[2] or '').lower() in ('memory', 'ram') else 'cpu'}"
    low = re.sub(r"^(?:the|my|live) ", "", said.lower())
    low = re.sub(r" (?:usage|load|use|level|percentage|percent)$", "", low)
    if low in _CALLED:
        return _CALLED[low]
    if found := re.fullmatch(r"(cpu|processor|memory|ram)(?: usage| load| use)? (?:of|for|by|used by|taken by) (.+)", low):
        return f"process:{found[2]}:{'memory' if found[1] in ('memory', 'ram') else 'cpu'}"
    return ""


def called(source: str) -> str:
    """What its window is called."""
    if source.startswith("process:"):
        name, what = source[8:].rsplit(":", 1)
        return f"{name.capitalize()} {'memory' if what == 'memory' else 'processor'}"
    return SOURCES[source][0]


class Gauges:
    """``vitals`` has what the HUD measures anyway (``hud.vitals.Vitals.read``)."""

    def __init__(self, vitals: Any, system: Any = None) -> None:
        self._vitals = vitals
        self._lock = threading.Lock()
        self._kept: dict[str, tuple[float, list]] = {}      # program -> (when it was looked up, its processes)
        self._net: Optional[tuple[float, float]] = None
        if system is None:
            try:
                import psutil as system
            except ImportError:
                system = None
        self._system = system

    def read(self, source: str) -> Optional[Reading]:
        """None when there is no such thing here just now: no battery, no such program running."""
        with self._lock:
            if source.startswith("process:"):
                name, what = source[8:].rsplit(":", 1)
                return self._program(name, what)
            if source == "disk":
                try:
                    share = float(self._system.disk_usage("C:\\" if getattr(self._system, "WINDOWS", False) else "/").percent)
                except (AttributeError, OSError):
                    return None
                return Reading(round(share, 1), "%", share)
            if source == "network":
                return self._network()
            value = self._vitals.read(1.0).get(source)
        if value is None:
            return None
        unit = SOURCES[source][1]
        return Reading(round(float(value)), unit, max(0.0, min(100.0, float(value))) if unit == "%" else None)

    def why_not(self, source: str) -> str:
        if self._system is None:
            return "The package psutil is not here, so I cannot measure that."
        if source.startswith("process:"):
            return f"{source[8:].rsplit(':', 1)[0]} is not running."
        return f"This computer does not tell me about its {SOURCES[source][0].lower()}."

    def _network(self) -> Optional[Reading]:
        try:
            now, got = time.monotonic(), float(self._system.net_io_counters().bytes_recv)
        except (AttributeError, OSError):
            return None
        before, self._net = self._net, (now, got)
        if before is None or now - before[0] < 0.2:
            return Reading(0.0, "MB/s")
        return Reading(round(max(0.0, got - before[1]) / (now - before[0]) / 1e6, 2), "MB/s")

    def _program(self, name: str, what: str) -> Optional[Reading]:
        if self._system is None:
            return None
        now = time.monotonic()
        at, processes = self._kept.pop(name, (-1e9, []))
        if now - at > RESCAN_S or not processes:
            old = {one.pid: one for one in processes}           # kept: the processor's share is measured from one reading to the next
            processes = [old.get(one.pid, one) for one in self._system.process_iter(["name"]) if _same(name, (one.info or {}).get("name") or "")]
            at = now
        self._kept[name] = (at, processes)
        while len(self._kept) > MOST_KEPT:
            del self._kept[next(iter(self._kept))]
        total, there = 0.0, []
        for one in processes:
            try:
                total += one.memory_info().rss / 1e6 if what == "memory" else one.cpu_percent(None)
                there.append(one)
            except Exception:                   # it has ended, or is not ours to ask
                continue
        self._kept[name] = (at, there)
        if not there:
            return None
        if what == "memory":
            return Reading(round(total), "MB")
        share = min(100.0, total / max(1, self._system.cpu_count() or 1))       # of the whole processor, as the task manager tells it
        return Reading(round(share, 1), "%", share)


def _same(asked: str, name: str) -> bool:
    bare = re.sub(r"\.exe$", "", name.lower())
    return bare == asked or bare.replace("-", " ") == asked or bare.startswith(asked + "-") or bare.startswith(asked + " ")
