"""System tray icon via Shell_NotifyIcon.

The icon lives in a message-only Win32 window whose messages are pumped by
the Tk main loop via root.after(). Menu actions are marshalled to Tk with
root.after(0, ...). When the shell is unavailable (headless CI, Explorer not
running) start() reports the failure and the app keeps working without a tray.
"""
from __future__ import annotations

import ctypes
import tkinter as tk
from ctypes import wintypes
from functools import partial
from typing import TYPE_CHECKING, Any

from ..core.i18n import tr
from ..core.ipc import TRAY_WINDOW_CLASS, TRAY_WINDOW_TITLE, WM_QUIT_APP, WM_RESET_POSITIONS, WM_SHOW_MANAGER
from . import theme

if TYPE_CHECKING:
    from .app import MesaDockApp

WM_USER = 0x0400
WM_TRAYICON = WM_USER + 20
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_HOTKEY = 0x0312
# Ctrl+Shift+M opens the Manager from anywhere. A Tk binding only fired while a
# MesaDock window had focus, so the shortcut seemed dead from the desktop.
HOTKEY_MANAGER_ID = 1
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
# id -> (modifiers, virtual key, MesaDockApp method, label for the log and menus)
HOTKEYS = {
    HOTKEY_MANAGER_ID: (MOD_CONTROL | MOD_SHIFT, ord("M"), "open_manager", "Ctrl+Shift+M"),
    # Not Ctrl+Alt+Space: other launchers (Claude desktop, for one) register it.
    2: (MOD_CONTROL | MOD_ALT, ord("B"), "open_search", "Ctrl+Alt+B"),
    # F and H are free under AltGr on ABNT2 and US-International; D types a
    # character there (Ctrl+Alt is AltGr) and the hotkey would swallow it.
    3: (MOD_CONTROL | MOD_ALT, ord("F"), "toggle_peek", "Ctrl+Alt+F"),
    4: (MOD_CONTROL | MOD_ALT, ord("H"), "toggle_docks_hidden", "Ctrl+Alt+H"),
    5: (MOD_CONTROL | MOD_ALT, ord("K"), "next_profile", "Ctrl+Alt+K"),
}
NIM_ADD = 0
NIM_MODIFY = 1
NIM_DELETE = 2
NIF_MESSAGE = 0x01
NIF_ICON = 0x02
NIF_TIP = 0x04
NIF_INFO = 0x10
NIIF_INFO = 0x01
MF_STRING = 0x0000
MF_SEPARATOR = 0x0800
TPM_LEFTALIGN = 0x0000
TPM_RIGHTBUTTON = 0x0002
TPM_BOTTOMALIGN = 0x0020
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040
IDI_APPLICATION = 32512

TRAY_UID = 1
TRAY_TIP = "MesaDock"


def _declare_signatures() -> None:
    """Give ctypes the real Win64 prototypes for every call used below.

    Without argtypes/restype ctypes assumes a C int everywhere: a 32-bit
    return truncates any pointer or handle, and a 64-bit argument is passed
    as a truncated pointer. That is not a warning, it is an access violation:
    GetModuleHandleW returned a 32-bit hInstance, and CreateWindowExW then
    faulted while reading the WNDCLASSW it could no longer address.
    """
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    shell32 = ctypes.windll.shell32

    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE

    user32.RegisterClassW.argtypes = [ctypes.c_void_p]
    user32.RegisterClassW.restype = wintypes.ATOM

    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND

    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.PostQuitMessage.restype = None
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.UnregisterHotKey.restype = wintypes.BOOL
    user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                   wintypes.UINT, wintypes.UINT, wintypes.UINT]
    user32.PeekMessageW.restype = wintypes.BOOL
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.TranslateMessage.restype = wintypes.BOOL
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = ctypes.c_ssize_t
    user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                                  ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
    user32.LoadIconW.restype = wintypes.HANDLE

    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.c_void_p]
    shell32.Shell_NotifyIconW.restype = wintypes.BOOL


class NOTIFYICONDATAW(ctypes.Structure):
    """The Windows NOTIFYICONDATAW layout used by Shell_NotifyIcon."""

    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", ctypes.c_byte * 16),
        ("hBalloonIcon", wintypes.HICON),
    ]


def _build_notify_icon_data(icon_path: str | None, hwnd: int, uid: int = TRAY_UID,
                            tip: str = TRAY_TIP) -> NOTIFYICONDATAW:
    """Fill a NOTIFYICONDATAW for the given window and icon file."""
    data = NOTIFYICONDATAW()
    data.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
    data.hWnd = hwnd
    data.uID = uid
    data.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
    data.uCallbackMessage = WM_TRAYICON
    data.hIcon = _load_icon(icon_path)
    data.szTip = tip[:127]
    return data


def _def_window_proc(hwnd, msg, wparam, lparam) -> int:
    """DefWindowProcW with explicit signatures (avoids ctypes int overflow)."""
    try:
        user32 = ctypes.windll.user32
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
        user32.DefWindowProcW.restype = ctypes.c_ssize_t
        return int(user32.DefWindowProcW(hwnd, msg, ctypes.c_size_t(wparam), ctypes.c_ssize_t(lparam)))
    except (AttributeError, OSError, ctypes.ArgumentError):
        return 0


def _load_icon(icon_path: str | None) -> int:
    """HICON from a file, falling back to the stock application icon."""
    try:
        user32 = ctypes.windll.user32
        if icon_path:
            handle = user32.LoadImageW(None, str(icon_path), IMAGE_ICON, 0, 0,
                                       LR_LOADFROMFILE | LR_DEFAULTSIZE)
            if handle:
                return int(handle)
        return int(user32.LoadIconW(None, IDI_APPLICATION))
    except (AttributeError, OSError):
        return 0


class TrayIcon:
    """Owns the shell notification icon and its context menu.

    Messages are pumped by the Tk main loop via root.after().
    """

    def __init__(self, app: MesaDockApp, icon_path: str | None = None) -> None:
        self.app = app
        self.icon_path = icon_path
        self._hwnd = 0
        self._running = False
        self._error: str | None = None
        self._pump_job: str | None = None
        self._wndproc_ref: Any = None  # ctypes callback, kept alive
        self._taskbar_created = 0  # broadcast when Explorer (re)starts
        self.hotkey_registered = False
        self.hotkeys: set[int] = set()

    # -- public API --------------------------------------------------------
    def start(self) -> bool:
        """Add the tray icon; returns False when the shell refuses it."""
        if self._running:
            return True
        try:
            self._create_window()
        except Exception as exc:
            self._error = str(exc)
            return False
        self._running = True
        # Start pumping messages via Tk's event loop
        self._pump_messages()
        return self._running

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        if self._pump_job is not None:
            try:
                self.app.root.after_cancel(self._pump_job)
            except tk.TclError:
                pass
            self._pump_job = None
        if self._hwnd:
            for hotkey_id in list(self.hotkeys):
                try:
                    ctypes.windll.user32.UnregisterHotKey(self._hwnd, hotkey_id)
                except (AttributeError, OSError):
                    pass
            self.hotkeys.clear()
            self.hotkey_registered = False
            self._remove_icon()  # else a ghost icon stays until hovered
            try:
                ctypes.windll.user32.DestroyWindow(self._hwnd)
            except (AttributeError, OSError):
                pass
            self._hwnd = 0

    def is_running(self) -> bool:
        return self._running

    def notify(self, message: str, title: str = TRAY_TIP) -> bool:
        """Show a balloon notification; returns False when unsupported."""
        # Disabled: the NIM_MODIFY + NIF_INFO balloon crashed the process with
        # 0xc0000409 (stack overrun) in the packaged build, right after a drop.
        # The caller falls back to the log, so a toast is lost but the app no
        # longer dies when an item is added.
        return False

    @property
    def error(self) -> str | None:
        return self._error

    # -- window creation ----------------------------------------------------
    def _create_window(self) -> None:
        _declare_signatures()
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        hinstance = kernel32.GetModuleHandleW(None)

        # A window procedure returns LRESULT, which is pointer-sized. WINFUNCTYPE
        # with c_long truncates the result on Win64, so returning a value from
        # DefWindowProcW corrupted the stack of the message loop.
        WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
                                     wintypes.WPARAM, wintypes.LPARAM)

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [
                ("style", wintypes.UINT),
                ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
            ]

        self._wndproc_ref = WNDPROC(self._handle_message)  # keep alive
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._wndproc_ref
        wc.hInstance = hinstance
        wc.lpszClassName = TRAY_WINDOW_CLASS
        user32.RegisterClassW(ctypes.byref(wc))

        self._hwnd = int(user32.CreateWindowExW(0, TRAY_WINDOW_CLASS, TRAY_WINDOW_TITLE, 0,
                                                0, 0, 0, 0, None, None, hinstance, None))
        if not self._hwnd:
            raise RuntimeError("CreateWindowExW failed")

        data = _build_notify_icon_data(self.icon_path, self._hwnd)
        if not ctypes.windll.shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(data)):
            raise RuntimeError("Shell_NotifyIcon(NIM_ADD) refused")
        try:
            user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
            user32.RegisterWindowMessageW.restype = wintypes.UINT
            self._taskbar_created = int(user32.RegisterWindowMessageW("TaskbarCreated"))
        except (AttributeError, OSError):
            self._taskbar_created = 0
        self._running = True
        # Registration fails when another program already owns a combination;
        # the tray menu offers the same actions, so that is only logged.
        import logging

        for hotkey_id, (modifiers, key, _method, label) in HOTKEYS.items():
            if user32.RegisterHotKey(self._hwnd, hotkey_id, modifiers | MOD_NOREPEAT, key):
                self.hotkeys.add(hotkey_id)
            else:
                logging.getLogger("mesadock").info("%s is taken by another program", label)
        self.hotkey_registered = HOTKEY_MANAGER_ID in self.hotkeys

    # -- message pumping via Tk's event loop --------------------------------
    def _pump_messages(self) -> None:
        if not self._running:
            return
        _declare_signatures()
        user32 = ctypes.windll.user32
        message = wintypes.MSG()
        # PM_REMOVE = 0x0001
        while user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0x0001):
            user32.TranslateMessage(ctypes.byref(message))
            user32.DispatchMessageW(ctypes.byref(message))
        # Re-arm pump
        self._pump_job = self.app.root.after(50, self._pump_messages)

    def _remove_icon(self) -> None:
        try:
            data = _build_notify_icon_data(self.icon_path, self._hwnd)
            ctypes.windll.shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(data))
        except (AttributeError, OSError):
            pass

    # -- window procedure --------------------------------------------------
    def _handle_message(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_TRAYICON:
                if lparam == WM_LBUTTONDBLCLK or lparam == WM_LBUTTONUP:
                    self._call_in_tk(self.app.open_manager)
                elif lparam == WM_RBUTTONUP:
                    self._show_menu()
                return 0
            if msg == WM_HOTKEY and wparam in HOTKEYS:
                self._call_in_tk(getattr(self.app, HOTKEYS[int(wparam)][2]))
                return 0
            if msg == WM_SHOW_MANAGER:
                self._call_in_tk(self.app.open_manager)
                return 0
            if msg == WM_QUIT_APP:
                # From `mesadock quit`: the app saves and exits on the Tk thread.
                self._call_in_tk(lambda: self.app.quit("CLI quit"))
                return 0
            if msg == WM_RESET_POSITIONS:
                self._call_in_tk(self.app.reset_dock_positions)
                return 0
            if self._taskbar_created and msg == self._taskbar_created:
                self._readd_icon()
                return 0
            if msg == 0x0011:  # WM_QUERYENDSESSION
                # This runs on the Tk thread (the pump is a Tk after() job), so
                # saving here is safe; queueing it lost the last change when
                # Windows ended the process before the queue was drained.
                import logging
                logging.getLogger("mesadock").info("Windows is ending the session (logoff, restart or shutdown)")
                self._save_for_shutdown()
                return 1
            if msg == 0x0016 and wparam:  # WM_ENDSESSION, session really ends
                import logging
                logging.getLogger("mesadock").info("Session ended by Windows; MesaDock closes with it")
                self._save_for_shutdown()
                return 0
            if msg == 0x0010:  # WM_CLOSE
                ctypes.windll.user32.DestroyWindow(hwnd)
                return 0
            if msg == 0x0002:  # WM_DESTROY
                # Don't call PostQuitMessage - we're not running a message loop
                return 0
        except Exception:
            pass
        return _def_window_proc(hwnd, msg, wparam, lparam)

    def _save_for_shutdown(self) -> None:
        import logging

        try:
            self.app.save_now()
        except Exception:
            logging.getLogger("mesadock").exception("save on shutdown failed")
        for handler in logging.getLogger().handlers:
            try:
                handler.flush()
            except Exception:
                pass

    def _readd_icon(self) -> None:
        """Explorer restarted and forgot every tray icon: add ours again."""
        import logging

        try:
            data = _build_notify_icon_data(self.icon_path, self._hwnd)
            ctypes.windll.shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(data))
            logging.getLogger("mesadock").info("Explorer restarted; tray icon added again")
        except (AttributeError, OSError):
            pass

    def _call_in_tk(self, callback) -> None:
        try:
            self.app._enqueue_tk(callback)
        except Exception:
            import logging

            logging.getLogger("mesadock").exception("could not queue a tray action")

    def _show_menu(self) -> None:
        try:
            self.app._enqueue_tk(self._popup_on_tk_thread)
        except Exception:
            pass

    def _popup_on_tk_thread(self) -> None:
        try:
            menu = tk.Menu(self.app.root, tearoff=0, bg=theme.BG_ELEVATED, fg=theme.TEXT,
                           activebackground=theme.ACCENT_SOFT, activeforeground=theme.TEXT,
                           borderwidth=0, font=theme.font(9))
            def key(hotkey_id: int) -> str:
                return HOTKEYS[hotkey_id][3] if hotkey_id in self.hotkeys else ""

            menu.add_command(label=tr("Open Manager"), accelerator=key(HOTKEY_MANAGER_ID),
                             command=self.app.open_manager)
            menu.add_command(label=tr("Search shortcuts..."), accelerator=key(2),
                             command=self.app.open_search)
            menu.add_separator()
            menu.add_command(label=tr("New dock"), command=self.app.prompt_new_dock)
            menu.add_command(label=tr("New folder dock..."), command=self.app.prompt_new_portal)
            menu.add_separator()
            menu.add_command(
                label=tr("Send docks behind windows") if self.app.peek_active else tr("Bring docks to the front"),
                accelerator=key(3), command=self.app.toggle_peek)
            menu.add_command(
                label=tr("Show docks") if self.app.docks_hidden else tr("Hide docks"),
                accelerator=key(4), command=self.app.toggle_docks_hidden)
            menu.add_separator()
            profiles = tk.Menu(menu, tearoff=0, bg=theme.BG_ELEVATED, fg=theme.TEXT,
                               activebackground=theme.ACCENT_SOFT, activeforeground=theme.TEXT,
                               borderwidth=0, font=theme.font(9))
            for index, profile in enumerate(self.app.store.profiles):
                profiles.add_command(label=profile.name,
                                     command=partial(self.app.switch_profile, index))
            if len(self.app.store.profiles) > 1:
                profiles.add_separator()
                profiles.add_command(label=tr("Next profile"), accelerator=key(5),
                                     command=self.app.next_profile)
            menu.add_cascade(label=tr("Profile"), menu=profiles)
            menu.add_separator()
            menu.add_command(label=tr("Quit MesaDock"), command=lambda: self.app.quit("tray menu > Quit"))
            x, y = self.app.root.winfo_pointerxy()
            menu.tk_popup(x, y)
        except tk.TclError:
            pass


def tray_available() -> bool:
    """True when the shell notification area can accept an icon."""
    try:
        return bool(ctypes.windll.shell32.Shell_NotifyIconW)
    except (AttributeError, OSError):
        return False
