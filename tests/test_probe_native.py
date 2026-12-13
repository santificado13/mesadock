"""Behaviour of the probe layer against a fake user32/kernel32.

probe.py is what the CLI uses to find, inspect and message the running app
without Tk. Every call is a ctypes call, so the tests replace ``ctypes.windll``
with doubles and assert the values the layer derives from them.
"""
from __future__ import annotations

import os

from fakewin import FakeFunction, FakeLibrary, set_struct, set_value, windll

from mesadock.win32 import probe


def _enable(monkeypatch, user32=None, kernel32=None) -> None:
    monkeypatch.setattr(probe, "_WINDOWS", True)
    monkeypatch.setattr(probe, "_declare", lambda: None)
    monkeypatch.setattr(
        probe.ctypes, "windll",
        windll(user32=user32 if user32 is not None else FakeLibrary(),
               kernel32=kernel32 if kernel32 is not None else FakeLibrary()))


def _pid_function(pids):
    def get_pid(hwnd, pointer):
        set_value(pointer, pids.get(int(hwnd), 0))
        return 7

    return get_pid


def _window_info_functions(titles):
    def class_name(hwnd, buffer, size):
        buffer.value = "MesaDockTrayWindow"
        return len("MesaDockTrayWindow")

    def text(hwnd, buffer, size):
        buffer.value = titles.get(int(hwnd), "")
        return len(titles.get(int(hwnd), ""))

    def rect(hwnd, pointer):
        set_struct(pointer, left=10, top=20, right=110, bottom=70)
        return 1

    return class_name, text, rect


def test_declare_registers_pointer_sized_prototypes():
    # Real ctypes.windll: _declare only assigns argtypes/restype, no call is made.
    probe._declare()
    assert probe.ctypes.windll.user32.FindWindowW.restype is not None
    assert probe.ctypes.windll.kernel32.OpenProcess.restype is not None


def test_find_window_returns_the_handle_and_survives_failures(monkeypatch):
    _enable(monkeypatch, user32=FakeLibrary(FindWindowW=lambda cls, title: 77))
    assert probe.find_window("MesaDockTrayWindow", None) == 77

    _enable(monkeypatch, user32=FakeLibrary(FindWindowW=lambda cls, title: None))
    assert probe.find_window("MesaDockTrayWindow", None) == 0

    def boom(cls, title):
        raise OSError("user32 is unavailable")

    _enable(monkeypatch, user32=FakeLibrary(FindWindowW=boom))
    assert probe.find_window("MesaDockTrayWindow", None) == 0


def test_window_pid_reads_the_process_behind_the_window(monkeypatch):
    _enable(monkeypatch, user32=FakeLibrary(GetWindowThreadProcessId=_pid_function({11: 4242})))
    assert probe.window_pid(11) == 4242
    assert probe.window_pid(99) == 0
    assert probe.window_pid(0) == 0  # a NULL handle is nothing, not a crash


def test_window_pid_returns_zero_when_user32_raises(monkeypatch):
    def boom(hwnd, pointer):
        raise OSError("denied")

    _enable(monkeypatch, user32=FakeLibrary(GetWindowThreadProcessId=boom))
    assert probe.window_pid(11) == 0


def test_window_info_reports_class_title_rect_and_visibility(monkeypatch):
    class_name, text, rect = _window_info_functions({11: "MesaDock dock Work"})
    user32 = FakeLibrary(GetClassNameW=class_name, GetWindowTextW=text, GetWindowRect=rect,
                         IsWindowVisible=lambda hwnd: 1 if int(hwnd) == 11 else 0)
    _enable(monkeypatch, user32=user32)

    info = probe.window_info(11)
    assert info == {
        "hwnd": 11,
        "class_name": "MesaDockTrayWindow",
        "title": "MesaDock dock Work",
        "visible": True,
        "rect": (10, 20, 100, 50),
    }
    assert probe.window_info(0) == {}
    assert probe.window_info(12)["title"] == ""


def test_window_info_degrades_when_the_call_raises(monkeypatch):
    def boom(hwnd, buffer, size):
        raise OSError("gone")

    _enable(monkeypatch, user32=FakeLibrary(GetClassNameW=boom))
    assert probe.window_info(11) == {}


def test_list_windows_filters_by_pid_and_title_prefix(monkeypatch):
    class_name, text, rect = _window_info_functions(
        {101: "MesaDock dock Work", 102: "Some other window"})

    def enum_windows(callback, data):
        for hwnd in (101, 102):
            if not callback(hwnd, data):
                break
        return 1

    user32 = FakeLibrary(GetWindowThreadProcessId=_pid_function({101: 5, 102: 6}),
                         GetClassNameW=class_name, GetWindowTextW=text, GetWindowRect=rect,
                         IsWindowVisible=lambda hwnd: 1, EnumWindows=enum_windows)
    _enable(monkeypatch, user32=user32)

    found = probe.list_windows(5)
    assert [item["hwnd"] for item in found] == [101]
    assert probe.list_windows(5, "MesaDock")[0]["title"] == "MesaDock dock Work"
    assert probe.list_windows(5, "Nothing") == []
    assert probe.list_windows(0) == []
    assert probe.list_windows(6)[0]["hwnd"] == 102


def test_list_windows_returns_empty_when_enumeration_raises(monkeypatch):
    def boom(callback, data):
        raise OSError("enum failed")

    _enable(monkeypatch, user32=FakeLibrary(EnumWindows=boom))
    assert probe.list_windows(5) == []


def test_list_windows_skips_windows_without_information(monkeypatch):
    monkeypatch.setattr(probe, "window_info", lambda hwnd: {})
    _enable(monkeypatch, user32=FakeLibrary(
        GetWindowThreadProcessId=_pid_function({101: 5}),
        EnumWindows=lambda callback, data: (callback(101, 0), 1)[1]))
    assert probe.list_windows(5) == []


def test_post_message_reports_success_and_failure(monkeypatch):
    _enable(monkeypatch, user32=FakeLibrary(PostMessageW=lambda hwnd, msg, w, lparam: 1))
    assert probe.post_message(11, 0x0400) is True

    _enable(monkeypatch, user32=FakeLibrary(PostMessageW=lambda hwnd, msg, w, lparam: 0))
    assert probe.post_message(11, 0x0400) is False
    assert probe.post_message(0, 0x0400) is False

    def boom(hwnd, msg, w, lparam):
        raise OSError("gone")

    _enable(monkeypatch, user32=FakeLibrary(PostMessageW=boom))
    assert probe.post_message(11, 0x0400) is False


def test_process_image_name_reads_and_releases_the_handle(monkeypatch):
    def image_name(handle, flags, buffer, size):
        buffer.value = r"C:\Program Files\MesaDock\MesaDock.exe"
        return 1

    kernel32 = FakeLibrary(OpenProcess=lambda access, inherit, pid: 99,
                           QueryFullProcessImageNameW=image_name)
    _enable(monkeypatch, kernel32=kernel32)

    assert probe.process_image_name(1234).endswith("MesaDock.exe")
    assert kernel32.CloseHandle.calls == [(99,)]
    assert probe.process_image_name(0) == ""


def test_process_image_name_defaults_when_it_is_unreadable(monkeypatch):
    _enable(monkeypatch, kernel32=FakeLibrary(OpenProcess=lambda access, inherit, pid: 0))
    assert probe.process_image_name(1234) == ""

    kernel32 = FakeLibrary(OpenProcess=lambda access, inherit, pid: 99,
                           QueryFullProcessImageNameW=lambda handle, flags, buf, size: 0)
    _enable(monkeypatch, kernel32=kernel32)
    assert probe.process_image_name(1234) == ""

    def boom(handle, flags, buf, size):
        raise OSError("denied")

    _enable(monkeypatch, kernel32=FakeLibrary(OpenProcess=lambda a, i, p: 99,
                                              QueryFullProcessImageNameW=boom))
    assert probe.process_image_name(1234) == ""


def test_open_process_keeps_a_full_handle(monkeypatch):
    _enable(monkeypatch, kernel32=FakeLibrary(OpenProcess=lambda access, inherit, pid: 123456789))
    assert probe.open_process(1234) == 123456789

    _enable(monkeypatch, kernel32=FakeLibrary(OpenProcess=lambda access, inherit, pid: None))
    assert probe.open_process(1234) == 0
    assert probe.open_process(0) == 0

    def boom(access, inherit, pid):
        raise OSError("denied")

    _enable(monkeypatch, kernel32=FakeLibrary(OpenProcess=boom))
    assert probe.open_process(1234) == 0


def test_mutex_exists_tells_a_live_mutex_from_a_missing_one(monkeypatch):
    kernel32 = FakeLibrary(OpenMutexW=lambda access, inherit, name: 55)
    _enable(monkeypatch, kernel32=kernel32)
    assert probe.mutex_exists("Local\\MesaDock.SingleInstance") is True
    assert kernel32.CloseHandle.calls == [(55,)]

    _enable(monkeypatch, kernel32=FakeLibrary(OpenMutexW=lambda a, i, n: 0))
    assert probe.mutex_exists("Local\\MesaDock.SingleInstance") is False
    assert probe.mutex_exists("") is False

    def boom(access, inherit, name):
        raise OSError("denied")

    _enable(monkeypatch, kernel32=FakeLibrary(OpenMutexW=boom))
    assert probe.mutex_exists("Local\\MesaDock.SingleInstance") is False


def test_find_process_matches_the_executable_name(monkeypatch):
    own = os.getpid()

    def enum_processes(buffer, size, needed):
        for index, pid in enumerate((0, own, 1234, 2222)):
            buffer[index] = pid
        set_value(needed, 4 * 4)
        return 1

    def image_name(handle, flags, buffer, size):
        buffer.value = r"C:\Apps\MesaDock\MesaDock.exe" if handle == 1234 else r"C:\Other.exe"
        return 1

    kernel32 = FakeLibrary(K32EnumProcesses=enum_processes,
                           OpenProcess=lambda access, inherit, pid: pid,
                           QueryFullProcessImageNameW=image_name)
    _enable(monkeypatch, kernel32=kernel32)

    assert probe.find_process("MESADOCK.EXE") == 1234
    assert probe.find_process("nothing.exe") == 0
    assert probe.find_process("") == 0


def test_find_process_returns_zero_when_enumeration_fails(monkeypatch):
    _enable(monkeypatch, kernel32=FakeLibrary(K32EnumProcesses=lambda buf, size, needed: 0))
    assert probe.find_process("MesaDock.exe") == 0

    def boom(buf, size, needed):
        raise OSError("denied")

    _enable(monkeypatch, kernel32=FakeLibrary(K32EnumProcesses=boom))
    assert probe.find_process("MesaDock.exe") == 0


def test_process_alive_distinguishes_running_and_exited(monkeypatch):
    def exit_code(code):
        def get_code(handle, pointer):
            set_value(pointer, code)
            return 1

        return get_code

    kernel32 = FakeLibrary(OpenProcess=lambda access, inherit, pid: 9,
                           GetExitCodeProcess=exit_code(probe.STILL_ACTIVE))
    _enable(monkeypatch, kernel32=kernel32)
    assert probe.process_alive(1234) is True

    _enable(monkeypatch, kernel32=FakeLibrary(OpenProcess=lambda a, i, p: 9,
                                              GetExitCodeProcess=exit_code(42)))
    assert probe.process_alive(1234) is False

    # A denied handle still means the process exists.
    _enable(monkeypatch, kernel32=FakeLibrary(OpenProcess=lambda a, i, p: 0,
                                              GetLastError=lambda: probe.ERROR_ACCESS_DENIED))
    assert probe.process_alive(1234) is True

    _enable(monkeypatch, kernel32=FakeLibrary(OpenProcess=lambda a, i, p: 0,
                                              GetLastError=lambda: 2))
    assert probe.process_alive(1234) is False

    # GetExitCodeProcess failing to answer cannot be read as "exited".
    _enable(monkeypatch, kernel32=FakeLibrary(OpenProcess=lambda a, i, p: 9,
                                              GetExitCodeProcess=lambda h, p: 0))
    assert probe.process_alive(1234) is True
    assert probe.process_alive(0) is False


def test_wait_process_reads_the_wait_result(monkeypatch):
    _enable(monkeypatch, kernel32=FakeLibrary(WaitForSingleObject=lambda handle, ms: probe.WAIT_OBJECT_0))
    assert probe.wait_process(9) is True

    _enable(monkeypatch, kernel32=FakeLibrary(WaitForSingleObject=lambda handle, ms: 258))
    assert probe.wait_process(9) is False
    assert probe.wait_process(0) is True  # no handle: nothing to wait for

    def boom(handle, ms):
        raise OSError("bad handle")

    _enable(monkeypatch, kernel32=FakeLibrary(WaitForSingleObject=boom))
    assert probe.wait_process(9) is False


def test_close_handle_only_calls_for_a_real_handle(monkeypatch):
    kernel32 = FakeLibrary(CloseHandle=lambda handle: 1)
    _enable(monkeypatch, kernel32=kernel32)
    probe.close_handle(0)
    assert kernel32.CloseHandle.calls == []
    probe.close_handle(9)
    assert kernel32.CloseHandle.calls == [(9,)]

    def boom(handle):
        raise OSError("bad handle")

    _enable(monkeypatch, kernel32=FakeLibrary(CloseHandle=boom))
    probe.close_handle(9)  # must not raise


def test_wait_for_exit_uses_the_handle_when_it_has_one(monkeypatch):
    closed = []
    monkeypatch.setattr(probe, "open_process", lambda pid: 9)
    monkeypatch.setattr(probe, "wait_process", lambda handle, timeout: handle == 9)
    monkeypatch.setattr(probe, "close_handle", closed.append)

    assert probe.wait_for_exit(1234, timeout=0.1) is True
    assert closed == [9]


def test_wait_for_exit_polls_when_no_handle_could_be_opened(monkeypatch):
    monkeypatch.setattr(probe, "open_process", lambda pid: 0)
    monkeypatch.setattr(probe, "process_alive", lambda pid: False)
    assert probe.wait_for_exit(1234, timeout=0.2) is True

    monkeypatch.setattr(probe, "process_alive", lambda pid: True)
    assert probe.wait_for_exit(1234, timeout=0.0) is False


def test_windows_absent_returns_the_documented_defaults(monkeypatch):
    monkeypatch.setattr(probe, "_WINDOWS", False)
    assert probe.find_window("x") == 0
    assert probe.window_pid(1) == 0
    assert probe.window_info(1) == {}
    assert probe.list_windows(1) == []
    assert probe.post_message(1, 2) is False
    assert probe.process_image_name(1) == ""
    assert probe.open_process(1) == 0
    assert probe.mutex_exists("m") is False
    assert probe.find_process("x.exe") == 0
    assert probe.process_alive(1) is False
    assert probe.wait_process(1) is True
    probe.close_handle(1)
    assert probe.wait_for_exit(1, timeout=0.0) is True


def test_enum_windows_is_skipped_without_winfunctype(monkeypatch):
    monkeypatch.setattr(probe, "_WINDOWS", True)
    monkeypatch.setattr(probe, "_ENUM_PROC", None)
    monkeypatch.setattr(probe.ctypes, "windll", windll(user32=FakeLibrary(), kernel32=FakeLibrary()))
    assert probe.list_windows(5) == []


def test_fake_library_creates_one_function_per_name():
    library = FakeLibrary(Real=FakeFunction(lambda: 3))
    assert library.Real() == 3
    assert library.Other is library.Other
