"""Names and window messages shared by the running app and the command line.

The GUI and the CLI are different processes. Boot, tray and CLI must agree on
the mutex, the tray window class and the WM_USER values, or the handshake fails
silently; before this module each side carried its own copy of the numbers.
"""
from __future__ import annotations

MUTEX_NAME = "Local\\MesaDock.SingleInstance"
TRAY_WINDOW_CLASS = "MesaDockTrayWindow"
TRAY_WINDOW_TITLE = "MesaDock tray"
MANAGER_TITLE = "MesaDock Manager"
# Every dock window carries this title so another process (doctor --windows)
# can tell them apart from the other Tk toplevels of the app.
DOCK_TITLE_PREFIX = "MesaDock dock "

WM_USER = 0x0400
WM_SHOW_MANAGER = WM_USER + 21     # a second launch asks for the Manager window
WM_QUIT_APP = WM_USER + 22         # CLI quit
WM_RESET_POSITIONS = WM_USER + 23  # CLI reset-positions

# Seconds a handshake file written by the CLI stays valid. A leftover from a
# previous session must never close or move an app the user just opened.
REQUEST_MAX_AGE = 60.0
