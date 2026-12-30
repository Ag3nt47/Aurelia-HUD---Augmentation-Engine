"""What Docker runs, read with its own commands that only list. Ending one is not done here: that goes through the operator."""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from typing import Callable, Optional

from .sentinel import _run

#: What may stand in a command. Anything else a container is called is shown, and not offered for anything.
PLAIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,50}")


@dataclass(frozen=True)
class Container:
    name: str
    image: str
    running: bool
    status: str
    memory: str = ""

    @property
    def held(self) -> float:
        """Bytes, from "1.2GiB / 7.6GiB"."""
        found = re.match(r"([\d.]+)\s*([KMGT]?)i?B", self.memory)
        return float(found.group(1)) * 1024 ** " KMGT".index(found.group(2) or " ") if found else 0.0


def there() -> bool:
    return shutil.which("docker") is not None


def read(run: Callable[..., tuple[int, str]] = _run) -> Optional[list[Container]]:
    """All of them, those that hold the most first. None: Docker does not answer. Takes a few seconds: only on a thread."""
    code, listed = run(["docker", "ps", "--all", "--no-trunc", "--format", "{{.Names}}\t{{.Image}}\t{{.State}}\t{{.Status}}"], 10.0)
    if code != 0:
        return None
    code, held = run(["docker", "stats", "--no-stream", "--format", "{{.Name}}\t{{.MemUsage}}"], 15.0)
    memory = dict(line.split("\t")[:2] for line in held.splitlines() if "\t" in line) if code == 0 else {}
    out = []
    for line in listed.splitlines():
        parts = line.split("\t")
        if len(parts) == 4:
            out.append(Container(parts[0][:80], parts[1][:120], parts[2] == "running", parts[3][:60], memory.get(parts[0], "")[:40]))
    return sorted(out, key=lambda one: (-one.running, -one.held, one.name))
