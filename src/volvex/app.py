"""``volvex app``: run the local server and show the UI in a native window (pywebview)."""

from __future__ import annotations

import ctypes
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

from volvex.config import load_config
from volvex.server import create_app

UI_ROOT = Path(__file__).resolve().parents[2] / "ui"
_DEV_START_TIMEOUT = 30.0


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def _stop_tree(process: subprocess.Popen[bytes]) -> None:
    """Stop a process with its children.

    ``node`` may be a shim (e.g. Volta's) that starts the real node as a child, so stopping
    only the PID we started would leave Vite running.
    """
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"], check=False, capture_output=True
        )
    else:
        os.killpg(process.pid, signal.SIGTERM)  # its own session: start_new_session above
    process.wait(timeout=5)


def _start_dev_ui(backend: str) -> tuple[subprocess.Popen[bytes], str]:
    """Start the Vite dev server (hot reload) that forwards the UI's WebSocket to ``backend``.

    Vite gets no stdin: with a terminal there, it would switch it to raw mode for its key
    shortcuts, and being terminated it could not switch it back (the terminal stops echoing).
    """
    node = shutil.which("node")
    vite = UI_ROOT / "node_modules" / "vite" / "bin" / "vite.js"
    if node is None or not vite.exists():
        raise RuntimeError("--dev needs Node.js and `npm install` in ui/")
    port = _free_port()
    process = subprocess.Popen(
        [node, str(vite), "--host", "127.0.0.1", "--port", str(port), "--strictPort"]
        + ["--clearScreen", "false"],
        cwd=UI_ROOT,
        stdin=subprocess.DEVNULL,
        start_new_session=os.name != "nt",
        env={**os.environ, "VOLVEX_BACKEND": backend},
    )
    deadline = time.time() + _DEV_START_TIMEOUT
    while time.time() < deadline and process.poll() is None:
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
            return process, f"http://127.0.0.1:{port}"
        except OSError:
            time.sleep(0.2)
    _stop_tree(process)
    raise RuntimeError("the Vite dev server did not start")


def run_app(port: int = 0, mode: str = "window", dev: bool = False) -> int:
    """Run Volvex until the window is closed (or Ctrl+C in browser/headless modes).

    Args:
        port: Port to bind on 127.0.0.1 (0 picks a free one).
        mode: ``window`` (pywebview), ``browser`` (default browser) or ``headless``
            (print the URL only).
        dev: Serve the UI from its sources with hot reload (Vite) instead of ``ui/dist``.

    Returns:
        Process exit code.
    """
    config = load_config()
    app, core, ui_token = create_app(config)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, name="server", daemon=True)
    thread.start()
    while not server.started:
        if not thread.is_alive():
            print("Server failed to start.")
            return 1
        time.sleep(0.05)
    bound_port = server.servers[0].sockets[0].getsockname()[1]
    base = f"http://127.0.0.1:{bound_port}"
    core.sessions.base_url = base
    print(f"Volvex running at {base} (settings: {config.path})", flush=True)
    dev_ui: subprocess.Popen[bytes] | None = None

    try:
        ui_base = base
        if dev:
            dev_ui, ui_base = _start_dev_ui(base)
            print(f"UI hot reload at {ui_base}", flush=True)
        url = f"{ui_base}/?t={ui_token}"
        if mode == "window":
            import webview

            from volvex.install import ICON_PATH

            if sys.platform == "win32":
                # Its own taskbar button and icon, not those of the Python launcher.
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Volvex")
            webview.create_window("Volvex", url, width=1440, height=900, min_size=(900, 600))
            webview.start(icon=str(ICON_PATH))
        else:
            if mode == "browser":
                webbrowser.open(url)
            else:
                print(f"Open {url}", flush=True)
            while thread.is_alive():
                thread.join(timeout=0.5)
    except KeyboardInterrupt:
        pass
    except RuntimeError as exc:
        print(f"Could not start: {exc}", flush=True)
        return 1
    finally:
        if dev_ui is not None:
            _stop_tree(dev_ui)
        core.shutdown()
        server.should_exit = True
        thread.join(timeout=5)
    return 0
