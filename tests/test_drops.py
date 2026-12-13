"""Drag-and-drop plumbing against fake Win32/OLE calls.

The module sits behind Explorer's drag source, the clipboard and a WNDPROC
subclass. All of that is replaced here, so the assertions cover the routing
decisions (WM_DROPFILES vs. every other message, CF_HDROP vs. a drag object)
without dragging anything or touching the real clipboard.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from fakewin import FakeFunction, FakeLibrary, set_struct, set_value, windll

from mesadock.win32 import drops


def _enable(monkeypatch, user32=None, kernel32=None, shell32=None, ole32=None, shlwapi=None) -> None:
    monkeypatch.setattr(drops, "desktop_enabled", lambda: True)
    monkeypatch.setattr(
        drops.ctypes, "windll",
        windll(user32=user32 if user32 is not None else FakeLibrary(),
               kernel32=kernel32 if kernel32 is not None else FakeLibrary(),
               shell32=shell32 if shell32 is not None else FakeLibrary(),
               ole32=ole32 if ole32 is not None else FakeLibrary(),
               shlwapi=shlwapi if shlwapi is not None else FakeLibrary()))


class _Root:
    def __init__(self) -> None:
        self.scheduled: list[tuple[int, object]] = []
        self.cancelled: list[str] = []
        self.fail = False

    def after(self, delay: int, callback):
        if self.fail:
            raise RuntimeError("Tk is gone")
        self.scheduled.append((delay, callback))
        return f"job-{len(self.scheduled)}"

    def after_cancel(self, job: str) -> None:
        self.cancelled.append(job)


class _App:
    def __init__(self) -> None:
        self.root = _Root()


# -- pointer polling -------------------------------------------------------
def test_button_down_reads_the_left_button(monkeypatch):
    _enable(monkeypatch, user32=FakeLibrary(GetAsyncKeyState=lambda key: 0x8000))
    assert drops.button_down() is True

    _enable(monkeypatch, user32=FakeLibrary(GetAsyncKeyState=lambda key: 0))
    assert drops.button_down() is False

    monkeypatch.setattr(drops, "desktop_enabled", lambda: False)
    assert drops.button_down() is False


def test_button_down_defaults_when_user32_raises(monkeypatch):
    def boom(key):
        raise OSError("gone")

    _enable(monkeypatch, user32=FakeLibrary(GetAsyncKeyState=boom))
    assert drops.button_down() is False


def test_cursor_pos_reads_the_pointer(monkeypatch):
    _enable(monkeypatch, user32=FakeLibrary(
        GetCursorPos=lambda pointer: set_struct(pointer, x=10, y=20) or 1))
    assert drops.cursor_pos() == (10, 20)

    _enable(monkeypatch, user32=FakeLibrary(GetCursorPos=lambda pointer: 0))
    assert drops.cursor_pos() == (0, 0)

    monkeypatch.setattr(drops, "desktop_enabled", lambda: False)
    assert drops.cursor_pos() == (0, 0)


def test_cursor_pos_defaults_when_user32_raises(monkeypatch):
    def boom(pointer):
        raise OSError("gone")

    _enable(monkeypatch, user32=FakeLibrary(GetCursorPos=boom))
    assert drops.cursor_pos() == (0, 0)


# -- clipboard -------------------------------------------------------------
def test_extract_paths_turns_a_url_into_a_local_path(monkeypatch):
    def path_from_url(buffer, size):
        buffer.value = r"C:\Users\me\file.lnk"
        return 3

    _enable(monkeypatch, shlwapi=FakeLibrary(PathCreateFromUrlW=path_from_url))
    assert drops._extract_paths(1) == [r"C:\Users\me\file.lnk"]
    assert drops._extract_paths(0) == []

    _enable(monkeypatch, shlwapi=FakeLibrary(PathCreateFromUrlW=lambda buffer, size: -1))
    assert drops._extract_paths(1) == []


def test_clipboard_files_reads_cf_hdrop_and_closes_the_clipboard(monkeypatch):
    monkeypatch.setattr(drops, "_paths_from_hdrop", lambda handle: [r"C:\a.lnk"] if handle == 1234 else [])
    user32 = FakeLibrary(OpenClipboard=lambda hwnd: 1,
                         IsClipboardFormatAvailable=lambda fmt: 1,
                         GetClipboardData=lambda fmt: 1234)
    _enable(monkeypatch, user32=user32)

    assert drops.clipboard_files() == [r"C:\a.lnk"]
    assert user32.CloseClipboard.calls == [()]


def test_clipboard_files_handles_every_unavailable_state(monkeypatch):
    _enable(monkeypatch, user32=FakeLibrary(OpenClipboard=lambda hwnd: 0))
    assert drops.clipboard_files() == []

    user32 = FakeLibrary(OpenClipboard=lambda hwnd: 1,
                         IsClipboardFormatAvailable=lambda fmt: 0)
    _enable(monkeypatch, user32=user32)
    assert drops.clipboard_files() == []
    assert user32.CloseClipboard.calls == [()]

    monkeypatch.setattr(drops, "desktop_enabled", lambda: False)
    assert drops.clipboard_files() == []


def test_clipboard_files_defaults_when_the_clipboard_raises(monkeypatch):
    def boom(hwnd):
        raise OSError("denied")

    _enable(monkeypatch, user32=FakeLibrary(OpenClipboard=boom))
    assert drops.clipboard_files() == []


def test_drop_paths_from_clipboard_is_the_public_alias(monkeypatch):
    monkeypatch.setattr(drops, "clipboard_files", lambda: ["x"])
    assert drops.drop_paths_from_clipboard() == ["x"]


# -- DropWatcher -----------------------------------------------------------
def _watcher(hit, on_enter=None, on_leave=None, on_drop=None):
    app = _App()
    watcher = drops.DropWatcher(
        app, hit,
        on_enter or (lambda target: None),
        on_leave or (lambda target: None),
        on_drop or (lambda target, paths: None))
    return app, watcher


def test_drop_watcher_enters_and_leaves_the_dock_under_the_pointer(monkeypatch):
    events = []
    app, watcher = _watcher(
        lambda x, y: "dock" if (x, y) == (10, 20) else None,
        on_enter=lambda target: events.append(("enter", target)),
        on_leave=lambda target: events.append(("leave", target)))

    monkeypatch.setattr(drops, "button_down", lambda: True)
    monkeypatch.setattr(drops, "cursor_pos", lambda: (10, 20))
    watcher.start()
    assert events == [("enter", "dock")]
    assert watcher._job == "job-1"
    assert app.root.scheduled[0][0] == 60

    watcher.start()  # already running: no second tick
    assert len(app.root.scheduled) == 1

    monkeypatch.setattr(drops, "cursor_pos", lambda: (500, 500))
    watcher._tick()
    assert events[-1] == ("leave", "dock")
    assert watcher._target is None


def test_drop_watcher_stop_cancels_the_pending_tick(monkeypatch):
    app, watcher = _watcher(lambda x, y: None)
    monkeypatch.setattr(drops, "button_down", lambda: False)
    monkeypatch.setattr(drops, "cursor_pos", lambda: (0, 0))
    watcher.start()
    watcher.stop()
    assert watcher._running is False
    assert app.root.cancelled == ["job-1"]
    watcher.stop()  # idempotent


def test_drop_watcher_stop_ignores_a_tk_that_already_died(monkeypatch):
    app, watcher = _watcher(lambda x, y: None)
    watcher._running = True
    watcher._job = "job-9"

    def boom(job):
        raise RuntimeError("main loop is gone")

    monkeypatch.setattr(app.root, "after_cancel", boom)
    watcher.stop()
    assert watcher._job is None


def test_drop_watcher_drops_files_on_the_dock_under_the_pointer(monkeypatch):
    events = []
    _app, watcher = _watcher(
        lambda x, y: "dock",
        on_leave=lambda target: events.append(("leave", target)),
        on_drop=lambda target, paths: events.append(("drop", target, list(paths))))

    monkeypatch.setattr(drops, "button_down", lambda: True)
    monkeypatch.setattr(drops, "cursor_pos", lambda: (1, 2))
    monkeypatch.setattr(drops, "clipboard_files", lambda: [r"C:\a.lnk"])
    watcher.start()
    assert watcher._target == "dock"
    assert events == []          # hovering alone must not drop anything

    monkeypatch.setattr(drops, "button_down", lambda: False)
    watcher._tick()
    assert events == [("leave", "dock"), ("drop", "dock", [r"C:\a.lnk"])]
    assert watcher._target is None


def test_drop_watcher_release_away_from_a_dock_does_not_drop(monkeypatch):
    events = []
    _app, watcher = _watcher(
        lambda x, y: "dock" if (x, y) == (1, 2) else None,
        on_leave=lambda target: events.append(("leave", target)),
        on_drop=lambda target, paths: events.append(("drop", target, list(paths))))

    monkeypatch.setattr(drops, "button_down", lambda: True)
    monkeypatch.setattr(drops, "cursor_pos", lambda: (1, 2))
    monkeypatch.setattr(drops, "clipboard_files", lambda: [r"C:\a.lnk"])
    watcher.start()

    monkeypatch.setattr(drops, "button_down", lambda: False)
    monkeypatch.setattr(drops, "cursor_pos", lambda: (500, 500))
    watcher._tick()
    assert events == [("leave", "dock")]
    assert watcher._target is None


def test_drop_watcher_gives_up_when_tk_cannot_schedule_the_next_tick(monkeypatch):
    app, watcher = _watcher(lambda x, y: None)
    monkeypatch.setattr(drops, "button_down", lambda: False)
    monkeypatch.setattr(drops, "cursor_pos", lambda: (0, 0))
    app.root.fail = True
    watcher.start()
    assert watcher._running is False


def test_drop_watcher_tick_is_inert_after_stop(monkeypatch):
    _app, watcher = _watcher(lambda x, y: None)
    watcher._running = False
    watcher._tick()
    assert watcher._job is None


# -- WM_DROPFILES subclass -------------------------------------------------
def test_declare_wm_drop_signatures_types_every_call(monkeypatch):
    user32 = FakeLibrary()
    shell32 = FakeLibrary()
    _enable(monkeypatch, user32=user32, shell32=shell32)
    drops._declare_wm_drop_signatures()
    assert user32.SetWindowLongPtrW.argtypes is not None
    assert shell32.DragAcceptFiles.argtypes is not None
    assert user32.CallWindowProcW.restype is ctypes.c_ssize_t


def test_accept_drops_subclasses_the_toplevel_once(monkeypatch):
    window = type("Window", (), {"winfo_id": lambda self: 99})()
    monkeypatch.setattr(drops, "top_level_hwnd", lambda hwnd: 500)
    user32 = FakeLibrary(GetWindowLongPtrW=lambda hwnd, index: 0,
                         SetWindowLongPtrW=lambda hwnd, index, value: 0)
    shell32 = FakeLibrary(DragAcceptFiles=FakeFunction())
    _enable(monkeypatch, user32=user32, shell32=shell32)
    drops._SUBCLASSED.clear()
    try:
        assert drops.accept_drops(window, lambda paths: None) is True
        wndproc_calls = [call for call in user32.SetWindowLongPtrW.calls
                         if call[1] == drops._GWLP_WNDPROC]
        assert len(wndproc_calls) == 1
        assert 500 in drops._SUBCLASSED
        assert shell32.DragAcceptFiles.calls[0] == (500, True)

        assert drops.accept_drops(window, lambda paths: None) is True
        wndproc_calls = [call for call in user32.SetWindowLongPtrW.calls
                         if call[1] == drops._GWLP_WNDPROC]
        assert len(wndproc_calls) == 1  # already subclassed: no second hook
    finally:
        drops._SUBCLASSED.clear()


def test_accept_drops_refuses_without_a_desktop_or_a_toplevel(monkeypatch):
    window = type("Window", (), {"winfo_id": lambda self: 99})()
    monkeypatch.setattr(drops, "desktop_enabled", lambda: False)
    assert drops.accept_drops(window, lambda paths: None) is False

    _enable(monkeypatch)
    monkeypatch.setattr(drops, "top_level_hwnd", lambda hwnd: 0)
    assert drops.accept_drops(window, lambda paths: None) is False


def test_accept_drops_defaults_when_the_window_is_gone(monkeypatch):
    class Gone:
        def winfo_id(self):
            raise RuntimeError("window destroyed")

    _enable(monkeypatch)
    assert drops.accept_drops(Gone(), lambda paths: None) is False


def test_drop_proc_routes_wm_dropfiles_to_the_callback(monkeypatch):
    received = []
    monkeypatch.setattr(drops, "_paths_from_hdrop", lambda handle: [r"C:\a.lnk"] if handle else [])
    shell32 = FakeLibrary(DragFinish=FakeFunction())
    _enable(monkeypatch, shell32=shell32, user32=FakeLibrary())

    proc = drops._make_drop_proc(received.extend)
    assert proc(500, drops._WM_DROPFILES, 4242, 0) == 0
    assert received == [r"C:\a.lnk"]
    assert shell32.DragFinish.calls == [(4242,)]


def test_drop_proc_swallows_a_failing_callback(monkeypatch):
    monkeypatch.setattr(drops, "_paths_from_hdrop", lambda handle: ["x"])
    shell32 = FakeLibrary(DragFinish=FakeFunction())
    _enable(monkeypatch, shell32=shell32, user32=FakeLibrary())

    def explode(paths):
        raise ValueError("the caller is broken")

    proc = drops._make_drop_proc(explode)
    assert proc(500, drops._WM_DROPFILES, 1, 0) == 0
    assert shell32.DragFinish.calls == [(1,)]


def test_drop_proc_ignores_an_empty_drop_and_unreadable_paths(monkeypatch):
    called = []
    monkeypatch.setattr(drops, "_paths_from_hdrop", lambda handle: [])
    _enable(monkeypatch, user32=FakeLibrary(), shell32=FakeLibrary(DragFinish=FakeFunction()))
    proc = drops._make_drop_proc(called.append)
    assert proc(500, drops._WM_DROPFILES, 1, 0) == 0
    assert called == []

    def boom(handle):
        raise OSError("bad handle")

    monkeypatch.setattr(drops, "_paths_from_hdrop", boom)
    assert proc(500, drops._WM_DROPFILES, 1, 0) == 0


def test_drop_proc_forwards_every_other_message_to_the_old_proc(monkeypatch):
    user32 = FakeLibrary(CallWindowProcW=lambda old, hwnd, msg, wparam, lparam: 42)
    _enable(monkeypatch, user32=user32)
    proc = drops._make_drop_proc(lambda paths: None)
    drops._SUBCLASSED.clear()
    try:
        drops._SUBCLASSED[500] = (9999, proc)
        assert proc(500, 0x0010, 0, 0) == 42
        assert user32.CallWindowProcW.calls[0][0] == 9999

        assert proc(501, 0x0010, 0, 0) == 0  # not subclassed: DefWindowProc result
    finally:
        drops._SUBCLASSED.clear()


# -- HDROP reading ---------------------------------------------------------
def test_paths_from_hdrop_reads_every_file(monkeypatch):
    files = [r"C:\a.lnk", r"C:\b.lnk"]

    def query(pointer, index, buffer, size):
        if index == 0xFFFFFFFF:
            return len(files)
        name = files[index]
        if buffer is None:
            return len(name)
        buffer.value = name
        return len(name)

    _enable(monkeypatch, shell32=FakeLibrary(DragQueryFileW=query))
    assert drops._paths_from_hdrop(1) == files
    assert drops._paths_from_hdrop(0) == []
    assert drops.ctypes.windll.shell32.DragQueryFileW.argtypes is not None


def test_paths_from_hdrop_defaults_when_the_shell_is_unavailable(monkeypatch):
    monkeypatch.setattr(drops.ctypes, "windll", windll(shell32=object()))
    assert drops._paths_from_hdrop(1) == []


def test_shell32_helper_types_drag_query_file(monkeypatch):
    shell32 = FakeLibrary(DragQueryFileW=lambda *args: 0)
    monkeypatch.setattr(drops.ctypes, "windll", windll(shell32=shell32))
    assert drops._shell32() is shell32
    assert shell32.DragQueryFileW.argtypes is not None


# -- OLE data object and drop target ---------------------------------------
# The vtable address is handed to production code, so the Python callback that
# sits in it must stay alive for the whole call (ctypes frees it otherwise).
_KEEP_ALIVE: list = []


def _data_object(get_data_impl) -> int:
    """Address of a fake IDataObject: its first field points at our vtable."""
    function = drops._GETDATA_FN(get_data_impl)
    vtable = (ctypes.c_void_p * 4)()
    vtable[3] = ctypes.cast(function, ctypes.c_void_p)
    holder = (ctypes.c_void_p * 1)(ctypes.cast(vtable, ctypes.c_void_p))
    _KEEP_ALIVE.append((function, vtable, holder))
    return ctypes.addressof(holder)


def test_paths_from_data_object_reads_cf_hdrop(monkeypatch):
    seen = {}

    def get_data(this, fmt_ptr, medium_ptr):
        seen["format"] = fmt_ptr.contents.cfFormat
        medium_ptr.contents.hGlobal = 1234
        return drops.S_OK

    data_object = _data_object(get_data)

    monkeypatch.setattr(drops, "_paths_from_hdrop", lambda handle: ["C:\\a.lnk"] if handle == 1234 else [])
    released = []
    _enable(monkeypatch, ole32=FakeLibrary(ReleaseStgMedium=lambda medium: released.append(medium)))

    assert drops._paths_from_data_object(data_object) == ["C:\\a.lnk"]
    assert seen["format"] == drops.CF_HDROP
    assert released


def test_paths_from_data_object_gives_up_when_getdata_fails(monkeypatch):
    def get_data(this, fmt_ptr, medium_ptr):
        return 1

    _enable(monkeypatch)
    assert drops._paths_from_data_object(_data_object(get_data)) == []
    assert drops._paths_from_data_object(0) == []


def test_paths_from_data_object_swallows_broken_objects(monkeypatch):
    data_object = _data_object(lambda this, fmt, medium: drops.S_OK)

    def boom(value):
        raise RuntimeError("not a data object")

    monkeypatch.setattr(drops, "_as_pointer", boom)
    _enable(monkeypatch)
    assert drops._paths_from_data_object(data_object) == []


def _drop_target(monkeypatch, callback=None):
    ole32 = FakeLibrary(CLSIDFromString=lambda text, pointer: 0,
                        RegisterDragDrop=lambda hwnd, pointer: 0,
                        ReleaseStgMedium=FakeFunction())
    monkeypatch.setattr(drops.ctypes, "windll", windll(ole32=ole32))
    return drops._DropTarget(500, callback or (lambda paths: None)), ole32


def test_drop_target_query_interface_answers_unknown_and_drop(monkeypatch):
    target, _ole32 = _drop_target(monkeypatch)
    unknown = drops._Guid()
    out = ctypes.pointer(ctypes.c_void_p())
    assert target._query_interface(0, ctypes.pointer(unknown), out) == drops.S_OK
    assert target.refs == 2
    assert out[0] == target.pointer.value

    other = drops._Guid()
    other.Data1 = 7
    assert target._query_interface(0, ctypes.pointer(other), out) == drops.E_NOINTERFACE
    assert out[0] is None


def test_drop_target_query_interface_rejects_bad_arguments(monkeypatch):
    target, _ole32 = _drop_target(monkeypatch)
    assert target._query_interface(0, None, ctypes.pointer(ctypes.c_void_p())) == drops.E_NOINTERFACE
    assert target._query_interface(0, ctypes.pointer(drops._Guid()), None) == drops.E_POINTER


def test_drop_target_reference_counting_keeps_the_target_alive(monkeypatch):
    target, _ole32 = _drop_target(monkeypatch)
    assert target._add_ref(0) == 2
    assert target._add_ref(0) == 3
    assert target._release(0) == 2
    assert target._release(0) == 1
    assert target._release(0) == 1  # never drops below one while registered


def test_drop_target_drag_events_always_offer_copy(monkeypatch):
    target, _ole32 = _drop_target(monkeypatch)
    effect = ctypes.pointer(wintypes.DWORD())
    point = wintypes.POINT(1, 2)
    assert target._drag_enter(0, 0, 0, point, effect) == drops.S_OK
    assert effect[0] == drops.DROPEFFECT_COPY
    assert target._drag_over(0, 0, point, effect) == drops.S_OK
    assert target._drag_leave(0) == drops.S_OK
    assert target._drag_enter(0, 0, 0, point, None) == drops.S_OK


def test_drop_target_drop_hands_the_paths_to_the_callback(monkeypatch):
    received = []
    target, _ole32 = _drop_target(monkeypatch, callback=received.extend)
    monkeypatch.setattr(drops, "_paths_from_data_object", lambda data: ["C:\\a.lnk"])
    effect = ctypes.pointer(wintypes.DWORD())
    assert target._drop(0, 1234, 0, wintypes.POINT(), effect) == drops.S_OK
    assert effect[0] == drops.DROPEFFECT_COPY
    assert received == ["C:\\a.lnk"]


def test_drop_target_drop_swallows_an_empty_drop_and_callback_failure(monkeypatch):
    calls = []

    def callback(paths):
        calls.append(paths)
        raise ValueError("caller failed")

    target, _ole32 = _drop_target(monkeypatch, callback=callback)
    monkeypatch.setattr(drops, "_paths_from_data_object", lambda data: ["x"])
    assert target._drop(0, 1234, 0, wintypes.POINT(), None) == drops.S_OK
    assert calls == [["x"]]

    monkeypatch.setattr(drops, "_paths_from_data_object", lambda data: [])
    calls.clear()
    assert target._drop(0, 1234, 0, wintypes.POINT(), None) == drops.S_OK
    assert calls == []


def test_drop_target_register_reports_the_ole_result(monkeypatch):
    target, ole32 = _drop_target(monkeypatch)
    assert target.register() is True

    ole32.RegisterDragDrop = FakeFunction(lambda hwnd, pointer: 1)
    assert target.register() is False

    def boom(hwnd, pointer):
        raise RuntimeError("ole is gone")

    ole32.RegisterDragDrop = FakeFunction(boom)
    assert target.register() is False


def test_register_reuses_an_existing_target(monkeypatch):
    class FakeTarget:
        def __init__(self, hwnd, callback):
            self.hwnd = hwnd
            self.callback = callback
            self.registered = False

        def register(self):
            self.registered = True
            return True

    monkeypatch.setattr(drops, "_DropTarget", FakeTarget)
    drops._TARGETS.clear()
    try:
        received = []
        assert drops._register(500, received.extend) is True
        assert drops._TARGETS[500].registered is True
        assert drops._register(500, list.extend) is True
        assert drops._TARGETS[500].callback is list.extend
        assert len(drops._TARGETS) == 1
    finally:
        drops._TARGETS.clear()


def test_register_refuses_a_target_ole_will_not_accept(monkeypatch):
    class Rejected:
        def __init__(self, hwnd, callback):
            pass

        def register(self):
            return False

    monkeypatch.setattr(drops, "_DropTarget", Rejected)
    drops._TARGETS.clear()
    try:
        assert drops._register(500, lambda paths: None) is False
        assert 500 not in drops._TARGETS
    finally:
        drops._TARGETS.clear()


def test_register_survives_a_target_that_cannot_be_built(monkeypatch):
    def boom(hwnd, callback):
        raise RuntimeError("no COM")

    monkeypatch.setattr(drops, "_DropTarget", boom)
    drops._TARGETS.clear()
    assert drops._register(500, lambda paths: None) is False


def test_declare_ole_signatures_types_every_call(monkeypatch):
    ole32 = FakeLibrary()
    monkeypatch.setattr(drops.ctypes, "windll", windll(ole32=ole32))
    drops._declare_ole_signatures()
    assert ole32.CLSIDFromString.argtypes is not None
    assert ole32.RegisterDragDrop.argtypes is not None


def test_guid_set_uses_clsid_from_string(monkeypatch):
    ole32 = FakeLibrary(CLSIDFromString=FakeFunction())
    monkeypatch.setattr(drops.ctypes, "windll", windll(ole32=ole32))
    guid = drops._Guid("{00000122-0000-0000-C000-000000000046}")
    assert guid.Data1 == 0
    assert ole32.CLSIDFromString.calls
    assert drops._same_guid(drops._Guid(), drops._Guid()) is True


# -- blocking helper -------------------------------------------------------
def test_wait_for_button_release_returns_without_sleeping_when_up(monkeypatch):
    monkeypatch.setattr(drops, "button_down", lambda: False)
    assert drops.wait_for_button_release(timeout=0.2) is True


def test_wait_for_button_release_times_out(monkeypatch):
    monkeypatch.setattr(drops, "button_down", lambda: True)
    assert drops.wait_for_button_release(timeout=0.0) is False


def test_drop_files_struct_matches_the_win32_layout():
    assert ctypes.sizeof(drops._DropFiles) == 20
    assert set_value is not None
