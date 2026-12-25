"""Consilium's cards as scenes: one card is one window.

Consilium's AIs draw "cards" in its chat: a chart, a table, a form, an approval. Aurelia has a
component for each kind, so a card is a storyline of one window, and on the HUD it can do what
a card in a chat cannot: be linked to another card, follow a focus, be pointed at by a briefing,
fold into the dock, and be updated where it stands.

``scene_from_card`` takes a card exactly as Consilium's own checker emits it (``parseWidget`` in
its ``src/genui.mjs``) and returns the SCENE_SPAWN for it. Nothing is cut, rounded or guessed on
the way: a payload here has the fields the card's ``data`` has. The table below is the whole
translation, so the same few lines can be written in any language.

    card field        scene field
    id                windows[0].id
    version           windows[0].version      (comes back in USER_ACTION)
    title             windows[0].title
    type              windows[0].component    (see COMPONENT_OF; "timeline" is "schedule")
    data              windows[0].payload      (see RENAMED; a chart's series are regrouped)
    state             ready, partial: severity "info"; stale: severity "neutral";
                      loading, error: no window, one line of hypothesis
    run               briefing.sources[0].label
    theme             not carried: the HUD draws every window from its own theme
"""

from __future__ import annotations

from typing import Any, Mapping

from .schema import accept

#: The component that holds each kind of card.
COMPONENT_OF = {
    "chart": "chart", "table": "table", "stats": "stats", "steps": "steps", "kanban": "kanban", "tree": "tree",
    "matrix": "matrix", "poll": "poll", "form": "form", "diff": "diff", "approval": "approval",
    # Aurelia already had a ``timeline`` (events down a rail), so Consilium's dated plan is a ``schedule``.
    "timeline": "schedule",
    # One place on a map is one pin.
    "map": "map_pin",
}

#: Kinds of card that have no component, and why.
NOT_CARRIED = {
    "diagram": "A diagram card is Mermaid source, and the HUD has no web engine to draw Mermaid with.",
    "model": "A 3D model card is not carried yet: the HUD has no view for one.",
    "dashboard": "A dashboard arranges other cards and holds no data of its own: show each of its cards on the HUD by itself.",
}

#: Consilium's checker hands back four fields under another name than the one they are written with.
RENAMED = {
    "chart": {"xLabel": "x_label", "yLabel": "y_label"},
    "approval": {"blastRadius": "blast_radius"},
    "form": {"submit": "submit_label"},
}

#: How much an approval asks for, as the window's severity.
SEVERITY_OF_RISK = {"low": "info", "medium": "warning", "high": "critical"}


class CardError(ValueError):
    """A card that cannot be shown as a scene, with a sentence a person can read."""


def _chart(data: Mapping[str, Any]) -> dict[str, Any]:
    """The checker turns every series into ``{x, y}`` points; a payload keeps them as they are written."""
    payload = {key: value for key, value in data.items() if key != "series"}
    by_category = data.get("categories") is not None
    payload["series"] = [
        {"name": series["name"], "values": [point["y"] for point in series["points"]]} if by_category
        else {"name": series["name"], "points": [[point["x"], point["y"]] for point in series["points"]]}
        for series in data["series"]
    ]
    return payload


def _map(data: Mapping[str, Any], title: str) -> dict[str, Any]:
    # ``zoom`` has no counterpart: map_pin loads no tiles and frames its pins by itself.
    return {"pins": [{"id": "place", "label": data.get("label") or title, "lat": data["latitude"], "lon": data["longitude"]}]}


def payload_from_card(kind: str, data: Mapping[str, Any], title: str = "") -> dict[str, Any]:
    """A card's ``data`` as the payload of its component."""
    if kind == "map":
        return _map(data, title)
    renamed = RENAMED.get(kind, {})
    payload = {renamed.get(key, key): value for key, value in (_chart(data) if kind == "chart" else data).items()}
    return payload


def scene_from_card(card: Mapping[str, Any], *, storyline_id: str) -> dict[str, Any]:
    """The SCENE_SPAWN that shows one Consilium card.

    ``card`` is what ``parseWidget`` returns as ``widget``: ``id``, ``version``, ``type``,
    ``title``, ``state`` and ``data``, and where present ``run`` and ``message``. Sending a later
    version of the card under the same ``storyline_id`` updates its window in place.

    Raises ``CardError`` for a kind of card that is not carried, or one that is not a card at
    all, and ``schema.SceneError`` when the scene contract refuses what the card holds (it is
    stricter than Consilium in a few places; the contract's README lists them).
    """
    if not isinstance(card, Mapping):
        raise CardError("A card is one JSON object.")
    kind, title, state = card.get("type"), card.get("title"), card.get("state")
    if kind in NOT_CARRIED:
        raise CardError(NOT_CARRIED[kind])
    if kind not in COMPONENT_OF:
        raise CardError(f"\"{kind}\" is not a kind of card the HUD knows.")
    if not isinstance(title, str) or not title or not isinstance(card.get("id"), str):
        raise CardError("A card needs an id and a title.")
    scene: dict[str, Any] = {"type": "SCENE_SPAWN", "storyline_id": storyline_id}
    data = card.get("data")
    if state in ("loading", "error") or not isinstance(data, Mapping):
        # Nothing to draw yet, or the card says it failed: one line, as a storyline that is
        # still a hypothesis is shown. A window that is already open stays as it was.
        if state == "error":
            line = f"{title}: {card.get('message') or 'the card reported that it failed.'}"
        elif state == "loading":
            scene["phase"] = "TRIAGE"
            line = f"{title}: loading."
        else:
            raise CardError("A card that is ready needs its data.")
        scene["hypothesis"] = line[:240]
    else:
        try:
            payload = payload_from_card(kind, data, title)
        except (KeyError, TypeError) as error:
            raise CardError(f"The {kind} card is not in the shape Consilium's checker emits: {error!r}.") from None
        severity = "neutral" if state == "stale" else SEVERITY_OF_RISK.get(data.get("risk"), "info") if kind == "approval" else "info"
        window: dict[str, Any] = {"id": card["id"], "component": COMPONENT_OF[kind], "title": title, "severity": severity}
        if isinstance(card.get("version"), int):
            window["version"] = card["version"]
        window["payload"] = payload
        # A card is put on the HUD to be looked at: it stays until it is closed.
        scene["ttl_seconds"] = None
        scene["windows"] = [window]
    if card.get("run"):
        scene["briefing"] = {"sources": [{"label": card["run"]}]}
    accept(scene)  # raises SceneError with the reason when the contract refuses it
    return scene
