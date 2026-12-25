"""The windows a scene can open. One view per component of the contract."""

from __future__ import annotations

from typing import Any

from ..schema import WindowSpec
from .action_deck import ActionDeckView
from .approval import ApprovalView
from .base_frame import BaseFrame, SceneContent
from .chart import ChartView
from .chart_diff import ChartDiffView
from .diff import DiffView
from .entity_card import EntityCardView
from .form import FormView
from .image_canvas import ImageCanvasView
from .kanban import KanbanView
from .map_pin import MapPinView
from .matrix import MatrixView
from .poll import PollView
from .schedule import ScheduleView
from .split_diff import SplitDiffView
from .stats import StatsView
from .steps import StepsView
from .table import TableView
from .timeline import TimelineView
from .tree import TreeView

VIEWS: dict[str, type[SceneContent]] = {
    "chart_diff": ChartDiffView,
    "split_diff": SplitDiffView,
    "entity_card": EntityCardView,
    "timeline": TimelineView,
    "map_pin": MapPinView,
    "image_canvas": ImageCanvasView,
    "action_deck": ActionDeckView,
    # The cards.
    "chart": ChartView,
    "table": TableView,
    "stats": StatsView,
    "steps": StepsView,
    "kanban": KanbanView,
    "tree": TreeView,
    "matrix": MatrixView,
    "poll": PollView,
    "form": FormView,
    "diff": DiffView,
    "approval": ApprovalView,
    "schedule": ScheduleView,
}


def build(spec: WindowSpec, tokens: dict[str, Any], provider: str = "") -> BaseFrame:
    """A window for one spec. The spec has already passed ``schema.accept``."""
    content = VIEWS[spec.component](spec.data(), tokens, spec.severity)
    return BaseFrame(spec, content, tokens, provider)


__all__ = ["BaseFrame", "SceneContent", "VIEWS", "build"]
