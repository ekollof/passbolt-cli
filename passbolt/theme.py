"""Wallust/pywal theme support for Passbolt TUI"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from textual.color import Color
from textual.theme import Theme


def _safe_color(value: Any, default: str) -> str:
    """Return value when it is a parseable color, else the default."""
    if not isinstance(value, str) or not value.strip():
        return default
    try:
        Color.parse(value)
    except Exception:
        return default
    return value


def _dict_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def load_wallust_theme(wal_path: Path | None = None) -> Theme | None:
    """Load a Textual Theme from wallust/pywal colors in ~/.cache/wal/colors.json.

    Supports both pywal and wallust generated color schemes.
    Returns None if no colors.json is found or it cannot be parsed.
    """
    wal_path = wal_path or Path.home() / ".cache" / "wal" / "colors.json"
    if not wal_path.exists():
        return None

    try:
        with wal_path.open("r") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return None
    if not isinstance(data, dict):
        return None

    special = _dict_or_empty(data.get("special"))
    colors = _dict_or_empty(data.get("colors"))

    background = special.get("background")
    foreground = special.get("foreground")

    if not isinstance(background, str) or not isinstance(foreground, str):
        return None
    if not background or not foreground:
        return None

    # Map wallust colorN palette to Textual theme colors
    return Theme(
        name="wallust",
        primary=_safe_color(colors.get("color4"), "#757E97"),
        secondary=_safe_color(colors.get("color5"), "#80899A"),
        accent=_safe_color(colors.get("color3"), "#7B7585"),
        foreground=foreground,
        background=background,
        success=_safe_color(colors.get("color2"), "#8C7A5D"),
        warning=_safe_color(colors.get("color11"), "#948CA0"),
        error=_safe_color(colors.get("color1"), "#6F7888"),
        surface=_safe_color(colors.get("color0"), "#403F40"),
        panel=_safe_color(colors.get("color8"), "#9B9DA1"),
        dark=True,
    )
