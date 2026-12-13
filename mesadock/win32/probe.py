"""Inspect and message MesaDock's own windows from another process.

The CLI runs without Tk: to quit the app, ask it to reposition the docks or
report where every dock is, it needs nothing but Win32. Every call declares
argtypes and restype; an undeclared HWND comes back as a C int and is truncated
on Win64, which silently matches the wrong window (this bit MesaDock before).
"""
from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes
from pathlib import Path

from . import is_windows

SYNCHRONIZE = 0x00100000
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
WAIT_OBJECT_0 = 0
STILL_ACTIVE = 259
ERROR_ACCESS_DENIED = 5

_WINDOWS = is_windows()
_ENUM_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM) if _WINDOWS else None


def _declare() -> None:
    if not _WINDOWS:
        return
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    if _ENUM_PROC is not None:
        user32.EnumWindows.argtypes = [_ENUM_PROC, wintypes.LPARAM]
        user32.EnumWindows.restype = wintypes.BOOL

    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.GetLastError.argtypes = []
    kernel32.GetLastError.restype = wintypes.DWORD
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.OpenMutexW.restype = wintypes.HANDLE
    kernel32.K32EnumProcesses.argtypes = [ctypes.POINTER(wintypes.DWORD), wintypes.DWORD,
                                          ctypes.POINTER(wintypes.DWORD)]
    kernel32.K32EnumProcesses.restype = wintypes.BOOL
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL


def find_window(class_name: str | None = None, title: str | None = None) -> int:
    """Handle of the first top-level window matching the class and/or title."""
    if not _WINDOWS:
        return 0
    _declare()
    try:
        # restype is HWND: a NULL handle comes back as None, not 0.
        return int(ctypes.windll.user32.FindWindowW(class_name, title) or 0)
    except (AttributeError, OSError):
        return 0


def window_pid(hwnd: int) -> int:
    if not _WINDOWS or not hwnd:
        return 0
    _declare()
    pid = wintypes.DWORD()
    try:
        ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    except (AttributeError, OSError):
        return 0
    return int(pid.value)


def window_info(hwnd: int) -> dict:
    """Class, title, rectangle and visibility of one window."""
    if not _WINDOWS or not hwnd:
        return {}
    _declare()
    user32 = ctypes.windll.user32
    try:
        class_name = ctypes.create_unicode_buffer(256)
        title = ctypes.create_unicode_buffer(512)
        user32.GetClassNameW(hwnd, class_name, 256)
        user32.GetWindowTextW(hwnd, title, 512)
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        return {
            "hwnd": int(hwnd),
            "class_name": class_name.value,
            "title": title.value,
            "visible": bool(user32.IsWindowVisible(hwnd)),
            "rect": (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top),
        }
    except (AttributeError, OSError):
        return {}


def list_windows(pid: int, title_prefix: str = "") -> list[dict]:
    """Top-level windows owned by ``pid``, optionally filtered by title prefix."""
    if not _WINDOWS or not pid or _ENUM_PROC is None:
        return []
    _declare()
    found: list[dict] = []

    def callback(hwnd, _data):
        if window_pid(int(hwnd)) != pid:
            return True
        info = window_info(int(hwnd))
        if info and (not title_prefix or str(info.get("title", "")).startswith(title_prefix)):
            found.append(info)
        return True

    try:
        ctypes.windll.user32.EnumWindows(_ENUM_PROC(callback), 0)
    except (AttributeError, OSError):
        return []
    return found


def post_message(hwnd: int, message: int) -> bool:
    if not _WINDOWS or not hwnd:
        return False
    _declare()
    try:
        return bool(ctypes.windll.user32.PostMessageW(hwnd, message, 0, 0))
    except (AttributeError, OSError):
        return False


def process_image_name(pid: int) -> str:
    """Full path of the executable behind ``pid`` ('' when it cannot be read)."""
    if not _WINDOWS or not pid:
        return ""
    _declare()
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return buffer.value
        return ""
    except (AttributeError, OSError):
        return ""
    finally:
        kernel32.CloseHandle(handle)


def open_process(pid: int) -> int:
    """Handle to wait on a process; 0 when it is gone or access is denied."""
    if not _WINDOWS or not pid:
        return 0
    _declare()
    try:
        # restype is HANDLE: access denied comes back as None, not 0.
        return int(ctypes.windll.kernel32.OpenProcess(
            SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, False, pid) or 0)
    except (AttributeError, OSError):
        return 0


def mutex_exists(name: str) -> bool:
    """True when a process still holds the named mutex."""
    if not _WINDOWS or not name:
        return False
    _declare()
    kernel32 = ctypes.windll.kernel32
    try:
        handle = kernel32.OpenMutexW(SYNCHRONIZE, False, name)
    except (AttributeError, OSError):
        return False
    if not handle:
        return False
    kernel32.CloseHandle(handle)
    return True


def find_process(executable_name: str) -> int:
    """PID of a running process with this executable name, or 0.

    A just-started app has no window for a second or two (cold start, Defender);
    looking only for the tray window reported "not running" meanwhile.
    """
    if not _WINDOWS or not executable_name:
        return 0
    _declare()
    kernel32 = ctypes.windll.kernel32
    target = executable_name.lower()
    buffer = (wintypes.DWORD * 8192)()
    needed = wintypes.DWORD()
    try:
        if not kernel32.K32EnumProcesses(buffer, ctypes.sizeof(buffer), ctypes.byref(needed)):
            return 0
    except (AttributeError, OSError):
        return 0
    total = int(needed.value // ctypes.sizeof(wintypes.DWORD))
    own = os.getpid()
    for index in range(total):
        pid = int(buffer[index])
        if not pid or pid == own:
            continue
        if Path(process_image_name(pid)).name.lower() == target:
            return pid
    return 0


def process_alive(pid: int) -> bool:
    """True when the process exists; ACCESS_DENIED also means it exists."""
    if not _WINDOWS or not pid:
        return False
    _declare()
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, False, pid)
    if not handle:
        return int(kernel32.GetLastError()) == ERROR_ACCESS_DENIED
    try:
        code = wintypes.DWORD()
        if kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return int(code.value) == STILL_ACTIVE
        return True
    finally:
        kernel32.CloseHandle(handle)


def wait_process(handle: int, timeout: float = 10.0) -> bool:
    """True when the process behind ``handle`` exited within ``timeout``."""
    if not _WINDOWS or not handle:
        return True
    _declare()
    try:
        result = ctypes.windll.kernel32.WaitForSingleObject(handle, int(max(0.0, timeout) * 1000))
    except (AttributeError, OSError):
        return False
    return int(result) == WAIT_OBJECT_0


def close_handle(handle: int) -> None:
    if not _WINDOWS or not handle:
        return
    _declare()
    try:
        ctypes.windll.kernel32.CloseHandle(handle)
    except (AttributeError, OSError):
        pass


def wait_for_exit(pid: int, timeout: float = 10.0) -> bool:
    """Wait for a process to exit, opening the handle first (PID reuse safe)."""
    handle = open_process(pid)
    if handle:
        try:
            return wait_process(handle, timeout)
        finally:
            close_handle(handle)
    # No handle (access denied, or gone before we looked): poll the process
    # instead of giving up at once, so --timeout still means something.
    deadline = time.monotonic() + max(0.0, timeout)
    while time.monotonic() < deadline:
        if not process_alive(pid):
            return True
        time.sleep(0.2)
    return not process_alive(pid)
