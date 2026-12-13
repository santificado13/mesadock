"""Type-only base shared by the ``MesaDockApp`` mixins.

The mixins live in separate modules but call each other's methods and read the
attributes that ``MesaDockApp`` (in ``app.py``) creates.  Importing ``app`` from
here would be a cycle, so every name is declared inside ``if TYPE_CHECKING:``
only: mypy then knows the shape, while at runtime this class adds nothing at all.
"""
from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import queue
    import threading
    import tkinter as tk

    from ..core.models import DockFolder, DockItem
    from ..core.store import Store
    from ..win32.drops import DropWatcher
    from ..win32.monitors import Monitor
    from .dockwindow import DockWindow
    from .images import ImageCache
    from .manager import ManagerWindow
    from .panel import Panel
    from .search import SearchWindow
    from .tray import TrayIcon


class AppBase:
    """Declarations only; no runtime attributes or methods are created."""

    if TYPE_CHECKING:
        store: Store
        root: tk.Tk
        docks: dict[str, DockWindow]
        panels: dict[str, Panel]
        images: ImageCache
        tray: TrayIcon | None
        manager: ManagerWindow | None
        search: SearchWindow | None
        peek_active: bool
        docks_hidden: bool
        background_watch: bool
        _running: bool
        _tk_queue: queue.Queue[Callable[[], None]]
        _save_job: str | None
        _pointer_job: str | None
        _open_timer: str | None
        _close_timer: str | None
        _pointer_in_panel: bool
        _last_pointer: tuple[int, int]
        _last_pressed: float
        _held: int
        _pin_panels: bool
        _portal_signatures: dict[str, tuple]
        _portal_thread: threading.Thread | None
        _lbutton_down: bool
        _last_desktop_click: tuple[float, int, int] | None
        _desktop_known: dict[str, tuple[int, int]] | None
        _desktop_pending: dict[str, tuple[int, int]]
        _desktop_quiet_until: float
        _last_auto_backup_check: float
        _monitor_cache: list[Monitor]
        _monitor_cache_at: float
        _monitor_signature_value: tuple | None
        _drop_watcher: DropWatcher | None

        # -- monitors --------------------------------------------------
        def monitors(self, refresh: bool = False) -> list[Monitor]: ...
        def primary_monitor(self) -> Monitor: ...
        def monitor_for(self, point: tuple[int, int]) -> Monitor: ...
        def monitor_by_name(self, name: str) -> Monitor | None: ...
        def folder_monitor(self, folder: DockFolder) -> Monitor: ...
        def icon_cell(self, monitor: Monitor) -> tuple[int, int]: ...

        # -- persistence / notifications -------------------------------
        def touch(self) -> None: ...
        def save(self) -> None: ...
        def notify(self, message: str, error: bool = False) -> None: ...
        def _enqueue_tk(self, callback: Callable[[], None]) -> None: ...
        def hold_panels(self) -> AbstractContextManager[None]: ...

        # -- docks ------------------------------------------------------
        def sync_docks(self) -> None: ...
        def add_dock(self, name: str = "New dock", style: str = "grid") -> DockFolder: ...
        def add_paths_to_dock(self, folder_id: str, paths: list[str]) -> int: ...
        def _refresh_dock_views(self, folder_id: str) -> None: ...
        def _redraw_dock(self, folder_id: str) -> None: ...
        def _portal_is_read_only(self, folder: DockFolder, adding: bool) -> bool: ...
        @staticmethod
        def _tidy_tabs(folder: DockFolder) -> None: ...

        # -- panels -----------------------------------------------------
        def open_panel(self, folder: DockFolder, force: bool = False) -> None: ...
        def close_panel(self, folder_id: str) -> None: ...
        def launch_item(self, folder: DockFolder, item: DockItem) -> None: ...
        def show_panel_menu(self, folder: DockFolder, item: DockItem, x: int, y: int) -> None: ...

        # -- hover / timers ---------------------------------------------
        def _schedule_open(self, folder: DockFolder) -> None: ...
        def _schedule_close(self) -> None: ...
        def _opens_on_hover(self) -> bool: ...
        def _cancel_timer(self, which: str) -> None: ...

        # -- peek / desktop --------------------------------------------
        def set_peek(self, active: bool) -> None: ...
        def set_docks_hidden(self, hidden: bool) -> None: ...
        def toggle_docks_hidden(self) -> None: ...
        def _quiet_desktop(self, seconds: float = 10.0) -> None: ...
        def _scan_desktop_arrivals(self) -> None: ...
        def _watch_desktop_double_click(self, x: int, y: int) -> None: ...

        # -- manager / profiles ----------------------------------------
        def open_manager(self, select: str | None = None, select_item: str | None = None) -> None: ...
        def switch_profile(self, index: int) -> None: ...
