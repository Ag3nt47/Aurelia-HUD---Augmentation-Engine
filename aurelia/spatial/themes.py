"""Theme tokens. A scene says what a thing means; these say what that looks like.

Every window, line and pill is drawn from one token dict, so the same scene can be shown in any
of them. A token file (JSON with the same keys) can replace or extend a built-in theme, which is
how a theme from the shared design bundle is applied without touching the drawing code.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# Aurelia's own visual language: obsidian panels, cyan for neutral locks, amber for what can be
# acted on, crimson for threats, chamfered corners and light scanlines.
AURELIA: dict[str, Any] = {
    "name": "aurelia",
    "panel": "#0a0e14db",
    "panel_header": "#0f1620f0",
    "backing": "#0f1620",
    "border": "#00f0ff8c",
    "text": "#e6f7ff",
    "text_dim": "#8aa4b4",
    "accent": "#00f0ff",
    "ghost": "#8aa4b4",
    "grid": "#8aa4b430",
    "severity": {"neutral": "#8aa4b4", "info": "#00f0ff", "warning": "#ffb000", "critical": "#ff2a55"},
    "link": {"default": "#00f0ff", "causal": "#ffb000", "conflict": "#ff2a55", "same": "#7dffb2"},
    # What tells the series of a chart apart, in this order and never reused. The eight were
    # checked on every built-in theme's panel: far enough apart for colour-blind readers next to
    # each other, and clear of the panel behind them. They are not the severity colours, so a
    # series never reads as a warning. A chart still names each one in its legend.
    "series": ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"],
    "font": "JetBrains Mono, Fira Code, Consolas, DejaVu Sans Mono, monospace",
    "font_size": 10,
    "chamfer": 10,
    "border_width": 1.2,
    "scanlines": True,
    "glow": True,
    "uppercase_titles": True,
}

THEMES: dict[str, dict[str, Any]] = {
    "aurelia": AURELIA,
    "netrunner": {
        **AURELIA, "name": "netrunner",
        "panel": "#05070ae6", "panel_header": "#0a1410f2", "backing": "#0a1410", "border": "#39ff14a0", "text": "#d7ffd0",
        "text_dim": "#6f9a6a", "accent": "#39ff14", "ghost": "#6f9a6a", "grid": "#39ff1426",
        "severity": {"neutral": "#6f9a6a", "info": "#39ff14", "warning": "#fcee0a", "critical": "#ff003c"},
        "link": {"default": "#39ff14", "causal": "#fcee0a", "conflict": "#ff003c", "same": "#00f0ff"},
        "chamfer": 14,
    },
    "glassos": {
        **AURELIA, "name": "glassos",
        "panel": "#f4f7fb2e", "panel_header": "#ffffff3d", "backing": "#2c3a52", "border": "#ffffff73", "text": "#ffffff",
        "text_dim": "#d5dde8", "accent": "#8ec5ff", "ghost": "#d5dde8", "grid": "#ffffff30",
        "severity": {"neutral": "#d5dde8", "info": "#8ec5ff", "warning": "#ffd479", "critical": "#ff8a8a"},
        "link": {"default": "#8ec5ff", "causal": "#ffd479", "conflict": "#ff8a8a", "same": "#a6f0c6"},
        "font": "Segoe UI Variable, SF Pro Text, Inter, DejaVu Sans, sans-serif",
        "chamfer": 0, "radius": 14, "scanlines": False, "glow": False, "uppercase_titles": False,
    },
    "retro84": {
        **AURELIA, "name": "retro84",
        "panel": "#1a0b2ee6", "panel_header": "#2a1048f2", "backing": "#2a1048", "border": "#ff5fd2b0", "text": "#ffe9fb",
        "text_dim": "#b58ad6", "accent": "#ff5fd2", "ghost": "#b58ad6", "grid": "#ff5fd226",
        "severity": {"neutral": "#b58ad6", "info": "#36e6ff", "warning": "#ffd319", "critical": "#ff2975"},
        "link": {"default": "#36e6ff", "causal": "#ffd319", "conflict": "#ff2975", "same": "#ff5fd2"},
        "chamfer": 6,
    },
    # Raw transparent glass: no theme at all, just enough contrast to read over any desktop.
    "glass": {
        **AURELIA, "name": "glass",
        "panel": "#10141a8c", "panel_header": "#10141aa6", "backing": "#10141a", "border": "#ffffff59", "text": "#ffffff",
        "text_dim": "#c4ccd6", "accent": "#ffffff", "ghost": "#c4ccd6", "grid": "#ffffff26",
        "severity": {"neutral": "#c4ccd6", "info": "#ffffff", "warning": "#ffcc66", "critical": "#ff7a7a"},
        "link": {"default": "#ffffff", "causal": "#ffcc66", "conflict": "#ff7a7a", "same": "#b8f5d0"},
        "font": "Segoe UI, SF Pro Text, Inter, DejaVu Sans, sans-serif",
        "chamfer": 0, "radius": 6, "scanlines": False, "glow": False, "uppercase_titles": False,
    },
}

#: Which link colour a relation takes. An unknown relation is drawn as a plain correlation.
RELATION_CLASS = {
    "CAUSAL_SUSPECT": "causal", "CAUSES": "causal", "BEFORE_AFTER": "causal",
    "CONTRADICTS": "conflict", "CONFLICTS": "conflict",
    "SAME_ENTITY": "same", "SAME_KEY": "same",
}


def _merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in extra.items():
        if key not in base:
            continue  # a token this version does not draw
        merged[key] = {**base[key], **value} if isinstance(base[key], dict) and isinstance(value, dict) else value
    return merged


def resolve(theme: str | dict[str, Any] | None) -> dict[str, Any]:
    """A complete token dict from a built-in name, a token file, or a partial dict."""
    if theme is None:
        return dict(AURELIA)
    if isinstance(theme, dict):
        return _merge(THEMES.get(str(theme.get("extends", "aurelia")), AURELIA), theme)
    if theme in THEMES:
        return dict(THEMES[theme])
    path = Path(theme)
    if path.suffix == ".json" and path.is_file():
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            return _merge(THEMES.get(str(loaded.get("extends", "aurelia")), AURELIA), loaded)
    raise ValueError(f"Unknown theme \"{theme}\". Built in: {', '.join(THEMES)}; or the path of a token file.")


def link_color(tokens: dict[str, Any], relation: str) -> str:
    return tokens["link"][RELATION_CLASS.get(relation, "default")]
