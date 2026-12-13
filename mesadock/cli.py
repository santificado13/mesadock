"""Command line tools: doctor, list, add, restore, autostart, export and import.

These commands never start the GUI, which makes them safe in scripts, in the
installer's post-install step, and in tests.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import zipfile
from pathlib import Path

from . import app_boot
from .core import archive as archive_mod
from .core import i18n
from .core import ipc
from .core import layout as layout_mod
from .core import paths
from .core.models import DockFolder
from .core.store import Store
from .win32 import desktop, dpi, monitors, probe, shell


def _load() -> Store:
    paths.ensure_dirs()
    return Store(paths.store_file()).load()


def _instance_window() -> int:
    """HWND of the running app (tray window, else the Manager), or 0."""
    hwnd = probe.find_window(ipc.TRAY_WINDOW_CLASS, ipc.TRAY_WINDOW_TITLE)
    if hwnd:
        return hwnd
    for title in (ipc.MANAGER_TITLE, i18n._PT.get(ipc.MANAGER_TITLE, "")):
        hwnd = probe.find_window(None, title)
        if hwnd:
            return hwnd
    return 0


def _running_pid() -> int:
    """PID of a live instance: its tray/Manager window, or the exe by name.

    A cold start takes a second or two before the tray window exists; checking
    only the window made `quit` say "not running" while the app was opening.
    """
    hwnd = _instance_window()
    pid = probe.window_pid(hwnd) if hwnd else 0
    if pid:
        return pid
    return probe.find_process("MesaDock.exe")


def _image_name(pid: int) -> str:
    """Basename of the executable behind a PID ('' when it cannot be read)."""
    return Path(probe.process_image_name(pid)).name.lower()


def _looks_like_mesadock(pid: int) -> bool:
    """Refuse to control a window that merely borrowed the MesaDock names."""
    return _image_name(pid) in {"mesadock.exe", "python.exe", "pythonw.exe", "py.exe"}


def _forget(path: Path) -> None:
    """Remove a handshake file, ignoring the case where it is already gone."""
    try:
        path.unlink()
    except OSError:
        pass


def _on_a_monitor(x: int, y: int) -> bool:
    return any(layout_mod.contains(monitor.rect, x, y) for monitor in monitors.list_monitors())


def _monitor_label(x: int, y: int) -> str:
    for index, monitor in enumerate(monitors.list_monitors(), start=1):
        if layout_mod.contains(monitor.rect, x, y):
            return ("primary " if monitor.primary else "") + "monitor %d" % index
    return ""


def _resolved_folder_position(folder, default_icon: int) -> tuple[int, int] | None:
    """Where an offline dock would appear, honouring its per-monitor memory."""
    if folder.monitor and folder.offset is not None:
        for monitor in monitors.list_monitors():
            if monitor.name == folder.monitor:
                x = int(monitor.rect[0] + int(folder.offset[0]))
                y = int(monitor.rect[1] + int(folder.offset[1]))
                # The app clamps the whole window (label included) to the screen
                # before showing it; report the same spot here, or doctor says
                # OFF SCREEN where the app shows the dock.
                from .ui.measure import ICON_PAD, folder_span

                scale = getattr(monitor, "scale", 1.0) or 1.0
                icon = folder.icon_size or default_icon
                height = layout_mod.tile_size(icon, scale, ICON_PAD * 2)
                if (folder.name or "").strip():
                    height += int(22 * scale)
                span = folder_span(folder, default_icon, monitor)
                return layout_mod.clamp_to_monitor((x, y, span, height), monitor.rect)
    if folder.position:
        return int(folder.position[0]), int(folder.position[1])
    return None


def _dock_window_report(store: Store) -> tuple[list[dict], bool]:
    """Where each dock is, from the live windows when the app is running."""
    pid = probe.window_pid(_instance_window())
    report: list[dict] = []
    if pid:
        for info in probe.list_windows(pid, ipc.DOCK_TITLE_PREFIX):
            left, top, width, height = info["rect"]
            centre = (left + width // 2, top + height // 2)
            report.append({
                "name": info["title"][len(ipc.DOCK_TITLE_PREFIX):],
                "hwnd": info["hwnd"],
                "position": [left, top],
                "size": [width, height],
                "visible": info["visible"],
                "monitor": _monitor_label(*centre),
                "on_screen": _on_a_monitor(*centre),
            })
        return report, True
    for folder in store.folders:
        resolved = _resolved_folder_position(folder, store.settings.icon_size)
        connected = {monitor.name for monitor in monitors.list_monitors()}
        preferred_missing = bool(folder.monitor) and folder.monitor not in connected
        if preferred_missing:
            where = _monitor_label(*resolved) if resolved else ""
            monitor_label = (where + " + " if where else "") + folder.monitor + " (absent)"
        else:
            monitor_label = _monitor_label(*resolved) if resolved else ""
        report.append({
            "name": folder.name,
            "hwnd": None,
            "position": list(resolved) if resolved else None,
            "size": None,
            "visible": None,
            "monitor": monitor_label,
            "on_screen": _on_a_monitor(*resolved) if resolved else False,
            "preferred": folder.monitor,
            "offset": list(folder.offset) if folder.offset else None,
        })
    return report, False


def _print_dock_windows(report: list[dict], live: bool) -> None:
    print("")
    print("docks on screen" if live else "docks (MesaDock is not running; positions from the store)")
    if not report:
        print("  (none)")
        return
    for row in report:
        where = "(%d, %d)" % tuple(row["position"]) if row["position"] else "(no saved position)"
        if live:
            state = "visible" if row["visible"] else "hidden window"
        else:
            state = "" if row["on_screen"] else "OFF SCREEN"
        if live and not row["on_screen"]:
            state += " OFF SCREEN"
        print("  " + str(row["name"]).ljust(20) + where.ljust(18) + " " +
              (row["monitor"] or "-").ljust(16) + " " + state)



def _version() -> str:
    from . import __version__

    return __version__


def cmd_doctor(args: argparse.Namespace) -> int:
    """Report everything MesaDock depends on, without changing anything."""
    store = _load()
    info: dict[str, object] = {}
    info["version"] = _version()
    info["python"] = sys.version.split()[0]
    info["windows"] = shell.is_windows()
    info["platform"] = sys.platform
    info["tk"] = _tk_version()
    info["dpi_mode"] = dpi.enable_per_monitor_v2()
    try:
        info["monitors"] = [
            {"rect": list(m.rect), "work": list(m.work), "scale": round(m.scale, 2), "primary": m.primary}
            for m in monitors.list_monitors()
        ]
    except Exception as exc:  # pragma: no cover - hardware specific
        info["monitors"] = "error: " + str(exc)
    info["desktop_window"] = desktop.desktop_window()
    info["icon_count"] = desktop.icon_count()
    info["icon_spacing"] = list(desktop.icon_spacing())
    info["home"] = str(paths.home_dir())
    info["store"] = str(paths.store_file())
    info["store_exists"] = paths.store_file().exists()
    info["store_error"] = store.last_error
    info["profiles"] = [p.name for p in store.profiles]
    info["active_profile"] = store.active_profile.name
    info["docks"] = len(store.folders)
    info["items"] = sum(len(f.items) for f in store.folders)
    info["archived"] = _count_archived()
    info["autostart"] = shell.autostart_enabled()
    dock_windows: list[dict] | None = None
    dock_windows_live = False
    if args.windows:
        dock_windows, dock_windows_live = _dock_window_report(store)
        info["dock_windows"] = dock_windows
    if args.json:
        print(json.dumps(info, indent=2, ensure_ascii=False))
        return 0
    print("MesaDock " + str(info["version"]) + " - environment check\n")
    labels = {
        "version": "version",
        "python": "python",
        "windows": "windows",
        "platform": "platform",
        "tk": "tk",
        "dpi_mode": "DPI mode",
        "monitors": "monitors",
        "desktop_window": "desktop window",
        "icon_count": "desktop icons",
        "icon_spacing": "icon spacing",
        "home": "data folder",
        "store": "store file",
        "store_exists": "store exists",
        "store_error": "store error",
        "profiles": "profiles",
        "active_profile": "active profile",
        "docks": "docks",
        "items": "items",
        "archived": "archived files",
        "autostart": "start with Windows",
    }
    # The windows list is printed as a table below, not as a raw value.
    info.pop("dock_windows", None)
    for key, value in info.items():
        print(str(labels.get(key, key)).ljust(18) + str(value))
    if dock_windows is not None:
        _print_dock_windows(dock_windows, dock_windows_live)
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    store = _load()
    print("profile: " + store.active_profile.name + "  (" + str(len(store.profiles)) + " total)")
    if not store.folders:
        print("no docks yet - run: mesadock add <dock> <path>")
        return 0
    for folder in store.folders:
        print(folder.name + "  [" + folder.style + "]  " + str(len(folder.items)) + " item(s)  id=" + folder.id)
        for item in folder.items:
            print("    - " + item.name + "  (" + item.kind + ")  " + (item.target or item.path))
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    store = _load()
    folder = store.folder_by_id(args.dock) if args.dock else None
    if folder is None and args.dock:
        folder = next((f for f in store.folders if f.name.lower() == args.dock.lower()), None)
    if folder is None:
        folder = DockFolder(name=args.dock or "New dock", style=args.style)
        store.add_folder(folder)
        print("created dock " + folder.name)

    archiver = archive_mod.Archiver(store.active_profile.name, store.settings.archive_mode)
    added = 0
    for source in args.paths:
        if shell.is_url(source):
            result = archiver.add_url(source, folder.id)
        else:
            result = archiver.add_from_path(source, folder.id)
        if result.ok and result.item is not None:
            folder.add_item(result.item)
            added += 1
            print("added " + result.item.name)
        else:
            print("skipped " + source + ": " + result.message, file=sys.stderr)
    store.save()
    return 0 if added else 1


def cmd_restore(args: argparse.Namespace) -> int:
    store = _load()
    # Every profile, exactly like Manager > About > Restore all archived shortcuts:
    # this is what people run before deleting the data folder.
    restored = archive_mod.restore_everything(store.profiles, store.settings.archive_mode)
    store.save()
    if restored == 0:
        print("nothing to restore - no archived shortcuts found")
    else:
        print("restored " + str(restored) + " item(s)")
    return 0


def cmd_autostart(args: argparse.Namespace) -> int:
    state = shell.set_autostart(not args.off)
    print("autostart " + ("on" if state else "off"))
    return 0 if state != args.off else 1


def cmd_quit(args: argparse.Namespace) -> int:
    """Close the running app through its own quit path (saves, then exits)."""
    pid = _running_pid()
    if not pid:
        if probe.mutex_exists(ipc.MUTEX_NAME):
            # The app is between process start and its first window: the file
            # handshake is the only way in, and its watcher picks it up.
            app_boot.request_quit()
            print("MesaDock is starting; quit requested")
            return 0
        print("MesaDock is not running")
        _forget(paths.quit_request_file())
        return 0
    if not _image_name(pid):
        print("could not inspect the MesaDock process (permission denied); nothing was done",
              file=sys.stderr)
        return 1
    if not _looks_like_mesadock(pid):
        print("the MesaDock window belongs to another program; not touching it", file=sys.stderr)
        return 1
    # Open the handle before posting the message: it keeps the process object
    # alive, so the wait is valid even after the window disappears (no PID reuse).
    waiter = probe.open_process(pid)
    app_boot.request_quit()
    closed = probe.wait_process(waiter, args.timeout) if waiter else probe.wait_for_exit(pid, args.timeout)
    probe.close_handle(waiter)
    _forget(paths.quit_request_file())
    if closed:
        print("MesaDock closed")
        return 0
    print("MesaDock (pid %s) did not close within %ss" % (pid, args.timeout), file=sys.stderr)
    return 1


def _launch_command() -> list[str]:
    """Command that starts the GUI again from this installation."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    launcher = Path(__file__).resolve().parent.parent / "launcher.py"
    if launcher.exists():
        return [sys.executable, str(launcher)]
    return [sys.executable, "-m", "mesadock"]


def _launch_gui() -> None:
    import subprocess

    flags = 0
    if sys.platform == "win32":
        flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        _launch_command(), close_fds=True, creationflags=flags,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def cmd_restart(args: argparse.Namespace) -> int:
    code = cmd_quit(args)
    if code != 0:
        return code
    _launch_gui()
    print("MesaDock started again")
    return 0


def cmd_reset_positions(_args: argparse.Namespace) -> int:
    """Put every dock back on the primary screen, through the app when it runs."""
    pid = _running_pid()
    if pid:
        if not _image_name(pid):
            print("could not inspect the MesaDock process (permission denied); nothing was done",
                  file=sys.stderr)
            return 1
        if not _looks_like_mesadock(pid):
            print("the MesaDock window belongs to another program; not touching it", file=sys.stderr)
            return 1
        app_boot.request_reset_positions()
        print("MesaDock is running; asked it to put the docks back on the primary screen")
        return 0
    store = _load()
    if not store.folders:
        print("no docks yet")
        return 0
    from .ui.measure import folder_span

    monitor = monitors.primary_monitor()
    span = max(folder_span(folder, store.settings.icon_size, monitor) for folder in store.folders)
    spots = layout_mod.grid_positions(monitor.work, len(store.folders), span)
    for folder, (x, y) in zip(store.folders, spots):
        folder.position = (int(x), int(y))
        folder.monitor = monitor.name
        folder.offset = (int(x) - monitor.rect[0], int(y) - monitor.rect[1])
    store.save()
    print("moved %s dock(s) to the primary screen" % len(store.folders))
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    """Write a portable bundle: the store plus every archived/docked file."""
    store = _load()
    target = Path(args.path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.suffix.lower() == ".zip":
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr("store.json", json.dumps(store.to_dict(), indent=2, ensure_ascii=False))
            for folder_name in ("archived", "items", "icons"):
                folder = paths.home_dir() / folder_name
                if not folder.exists():
                    continue
                for path in folder.rglob("*"):
                    if path.is_file():
                        bundle.write(path, str(Path(folder_name) / path.relative_to(folder)))
        print("wrote " + str(target))
        return 0
    target.write_text(json.dumps(store.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    print("wrote " + str(target))
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    store = _load()
    source = Path(args.path)
    if not source.exists():
        print("no such file: " + str(source), file=sys.stderr)
        return 1
    if source.suffix.lower() == ".zip":
        with zipfile.ZipFile(source) as bundle:
            raw = json.loads(bundle.read("store.json").decode("utf-8"))
            home = paths.home_dir().resolve()
            for member in bundle.namelist():
                if member == "store.json" or member.endswith("/"):
                    continue
                destination = (home / member).resolve()
                # Only into the folders an export writes, never elsewhere ("zip slip").
                top = member.replace("\\", "/").split("/", 1)[0]
                if top not in ("archived", "items", "icons") or home not in destination.parents:
                    print("skipped unsafe entry: " + member, file=sys.stderr)
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True)
                with bundle.open(member) as reader, open(destination, "wb") as writer:
                    shutil.copyfileobj(reader, writer)
    else:
        raw = json.loads(source.read_text(encoding="utf-8"))
    merged = Store.from_dict(raw, path=store.path)
    # Restore into the active profile: an export is a snapshot of the docks, so
    # importing it should bring those docks back instead of adding a duplicate
    # profile of the same name.
    restored = 0
    active = store.active_profile
    for folder in merged.active_profile.folders:
        active.folders.append(folder)
        restored += 1
    if not restored:
        existing = {p.name for p in store.profiles}
        for profile in merged.profiles:
            if profile.name in existing:
                profile.name = profile.name + " (imported)"
            store.profiles.append(profile)
    store.save()
    print("imported " + str(restored) + " dock(s) into " + active.name)
    return 0


def _count_archived() -> int:
    total = 0
    root = paths.archive_dir()
    if root.exists():
        for path in root.rglob("*"):
            if path.is_file():
                total += 1
    return total


def _tk_version() -> str:
    try:
        import tkinter

        root = tkinter.Tk()
        root.withdraw()
        version = str(tkinter.TkVersion)
        root.destroy()
        return version
    except Exception as exc:  # pragma: no cover - depends on the display
        return "unavailable: " + str(exc)


class _Parser(argparse.ArgumentParser):
    """An ArgumentParser that returns an exit code instead of raising."""

    def exit(self, status: int = 0, message: str | None = None) -> None:  # type: ignore[override]
        if message:
            self._print_message(message, sys.stderr)
        raise _ParserExit(status)


class _ParserExit(Exception):
    def __init__(self, status: int) -> None:
        super().__init__(status)
        self.status = status


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="mesadock", description="MesaDock - docks for your desktop shortcuts")
    parser.add_argument("--version", action="version", version="MesaDock " + _version())
    sub = parser.add_subparsers(dest="command")

    doctor = sub.add_parser("doctor", help="print environment diagnostics")
    doctor.add_argument("--json", action="store_true")
    doctor.add_argument("--windows", action="store_true",
                        help="list the dock windows and where they are on screen")
    doctor.set_defaults(func=cmd_doctor)

    listing = sub.add_parser("list", help="list docks and items")
    listing.set_defaults(func=cmd_list)

    quit_parser = sub.add_parser("quit", help="close the running MesaDock")
    quit_parser.add_argument("--timeout", type=float, default=10.0,
                             help="seconds to wait for it to close (default 10)")
    quit_parser.set_defaults(func=cmd_quit)

    restart = sub.add_parser("restart", help="close MesaDock and start it again")
    restart.add_argument("--timeout", type=float, default=10.0)
    restart.set_defaults(func=cmd_restart)

    reset = sub.add_parser("reset-positions", help="put the docks back on the primary screen")
    reset.set_defaults(func=cmd_reset_positions)

    add = sub.add_parser("add", help="add files, folders or URLs to a dock")
    add.add_argument("paths", nargs="+", help="files, folders or URLs")
    add.add_argument("--dock", default="New dock", help="target dock name (created when missing)")
    add.add_argument("--style", default="grid", choices=["grid", "column", "row", "fan", "ring"])
    add.set_defaults(func=cmd_add)

    restore = sub.add_parser("restore", help="put archived desktop items back")
    restore.set_defaults(func=cmd_restore)

    autostart = sub.add_parser("autostart", help="enable or disable start at logon")
    autostart.add_argument("--off", action="store_true")
    autostart.set_defaults(func=cmd_autostart)

    export = sub.add_parser("export", help="write a portable .zip bundle of everything")
    export.add_argument("path")
    export.set_defaults(func=cmd_export)

    importer = sub.add_parser("import", help="merge a bundle written by export")
    importer.add_argument("path")
    importer.set_defaults(func=cmd_import)

    return parser


def main(argv: list[str] | None = None) -> int:
    # A --windowed PyInstaller build starts with sys.stdout/stderr set to None;
    # print() would then crash the CLI. The installed exe is windowed, so
    # `MesaDock.exe quit` must keep working: its output goes to the log file.
    app_boot.ensure_streams()
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except _ParserExit as exc:
        return exc.status
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
