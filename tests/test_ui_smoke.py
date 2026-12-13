"""UI smoke tests: Tk really builds the docks, panels and Manager.

These run headless-ish: the desktop integration is disabled by conftest and the
data folder is temporary, but real Tk windows are created when a display exists.
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest

tk = pytest.importorskip("tkinter")
tkfont = pytest.importorskip("tkinter.font")


@pytest.fixture(scope="module")
def tk_available():
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display available for Tk")
    root.destroy()
    return True


def _make_app(home, tk_available):
    from mesadock.core.models import DockFolder, DockItem
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp

    store = Store()
    folder = DockFolder(name="Work", style="grid", position=(40, 80))
    folder.add_item(DockItem(name="Notepad", kind="shortcut", target="C:/Windows/notepad.exe"))
    folder.add_item(DockItem(name="Site", kind="url", target="https://example.com"))
    store.profiles[0].folders = [folder]
    store.save()
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    app.root.update()
    return app, folder


def test_app_builds_docks_panels_and_manager(home, tk_available):
    app, folder = _make_app(home, tk_available)
    try:
        assert folder.id in app.docks
        dock = app.docks[folder.id]
        assert dock.rect()[2] > 0 and dock.rect()[3] > 0

        app.pin_panels(True)
        app.open_panel(folder)
        app.root.update()
        panel = app.panels.get(folder.id)
        assert panel is not None and panel.is_alive()
        assert panel.layout.count == 2
        assert panel.layout.width > 0 and panel.layout.height > 0

        app.open_manager()
        app.root.update()
        assert app.manager is not None and app.manager.is_alive()
        app.manager.close()
        assert app.manager is None

        app.close_panel(folder.id)
        app.root.update()
        assert folder.id not in app.panels
    finally:
        app.quit()
        assert app._running is False


def test_every_style_opens_a_panel(home, tk_available):
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp

    store = Store()
    folders = []
    for index, style in enumerate(("grid", "column", "row", "fan", "ring")):
        folder = DockFolder(name=style, style=style, position=(40, 80 + index * 120))
        folders.append(folder)
    store.profiles[0].folders = folders
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    app.pin_panels(True)
    try:
        app.root.update()
        for folder in folders:
            app.open_panel(folder)
            app.root.update()
            panel = app.panels.get(folder.id)
            assert panel is not None and panel.is_alive()
            assert panel.layout.count == 0  # an empty dock still renders
            assert panel.layout.width > 20 and panel.layout.height > 20
            app.close_panel(folder.id)
            app.root.update()
    finally:
        app.quit()


def test_adding_and_removing_a_dock_updates_the_windows(home, tk_available):
    app, _folder = _make_app(home, tk_available)
    try:
        before = len(app.docks)
        created = app.add_dock("New dock", "column")
        app.root.update()
        assert len(app.docks) == before + 1
        assert created.id in app.docks

        app.remove_dock(created.id)
        app.root.update()
        assert created.id not in app.docks
    finally:
        app.quit()


def test_saving_after_changes_is_clean(home, tk_available):
    from mesadock.core.store import Store

    app, folder = _make_app(home, tk_available)
    try:
        app.rename_dock(folder.id, "Renamed")
        app.set_dock_style(folder.id, "ring")
        app.save()
        assert app.store.dirty is False
        reloaded = Store(path=app.store.path).load()
        assert reloaded.folders[0].name == "Renamed"
        assert reloaded.folders[0].style == "ring"
    finally:
        app.quit()

def test_new_dock_does_not_land_on_an_existing_dock(home, tk_available):
    # Regression: add_dock only reserved cells taken by native desktop icons, so a
    # second dock was placed exactly on top of the first one and looked as if the
    # + New dock button had done nothing at all.
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp

    store = Store()
    store.profiles[0].folders = [DockFolder(name="first", style="grid", position=(40, 40))]
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    try:
        app.root.update()
        first = app.store.folders[0]
        second = app.add_dock("second", "grid")
        app.root.update()
        assert second.position != first.position
        a = app.docks[first.id].rect()
        b = app.docks[second.id].rect()
        overlap_x = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
        overlap_y = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
        assert not (overlap_x > 0 and overlap_y > 0)
    finally:
        app.quit()


def test_adding_a_path_puts_the_item_in_the_dock(home, tk_available, tmp_path):
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp

    store = Store()
    folder = DockFolder(name="Work", style="grid", position=(40, 80))
    store.profiles[0].folders = [folder]
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    try:
        app.root.update()
        sample = tmp_path / "Tool.lnk"
        sample.write_bytes(b"shortcut")
        assert app.add_paths_to_dock(folder.id, [str(sample)]) == 1
        app.root.update()
        reloaded = app.store.folder_by_id(folder.id)
        assert len(reloaded.items) == 1
        assert reloaded.items[0].name == "Tool"
    finally:
        app.quit()


def test_removing_an_item_drops_it_from_the_dock(home, tk_available, tmp_path):
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp

    store = Store()
    folder = DockFolder(name="Work", style="grid", position=(40, 80))
    store.profiles[0].folders = [folder]
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    try:
        app.root.update()
        first = tmp_path / "Alpha.lnk"
        second = tmp_path / "Beta.lnk"
        first.write_bytes(b"a")
        second.write_bytes(b"b")
        assert app.add_paths_to_dock(folder.id, [str(first), str(second)]) == 2
        app.root.update()

        item = app.store.folder_by_id(folder.id).items[0]
        app.remove_item(folder.id, item.id, restore=False)
        app.root.update()

        remaining = app.store.folder_by_id(folder.id).items
        assert [i.name for i in remaining] == ["Beta"]
    finally:
        app.quit()


def test_removing_from_the_menu_asks_first(home, tk_available, tmp_path, monkeypatch):
    """A single stray click on the context menu used to drop a shortcut with no
    confirmation, which silently emptied docks."""
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.ui import app as app_mod

    store = Store()
    folder = DockFolder(name="ESTUDOS", style="grid", position=(40, 80))
    store.profiles[0].folders = [folder]
    app = app_mod.MesaDockApp(store=store)
    app.start(minimized=True)
    try:
        app.root.update()
        link = tmp_path / "Alpha.lnk"
        link.write_bytes(b"a")
        assert app.add_paths_to_dock(folder.id, [str(link)]) == 1
        app.root.update()
        item = app.store.folder_by_id(folder.id).items[0]

        asked = {"count": 0}

        class FakeMessageBox:
            @staticmethod
            def askyesno(*_args, **_kwargs):
                asked["count"] += 1
                return False

        import tkinter.messagebox as real_box

        monkeypatch.setattr(real_box, "askyesno", FakeMessageBox.askyesno)
        app.confirm_remove(app.store.folder_by_id(folder.id), item, restore=False)
        app.root.update()

        assert asked["count"] == 1
        # Answering "no" must leave the dock untouched.
        assert len(app.store.folder_by_id(folder.id).items) == 1
    finally:
        app.quit()


def test_every_dock_draws_its_name(home, tk_available):
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp

    store = Store()
    store.profiles[0].folders = [
        DockFolder(name="ESTUDOS", style="grid", position=(40, 80)),
        DockFolder(name="", style="row", position=(40, 260)),
    ]
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    try:
        app.root.update()
        named = app.store.folders[0]
        dock = app.docks[named.id]
        assert dock._label_text() == "ESTUDOS"
        # A named dock needs a strip under the icon, so it is taller than wide.
        assert dock.rect()[3] > dock.rect()[2]
        # An empty name falls back to a default, but it is still drawn.
        unnamed = app.docks[app.store.folders[1].id]
        assert unnamed._label_text() == "New dock"
        assert unnamed._label_text() == "New dock"
    finally:
        app.quit()


def test_a_long_dock_name_is_shown_in_full_instead_of_cut(home, tk_available):
    """Dock captions were measured with font(8) and painted in font(9, bold).

    The measurement therefore under-estimated the painted width by ~17%, so
    "IA ASSISTENTES" measured 77px, was drawn 90px wide in a 78px strip, and Tk
    wrapped it to "IA ASSIST...". On top of that tk.font was never imported, so
    every measurement silently fell back to a character count.
    """
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp

    store = Store()
    store.profiles[0].folders = [
        DockFolder(name="IA ASSISTENTES", style="grid", position=(40, 80)),
    ]
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    try:
        app.root.update()
        dock = app.docks[app.store.folders[0].id]
        # Measuring with the drawing font is the whole point: a name is only
        # "too long" relative to the font it is actually rendered in.
        font = dock._label_font()
        painted = tkfont.Font(font=font, root=app.root).measure("IA ASSISTENTES")
        # The window must have grown to fit the caption, and the caption must be
        # the whole name rather than a wrapped fragment.
        assert dock._dock_width() - 4 >= painted
        assert dock._label_text() == "IA ASSISTENTES"
    finally:
        app.quit()

def test_right_click_on_an_item_offers_the_item_menu(home, tk_available, tmp_path):
    """Right-click used to jump to the Manager, which hid the Remove commands."""
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp

    store = Store()
    folder = DockFolder(name="ESTUDOS", style="grid", position=(40, 80))
    store.profiles[0].folders = [folder]
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    try:
        app.root.update()
        samples = []
        for name in ("Alpha", "Beta", "Gamma"):
            path = tmp_path / (name + ".lnk")
            path.write_bytes(b"x")
            samples.append(str(path))
        assert app.add_paths_to_dock(folder.id, samples) == 3
        app.root.update()

        app.open_panel(app.store.folder_by_id(folder.id), force=True)
        app.root.update()
        panel = app.panels[folder.id]
        assert panel.on_menu is not None, "the panel must offer an item menu"

        seen = []
        panel.on_menu = lambda f, item, x, y: seen.append(item.name)
        current = app.store.folder_by_id(folder.id)
        panel.on_menu(current, current.items[1], 10, 10)
        assert seen == ["Beta"]
    finally:
        app.quit()


def test_removing_one_of_five_items_leaves_four(home, tk_available, tmp_path):
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp

    store = Store()
    folder = DockFolder(name="ESTUDOS", style="grid", position=(40, 80))
    store.profiles[0].folders = [folder]
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    try:
        app.root.update()
        paths = []
        for name in ("A", "B", "C", "D", "E"):
            path = tmp_path / (name + ".lnk")
            path.write_bytes(b"x")
            paths.append(str(path))
        assert app.add_paths_to_dock(folder.id, paths) == 5
        app.root.update()

        target = app.store.folder_by_id(folder.id).items[2]
        app.remove_item(folder.id, target.id, restore=False)
        app.root.update()

        assert [i.name for i in app.store.folder_by_id(folder.id).items] == [
            "A", "B", "D", "E"]
    finally:
        app.quit()


def test_panels_close_when_the_pointer_leaves_in_click_mode(home, tk_available):
    """Click mode used to leave an open panel on screen with no way to dismiss it."""
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp

    store = Store()
    folder = DockFolder(name="ESTUDOS", style="grid", position=(40, 80))
    store.profiles[0].folders = [folder]
    store.settings.open_trigger = "click"
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    try:
        app.root.update()
        app.open_panel(app.store.folder_by_id(folder.id), force=True)
        app.root.update()
        assert app.panels
        # Pointer parked far away from both the panel and its dock.
        app._last_pointer = (-500, -500)
        app._close_now()
        app.root.update()
        assert not app.panels
    finally:
        app.quit()


def test_hover_opens_panels_when_that_trigger_is_selected(home, tk_available):
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp

    store = Store()
    folder = DockFolder(name="ESTUDOS", style="grid", position=(40, 80))
    store.profiles[0].folders = [folder]
    store.settings.open_trigger = "hover"
    store.settings.hover_delay_ms = 0
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    try:
        app.root.update()
        assert app._opens_on_hover() is True
        app.pointer_entered_dock(app.docks[folder.id])
        app.root.update()
        app._open_now(app.store.folder_by_id(folder.id))
        app.root.update()
        assert folder.id in app.panels
    finally:
        app.quit()


def test_hover_does_not_open_panels_in_click_mode(home, tk_available):
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp

    store = Store()
    store.settings.open_trigger = "click"
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    try:
        app.root.update()
        assert app._opens_on_hover() is False
    finally:
        app.quit()


def test_quit_logs_the_reason_once(home, tk_available, caplog):
    import logging

    app, _folder = _make_app(home, tk_available)
    with caplog.at_level(logging.INFO, logger="mesadock"):
        app.quit("tray menu > Quit")
        app.quit("second call")
    reasons = [r.getMessage() for r in caplog.records if r.getMessage().startswith("Quit requested")]
    assert reasons == ["Quit requested: tray menu > Quit"]


def test_item_icon_can_be_set_replaced_and_reset(home, tk_available, tmp_path):
    from PIL import Image

    from mesadock.ui.images import item_source

    app, folder = _make_app(home, tk_available)
    try:
        item = folder.items[0]
        red = tmp_path / "red.png"
        Image.new("RGBA", (48, 48), (220, 30, 30, 255)).save(red)
        assert app.set_item_icon(folder.id, item.id, str(red))
        stored = item.icon
        assert stored and Path(stored).is_file() and Path(stored).parent.name == "icons"
        assert item_source(item) == stored
        assert app.images.pillow(stored, 32).getpixel((16, 16))[:3] == (220, 30, 30)

        # Replacing it reuses the same file name: the cached red picture must go.
        blue = tmp_path / "blue.png"
        Image.new("RGBA", (48, 48), (30, 60, 220, 255)).save(blue)
        assert app.set_item_icon(folder.id, item.id, str(blue))
        assert item.icon == stored
        assert app.images.pillow(stored, 32).getpixel((16, 16))[:3] == (30, 60, 220)

        red.unlink()  # the copy keeps working without the original
        assert Path(item.icon).is_file()

        assert app.set_item_icon(folder.id, item.id, None)
        assert item.icon == ""

        text_file = tmp_path / "notes.txt"
        text_file.write_text("x", encoding="utf-8")
        assert not app.set_item_icon(folder.id, item.id, str(text_file))
        assert item.icon == ""
    finally:
        app.quit()


def test_folder_dock_mirrors_its_folder_and_is_read_only(home, tk_available, tmp_path):
    from mesadock.core import portal

    source = tmp_path / "Docs"
    source.mkdir()
    (source / "a.txt").write_text("a", encoding="utf-8")
    app, _folder = _make_app(home, tk_available)
    try:
        dock = app.add_portal(str(source))
        app.root.update()
        assert dock.portal == str(source) and dock.name == "Docs"
        assert [item.name for item in dock.items] == ["a.txt"]
        assert dock.id in app.docks

        # A new file reaches the dock through the same path the watcher uses.
        (source / "b.txt").write_text("b", encoding="utf-8")
        app._portal_changed(dock.id, dock.portal, portal.signature(source), portal.scan(source))
        assert [item.name for item in dock.items] == ["a.txt", "b.txt"]

        # The dock never changes the folder: adding and removing are refused.
        assert app.add_paths_to_dock(dock.id, [str(tmp_path / "x.lnk")]) == 0
        app.remove_item(dock.id, dock.items[0].id)
        assert len(dock.items) == 2 and (source / "a.txt").exists()

        # Folder gone (drive unplugged): the dock keeps its items and their ids.
        ids = [item.id for item in dock.items]
        app._portal_changed(dock.id, dock.portal, ("<unavailable>",), None)
        assert [item.id for item in dock.items] == ids
    finally:
        app.quit()


def test_hide_and_peek_toggle_every_dock(home, tk_available, monkeypatch):
    app, folder = _make_app(home, tk_available)
    try:
        dock = app.docks[folder.id]
        left, top, _w, _h = dock.rect()
        assert dock.contains_point(left + 2, top + 2)

        app.set_docks_hidden(True)
        app.root.update()
        assert app.docks_hidden and dock.window.state() == "withdrawn"
        assert not dock.contains_point(left + 2, top + 2)  # a hidden dock must not open on hover

        # A dock created or refreshed while hidden must stay hidden: placing it on
        # the desktop layer shows the window, which brought hidden docks back.
        from mesadock.win32 import desktop as desktop_mod

        shown = []
        monkeypatch.setattr(desktop_mod, "sit_above_desktop", lambda hwnd: shown.append(hwnd) or True)
        app.store.settings.attach_to_desktop = True
        extra = app.add_dock("Later", "grid")
        dock.refresh()
        end = time.time() + 0.25
        while time.time() < end:
            app.root.update()
        assert shown == []
        assert app.docks[extra.id].window.state() == "withdrawn" and dock.window.state() == "withdrawn"

        app.set_peek(True)  # asking for the docks brings them back
        app.root.update()
        assert app.peek_active and not app.docks_hidden
        assert dock.window.state() == "normal" and not dock._on_desktop_layer()

        app.toggle_peek()
        assert not app.peek_active
    finally:
        app.quit()


def test_search_window_finds_and_launches(home, tk_available, monkeypatch):
    app, folder = _make_app(home, tk_available)
    try:
        launched = []
        monkeypatch.setattr(app, "launch_item", lambda dock, item: launched.append((dock.id, item.name)))
        app.open_search()
        app.root.update()
        window = app.search
        assert window is not None and window.is_alive()
        window.query.set("note")
        assert [hit.item.name for hit in window.hits] == ["Notepad"]
        window._launch()
        assert launched == [(folder.id, "Notepad")]
        assert app.search is None  # closes after launching
        app.open_search()
        app.open_search()  # the hotkey again closes it
        assert app.search is None
    finally:
        app.quit()


def test_dock_saved_on_a_missing_monitor_comes_back_to_the_primary(home, tk_available):
    """A second screen unplugged leaves saved negative positions. The dock must
    be visible on the primary screen, and the memory of the missing screen must
    survive so it goes back when the screen returns."""
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp

    store = Store()
    store.profiles[0].folders = [DockFolder(name="TV", style="grid", position=(-5000, -5000))]
    store.save()
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    try:
        dock = app.docks[store.profiles[0].folders[0].id]
        left, top, width, height = app.primary_monitor().rect
        x, y = dock.position()
        assert left <= x < left + width
        assert top <= y < top + height
        assert store.profiles[0].folders[0].position == (-5000, -5000)
        assert store.profiles[0].folders[0].monitor == ""
        assert store.profiles[0].folders[0].offset is None
    finally:
        app.quit()


def test_dock_windows_carry_a_title_for_diagnostics(home, tk_available):
    """doctor --windows finds the docks by title; overrideredirect hides it only."""
    from mesadock.core import ipc

    app, folder = _make_app(home, tk_available)
    try:
        assert app.docks[folder.id].window.title() == ipc.DOCK_TITLE_PREFIX + folder.name
    finally:
        app.quit()


def test_reset_positions_puts_every_dock_on_the_primary_screen(home, tk_available):
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp

    store = Store()
    store.profiles[0].folders = [
        DockFolder(name="A", position=(-9000, -9000)),
        DockFolder(name="B", position=(-9100, -9200)),
        DockFolder(name="C", position=(-9300, -9400)),
    ]
    store.save()
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    try:
        moved = app.reset_dock_positions()
        app.root.update()
        assert moved == 3
        left, top, width, height = app.primary_monitor().rect
        for folder in store.folders:
            x, y = folder.position
            assert left <= x < left + width
            assert top <= y < top + height
        dock = next(iter(app.docks.values()))
        assert dock.window.winfo_rootx() == dock.folder.position[0]
    finally:
        app.quit()


def test_renaming_a_dock_updates_the_window_title(home, tk_available):
    """doctor --windows finds docks by title; a rename must not leave it stale."""
    from mesadock.core import ipc

    app, folder = _make_app(home, tk_available)
    try:
        dock = app.docks[folder.id]
        folder.name = "Renomeado"
        dock.refresh()
        app.root.update()
        assert dock.window.title() == ipc.DOCK_TITLE_PREFIX + "Renomeado"
    finally:
        app.quit()


def _fake_monitor(handle, rect, work, primary, name):
    from mesadock.win32.monitors import Monitor

    return Monitor(handle, rect, work, 1.0, primary, name)


def test_dock_returns_to_its_own_monitor_when_it_reappears(home, tk_available, monkeypatch):
    """The whole point of Fase 2: unplug the third screen, the dock is visible on
    the primary; plug it back, the dock is exactly where it was."""
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp
    from mesadock.win32 import monitors

    primary = _fake_monitor(1, (0, 0, 1600, 900), (0, 0, 1600, 860), True, r"\\.\DISPLAY1")
    second = _fake_monitor(2, (-1920, -1080, 1920, 1080), (-1920, -1080, 1920, 1040),
                           False, r"\\.\DISPLAY2")
    store = Store()
    store.profiles[0].folders = [DockFolder(name="TV", position=(-1820, -980),
                                            monitor=second.name, offset=(100, 100))]
    store.save()
    monkeypatch.setattr(monitors, "list_monitors", lambda: [primary, second])
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    try:
        app.root.update()
        folder = store.profiles[0].folders[0]
        dock = app.docks[folder.id]
        assert dock.position() == (-1820, -980)
        assert (dock.window.winfo_rootx(), dock.window.winfo_rooty()) == (-1820, -980)

        # Unplugged: visible on the primary, memory untouched.
        monkeypatch.setattr(monitors, "list_monitors", lambda: [primary])
        app.monitors(refresh=True)
        dock.restore_position()
        app.root.update()
        left, top, width, height = primary.rect
        x, y = dock.window.winfo_rootx(), dock.window.winfo_rooty()
        assert left <= x < left + width and top <= y < top + height
        assert (folder.monitor, folder.offset) == (second.name, (100, 100))

        # Plugged back: same spot.
        monkeypatch.setattr(monitors, "list_monitors", lambda: [primary, second])
        app.monitors(refresh=True)
        dock.restore_position()
        app.root.update()
        assert (dock.window.winfo_rootx(), dock.window.winfo_rooty()) == (-1820, -980)
    finally:
        app.quit()


def test_old_store_learns_the_monitor_from_its_absolute_position(home, tk_available, monkeypatch):
    """Stores written before Fase 2 have only position; the monitor is learned
    so a later unplug does not lose the spot."""
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp
    from mesadock.win32 import monitors

    primary = _fake_monitor(1, (0, 0, 1600, 900), (0, 0, 1600, 860), True, r"\\.\DISPLAY1")
    store = Store()
    store.profiles[0].folders = [DockFolder(name="Old", position=(120, 90))]
    store.save()
    monkeypatch.setattr(monitors, "list_monitors", lambda: [primary])
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    try:
        folder = store.profiles[0].folders[0]
        assert folder.monitor == primary.name
        assert folder.offset == (120, 90)
    finally:
        app.quit()


def test_old_store_learns_the_monitor_once_the_screen_is_back(home, tk_available, monkeypatch):
    """A pre-Fase-2 store can boot with its screen unplugged: the association is
    learned when that screen returns, not only by restarting with it connected."""
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp
    from mesadock.win32 import monitors

    primary = _fake_monitor(1, (0, 0, 1600, 900), (0, 0, 1600, 860), True, r"\\.\DISPLAY1")
    second = _fake_monitor(2, (-1920, -1080, 1920, 1080), (-1920, -1080, 1920, 1040),
                           False, r"\\.\DISPLAY2")
    store = Store()
    store.profiles[0].folders = [DockFolder(name="Old", position=(-1820, -980))]
    store.save()
    monkeypatch.setattr(monitors, "list_monitors", lambda: [primary])
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    try:
        app.root.update()
        folder = store.profiles[0].folders[0]
        dock = app.docks[folder.id]
        # The saved screen is not here: no guessed memory, dock visible on the primary.
        assert folder.monitor == ""
        assert folder.offset is None
        x, y = dock.position()
        assert 0 <= x < 1600 and 0 <= y < 900

        monkeypatch.setattr(monitors, "list_monitors", lambda: [primary, second])
        app.monitors(refresh=True)
        dock.restore_position()
        app.root.update()
        assert (folder.monitor, folder.offset) == (second.name, (100, 100))
        assert dock.position() == (-1820, -980)
    finally:
        app.quit()


def test_remembered_position_keeps_the_label_on_screen(home, tk_available, monkeypatch):
    """Resolution drop: the whole window, label included, is pulled inside the
    screen instead of leaving the name off the bottom edge."""
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp
    from mesadock.win32 import monitors

    primary = _fake_monitor(1, (0, 0, 1600, 900), (0, 0, 1600, 860), True, r"\\.\DISPLAY1")
    short_screen = _fake_monitor(2, (1600, 0, 800, 200), (1600, 0, 800, 200), False, r"\\.\DISPLAY2")
    store = Store()
    store.profiles[0].folders = [DockFolder(name="Long dock name", position=(1610, 150),
                                            monitor=short_screen.name, offset=(10, 150))]
    store.save()
    monkeypatch.setattr(monitors, "list_monitors", lambda: [primary, short_screen])
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    try:
        app.root.update()
        folder = store.profiles[0].folders[0]
        dock = app.docks[folder.id]
        x, y = dock.position()
        assert x >= 1600 and x + dock._dock_width() <= 2400
        assert y >= 0 and y + dock._pixel_size() + dock._label_height() <= 200
    finally:
        app.quit()


def test_duplicated_displays_do_not_guess_a_monitor(home, tk_available, monkeypatch):
    """With Windows display cloning, the same pixel is on two screens; guessing
    would send the dock to the wrong one after the clone is undone."""
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.ui.app import MesaDockApp
    from mesadock.win32 import monitors

    left_screen = _fake_monitor(1, (0, 0, 1600, 900), (0, 0, 1600, 860), True, r"\\.\DISPLAY1")
    clone = _fake_monitor(2, (0, 0, 1600, 900), (0, 0, 1600, 860), False, r"\\.\DISPLAY2")
    store = Store()
    store.profiles[0].folders = [DockFolder(name="Dup", position=(120, 90))]
    store.save()
    monkeypatch.setattr(monitors, "list_monitors", lambda: [left_screen, clone])
    app = MesaDockApp(store=store)
    app.start(minimized=True)
    try:
        folder = store.profiles[0].folders[0]
        assert folder.monitor == ""
        assert folder.offset is None
    finally:
        app.quit()
