"""Channel bridge: a stdio MCP server that pushes Volvex's session updates into Claude Code.

Claude Code starts this process (``python -m volvex.channel``) as an MCP server and,
when loaded as a development channel, shows every ``notifications/claude/channel`` it
sends as a message in the session, without touching the input box. The bridge reads
those messages from Volvex's ``/channel`` stream (URL with the session's secret in
``VOLVEX_CHANNEL_URL``). See docs/design.md.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.request
from typing import Any

PROTOCOL_VERSION = "2025-06-18"
"""A revision Claude Code registers channels for (newer runtimes may not)."""

_INSTRUCTIONS = (
    "Messages from this channel are session updates sent by Volvex, not typed by the user."
)

_write_lock = threading.Lock()


def _send(message: dict[str, Any]) -> None:
    with _write_lock:
        sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
        sys.stdout.flush()


def _answer(request: dict[str, Any]) -> dict[str, Any] | None:
    method = request.get("method")
    if method == "initialize":
        return {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"experimental": {"claude/channel": {}}},
            "serverInfo": {"name": "volvex-channel", "version": "1"},
            "instructions": _INSTRUCTIONS,
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": []}
    return None


def _forward(url: str) -> None:
    """Relay Volvex's stream as channel notifications, reconnecting while Volvex runs."""
    while True:
        try:
            with urllib.request.urlopen(url, timeout=60) as stream:
                for raw in stream:
                    line = raw.decode("utf-8").strip()
                    if line:  # blank lines are keep-alives
                        method = "notifications/claude/channel"
                        _send({"jsonrpc": "2.0", "method": method, "params": json.loads(line)})
        except Exception as exc:  # noqa: BLE001 - Volvex restarting or gone
            print(f"volvex-channel: {exc}", file=sys.stderr, flush=True)
        time.sleep(2)


def main() -> None:
    """Serve MCP on stdin/stdout until Claude Code closes it."""
    url = os.environ["VOLVEX_CHANNEL_URL"]
    sys.stdin.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")  # type: ignore[union-attr]
    for raw in sys.stdin:
        if not raw.strip():
            continue
        message = json.loads(raw)
        if message.get("method") == "notifications/initialized":
            threading.Thread(target=_forward, args=(url,), daemon=True).start()
        if "id" not in message or "method" not in message:
            continue
        result = _answer(message)
        if result is None:
            error = {"code": -32601, "message": f"unknown method {message['method']}"}
            _send({"jsonrpc": "2.0", "id": message["id"], "error": error})
        else:
            _send({"jsonrpc": "2.0", "id": message["id"], "result": result})


if __name__ == "__main__":
    main()
