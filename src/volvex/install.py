"""``volvex install``: make this checkout usable like an installed app.

Builds the UI, downloads the agent's voice if missing, and adds Volvex to the Start menu
(Windows) or to ~/Applications (macOS). Either runs the windowless ``volvex-app`` launcher of
this checkout's environment, so it follows the code here (run ``volvex install`` again after
moving it).
"""

from __future__ import annotations

import os
import plistlib
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from volvex.config import HOME_DIR, load_config
from volvex.voice import is_installed, run_setup

_ROOT = Path(__file__).resolve().parents[2]
LOG_PATH = HOME_DIR / "app.log"
ICON_PATH = (
    _ROOT / "ui" / "public" / ("volvex-mac.png" if sys.platform == "darwin" else "volvex.ico")
)
"""The app icon: ui/public/favicon.svg, on macOS framed as volvex-mac.svg."""
MAC_APP = Path.home() / "Applications" / "Volvex.app"


def install() -> int:
    """Build the UI, set up the voice, and add the app to the Start menu or ~/Applications.

    Returns:
        Process exit code.
    """
    steps = (
        ("Building the UI", _build_ui),
        ("Agent voice", _setup_voice),
        ("App", _add_app),
    )
    for title, step in steps:
        print(f"== {title}", flush=True)
        if not step():
            return 1
    print("Done. Open Volvex from the Start menu (Windows) or Launchpad (macOS).")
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


def _add_app() -> bool:
    target = Path(sys.executable).parent / (
        "volvex-app.exe" if sys.platform == "win32" else "volvex-app"
    )
    if not target.exists():
        print(f"{target} is missing: run `uv sync` and this again.")
        return False
    if sys.platform == "win32":
        return _start_menu(target)
    if sys.platform == "darwin":
        return _mac_app(target)
    print("No app entry is made on this OS; run `volvex app`.")
    return True


def _mac_app(target: Path) -> bool:
    """Write ~/Applications/Volvex.app, a bundle whose executable runs ``volvex-app``.

    Apps opened from Finder get a minimal PATH, so the launcher keeps the PATH of this run
    (where the agent CLIs were found).
    """
    contents = MAC_APP / "Contents"
    shutil.rmtree(MAC_APP, ignore_errors=True)
    (contents / "MacOS").mkdir(parents=True)
    (contents / "Resources").mkdir()
    launcher = contents / "MacOS" / "Volvex"
    path = shlex.quote(os.environ.get("PATH", ""))
    launcher.write_text(
        f'#!/bin/sh\nexport PATH={path}\ncd "$HOME"\nexec {shlex.quote(str(target))}\n'
    )
    launcher.chmod(0o755)
    with (contents / "Info.plist").open("wb") as f:
        plistlib.dump(
            {
                "CFBundleName": "Volvex",
                "CFBundleIdentifier": "com.volvex.app",
                "CFBundleExecutable": "Volvex",
                "CFBundleIconFile": "Volvex",
                "CFBundlePackageType": "APPL",
                "LSMinimumSystemVersion": "14.2",
                "NSHighResolutionCapable": True,
                "NSMicrophoneUsageDescription": "Volvex transcribes your voice and passes it to the meeting.",
            },
            f,
        )
    if not _icns(contents / "Resources" / "Volvex.icns"):
        print("Could not make the app icon.")
        return False
    print(f"Added {MAC_APP} (log: {LOG_PATH})")
    return True


def _icns(dest: Path) -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "Volvex.iconset"
        iconset.mkdir()
        for size in (16, 32, 128, 256, 512):
            for scale, suffix in ((1, ""), (2, "@2x")):
                out = iconset / f"icon_{size}x{size}{suffix}.png"
                px = str(size * scale)
                if (
                    subprocess.call(
                        ["sips", "-z", px, px, str(ICON_PATH), "--out", str(out)],
                        stdout=subprocess.DEVNULL,
                    )
                    != 0
                ):
                    return False
        return subprocess.call(["iconutil", "-c", "icns", str(iconset), "-o", str(dest)]) == 0


def _start_menu(target: Path) -> bool:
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
