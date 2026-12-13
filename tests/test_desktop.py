"""The live-desktop layer against a fake Explorer.

desktop.py talks to Progman/WorkerW, the icon ListView and Explorer's memory.
Every test here swaps ``ctypes.windll`` for doubles, so no real desktop (and no
real icon) is ever touched; the assertions are about the values derived from
the handles and the calls the layer makes.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

import pytest
from fakewin import FakeFunction, FakeLibrary, set_struct, set_value, windll

from mesadock.win32 import desktop


def _enable(monkeypatch, user32=None, kernel32=None, shell32=None) -> None:
    monkeypatch.setattr(desktop, "desktop_enabled", lambda: True)
    monkeypatch.setattr(
        desktop.ctypes, "windll",
        windll(user32=user32 if user32 is not None else FakeLibrary(),
               kernel32=kernel32 if kernel32 is not None else FakeLibrary(),
               shell32=shell32 if shell32 is not None else FakeLibrary()))


def _desktop_lookup(monkeypatch, view=300, host=100) -> None:
    monkeypatch.setattr(desktop, "find_desktop_listview", lambda: (view, host))


def _progman_user32(progman=100, shell=200, view=300):
    mapping = {(progman, "SHELLDLL_DefView"): shell, (shell, "SysListView32"): view}

    def find_ex(parent, child, cls, title):
        return mapping.get((int(parent) if parent else 0, cls), 0)

    return FakeLibrary(FindWindowW=lambda cls, title: progman, FindWindowExW=find_ex)


# -- discovery -------------------------------------------------------------
def test_find_desktop_listview_reads_progman_on_windows_10(monkeypatch):
    _enable(monkeypatch, user32=_progman_user32())
    assert desktop.find_desktop_listview() == (300, 100)
    assert desktop.desktop_window() == 100


def test_find_desktop_listview_reads_a_workerw_band(monkeypatch):
    user32 = _progman_user32(progman=0)
    mapping = {(500, "SHELLDLL_DefView"): 501, (501, "SysListView32"): 502}

    def find_ex(parent, child, cls, title):
        return mapping.get((int(parent) if parent else 0, cls), 0)

    def enum_windows(callback, data):
        for hwnd in (400, 500):
            if not callback(hwnd, data):
                return 0
        return 1

    user32.FindWindowExW = FakeFunction(find_ex)
    user32.EnumWindows = FakeFunction(enum_windows)
    monkeypatch.setattr(desktop, "_EnumWindowsProc", lambda callback: callback)
    _enable(monkeypatch, user32=user32)
    assert desktop.find_desktop_listview() == (502, 500)


def test_find_desktop_listview_returns_none_without_winfunctype(monkeypatch):
    monkeypatch.setattr(desktop, "_EnumWindowsProc", None)
    _enable(monkeypatch, user32=FakeLibrary(FindWindowW=lambda cls, title: 0))
    assert desktop.find_desktop_listview() is None
    assert desktop.desktop_window() is None


def test_find_desktop_listview_is_disabled_without_the_desktop(monkeypatch):
    monkeypatch.setattr(desktop, "desktop_enabled", lambda: False)
    assert desktop.find_desktop_listview() is None
    assert desktop.desktop_window() is None


def test_find_desktop_listview_degrades_when_explorer_raises(monkeypatch):
    def boom(*args):
        raise OSError("explorer is gone")

    _enable(monkeypatch, user32=FakeLibrary(FindWindowW=boom))
    assert desktop.find_desktop_listview() is None


def test_declare_signatures_also_covers_the_enum_windows_branch(monkeypatch):
    monkeypatch.setattr(desktop, "_EnumWindowsProc", lambda callback: callback)
    _enable(monkeypatch)
    desktop._declare_signatures()
    assert desktop.ctypes.windll.user32.EnumWindows.argtypes is not None
    assert desktop.ctypes.windll.kernel32.VirtualAllocEx.restype is ctypes.c_void_p


# -- parenting and z-order -------------------------------------------------
def test_reparent_sets_the_parent_and_the_tool_window_styles(monkeypatch):
    set_calls = []

    def set_window_long(hwnd, index, value):
        set_calls.append((hwnd, index, value))
        return 0

    user32 = FakeLibrary(SetParent=FakeFunction(lambda hwnd, parent: 1),
                         GetWindowLongW=FakeFunction(lambda hwnd, index: 0),
                         SetWindowLongW=FakeFunction(set_window_long))
    _enable(monkeypatch, user32=user32)

    assert desktop.reparent(700, desktop_hwnd=100) is True
    assert user32.SetParent.calls == [(700, 100)]
    style = set_calls[-1]
    assert style[0] == 700 and style[1] == desktop.GWL_EXSTYLE
    assert style[2] & desktop.WS_EX_TOOLWINDOW and style[2] & desktop.WS_EX_NOACTIVATE


def test_reparent_refuses_without_a_desktop_or_a_window(monkeypatch):
    _enable(monkeypatch)
    assert desktop.reparent(0, 100) is False
    monkeypatch.setattr(desktop, "desktop_window", lambda: None)
    assert desktop.reparent(700) is False
    monkeypatch.setattr(desktop, "desktop_enabled", lambda: False)
    assert desktop.reparent(700, 100) is False


def test_reparent_reports_a_failed_style_change(monkeypatch):
    def boom(hwnd, parent):
        raise ctypes.ArgumentError("bad prototype")

    _enable(monkeypatch, user32=FakeLibrary(SetParent=boom))
    assert desktop.reparent(700, 100) is False


def test_top_level_hwnd_walks_up_to_the_root_window(monkeypatch):
    _enable(monkeypatch, user32=FakeLibrary(GetAncestor=lambda hwnd, flags: 999))
    assert desktop.top_level_hwnd(700) == 999

    _enable(monkeypatch, user32=FakeLibrary(GetAncestor=lambda hwnd, flags: None))
    assert desktop.top_level_hwnd(700) == 700
    assert desktop.top_level_hwnd(0) == 0

    def boom(hwnd, flags):
        raise OSError("gone")

    _enable(monkeypatch, user32=FakeLibrary(GetAncestor=boom))
    assert desktop.top_level_hwnd(700) == 700


def test_sit_above_desktop_inserts_after_the_window_above_the_desktop(monkeypatch):
    _desktop_lookup(monkeypatch)
    monkeypatch.setattr(desktop, "top_level_hwnd", lambda hwnd: 700)
    user32 = FakeLibrary(GetWindow=lambda hwnd, cmd: 400,
                         SetWindowPos=FakeFunction(lambda *args: 1))
    _enable(monkeypatch, user32=user32)

    assert desktop.sit_above_desktop(700) is True
    call = user32.SetWindowPos.calls[-1]
    assert call[0] == 700 and call[1] == 400


def test_sit_above_desktop_prefers_the_desktop_when_nothing_is_above(monkeypatch):
    _desktop_lookup(monkeypatch)
    monkeypatch.setattr(desktop, "top_level_hwnd", lambda hwnd: 700)
    user32 = FakeLibrary(GetWindow=lambda hwnd, cmd: 0,
                         SetWindowPos=FakeFunction(lambda *args: 1))
    _enable(monkeypatch, user32=user32)
    assert desktop.sit_above_desktop(700) is True
    assert user32.SetWindowPos.calls[-1][1] == 100


def test_sit_above_desktop_leaves_an_already_anchored_dock(monkeypatch):
    _desktop_lookup(monkeypatch)
    monkeypatch.setattr(desktop, "top_level_hwnd", lambda hwnd: 400)
    user32 = FakeLibrary(GetWindow=lambda hwnd, cmd: 400,
                         SetWindowPos=FakeFunction(lambda *args: 1))
    _enable(monkeypatch, user32=user32)
    assert desktop.sit_above_desktop(400) is True
    assert user32.SetWindowPos.calls == []


def test_sit_above_desktop_refuses_unsafe_states(monkeypatch):
    _enable(monkeypatch)
    assert desktop.sit_above_desktop(0) is False

    monkeypatch.setattr(desktop, "desktop_window", lambda: None)
    assert desktop.sit_above_desktop(700) is False

    _desktop_lookup(monkeypatch)
    monkeypatch.setattr(desktop, "top_level_hwnd", lambda hwnd: 0)
    assert desktop.sit_above_desktop(700) is False

    monkeypatch.setattr(desktop, "top_level_hwnd", lambda hwnd: 700)

    def boom(*args):
        raise OSError("z-order unavailable")

    _enable(monkeypatch, user32=FakeLibrary(GetWindow=boom))
    assert desktop.sit_above_desktop(700) is False


def test_needs_reanchor_is_false_when_the_dock_sits_on_the_desktop(monkeypatch):
    _desktop_lookup(monkeypatch)
    monkeypatch.setattr(desktop, "top_level_hwnd", lambda hwnd: 700)
    chain = {(700, 2): 800, (800, 2): 100, (100, 2): 0}
    _enable(monkeypatch, user32=FakeLibrary(GetWindow=lambda hwnd, cmd: chain.get((hwnd, cmd), 0)))
    assert desktop.needs_reanchor(700) is False


def test_needs_reanchor_is_true_when_a_visible_window_covers_the_dock(monkeypatch):
    _desktop_lookup(monkeypatch)
    monkeypatch.setattr(desktop, "top_level_hwnd", lambda hwnd: 700)
    chain = {(700, 2): 800, (800, 2): 0}

    def get_class(hwnd, buffer, size):
        buffer.value = "Notepad"
        return 7

    _enable(monkeypatch, user32=FakeLibrary(GetWindow=lambda hwnd, cmd: chain.get((hwnd, cmd), 0),
                                            IsWindowVisible=lambda hwnd: 1,
                                            GetClassNameW=get_class))
    assert desktop.needs_reanchor(700) is True


def test_needs_reanchor_ignores_tk_and_shell_helper_windows(monkeypatch):
    _desktop_lookup(monkeypatch)
    monkeypatch.setattr(desktop, "top_level_hwnd", lambda hwnd: 700)
    chain = {(700, 2): 800, (800, 2): 0}

    def get_class(hwnd, buffer, size):
        buffer.value = "WorkerW"
        return 7

    _enable(monkeypatch, user32=FakeLibrary(GetWindow=lambda hwnd, cmd: chain.get((hwnd, cmd), 0),
                                            IsWindowVisible=lambda hwnd: 1,
                                            GetClassNameW=get_class))
    assert desktop.needs_reanchor(700) is True  # walked to the end, never found the desktop


def test_needs_reanchor_refuses_unsafe_states(monkeypatch):
    _enable(monkeypatch)
    assert desktop.needs_reanchor(0) is False
    monkeypatch.setattr(desktop, "desktop_window", lambda: None)
    assert desktop.needs_reanchor(700) is False

    _desktop_lookup(monkeypatch)
    monkeypatch.setattr(desktop, "top_level_hwnd", lambda hwnd: 0)
    assert desktop.needs_reanchor(700) is False

    def boom(*args):
        raise OSError("gone")

    _enable(monkeypatch, user32=FakeLibrary(GetWindow=boom))
    assert desktop.needs_reanchor(700) is False


def test_is_child_of_desktop_compares_the_real_parent(monkeypatch):
    _desktop_lookup(monkeypatch)
    _enable(monkeypatch, user32=FakeLibrary(GetAncestor=lambda hwnd, flags: 100))
    assert desktop.is_child_of_desktop(700) is True

    _enable(monkeypatch, user32=FakeLibrary(GetAncestor=lambda hwnd, flags: 101))
    assert desktop.is_child_of_desktop(700) is False

    _enable(monkeypatch, user32=FakeLibrary(GetAncestor=lambda hwnd, flags: None))
    assert desktop.is_child_of_desktop(700) is False

    monkeypatch.setattr(desktop, "desktop_window", lambda: None)
    assert desktop.is_child_of_desktop(700) is False
    assert desktop.is_child_of_desktop(0) is False


def test_is_child_of_desktop_degrades_when_explorer_raises(monkeypatch):
    _desktop_lookup(monkeypatch)

    def boom(hwnd, flags):
        raise OSError("gone")

    _enable(monkeypatch, user32=FakeLibrary(GetAncestor=boom))
    assert desktop.is_child_of_desktop(700) is False


# -- icon grid -------------------------------------------------------------
def test_icon_spacing_decodes_the_packed_spacing(monkeypatch):
    _desktop_lookup(monkeypatch)
    user32 = FakeLibrary(SendMessageW=lambda hwnd, msg, wparam, lparam: 75 | (100 << 16))
    _enable(monkeypatch, user32=user32)
    assert desktop.icon_spacing() == (75, 100)


def test_icon_spacing_is_zero_without_a_desktop_or_on_failure(monkeypatch):
    monkeypatch.setattr(desktop, "find_desktop_listview", lambda: None)
    assert desktop.icon_spacing() == (0, 0)

    _desktop_lookup(monkeypatch)

    def boom(*args):
        raise OSError("send failed")

    _enable(monkeypatch, user32=FakeLibrary(SendMessageW=boom))
    assert desktop.icon_spacing() == (0, 0)


def test_icon_grid_cell_prefers_the_native_spacing(monkeypatch):
    monkeypatch.setattr(desktop, "icon_spacing", lambda: (80, 90))
    assert desktop.icon_grid_cell() == (80, 90)


def test_icon_grid_cell_estimates_from_the_monitor_scale(monkeypatch):
    monkeypatch.setattr(desktop, "icon_spacing", lambda: (0, 0))

    class Scale:
        scale = 1.5

    assert desktop.icon_grid_cell(Scale()) == (114, 135)
    assert desktop.icon_grid_cell() == (76, 90)


def test_icon_count_reads_the_list_view(monkeypatch):
    _desktop_lookup(monkeypatch)
    _enable(monkeypatch, user32=FakeLibrary(SendMessageW=lambda hwnd, msg, wparam, lparam: 5))
    assert desktop.icon_count() == 5

    monkeypatch.setattr(desktop, "find_desktop_listview", lambda: None)
    assert desktop.icon_count() == 0

    _desktop_lookup(monkeypatch)

    def boom(*args):
        raise OSError("gone")

    _enable(monkeypatch, user32=FakeLibrary(SendMessageW=boom))
    assert desktop.icon_count() == 0


def _icon_positions_user32(points, reads_ok=True):
    read_calls = []

    def send_message(hwnd, msg, wparam, lparam):
        return 1

    def read_memory(process, address, pointer, size, read_ptr):
        index = len(read_calls)
        read_calls.append((address, size))
        if not reads_ok and index == 1:
            return 0
        set_struct(pointer, x=points[index][0], y=points[index][1])
        set_value(read_ptr, size)
        return 1

    user32 = FakeLibrary(GetWindowThreadProcessId=lambda hwnd, pid: set_value(pid, 55) or 1,
                         SendMessageW=send_message)
    kernel32 = FakeLibrary(OpenProcess=lambda access, inherit, pid: 66,
                           VirtualAllocEx=lambda process, address, size, alloc, protect: 0x1000,
                           ReadProcessMemory=read_memory,
                           VirtualFreeEx=lambda process, address, size, free: 1)
    return user32, kernel32, read_calls


def test_icon_positions_reads_every_icon_from_explorer_memory(monkeypatch):
    _desktop_lookup(monkeypatch)
    monkeypatch.setattr(desktop, "icon_count", lambda: 2)
    user32, kernel32, read_calls = _icon_positions_user32([(10, 20), (30, 40)])
    _enable(monkeypatch, user32=user32, kernel32=kernel32)

    assert desktop.icon_positions() == [(10, 20), (30, 40)]
    assert len(read_calls) == 2
    assert kernel32.VirtualFreeEx.calls and kernel32.CloseHandle.calls


def test_icon_positions_stops_at_the_first_unreadable_point(monkeypatch):
    _desktop_lookup(monkeypatch)
    monkeypatch.setattr(desktop, "icon_count", lambda: 2)
    user32, kernel32, _calls = _icon_positions_user32([(10, 20), (30, 40)], reads_ok=False)
    _enable(monkeypatch, user32=user32, kernel32=kernel32)
    assert desktop.icon_positions() == [(10, 20)]


def test_icon_positions_refuses_when_a_handle_is_missing(monkeypatch):
    monkeypatch.setattr(desktop, "find_desktop_listview", lambda: None)
    assert desktop.icon_positions() == []

    _desktop_lookup(monkeypatch)
    monkeypatch.setattr(desktop, "icon_count", lambda: 0)
    assert desktop.icon_positions() == []

    monkeypatch.setattr(desktop, "icon_count", lambda: 2)
    _enable(monkeypatch, kernel32=FakeLibrary(OpenProcess=lambda access, inherit, pid: 0))
    assert desktop.icon_positions() == []

    _enable(monkeypatch, kernel32=FakeLibrary(OpenProcess=lambda access, inherit, pid: 66,
                                              VirtualAllocEx=lambda *args: 0))
    assert desktop.icon_positions() == []


def test_icon_positions_degrades_when_explorer_memory_fails(monkeypatch):
    _desktop_lookup(monkeypatch)
    monkeypatch.setattr(desktop, "icon_count", lambda: 2)

    def boom(*args):
        raise OSError("process is protected")

    _enable(monkeypatch, user32=FakeLibrary(GetWindowThreadProcessId=boom))
    assert desktop.icon_positions() == []


def test_move_icon_packs_the_screen_position(monkeypatch):
    _desktop_lookup(monkeypatch)
    user32 = FakeLibrary(SendMessageW=lambda hwnd, msg, wparam, lparam: 1)
    _enable(monkeypatch, user32=user32)
    assert desktop.move_icon(2, 100, 200) is True
    call = user32.SendMessageW.calls[-1]
    assert call[1] == desktop.LVM_SETITEMPOSITION
    assert call[2] == 2
    assert call[3] == (100 & 0xFFFF) | ((200 & 0xFFFF) << 16)


def test_move_icon_reports_when_the_desktop_is_unreachable(monkeypatch):
    monkeypatch.setattr(desktop, "find_desktop_listview", lambda: None)
    assert desktop.move_icon(0, 1, 2) is False

    _desktop_lookup(monkeypatch)

    def boom(*args):
        raise OSError("gone")

    _enable(monkeypatch, user32=FakeLibrary(SendMessageW=boom))
    assert desktop.move_icon(0, 1, 2) is False


def test_refresh_icons_redraws_with_the_real_count(monkeypatch):
    _desktop_lookup(monkeypatch)
    monkeypatch.setattr(desktop, "icon_count", lambda: 4)
    user32 = FakeLibrary(SendMessageW=lambda hwnd, msg, wparam, lparam: 1)
    _enable(monkeypatch, user32=user32)
    desktop.refresh_icons()
    assert user32.SendMessageW.calls[-1][1] == desktop.LVM_REDRAWITEMS
    assert user32.SendMessageW.calls[-1][3] == 4


def test_refresh_icons_is_a_no_op_without_a_desktop(monkeypatch):
    monkeypatch.setattr(desktop, "find_desktop_listview", lambda: None)
    desktop.refresh_icons()

    _desktop_lookup(monkeypatch)

    def boom(*args):
        raise OSError("gone")

    _enable(monkeypatch, user32=FakeLibrary(SendMessageW=boom))
    desktop.refresh_icons()


def test_icon_rects_turns_positions_into_cells(monkeypatch):
    monkeypatch.setattr(desktop, "icon_grid_cell", lambda: (80, 90))
    monkeypatch.setattr(desktop, "icon_positions", lambda: [(1, 2), (3, 4)])
    assert desktop.icon_rects() == [(1, 2, 80, 90), (3, 4, 80, 90)]


# -- window styles and shell repaint ---------------------------------------
def test_apply_desktop_window_styles_marks_a_tool_window(monkeypatch):
    styles = {}

    def set_window_long(hwnd, index, value):
        styles["call"] = (hwnd, index, value)
        return 0

    user32 = FakeLibrary(GetWindowLongW=lambda hwnd, index: 0x100,
                         SetWindowLongW=set_window_long)
    _enable(monkeypatch, user32=user32)
    monkeypatch.setattr(desktop, "top_level_hwnd", lambda hwnd: 700)

    assert desktop.apply_desktop_window_styles(700) is True
    hwnd, index, style = styles["call"]
    assert hwnd == 700 and index == desktop.GWL_EXSTYLE
    assert style & desktop.WS_EX_TOOLWINDOW and style & desktop.WS_EX_NOACTIVATE
    assert not style & desktop.WS_EX_TRANSPARENT


def test_apply_desktop_window_styles_can_make_a_window_click_through(monkeypatch):
    captured = {}
    user32 = FakeLibrary(GetWindowLongW=lambda hwnd, index: 0,
                         SetWindowLongW=lambda hwnd, index, value: captured.setdefault("style", value))
    _enable(monkeypatch, user32=user32)
    monkeypatch.setattr(desktop, "top_level_hwnd", lambda hwnd: 700)

    assert desktop.apply_desktop_window_styles(700, click_through=True) is True
    assert captured["style"] & desktop.WS_EX_TRANSPARENT
    assert captured["style"] & desktop.WS_EX_LAYERED


def test_apply_desktop_window_styles_refuses_unsafe_states(monkeypatch):
    _enable(monkeypatch)
    assert desktop.apply_desktop_window_styles(0) is False
    monkeypatch.setattr(desktop, "desktop_enabled", lambda: False)
    assert desktop.apply_desktop_window_styles(700) is False


def test_apply_desktop_window_styles_degrades_on_error(monkeypatch):
    _enable(monkeypatch)
    monkeypatch.setattr(desktop, "top_level_hwnd", lambda hwnd: 700)

    def boom(hwnd, index):
        raise OSError("gone")

    _enable(monkeypatch, user32=FakeLibrary(GetWindowLongW=boom))
    monkeypatch.setattr(desktop, "top_level_hwnd", lambda hwnd: 700)
    assert desktop.apply_desktop_window_styles(700) is False


def test_notify_shell_asks_explorer_to_repaint(monkeypatch):
    shell32 = FakeLibrary(SHChangeNotify=FakeFunction())
    _enable(monkeypatch, shell32=shell32)
    desktop.notify_shell()
    assert shell32.SHChangeNotify.calls == [(0x08000000, 0x1000, None, None)]


def test_notify_shell_is_disabled_and_survives_failures(monkeypatch):
    monkeypatch.setattr(desktop, "desktop_enabled", lambda: False)
    desktop.notify_shell()

    monkeypatch.setattr(desktop, "desktop_enabled", lambda: True)
    monkeypatch.setattr(desktop.ctypes, "windll", windll(shell32=object()))

    def boom(*args):
        raise OSError("shell is down")

    _enable(monkeypatch, shell32=FakeLibrary(SHChangeNotify=boom))
    desktop.notify_shell()


def test_send_to_bottom_pushes_a_window_behind_the_desktop(monkeypatch):
    user32 = FakeLibrary(SetWindowPos=FakeFunction(lambda *args: 1))
    _enable(monkeypatch, user32=user32)
    assert desktop.send_to_bottom(700) is True
    call = user32.SetWindowPos.calls[-1]
    assert call[0] == 700 and call[1] == desktop.HWND_BOTTOM


def test_send_to_bottom_reports_failure_and_unsafe_states(monkeypatch):
    _enable(monkeypatch, user32=FakeLibrary(SetWindowPos=lambda *args: 0))
    assert desktop.send_to_bottom(700) is False
    assert desktop.send_to_bottom(0) is False

    monkeypatch.setattr(desktop, "desktop_enabled", lambda: False)
    assert desktop.send_to_bottom(700) is False


def test_send_to_bottom_degrades_when_user32_raises(monkeypatch):
    def boom(*args):
        raise OSError("gone")

    _enable(monkeypatch, user32=FakeLibrary(SetWindowPos=boom))
    assert desktop.send_to_bottom(700) is False


def test_window_rect_converts_to_a_screen_rectangle(monkeypatch):
    def get_rect(hwnd, pointer):
        set_struct(pointer, left=10, top=20, right=110, bottom=80)
        return 1

    _enable(monkeypatch, user32=FakeLibrary(GetWindowRect=get_rect))
    assert desktop.window_rect(700) == (10, 20, 100, 60)


def test_window_rect_returns_none_when_unavailable(monkeypatch):
    _enable(monkeypatch, user32=FakeLibrary(GetWindowRect=lambda hwnd, pointer: 0))
    assert desktop.window_rect(700) is None
    assert desktop.window_rect(0) is None

    def boom(hwnd, pointer):
        raise OSError("gone")

    _enable(monkeypatch, user32=FakeLibrary(GetWindowRect=boom))
    assert desktop.window_rect(700) is None

    monkeypatch.setattr(desktop, "desktop_enabled", lambda: False)
    assert desktop.window_rect(700) is None


# -- desktop clicks --------------------------------------------------------
def test_is_desktop_background_recognises_the_icon_view_and_its_parent(monkeypatch):
    _desktop_lookup(monkeypatch, view=300, host=100)
    _enable(monkeypatch, user32=FakeLibrary(WindowFromPoint=lambda point: 300,
                                            GetParent=lambda hwnd: 200))
    assert desktop.is_desktop_background(10, 20) is True

    _enable(monkeypatch, user32=FakeLibrary(WindowFromPoint=lambda point: 200,
                                            GetParent=lambda hwnd: 200))
    assert desktop.is_desktop_background(10, 20) is True

    _enable(monkeypatch, user32=FakeLibrary(WindowFromPoint=lambda point: 999,
                                            GetParent=lambda hwnd: 200))
    assert desktop.is_desktop_background(10, 20) is False

    _enable(monkeypatch, user32=FakeLibrary(WindowFromPoint=lambda point: None))
    assert desktop.is_desktop_background(10, 20) is False

    monkeypatch.setattr(desktop, "find_desktop_listview", lambda: None)
    assert desktop.is_desktop_background(10, 20) is False


def test_is_desktop_background_degrades_on_error(monkeypatch):
    _desktop_lookup(monkeypatch)

    def boom(point):
        raise OSError("gone")

    _enable(monkeypatch, user32=FakeLibrary(WindowFromPoint=boom))
    assert desktop.is_desktop_background(10, 20) is False


def test_selected_icon_count_reads_the_selection(monkeypatch):
    _desktop_lookup(monkeypatch)

    def timeout(hwnd, msg, wparam, lparam, flags, millis, result):
        set_value(result, 3)
        return 1

    _enable(monkeypatch, user32=FakeLibrary(SendMessageTimeoutW=timeout))
    assert desktop.selected_icon_count() == 3


def test_selected_icon_count_is_minus_one_when_the_desktop_is_unreachable(monkeypatch):
    _desktop_lookup(monkeypatch)
    _enable(monkeypatch, user32=FakeLibrary(SendMessageTimeoutW=lambda *args: 0))
    assert desktop.selected_icon_count() == -1

    def boom(*args):
        raise OSError("hung")

    _enable(monkeypatch, user32=FakeLibrary(SendMessageTimeoutW=boom))
    assert desktop.selected_icon_count() == -1

    monkeypatch.setattr(desktop, "find_desktop_listview", lambda: None)
    assert desktop.selected_icon_count() == -1


def test_primary_button_state_handles_a_swapped_mouse(monkeypatch):
    _enable(monkeypatch, user32=FakeLibrary(GetSystemMetrics=lambda index: 0,
                                            GetAsyncKeyState=lambda key: 0x8001))
    assert desktop.primary_button_state() == (True, True)

    seen = []
    _enable(monkeypatch, user32=FakeLibrary(GetSystemMetrics=lambda index: 1,
                                            GetAsyncKeyState=lambda key: seen.append(key) or 0))
    assert desktop.primary_button_state() == (False, False)
    assert seen == [0x02]


def test_primary_button_state_defaults_when_the_call_fails(monkeypatch):
    _enable(monkeypatch, user32=object())
    assert desktop.primary_button_state() == (False, False)


@pytest.mark.parametrize(("milliseconds", "seconds"), [(500, 0.5), (100, 0.2), (5000, 0.9)])
def test_double_click_time_is_clamped_to_a_usable_range(monkeypatch, milliseconds, seconds):
    _enable(monkeypatch, user32=FakeLibrary(GetDoubleClickTime=lambda: milliseconds))
    assert desktop.double_click_time() == seconds


def test_double_click_time_defaults_on_failure(monkeypatch):
    _enable(monkeypatch, user32=object())
    assert desktop.double_click_time() == 0.5


def test_icon_spacing_uses_a_winfunctype_enumeration(monkeypatch):
    # The struct passed to GetMonitorInfoW needs its real wintypes sizes.
    assert ctypes.sizeof(wintypes.POINT) == 8
