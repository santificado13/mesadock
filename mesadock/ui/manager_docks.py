"""The dock tab of the Manager window."""

from __future__ import annotations

import tkinter as tk
from functools import partial
from tkinter import filedialog, messagebox, ttk

from ..core import archive as archive_mod
from ..core import icons as icon_art
from ..core.i18n import tr
from ..core.models import DOCK_STYLE_LABELS, DOCK_STYLES
from . import theme
from .images import folder_source, item_source
from .manager_base import ManagerBase
from .manager_common import _ask_string, classify_target, shorten_target


class DockTabMixin(ManagerBase):
    """Methods of ``ManagerWindow`` kept in this module."""

    def _build_dock_tab(self) -> None:
        tab = self.dock_tab

        # Header: Icon (44px), editable Name, Subtitle ("N atalhos"), and "Excluir dock" on right
        head = tk.Frame(tab, bg=theme.BG_ELEVATED)
        head.pack(fill="x", padx=20, pady=(16, 10))

        icon_button = tk.Button(
            head,
            bg=theme.BG_INPUT,
            activebackground=theme.BORDER,
            bd=0,
            highlightthickness=1,
            highlightbackground=theme.BORDER,
            cursor="hand2",
            command=self._choose_icon,
            width=44,
            height=44,
        )
        icon_button.pack(side="left", padx=(0, 14))
        self.icon_button = icon_button

        titles = tk.Frame(head, bg=theme.BG_ELEVATED)
        titles.pack(side="left", fill="x", expand=True)
        self.name_var = tk.StringVar()
        name_entry = ttk.Entry(titles, textvariable=self.name_var, font=theme.font(14, "bold"))
        name_entry.pack(fill="x")
        self.name_entry = name_entry
        name_entry.bind("<FocusOut>", lambda _e: self._rename_dock())
        name_entry.bind("<Return>", lambda _e: self._rename_dock())
        self.item_count_label = tk.Label(titles, text="", bg=theme.BG_ELEVATED,
                                         fg=theme.TEXT_MUTED, font=theme.font(9))
        self.item_count_label.pack(anchor="w", pady=(3, 0))

        # Discreet Danger Delete dock button
        ttk.Button(head, text=tr("Delete dock"), style="Danger.TButton",
                   command=self._delete_dock).pack(side="right", padx=(12, 0))

        # Expand style segmented buttons
        style_frame = tk.Frame(tab, bg=theme.BG_ELEVATED)
        style_frame.pack(fill="x", padx=20, pady=(0, 12))
        tk.Label(style_frame, text=tr("Expand style") + ":", bg=theme.BG_ELEVATED,
                 fg=theme.TEXT_MUTED, font=theme.font(9)).pack(side="left", padx=(0, 10))

        self.style_var = tk.StringVar()
        style_seg = tk.Frame(style_frame, bg=theme.BG_INPUT)
        style_seg.pack(side="left")

        self._style_buttons.clear()
        for style_key in DOCK_STYLES:
            style_label = tr(DOCK_STYLE_LABELS.get(style_key, style_key))
            btn = tk.Button(
                style_seg,
                text=style_label,
                relief="flat",
                bd=0,
                padx=10,
                pady=4,
                font=theme.font(9),
                cursor="hand2",
                command=partial(self._on_style_button_clicked, style_key),
            )
            btn.pack(side="left", padx=1, pady=1)
            self._style_buttons[style_key] = btn

        # Look: accent colour, icon size and icon tinting of this dock
        look = tk.Frame(tab, bg=theme.BG_ELEVATED)
        look.pack(fill="x", padx=20, pady=(0, 12))
        tk.Label(look, text=tr("Colour") + ":", bg=theme.BG_ELEVATED, fg=theme.TEXT_MUTED,
                 font=theme.font(9)).pack(side="left", padx=(0, 8))
        self._accent_swatches.clear()
        for accent_key in ("",) + tuple(icon_art.ACCENTS):
            swatch = tk.Canvas(look, width=22, height=22, bg=theme.BG_ELEVATED, highlightthickness=0,
                               bd=0, cursor="hand2")
            swatch.pack(side="left", padx=2)
            swatch.bind("<Button-1>", partial(self._on_accent_clicked, accent_key))
            self._accent_swatches[accent_key] = swatch

        tk.Label(look, text=tr("Size") + ":", bg=theme.BG_ELEVATED, fg=theme.TEXT_MUTED,
                 font=theme.font(9)).pack(side="left", padx=(18, 8))
        size_seg = tk.Frame(look, bg=theme.BG_INPUT)
        size_seg.pack(side="left")
        self._size_buttons.clear()
        for size_key, size_label in (("small", "Small"), ("medium", "Medium"), ("large", "Large")):
            size_btn = tk.Button(size_seg, text=tr(size_label), relief="flat", bd=0, padx=10, pady=4,
                                 font=theme.font(9), cursor="hand2",
                                 command=partial(self._on_size_clicked, size_key))
            size_btn.pack(side="left", padx=1, pady=1)
            self._size_buttons[size_key] = size_btn

        self.tint_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(look, text=tr("Tint the icons"), variable=self.tint_var, style="Card.TCheckbutton",
                        command=self._on_tint_toggled).pack(side="left", padx=(18, 0))

        # Automatic rules: new desktop items whose name matches go into this dock
        rules_row = tk.Frame(tab, bg=theme.BG_ELEVATED)
        rules_row.pack(fill="x", padx=20, pady=(0, 12))
        tk.Label(rules_row, text=tr("Rules") + ":", bg=theme.BG_ELEVATED, fg=theme.TEXT_MUTED,
                 font=theme.font(9)).pack(side="left", padx=(0, 8))
        self.rules_var = tk.StringVar()
        self.rules_entry = ttk.Entry(rules_row, textvariable=self.rules_var, width=34)
        self.rules_entry.pack(side="left")
        self.rules_entry.bind("<Return>", lambda _e: self._save_rules())
        self.rules_entry.bind("<FocusOut>", lambda _e: self._save_rules())
        tk.Label(rules_row, text=tr("new desktop items. E.g. *.pdf, report*"),
                 bg=theme.BG_ELEVATED, fg=theme.TEXT_DIM, font=theme.font(8)).pack(side="left", padx=(10, 0))

        # Actions bar: "Add shortcuts..." as the ONLY Accent action
        actions = tk.Frame(tab, bg=theme.BG_ELEVATED)
        actions.pack(fill="x", padx=20, pady=(0, 12))
        ttk.Button(actions, text=tr("Add shortcuts..."), style="Accent.TButton",
                   command=self._add_files).pack(side="left")
        ttk.Button(actions, text=tr("Add web link..."), style="Ghost.TButton",
                   command=self._add_link).pack(side="left", padx=8)
        ttk.Button(actions, text=tr("Add desktop shortcuts"), style="Ghost.TButton",
                   command=self._add_desktop_shortcuts).pack(side="left")

        # Items Table
        table = tk.Frame(tab, bg=theme.BG_ELEVATED)
        columns = ("kind", "target")
        self.items = ttk.Treeview(table, columns=columns, show="tree headings", selectmode="extended")
        self.items.heading("#0", text=tr("Item"), anchor="w")
        self.items.heading("kind", text=tr("Type"), anchor="w")
        self.items.heading("target", text=tr("Target"), anchor="w")
        # "Type" also shows the item's tab ("App  ·  Office"), so it needs the room.
        self.items.column("#0", width=230, minwidth=160, anchor="w")
        self.items.column("kind", width=170, minwidth=90, anchor="w")
        self.items.column("target", width=310, minwidth=180, anchor="w")

        scroll = ttk.Scrollbar(table, orient="vertical", command=self.items.yview)
        self.items.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.items.pack(side="left", fill="both", expand=True)

        self.items.bind("<Double-1>", lambda _e: self._open_selected_item())
        self.items.bind("<<TreeviewSelect>>", self._on_item_selected)

        # Drag-and-drop reordering
        self.items.bind("<ButtonPress-1>", self._on_tree_press, add="+")
        self.items.bind("<ButtonRelease-1>", self._on_tree_release, add="+")

        # Bottom row: small up/down arrow buttons, small Open and Remove buttons
        # The button row is packed first, at the bottom, so the table (which takes
        # all spare height) can never push it out of a short window.
        row = tk.Frame(tab, bg=theme.BG_ELEVATED)
        row.pack(side="bottom", fill="x", padx=20, pady=(0, 14))
        table.pack(fill="both", expand=True, padx=20, pady=(0, 8))
        ttk.Button(row, text="▲", width=3, style="Ghost.TButton",
                   command=lambda: self._move_item(-1)).pack(side="left")
        ttk.Button(row, text="▼", width=3, style="Ghost.TButton",
                   command=lambda: self._move_item(1)).pack(side="left", padx=(4, 8))
        ttk.Button(row, text=tr("Open"), style="Ghost.TButton",
                   command=self._open_selected_item).pack(side="left")
        ttk.Button(row, text=tr("Icon..."), style="Ghost.TButton",
                   command=self._choose_item_icon).pack(side="left", padx=(4, 0))
        self._tab_button = ttk.Button(row, text=tr("Tab..."), style="Ghost.TButton",
                                      command=self._choose_item_tab)
        self._tab_button.pack(side="left", padx=(4, 0))
        ttk.Button(row, text=tr("Remove"), style="Danger.TButton",
                   command=self._remove_item).pack(side="right")

    def _save_rules(self) -> None:
        if not hasattr(self, "rules_var"):
            return
        folder = self._selected_folder()
        if folder is None or folder.portal:
            return
        if self.rules_var.get().strip() == (folder.rules or ""):
            return
        saved = self.app.set_dock_rules(folder.id, self.rules_var.get())
        self.rules_var.set(saved)
        self.set_status(tr("Rules saved") if saved else tr("Rules removed"))

    def _choose_item_tab(self) -> None:
        """Menu with the dock's tabs for every selected item (Ctrl/Shift+click
        selects several at once)."""
        folder = self._selected_folder()
        selection = self.items.selection()
        if folder is None or not selection:
            self.set_status(tr("Select an item first"), error=True)
            return
        items = [item for item in (folder.item_by_id(i) for i in selection) if item is not None]
        menu = self.app.tab_menu(folder, items, parent=self.window)
        button = self._tab_button
        self.app._popup(menu, button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())
        self._refresh_items()
        for item_id in selection:
            if self.items.exists(item_id):
                self.items.selection_add(item_id)

    def _choose_item_icon(self) -> None:
        folder = self.app.store.folder_by_id(self.selected_id or "")
        selection = self.items.selection()
        if folder is None or not selection:
            self.set_status(tr("Select an item first"), error=True)
            return
        item_id = selection[0]
        self.app.choose_item_icon(folder.id, item_id, parent=self.window)
        self._refresh_items()
        if self.items.exists(item_id):
            self.items.selection_set(item_id)

    def _update_style_buttons(self, active_style: str) -> None:
        for style_key, btn in self._style_buttons.items():
            if style_key == active_style:
                btn.configure(bg=theme.ACCENT, fg="#08111f", font=theme.font(9, "bold"))
            else:
                btn.configure(bg=theme.BG_INPUT, fg=theme.TEXT_MUTED, font=theme.font(9))

    def _update_look_controls(self, folder) -> None:
        current = folder.accent if folder.accent in icon_art.ACCENTS else ""
        style_key = "portal" if folder.portal else folder.style
        automatic = icon_art.ACCENTS[icon_art.STYLE_COLOURS.get(style_key, "blue")]
        for key, swatch in self._accent_swatches.items():
            swatch.delete("all")
            rgb = icon_art.ACCENTS[key] if key else automatic
            colour = theme.rgb_to_hex(rgb)
            if key == current:
                swatch.create_oval(1, 1, 21, 21, outline=theme.TEXT, width=2)
            swatch.create_oval(5, 5, 17, 17, fill=colour, outline=colour)
            if not key:  # "automatic": follows the dock style
                swatch.create_text(11, 11, text="A", fill="#08111f", font=theme.font(7, "bold"))
        sizes = self.app.DOCK_SIZES
        nearest = min(sizes, key=lambda name: abs(sizes[name] - int(folder.icon_size or 64)))
        for key, button in self._size_buttons.items():
            if key == nearest:
                button.configure(bg=theme.ACCENT, fg="#08111f", font=theme.font(9, "bold"))
            else:
                button.configure(bg=theme.BG_INPUT, fg=theme.TEXT_MUTED, font=theme.font(9))
        self.tint_var.set(bool(folder.tint))

    def _selected_folder(self):
        return self.app.store.folder_by_id(self.selected_id or "")

    def _on_accent_clicked(self, accent: str, _event: object = None) -> None:
        folder = self._selected_folder()
        if folder is not None:
            self.app.set_dock_look(folder.id, accent=accent)

    def _on_size_clicked(self, size_key: str) -> None:
        folder = self._selected_folder()
        if folder is not None:
            self.app.set_dock_look(folder.id, size=self.app.DOCK_SIZES[size_key])

    def _on_tint_toggled(self) -> None:
        folder = self._selected_folder()
        if folder is not None:
            self.app.set_dock_look(folder.id, tint=bool(self.tint_var.get()))

    def _on_style_button_clicked(self, style: str) -> None:
        folder = self.app.store.folder_by_id(self.selected_id or "")
        if folder is None:
            return
        self.app.set_dock_style(folder.id, style)
        self.style_var.set(DOCK_STYLE_LABELS.get(style, style))
        self._update_style_buttons(style)
        self.refresh_docks()
        self.set_status(tr("Style set to ") + tr(DOCK_STYLE_LABELS.get(style, style)))

    # -- drag and drop on treeview -----------------------------------------
    def _on_tree_press(self, event) -> None:
        self._drag_item_id = self.items.identify_row(event.y)

    def _on_tree_release(self, event) -> None:
        target_id = self.items.identify_row(event.y)
        source_id = self._drag_item_id
        self._drag_item_id = None
        if source_id and target_id and source_id != target_id:
            folder = self.app.store.folder_by_id(self.selected_id or "")
            if folder:
                ids = [i.id for i in folder.items]
                if source_id in ids and target_id in ids:
                    from_idx = ids.index(source_id)
                    to_idx = ids.index(target_id)
                    folder.items.insert(to_idx, folder.items.pop(from_idx))
                    self.app.touch()
                    self._refresh_items()
                    self.items.selection_set(source_id)
                    dock = self.app.docks.get(folder.id)
                    if dock is not None:
                        dock.refresh()

    # -- dock list ---------------------------------------------------------
    def refresh_docks(self) -> None:
        for child in self.dock_list.winfo_children():
            child.destroy()
        self._row_widgets.clear()
        self._photos.clear()

        for folder in self.app.store.folders:
            count = len(folder.items)
            is_empty = (count == 0)

            row = tk.Frame(self.dock_list, bg=theme.BG_SIDEBAR, cursor="hand2")
            row.pack(fill="x", pady=2, padx=4)

            try:
                photo = self.app.images.photo(folder_source(folder), 28)
                self._photos.append(photo)
                icon = tk.Label(row, image=photo, bg=theme.BG_SIDEBAR)
                icon.pack(side="left", padx=(8, 8), pady=6)
                icon.bind("<Button-1>", partial(self.select_folder, folder.id))
            except Exception:
                icon = None

            text = tk.Frame(row, bg=theme.BG_SIDEBAR)
            text.pack(side="left", fill="x", expand=True)
            name_fg = theme.TEXT_DIM if is_empty else theme.TEXT
            name = tk.Label(text, text=folder.name, bg=theme.BG_SIDEBAR, fg=name_fg,
                            font=theme.font(10, "normal" if is_empty else "bold"), anchor="w")
            name.pack(anchor="w", pady=(5, 0))

            style_name = tr(DOCK_STYLE_LABELS.get(folder.style, folder.style))
            meta = tk.Label(text, text=style_name, bg=theme.BG_SIDEBAR,
                            fg=theme.TEXT_DIM, font=theme.font(8), anchor="w")
            meta.pack(anchor="w", pady=(0, 5))

            # Pill badge with count
            pill_bg = theme.BG_INPUT if not is_empty else theme.BG_SIDEBAR
            pill_fg = theme.ACCENT if not is_empty else theme.TEXT_DIM
            pill = tk.Label(row, text=str(count), bg=pill_bg, fg=pill_fg,
                            font=theme.font(8, "bold"), padx=6, pady=2)
            pill.pack(side="right", padx=(4, 8))

            for widget in (row, text, name, meta, pill):
                widget.bind("<Button-1>", partial(self.select_folder, folder.id))

            self._row_widgets[folder.id] = {
                "row": row,
                "text": text,
                "name": name,
                "meta": meta,
                "pill": pill,
                "icon": icon,
            }

        if not self.app.store.folders:
            tk.Label(self.dock_list, text=tr("No docks yet.\nClick + New dock to start."),
                     bg=theme.BG_SIDEBAR, fg=theme.TEXT_DIM, font=theme.font(9),
                     justify="left").pack(anchor="w", padx=14, pady=18)
        self._highlight_selected()

    def _highlight_selected(self) -> None:
        for folder_id, widgets in self._row_widgets.items():
            active = (folder_id == self.selected_id)
            colour = theme.ACCENT_SOFT if active else theme.BG_SIDEBAR
            row = widgets["row"]
            row.configure(bg=colour)
            widgets["text"].configure(bg=colour)
            widgets["name"].configure(bg=colour)
            widgets["meta"].configure(bg=colour)
            if widgets["icon"]:
                widgets["icon"].configure(bg=colour)
            if active:
                widgets["pill"].configure(bg=theme.blend(theme.ACCENT_SOFT, theme.ACCENT, 0.3), fg=theme.TEXT)
            else:
                folder = self.app.store.folder_by_id(folder_id)
                count = len(folder.items) if folder else 0
                widgets["pill"].configure(bg=theme.BG_INPUT if count else theme.BG_SIDEBAR,
                                          fg=theme.ACCENT if count else theme.TEXT_DIM)

    def select_folder(self, folder_id: str | None, _event: object = None) -> None:
        if folder_id is None:
            return
        folder = self.app.store.folder_by_id(folder_id)
        if folder is None:
            return
        if self.selected_id and self.selected_id != folder.id:
            # Typed rules are saved on focus-out, which a click on another dock
            # does not always cause: save them before the field is refilled.
            self._save_rules()
        self.selected_id = folder.id
        self.name_var.set(folder.name)
        self.style_var.set(DOCK_STYLE_LABELS.get(folder.style, folder.style))
        self._update_style_buttons(folder.style)
        self._update_look_controls(folder)
        self.rules_var.set(folder.rules or "")
        self.rules_entry.configure(state="disabled" if folder.portal else "normal")
        self._refresh_icon()
        count = len(folder.items)
        sub_text = f"{count} " + (tr("1 shortcut") if count == 1 else tr(" shortcuts"))
        if folder.portal:
            sub_text += "  \u00b7  " + tr("shows the folder ") + folder.portal
        self.item_count_label.configure(text=sub_text)
        self._refresh_items()
        self._highlight_selected()

    def select_item(self, item_id: str) -> None:
        if self.items.exists(item_id):
            self.items.selection_set(item_id)
            self.items.see(item_id)

    def _refresh_icon(self) -> None:
        folder = self.app.store.folder_by_id(self.selected_id or "")
        if folder is None:
            return
        try:
            photo = self.app.images.photo(folder_source(folder), 44)
            self._photos.append(photo)
            self.icon_button.configure(image=photo, text="")
        except Exception:
            self.icon_button.configure(image="", text="icon")

    def _refresh_items(self) -> None:
        self.items.delete(*self.items.get_children())
        folder = self.app.store.folder_by_id(self.selected_id or "")
        if folder is None:
            return
        for item in folder.items:
            try:
                photo = self.app.images.photo(item_source(item), 20)
                self._photos.append(photo)
            except Exception:
                photo = None
            target = item.target or item.path
            shortened = shorten_target(target)
            kind_label = classify_target(target, item.kind)
            if item.tab:
                kind_label += "  \u00b7  " + item.tab
            self.items.insert("", "end", iid=item.id, text=" " + item.name,
                              values=(kind_label, shortened), image=photo or "")
        if self.selected_item_id and self.items.exists(self.selected_item_id):
            self.items.selection_set(self.selected_item_id)

    # -- actions -----------------------------------------------------------
    def _new_portal(self) -> None:
        folder = self.app.prompt_new_portal(parent=self.window)
        if folder is None:
            return
        self.refresh_docks()
        self.select_folder(folder.id)
        self.set_status(tr("Dock \"{name}\" created.").format(name=folder.name))

    def _new_dock(self) -> None:
        name = _ask_string(self.window, tr("New dock"), tr("Name this dock:"))
        name = (name or "").strip()
        if not name:
            self.set_status(tr("Dock creation cancelled."))
            return
        folder = self.app.add_dock(name, "grid")
        self.refresh_docks()
        self.select_folder(folder.id)
        self.set_status(tr("Dock \"{name}\" created.").format(name=folder.name))

    def _delete_dock(self) -> None:
        folder = self.app.store.folder_by_id(self.selected_id or "")
        if folder is None:
            return
        if not messagebox.askyesno(tr("Delete dock"), f"{tr('Delete')} \"{folder.name}\"?", parent=self.window):
            return
        self.app.remove_dock(folder.id, restore=True)
        self.selected_id = self.app.store.folders[0].id if self.app.store.folders else None
        self.refresh_docks()
        self.select_folder(self.selected_id)
        self.set_status(tr("Dock deleted"))

    def _rename_dock(self) -> None:
        folder = self.app.store.folder_by_id(self.selected_id or "")
        if folder is None:
            return
        name = self.name_var.get().strip()
        if name and name != folder.name:
            self.app.rename_dock(folder.id, name)
            self.refresh_docks()
            self.set_status(tr("Renamed to ") + name)

    def _on_style_changed(self, _event=None) -> None:
        folder = self.app.store.folder_by_id(self.selected_id or "")
        if folder is None:
            return
        label = self.style_var.get()
        for style, style_label in DOCK_STYLE_LABELS.items():
            if style_label == label or tr(style_label) == label:
                self.app.set_dock_style(folder.id, style)
                self._update_style_buttons(style)
                self.refresh_docks()
                self.set_status(tr("Style set to ") + tr(style_label))
                return

    def _choose_icon(self) -> None:
        folder = self.app.store.folder_by_id(self.selected_id or "")
        if folder is None:
            return
        path = filedialog.askopenfilename(
            parent=self.window,
            title=tr("Choose a dock icon"),
            filetypes=[("Images", "*.png *.ico *.jpg *.jpeg *.bmp"), ("All files", "*.*")],
        )
        if not path:
            return
        self.app.set_dock_icon(folder.id, path)
        self._refresh_icon()
        self.set_status(tr("Icon updated"))

    def _add_files(self) -> None:
        folder = self.app.store.folder_by_id(self.selected_id or "")
        if folder is None:
            return
        files = filedialog.askopenfilenames(
            parent=self.window,
            title=tr("Add shortcuts and files"),
            filetypes=[(tr("Shortcuts"), "*.lnk *.url"), (tr("All files"), "*.*")],
        )
        if not files:
            return
        added = self.app.add_paths_to_dock(folder.id, list(files))
        self._after_items_changed(added)

    def _add_desktop_shortcuts(self) -> None:
        folder = self.app.store.folder_by_id(self.selected_id or "")
        if folder is None:
            return
        shortcuts = [str(path) for path in archive_mod.desktop_shortcuts()]
        if not shortcuts:
            self.set_status(tr("No shortcuts found on the desktop"), error=True)
            return
        if self.app.store.settings.archive_mode == "move":
            if not messagebox.askyesno(
                tr("Add desktop shortcuts"),
                tr("Add {count} desktop shortcut(s) to \"{name}\"?").format(count=len(shortcuts), name=folder.name),
                parent=self.window,
            ):
                self.set_status(tr("Cancelled. Nothing was moved."))
                return
        added = self.app.add_paths_to_dock(folder.id, shortcuts)
        self._after_items_changed(added)

    def _add_link(self) -> None:
        folder = self.app.store.folder_by_id(self.selected_id or "")
        if folder is None:
            return
        url = _ask_string(self.window, tr("Add web link..."), tr("Address (https://...)"))
        if not url:
            return
        if self.app.add_url_to_dock(folder.id, url):
            self._after_items_changed(1)

    def _after_items_changed(self, added: int) -> None:
        self.refresh_docks()
        self.select_folder(self.selected_id)
        if added:
            self.set_status(f"{added} " + (tr("item") if added == 1 else tr("items")))

    def _open_selected_item(self) -> None:
        folder = self.app.store.folder_by_id(self.selected_id or "")
        selection = self.items.selection()
        if folder is None or not selection:
            return
        item = folder.item_by_id(selection[0])
        if item is not None:
            self.app.launch_item(folder, item)

    def _move_item(self, delta: int) -> None:
        folder = self.app.store.folder_by_id(self.selected_id or "")
        selection = self.items.selection()
        if folder is None or not selection:
            return
        if folder.portal:
            self.set_status(tr("A folder dock follows the order of its folder"), error=True)
            return
        folder.move_item(selection[0], delta)
        self.app.touch()
        self._refresh_items()
        self.items.selection_set(selection[0])
        dock = self.app.docks.get(folder.id)
        if dock is not None:
            dock.refresh()

    def _remove_item(self) -> None:
        folder = self.app.store.folder_by_id(self.selected_id or "")
        selection = self.items.selection()
        if folder is None or not selection:
            return
        item = folder.item_by_id(selection[0])
        if item is None:
            return
        if folder.portal:
            self.set_status(tr("This dock shows a folder. Remove the file from the folder itself."), error=True)
            return
        if not messagebox.askyesno(
            tr("Remove"),
            f"{tr('Remove')} \"{item.name}\"?",
            parent=self.window,
        ):
            return
        self.app.remove_item(folder.id, item.id, restore=True)
        self._after_items_changed(0)
        self.set_status(tr("Item removed; original restored if it was archived"))

    def _on_item_selected(self, _event=None) -> None:
        selection = self.items.selection()
        self.selected_item_id = selection[0] if selection else None
