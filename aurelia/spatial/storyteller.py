"""Builds a linked scene from plain results, for a provider written in Python.

    story = Story("deploy-4411", "Latency spike on the edge gateway")
    story.chart_diff("metric", "Latency", ["09:00", "09:05", "09:10"], [12, 14, 13], [13, 15, 48], unit="ms")
    story.timeline("events", "Related events", [{"id": "ev_1", "ts": "09:10", "label": "Deploy v2.4.1"}])
    story.auto_link()
    await emit.send([story.build()])

``build`` checks the result against the contract, so what it returns can always be sent.
"""

from __future__ import annotations

import itertools
import time
import base64
from typing import Any, Mapping, Optional, Sequence

from .schema import SceneError, accept, to_wire


_count = itertools.count(1)


def fresh() -> str:
    """The end of a story's id that no other story has. The clock alone will not do: on Windows it moves in steps of some 16 ms, and
    two windows opened within one step would be one."""
    return f"{time.monotonic_ns()}n{next(_count)}"


class Story:
    def __init__(self, storyline_id: str, title: str = "", *, phase: str = "CHAIN", ttl_seconds: Optional[int] = 300,
                 hypothesis: str = "") -> None:
        self._scene: dict[str, Any] = {"type": "SCENE_SPAWN", "storyline_id": storyline_id, "phase": phase,
                                       "ttl_seconds": ttl_seconds, "windows": [], "links": []}
        if title:
            self._scene["title"] = title
        if hypothesis:
            self._scene["hypothesis"] = hypothesis
        self._beats: list[dict[str, Any]] = []
        self._sources: list[dict[str, str]] = []

    @property
    def id(self) -> str:
        return self._scene["storyline_id"]

    def _window(self, window_id: str, component: str, title: str, payload: dict[str, Any], slot: str, severity: str) -> "Story":
        self._scene["windows"].append({"id": window_id, "component": component, "title": title, "slot": slot,
                                       "severity": severity, "payload": payload})
        return self

    def chart_diff(self, window_id: str, title: str, x_axis: Sequence[str], baseline: Sequence[Optional[float]],
                   current: Sequence[Optional[float]], *, baseline_label: str = "Before", current_label: str = "Now",
                   unit: str = "", threshold: Optional[float] = None, slot: str = "primary_left", severity: str = "info") -> "Story":
        payload: dict[str, Any] = {"x_axis": [str(x) for x in x_axis],
                                   "baseline": {"label": baseline_label, "values": list(baseline), "style": "ghost"},
                                   "current": {"label": current_label, "values": list(current), "style": "solid"}}
        if unit:
            payload["unit"] = unit
        if threshold is not None:
            payload["threshold"] = threshold
        return self._window(window_id, "chart_diff", title, payload, slot, severity)

    def split_diff(self, window_id: str, title: str, left_label: str, right_label: str, rows: Mapping[str, tuple[Any, Any]],
                   *, unit: str = "", slot: str = "secondary_right", severity: str = "info") -> "Story":
        """``rows`` maps a label to its ``(left, right)`` values; the label is also the key."""
        payload: dict[str, Any] = {"left_label": left_label, "right_label": right_label,
                                   "rows": [{"key": str(label), "label": str(label), "left": left, "right": right}
                                            for label, (left, right) in rows.items()]}
        if unit:
            payload["unit"] = unit
        return self._window(window_id, "split_diff", title, payload, slot, severity)

    def timeline(self, window_id: str, title: str, events: Sequence[Mapping[str, Any]], *, slot: str = "secondary_right",
                 severity: str = "info") -> "Story":
        return self._window(window_id, "timeline", title, {"events": [dict(event) for event in events]}, slot, severity)

    def entity(self, window_id: str, title: str, kind: str, name: str, fields: Optional[Mapping[str, Any]] = None, *,
               subtitle: str = "", tags: Sequence[str] = (), slot: str = "float_anchor", severity: str = "neutral", marks: Optional[Mapping[str, str]] = None) -> "Story":
        """``marks`` puts a small sign behind a label, such as the number of a footnote; ``tags`` can say what it stands for."""
        payload: dict[str, Any] = {"kind": kind, "name": name,
                                   "fields": [{"key": str(label), "label": f"{label} {marks[label]}" if marks and label in marks else str(label),
                                               "value": f"{value[:158].rstrip()}…" if isinstance(value, str) and len(value) > 160 else value} for label, value in (fields or {}).items()]}      # a row holds 160 letters: a long one is no reason to show nothing
        if subtitle:
            payload["subtitle"] = subtitle
        if tags:
            payload["tags"] = list(tags)
        return self._window(window_id, "entity_card", title, payload, slot, severity)

    def map(self, window_id: str, title: str, pins: Sequence[Mapping[str, Any]], *, region: str = "",
            slot: str = "float_anchor", severity: str = "info") -> "Story":
        payload: dict[str, Any] = {"pins": [dict(pin) for pin in pins]}
        if region:
            payload["region"] = region
        return self._window(window_id, "map_pin", title, payload, slot, severity)

    def image(self, window_id: str, title: str, alt: str, data: Optional[bytes] = None, *, kind: str = "png", caption: str = "",
              regions: Sequence[Mapping[str, Any]] = (), slot: str = "float_anchor", severity: str = "info") -> "Story":
        """``data`` is the image file's own bytes (PNG, JPEG or WebP). It is embedded, never linked."""
        payload: dict[str, Any] = {"alt": alt, "regions": [dict(region) for region in regions]}
        if data is not None:
            payload["image"] = f"data:image/{kind};base64,{base64.b64encode(data).decode('ascii')}"
        if caption:
            payload["caption"] = caption
        return self._window(window_id, "image_canvas", title, payload, slot, severity)

    def actions(self, window_id: str, title: str, actions: Mapping[str, str], *, prompt: str = "", primary: Optional[str] = None,
                slot: str = "bottom_strip", severity: str = "info") -> "Story":
        """``actions`` maps an id to its label. A click comes back as USER_ACTION; it runs nothing."""
        payload: dict[str, Any] = {"actions": [{"id": action_id, "label": label, **({"style": "primary"} if action_id == primary else {})}
                                               for action_id, label in actions.items()]}
        if prompt:
            payload["prompt"] = prompt
        return self._window(window_id, "action_deck", title, payload, slot, severity)

    def card(self, window_id: str, component: str, title: str, payload: Mapping[str, Any], *, slot: str = "float_anchor",
             severity: str = "info", version: Optional[int] = None) -> "Story":
        """A card: ``chart``, ``table``, ``stats``, ``steps``, ``kanban``, ``tree``, ``matrix``,
        ``poll``, ``form``, ``diff``, ``approval`` or ``schedule``, with the payload the contract
        gives for it. With a ``version``, an answer given in the card carries that number back."""
        self._window(window_id, component, title, dict(payload), slot, severity)
        if version is not None:
            self._scene["windows"][-1]["version"] = version
        return self

    def link(self, from_window: str, from_key: str, to_window: str, to_key: str = "*", relation: str = "CORRELATED") -> "Story":
        self._scene["links"].append({"from_window": from_window, "from_key": str(from_key), "to_window": to_window,
                                     "to_key": str(to_key), "relation": relation})
        return self

    def auto_link(self) -> "Story":
        """Ties together what plainly names the same thing: an event at a time that is a tick on
        a chart, and an event whose ``entity_ref`` is the name of an entity card. Identical keys
        in two windows need no link; the HUD matches those by itself."""
        windows = self._scene["windows"]
        known = {(link["from_window"], link["from_key"], link["to_window"], link["to_key"]) for link in self._scene["links"]}

        def add(a: str, a_key: str, b: str, b_key: str, relation: str) -> None:
            if (a, a_key, b, b_key) not in known and (b, b_key, a, a_key) not in known:
                known.add((a, a_key, b, b_key))
                self.link(a, a_key, b, b_key, relation)

        for timeline in (w for w in windows if w["component"] == "timeline"):
            for event in timeline["payload"]["events"]:
                for chart in (w for w in windows if w["component"] == "chart_diff"):
                    if event.get("ts") in chart["payload"]["x_axis"]:
                        add(chart["id"], event["ts"], timeline["id"], event["id"], "CORRELATED")
                for card in (w for w in windows if w["component"] == "entity_card"):
                    if event.get("entity_ref") and event["entity_ref"] == card["payload"]["name"]:
                        add(timeline["id"], event["id"], card["id"], "*", "SAME_ENTITY")
        return self

    def say(self, sentence: str, window: Optional[str] = None, focus_key: Optional[str] = None) -> "Story":
        """One beat of the briefing. With none, the HUD writes the briefing from the scene."""
        beat: dict[str, Any] = {"id": f"b{len(self._beats) + 1}", "say": sentence}
        if window:
            beat["window"] = window
        if focus_key is not None:
            beat["focus_key"] = str(focus_key)
        self._beats.append(beat)
        return self

    def source(self, label: str, at: Optional[str] = None) -> "Story":
        """Where the facts came from, shown under the briefing. ``at`` is an ISO 8601 time."""
        self._sources.append({"label": label, **({"at": at} if at else {})})
        return self

    def build(self) -> dict[str, Any]:
        """The SCENE_SPAWN message. Raises ``SceneError`` when it would be refused."""
        scene = dict(self._scene)
        if self._beats:
            scene["briefing"] = {"beats": self._beats, **({"sources": self._sources} if self._sources else {})}
        accepted = accept(scene)
        if accepted.dropped:
            raise SceneError(accepted.dropped[0])
        return to_wire(accepted.message)


def resolve(storyline_id: str, summary: str = "") -> dict[str, Any]:
    return {"type": "SCENE_RESOLVE", "storyline_id": storyline_id, "summary_badge": summary, "collapse_mode": "retract_to_pill"}
