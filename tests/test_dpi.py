"""Per-monitor DPI awareness and scaling, with ctypes replaced."""
from __future__ import annotations

import pytest
from fakewin import FakeLibrary, set_value, windll

from mesadock.win32 import dpi


@pytest.fixture(autouse=True)
def _reset_cache():
    """``_APPLIED`` is a process-wide cache; every test starts unapplied."""
    original = dpi._APPLIED
    dpi._APPLIED = None
    try:
        yield
    finally:
        dpi._APPLIED = original


def _user32(**functions):
    return FakeLibrary(**functions)


def test_enable_prefers_per_monitor_v2(monkeypatch):
    monkeypatch.setattr(dpi.ctypes, "windll", windll(
        user32=_user32(SetProcessDpiAwarenessContext=lambda context: 1)))
    assert dpi.enable_per_monitor_v2() == "per-monitor-v2"
    assert dpi._APPLIED == "per-monitor-v2"
    assert dpi.enable_per_monitor_v2() == "per-monitor-v2"  # cached


def test_enable_falls_back_to_shcore_per_monitor(monkeypatch):
    monkeypatch.setattr(dpi.ctypes, "windll", windll(
        user32=_user32(),
        shcore=FakeLibrary(SetProcessDpiAwareness=lambda value: 0)))
    assert dpi.enable_per_monitor_v2() == "per-monitor"


def test_enable_falls_back_to_system_awareness(monkeypatch):
    monkeypatch.setattr(dpi.ctypes, "windll", windll(
        user32=_user32(SetProcessDPIAware=lambda: 1),
        shcore=FakeLibrary(SetProcessDpiAwareness=lambda value: 1)))
    assert dpi.enable_per_monitor_v2() == "system"


def test_enable_reports_unavailable_when_nothing_works(monkeypatch):
    monkeypatch.setattr(dpi.ctypes, "windll", windll())
    assert dpi.enable_per_monitor_v2() == "unavailable"


def test_enable_is_unavailable_without_windows(monkeypatch):
    monkeypatch.setattr(dpi, "is_windows", lambda: False)
    assert dpi.enable_per_monitor_v2() == "unavailable"
    assert dpi.dpi_for_monitor(1) == (96, 96)


def test_the_cached_mode_is_returned_without_touching_win32(monkeypatch):
    dpi._APPLIED = "per-monitor-v2"
    monkeypatch.setattr(dpi.ctypes, "windll", windll())
    assert dpi.enable_per_monitor_v2() == "per-monitor-v2"


def test_enable_swallows_a_user32_that_raises(monkeypatch):
    def boom(context):
        raise OSError("no dpi api")

    monkeypatch.setattr(dpi.ctypes, "windll", windll(
        user32=_user32(SetProcessDpiAwarenessContext=boom)))
    assert dpi.enable_per_monitor_v2() == "unavailable"


def test_dpi_for_monitor_reads_the_reported_dpi(monkeypatch):
    def get_dpi(hmonitor, monitor_type, dpix, dpiy):
        set_value(dpix, 120)
        set_value(dpiy, 120)
        return 0

    monkeypatch.setattr(dpi.ctypes, "windll", windll(
        shcore=FakeLibrary(GetDpiForMonitor=get_dpi)))
    assert dpi.dpi_for_monitor(1) == (120, 120)


def test_dpi_for_monitor_defaults_when_it_cannot_ask(monkeypatch):
    monkeypatch.setattr(dpi.ctypes, "windll", windll(
        shcore=FakeLibrary(GetDpiForMonitor=lambda *args: 1)))
    assert dpi.dpi_for_monitor(1) == (96, 96)

    monkeypatch.setattr(dpi.ctypes, "windll", windll(shcore=object()))
    assert dpi.dpi_for_monitor(1) == (96, 96)

    def boom(*args):
        raise OSError("gone")

    monkeypatch.setattr(dpi.ctypes, "windll", windll(
        shcore=FakeLibrary(GetDpiForMonitor=boom)))
    assert dpi.dpi_for_monitor(1) == (96, 96)


@pytest.mark.parametrize(("reported", "scale"), [(96, 1.0), (120, 1.25), (48, 0.5), (960, 4.0)])
def test_scale_for_monitor_clamps_a_sane_range(monkeypatch, reported, scale):
    monkeypatch.setattr(dpi, "dpi_for_monitor", lambda hmonitor: (reported, reported))
    assert dpi.scale_for_monitor(1) == scale


def test_dpi_awareness_context_is_per_monitor_v2():
    import ctypes

    assert dpi.DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2.value == ctypes.c_void_p(-4).value
