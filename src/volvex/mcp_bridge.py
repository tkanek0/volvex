"""Volvex's MCP server: the agent's way to read the session, speak in it and close it.

Every session gets its own URL ``/mcp/?token=<secret>``; the secret identifies the
calling session and keeps other local processes out.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs

from mcp.server.mcpserver import Context, MCPServer
from starlette.types import ASGIApp, Receive, Scope, Send

from volvex.meeting import TRANSCRIPT_PAGE, Meeting, MeetingManager
from volvex.session.agents import MCP_SERVER_NAME


def _caller(ctx: Context[Any, Any], meetings: MeetingManager) -> Meeting:
    request = ctx.request_context.request
    token = request.query_params.get("token", "") if request is not None else ""
    meeting = meetings.by_token(token)
    if meeting is None:
        raise ValueError("unknown Volvex session")
    return meeting


def build_mcp(meetings: MeetingManager) -> MCPServer:
    """Create the MCP server exposing ``speak``, ``get_transcript`` and ``finish_session``.

    Args:
        meetings: Meeting manager (resolves callers, handles speech).

    Returns:
        The MCP server; mount ``streamable_http_app()`` and run its session manager.
    """
    server = MCPServer(
        MCP_SERVER_NAME,
        instructions="Bridge to a live voice session: read what was said and speak in it.",
    )

    @server.tool()
    def speak(text: str, ctx: Context[Any, Any]) -> str:
        """Say something aloud. Only this text is heard by the user and participants.

        Args:
            text: Short, conversational sentence(s) in the conversation's language.
        """
        return meetings.speak(_caller(ctx, meetings), text)

    @server.tool()
    def get_transcript(ctx: Context[Any, Any], start: int = 0, limit: int = 40) -> str:
        """Utterances of the session, oldest first, as "#N [HH:MM:SS] speaker: text".

        Speakers: "me" (the user), "others" (other participants), "ai" (you). Without
        ``start`` the most recent ones; to read the whole session, page from start=1.

        Args:
            start: Number of the first utterance to return (1 = the beginning), or 0 for
                the most recent ones.
            limit: Maximum number of utterances to return (at most 200).
        """
        log = _caller(ctx, meetings).log
        limit = max(1, min(limit, TRANSCRIPT_PAGE))
        entries = log.since(start - 1)[:limit] if start > 0 else log.recent(limit)
        if not entries:
            return f"(no utterances there; the session has {log.last_seq})"
        lines = [f"#{entry.seq} {entry.to_line()}" for entry in entries]
        return "\n".join(
            [f"Utterances #{entries[0].seq}-#{entries[-1].seq} of {log.last_seq}:", *lines]
        )

    @server.tool()
    def finish_session(files: list[str], ctx: Context[Any, Any]) -> str:
        """Close the session after the wrap-up Volvex asked for, once the user agreed.

        Args:
            files: Paths of the records you wrote (empty if none).
        """
        meeting = _caller(ctx, meetings)
        return meetings.finish_session(meeting, files)

    return server


class TokenGate:
    """ASGI middleware rejecting MCP requests whose secret matches no meeting.

    Args:
        app: The MCP ASGI app.
        meetings: Meeting manager used to check secrets.
    """

    def __init__(self, app: ASGIApp, meetings: MeetingManager) -> None:
        self._app = app
        self._meetings = meetings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            query = parse_qs(scope.get("query_string", b"").decode())
            token = (query.get("token") or [""])[0]
            if self._meetings.by_token(token) is None:
                await send({"type": "http.response.start", "status": 401, "headers": []})
                await send({"type": "http.response.body", "body": b"unauthorized"})
                return
        await self._app(scope, receive, send)
