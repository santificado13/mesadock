"""Desktop watching and the automatic rules."""

from __future__ import annotations

import logging
import os
import time
from functools import partial

from ..core import archive as archive_mod
from ..core import rules as rules_mod
from ..win32 import desktop, desktop_enabled
from .app_base import AppBase


class DesktopMixin(AppBase):
    """Methods of ``MesaDockApp`` kept in this module."""

    # -- automatic rules ----------------------------------------------------
    def _scan_desktop_arrivals(self) -> None:
        """Worker thread: find files that appeared on the desktop since last look.

        Only items that show up while MesaDock runs are considered, never what was
        already there. A file must look the same on two passes before it is
        handed over, so a download still being written is left alone.
        """
        if not rules_mod.any_rules(list(self.store.folders)):
            self._desktop_known = None
            return
        current: dict[str, tuple[int, int]] = {}
        for folder in archive_mod.user_desktop_dirs():
            try:
                with os.scandir(folder) as entries:
                    listed = list(entries)
                    names = {entry.name.lower() for entry in listed}
                    for entry in listed:
                        name = entry.name.lower()
                        if (name in ("desktop.ini", "thumbs.db") or name.startswith("~$")
                                or name.endswith(self.DOWNLOAD_SUFFIXES)
                                or any(name + suffix in names for suffix in self.DOWNLOAD_SUFFIXES)):
                            # a browser's partial download, or the placeholder next to one
                            continue
                        try:
                            # os.stat, not entry.stat(): the directory entry can lag
                            # behind a file that is still being written.
                            info = os.stat(entry.path)
                        except OSError:
                            continue
                        if info.st_size == 0 and not entry.is_dir():
                            continue  # nothing in it yet
                        current[entry.path] = (info.st_size, info.st_mtime_ns)
            except OSError:
                continue
        known = self._desktop_known
        if known is None or time.monotonic() < self._desktop_quiet_until:
            # First look, or MesaDock itself is putting files back on the desktop:
            # take everything as already there.
            self._desktop_known = current
            self._desktop_pending = {}
            return
        ready = []
        for path, stamp in current.items():
            if path in known:
                continue
            if self._desktop_pending.get(path) == stamp and self._readable(path):
                ready.append(path)
            else:
                self._desktop_pending[path] = stamp
        for path in ready:
            known[path] = current[path]
            self._desktop_pending.pop(path, None)
        for path in [p for p in known if p not in current]:
            del known[path]
        for path in [p for p in self._desktop_pending if p not in current]:
            del self._desktop_pending[path]
        if ready:
            self._enqueue_tk(partial(self._desktop_arrivals, ready))

    DOWNLOAD_SUFFIXES = (".crdownload", ".part", ".partial", ".download", ".opdownload", ".tmp")

    @staticmethod
    def _readable(path: str) -> bool:
        """False while another program still holds the file for writing."""
        if os.path.isdir(path):
            return True
        try:
            with open(path, "rb"):
                return True
        except OSError:
            return False

    def _quiet_desktop(self, seconds: float = 10.0) -> None:
        """Call before and after MesaDock puts files back on the desktop, so the
        rules do not take them for new arrivals and file them again."""
        self._desktop_quiet_until = time.monotonic() + seconds

    def _desktop_arrivals(self, found: list[str]) -> None:
        """Tk thread: file each new desktop item into the first dock whose rules match."""
        log = logging.getLogger("mesadock")
        if time.monotonic() < self._desktop_quiet_until:
            return  # queued just before a restore started
        for path in found:
            if not os.path.exists(path):
                continue
            dock = rules_mod.pick_dock(os.path.basename(path), self.store.folders)
            if dock is None:
                continue
            if any(path in (item.target, item.archived_from) for item in dock.items):
                continue  # already there (copy mode keeps the file on the desktop)
            log.info("rules: %s -> %s", os.path.basename(path), dock.name)
            self.add_paths_to_dock(dock.id, [path])

    def _watch_desktop_double_click(self, x: int, y: int) -> None:
        """Double-click on empty wallpaper hides the docks; again shows them."""
        if not self.store.settings.hide_on_double_click or not desktop_enabled():
            return
        down, pressed_since = desktop.primary_button_state()
        pressed = pressed_since or (down and not self._lbutton_down)
        self._lbutton_down = down
        if not pressed:
            return
        now = time.monotonic()
        last = self._last_desktop_click
        if not desktop.is_desktop_background(x, y):
            self._last_desktop_click = None
            return
        if (last is not None and now - last[0] <= desktop.double_click_time()
                and abs(x - last[1]) <= 4 and abs(y - last[2]) <= 4):
            self._last_desktop_click = None
            # Give Explorer a moment to update the selection the click produced.
            self.root.after(140, self._desktop_double_clicked)
            return
        self._last_desktop_click = (now, x, y)

    def _desktop_double_clicked(self) -> None:
        if desktop.selected_icon_count() == 0:
            self.toggle_docks_hidden()
