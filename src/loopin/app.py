"""``li app``: run the local server and show the UI in a native window (pywebview)."""

from __future__ import annotations

import threading
import time
import webbrowser

import uvicorn

from loopin.config import load_config
from loopin.server import create_app


def run_app(port: int = 0, mode: str = "window") -> int:
    """Run LoopIn until the window is closed (or Ctrl+C in browser/headless modes).

    Args:
        port: Port to bind on 127.0.0.1 (0 picks a free one).
        mode: ``window`` (pywebview), ``browser`` (default browser) or ``headless``
            (print the URL only).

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
    core.meetings.mcp_base_url = f"{base}/mcp/"
    url = f"{base}/?t={ui_token}"
    print(f"LoopIn running at {base} (settings: {config.path})", flush=True)

    try:
        if mode == "window":
            import webview

            webview.create_window("LoopIn", url, width=1440, height=900, min_size=(900, 600))
            webview.start()
        else:
            if mode == "browser":
                webbrowser.open(url)
            else:
                print(f"Open {url}", flush=True)
            while thread.is_alive():
                thread.join(timeout=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        core.shutdown()
        server.should_exit = True
        thread.join(timeout=5)
    return 0
