"""Her networks on the graphics card, on Windows, through DirectML: any card of the last years, a GTX 1060 among them.

What runs them is a second build of the same library, so it is fetched when it is worth it and used from the next start on.
Every network is tried on a real picture first, on the card and on the processor. It stays on the card only where that is
quicker and sees the same. A driver can take the whole program down: after two tries that never ended no other is made.
"""

from __future__ import annotations

import json
import logging
import platform
import shutil
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np

log = logging.getLogger("aurelia.mind")
WHEEL, LIBRARY, TRYING, KNOWN = "card.whl", "lib", "trying", "card.json"
UNENDED = 2                     # so many tries that never ended, and the card is left alone
ENOUGH_MB = 2500                # of video memory, for a card to be worth it unasked
_AT = "https://files.pythonhosted.org/packages/"
_BUILDS = {
    (3, 11): ("be/90/99566dc6398028e7691a5b12720fd85f757a0901818b84599d28abb3f085/onnxruntime_directml-1.24.4-cp311-cp311-win_amd64.whl", 25106000, "96642a787e5a6f33bf043521c0f06eb1eb663f6b830e5862a2026d03f9c90543"),
    (3, 12): ("88/ea/33814eb0ec96775eda4c1d30b0d86e91d7d2cd0d84c66d3915aef0e06fa3/onnxruntime_directml-1.24.4-cp312-cp312-win_amd64.whl", 25111930, "f2ecb68b7b7b259d2ef3112ae760149f9b5a1e7c0fbb73d539da6250a648a614"),
    (3, 13): ("60/53/2bd2696fac19cf8ca55496a0bcfe431f3aff9579eabbb0e231dc238acf6f/onnxruntime_directml-1.24.4-cp313-cp313-win_amd64.whl", 25112253, "2f1031cb2281e5b27cca9efe0b9399317c7286e4d226f7a79d4ab79bbd94d19e"),
    (3, 14): ("b7/04/816932a3ade867a687e406716ca76e0774c6b921545b45818e3ebfcc54ce/onnxruntime_directml-1.24.4-cp314-cp314-win_amd64.whl", 25571098, "51d86bb949488e572b00422f344990a4a81d982416d73b6c0e4ced2bcd423d19"),
}


def files(system: str = sys.platform, machine: str = platform.machine(), version: tuple[int, ...] = tuple(sys.version_info[:2])) -> dict[str, tuple[str, int, str]]:
    """What to fetch on this computer. Nothing where there is no such build."""
    build = _BUILDS.get(version[:2]) if system == "win32" and machine.upper() in ("AMD64", "X86_64") else None      # type: ignore[call-overload]
    return {WHEEL: (_AT + build[0], *build[1:])} if build else {}


FILES = files()
_lock = threading.RLock()
_folder: Optional[Path] = None          # set once the library for the card is in use


def _read(folder: Path) -> dict[str, Any]:
    try:
        known = json.loads((folder / KNOWN).read_text(encoding="utf-8"))
        return known if isinstance(known, dict) else {}
    except (OSError, ValueError):
        return {}


def _note(folder: Path, **what: Any) -> None:
    with _lock:
        known = _read(folder)
        known.update(what)
        try:
            (folder / KNOWN).write_text(json.dumps(known), encoding="utf-8")
        except OSError as error:
            log.warning("What was learned about the graphics card could not be kept: %s", error)


def prepare(folder: Path, wanted: Optional[dict[str, tuple[str, int, str]]] = None) -> bool:
    """Before anything loads the library: from now on it is the build that knows the card, if that was fetched."""
    global _folder
    wanted = FILES if wanted is None else wanted
    if not wanted or "onnxruntime" in sys.modules:
        return False
    wheel = folder / WHEEL
    try:
        if not wheel.is_file() or wheel.stat().st_size != wanted[WHEEL][1]:
            shutil.rmtree(folder / LIBRARY, ignore_errors=True)         # it was taken away
            return False
        if (folder / TRYING).exists():          # the last try never ended: it took her down, or she was closed in the middle of it
            (folder / TRYING).unlink()
            _note(folder, unended=int(_read(folder).get("unended", 0)) + 1)
        if int(_read(folder).get("unended", 0)) >= UNENDED:
            log.warning("The graphics card is left alone: %d tries with it never ended", UNENDED)
            return False
        library = folder / LIBRARY
        if not (library / "whole").is_file():
            with zipfile.ZipFile(wheel) as packed:
                packed.extractall(library)
            (library / "whole").touch()
    except (OSError, zipfile.BadZipFile) as error:
        log.warning("The library for the graphics card could not be laid out: %s", error)
        return False
    sys.path.insert(0, str(library))
    _folder = folder
    return True


def same(a: list[Any], b: list[Any]) -> bool:
    """Whether two answers are one. A card rounds differently, and what is about as sure may change places."""
    for one, other in zip(a, b):
        one, other = np.sort(np.asarray(one, np.float64), axis=None), np.sort(np.asarray(other, np.float64), axis=None)
        if one.shape != other.shape or not np.isfinite(other).all():
            return False
        if one.size and float(np.abs(one - other).mean()) > 0.01 * max(1e-6, float(np.ptp(one))):
            return False
    return len(a) == len(b)


class OnCard:
    """A network that runs on the card once it has shown that it can, and on the processor otherwise."""

    def __init__(self, name: str, folder: Path, on_card: Callable[[], Any], on_processor: Callable[[], Any]) -> None:
        self.name, self._where, self._make = name, folder, on_processor
        self._lock = threading.Lock()           # the card takes one question at a time from each network
        self._processor: Optional[Any] = None
        self._tried = _read(folder).get(name) == "card"
        self._card: Optional[Any] = None
        try:
            with self._risk():
                self._card = on_card()
            if self._card.get_providers()[0] != "DmlExecutionProvider":         # it falls back by itself where there is no card
                self._card = None
        except Exception as error:              # whatever the driver says
            self._leave(f"it could not be loaded there: {error}")
        if self._card is None:
            self._processor = on_processor()

    def _risk(self) -> "_Risk":
        return _Risk(self._where / TRYING)

    def _leave(self, why: str) -> None:
        log.info("%s stays on the processor: %s", self.name, str(why)[:200])
        self._card = None
        _note(self._where, **{self.name: "processor"})

    def _by_processor(self) -> Any:
        if self._processor is None:
            self._processor = self._make()
        return self._processor

    def get_inputs(self) -> Any:
        return (self._card or self._by_processor()).get_inputs()

    def run(self, wanted: Optional[list[str]], given: dict[str, Any]) -> list[Any]:
        if self._card is None:
            return self._by_processor().run(wanted, given)
        with self._lock:
            if self._card is None:
                return self._by_processor().run(wanted, given)
            try:
                if self._tried:
                    return self._card.run(wanted, given)
                return self._try(wanted, given)
            except Exception as error:
                self._leave(f"it failed there: {error}")
        return self._by_processor().run(wanted, given)

    def _try(self, wanted: Optional[list[str]], given: dict[str, Any]) -> list[Any]:
        with self._risk():
            self._card.run(wanted, given)               # the first one also makes ready, and takes long        # type: ignore[union-attr]
            began = time.perf_counter()
            seen = self._card.run(wanted, given)        # type: ignore[union-attr]
            card = time.perf_counter() - began
        began = time.perf_counter()
        known = self._by_processor().run(wanted, given)
        processor = time.perf_counter() - began
        if not same(known, seen):
            self._leave("it sees something else there")
        elif card >= processor:
            self._leave(f"{1000 * card:.0f} ms there and {1000 * processor:.0f} ms here")
        else:
            log.info("%s runs on the graphics card: %.0f ms, and %.0f ms on the processor", self.name, 1000 * card, 1000 * processor)
            self._tried, self._processor = True, None
            _note(self._where, **{self.name: "card"})
        return known


class _Risk:
    """While this file is there, a try is going on. Several may go on at once."""

    _going = 0

    def __init__(self, path: Path) -> None:
        self.path = path

    def __enter__(self) -> None:
        with _lock:
            _Risk._going += 1
            try:
                self.path.touch()
            except OSError:
                pass

    def __exit__(self, *_: Any) -> None:
        with _lock:
            _Risk._going -= 1
            if not _Risk._going:
                self.path.unlink(missing_ok=True)


def session(path: Path, on_processor: Callable[[], Any]) -> Any:
    """The network in that file: on the card where that is ready and better, else as ``on_processor`` makes it."""
    if _folder is None:
        return on_processor()
    import onnxruntime
    if "DmlExecutionProvider" not in onnxruntime.get_available_providers() or _read(_folder).get(path.name) == "processor":
        return on_processor()

    def on_card() -> Any:
        options = onnxruntime.SessionOptions()
        options.enable_mem_pattern = False                      # DirectML asks for both of these
        options.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL
        options.log_severity_level = 4
        return onnxruntime.InferenceSession(str(path), options, providers=["DmlExecutionProvider", "CPUExecutionProvider"])
    return OnCard(path.name, _folder, on_card, on_processor)


def worth_it() -> bool:
    """Whether this computer has a card that would help. Asks the driver, which takes a moment."""
    from ..sense.profile import video_memory_mb
    return bool(FILES) and _folder is None and (video_memory_mb() or 0) >= ENOUGH_MB
