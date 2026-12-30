"""How the computer is doing: processor, memory, graphics card, battery, disk. Measured, never guessed:
what cannot be read is simply not there."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Optional

log = logging.getLogger("aurelia.hud")


class Vitals:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last: dict[str, float] = {}
        self._at = -1e9
        self._card: Any = None
        self._no_card = False
        try:
            import psutil
            psutil.cpu_percent(None)     # the first reading only sets the start
            self._system: Any = psutil
        except ImportError:
            self._system = None

    def read(self, fresh_s: float = 1.0) -> dict[str, float]:
        """In percent: ``cpu``, ``memory``, ``gpu``, ``vram``, ``battery``; ``charging`` is 1 or 0, ``heat`` the graphics card's degrees."""
        with self._lock:
            if time.monotonic() - self._at < fresh_s:
                return dict(self._last)
            self._at = time.monotonic()
            found: dict[str, float] = {}
            if self._system is not None:
                found["cpu"] = self._system.cpu_percent(None)
                found["memory"] = self._system.virtual_memory().percent
                try:
                    battery = self._system.sensors_battery()
                except Exception:
                    battery = None
                if battery is not None:
                    found["battery"], found["charging"] = float(battery.percent), float(bool(battery.power_plugged))
            card = self._graphics()
            if card is not None:
                found |= card
            self._last = found
            return dict(found)

    def _graphics(self) -> Optional[dict[str, float]]:
        if self._no_card:
            return None
        try:
            import pynvml
            if self._card is None:
                pynvml.nvmlInit()
                self._card = pynvml.nvmlDeviceGetHandleByIndex(0)
            memory = pynvml.nvmlDeviceGetMemoryInfo(self._card)
            try:
                heat = {"heat": float(pynvml.nvmlDeviceGetTemperature(self._card, pynvml.NVML_TEMPERATURE_GPU))}
            except Exception:
                heat = {}
            return {**heat, "gpu": float(pynvml.nvmlDeviceGetUtilizationRates(self._card).gpu), "vram": 100.0 * memory.used / max(1, memory.total)}
        except Exception as error:  # no NVIDIA card, or no driver for it
            log.debug("The graphics card is not read: %s", error)
            self._no_card = True
            return None

    def on_card(self) -> list[tuple[int, Optional[int]]]:
        """The processes on the graphics card and the bytes each holds there; None for those where the driver does not say, as on most Windows."""
        if self._card is None:
            return []
        import pynvml
        found: dict[int, Optional[int]] = {}
        for ask in (pynvml.nvmlDeviceGetGraphicsRunningProcesses, pynvml.nvmlDeviceGetComputeRunningProcesses):
            try:
                found |= {one.pid: one.usedGpuMemory for one in ask(self._card)}
            except Exception as error:
                log.debug("The programs on the graphics card are not read: %s", error)
        return list(found.items())
