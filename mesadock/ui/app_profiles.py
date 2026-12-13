"""Profiles: backup, restore, reload, rotate."""

from __future__ import annotations

import logging
import os

from .. import __version__
from ..core import backup as backup_mod
from ..core.i18n import set_lang, tr
from ..core.store import Store
from ..win32 import shell
from .app_base import AppBase


class ProfilesMixin(AppBase):
    """Methods of ``MesaDockApp`` kept in this module."""

    # -- backup ---------------------------------------------------------------
    def backup_to(self, destination: str) -> bool:
        """Save everything now and write a backup zip to ``destination``."""
        try:
            self.store.save()
            backup_mod.create(destination, version=__version__)
        except Exception as exc:
            self.notify(tr("Could not create the backup: ") + str(exc), error=True)
            return False
        self.notify(tr("Backup saved: ") + os.path.basename(str(destination)))
        return True

    def restore_from(self, source: str) -> bool:
        """Replace docks, items and settings with a backup, then reload."""
        try:
            backup_mod.read_manifest(source)
            self.store.save()
            kept = backup_mod.restore(source)
        except Exception as exc:
            self.notify(tr("Could not restore the backup: ") + str(exc), error=True)
            return False
        logging.getLogger("mesadock").info("restored %s; previous state kept in %s", source, kept)
        self.reload_store()
        if self.store.last_error:
            self.notify(tr("Could not restore the backup: ") + str(self.store.last_error), error=True)
            return False
        self.notify(tr("Backup restored"))
        return True

    def reload_store(self) -> None:
        """Read the database again and rebuild every dock from it."""
        self._cancel_timer("open")
        self._cancel_timer("close")
        if self.search is not None:
            self.search.close()
        for panel in list(self.panels.values()):
            panel.hide(animate=False)
        self.panels.clear()
        for dock in list(self.docks.values()):
            dock.destroy()
        self.docks.clear()
        self.store = Store().load()
        if self.store.settings.language:
            set_lang(self.store.settings.language)
        self.images.clear()
        self._portal_signatures.clear()
        self._quiet_desktop()
        self.sync_docks()
        try:
            if shell.is_windows() and self.store.settings.auto_start != shell.autostart_enabled():
                shell.set_autostart(self.store.settings.auto_start)
        except Exception:
            pass
        if self.manager is not None and self.manager.is_alive():
            self.manager.close()
            self.open_manager()

    def next_profile(self) -> None:
        """Switch to the following profile (wraps around)."""
        count = len(self.store.profiles)
        if count < 2:
            return
        self.switch_profile((self.store.active_profile_index + 1) % count)
        if self.manager is not None and self.manager.is_alive():
            self.manager.close()
            self.open_manager()
