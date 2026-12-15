"""LoopIn's MCP server: the agent's way to read the meeting and speak in it.

Every meeting gets its own URL ``/mcp/?token=<secret>``; the secret identifies the
calling meeting and keeps other local processes out.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs

from mcp.server.mcpserver import Context, MCPServer
from starlette.types import ASGIApp, Receive, Scope, Send

from loopin.meeting import Meeting, MeetingManager
from loopin.session.agents import MCP_SERVER_NAME


def _caller(ctx: Context[Any, Any], meetings: MeetingManager) -> Meeting:
    request = ctx.request_context.request
    token = request.query_params.get("token", "") if request is not None else ""
    meeting = meetings.by_token(token)
    if meeting is None:
        raise ValueError("unknown LoopIn meeting")
    return meeting


def build_mcp(meetings: MeetingManager) -> MCPServer:
    """Create the MCP server exposing ``speak`` and ``get_transcript``.

    Args:
        meetings: Meeting manager (resolves callers, handles speech).

    Returns:
        The MCP server; mount ``streamable_http_app()`` and run its session manager.
    """
    server = MCPServer(
        MCP_SERVER_NAME,
        instructions="Bridge to a live meeting: read what was said and speak in it.",
    )

    @server.tool()
    def speak(text: str, ctx: Context[Any, Any]) -> str:
        """Say something aloud in the meeting. Only this text is heard by participants.

        Args:
            text: Short, conversational sentence(s) in the meeting's language.
        """
        return meetings.speak(_caller(ctx, meetings), text)

    @server.tool()
    def get_transcript(ctx: Context[Any, Any], limit: int = 40) -> str:
        """Recent meeting utterances, oldest first, as "[HH:MM:SS] speaker: text".

        Speakers: "me" (the user), "others" (other participants), "ai" (you). The full
        transcript is also in transcript.md in the meeting's record folder.

        Args:
            limit: Maximum number of utterances to return.
        """
        meeting = _caller(ctx, meetings)
        entries = meeting.log.recent(max(1, min(limit, 500)))
        if not entries:
            return "(nothing has been said yet)"
        return "\n".join(entry.to_line() for entry in entries)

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
