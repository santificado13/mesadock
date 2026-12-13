"""Monitor enumeration with a fake user32: rects, work areas and the stable name."""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from fakewin import FakeLibrary, set_struct, windll

from mesadock.win32 import monitors
from mesadock.win32.monitors import Monitor


def _monitor_info(monitors_by_handle):
    def get_info(hmonitor, pointer):
        spec = monitors_by_handle.get(int(hmonitor))
        if spec is None:
            return 0
        left, top, right, bottom, work_bottom, flags, name = spec
        set_struct(pointer,
                   rcMonitor=wintypes.RECT(left, top, right, bottom),
                   rcWork=wintypes.RECT(left, top, right, work_bottom),
                   dwFlags=flags,
                   szDevice=name)
        return 1

    return get_info


def _enum_display(hmonitors):
    def enum(hdc, clip, callback, data):
        for handle in hmonitors:
            callback(handle, None, None, 0)
        return 1

    return enum


def test_list_monitors_reads_rects_work_areas_and_names(monkeypatch):
    specs = {
        1: (0, 0, 1920, 1080, 1040, 1, "\\\\.\\DISPLAY1"),
        2: (1920, 0, 3840, 1080, 1080, 0, "\\\\.\\DISPLAY2"),
    }
    user32 = FakeLibrary(GetMonitorInfoW=_monitor_info(specs),
                         EnumDisplayMonitors=_enum_display([2, 1]))
    monkeypatch.setattr(monitors.ctypes, "windll", windll(user32=user32))
    monkeypatch.setattr(monitors, "scale_for_monitor", lambda h: 1.5 if h == 1 else 1.0)

    found = monitors.list_monitors()
    assert [item.handle for item in found] == [1, 2]  # primary first
    first, second = found
    assert first.rect == (0, 0, 1920, 1080)
    assert first.work == (0, 0, 1920, 1040)
    assert first.scale == 1.5 and first.primary is True
    assert first.name == "\\\\.\\DISPLAY1"
    assert second.rect == (1920, 0, 1920, 1080)
    assert second.work == (1920, 0, 1920, 1080)
    assert second.primary is False


def test_list_monitors_skips_handles_the_system_cannot_describe(monkeypatch):
    user32 = FakeLibrary(GetMonitorInfoW=_monitor_info({}),
                         EnumDisplayMonitors=_enum_display([1, 2]))
    monkeypatch.setattr(monitors.ctypes, "windll", windll(user32=user32))
    found = monitors.list_monitors()
    # No monitor described: the 1920x1080 fallback keeps the app usable.
    assert [(m.rect, m.primary) for m in found] == [((0, 0, 1920, 1080), True)]


def test_list_monitors_falls_back_when_enumeration_raises(monkeypatch):
    def boom(hdc, clip, callback, data):
        raise OSError("no shell")

    monkeypatch.setattr(monitors.ctypes, "windll", windll(user32=FakeLibrary(EnumDisplayMonitors=boom)))
    found = monitors.list_monitors()
    assert len(found) == 1
    assert found[0].work == (0, 0, 1920, 1040)


def test_list_monitors_defaults_without_windows(monkeypatch):
    monkeypatch.setattr(monitors, "is_windows", lambda: False)
    found = monitors.list_monitors()
    assert found[0].rect == (0, 0, 1920, 1080)
    assert found[0].primary is True
    assert monitors.virtual_screen() == (0, 0, 1920, 1080)


def test_virtual_screen_uses_the_system_metrics(monkeypatch):
    metrics = {76: -1920, 77: 0, 78: 3840, 79: 1080}
    user32 = FakeLibrary(GetSystemMetrics=lambda index: metrics.get(index, 0))
    monkeypatch.setattr(monitors.ctypes, "windll", windll(user32=user32))
    assert monitors.virtual_screen() == (-1920, 0, 3840, 1080)


def test_virtual_screen_replaces_a_zero_size_with_a_sane_default(monkeypatch):
    user32 = FakeLibrary(GetSystemMetrics=lambda index: 0)
    monkeypatch.setattr(monitors.ctypes, "windll", windll(user32=user32))
    assert monitors.virtual_screen() == (0, 0, 1920, 1080)


def test_virtual_screen_defaults_when_user32_is_missing(monkeypatch):
    monkeypatch.setattr(monitors.ctypes, "windll", windll())
    assert monitors.virtual_screen() == (0, 0, 1920, 1080)


def _monitor(handle, rect, work, scale=1.0, primary=False, name=""):
    return Monitor(handle, rect, work, scale, primary, name)


def test_primary_monitor_prefers_the_flagged_one(monkeypatch):
    primary = _monitor(1, (0, 0, 1920, 1080), (0, 0, 1920, 1040), primary=True)
    other = _monitor(2, (1920, 0, 1920, 1080), (1920, 0, 1920, 1080))
    monkeypatch.setattr(monitors, "list_monitors", lambda: [primary, other])
    assert monitors.primary_monitor() is primary


def test_primary_monitor_falls_back_to_the_first(monkeypatch):
    first = _monitor(1, (0, 0, 1920, 1080), (0, 0, 1920, 1040))
    second = _monitor(2, (1920, 0, 1920, 1080), (1920, 0, 1920, 1080))
    monkeypatch.setattr(monitors, "list_monitors", lambda: [first, second])
    assert monitors.primary_monitor() is first


def test_monitor_at_returns_the_screen_under_the_point(monkeypatch):
    left = _monitor(1, (0, 0, 1920, 1080), (0, 0, 1920, 1040), primary=True)
    right = _monitor(2, (1920, 0, 1920, 1080), (1920, 0, 1920, 1080))
    monkeypatch.setattr(monitors, "list_monitors", lambda: [left, right])

    assert monitors.monitor_at(500, 500) is left
    assert monitors.monitor_at(2000, 10) is right
    assert monitors.monitor_at(9999, 9999) is left


def test_work_rects_lists_every_work_area(monkeypatch):
    one = _monitor(1, (0, 0, 1920, 1080), (0, 0, 1920, 1040))
    two = _monitor(2, (1920, 0, 1920, 1080), (1920, 0, 1920, 1080))
    monkeypatch.setattr(monitors, "list_monitors", lambda: [one, two])
    assert monitors.work_rects() == [(0, 0, 1920, 1040), (1920, 0, 1920, 1080)]


def test_monitor_struct_keeps_the_display_name():
    monitor = _monitor(7, (1, 2, 3, 4), (5, 6, 7, 8), scale=2.0, name="\\\\.\\DISPLAY3")
    assert (monitor.handle, monitor.rect, monitor.work) == (7, (1, 2, 3, 4), (5, 6, 7, 8))
    assert monitor.name == "\\\\.\\DISPLAY3"
    assert ctypes.sizeof(wintypes.RECT) == 16
