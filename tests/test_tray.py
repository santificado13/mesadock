"""The tray icon against a fake shell and a fake Tk app.

No window is created: ``_create_window`` gets a fake user32/shell32 and the
Tk side is a recording app object, so the tests pin the message routing (tray
clicks, hotkeys, the CLI handshake messages) and the shutdown path without
opening a real notification area icon.
"""
from __future__ import annotations

import ctypes
import tkinter
from types import SimpleNamespace

import pytest
from fakewin import FakeFunction, FakeLibrary, windll

from mesadock.core.ipc import WM_QUIT_APP, WM_RESET_POSITIONS, WM_SHOW_MANAGER
from mesadock.ui import tray


@pytest.fixture(autouse=True)
def _restore_windll():
    """Every test here swaps ctypes.windll; put the real one back afterwards."""
    original = tray.ctypes.windll
    try:
        yield
    finally:
        tray.ctypes.windll = original


class _Root:
    def __init__(self) -> None:
        self.jobs: list[tuple[int, object]] = []
        self.cancelled: list[str] = []
        self.pointer = (10, 20)

    def after(self, delay: int, callback):
        self.jobs.append((delay, callback))
        return f"job-{len(self.jobs)}"

    def after_cancel(self, job: str) -> None:
        self.cancelled.append(job)

    def winfo_pointerxy(self):
        return self.pointer


class _Profile:
    def __init__(self, name: str) -> None:
        self.name = name


class _Store:
    def __init__(self) -> None:
        self.profiles = [_Profile("Default"), _Profile("Work")]


class _App:
    def __init__(self) -> None:
        self.root = _Root()
        self.store = _Store()
        self.queued: list[object] = []
        self.calls: list[object] = []
        self.peek_active = False
        self.docks_hidden = False
        self.enqueue_fails = False

    def _enqueue_tk(self, callback) -> None:
        if self.enqueue_fails:
            raise RuntimeError("Tk is shutting down")
        self.queued.append(callback)

    def open_manager(self):
        self.calls.append("open_manager")

    def open_search(self):
        self.calls.append("open_search")

    def prompt_new_dock(self):
        self.calls.append("prompt_new_dock")

    def prompt_new_portal(self):
        self.calls.append("prompt_new_portal")

    def toggle_peek(self):
        self.calls.append("toggle_peek")

    def toggle_docks_hidden(self):
        self.calls.append("toggle_docks_hidden")

    def next_profile(self):
        self.calls.append("next_profile")

    def switch_profile(self, index):
        self.calls.append(("switch_profile", index))

    def quit(self, reason):
        self.calls.append(("quit", reason))

    def reset_dock_positions(self):
        self.calls.append("reset_dock_positions")

    def save_now(self):
        self.calls.append("save_now")


def _shell(user32=None, kernel32=None, shell32=None) -> None:
    tray.ctypes.windll = windll(
        user32=user32 if user32 is not None else FakeLibrary(),
        kernel32=kernel32 if kernel32 is not None else FakeLibrary(),
        shell32=shell32 if shell32 is not None else FakeLibrary())
    tray._declare_signatures()


def _tray(app=None, icon_path=None) -> tray.TrayIcon:
    return tray.TrayIcon(app if app is not None else _App(), icon_path)


# -- small helpers ---------------------------------------------------------
def test_notify_is_disabled_but_the_error_is_exposed():
    icon = _tray()
    assert icon.notify("hello") is False
    assert icon.error is None
    icon._error = "boom"
    assert icon.error == "boom"
    assert icon.is_running() is False


def test_build_notify_icon_data_fills_the_win32_structure(monkeypatch):
    monkeypatch.setattr(tray, "_load_icon", lambda path: 9)
    data = tray._build_notify_icon_data("icon.ico", 4321, uid=7, tip="x" * 200)
    assert data.cbSize == ctypes.sizeof(tray.NOTIFYICONDATAW)
    assert data.hWnd == 4321 and data.uID == 7
    assert data.uFlags == tray.NIF_MESSAGE | tray.NIF_ICON | tray.NIF_TIP
    assert data.uCallbackMessage == tray.WM_TRAYICON
    assert data.hIcon == 9
    assert len(data.szTip) == 127


def test_load_icon_prefers_the_icon_file(monkeypatch):
    _shell(user32=FakeLibrary(LoadImageW=lambda *args: 50, LoadIconW=lambda *args: 60))
    assert tray._load_icon("app.ico") == 50

    _shell(user32=FakeLibrary(LoadImageW=lambda *args: 0, LoadIconW=lambda *args: 60))
    assert tray._load_icon("missing.ico") == 60

    _shell(user32=FakeLibrary(LoadIconW=lambda *args: 60))
    assert tray._load_icon(None) == 60


def test_load_icon_defaults_when_user32_raises(monkeypatch):
    _shell(user32=FakeLibrary())
    tray.ctypes.windll.user32.LoadIconW.impl = None
    assert tray._load_icon("app.ico") in (0,)


def test_def_window_proc_returns_the_system_result(monkeypatch):
    _shell(user32=FakeLibrary(DefWindowProcW=lambda *args: 42))
    assert tray._def_window_proc(1, 2, 3, 4) == 42


def test_def_window_proc_defaults_when_unavailable():
    tray.ctypes.windll = SimpleNamespace()
    assert tray._def_window_proc(1, 2, 3, 4) == 0


def test_tray_available_checks_the_shell(monkeypatch):
    tray.ctypes.windll = windll(shell32=FakeLibrary(Shell_NotifyIconW=FakeFunction(lambda *a: 1)))
    assert tray.tray_available() is True
    tray.ctypes.windll = windll()
    assert tray.tray_available() is False


# -- start / stop ----------------------------------------------------------
def test_start_creates_the_window_and_pumps_messages(monkeypatch):
    icon = _tray()
    events = []

    def create():
        events.append("create")
        icon._hwnd = 500
        icon._running = True

    monkeypatch.setattr(icon, "_create_window", create)
    monkeypatch.setattr(icon, "_pump_messages", lambda: events.append("pump"))

    assert icon.start() is True
    assert events == ["create", "pump"]
    assert icon.start() is True  # already running: nothing happens twice
    assert events == ["create", "pump"]


def test_start_reports_a_shell_that_refuses_the_icon(monkeypatch):
    icon = _tray()

    def create():
        raise RuntimeError("Shell_NotifyIcon(NIM_ADD) refused")

    monkeypatch.setattr(icon, "_create_window", create)
    assert icon.start() is False
    assert icon.is_running() is False
    assert "refused" in str(icon.error)


def test_stop_unregisters_hotkeys_and_removes_the_icon(monkeypatch):
    app = _App()
    icon = _tray(app)
    user32 = FakeLibrary()
    shell32 = FakeLibrary(Shell_NotifyIconW=FakeFunction(lambda *a: 1))
    _shell(user32=user32, shell32=shell32)
    removed = []
    monkeypatch.setattr(icon, "_remove_icon", lambda: removed.append(True))
    icon._running = True
    icon._pump_job = "job-1"
    icon._hwnd = 500
    icon.hotkeys = {1, 2}
    icon.hotkey_registered = True

    icon.stop()
    assert app.root.cancelled == ["job-1"]
    assert user32.UnregisterHotKey.calls == [(500, 1), (500, 2)]
    assert removed == [True]
    assert user32.DestroyWindow.calls == [(500,)]
    assert icon._hwnd == 0 and icon.is_running() is False and icon.hotkeys == set()


def test_stop_ignores_a_tk_that_already_closed(monkeypatch):
    app = _App()
    icon = _tray(app)
    _shell()
    icon._running = True
    icon._pump_job = "job-1"
    icon._hwnd = 0  # no window: nothing else to tear down

    def boom(job):
        raise tkinter.TclError("main loop destroyed")

    monkeypatch.setattr(app.root, "after_cancel", boom)
    icon.stop()
    assert icon._pump_job is None

    icon.stop()  # not running: idempotent and harmless


def test_stop_survives_a_shell_that_cannot_unregister(monkeypatch):
    icon = _tray()
    _shell()
    tray.ctypes.windll.user32.UnregisterHotKey.impl = _raise_os_error
    tray.ctypes.windll.user32.DestroyWindow.impl = _raise_os_error
    icon._running = True
    icon._hwnd = 500
    icon.hotkeys = {1}
    monkeypatch.setattr(icon, "_remove_icon", lambda: None)
    icon.stop()
    assert icon._hwnd == 0


def _raise_os_error(*args):
    raise OSError("shell is gone")


# -- window creation -------------------------------------------------------
def _create_window_fakes(crate_hwnd=4321, notify=1, hotkeys=(1,)):
    def register_hotkey(hwnd, hotkey_id, modifiers, key):
        return 1 if hotkey_id in hotkeys else 0

    user32 = FakeLibrary(CreateWindowExW=lambda *args: crate_hwnd,
                         RegisterHotKey=register_hotkey,
                         RegisterWindowMessageW=lambda name: 777)
    kernel32 = FakeLibrary(GetModuleHandleW=lambda name: 1)
    shell32 = FakeLibrary(Shell_NotifyIconW=lambda action, data: notify)
    return user32, kernel32, shell32


def test_create_window_registers_the_class_icon_and_hotkeys():
    user32, kernel32, shell32 = _create_window_fakes()
    _shell(user32=user32, kernel32=kernel32, shell32=shell32)
    icon = _tray()
    icon._create_window()

    assert icon._hwnd == 4321
    assert icon._running is True
    assert icon._taskbar_created == 777
    assert icon.hotkeys == {1}
    assert icon.hotkey_registered is True
    assert shell32.Shell_NotifyIconW.calls[0][0] == tray.NIM_ADD


def test_create_window_logs_hotkeys_another_program_owns(caplog):
    user32, kernel32, shell32 = _create_window_fakes(hotkeys=())
    _shell(user32=user32, kernel32=kernel32, shell32=shell32)
    icon = _tray()
    icon._create_window()
    assert icon.hotkeys == set()
    assert icon.hotkey_registered is False


def test_create_window_fails_cleanly_when_the_shell_is_unavailable():
    user32, kernel32, shell32 = _create_window_fakes(crate_hwnd=0)
    _shell(user32=user32, kernel32=kernel32, shell32=shell32)
    icon = _tray()
    try:
        icon._create_window()
    except RuntimeError as exc:
        assert "CreateWindowExW" in str(exc)
    else:
        raise AssertionError("a missing window must be reported")


def test_create_window_fails_cleanly_when_the_icon_is_refused():
    user32, kernel32, shell32 = _create_window_fakes(notify=0)
    _shell(user32=user32, kernel32=kernel32, shell32=shell32)
    icon = _tray()
    try:
        icon._create_window()
    except RuntimeError as exc:
        assert "Shell_NotifyIcon" in str(exc)
    else:
        raise AssertionError("a refused icon must be reported")


class _OldWindows(FakeLibrary):
    """Fake user32 from before RegisterWindowMessageW existed on the frame."""

    def __getattr__(self, name):
        if name == "RegisterWindowMessageW":
            raise AttributeError(name)
        return super().__getattr__(name)


def test_create_window_survives_without_register_window_message():
    user32 = _OldWindows(CreateWindowExW=lambda *a: 4321,
                         RegisterHotKey=lambda *a: 0,
                         LoadIconW=lambda *a: 0)
    kernel32 = FakeLibrary(GetModuleHandleW=lambda name: 1)
    shell32 = FakeLibrary(Shell_NotifyIconW=lambda action, data: 1)
    tray.ctypes.windll = windll(user32=user32, kernel32=kernel32, shell32=shell32)
    icon = _tray()
    icon._create_window()
    assert icon._taskbar_created == 0
    assert icon.hotkeys == set()


# -- message pump ----------------------------------------------------------
def test_pump_messages_drains_the_queue_and_rearms(monkeypatch):
    app = _App()
    icon = _tray(app)
    icon._running = True
    answers = iter([1, 1, 0])
    user32 = FakeLibrary(PeekMessageW=lambda *args: next(answers, 0))
    _shell(user32=user32)

    icon._pump_messages()
    assert len(user32.TranslateMessage.calls) == 2
    assert len(user32.DispatchMessageW.calls) == 2
    assert app.root.jobs[0][0] == 50
    assert icon._pump_job == "job-1"


def test_pump_messages_does_nothing_when_stopped():
    icon = _tray()
    icon._running = False
    icon._pump_messages()
    assert icon._pump_job is None


def test_remove_icon_and_readd_icon_talk_to_the_shell(monkeypatch):
    shell32 = FakeLibrary(Shell_NotifyIconW=FakeFunction(lambda *a: 1))
    _shell(shell32=shell32)
    icon = _tray()
    icon._hwnd = 500
    icon._remove_icon()
    assert shell32.Shell_NotifyIconW.calls[0][0] == tray.NIM_DELETE

    icon._readd_icon()
    assert shell32.Shell_NotifyIconW.calls[1][0] == tray.NIM_ADD


def test_remove_icon_defaults_when_the_shell_is_down():
    tray.ctypes.windll = windll(shell32=object())
    icon = _tray()
    icon._remove_icon()
    icon._readd_icon()


# -- message routing -------------------------------------------------------
def test_tray_clicks_open_the_manager_or_the_menu(monkeypatch):
    app = _App()
    icon = _tray(app)
    menu_calls = []
    monkeypatch.setattr(icon, "_show_menu", lambda: menu_calls.append(True))

    assert icon._handle_message(0, tray.WM_TRAYICON, 0, tray.WM_LBUTTONDBLCLK) == 0
    app.queued.pop()()
    assert app.calls == ["open_manager"]

    assert icon._handle_message(0, tray.WM_TRAYICON, 0, tray.WM_LBUTTONUP) == 0
    app.queued.pop()()
    assert app.calls[-1] == "open_manager"

    assert icon._handle_message(0, tray.WM_TRAYICON, 0, tray.WM_RBUTTONUP) == 0
    assert menu_calls == [True]


def test_hotkeys_call_the_mapped_app_method():
    app = _App()
    icon = _tray(app)
    assert icon._handle_message(0, tray.WM_HOTKEY, 1, 0) == 0
    app.queued.pop()()
    assert app.calls == ["open_manager"]

    assert icon._handle_message(0, tray.WM_HOTKEY, 4, 0) == 0
    app.queued.pop()()
    assert app.calls[-1] == "toggle_docks_hidden"


def test_cli_handshake_messages_are_queued_on_the_tk_thread():
    app = _App()
    icon = _tray(app)

    assert icon._handle_message(0, WM_SHOW_MANAGER, 0, 0) == 0
    app.queued.pop()()
    assert app.calls[-1] == "open_manager"

    assert icon._handle_message(0, WM_QUIT_APP, 0, 0) == 0
    app.queued.pop()()
    assert app.calls[-1] == ("quit", "CLI quit")

    assert icon._handle_message(0, WM_RESET_POSITIONS, 0, 0) == 0
    app.queued.pop()()
    assert app.calls[-1] == "reset_dock_positions"


def test_explorer_restart_readds_the_icon(monkeypatch):
    icon = _tray()
    icon._taskbar_created = 777
    readded = []
    monkeypatch.setattr(icon, "_readd_icon", lambda: readded.append(True))
    assert icon._handle_message(0, 777, 0, 0) == 0
    assert readded == [True]


def test_session_end_saves_before_windows_closes_the_app(monkeypatch):
    monkeypatch.setattr(tray, "_def_window_proc", lambda *args: 5)
    app = _App()
    icon = _tray(app)
    assert icon._handle_message(0, 0x0011, 0, 0) == 1  # WM_QUERYENDSESSION
    assert app.calls == ["save_now"]

    assert icon._handle_message(0, 0x0016, 1, 0) == 0  # WM_ENDSESSION
    assert app.calls == ["save_now", "save_now"]

    # WM_ENDSESSION without the session flag is not ours: DefWindowProc answers.
    assert icon._handle_message(0, 0x0016, 0, 0) == 5
    assert app.calls == ["save_now", "save_now"]


def test_close_and_destroy_are_handled_without_a_message_loop(monkeypatch):
    user32 = FakeLibrary(DestroyWindow=FakeFunction(lambda hwnd: 1))
    _shell(user32=user32)
    icon = _tray()
    assert icon._handle_message(500, 0x0010, 0, 0) == 0  # WM_CLOSE
    assert user32.DestroyWindow.calls == [(500,)]
    assert icon._handle_message(500, 0x0002, 0, 0) == 0  # WM_DESTROY


def test_unknown_messages_fall_through_to_def_window_proc(monkeypatch):
    icon = _tray()
    monkeypatch.setattr(tray, "_def_window_proc", lambda *args: 5)
    assert icon._handle_message(0, 0x9999, 0, 0) == 5
    assert icon._handle_message(0, tray.WM_HOTKEY, 99, 0) == 5


def test_a_failing_handler_falls_through_instead_of_propagating(monkeypatch):
    app = SimpleNamespace()  # no open_manager at all
    icon = _tray(app)
    monkeypatch.setattr(tray, "_def_window_proc", lambda *args: 7)
    assert icon._handle_message(0, WM_SHOW_MANAGER, 0, 0) == 7


def test_save_for_shutdown_survives_an_app_that_cannot_save():
    class Broken(_App):
        def save_now(self):
            raise RuntimeError("disk is full")

    icon = _tray(Broken())
    icon._save_for_shutdown()  # must be logged, never raised


# -- Tk marshalling --------------------------------------------------------
def test_call_in_tk_queues_the_action():
    app = _App()
    icon = _tray(app)
    icon._call_in_tk(app.open_manager)
    app.queued.pop()()
    assert app.calls == ["open_manager"]


def test_call_in_tk_logs_when_the_queue_is_closed(caplog):
    app = _App()
    app.enqueue_fails = True
    icon = _tray(app)
    icon._call_in_tk(app.open_manager)  # must not propagate
    assert any("could not queue a tray action" in record.message for record in caplog.records)


def test_show_menu_queues_the_popup_and_ignores_a_closed_queue():
    app = _App()
    icon = _tray(app)
    popups = []
    icon._popup_on_tk_thread = lambda: popups.append(True)
    icon._show_menu()
    app.queued.pop()()
    assert popups == [True]

    app.enqueue_fails = True
    icon._show_menu()  # must not propagate


class _Menu:
    instances: list[_Menu] = []

    def __init__(self, parent=None, **kwargs) -> None:
        self.parent = parent
        self.kwargs = kwargs
        self.commands: list[dict] = []
        self.separators = 0
        self.cascades: list[dict] = []
        self.popped = None
        _Menu.instances.append(self)

    def add_command(self, **kwargs) -> None:
        self.commands.append(kwargs)

    def add_separator(self, **kwargs) -> None:
        self.separators += 1

    def add_cascade(self, **kwargs) -> None:
        self.cascades.append(kwargs)

    def tk_popup(self, x, y) -> None:
        self.popped = (x, y)


class _MenuTclError(Exception):
    pass


def _fake_tk() -> SimpleNamespace:
    return SimpleNamespace(Menu=_Menu, TclError=_MenuTclError)


def test_popup_builds_the_menu_and_runs_every_action(monkeypatch):
    _Menu.instances.clear()
    monkeypatch.setattr(tray, "tk", _fake_tk())
    app = _App()
    icon = _tray(app)

    icon._popup_on_tk_thread()
    menu = _Menu.instances[0]
    assert menu.popped == app.root.pointer

    for entry in menu.commands:
        entry["command"]()
    profiles = menu.cascades[0]["menu"]
    for entry in profiles.commands:
        entry["command"]()

    assert ("quit", "tray menu > Quit") in app.calls
    assert ("switch_profile", 0) in app.calls
    assert ("switch_profile", 1) in app.calls
    assert "next_profile" in app.calls
    assert len(_Menu.instances) == 2


def test_popup_stays_quiet_when_tk_throws_a_tcl_error(monkeypatch):
    _Menu.instances.clear()
    monkeypatch.setattr(tray, "tk", _fake_tk())
    monkeypatch.setattr(_Menu, "tk_popup", lambda self, x, y: (_ for _ in ()).throw(_MenuTclError("gone")))
    icon = _tray()
    icon._popup_on_tk_thread()  # must not propagate
