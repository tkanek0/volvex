"""Local HTTP server: UI files, the UI WebSocket, the MCP endpoint and the channel stream.

Binds to 127.0.0.1 only. The WebSocket can type into agent terminals, so it also
requires a per-run secret; MCP calls and the channel stream require the session's secret.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import secrets
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect

from volvex.config import Config
from volvex.core import Volvex
from volvex.mcp_bridge import TokenGate, build_mcp
from volvex.sessions import Event

_KEEPALIVE = 15.0
"""Seconds between blank lines on an idle channel stream (the bridge times out at 60)."""

UI_DIR = Path(os.environ.get("VOLVEX_UI_DIR", Path(__file__).resolve().parents[2] / "ui" / "dist"))


class Hub:
    """Fans events out from background threads to connected WebSocket clients."""

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._clients: set[asyncio.Queue[Event]] = set()

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        """Attach to the server's event loop."""
        self._loop = loop

    def emit(self, event: Event) -> None:
        """Thread-safe: queue ``event`` for every client; errors also go to stderr (the log)."""
        if event.get("type") == "notice" and event.get("level") == "error":
            print(event["text"], file=sys.stderr, flush=True)
        if self._loop is None:
            return
        self._loop.call_soon_threadsafe(self._broadcast, event)

    def _broadcast(self, event: Event) -> None:
        for queue in self._clients:
            queue.put_nowait(event)

    def add(self) -> asyncio.Queue[Event]:
        """Register a client and return its queue."""
        queue: asyncio.Queue[Event] = asyncio.Queue()
        self._clients.add(queue)
        return queue

    def remove(self, queue: asyncio.Queue[Event]) -> None:
        """Unregister a client."""
        self._clients.discard(queue)


def create_app(config: Config) -> tuple[Starlette, Volvex, str]:
    """Build the server application.

    Args:
        config: Loaded settings.

    Returns:
        The ASGI app, the core, and the UI secret (pass as ``?t=`` in the page URL).
    """
    hub = Hub()
    core = Volvex(config, hub.emit)
    ui_token = secrets.token_urlsafe(24)
    mcp = build_mcp(core.sessions)
    mcp_app = TokenGate(mcp.streamable_http_app(streamable_http_path="/"), core.sessions)

    @contextlib.asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncIterator[None]:
        hub.bind(asyncio.get_running_loop())
        async with mcp.session_manager.run():
            yield

    async def websocket(ws: WebSocket) -> None:
        if not secrets.compare_digest(ws.query_params.get("t", ""), ui_token):
            await ws.close(code=4401)
            return
        await ws.accept()
        queue = hub.add()
        try:
            await ws.send_json(core.snapshot())
            for session in core.sessions.sessions():
                if session.agent is not None:
                    replay = {
                        "type": "term_replay",
                        "id": session.id,
                        "data": session.agent.replay(),
                    }
                    await ws.send_json(replay)
            sender = asyncio.create_task(_pump(ws, queue))
            try:
                while True:
                    message = json.loads(await ws.receive_text())
                    await _handle(core, ws, message)
            finally:
                sender.cancel()
        except WebSocketDisconnect:
            pass
        finally:
            hub.remove(queue)

    async def channel(request: Request) -> Response:
        session = core.sessions.by_token(request.query_params.get("token", ""))
        if session is None or session.state == "ended":
            return Response("unauthorized", status_code=401)
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[Event] = asyncio.Queue()

        def push(event: Event) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, event)

        async def stream() -> AsyncIterator[bytes]:
            core.sessions.attach_channel(session, push)
            try:
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), _KEEPALIVE)
                    except TimeoutError:
                        yield b"\n"
                        continue
                    yield (json.dumps(event, ensure_ascii=False) + "\n").encode()
            finally:
                core.sessions.attach_channel(session, None, only_if=push)

        return StreamingResponse(stream(), media_type="application/x-ndjson")

    async def index(_: Request) -> Response:
        page = UI_DIR / "index.html"
        if not page.exists():
            return HTMLResponse(
                f"<h1>Volvex UI is not built</h1><p>Run <code>uv run volvex install</code> "
                f"(expected {page}).</p>",
                status_code=503,
            )
        return HTMLResponse(page.read_text(encoding="utf-8"))

    routes: list[Any] = [
        Route("/", index),
        WebSocketRoute("/ws", websocket),
        Route("/channel", channel),
        Mount("/mcp", app=mcp_app),
        Route("/favicon.svg", lambda _: FileResponse(UI_DIR / "favicon.svg")),
    ]
    if (UI_DIR / "assets").is_dir():
        routes.append(Mount("/assets", app=StaticFiles(directory=UI_DIR / "assets")))
    app = Starlette(routes=routes, lifespan=lifespan)
    return app, core, ui_token


async def _pump(ws: WebSocket, queue: asyncio.Queue[Event]) -> None:
    while True:
        await ws.send_json(await queue.get())


async def _handle(core: Volvex, ws: WebSocket, message: dict[str, Any]) -> None:
    """Dispatch one client request. Blocking work goes to a thread."""
    kind = message.get("type")
    sessions = core.sessions
    if kind in ("term_input", "term_resize"):
        session = sessions.get(str(message.get("id")))
        agent = session.agent if session is not None else None
        if agent is None:
            return
        if kind == "term_input":
            agent.user_input(str(message.get("data", "")))
        else:
            agent.resize(int(message["cols"]), int(message["rows"]))
    elif kind == "start_session":
        await asyncio.to_thread(
            core.start_session,
            str(message.get("title", "")),
            str(message.get("workdir", "")),
            str(message.get("agent", "")),
            int(message.get("cols", 120)),
            int(message.get("rows", 40)),
        )
    elif kind == "end_session":
        core.end_session(bool(message.get("wrapUp", True)))
    elif kind == "finish_now":
        await asyncio.to_thread(sessions.finish_now, str(message.get("id")))
    elif kind == "resume_session":
        await asyncio.to_thread(
            core.resume_session,
            str(message.get("id")),
            int(message.get("cols", 120)),
            int(message.get("rows", 40)),
        )
    elif kind == "archive_session":
        sessions.archive(str(message.get("id")), bool(message.get("archived", True)))
    elif kind == "set_behavior":
        await asyncio.to_thread(sessions.set_behavior, dict(message.get("behavior", {})))
    elif kind == "set_keys":
        await asyncio.to_thread(core.set_keys, dict(message.get("keys", {})))
    elif kind == "send":
        status = sessions.send_now()
        await ws.send_json({"type": "notice", "level": "info", "text": status})
    elif kind == "listen":
        core.set_listening(bool(message.get("on")))
    elif kind == "set_audio":
        await asyncio.to_thread(core.set_audio, dict(message.get("audio", {})))
    elif kind == "stop_speech":
        core.voice.stop()
    elif kind == "set_voice":
        await asyncio.to_thread(core.voice.update, dict(message.get("voice", {})))
    elif kind == "test_voice":
        problem = core.voice.test()
        if problem:
            await ws.send_json({"type": "notice", "level": "error", "text": f"Voice: {problem}"})
    elif kind == "get_levels":
        await ws.send_json(core.levels())
    elif kind == "load_transcript":
        await ws.send_json(core.transcript(str(message.get("id"))))
    elif kind == "list_dir":
        await ws.send_json(await asyncio.to_thread(core.dirs, str(message.get("path", ""))))
    elif kind == "get_devices":
        await ws.send_json(await asyncio.to_thread(core.devices))
