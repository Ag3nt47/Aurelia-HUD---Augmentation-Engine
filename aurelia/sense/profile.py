"""How hard Aurelia may work this computer.

Every profile has every feature. What changes is how often the screen is looked at, how big a
piece of it, and which local models are asked for. The floor is a GTX 1060 gaming laptop: 3 or
6 GB of video memory that a game or an editor also wants, four cores and 8 to 16 GB of memory.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Profile:
    name: str
    #: Reticle movement per second. Only small windows move, so this is cheap.
    pointer_hz: int
    #: How often the thing under the pointer is worked out while the pointer moves.
    sense_hz: int
    #: How often the window under the reticle is compared with how it was, from a tiny copy of it.
    glance_hz: float
    #: The piece of screen around the pointer that is read for shapes and words, in pixels.
    patch: tuple[int, int]
    #: The longest side of a screenshot handed to a model.
    look_px: int
    #: Threads the image code may use. Left low so that a game keeps its cores.
    threads: int
    chat_model: str
    vision_model: str
    hearing_model: str
    #: How much conversation a local model is given, in tokens. Memory grows with it.
    context_tokens: int
    #: Rings trailing behind the reticle when it moves.
    ghosts: int


PROFILES: dict[str, Profile] = {
    # 3 GB cards, or no usable card at all.
    "lite": Profile("lite", 60, 10, 1.0, (420, 260), 1024, 1, "qwen3:1.7b", "moondream", "tiny.en", 4096, 6),
    # GTX 1060 6 GB and the like: a 4B model at 4 bits fits with room for the desktop.
    "balanced": Profile("balanced", 60, 15, 2.0, (560, 340), 1280, 2, "qwen3:4b", "qwen2.5vl:3b", "base.en", 8192, 7),
    "full": Profile("full", 120, 30, 4.0, (800, 480), 1568, 4, "qwen3:8b", "qwen2.5vl:7b", "small.en", 16384, 8),
}


def burst_threads(profile: Profile, cores: Optional[int] = None) -> int:
    """Threads for work that takes a moment and is waited for: a look at a picture. Up to twice what the profile
    gives to work that never stops, and one core is always left alone. Measured on four cores with the balanced
    profile: a look takes 192 ms with three threads where it takes 266 ms with two."""
    cores = cores or os.cpu_count() or 2
    return max(profile.threads, min(cores - 1, 2 * profile.threads))


def video_memory_mb() -> Optional[int]:
    """The largest NVIDIA card's memory, or None when that cannot be found out."""
    tool = shutil.which("nvidia-smi")
    if not tool:
        return None
    try:
        out = subprocess.run([tool, "--query-gpu=memory.total", "--format=csv,noheader,nounits"], capture_output=True,
                             text=True, timeout=4, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return max((int(line) for line in out.split() if line.strip().isdigit()), default=None)
    except (OSError, subprocess.SubprocessError):
        return None


def choose(video_mb: Optional[int], cores: int) -> str:
    """Which profile suits a computer. Unknown hardware gets the middle one, never the top."""
    if cores <= 2 or (video_mb is not None and video_mb < 5000):
        return "lite"
    if video_mb is not None and video_mb >= 10000 and cores >= 8:
        return "full"
    return "balanced" if video_mb is not None or cores >= 4 else "lite"


def pick(name: str = "auto") -> Profile:
    wanted = os.environ.get("AURELIA_PROFILE", "auto") if name == "auto" else name
    if wanted == "auto":
        wanted = choose(video_memory_mb(), os.cpu_count() or 2)
    if wanted not in PROFILES:
        raise ValueError(f"The profile is one of auto, {', '.join(PROFILES)}.")
    return PROFILES[wanted]
