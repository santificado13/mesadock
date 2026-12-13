"""The Manager window: docks, items, settings, profiles and about.

One Toplevel owned by MesaDockApp. It edits the same Store the desktop docks
read from, so every change here is reflected on the desktop immediately.
"""
from __future__ import annotations

import tkinter as tk
from functools import partial
from tkinter import ttk

from PIL import ImageTk

from ..core import i18n
from ..core.i18n import tr
from . import theme
from .manager_common import _ask_string as _ask_string
from .manager_common import classify_target as classify_target
from .manager_common import shorten_target as shorten_target
from .manager_docks import DockTabMixin
from .manager_settings import SettingsTabMixin

WINDOW_SIZE = (1040, 680)
SIDEBAR_WIDTH = 250


class ManagerWindow(DockTabMixin, SettingsTabMixin):
    """The single window where docks are created and configured."""

    def __init__(self, app, select: str | None = None, select_item: str | None = None) -> None:
        self.app = app
        self.selected_id = select
        self.selected_item_id = select_item
        self._closed = False
        self._photos: list[ImageTk.PhotoImage] = []
        self._row_widgets: dict[str, dict] = {}
        self._style_buttons: dict[str, tk.Button] = {}
        self._accent_swatches: dict[str, tk.Canvas] = {}
        self._size_buttons: dict[str, tk.Button] = {}
        self._status_job: str | None = None
        self._drag_item_id: str | None = None

        self.window = tk.Toplevel(app.root)
        self.window.title(tr("MesaDock Manager"))
        theme.apply_window_icon(self.window)
        self.window.geometry(str(WINDOW_SIZE[0]) + "x" + str(WINDOW_SIZE[1]))
        self.window.minsize(880, 560)
        self.window.configure(bg=theme.BG)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.bind("<Escape>", lambda _event: self.close())
        self.window.bind("<Delete>", lambda _event: self._remove_item())
        self.window.bind("<Control-a>", lambda _event: self._add_files())

        # Layout hierarchy:
        # 1. Sidebar on left
        # 2. Status bar at bottom (packed before main so it is NEVER cut off)
        # 3. Main container with tabs
        self._build_sidebar()
        self._build_status()
        self._build_main()

        self.refresh_docks()
        if self.selected_id is None and self.app.store.folders:
            self.selected_id = self.app.store.folders[0].id
        self.select_folder(self.selected_id)
        if select_item:
            self.select_item(select_item)

    # -- sidebar -----------------------------------------------------------
    def _build_sidebar(self) -> None:
        sidebar = tk.Frame(self.window, bg=theme.BG_SIDEBAR, width=SIDEBAR_WIDTH)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        # Title
        title_box = tk.Frame(sidebar, bg=theme.BG_SIDEBAR)
        title_box.pack(fill="x", padx=16, pady=(16, 12))
        tk.Label(title_box, text="MesaDock", bg=theme.BG_SIDEBAR, fg=theme.TEXT,
                 font=theme.font(16, "bold")).pack(anchor="w")
        tk.Label(title_box, text=tr("Manager"), bg=theme.BG_SIDEBAR, fg=theme.TEXT_MUTED,
                 font=theme.font(9)).pack(anchor="w")

        # Docks section header
        head = tk.Frame(sidebar, bg=theme.BG_SIDEBAR)
        head.pack(fill="x", padx=14, pady=(0, 8))
        tk.Label(head, text=tr("DOCKS"), bg=theme.BG_SIDEBAR, fg=theme.TEXT_DIM,
                 font=theme.font(8, "bold")).pack(side="left")
        ttk.Button(head, text=tr("+ New dock"), style="Ghost.TButton",
                   command=self._new_dock).pack(side="right")
        ttk.Button(sidebar, text=tr("+ Folder dock"), style="Ghost.TButton",
                   command=self._new_portal).pack(anchor="e", padx=14, pady=(0, 8))

        # Footer (profile & language)
        footer = tk.Frame(sidebar, bg=theme.BG_SIDEBAR)
        footer.pack(side="bottom", fill="x", padx=14, pady=12)

        ttk.Separator(footer, orient="horizontal").pack(fill="x", pady=(0, 10))

        prof_row = tk.Frame(footer, bg=theme.BG_SIDEBAR)
        prof_row.pack(fill="x")
        tk.Label(prof_row, text=tr("Profile"), bg=theme.BG_SIDEBAR, fg=theme.TEXT_MUTED,
                 font=theme.font(8, "bold")).pack(anchor="w")

        prof_box_row = tk.Frame(prof_row, bg=theme.BG_SIDEBAR)
        prof_box_row.pack(fill="x", pady=(3, 8))
        self.profile_var = tk.StringVar(value=self.app.store.active_profile.name)
        self.profile_box = ttk.Combobox(prof_box_row, textvariable=self.profile_var, state="readonly",
                                        width=12, values=self._profile_names())
        self.profile_box.pack(side="left", fill="x", expand=True)
        self.profile_box.bind("<<ComboboxSelected>>", self._on_profile_changed)
        ttk.Button(prof_box_row, text="+", width=3, style="Ghost.TButton",
                   command=self._new_profile).pack(side="left", padx=(4, 0))

        # Language segment PT | EN
        lang_row = tk.Frame(footer, bg=theme.BG_SIDEBAR)
        lang_row.pack(fill="x")
        tk.Label(lang_row, text=tr("Language"), bg=theme.BG_SIDEBAR, fg=theme.TEXT_MUTED,
                 font=theme.font(8, "bold")).pack(side="left")
        self._build_lang_segment(lang_row)

        # Middle scrollable dock list
        wrapper = tk.Frame(sidebar, bg=theme.BG_SIDEBAR)
        wrapper.pack(fill="both", expand=True, padx=8, pady=(0, 4))
        self.dock_canvas = tk.Canvas(wrapper, bg=theme.BG_SIDEBAR, highlightthickness=0, bd=0)
        scroll = ttk.Scrollbar(wrapper, orient="vertical", command=self.dock_canvas.yview)
        self.dock_canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.dock_canvas.pack(side="left", fill="both", expand=True)
        self.dock_list = tk.Frame(self.dock_canvas, bg=theme.BG_SIDEBAR)
        self._dock_window = self.dock_canvas.create_window((0, 0), window=self.dock_list, anchor="nw")
        self.dock_list.bind(
            "<Configure>",
            lambda _e: self.dock_canvas.configure(scrollregion=self.dock_canvas.bbox("all")),
        )
        self.dock_canvas.bind("<Configure>", self._resize_dock_list)

    def _build_lang_segment(self, parent: tk.Frame) -> None:
        frame = tk.Frame(parent, bg=theme.BG_SIDEBAR)
        frame.pack(side="right")
        current_lang = i18n.get_lang()
        for code, label in (("pt", "PT"), ("en", "EN")):
            active = (code == current_lang)
            btn = tk.Button(
                frame,
                text=label,
                bg=theme.ACCENT if active else theme.BG_INPUT,
                fg="#08111f" if active else theme.TEXT_MUTED,
                font=theme.font(8, "bold" if active else "normal"),
                relief="flat",
                bd=0,
                padx=8,
                pady=2,
                cursor="hand2",
                command=partial(self._switch_lang, code),
            )
            btn.pack(side="left", padx=1)

    def _switch_lang(self, code: str) -> None:
        if code != i18n.get_lang():
            i18n.set_lang(code)
            self.app.store.settings.language = code
            self.app.touch()
            self.window.destroy()
            self.app.closed_manager()
            self.app.open_manager(select=self.selected_id, select_item=self.selected_item_id)

    def _profile_names(self) -> list[str]:
        return [profile.name for profile in self.app.store.profiles]

    def _resize_dock_list(self, event) -> None:
        self.dock_canvas.itemconfigure(self._dock_window, width=event.width)

    # -- status bar --------------------------------------------------------
    def _build_status(self) -> None:
        bar = tk.Frame(self.window, bg=theme.BG_SIDEBAR, height=28)
        bar.pack(side="bottom", fill="x")
        bar.pack_propagate(False)
        self.status_label = tk.Label(bar, text=tr("Ready"), bg=theme.BG_SIDEBAR,
                                     fg=theme.TEXT_MUTED, font=theme.font(8), anchor="w")
        self.status_label.pack(side="left", padx=16, pady=5)

    def set_status(self, message: str, error: bool = False) -> None:
        if self._closed:
            return
        try:
            self.status_label.configure(text=tr(message), fg=theme.DANGER if error else theme.TEXT_MUTED)
        except tk.TclError:
            return
        if self._status_job is not None:
            try:
                self.window.after_cancel(self._status_job)
            except tk.TclError:
                pass
        self._status_job = self.window.after(6000, lambda: self.set_status(tr("Ready")))

    # -- main container ----------------------------------------------------
    def _build_main(self) -> None:
        main = tk.Frame(self.window, bg=theme.BG)
        main.pack(side="left", fill="both", expand=True, padx=16, pady=12)

        self.tabs = ttk.Notebook(main)
        self.tabs.pack(fill="both", expand=True)

        self.dock_tab = tk.Frame(self.tabs, bg=theme.BG_ELEVATED)
        self.settings_tab = tk.Frame(self.tabs, bg=theme.BG_ELEVATED)
        self.about_tab = tk.Frame(self.tabs, bg=theme.BG_ELEVATED)
        self.tabs.add(self.dock_tab, text="  " + tr("Dock") + "  ")
        self.tabs.add(self.settings_tab, text="  " + tr("Settings") + "  ")
        self.tabs.add(self.about_tab, text="  " + tr("About") + "  ")

        self._build_dock_tab()
        self._build_settings_tab()
        self._build_about_tab()

    # -- window ------------------------------------------------------------
    def show(self) -> None:
        if self._closed:
            return
        try:
            self.window.deiconify()
            self.window.lift()
            self.window.focus_force()
            self.refresh_docks()
            self.select_folder(self.selected_id)
            self.profile_box.configure(values=self._profile_names())
        except tk.TclError:
            pass

    def show_tab(self, name: str) -> None:
        tabs = {"dock": self.dock_tab, "settings": self.settings_tab, "about": self.about_tab}
        target = tabs.get(name.lower())
        if target is not None:
            self.tabs.select(target)

    def is_alive(self) -> bool:
        if self._closed:
            return False
        try:
            return bool(self.window.winfo_exists())
        except tk.TclError:
            return False

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.window.destroy()
        except tk.TclError:
            pass
        self.app.closed_manager()
