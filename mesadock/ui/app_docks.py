"""Dock geometry, items, icons and launches."""

from __future__ import annotations

import logging
import tkinter as tk
from functools import partial
from pathlib import Path

from ..core import archive as archive_mod
from ..core import layout as layout_mod
from ..core import rules as rules_mod
from ..core.i18n import tr
from ..core.models import DockFolder, DockItem
from ..win32 import desktop, shell
from .app_base import AppBase


class DocksMixin(AppBase):
    """Methods of ``MesaDockApp`` kept in this module."""

    # -- docks -------------------------------------------------------------
    def sync_docks(self) -> None:
        """Make the desktop match the active profile."""
        wanted = {folder.id: folder for folder in self.store.folders}
        for folder_id in list(self.docks):
            if folder_id not in wanted:
                self.docks.pop(folder_id).destroy()
                panel = self.panels.pop(folder_id, None)
                if panel is not None:
                    panel.hide(animate=False)
        for folder in self.store.folders:
            dock = self.docks.get(folder.id)
            if dock is None:
                from .dockwindow import DockWindow

                self.docks[folder.id] = DockWindow(self, folder)
                if self.docks_hidden:
                    self.docks[folder.id].set_hidden(True)
            else:
                dock.folder = folder
                dock.refresh()

    def reset_dock_positions(self) -> int:
        """Put every dock back on the primary screen, in one tidy row.

        Manual version of the automatic recovery in DockWindow.position(): the
        Manager button and ``mesadock reset-positions`` use it when a dock was
        saved on a display that is no longer connected.
        """
        folders = list(self.store.folders)
        if not folders:
            return 0
        from .measure import folder_span

        monitor = self.primary_monitor()
        # The same span the CLI uses: the dock window is as wide as its label.
        span = max(folder_span(folder, self.store.settings.icon_size, monitor) for folder in folders)
        spots = layout_mod.grid_positions(monitor.work, len(folders), span)
        moved = 0
        for folder, (x, y) in zip(folders, spots, strict=True):
            # Every stored dock gets its spot, even one whose window is missing,
            # so the indexes never drift between the app and the CLI. This is the
            # explicit "put everything on the primary screen", memory included.
            folder.position = (int(x), int(y))
            folder.monitor = monitor.name
            folder.offset = (int(x) - monitor.rect[0], int(y) - monitor.rect[1])
            dock = self.docks.get(folder.id)
            if dock is not None:
                dock.place_at(x, y)
                moved += 1
        self.touch()
        if moved:
            self.notify(tr("Docks put back on the primary screen"))
        logging.getLogger("mesadock").info("docks put back on the primary screen (%s)", moved)
        return moved

    def prompt_new_dock(self) -> DockFolder | None:
        """Ask for a name, then create the dock (used by the tray menu)."""
        from tkinter import simpledialog

        name = simpledialog.askstring(tr("New dock"), tr("Name this dock:"), parent=self.root) or ""
        name = name.strip()
        if not name:
            return None
        return self.add_dock(name, "grid")

    def add_dock(self, name: str = "New dock", style: str = "grid") -> DockFolder:
        folder = DockFolder(name=name, style=style)
        monitor = self.primary_monitor()
        cell_w, cell_h = self.icon_cell(monitor)
        # Reserve the cells of the docks that already exist, otherwise a new dock
        # is placed exactly on top of an older one and looks like nothing happened.
        rects = list(desktop.icon_rects())
        size = self._dock_pixel_size(folder)
        for dock in self.docks.values():
            left, top, width, height = dock.rect()
            rects.append((int(left), int(top), max(int(width), size), max(int(height), size)))
        occupied = layout_mod.Occupancy(rects)
        x, y = layout_mod.first_free_cell(
            monitor.rect, (cell_w, cell_h), occupied,
            preferred=(monitor.rect[0], monitor.rect[1]), icon=size)
        folder.position = (int(x), int(y))
        folder.monitor = monitor.name
        folder.offset = (int(x) - monitor.rect[0], int(y) - monitor.rect[1])
        self.store.add_folder(folder)
        # No icon file is generated here: a new dock uses the built-in glyph for
        # its style, which follows the theme and the style the user picks later.
        self.touch()
        self.sync_docks()
        return folder

    def _refresh_dock_views(self, folder_id: str) -> None:
        dock = self.docks.get(folder_id)
        if dock is not None:
            dock.refresh()
        panel = self.panels.get(folder_id)
        if panel is not None:
            panel.rebuild()
        if self.manager is not None and self.manager.is_alive():
            self.manager.refresh_docks()
            if self.manager.selected_id == folder_id:
                self.manager.select_folder(folder_id)

    def set_dock_rules(self, folder_id: str, text: str) -> str:
        folder = self.store.folder_by_id(folder_id)
        if folder is None or folder.portal:
            return ""
        folder.rules = rules_mod.clean(text)
        self.touch()
        return folder.rules

    # -- tabs -----------------------------------------------------------------
    def set_item_tab(self, folder_id: str, item_id: str, tab: str) -> None:
        """File an item under a tab of its dock ("" takes it out of any tab)."""
        folder = self.store.folder_by_id(folder_id)
        item = folder.item_by_id(item_id) if folder is not None else None
        if folder is None or item is None:
            return
        item.tab = " ".join((tab or "").split())[:24]
        self._tidy_tabs(folder)
        self.touch()
        self._refresh_dock_views(folder_id)

    @staticmethod
    def _tidy_tabs(folder: DockFolder) -> None:
        """Keep only tabs that still hold an item, in their order, new ones last."""
        used = list(dict.fromkeys(item.tab for item in folder.items if item.tab))
        folder.tabs = [tab for tab in folder.tabs if tab in used] + [tab for tab in used if tab not in folder.tabs]
        if folder.active_tab not in folder.tabs:
            folder.active_tab = ""

    def set_active_tab(self, folder_id: str, tab: str) -> None:
        folder = self.store.folder_by_id(folder_id)
        if folder is None:
            return
        folder.active_tab = tab if tab in folder.tabs else ""
        self.touch()
        panel = self.panels.get(folder_id)
        if panel is not None:
            panel.rebuild()

    def prompt_item_tab(self, folder_id: str, item_id: str, parent=None) -> None:
        self.prompt_items_tab(folder_id, [item_id], parent)

    def prompt_items_tab(self, folder_id: str, item_ids: list[str], parent=None) -> None:
        """Ask for a new tab name and file the items under it."""
        from tkinter import simpledialog

        folder = self.store.folder_by_id(folder_id)
        found: list[DockItem] = [item for item in
                                 ([folder.item_by_id(i) for i in item_ids] if folder is not None else [])
                                 if item is not None]
        if folder is None or not found:
            return
        hint = tr("Name of the new tab:")
        if folder.tabs:
            hint += "\n" + tr("Existing tabs: ") + ", ".join(folder.tabs)
        with self.hold_panels():
            name = simpledialog.askstring(tr("Tab"), hint, parent=parent or self.root)
        if name and name.strip():
            self.set_items_tab(folder_id, [item.id for item in found], name)

    def set_items_tab(self, folder_id: str, item_ids: list[str], tab: str) -> None:
        """File several items under one tab at once (\"\" takes them out of any tab)."""
        folder = self.store.folder_by_id(folder_id)
        if folder is None:
            return
        name = " ".join((tab or "").split())[:24]
        for item_id in item_ids:
            item = folder.item_by_id(item_id)
            if item is not None:
                item.tab = name
        self._tidy_tabs(folder)
        self.touch()
        self._refresh_dock_views(folder_id)

    def _dock_pixel_size(self, folder: DockFolder) -> int:
        """Side of a dock icon window in physical pixels for this monitor."""
        monitor = self.folder_monitor(folder)
        scale = getattr(monitor, "scale", 1.0) or 1.0
        icon = folder.icon_size or self.store.settings.icon_size
        return int(max(48, min(160, round(icon * scale)))) + 12

    def remove_dock(self, folder_id: str, restore: bool = True) -> None:
        folder = self.store.folder_by_id(folder_id)
        if folder is None:
            return
        self._quiet_desktop()
        if restore:
            archiver = archive_mod.Archiver(self.store.active_profile.name, self.store.settings.archive_mode)
            archiver.restore_all(folder.items)
        self.store.remove_folder(folder_id)
        self._portal_signatures.pop(folder_id, None)
        self._quiet_desktop()
        self.touch()
        self.sync_docks()

    def rename_dock(self, folder_id: str, name: str) -> None:
        folder = self.store.folder_by_id(folder_id)
        if folder is None:
            return
        folder.name = (name or "").strip() or folder.name
        self.touch()
        dock = self.docks.get(folder_id)
        if dock is not None:
            dock.refresh()

    def set_dock_style(self, folder_id: str, style: str) -> None:
        folder = self.store.folder_by_id(folder_id)
        if folder is None or style not in ("grid", "column", "row", "fan", "ring"):
            return
        folder.style = style
        self.touch()
        dock = self.docks.get(folder_id)
        if dock is not None:
            dock.refresh()
        panel = self.panels.get(folder_id)
        if panel is not None:
            panel.rebuild()

    def set_dock_icon(self, folder_id: str, image_path: str) -> None:
        folder = self.store.folder_by_id(folder_id)
        if folder is None:
            return
        folder.icon = image_path
        self.images.clear()
        self.touch()
        dock = self.docks.get(folder_id)
        if dock is not None:
            dock.refresh()

    DOCK_SIZES = {"small": 48, "medium": 64, "large": 88}

    def set_dock_look(self, folder_id: str, accent: str | None = None, tint: bool | None = None,
                      size: int | None = None) -> None:
        """Change a dock's accent colour, icon tinting and/or icon size."""
        from ..core import icons as icon_art

        folder = self.store.folder_by_id(folder_id)
        if folder is None:
            return
        if accent is not None:
            folder.accent = accent if accent in icon_art.ACCENTS else ""
        if tint is not None:
            folder.tint = bool(tint)
        if size is not None:
            folder.icon_size = max(32, min(160, int(size)))
        self.touch()
        self._refresh_dock_views(folder_id)

    ITEM_ICON_TYPES = (".png", ".ico", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".exe", ".dll")

    def set_item_icon(self, folder_id: str, item_id: str, source: str | None) -> bool:
        """Give one item its own icon, or ``None`` to go back to the shortcut's.

        The chosen file is copied into the dock's data folder, so the icon keeps
        working if the original image is moved or deleted.
        """
        import shutil

        folder = self.store.folder_by_id(folder_id)
        item = folder.item_by_id(item_id) if folder is not None else None
        if folder is None or item is None:
            return False
        old = item.icon
        if source:
            src = Path(source)
            if not src.is_file() or src.suffix.lower() not in self.ITEM_ICON_TYPES:
                self.notify(tr("Choose a PNG, ICO, JPG, BMP or EXE file"), error=True)
                return False
            target_dir = archive_mod.Archiver(self.store.active_profile.name).items_dir(folder.id) / "icons"
            target = target_dir / (item.id + src.suffix.lower())
            try:
                target_dir.mkdir(parents=True, exist_ok=True)
                if src.resolve() != target.resolve():
                    shutil.copy2(src, target)
            except OSError as exc:
                self.notify(tr("Could not save: ") + str(exc), error=True)
                return False
            item.icon = str(target)
        else:
            item.icon = ""
        # Drop cached renders of the old and the new source, then redraw.
        for source_path in {old, item.icon} - {""}:
            self.images.forget(source_path)
        self.images.clear()
        self.touch()
        panel = self.panels.get(folder_id)
        if panel is not None:
            panel.rebuild()
        dock = self.docks.get(folder_id)
        if dock is not None:
            dock.refresh()
        return True

    def choose_item_icon(self, folder_id: str, item_id: str, parent=None) -> None:
        from tkinter import filedialog

        with self.hold_panels():
            path = filedialog.askopenfilename(
                parent=parent or self.root,
                title=tr("Choose an icon"),
                filetypes=[(tr("Images and programs"), " ".join("*" + ext for ext in self.ITEM_ICON_TYPES)),
                           (tr("All files"), "*.*")],
            )
        if path:
            self.set_item_icon(folder_id, item_id, path)

    # -- items -------------------------------------------------------------
    def add_paths_to_dock(self, folder_id: str, paths: list[str]) -> int:
        folder = self.store.folder_by_id(folder_id)
        if folder is None:
            return 0
        if self._portal_is_read_only(folder, adding=True):
            return 0
        archiver = archive_mod.Archiver(self.store.active_profile.name, self.store.settings.archive_mode)
        added = 0
        logging.getLogger("mesadock").info("add: archiving %d path(s)", len(paths))
        for path in paths:
            result = archiver.add_from_path(path, folder.id)
            if result.ok and result.item is not None:
                folder.add_item(result.item)
                added += 1
        logging.getLogger("mesadock").info("add: archived, added=%d", added)
        if added:
            self.touch()
            dock = self.docks.get(folder_id)
            if dock is not None:
                dock.refresh()
                logging.getLogger("mesadock").info("add: dock refreshed")
            panel = self.panels.get(folder_id)
            if panel is not None:
                panel.rebuild()
                logging.getLogger("mesadock").info("add: panel rebuilt")
            logging.getLogger("mesadock").info("add: scheduling notify (deferred)")
            _msg = str(added) + (tr(" item added") if added == 1 else tr(" items added"))
            try:
                self.root.after(0, partial(self.notify, _msg))
            except tk.TclError:
                self.notify(_msg)
            logging.getLogger("mesadock").info("add: add_paths_to_dock done")
        else:
            _msg = tr("Nothing could be added")
            try:
                self.root.after(0, lambda: self.notify(_msg, error=True))
            except tk.TclError:
                self.notify(_msg, error=True)
        return added

    def add_url_to_dock(self, folder_id: str, url: str, name: str = "") -> bool:
        folder = self.store.folder_by_id(folder_id)
        if folder is None:
            return False
        if self._portal_is_read_only(folder, adding=True):
            return False
        archiver = archive_mod.Archiver(self.store.active_profile.name, self.store.settings.archive_mode)
        result = archiver.add_url(url, folder.id, name=name or None)
        if not result.ok or result.item is None:
            self.notify(result.message or tr("Could not add link"), error=True)
            return False
        folder.add_item(result.item)
        self.touch()
        dock = self.docks.get(folder_id)
        if dock is not None:
            dock.refresh()
        panel = self.panels.get(folder_id)
        if panel is not None:
            panel.rebuild()
        return True

    def remove_item(self, folder_id: str, item_id: str, restore: bool = True) -> None:
        folder = self.store.folder_by_id(folder_id)
        if folder is None:
            return
        item = folder.item_by_id(item_id)
        if item is None:
            return
        if self._portal_is_read_only(folder, adding=False):
            return
        self._quiet_desktop()  # a restored file is not a new arrival
        if restore:
            archiver = archive_mod.Archiver(self.store.active_profile.name, self.store.settings.archive_mode)
            archiver.release_item(item)
        folder.remove_item(item_id)
        self._tidy_tabs(folder)
        self.touch()
        dock = self.docks.get(folder_id)
        if dock is not None:
            dock.refresh()
        panel = self.panels.get(folder_id)
        if panel is not None:
            panel.rebuild()

    def launch_item(self, folder: DockFolder, item: DockItem) -> None:
        path = item.path or item.target
        if item.kind == "url":
            ok = shell.launch(item.target or path)
        elif item.kind == "folder":
            ok = shell.open_with(item.target or path, "open")
        else:
            ok = shell.launch(path)
        if not ok:
            self.notify(tr("Could not open ") + (item.name or path), error=True)
        elif self.peek_active:
            self.set_peek(False)

    def _redraw_dock(self, folder_id: str) -> None:
        dock = self.docks.get(folder_id)
        if dock is not None and dock.is_alive():
            dock._draw()
