"""The settings and about tabs."""

from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

from .. import __version__
from ..core import paths
from ..core.i18n import tr
from . import theme
from .manager_base import ManagerBase
from .manager_common import _ask_string


class SettingsTabMixin(ManagerBase):
    """Methods of ``ManagerWindow`` kept in this module."""

    def _on_profile_changed(self, _event=None) -> None:
        name = self.profile_var.get()
        for index, profile in enumerate(self.app.store.profiles):
            if profile.name == name:
                self.app.switch_profile(index)
                self.selected_id = self.app.store.folders[0].id if self.app.store.folders else None
                self.refresh_docks()
                self.select_folder(self.selected_id)
                self.set_status(tr("Switched to profile ") + name)
                return

    def _new_profile(self) -> None:
        name = _ask_string(self.window, tr("New profile"), tr("Profile name"))
        if not name:
            return
        self.app.add_profile(name)
        self.profile_box.configure(values=self._profile_names())
        self.profile_var.set(self.app.store.active_profile.name)
        self.selected_id = None
        self.refresh_docks()
        self.set_status(tr("Profile {name} created").format(name=name))

    # -- settings tab ------------------------------------------------------
    def _build_settings_tab(self) -> None:
        settings = self.app.store.settings
        self.open_trigger_var = tk.StringVar(value=settings.open_trigger)
        self.delay_var = tk.IntVar(value=settings.hover_delay_ms)
        self.background_var = tk.StringVar(value=settings.panel_background)
        self.panel_theme_var = tk.StringVar(value=settings.panel_theme)
        self.opacity_var = tk.DoubleVar(value=settings.panel_opacity)
        self.icon_size_var = tk.DoubleVar(value=settings.icon_size)
        self.labels_var = tk.BooleanVar(value=settings.show_labels)
        self.archive_var = tk.StringVar(value=settings.archive_mode)
        self.snap_var = tk.BooleanVar(value=settings.snap_to_grid)
        self.animations_var = tk.BooleanVar(value=settings.animations)
        self.hide_dblclick_var = tk.BooleanVar(value=settings.hide_on_double_click)
        self.autostart_var = tk.BooleanVar(value=settings.auto_start)
        self.minimized_var = tk.BooleanVar(value=settings.start_minimized)
        self.attach_var = tk.BooleanVar(value=settings.attach_to_desktop)
        self._settings_ready = False
        self._build_settings_body()
        self._settings_ready = True

    def _build_settings_body(self) -> None:
        tab = self.settings_tab
        canvas = tk.Canvas(tab, bg=theme.BG_ELEVATED, highlightthickness=0, bd=0)
        scroll = ttk.Scrollbar(tab, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        inner = tk.Frame(canvas, bg=theme.BG_ELEVATED)
        canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))

        pad: dict[str, Any] = {"padx": 18, "pady": (14, 4)}

        def section(title: str) -> tk.Frame:
            tk.Label(inner, text=tr(title).upper(), bg=theme.BG_ELEVATED, fg=theme.TEXT_DIM,
                     font=theme.font(8, "bold")).pack(anchor="w", **pad)
            card = tk.Frame(inner, bg=theme.BG_ELEVATED)
            card.pack(fill="x", padx=18, pady=(0, 6))
            return card

        open_card = section("Opening")
        for value, label in (("hover", "Open on hover"), ("click", "Open on click")):
            ttk.Radiobutton(open_card, text=tr(label), value=value, variable=self.open_trigger_var,
                            style="Card.TRadiobutton", command=self._apply_settings).pack(anchor="w", pady=2)
        delay_row = tk.Frame(open_card, bg=theme.BG_ELEVATED)
        delay_row.pack(fill="x", pady=(6, 0))
        tk.Label(delay_row, text=tr("Hover delay (ms)"), bg=theme.BG_ELEVATED, fg=theme.TEXT_MUTED,
                 font=theme.font(9)).pack(side="left")
        spin = ttk.Spinbox(delay_row, from_=0, to=2000, increment=50, textvariable=self.delay_var,
                           width=8, command=self._apply_settings)
        spin.pack(side="right")
        spin.bind("<FocusOut>", lambda _e: self._apply_settings())

        look_card = section("Panel look")
        for value, label in (("translucent", "Translucent"), ("solid", "Solid")):
            ttk.Radiobutton(look_card, text=tr(label), value=value, variable=self.background_var,
                            style="Card.TRadiobutton", command=self._apply_settings).pack(anchor="w", pady=2)
        theme_row = tk.Frame(look_card, bg=theme.BG_ELEVATED)
        theme_row.pack(fill="x", pady=(8, 0))
        tk.Label(theme_row, text=tr("Panel theme"), bg=theme.BG_ELEVATED, fg=theme.TEXT_MUTED,
                 font=theme.font(9)).pack(side="left")
        theme_box = ttk.Combobox(theme_row, textvariable=self.panel_theme_var, state="readonly", width=10,
                                 values=["dark", "light", "auto"])
        theme_box.pack(side="right")
        theme_box.bind("<<ComboboxSelected>>", lambda _e: self._apply_settings())

        self._labelled_scale(look_card, "Opacity", self.opacity_var, 0.35, 1.0, 0.05)
        self._labelled_scale(look_card, "Icon size", self.icon_size_var, 32, 128, 4)

        ttk.Checkbutton(look_card, text=tr("Show item names under icons"), variable=self.labels_var,
                        style="Card.TCheckbutton", command=self._apply_settings).pack(anchor="w", pady=(8, 2))

        behaviour = section("Desktop")
        for value, label in (("move", "Move originals into the archive"), ("copy", "Keep originals where they are")):
            ttk.Radiobutton(behaviour, text=tr(label), value=value, variable=self.archive_var,
                            style="Card.TRadiobutton", command=self._apply_settings).pack(anchor="w", pady=2)
        ttk.Checkbutton(behaviour, text=tr("Align docks when moving them (fine grid)"), variable=self.snap_var,
                        style="Card.TCheckbutton", command=self._apply_settings).pack(anchor="w", pady=(8, 2))
        ttk.Checkbutton(behaviour, text=tr("Double-click the desktop to hide or show the docks"),
                        variable=self.hide_dblclick_var, style="Card.TCheckbutton",
                        command=self._apply_settings).pack(anchor="w", pady=2)
        ttk.Checkbutton(behaviour, text=tr("Animate panels"), variable=self.animations_var,
                        style="Card.TCheckbutton", command=self._apply_settings).pack(anchor="w", pady=2)
        ttk.Checkbutton(behaviour, text=tr("Start MesaDock when I sign in"), variable=self.autostart_var,
                        style="Card.TCheckbutton", command=self._apply_settings).pack(anchor="w", pady=2)
        ttk.Checkbutton(behaviour, text=tr("Start minimised (docks only)"), variable=self.minimized_var,
                        style="Card.TCheckbutton", command=self._apply_settings).pack(anchor="w", pady=(2, 2))
        ttk.Checkbutton(
            behaviour,
            text=tr("Keep docks behind normal windows (desktop layer)"),
            variable=self.attach_var,
            style="Card.TCheckbutton",
            command=self._apply_settings,
        ).pack(anchor="w", pady=(2, 2))
        tk.Label(
            behaviour,
            text=tr("On: docks stay above the wallpaper but behind apps.\n"
                    "Off: docks float above every window."),
            bg=theme.BG_ELEVATED, fg=theme.TEXT_DIM, font=theme.font(8),
            justify="left",
        ).pack(anchor="w", pady=(0, 10))
        ttk.Button(
            behaviour,
            text=tr("Put docks back on the primary screen"),
            style="Ghost.TButton",
            command=self.app.reset_dock_positions,
        ).pack(anchor="w", pady=(0, 14))

    def _labelled_scale(self, parent, label: str, variable, low: float, high: float, step: float) -> None:
        row = tk.Frame(parent, bg=theme.BG_ELEVATED)
        row.pack(fill="x", pady=(8, 0))
        tk.Label(row, text=tr(label), bg=theme.BG_ELEVATED, fg=theme.TEXT_MUTED,
                 font=theme.font(9), width=18, anchor="w").pack(side="left")
        value_label = tk.Label(row, text="", bg=theme.BG_ELEVATED, fg=theme.TEXT,
                               font=theme.font(9), width=6)
        value_label.pack(side="right")

        def on_change(_value=None) -> None:
            value_label.configure(text=f"{variable.get():.2f}" if step < 1 else str(int(variable.get())))
            self._apply_settings()

        scale = ttk.Scale(row, from_=low, to=high, variable=variable, orient="horizontal",
                          style="Card.TScale", command=on_change)
        scale.pack(side="left", fill="x", expand=True, padx=8)
        on_change()

    # -- about tab ---------------------------------------------------------
    def _build_about_tab(self) -> None:
        tab = self.about_tab
        tk.Label(tab, text="MesaDock " + __version__, bg=theme.BG_ELEVATED, fg=theme.TEXT,
                 font=theme.font(16, "bold")).pack(anchor="w", padx=18, pady=(18, 2))
        tk.Label(tab, text=tr("Every shortcut group, one desktop icon."), bg=theme.BG_ELEVATED,
                 fg=theme.TEXT_MUTED, font=theme.font(9)).pack(anchor="w", padx=18)
        tk.Label(tab, text=tr("Data folder"), bg=theme.BG_ELEVATED, fg=theme.TEXT_DIM,
                 font=theme.font(8, "bold")).pack(anchor="w", padx=18, pady=(18, 2))
        tk.Label(tab, text=str(paths.home_dir()), bg=theme.BG_ELEVATED, fg=theme.TEXT_MUTED,
                 font=theme.font(9)).pack(anchor="w", padx=18)

        row = tk.Frame(tab, bg=theme.BG_ELEVATED)
        row.pack(anchor="w", padx=18, pady=(16, 0))
        ttk.Button(row, text=tr("Open data folder"), style="Ghost.TButton",
                   command=self._open_data_folder).pack(side="left")
        ttk.Button(row, text=tr("Restore all archived shortcuts"), style="Ghost.TButton",
                   command=self._restore_archived).pack(side="left", padx=8)

        backup_row = tk.Frame(tab, bg=theme.BG_ELEVATED)
        backup_row.pack(anchor="w", padx=18, pady=(10, 0))
        ttk.Button(backup_row, text=tr("Back up..."), style="Ghost.TButton",
                   command=self._backup).pack(side="left")
        ttk.Button(backup_row, text=tr("Restore a backup..."), style="Ghost.TButton",
                   command=self._restore_backup).pack(side="left", padx=8)
        tk.Label(tab, text=tr("A backup holds every profile, dock, shortcut and setting. One is also made\n"
                              "automatically each day and the last 7 are kept in the data folder."),
                 bg=theme.BG_ELEVATED, fg=theme.TEXT_DIM, font=theme.font(8), justify="left"
                 ).pack(anchor="w", padx=18, pady=(6, 0))

        danger = tk.Frame(tab, bg=theme.BG_ELEVATED)
        danger.pack(anchor="w", padx=18, pady=(26, 0))
        ttk.Button(danger, text=tr("Quit MesaDock"), style="Danger.TButton",
                   command=lambda: self.app.quit("Manager > About > Quit button")).pack(side="left")

    def _apply_settings(self) -> None:
        if not getattr(self, "_settings_ready", True):
            try:
                self.window.after(150, self._apply_settings)
            except tk.TclError:
                pass
            return
        settings = self.app.store.settings
        try:
            settings.open_trigger = self.open_trigger_var.get()
            settings.hover_delay_ms = int(self.delay_var.get())
            settings.panel_background = self.background_var.get()
            settings.panel_theme = self.panel_theme_var.get()
            settings.panel_opacity = float(self.opacity_var.get())
            settings.icon_size = int(self.icon_size_var.get())
            settings.show_labels = bool(self.labels_var.get())
            settings.archive_mode = self.archive_var.get()
            settings.snap_to_grid = bool(self.snap_var.get())
            settings.animations = bool(self.animations_var.get())
            settings.hide_on_double_click = bool(self.hide_dblclick_var.get())
            settings.auto_start = bool(self.autostart_var.get())
            settings.start_minimized = bool(self.minimized_var.get())
            settings.attach_to_desktop = bool(self.attach_var.get())
        except (tk.TclError, ValueError):
            return
        self.app.apply_settings()

    def _backup(self) -> None:
        import time

        path = filedialog.asksaveasfilename(
            parent=self.window, title=tr("Save the backup as"), defaultextension=".zip",
            initialfile="MesaDock-backup-" + time.strftime("%Y%m%d") + ".zip",
            filetypes=[(tr("MesaDock backup"), "*.zip")])
        if path:
            self.app.backup_to(path)

    def _restore_backup(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.window, title=tr("Choose the backup to restore"),
            filetypes=[(tr("MesaDock backup"), "*.zip"), (tr("All files"), "*.*")])
        if not path:
            return
        if not messagebox.askyesno(
                tr("Restore a backup..."),
                tr("Replace the current docks, shortcuts and settings with this backup?\n\n"
                   "What you have now is kept in the data folder, under backups."),
                parent=self.window):
            return
        self.app.restore_from(path)

    def _open_data_folder(self) -> None:
        try:
            os.startfile(str(paths.home_dir()))
        except OSError:
            self.set_status(tr("Could not open ") + str(paths.home_dir()), error=True)

    def _restore_archived(self) -> None:
        restored = self.app.emergency_restore_all()
        self.set_status(tr("Restored {count} archived item(s)").format(count=restored))
