"""Window helpers used by the drag ghost and the focus checks."""
from __future__ import annotations

from fakewin import FakeFunction, FakeLibrary, set_struct, windll

from mesadock.win32 import extras


class _Window:
    def __init__(self) -> None:
        self.geometry_value = None

    def geometry(self, value: str) -> None:
        self.geometry_value = value


def test_keep_pointer_places_the_hot_spot_under_the_cursor(monkeypatch):
    monkeypatch.setattr(extras, "desktop_enabled", lambda: True)
    monkeypatch.setattr(extras.ctypes, "windll", windll(user32=FakeLibrary(
        GetCursorPos=lambda pointer: set_struct(pointer, x=100, y=200) or 1)))
    window = _Window()
    assert extras.keep_pointer(window, hot_x=5, hot_y=7) is True
    assert window.geometry_value == "+95+193"


def test_keep_pointer_defaults_when_disabled_or_the_cursor_is_lost(monkeypatch):
    monkeypatch.setattr(extras, "desktop_enabled", lambda: False)
    assert extras.keep_pointer(_Window()) is False

    monkeypatch.setattr(extras, "desktop_enabled", lambda: True)
    monkeypatch.setattr(extras.ctypes, "windll", windll(user32=FakeLibrary(
        GetCursorPos=lambda pointer: 0)))
    assert extras.keep_pointer(_Window()) is False

    monkeypatch.setattr(extras.ctypes, "windll", windll(user32=object()))
    assert extras.keep_pointer(_Window()) is False


def test_move_to_front_once_raises_the_window_without_activating(monkeypatch):
    monkeypatch.setattr(extras, "desktop_enabled", lambda: True)
    user32 = FakeLibrary(SetWindowPos=FakeFunction(lambda *args: 1))
    monkeypatch.setattr(extras.ctypes, "windll", windll(user32=user32))
    assert extras.move_to_front_once(700) is True
    call = user32.SetWindowPos.calls[-1]
    assert call[0] == 700 and call[1] == 0


def test_move_to_front_once_refuses_unsafe_states(monkeypatch):
    monkeypatch.setattr(extras, "desktop_enabled", lambda: True)
    assert extras.move_to_front_once(0) is False

    monkeypatch.setattr(extras, "desktop_enabled", lambda: False)
    assert extras.move_to_front_once(700) is False


def test_move_to_front_once_survives_user32_failure(monkeypatch):
    monkeypatch.setattr(extras, "desktop_enabled", lambda: True)

    def boom(*args):
        raise OSError("gone")

    monkeypatch.setattr(extras.ctypes, "windll", windll(user32=FakeLibrary(SetWindowPos=boom)))
    assert extras.move_to_front_once(700) is False


def test_foreground_class_reads_the_front_window(monkeypatch):
    def get_class(hwnd, buffer, size):
        if buffer is None:
            return len("Chrome_WidgetWin_1")
        buffer.value = "Chrome_WidgetWin_1"
        return len("Chrome_WidgetWin_1")

    monkeypatch.setattr(extras, "desktop_enabled", lambda: True)
    monkeypatch.setattr(extras.ctypes, "windll", windll(user32=FakeLibrary(
        GetForegroundWindow=lambda: 700, GetClassNameW=get_class)))
    assert extras.foreground_class() == "Chrome_WidgetWin_1"


def test_foreground_class_defaults_when_unknown(monkeypatch):
    monkeypatch.setattr(extras, "desktop_enabled", lambda: True)
    monkeypatch.setattr(extras.ctypes, "windll", windll(user32=FakeLibrary(
        GetForegroundWindow=lambda: 0)))
    assert extras.foreground_class() == ""

    monkeypatch.setattr(extras.ctypes, "windll", windll(user32=object()))
    assert extras.foreground_class() == ""

    monkeypatch.setattr(extras, "desktop_enabled", lambda: False)
    assert extras.foreground_class() == ""


def test_is_desktop_active_recognises_the_shell(monkeypatch):
    monkeypatch.setattr(extras, "foreground_class", lambda: "Progman")
    assert extras.is_desktop_active() is True

    monkeypatch.setattr(extras, "foreground_class", lambda: "WorkerW")
    assert extras.is_desktop_active() is True

    monkeypatch.setattr(extras, "foreground_class", lambda: "Shell_TrayWnd")
    assert extras.is_desktop_active() is True

    monkeypatch.setattr(extras, "foreground_class", lambda: "Windows.UI.Core.CoreWindow")
    assert extras.is_desktop_active() is True

    monkeypatch.setattr(extras, "foreground_class", lambda: "Notepad")
    assert extras.is_desktop_active() is False
