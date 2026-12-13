"""Folder portals: mirrors a folder into a dock."""

from __future__ import annotations

import logging
import time
from functools import partial
from pathlib import Path

from .. import __version__
from ..core import backup as backup_mod
from ..core import portal as portal_mod
from ..core.i18n import tr
from ..core.models import DockFolder
from ..win32 import shell
from .app_base import AppBase


class PortalsMixin(AppBase):
    """Methods of ``MesaDockApp`` kept in this module."""

    # -- folder portals ----------------------------------------------------
    def prompt_new_portal(self, parent=None) -> DockFolder | None:
        """Ask for a folder and create a dock that mirrors it."""
        from tkinter import filedialog

        path = filedialog.askdirectory(parent=parent or self.root, mustexist=True,
                                       title=tr("Choose the folder this dock will show"))
        if not path:
            return None
        return self.add_portal(path)

    def add_portal(self, path: str, name: str | None = None) -> DockFolder:
        path = str(Path(path))
        folder = self.add_dock(name or portal_mod.default_name(path), "grid")
        folder.portal = path
        self._portal_signatures[folder.id] = portal_mod.signature(path)
        portal_mod.sync_items(folder)
        self.touch()
        self._refresh_dock_views(folder.id)
        return folder

    def set_portal_folder(self, folder_id: str, parent=None) -> None:
        from tkinter import filedialog

        folder = self.store.folder_by_id(folder_id)
        if folder is None or not folder.portal:
            return
        path = filedialog.askdirectory(parent=parent or self.root, mustexist=True, initialdir=folder.portal,
                                       title=tr("Choose the folder this dock will show"))
        if not path:
            return
        folder.portal = str(Path(path))
        self._portal_signatures[folder.id] = portal_mod.signature(folder.portal)
        portal_mod.sync_items(folder)
        self.touch()
        self._refresh_dock_views(folder.id)

    def open_portal_folder(self, folder: DockFolder) -> None:
        if not shell.launch(folder.portal):
            self.notify(tr("Could not open ") + folder.portal, error=True)

    def start_portal_watcher(self) -> None:
        """Refresh portal docks now, then watch their folders in the background.

        The folders are read on a worker thread: a sleeping drive or an offline
        network share can take seconds to answer, and that must never freeze the
        docks. Only the result is handed to the Tk thread.
        """
        import threading

        # No scan here: the worker's first pass does it, so a slow share cannot
        # delay start-up. Until then the dock shows the items saved last time.
        if self._portal_thread is None and self.background_watch:
            self._portal_thread = threading.Thread(target=self._watch_portals, name="mesadock-portals", daemon=True)
            self._portal_thread.start()

    def _watch_portals(self) -> None:
        log = logging.getLogger("mesadock")
        while self._running:
            if time.monotonic() - self._last_auto_backup_check > 3600 or not self._last_auto_backup_check:
                # At start and then hourly: an app left open for days still gets its daily backup.
                self._last_auto_backup_check = time.monotonic()
                try:
                    made = backup_mod.auto_backup(version=__version__)
                    if made is not None:
                        log.info("automatic backup: %s", made.name)
                except Exception as exc:  # a failed backup must never stop the app
                    log.warning("automatic backup failed: %s", exc)
            try:
                self._scan_desktop_arrivals()
            except Exception as exc:
                log.warning("rules: desktop scan failed: %s", exc)
            try:
                watched = [(f.id, f.portal) for f in list(self.store.folders) if f.portal]
            except Exception:
                watched = []
            for folder_id, path in watched:
                if not self._running:
                    return
                try:
                    current = portal_mod.signature(path)
                    if current == self._portal_signatures.get(folder_id):
                        continue
                    entries = portal_mod.scan(path)
                except Exception as exc:  # one bad path must not stop the watcher
                    log.warning("portal: could not read %s: %s", path, exc)
                    continue
                self._enqueue_tk(partial(self._portal_changed, folder_id, path, current, entries))
            for _ in range(25):  # 2.5 s, in slices so quitting is not held up
                if not self._running:
                    return
                time.sleep(0.1)

    def _portal_changed(self, folder_id: str, path: str, current: tuple, entries: list | None) -> None:
        folder = self.store.folder_by_id(folder_id)
        if folder is None or folder.portal != path:
            return
        self._portal_signatures[folder_id] = current
        if entries is None:
            # Folder unreachable (drive unplugged, share offline): keep what the
            # dock shows, with its ids and custom icons, until it is back.
            return
        if portal_mod.sync_items(folder, entries):
            self._tidy_tabs(folder)
            self.touch()
            self._refresh_dock_views(folder_id)

    def _portal_is_read_only(self, folder: DockFolder, adding: bool) -> bool:
        """Portal docks only mirror their folder; say so instead of changing it."""
        if not folder.portal:
            return False
        if adding:
            self.notify(tr("This dock shows a folder. Put the file in the folder itself."), error=True)
        else:
            self.notify(tr("This dock shows a folder. Remove the file from the folder itself."), error=True)
        return True
