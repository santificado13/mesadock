"""The command line surface: doctor, list, add, restore, autostart, export/import."""
from __future__ import annotations

import json
import zipfile

from mesadock import __version__, cli


def run(capsys, *argv):
    code = cli.main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_doctor_reports_the_environment(capsys, home):
    code, out, _ = run(capsys, "doctor")
    assert code == 0
    assert "MesaDock" in out
    assert __version__ in out
    assert "data folder" in out.lower()


def test_doctor_json_is_machine_readable(capsys, home):
    code, out, _ = run(capsys, "doctor", "--json")
    payload = json.loads(out)
    assert code == 0
    assert payload["version"] == __version__
    assert payload["windows"] is True
    assert str(home) in payload["home"]


def test_list_shows_profiles_docks_and_items(capsys, home, store):
    from mesadock.core.models import DockFolder, DockItem
    from mesadock.core.store import Store

    loaded = Store().load()
    folder = DockFolder(name="Work", style="fan")
    folder.add_item(DockItem(name="Notepad", kind="shortcut", target="C:/Windows/notepad.exe"))
    loaded.profiles[0].folders = [folder]
    loaded.save()

    code, out, _ = run(capsys, "list")
    assert code == 0
    assert "Default" in out
    assert "Work" in out
    assert "Notepad" in out


def test_add_creates_a_dock_and_an_item(capsys, home, tmp_path):
    source = tmp_path / "doc.txt"
    source.write_text("hello", encoding="utf-8")

    code, out, _ = run(capsys, "add", str(source), "--dock", "Docs")
    assert code == 0
    assert "Docs" in out

    from mesadock.core.store import Store

    loaded = Store().load()
    names = [f.name for f in loaded.folders]
    assert "Docs" in names


def test_add_a_url(capsys, home):
    code, out, _ = run(capsys, "add", "https://example.com", "--dock", "Links")
    assert code == 0
    from mesadock.core.store import Store

    loaded = Store().load()
    items = [i for f in loaded.folders for i in f.items]
    assert any(i.kind == "url" for i in items)


def test_restore_with_nothing_archived_is_a_no_op(capsys, home):
    code, out, _ = run(capsys, "restore")
    assert code == 0
    assert "nothing" in out.lower() or "0" in out


def test_autostart_toggle_is_reversible(capsys, home, monkeypatch):
    state = {"enabled": False}
    monkeypatch.setattr(cli.shell, "autostart_enabled", lambda: state["enabled"])

    def fake_set(enabled):
        state["enabled"] = enabled

    monkeypatch.setattr(cli.shell, "set_autostart", fake_set)
    code, out, _ = run(capsys, "autostart")
    assert code == 0 and state["enabled"] is True
    code, out, _ = run(capsys, "autostart", "--off")
    assert code == 0 and state["enabled"] is False


def test_export_and_import_round_trip(capsys, home, tmp_path):
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store

    loaded = Store().load()
    loaded.add_folder(DockFolder(name="Exported"))
    loaded.save()

    archive = tmp_path / "backup.zip"
    code, _, _ = run(capsys, "export", str(archive))
    assert code == 0 and archive.exists()
    with zipfile.ZipFile(archive) as bundle:
        names = bundle.namelist()
    assert any(name.endswith("store.json") for name in names)

    loaded.profiles[0].folders = []
    loaded.save()
    code, _, _ = run(capsys, "import", str(archive))
    assert code == 0
    assert [f.name for f in Store().load().folders] == ["Exported"]


def test_unknown_command_reports_an_error(capsys, home):
    code = cli.main(["nonsense"])
    assert code != 0


def test_version_flag(capsys, home):
    code = cli.main(["--version"])
    assert code == 0


def test_restore_puts_back_the_originals_of_every_profile(capsys, home, desktop_dir):
    """`mesadock restore` is what people run before deleting the data folder, so
    it must cover every profile, like the Manager button, not only the active one."""
    from mesadock.core import archive
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store

    store = Store()
    work = store.active_profile
    home_profile = store.add_profile("Casa")
    for profile, name in ((work, "trabalho.lnk"), (home_profile, "casa.lnk")):
        original = desktop_dir / name
        original.write_bytes(b"lnk")
        dock = DockFolder(name="Dock " + profile.name)
        result = archive.Archiver(profile.name, "move").add_from_path(original, dock.id)
        assert result.ok and not original.exists(), "moved off the desktop"
        dock.add_item(result.item)
        profile.folders.append(dock)
    # an archived file that no dock points to any more is put back too
    orphan_dir = archive.paths.archive_dir("Default")
    orphan_dir.mkdir(parents=True, exist_ok=True)
    (orphan_dir / "20260101-000000_orfao.lnk").write_bytes(b"lnk")
    store.select_profile(0)
    store.save()

    code, out, _ = run(capsys, "restore")
    assert code == 0 and "restored 3" in out
    assert {p.name for p in desktop_dir.iterdir()} == {"trabalho.lnk", "casa.lnk", "orfao.lnk"}


def test_import_refuses_entries_that_would_land_outside_the_data_folder(capsys, home, tmp_path):
    from mesadock.core.store import Store

    bundle = tmp_path / "bundle.zip"
    with zipfile.ZipFile(bundle, "w") as packed:
        packed.writestr("store.json", json.dumps(Store().to_dict()))
        packed.writestr("../escaped.txt", "x")
        packed.writestr("items/../../escaped2.txt", "x")
        packed.writestr("elsewhere/file.txt", "x")
        packed.writestr("items/f_1/ok.lnk", "lnk")
    code, _out, err = run(capsys, "import", str(bundle))
    assert code == 0
    assert not (home.parent / "escaped.txt").exists() and not (home.parent / "escaped2.txt").exists()
    assert not (home / "elsewhere").exists()
    assert (home / "items" / "f_1" / "ok.lnk").exists()
    assert "skipped unsafe entry" in err


def test_quit_without_a_running_app_is_a_no_op(capsys, home, monkeypatch):
    from mesadock.core import paths

    monkeypatch.setattr(cli, "_instance_window", lambda: 0)
    monkeypatch.setattr(cli.probe, "find_process", lambda _name: 0)
    monkeypatch.setattr(cli.probe, "mutex_exists", lambda _name: False)
    code, out, _ = run(capsys, "quit")
    assert code == 0
    assert "not running" in out
    assert not paths.quit_request_file().exists()


def test_quit_asks_the_running_instance_and_waits(capsys, home, monkeypatch):
    from mesadock.core import paths

    monkeypatch.setattr(cli, "_instance_window", lambda: 42)
    monkeypatch.setattr(cli.probe, "window_pid", lambda _hwnd: 100)
    monkeypatch.setattr(cli, "_image_name", lambda _pid: "mesadock.exe")
    monkeypatch.setattr(cli, "_looks_like_mesadock", lambda _pid: True)
    monkeypatch.setattr(cli.probe, "open_process", lambda _pid: 7)
    monkeypatch.setattr(cli.probe, "wait_process", lambda _handle, _timeout: True)
    monkeypatch.setattr(cli.probe, "close_handle", lambda _handle: None)
    asked = {}
    monkeypatch.setattr(cli.app_boot, "request_quit", lambda: asked.setdefault("quit", True))
    code, out, _ = run(capsys, "quit", "--timeout", "1")
    assert code == 0 and "closed" in out and asked.get("quit")
    # The CLI removes its own handshake file once the app is gone.
    assert not paths.quit_request_file().exists()


def test_quit_refuses_a_window_that_only_borrowed_the_name(capsys, home, monkeypatch):
    monkeypatch.setattr(cli, "_instance_window", lambda: 42)
    monkeypatch.setattr(cli.probe, "window_pid", lambda _hwnd: 100)
    monkeypatch.setattr(cli, "_image_name", lambda _pid: "notepad.exe")
    monkeypatch.setattr(cli, "_looks_like_mesadock", lambda _pid: False)
    code, _out, err = run(capsys, "quit")
    assert code == 1
    assert "another program" in err


def test_restart_launches_again_after_a_clean_quit(capsys, home, monkeypatch):
    monkeypatch.setattr(cli, "cmd_quit", lambda _args: 0)
    launched = {}
    monkeypatch.setattr(cli, "_launch_gui", lambda: launched.setdefault("yes", True))
    code, out, _ = run(capsys, "restart")
    assert code == 0 and launched.get("yes")
    assert "started again" in out


def test_reset_positions_asks_the_running_instance(capsys, home, monkeypatch):
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store

    store = Store()
    store.profiles[0].folders = [DockFolder(name="X", position=(-9000, -9000))]
    store.save()
    monkeypatch.setattr(cli, "_instance_window", lambda: 42)
    monkeypatch.setattr(cli.probe, "window_pid", lambda _hwnd: 100)
    monkeypatch.setattr(cli, "_image_name", lambda _pid: "mesadock.exe")
    monkeypatch.setattr(cli, "_looks_like_mesadock", lambda _pid: True)
    asked = {}
    monkeypatch.setattr(cli.app_boot, "request_reset_positions", lambda: asked.setdefault("reset", True))
    code, _out, _ = run(capsys, "reset-positions")
    assert code == 0 and asked.get("reset")
    # The running app owns the store and saves it on quit: the CLI must not edit it.
    assert Store().load().folders[0].position == (-9000, -9000)


def test_reset_positions_offline_moves_the_saved_docks_on_screen(capsys, home, monkeypatch):
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store

    store = Store()
    store.profiles[0].folders = [
        DockFolder(name="A", position=(-9000, -9000)),
        DockFolder(name="B", position=(-9100, -9200)),
        DockFolder(name="C", position=(-9300, -9400)),
    ]
    store.save()
    monkeypatch.setattr(cli, "_instance_window", lambda: 0)
    monkeypatch.setattr(cli.probe, "find_process", lambda _name: 0)
    code, out, _ = run(capsys, "reset-positions")
    assert code == 0
    assert "moved 3" in out
    from mesadock.win32 import monitors

    primary = monitors.primary_monitor()
    for folder in Store().load().folders:
        assert cli._on_a_monitor(*folder.position)
        assert folder.monitor == primary.name
        assert folder.offset == (folder.position[0] - primary.rect[0],
                                 folder.position[1] - primary.rect[1])


def test_doctor_windows_lists_saved_positions_when_the_app_is_off(capsys, home, monkeypatch):
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store

    store = Store()
    store.profiles[0].folders = [DockFolder(name="Work", position=(-5000, -5000))]
    store.save()
    monkeypatch.setattr(cli, "_instance_window", lambda: 0)
    code, out, _ = run(capsys, "doctor", "--windows")
    assert code == 0
    assert "Work" in out
    assert "OFF SCREEN" in out


def test_doctor_windows_uses_the_live_windows_when_the_app_runs(capsys, home, monkeypatch):
    monkeypatch.setattr(cli, "_instance_window", lambda: 42)
    monkeypatch.setattr(cli.probe, "window_pid", lambda _hwnd: 100)
    monkeypatch.setattr(cli.probe, "list_windows", lambda _pid, _prefix: [{
        "hwnd": 7,
        "class_name": "TkTopLevel",
        "title": "MesaDock dock IA",
        "visible": True,
        "rect": (100, 100, 150, 150),
    }])
    code, out, _ = run(capsys, "doctor", "--windows")
    assert code == 0
    assert "IA" in out
    assert "visible" in out


def test_quit_finds_a_starting_instance_without_a_window(capsys, home, monkeypatch):
    """Cold start: the process exists before the tray window. It must not be
    mistaken for "not running"."""
    monkeypatch.setattr(cli, "_instance_window", lambda: 0)
    monkeypatch.setattr(cli.probe, "find_process", lambda _name: 555)
    monkeypatch.setattr(cli, "_image_name", lambda _pid: "mesadock.exe")
    monkeypatch.setattr(cli.probe, "open_process", lambda _pid: 7)
    monkeypatch.setattr(cli.probe, "wait_process", lambda _handle, _timeout: True)
    monkeypatch.setattr(cli.probe, "close_handle", lambda _handle: None)
    asked = {}
    monkeypatch.setattr(cli.app_boot, "request_quit", lambda: asked.setdefault("quit", True))
    code, out, _ = run(capsys, "quit", "--timeout", "1")
    assert code == 0 and asked.get("quit") and "closed" in out


def test_reset_positions_never_edits_the_store_while_the_app_runs_without_a_window(
        capsys, home, monkeypatch):
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store

    store = Store()
    store.profiles[0].folders = [DockFolder(name="X", position=(-9000, -9000))]
    store.save()
    monkeypatch.setattr(cli, "_instance_window", lambda: 0)
    monkeypatch.setattr(cli.probe, "find_process", lambda _name: 555)
    monkeypatch.setattr(cli, "_image_name", lambda _pid: "mesadock.exe")
    asked = {}
    monkeypatch.setattr(cli.app_boot, "request_reset_positions", lambda: asked.setdefault("reset", True))
    code, _out, _ = run(capsys, "reset-positions")
    assert code == 0 and asked.get("reset")
    assert Store().load().folders[0].position == (-9000, -9000)


def test_quit_reports_a_permission_problem_instead_of_an_impersonator(capsys, home, monkeypatch):
    monkeypatch.setattr(cli, "_instance_window", lambda: 42)
    monkeypatch.setattr(cli.probe, "window_pid", lambda _hwnd: 100)
    monkeypatch.setattr(cli, "_image_name", lambda _pid: "")
    code, _out, err = run(capsys, "quit")
    assert code == 1
    assert "permission" in err


def test_doctor_windows_clamps_a_remembered_offset_to_the_screen(capsys, home, monkeypatch):
    """The app pulls the whole window inside the screen before showing it; doctor
    must report that spot, not the raw offset as OFF SCREEN."""
    from mesadock.win32 import monitors
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.win32.monitors import Monitor

    primary = Monitor(1, (0, 0, 1600, 900), (0, 0, 1600, 860), 1.0, True, r"\\.\DISPLAY1")
    store = Store()
    store.profiles[0].folders = [DockFolder(name="Long dock name", position=(0, 0),
                                            monitor=primary.name, offset=(1590, 890))]
    store.save()
    monkeypatch.setattr(cli, "_instance_window", lambda: 0)
    monkeypatch.setattr(monitors, "list_monitors", lambda: [primary])
    code, out, _ = run(capsys, "doctor", "--windows")
    assert code == 0
    assert "OFF SCREEN" not in out
    assert "(1590, 890)" not in out


def test_doctor_windows_shows_the_memory_of_an_absent_screen(capsys, home, monkeypatch):
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store

    store = Store()
    store.profiles[0].folders = [DockFolder(name="TV", position=(-5000, -5000),
                                            monitor=r"\\.\DISPLAY9", offset=(100, 100))]
    store.save()
    monkeypatch.setattr(cli, "_instance_window", lambda: 0)
    code, out, _ = run(capsys, "doctor", "--windows")
    assert code == 0
    assert "(absent)" in out
    assert "OFF SCREEN" in out


def test_doctor_windows_resolves_a_connected_dock_from_its_offset(capsys, home, monkeypatch):
    from mesadock.win32 import monitors
    from mesadock.core.models import DockFolder
    from mesadock.core.store import Store
    from mesadock.win32.monitors import Monitor

    primary = Monitor(1, (0, 0, 1600, 900), (0, 0, 1600, 860), 1.0, True, r"\\.\DISPLAY1")
    store = Store()
    store.profiles[0].folders = [DockFolder(name="TV", position=(-5000, -5000),
                                            monitor=primary.name, offset=(120, 90))]
    store.save()
    monkeypatch.setattr(cli, "_instance_window", lambda: 0)
    monkeypatch.setattr(monitors, "list_monitors", lambda: [primary])
    code, out, _ = run(capsys, "doctor", "--windows")
    assert code == 0
    assert "(120, 90)" in out
    assert "OFF SCREEN" not in out
