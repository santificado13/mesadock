"""Smoke test for the packaged MesaDock.exe.

Runs the frozen app exactly as a user does: ``doctor`` (imports, assets and
store inside the package), ``doctor --windows`` and a real GUI start/quit
through the CLI handshake. CI runs this right after the PyInstaller build; a
missing module or asset in the package fails here instead of in the release.

Every run uses a throwaway data folder, so the developer's real docks are never
touched. MesaDock is single-instance per Windows session, so the script refuses
to run while another MesaDock is open: its ``quit`` would close that window.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EXE = ROOT / "dist" / "MesaDock" / "MesaDock.exe"
LOG_TAIL = 40
START_TIMEOUT = 40.0
QUIT_TIMEOUT = 30.0


def _fail(message: str, log: Path | None = None) -> int:
    print("smoke: " + message, file=sys.stderr)
    if log is not None and log.is_file():
        lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
        print(f"smoke: last lines of {log}", file=sys.stderr)
        for line in lines[-LOG_TAIL:]:
            print("  " + line, file=sys.stderr)
    return 1


def _running_instances() -> bool:
    """True when a MesaDock.exe is already running in this Windows session."""
    if os.name != "nt":
        return False
    try:
        result = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq MesaDock.exe", "/FO", "CSV", "/NH"],
            capture_output=True, text=True, timeout=20, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return "MesaDock.exe" in result.stdout


def _env(home: Path) -> dict:
    env = dict(os.environ)
    env["MESADOCK_HOME"] = str(home)
    # A CI runner may have a desktop; never let the smoke run attach to it.
    env["MESADOCK_NO_DESKTOP"] = "1"
    return env


def _wait_log(log: Path, needles: tuple[str, ...], proc: subprocess.Popen | None, timeout: float) -> str | None:
    """Return the log text once every needle appears, or None on timeout/death."""
    deadline = time.monotonic() + timeout
    text = ""
    while time.monotonic() < deadline:
        if log.is_file():
            text = log.read_text(encoding="utf-8", errors="replace")
            if all(needle in text for needle in needles):
                return text
        if proc is not None and proc.poll() is not None:
            return None
        time.sleep(0.2)
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", default=str(DEFAULT_EXE), help="built MesaDock.exe")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.is_file():
        return _fail(f"executable not found: {exe}")
    if _running_instances():
        return _fail("another MesaDock is running; close it before the smoke test "
                     "(its quit would close that window)")

    home = Path(tempfile.mkdtemp(prefix="mesadock-smoke-"))
    log = home / "logs" / "mesadock.log"
    env = _env(home)

    # 1. doctor: the frozen package can import every module, find its assets and
    #    create a store. Windowed executables report failures through the exit
    #    code and the log, not through stdout.
    try:
        result = subprocess.run([str(exe), "doctor"], env=env, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return _fail(f"doctor could not run: {exc}", log)
    if result.returncode != 0:
        return _fail(f"doctor exited with {result.returncode}", log)
    if _wait_log(log, ("environment check",), None, 10) is None:
        return _fail("doctor wrote no environment report", log)

    try:
        result = subprocess.run([str(exe), "doctor", "--windows"], env=env, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return _fail(f"doctor --windows could not run: {exc}", log)
    if result.returncode != 0:
        return _fail(f"doctor --windows exited with {result.returncode}", log)

    # 2. Real GUI start: tray window, Tk loop and the watchers must come up.
    try:
        gui = subprocess.Popen([str(exe)], env=env)
    except OSError as exc:
        return _fail(f"the GUI could not start: {exc}", log)
    if _wait_log(log, ("MesaDock starting", "DPI awareness"), gui, START_TIMEOUT) is None:
        if gui.poll() is None:
            gui.kill()
        return _fail("the GUI did not finish booting", log)

    # 3. The CLI handshake must reach the tray window and close cleanly.
    try:
        result = subprocess.run([str(exe), "quit"], env=env, timeout=QUIT_TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        gui.kill()
        return _fail(f"quit could not run: {exc}", log)
    if result.returncode != 0:
        gui.kill()
        return _fail(f"quit exited with {result.returncode}", log)
    try:
        code = gui.wait(timeout=QUIT_TIMEOUT)
    except subprocess.TimeoutExpired:
        gui.kill()
        return _fail("the GUI did not exit after quit", log)
    if code != 0:
        return _fail(f"the GUI exited with {code}", log)
    # Either handshake is valid: the WM_USER message or the request file.
    if _wait_log(log, ("Quit requested", "MesaDock exited normally"), None, 5) is None:
        return _fail("the quit was not logged as a clean exit", log)

    print("smoke: MesaDock.exe ok (doctor, doctor --windows, GUI start and quit)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
