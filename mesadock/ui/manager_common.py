"""Small helpers shared by the Manager and its tab mixins.

They live outside manager.py so the mixins can use them without importing the
module that builds the window, which would be a circular import.
"""
from __future__ import annotations

import os
from pathlib import Path

from ..core.i18n import tr


def classify_target(target: str, kind: str = "") -> str:
    """Classify target into App, Web, Folder, Script or File."""
    target_clean = (target or "").strip()
    target_lower = target_clean.lower()
    if target_lower.startswith(("http://", "https://", "ftp://", "mailto:")) or kind == "url":
        return tr("Web")
    if kind == "folder" or (target_clean and os.path.isdir(target_clean)):
        return tr("Folder")
    if target_lower.endswith((".exe", ".lnk")) or kind == "app":
        return tr("App")
    if target_lower.endswith((".bat", ".cmd", ".ps1", ".py", ".vbs")):
        return tr("Script")
    return tr("File")


def shorten_target(target: str) -> str:
    """Shorten path into '...\\folder\\file.ext' format."""
    t = (target or "").strip()
    if not t:
        return ""
    if t.lower().startswith(("http://", "https://")):
        if len(t) > 42:
            return t[:39] + "…"
        return t
    p = Path(t)
    name = p.name or t
    parent = p.parent.name
    sep = "\\" if "\\" in t or "/" not in t else "/"
    if parent:
        return f"…{sep}{parent}{sep}{name}"
    return name


def _ask_string(parent, title: str, prompt: str) -> str:
    from tkinter import simpledialog

    return simpledialog.askstring(title, prompt, parent=parent) or ""
