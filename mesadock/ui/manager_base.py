"""Type-only base shared by the ``ManagerWindow`` mixins.

Same idea as ``app_base``: the dock tab and the settings tab are separate
modules that read attributes built by ``manager.py``.  Everything here lives
under ``if TYPE_CHECKING:``, so nothing is created at runtime.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import tkinter as tk
    from tkinter import ttk

    from PIL import ImageTk

    from .app import MesaDockApp


class ManagerBase:
    """Declarations only; no runtime attributes or methods are created."""

    if TYPE_CHECKING:
        app: MesaDockApp
        window: tk.Toplevel
        selected_id: str | None
        _photos: list[ImageTk.PhotoImage]
        _row_widgets: dict[str, dict[str, Any]]
        _style_buttons: dict[str, tk.Button]
        _size_buttons: dict[str, tk.Button]
        _accent_swatches: dict[str, tk.Canvas]
        _drag_item_id: str | None
        dock_list: tk.Frame
        dock_tab: tk.Frame
        settings_tab: tk.Frame
        about_tab: tk.Frame
        profile_var: tk.StringVar
        profile_box: ttk.Combobox

        def set_status(self, message: str, error: bool = False) -> None: ...
        def refresh_docks(self) -> None: ...
        def select_folder(self, folder_id: str | None) -> None: ...
        def _profile_names(self) -> list[str]: ...
