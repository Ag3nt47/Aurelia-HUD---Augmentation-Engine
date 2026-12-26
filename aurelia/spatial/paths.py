"""Where Aurelia keeps what it writes for itself and for the apps that plug into it."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Optional

BUS_FILE = "scene-bus.json"
#: The folders that may grow large.
STORED = ("voice", "eyes", "record", "knowledge", "abilities")


def data_dir() -> Path:
    """Aurelia's own folder for this user. ``AURELIA_HOME`` moves it (tests, portable installs)."""
    override = os.environ.get("AURELIA_HOME")
    if override:
        return Path(override)
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Aurelia"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Aurelia"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "aurelia"


def store_dir() -> Path:
    """Where large things go: models, picture databases, the flight record. The person can put it on another
    drive. While that drive is missing, Aurelia's own folder serves."""
    told = os.environ.get("AURELIA_STORE")
    if not told:
        try:
            told = json.loads((data_dir() / "store.json").read_text(encoding="utf-8")).get("folder")
        except (OSError, ValueError, AttributeError):
            told = None
    if told:
        try:
            Path(told).mkdir(parents=True, exist_ok=True)
            return Path(told)
        except OSError:
            pass
    return data_dir()


def set_store(folder: str) -> Path:
    """Large things go here from now on, and what is already there is moved along. Raises OSError when it cannot be written."""
    import shutil
    before, target = store_dir(), Path(folder).expanduser()
    target.mkdir(parents=True, exist_ok=True)
    probe = target / ".aurelia"
    probe.write_text("", encoding="utf-8")
    probe.unlink()
    if before.resolve() != target.resolve():
        for name in STORED:
            if (before / name).exists() and not (target / name).exists():
                shutil.move(str(before / name), str(target / name))
    data_dir().mkdir(parents=True, exist_ok=True)
    (data_dir() / "store.json").write_text(json.dumps({"folder": str(target)}), encoding="utf-8")
    return target


def write_bus_file(url: str, token: str) -> Path:
    """Says where the scene bus is and what to greet it with, readable by this user only.

    An app that wants to plug in reads this file: being able to read it is what shows the app
    runs as the same person. The token is new every time the bus starts.
    """
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / BUS_FILE
    staged = folder / f".{BUS_FILE}.{os.getpid()}"
    body = json.dumps({"protocol": "aurelia.scene/1", "url": url, "token": token, "pid": os.getpid()})
    # Created with its final permissions, so it is never readable by others for a moment.
    handle = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(handle, body.encode("utf-8"))
    finally:
        os.close(handle)
    os.replace(staged, target)
    return target


def read_bus_file() -> Optional[dict]:
    """The running bus's address and token, or None when no bus has said where it is."""
    try:
        found = json.loads((data_dir() / BUS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(found, dict) or not isinstance(found.get("url"), str) or not isinstance(found.get("token"), str):
        return None
    return found


def remove_bus_file(token: str) -> None:
    """Takes the file away when the bus that wrote it stops. A newer bus's file is left alone."""
    found = read_bus_file()
    if found and found.get("token") == token:
        try:
            (data_dir() / BUS_FILE).unlink()
        except OSError:
            pass
