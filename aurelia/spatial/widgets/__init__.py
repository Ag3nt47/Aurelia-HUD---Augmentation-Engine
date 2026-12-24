"""The windows a scene can open. One view per component of the contract."""

from __future__ import annotations

from typing import Any

from ..schema import WindowSpec
from .action_deck import ActionDeckView
from .base_frame import BaseFrame, SceneContent
from .chart_diff import ChartDiffView
from .entity_card import EntityCardView
from .image_canvas import ImageCanvasView
from .map_pin import MapPinView
from .split_diff import SplitDiffView
from .timeline import TimelineView

VIEWS: dict[str, type[SceneContent]] = {
    "chart_diff": ChartDiffView,
    "split_diff": SplitDiffView,
    "entity_card": EntityCardView,
    "timeline": TimelineView,
    "map_pin": MapPinView,
    "image_canvas": ImageCanvasView,
    "action_deck": ActionDeckView,
}


def build(spec: WindowSpec, tokens: dict[str, Any], provider: str = "") -> BaseFrame:
    """A window for one spec. The spec has already passed ``schema.accept``."""
    content = VIEWS[spec.component](spec.data(), tokens, spec.severity)
    return BaseFrame(spec, content, tokens, provider)


__all__ = ["BaseFrame", "SceneContent", "VIEWS", "build"]
