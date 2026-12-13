"""The ctypes wrappers must treat a NULL handle as "nothing", never crash.

ctypes returns ``None`` for a NULL HWND/HANDLE when the restype is declared, and
``int(None)`` used to take down ``doctor --windows`` whenever MesaDock was not
running -- the exact case the command exists for.
"""
from __future__ import annotations

import types

from mesadock.win32 import probe


class _NullFunction:
    argtypes = None
    restype = None

    def __call__(self, *args):
        return None


class _NullLibrary:
    def __getattr__(self, name):
        return _NullFunction()


def _fake_windll(monkeypatch) -> None:
    monkeypatch.setattr(probe, "_WINDOWS", True)
    monkeypatch.setattr(probe, "_declare", lambda: None)
    monkeypatch.setattr(probe.ctypes, "windll", types.SimpleNamespace(
        user32=_NullLibrary(), kernel32=_NullLibrary()))


def test_find_window_turns_a_null_handle_into_zero(monkeypatch):
    _fake_windll(monkeypatch)
    assert probe.find_window("MesaDockTrayWindow", "MesaDock tray") == 0


def test_open_process_turns_a_null_handle_into_zero(monkeypatch):
    _fake_windll(monkeypatch)
    assert probe.open_process(1234) == 0
