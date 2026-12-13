"""Ring/fan panels: opening, closing, pointer loop."""

from __future__ import annotations

import logging
import time
import tkinter as tk

from ..core.models import DockFolder
from .app_base import AppBase
from .panel import Panel


class PanelsMixin(AppBase):
    """Methods of ``MesaDockApp`` kept in this module."""

    # -- panels ------------------------------------------------------------
    def open_panel(self, folder: DockFolder, force: bool = False) -> None:
        existing = self.panels.get(folder.id)
        if existing is not None and existing.is_alive():
            return
        dock = self.docks.get(folder.id)
        anchor = dock.rect() if dock is not None else (0, 0, 64, 64)
        monitor = self.monitor_for((anchor[0] + anchor[2] // 2, anchor[1] + anchor[3] // 2))

        def forget_panel(_panel: Panel) -> None:
            self.panels.pop(folder.id, None)

        panel = Panel(
            self,
            folder,
            anchor,
            monitor,
            on_launch=self.launch_item,
            on_edit=lambda f, item_id: self.open_manager(select=f.id, select_item=item_id),
            on_menu=self.show_panel_menu,
            on_close=forget_panel,
        )
        self.panels[folder.id] = panel
        self._redraw_dock(folder.id)  # a ring/fan panel hides the dock it covers

    def close_panel(self, folder_id: str) -> None:
        panel = self.panels.pop(folder_id, None)
        if panel is not None:
            panel.hide()

    def close_panels(self, except_dock: str | None = None) -> None:
        for folder_id in list(self.panels):
            if folder_id != except_dock:
                self.close_panel(folder_id)

    def close_all_panels(self) -> None:
        """Dismiss every open panel so the dock icons are reachable again.

        Ring and Fan panels centre on their dock and cover it, so the dock icon
        itself cannot be clicked to toggle the panel shut. Escape is the way out,
        but the global binding pointed at a method that was never defined, which
        made the shortcut fail silently with AttributeError.
        """
        self._cancel_timer("open")
        self._cancel_timer("close")
        self.close_panels()

    def toggle_panel(self, folder: DockFolder) -> None:
        panel = self.panels.get(folder.id)
        if panel is not None and panel.is_alive():
            self.close_panel(folder.id)
        else:
            self.close_panels()
            self.open_panel(folder)

    def _panel_opened(self, panel: Panel) -> None:
        self._cancel_timer("open")
        for folder_id, other in list(self.panels.items()):
            if other is not panel:
                self.close_panel(folder_id)
        self.panels[panel.folder.id] = panel

    def _panel_closed(self, panel: Panel) -> None:
        # Only if it is still the registered one: a panel fading out must not
        # unregister the new panel that was opened for the same dock meanwhile.
        if self.panels.get(panel.folder.id) is panel:
            self.panels.pop(panel.folder.id, None)
        self._redraw_dock(panel.folder.id)

    def _pointer_inside_panel(self, panel: Panel, inside: bool) -> None:
        self._pointer_in_panel = inside
        if inside:
            self._cancel_timer("close")

    def _panel_pressed(self, panel: Panel) -> None:
        self._last_pressed = time.monotonic()

    # -- hover / auto-close loop -------------------------------------------
    def start_pointer_loop(self) -> None:
        if self._pointer_job is None:
            self._pointer_job = self.root.after(70, self._poll_pointer)

    def _poll_pointer(self) -> None:
        """Hover loop. An error in one pass is logged and the loop goes on;
        before, a single exception stopped panels opening on hover for good."""
        self._pointer_job = None
        if not self._running:
            return
        try:
            self._poll_pointer_once()
        except tk.TclError:
            pass  # pointer unavailable (lock screen, session switch): try again
        except Exception:
            logging.getLogger("mesadock").exception("pointer watcher failed; it keeps running")
        if self._running and self._pointer_job is None:
            self._pointer_job = self.root.after(70, self._poll_pointer)

    def _poll_pointer_once(self) -> None:
        x, y = self.root.winfo_pointerxy()
        self._last_pointer = (x, y)
        self._watch_desktop_double_click(x, y)
        over_dock = next((d for d in self.docks.values() if d.contains_point(x, y)), None)
        over_panel = next((p for p in self.panels.values() if p.contains_point(x, y)), None)
        if over_panel is not None:
            self._cancel_timer("close")
        if self._opens_on_hover():
            if over_dock is not None:
                self._cancel_timer("close")
                if over_dock.folder.id not in self.panels:
                    self._schedule_open(over_dock.folder)
            elif over_panel is None:
                self._schedule_close()
        elif self.panels and over_panel is None and over_dock is None:
            # Click mode closes when the pointer leaves both the panel and its dock
            self._schedule_close()
