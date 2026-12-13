"""Dock width measurement without Tk, shared by the app and the CLI.

The dock window is as wide as its name, so recovering docks needs the measured
label width, not only the icon tile. Keeping it here (PIL only) lets
``mesadock reset-positions`` compute exactly the same grid the app does.
"""
from __future__ import annotations

from ..core import layout
from . import paint

# Empty space around the icon inside the square tile.
ICON_PAD = 8


def folder_span(folder, default_icon: float, monitor) -> int:
    """Width of this dock's window in screen pixels, DPI and label included."""
    scale = getattr(monitor, "scale", 1.0) or 1.0
    icon = folder.icon_size or default_icon
    name = (folder.name or "").strip()
    width = paint.dock_text_width(name, scale) if name else 0
    return layout.dock_span(icon, width, scale, ICON_PAD * 2)
