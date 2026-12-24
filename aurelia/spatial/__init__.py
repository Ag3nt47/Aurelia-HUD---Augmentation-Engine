"""Storyline scenes: linked windows the HUD opens, cross-references and narrates.

``schema`` is the contract, ``wire_bus`` the local socket providers plug into, and the rest is
the HUD's side: the scene manager, the leader-line overlay, the windows and the briefing.
Nothing here imports Qt until a HUD is actually started, so a provider can use ``schema``,
``storyteller`` and ``emit`` with no display.
"""

from .schema import PROTOCOL, SceneError, accept

__all__ = ["PROTOCOL", "SceneError", "accept"]
