"""``volvex install``: make this checkout usable like an installed app.

Builds the UI, downloads the agent's voice if missing, and adds Volvex to the Start menu.
The Start menu entry runs the windowless ``volvex-app`` launcher of this checkout's
environment, so it follows the code here (run ``volvex install`` again after moving it).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from volvex.config import HOME_DIR, load_config
from volvex.voice import is_installed, run_setup

_ROOT = Path(__file__).resolve().parents[2]
LOG_PATH = HOME_DIR / "app.log"
ICON_PATH = (
    _ROOT / "ui" / "public" / ("volvex-mac.png" if sys.platform == "darwin" else "volvex.ico")
)
"""The app icon: ui/public/favicon.svg, on macOS framed as volvex-mac.svg."""


def install() -> int:
    """Build the UI, set up the voice, and add the Start menu entry.

    Returns:
        Process exit code.
    """
    steps = (
        ("Building the UI", _build_ui),
        ("Agent voice", _setup_voice),
        ("Start menu", _shortcut),
    )
    for title, step in steps:
        print(f"== {title}", flush=True)
        if not step():
            return 1
    print("Done. Open Volvex from the Start menu.")
    return 0


def launch() -> None:
    """Entry point of the windowless ``volvex-app`` launcher: the app window, logged to a file."""
    HOME_DIR.mkdir(parents=True, exist_ok=True)
    log = LOG_PATH.open("w", encoding="utf-8", errors="replace", buffering=1)
    sys.stdout = sys.stderr = log
    from volvex.app import run_app

    sys.exit(run_app())


def _build_ui() -> bool:
    npm = shutil.which("npm")
    if npm is None:
        print("npm was not found: install Node.js and run this again.")
        return False
    ui = _ROOT / "ui"
    for args in (["ci"], ["run", "build"]):
        if subprocess.call([npm, *args], cwd=ui) != 0:
            print(f"npm {' '.join(args)} failed.")
            return False
    return True


def _setup_voice() -> bool:
    home = load_config().voice.home
    if is_installed(home):
        print(f"Already set up in {home}")
        return True
    print(f"Installing VOICEVOX into {home} (about 1.8 GB; you are asked to accept its terms)")
    if run_setup(home) != 0 or not is_installed(home):
        print("The voice was not set up; Volvex works without it. Run this again to retry.")
        return True
    print('Credit the voice when you use it, e.g. "VOICEVOX:四国めたん".')
    return True


def _shortcut() -> bool:
    if sys.platform != "win32":
        print("The Start menu entry is made on Windows only; run `volvex app` here.")
        return True
    target = Path(sys.executable).parent / "volvex-app.exe"
    if not target.exists():
        print(f"{target} is missing: run `uv sync` and this again.")
        return False
    link = (
        Path(os.environ["APPDATA"])
        / "Microsoft"
        / "Windows"
        / "Start Menu"
        / "Programs"
        / "Volvex.lnk"
    )
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:VOLVEX_LINK); "
        "$s.TargetPath = $env:VOLVEX_TARGET; $s.WorkingDirectory = $env:USERPROFILE; "
        "$s.IconLocation = $env:VOLVEX_ICON; $s.Description = 'Volvex'; $s.Save()"
    )
    env = {
        **os.environ,
        "VOLVEX_LINK": str(link),
        "VOLVEX_TARGET": str(target),
        "VOLVEX_ICON": str(ICON_PATH),
    }
    if subprocess.call(["powershell", "-NoProfile", "-Command", script], env=env) != 0:
        print("Could not create the Start menu entry.")
        return False
    print(f"Added {link} (log: {LOG_PATH})")
    return True
