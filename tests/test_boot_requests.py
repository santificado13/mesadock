"""Boot handshakes: single instance, CLI quit/reset requests and the GUI start.

The app is never started for real: MesaDockApp, the DPI call and the window
probe are replaced, and the request files live in the temporary MESADOCK_HOME.
"""
from __future__ import annotations

import ctypes
import os
import sys
import types

from fakewin import FakeFunction, FakeLibrary, windll

from mesadock import app_boot
from mesadock.core import paths
from mesadock.core.ipc import (
    MANAGER_TITLE,
    MUTEX_NAME,
    TRAY_WINDOW_CLASS,
    WM_QUIT_APP,
    WM_SHOW_MANAGER,
)


# -- streams ---------------------------------------------------------------
def test_ensure_streams_keeps_working_streams(monkeypatch):
    out, err = sys.stdout, sys.stderr
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    app_boot.ensure_streams()
    assert sys.stdout is out and sys.stderr is err


def test_ensure_streams_creates_the_log_folder_in_a_fresh_home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESADOCK_HOME", str(tmp_path / "fresh"))
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    original = sys.stdout
    try:
        app_boot.ensure_streams()
        stream = sys.stdout
        assert sys.stderr is stream
        assert stream is not None
        assert (tmp_path / "fresh" / "logs" / "mesadock.log").exists()
        assert "mesadock.log" in getattr(stream, "name", "")
    finally:
        stream = sys.stdout
        sys.stdout = original
        sys.stderr = original
        if stream is not None:
            stream.close()


def test_ensure_streams_falls_back_to_devnull_when_the_log_cannot_open(monkeypatch):
    def boom():
        raise OSError("access denied")

    monkeypatch.setattr(app_boot.paths, "logs_dir", boom)
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    original = sys.stdout
    try:
        app_boot.ensure_streams()
        stream = sys.stdout
        assert sys.stderr is stream
        assert os.devnull in getattr(stream, "name", "")
    finally:
        stream = sys.stdout
        sys.stdout = original
        sys.stderr = original
        if stream is not None:
            stream.close()


# -- request files ---------------------------------------------------------
def test_write_request_is_atomic_and_carries_the_pid(tmp_path):
    path = tmp_path / "quit.request"
    app_boot._write_request(path)
    text = path.read_text(encoding="utf-8")
    assert text.startswith(f"pid {os.getpid()} at ")
    assert not path.with_suffix(path.suffix + ".tmp").exists()


def test_write_request_stays_quiet_when_the_folder_is_gone(tmp_path):
    path = tmp_path / "missing" / "quit.request"
    app_boot._write_request(path)  # must not raise
    assert not path.exists()


def test_request_quit_delivers_and_leaves_the_fallback_file(home, monkeypatch):
    deliveries = []
    monkeypatch.setattr(app_boot, "_post_to_tray", lambda message: deliveries.append(message) or True)
    assert app_boot.request_quit() is True
    assert deliveries == [WM_QUIT_APP]
    assert paths.quit_request_file().exists()


def test_request_reset_reports_an_undelivered_message(home, monkeypatch):
    monkeypatch.setattr(app_boot, "_post_to_tray", lambda message: False)
    assert app_boot.request_reset_positions() is False
    assert paths.reset_request_file().exists()


def test_drop_request_files_clears_leftovers(home):
    paths.quit_request_file().write_text("x", encoding="utf-8")
    paths.reset_request_file().write_text("x", encoding="utf-8")
    app_boot.drop_request_files()
    assert not paths.quit_request_file().exists()
    assert not paths.reset_request_file().exists()
    app_boot.drop_request_files()  # nothing to delete: still quiet


def test_post_to_tray_uses_the_probe_handle(home, monkeypatch):
    from mesadock.win32 import probe

    seen = []
    monkeypatch.setattr(probe, "find_window", lambda cls, title=None: 77 if cls == TRAY_WINDOW_CLASS else 0)
    monkeypatch.setattr(probe, "post_message", lambda hwnd, message: seen.append((hwnd, message)) or True)
    assert app_boot._post_to_tray(WM_SHOW_MANAGER) is True
    assert seen == [(77, WM_SHOW_MANAGER)]


# -- single instance -------------------------------------------------------
def test_already_running_trusts_a_mutex_with_a_live_window(home, monkeypatch):
    kernel32 = FakeLibrary(CreateMutexW=lambda *args: 123, GetLastError=lambda: 183)
    monkeypatch.setattr(ctypes, "windll", windll(kernel32=kernel32))
    monkeypatch.setattr(app_boot, "_a_mesadock_window_exists", lambda: True)
    assert app_boot.already_running() is True
    assert app_boot._MUTEX_HANDLE == 123
    assert kernel32.CreateMutexW.calls[0][2] == MUTEX_NAME


def test_already_running_takes_over_a_stale_mutex(home, monkeypatch, caplog):
    monkeypatch.setattr(ctypes, "windll", windll(
        kernel32=FakeLibrary(CreateMutexW=lambda *args: 123, GetLastError=lambda: 183)))
    monkeypatch.setattr(app_boot, "_a_mesadock_window_exists", lambda: False)
    assert app_boot.already_running() is False
    assert any("Stale single-instance mutex" in record.message for record in caplog.records)


def test_already_running_is_false_for_a_fresh_mutex(home, monkeypatch):
    monkeypatch.setattr(ctypes, "windll", windll(
        kernel32=FakeLibrary(CreateMutexW=lambda *args: 123, GetLastError=lambda: 0)))
    assert app_boot.already_running() is False


def test_already_running_defaults_when_ctypes_is_unavailable(home, monkeypatch):
    monkeypatch.setattr(ctypes, "windll", windll())
    assert app_boot.already_running() is False


def test_a_mesadock_window_is_found_by_class_or_title(home, monkeypatch):
    def by_class(cls, title):
        return 55 if cls == TRAY_WINDOW_CLASS else None

    monkeypatch.setattr(ctypes, "windll", windll(user32=FakeLibrary(FindWindowW=by_class)))
    assert app_boot._a_mesadock_window_exists() is True

    def by_title(cls, title):
        return 66 if cls is None and title == MANAGER_TITLE else None

    monkeypatch.setattr(ctypes, "windll", windll(user32=FakeLibrary(FindWindowW=by_title)))
    assert app_boot._a_mesadock_window_exists() is True

    monkeypatch.setattr(ctypes, "windll", windll(user32=FakeLibrary(FindWindowW=lambda cls, title: None)))
    assert app_boot._a_mesadock_window_exists() is False

    monkeypatch.setattr(ctypes, "windll", windll())
    assert app_boot._a_mesadock_window_exists() is False


def test_notify_existing_instance_restores_the_manager_and_the_tray(home, monkeypatch):
    def find_window(cls, title):
        if cls is None and title == MANAGER_TITLE:
            return 111
        if cls == TRAY_WINDOW_CLASS:
            return 222
        return None

    user32 = FakeLibrary(FindWindowW=find_window, ShowWindow=FakeFunction(),
                         SetForegroundWindow=FakeFunction(), PostMessageW=FakeFunction())
    monkeypatch.setattr(ctypes, "windll", windll(user32=user32))

    assert app_boot.notify_existing_instance() is True
    assert user32.ShowWindow.calls[-1] == (111, 9)
    assert user32.SetForegroundWindow.calls[-1] == (111,)
    assert user32.PostMessageW.calls[-1][0:2] == (222, WM_SHOW_MANAGER)
    assert paths.show_request_file().exists()


def test_notify_existing_instance_only_posts_to_the_tray(home, monkeypatch):
    def find_window(cls, title):
        return 222 if cls == TRAY_WINDOW_CLASS else None

    user32 = FakeLibrary(FindWindowW=find_window, ShowWindow=FakeFunction(),
                         SetForegroundWindow=FakeFunction(), PostMessageW=FakeFunction())
    monkeypatch.setattr(ctypes, "windll", windll(user32=user32))
    assert app_boot.notify_existing_instance() is True
    assert user32.ShowWindow.calls == []
    assert user32.PostMessageW.calls[-1][0:2] == (222, WM_SHOW_MANAGER)


def test_notify_existing_instance_falls_back_to_the_handshake_file(home, monkeypatch):
    monkeypatch.setattr(ctypes, "windll", windll())
    assert app_boot.notify_existing_instance() is True
    assert paths.show_request_file().read_text(encoding="utf-8") == "1"


def test_notify_existing_instance_reports_when_nothing_could_be_written(home, monkeypatch, tmp_path):
    monkeypatch.setattr(ctypes, "windll", windll())
    monkeypatch.setattr(app_boot.paths, "show_request_file",
                        lambda: tmp_path / "missing" / "show.request")
    assert app_boot.notify_existing_instance() is False


# -- run_app ---------------------------------------------------------------
class _FakeRoot:
    def __init__(self) -> None:
        self.ran = False

    def mainloop(self) -> None:
        self.ran = True


class _FakeStore:
    def __init__(self, folders) -> None:
        self.folders = folders


def _fake_app_class(calls, folders=(), fail=False):
    class _FakeApp:
        def __init__(self) -> None:
            self.root = _FakeRoot()
            self.store = _FakeStore(list(folders))

        def start(self, minimized=None) -> None:
            if fail:
                raise RuntimeError("Tk could not start")
            calls["minimized"] = minimized

    return _FakeApp


def _prepare_run(monkeypatch, calls, folders=(), fail=False):
    from mesadock.ui import app as app_module
    from mesadock.win32 import dpi

    monkeypatch.setattr(app_boot, "configure_logging", lambda *args, **kwargs: None)
    monkeypatch.setattr(app_boot, "already_running", lambda: False)
    monkeypatch.setattr(app_boot, "drop_request_files", lambda: calls.setdefault("dropped", True))
    monkeypatch.setattr(app_boot, "notify_existing_instance", lambda: calls.setdefault("notified", True))
    monkeypatch.setattr(dpi, "enable_per_monitor_v2", lambda: "test")
    monkeypatch.setattr(app_module, "MesaDockApp", _fake_app_class(calls, folders, fail))


def test_run_app_starts_a_first_run_with_a_window(home, monkeypatch):
    calls = {}
    _prepare_run(monkeypatch, calls)
    monkeypatch.delenv("MESADOCK_SELFTEST_ADD", raising=False)

    assert app_boot.run_app() == 0
    assert calls["dropped"] is True
    assert calls["minimized"] is False  # nothing to click on: show the Manager


def test_run_app_starts_minimised_once_docks_exist(home, monkeypatch):
    calls = {}
    _prepare_run(monkeypatch, calls, folders=[object()])
    assert app_boot.run_app() == 0
    assert calls["minimized"] is None


def test_run_app_honours_the_show_manager_flag(home, monkeypatch):
    calls = {}
    _prepare_run(monkeypatch, calls, folders=[object()])
    assert app_boot.run_app(show_manager=True) == 0
    assert calls["minimized"] is False


def test_run_app_hands_over_to_an_instance_that_is_already_running(home, monkeypatch):
    calls = {}
    _prepare_run(monkeypatch, calls)
    monkeypatch.setattr(app_boot, "already_running", lambda: True)

    assert app_boot.run_app() == 0
    assert calls["notified"] is True
    assert "dropped" not in calls
    assert "minimized" not in calls


def test_run_app_schedules_the_selftest_when_asked(home, monkeypatch):
    calls = {}
    _prepare_run(monkeypatch, calls)
    monkeypatch.setenv("MESADOCK_SELFTEST_ADD", "1")

    def schedule(app, log):
        calls["selftest"] = True

    monkeypatch.setattr(app_boot, "_schedule_add_selftest", schedule)
    assert app_boot.run_app() == 0
    assert calls["selftest"] is True


def test_run_app_reports_a_failure_to_start_the_gui(home, monkeypatch):
    from tkinter import messagebox

    calls = {}
    _prepare_run(monkeypatch, calls, fail=True)
    shown = []
    monkeypatch.setattr(messagebox, "showerror", lambda title, text: shown.append((title, text)))

    assert app_boot.run_app() == 1
    assert shown and shown[0][0] == "MesaDock"


def test_run_app_survives_a_broken_error_dialog(home, monkeypatch):
    from tkinter import messagebox

    calls = {}
    _prepare_run(monkeypatch, calls, fail=True)

    def boom(title, text):
        raise RuntimeError("no display")

    monkeypatch.setattr(messagebox, "showerror", boom)
    assert app_boot.run_app() == 1


# -- selftest --------------------------------------------------------------
class _Log:
    def __init__(self) -> None:
        self.lines = []

    def info(self, message, *args) -> None:
        self.lines.append(("info", message % args if args else message))

    def error(self, message, *args) -> None:
        self.lines.append(("error", message % args if args else message))


def test_selftest_adds_a_shortcut_on_the_desktop(monkeypatch, tmp_path):
    from mesadock.win32 import shell

    events = []

    class _Root:
        def after(self, delay, callback):
            self.delay = delay
            self.callback = callback

    class _App:
        def __init__(self) -> None:
            self.root = _Root()
            self.store = types.SimpleNamespace(folders=[types.SimpleNamespace(id="f1")])

        def open_panel(self, folder, force=False):
            events.append(("panel", folder.id, force))

        def add_paths_to_dock(self, folder_id, paths):
            events.append(("add", folder_id, list(paths)))
            return 1

    monkeypatch.setattr(shell, "known_desktop_dir", lambda: tmp_path)
    monkeypatch.setattr(shell, "create_shortcut", lambda lnk, target: events.append(("shortcut", lnk)))

    app = _App()
    log = _Log()
    app_boot._schedule_add_selftest(app, log)
    assert app.root.delay == 1500
    app.root.callback()

    assert events[0] == ("panel", "f1", True)
    assert events[1][0] == "shortcut"
    assert events[1][1].endswith("__mesadock_selftest__.lnk")
    assert events[2] == ("add", "f1", [events[1][1]])
    assert ("info", "SELFTEST: added=1") in log.lines


def test_selftest_creates_a_dock_when_there_is_none(monkeypatch, tmp_path):
    from mesadock.win32 import shell

    events = []

    class _Root:
        def after(self, delay, callback):
            self.callback = callback

    class _App:
        def __init__(self) -> None:
            self.root = _Root()
            self.store = types.SimpleNamespace(folders=[])
            self.created = types.SimpleNamespace(id="new")

        def add_dock(self, name, style):
            events.append(("add_dock", name, style))
            return types.SimpleNamespace(id="new")

        def open_panel(self, folder, force=False):
            events.append(("panel", folder.id, force))

        def add_paths_to_dock(self, folder_id, paths):
            return 0

    monkeypatch.setattr(shell, "known_desktop_dir", lambda: tmp_path)
    monkeypatch.setattr(shell, "create_shortcut", lambda lnk, target: None)

    app = _App()
    app_boot._schedule_add_selftest(app, _Log())
    app.root.callback()
    assert events[0] == ("add_dock", "SELFTEST", "ring")
    assert events[1] == ("panel", "new", True)


def test_selftest_logs_instead_of_crashing(monkeypatch, tmp_path):
    from mesadock.win32 import shell

    class _Root:
        def after(self, delay, callback):
            self.callback = callback

    class _App:
        def __init__(self) -> None:
            self.root = _Root()
            self.store = types.SimpleNamespace(folders=[types.SimpleNamespace(id="f1")])

        def open_panel(self, folder, force=False):
            raise RuntimeError("panel failed")

    monkeypatch.setattr(shell, "known_desktop_dir", lambda: tmp_path)
    log = _Log()
    app = _App()
    app_boot._schedule_add_selftest(app, log)
    app.root.callback()  # must not propagate
    assert any(level == "error" for level, _text in log.lines)
