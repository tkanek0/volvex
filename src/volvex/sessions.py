"""Sessions: one recorded conversation with one agent attached.

A session owns a record folder in ~/.volvex/sessions (its transcript and session.json) and
an agent process running in the working directory the user chose. Ended sessions are
loaded again at startup and can be resumed: the agent continues its own conversation. Volvex does not interpret the conversation
itself: it records what is said, hands the record to the agent when the agent is addressed
or the user asks, relays what the agent chooses to say, and at the end asks the agent to
wrap up (keep the records the working directory's rules call for).
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
import threading
import time
import traceback
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from volvex.config import HOME_DIR, AgentPreset, Config, expand, remember_dir, save_section
from volvex.session.agent import AgentProcess
from volvex.session.agents import extra_args, new_conversation, saved_conversation
from volvex.transcript import LoggedUtterance, SessionLog, Utterance

Event = dict[str, Any]
SessionState = Literal["live", "ending", "ended"]
WrapState = Literal["none", "wrapping", "done", "skipped", "unfinished"]
RequestKind = Literal["addressed", "talk", "periodic", "wrap_up", "wrapping", "resumed"]
Channel = Callable[[Event], None]
"""Pushes ``{"content", "meta"}`` to the agent's channel (see volvex.channel)."""

_PASTE_MAX_LINES = 30
_PASTE_MAX_CHARS = 4000
"""Beyond this, new utterances are referenced by number instead of pasted."""

TRANSCRIPT_PAGE = 200
"""Most utterances ``get_transcript`` returns at once."""

_EXIT_GRACE = 10.0
"""Seconds an agent gets to quit on its own before it is terminated."""

_MESSAGE_HEADER = "[Volvex] Session update"

_META = "session.json"
"""What a record folder needs to list and resume its session after a restart."""

_INSTRUCTIONS = """\
You are connected through Volvex to a live voice session, as an assistant to the user: \
an online meeting, or the user talking with you alone (e.g. while working together). In \
the transcript the user is "me", other participants (heard from the speaker) are \
"others", and your own earlier speech is "ai".

Session: {title} (Volvex session {id})

- Messages starting with [Volvex] are sent by Volvex, not typed by the user (they may \
arrive through the volvex-channel channel). They carry new utterances (transcribed \
automatically, so expect recognition errors) and say why they were sent. Utterances you \
received earlier stay valid context; together they are the whole session so far.
- Every other message is typed by the user, who sees your terminal during the session. \
Before working on it, call `get_transcript` to catch up on what was said since the last \
[Volvex] message (Volvex delivers utterances only from time to time), and do the work \
with that context. Answer in a normal reply and do not speak unless asked to. Save files \
you produce where this working directory's rules say.
- To say something aloud, call the volvex `speak` tool. Only text passed to \
`speak` is heard by the participants; your normal replies are visible to the user only.
- You are either in Listen or in Talk; the user's Talk mode (Off, Auto or Always) sets \
which. Each [Volvex] message starts with your state and why it was sent.
  - Listen: do not speak. With Talk mode Off you stay in Listen: when a message asks for \
your input, reply in text.
  - Talk: the utterances may be meant for you even without your name.
  - Talk mode Auto: Volvex enters Talk when a keyword (e.g. your name, "AI") is heard or \
the user presses Send now, and goes back to Listen after a while without an exchange. \
Speak when you are certain you are asked or the utterances continue an exchange with you: \
your name also comes up when people merely talk about it. When unsure, stay silent and \
say why in one line of normal reply.
  - Talk mode Always: you stay in Talk. Respond to each turn; stay silent only when it is \
only fillers, backchannels or recognition noise, or clearly meant for someone else. When \
unsure, speak.
- The first time you speak with others present, make clear that you are an AI \
assistant. Speak conversationally, in the language of the conversation; no markdown, lists or URLs in speech. \
Usually say two or three sentences. When a full answer needs more, do not cut its \
content: say the main point first, then ask whether to continue (in Japanese, \
"続けてもよろしいですか？") and go on in the next `speak` once they agree. \
Speech is read aloud by a Japanese voice: write English words and names in katakana \
(e.g. クロード, エーピーアイ).
- Do not state facts you are not sure of. If you need the user's input, ask them in a \
normal reply instead of speaking.
- When the user ("me") asks you to end the session, e.g. by voice ("let's end here"), \
call `end_session`. Only for the user explicitly ending this session: not when others say \
a meeting is over, nor when ending something else is discussed.
- When the session ends (through `end_session` or in Volvex), you wrap it up with the user.
"""

_REASON: dict[str, str] = {
    "addressed": "a keyword was heard (it may not be meant for you)",
    "talk": "you are in Talk",
    "periodic": "periodic update, for context only (reply with one short line at most)",
    "resumed": "the user resumed this session after it had ended: it is live again",
    "wrapping": "the user spoke during the wrap-up",
}

_WRAP_UP_NOTE = (
    "Volvex keeps listening until you call `finish_session`: the user may answer by voice. "
    "When they speak to you, answer with `speak` (in a normal reply if speaking is off)."
)

_STATE: dict[tuple[str, bool], str] = {
    ("off", False): "Listen (Talk mode Off): do not speak; reply in text when asked",
    ("auto", False): "Listen (Talk mode Auto): do not speak",
    ("auto", True): "Talk (Talk mode Auto): when unsure, stay silent",
    ("always", True): "Talk (Talk mode Always): when unsure, speak",
}

_TITLE_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')

_WORD_EDGE = "[A-Za-z0-9]"


@dataclass
class _Request:
    kind: RequestKind


@dataclass
class Session:
    """One session and its agent.

    Attributes:
        id: Short unique id.
        title: Session title.
        workdir: The agent's working directory.
        dir: Volvex's record folder of the session (its transcript).
        preset: Agent preset.
        log: Transcript.
    """

    id: str
    title: str
    workdir: Path
    dir: Path
    preset: AgentPreset
    log: SessionLog
    token: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    started_at: float = field(default_factory=time.time)
    ended_at: float | None = None
    state: SessionState = "live"
    wrap: WrapState = "none"
    saved: list[str] = field(default_factory=list)
    """Files the agent reported writing at the wrap-ups."""
    conversation: str = ""
    """The agent's own conversation id, to resume it ("" until known)."""
    archived: bool = False
    agent: AgentProcess | None = None
    delivered_seq: int = 0
    delivered_at: float = field(default_factory=time.time)
    talk_until: float = 0.0
    talking: bool = False
    send_now: bool = False
    channel: Channel | None = None
    pending: list[_Request] = field(default_factory=list)
    exit_requested_at: float | None = None

    @property
    def run_dir(self) -> Path:
        """Private folder for files passed to the agent (contains its MCP secret)."""
        return HOME_DIR / "run" / self.id

    def info(self) -> Event:
        """Summary for the UI."""
        return {
            "id": self.id,
            "title": self.title,
            "dir": str(self.dir),
            "workdir": str(self.workdir),
            "agent": self.preset.name,
            "kind": self.preset.kind,
            "command": list(self.preset.command),
            "state": self.state,
            "agentState": self.agent.state if self.agent else "exited",
            "talking": self.talking,
            "channel": self.channel is not None,
            "pending": [r.kind for r in self.pending],
            "wrap": self.wrap,
            "saved": self.saved,
            "archived": self.archived,
            "startedAt": self.started_at,
            "endedAt": self.ended_at,
        }


def _mentions(text: str, keywords: list[str]) -> bool:
    """Whether ``text`` contains a keyword; ASCII keywords match only as whole words."""
    for keyword in (k.strip() for k in keywords):
        if not keyword:
            continue
        pattern = re.escape(keyword)
        if re.fullmatch(_WORD_EDGE, keyword[0]):
            pattern = f"(?<!{_WORD_EDGE}){pattern}"
        if re.fullmatch(_WORD_EDGE, keyword[-1]):
            pattern = f"{pattern}(?!{_WORD_EDGE})"
        if re.search(pattern, text, re.IGNORECASE):
            return True
    return False


def _folder_name(title: str, started_at: float) -> str:
    safe = _TITLE_UNSAFE.sub(" ", title).strip(" .") or "session"
    return f"{datetime.fromtimestamp(started_at):%Y-%m-%d-%H%M}-{'-'.join(safe.split())}"


def _open_log(folder: Path, title: str, started_at: float) -> SessionLog:
    return SessionLog(
        folder / "transcript.jsonl", folder / "transcript.md", title=title, started_at=started_at
    )


def _load(folder: Path) -> Session | None:
    """An earlier session from its record folder, or None without a readable session.json."""
    try:
        meta = json.loads((folder / _META).read_text(encoding="utf-8"))
        agent = meta["agent"]
        session = Session(
            id=str(meta["id"]),
            title=str(meta["title"]),
            workdir=Path(meta["workdir"]),
            dir=folder,
            preset=AgentPreset(str(agent["name"]), agent["kind"], tuple(agent["command"])),
            log=_open_log(folder, str(meta["title"]), float(meta["started_at"])),
            started_at=float(meta["started_at"]),
            ended_at=meta.get("ended_at") or float(meta["started_at"]),
            state="ended",
            wrap="unfinished" if meta.get("wrap") == "wrapping" else meta.get("wrap", "none"),
            saved=[str(f) for f in meta.get("saved", [])],
            conversation=str(meta.get("conversation", "")),
            archived=bool(meta.get("archived", False)),
        )
    except OSError, ValueError, KeyError, TypeError:
        return None
    return session


class SessionManager:
    """Runs sessions; at most one is live (or ending) at a time.

    Args:
        config: Settings.
        emit: Receives events for the UI; called from background threads.
    """

    def __init__(self, config: Config, emit: Any) -> None:
        self._config = config
        self._emit = emit
        self._sessions: dict[str, Session] = {}
        self._lock = threading.RLock()
        self.current_id: str | None = None
        self.base_url = ""
        """Set by the server once it knows its port, e.g. ``http://127.0.0.1:1234``."""
        self.voice: Any = None
        """Speech output (``say(text) -> str | None`` error, ``stop()``); set by the core."""
        self.quiet_since: Callable[[], float | None] = lambda: 0.0
        """When speech was last heard, None while someone speaks; set by the core."""
        self.on_closed: Callable[[], None] = lambda: None
        """Called when the current session closes (stops listening); set by the core."""
        self._closed = threading.Event()
        root = HOME_DIR / "sessions"
        for folder in sorted(root.iterdir()) if root.is_dir() else []:
            session = _load(folder)
            if session is not None:
                session.log.subscribe(lambda entry, s=session: self._on_entry(s, entry))
                self._sessions[session.id] = session
        threading.Thread(target=self._tick_loop, name="session-ticker", daemon=True).start()

    # ---- queries -----------------------------------------------------------------------

    @property
    def current(self) -> Session | None:
        """The live (or ending) session."""
        return self._sessions.get(self.current_id or "")

    def get(self, session_id: str) -> Session | None:
        """Look up a session by id."""
        return self._sessions.get(session_id)

    def sessions(self) -> list[Session]:
        """All sessions in start order."""
        return sorted(self._sessions.values(), key=lambda m: m.started_at)

    def by_token(self, token: str) -> Session | None:
        """Look up a session by its MCP secret (constant-time comparison)."""
        for session in list(self._sessions.values()):
            if secrets.compare_digest(session.token, token):
                return session
        return None

    # ---- lifecycle ---------------------------------------------------------------------

    def start(self, title: str, workdir: str, agent_name: str, cols: int, rows: int) -> Session:
        """Create the record folder and launch the agent in the working directory.

        Args:
            title: Session title.
            workdir: The agent's working directory (an existing folder).
            agent_name: Agent preset to launch.
            cols: Initial terminal width.
            rows: Initial terminal height.

        Returns:
            The new session.

        Raises:
            RuntimeError: If a session is already running, the working directory does not
                exist, or the server is not ready.
        """
        workdir_path = expand(workdir.strip()) if workdir.strip() else None
        if workdir_path is None or not workdir_path.is_dir():
            raise RuntimeError(f"no such working directory: {workdir or '(none)'}")
        with self._lock:
            if self.current is not None:
                raise RuntimeError("end the current session first")
            if not self.base_url:
                raise RuntimeError("MCP endpoint not ready")
            preset = self._config.agent(agent_name)
            started_at = time.time()
            base = HOME_DIR / "sessions" / _folder_name(title, started_at)
            folder, n = base, 2
            while folder.exists():
                folder, n = base.with_name(f"{base.name}-{n}"), n + 1
            folder.mkdir(parents=True)
            log = _open_log(folder, title or "Session", started_at)
            session = Session(
                id=uuid.uuid4().hex[:8],
                title=title or "Session",
                workdir=workdir_path,
                dir=folder,
                preset=preset,
                log=log,
                started_at=started_at,
                conversation=new_conversation(preset.kind),
            )
            log.subscribe(lambda entry: self._on_entry(session, entry))
            self._sessions[session.id] = session
            self.current_id = session.id
        remember_dir(self._config, str(workdir_path))
        self._launch(session, cols, rows, resume=False)
        return session

    def resume(self, session_id: str, cols: int, rows: int) -> Session:
        """Make an ended session live again; its agent continues its own conversation.

        The transcript continues in the same record folder, with the next numbers. If the agent
        never saved its conversation (it had no message yet), a new one starts.

        Args:
            session_id: Session to resume.
            cols: Initial terminal width.
            rows: Initial terminal height.

        Returns:
            The resumed session.

        Raises:
            RuntimeError: If a session is already running, the session is not ended, its
                working directory is gone, or the server is not ready.
        """
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None or session.state != "ended":
                raise RuntimeError("only an ended session can be resumed")
            if self.current is not None:
                raise RuntimeError("end the current session first")
            if not self.base_url:
                raise RuntimeError("MCP endpoint not ready")
            if not session.workdir.is_dir():
                raise RuntimeError(f"no such working directory: {session.workdir}")
            kind = session.preset.kind
            session.conversation = saved_conversation(
                kind, session.conversation, f"Volvex session {session.id}", session.started_at
            )
            resume = bool(session.conversation)
            if not resume:
                session.conversation = new_conversation(kind)
            session.state = "live"
            session.wrap = "none"
            session.ended_at = None
            session.archived = False
            session.token = secrets.token_urlsafe(24)
            session.exit_requested_at = None
            session.talk_until = 0.0
            session.send_now = False
            session.channel = None
            session.delivered_seq = session.log.last_seq
            session.delivered_at = time.time()
            session.pending = [_Request("resumed")]
            self.current_id = session.id
        self._launch(session, cols, rows, resume=resume)
        return session

    def _launch(self, session: Session, cols: int, rows: int, resume: bool) -> None:
        preset = session.preset
        instructions = _INSTRUCTIONS.format(title=session.title, id=session.id)
        argv = [
            *preset.command,
            *extra_args(
                preset.kind,
                f"{self.base_url}/mcp/?token={session.token}",
                f"{self.base_url}/channel?token={session.token}",
                session.run_dir,
                instructions,
                session.conversation,
                resume,
            ),
        ]
        try:
            session.agent = AgentProcess(
                preset,
                argv,
                cwd=session.workdir,
                cols=cols,
                rows=rows,
                on_output=lambda data: self._emit({"type": "term", "id": session.id, "data": data}),
                on_exit=lambda: self._on_agent_exit(session),
            )
        except Exception as exc:  # noqa: BLE001 - keep recording without an agent
            session.pending.clear()
            self._notice("error", f"Could not start the agent '{preset.name}': {exc}")
        self._save(session)
        self._update(session)

    def end(self, wrap_up: bool) -> None:
        """End the current session (from Volvex).

        Args:
            wrap_up: Ask the agent to wrap up with the user; it closes the session with
                ``finish_session``, and listening goes on until then. Otherwise the agent
                exits now: call after the last utterances were transcribed.
        """
        session = self.current
        if session is None or session.state == "ended":
            return
        session.state = "ending"
        if wrap_up and session.agent is not None and session.agent.state == "running":
            session.wrap = "wrapping"
            with self._lock:
                session.pending.append(_Request("wrap_up"))
        else:
            session.wrap = "skipped"
            self._stop_agent(session)
        self._update(session)

    def end_session(self, session: Session) -> str:
        """Handle the ``end_session`` tool call: the user asked the agent to end the session.

        Listening goes on through the wrap-up, as when the user ends it with a wrap-up.

        Args:
            session: Calling session.

        Returns:
            Tool result for the agent: the wrap-up instructions.
        """
        if session.state != "live" or session.id != self.current_id:
            return "Not ended: the session is not live."
        session.state = "ending"
        session.wrap = "wrapping"
        session.delivered_seq = session.log.last_seq
        self._update(session)
        return f"The session has ended. {self._wrap_up_text(session)}"

    def finish_session(self, session: Session, files: list[str]) -> str:
        """Handle the ``finish_session`` tool call: the agent finished the wrap-up.

        Args:
            session: Calling session.
            files: Files the agent wrote.

        Returns:
            Tool result for the agent.
        """
        if session.wrap != "wrapping":
            return (
                "Not finished: Volvex has not asked you to wrap up. Call this only after the "
                "session ended and the user agreed on the records."
            )
        written = [f for f in (str(f).strip() for f in files) if f]
        session.saved = list(dict.fromkeys(session.saved + written))
        session.wrap = "done"
        self._save(session)
        self._update(session)
        return "Volvex closes the session and this agent once your reply is done."

    def mark_ending(self) -> None:
        """Show the current session as ending while the last utterances are transcribed."""
        session = self.current
        if session is not None:
            session.state = "ending"
            self._update(session)

    def finish_now(self, session_id: str) -> None:
        """Stop waiting for the agent and close the session.

        Args:
            session_id: Session to close.
        """
        session = self._sessions.get(session_id)
        if session is None or session.state == "ended":
            return
        if session.agent is not None:
            session.agent.terminate()
        if session.wrap == "wrapping":
            session.wrap = "unfinished"
        self._finalize(session)

    def archive(self, session_id: str, archived: bool) -> None:
        """Move an ended session to the archive of the list, or back.

        Args:
            session_id: Session to move.
            archived: Whether it goes to the archive.
        """
        session = self._sessions.get(session_id)
        if session is None or session.state != "ended" or session.archived == archived:
            return
        session.archived = archived
        self._save(session)
        self._update(session)

    def shutdown(self) -> None:
        """Close every session without a wrap-up."""
        self._closed.set()
        for session in list(self._sessions.values()):
            if session.state != "ended":
                self.finish_now(session.id)

    # ---- session bridge ----------------------------------------------------------------

    def on_utterance(self, utterance: Utterance) -> None:
        """Record a transcribed utterance in the current session.

        Args:
            utterance: Utterance from the listener.
        """
        session = self.current
        if session is not None:
            session.log.append(utterance)

    def set_talk(self, mode: str) -> None:
        """Change when the agent may talk (``off``, ``auto`` or ``always``) and persist it.

        Args:
            mode: New mode.
        """
        behavior = self._config.behavior
        if mode not in ("off", "auto", "always") or mode == behavior.talk:
            return
        behavior.talk = mode  # type: ignore[assignment]
        save_section(self._config, "behavior", {"talk": mode})
        if mode == "off":
            self._stop_voice()
        self._emit({"type": "behavior", "behavior": asdict(behavior)})
        session = self.current
        if session is not None:
            session.talk_until = 0.0
            self._refresh_talking(session)

    def set_behavior(self, values: dict[str, Any]) -> None:
        """Change and persist delivery settings (talk mode, sending triggers, pause).

        Args:
            values: Keys of ``BehaviorConfig`` to change.
        """
        if "talk" in values:
            self.set_talk(str(values.pop("talk")))
        behavior = self._config.behavior
        changed: dict[str, Any] = {}
        for key, value in values.items():
            if key in ("keyword", "periodic"):
                changed[key] = bool(value)
            elif key in ("periodic_seconds", "listen_after"):
                changed[key] = max(5, int(value))
            elif key == "pause_seconds":
                changed[key] = min(10.0, max(0.5, float(value)))
            elif key == "keywords":
                changed[key] = [k for k in (str(v).strip() for v in value) if k]
        if not changed:
            return
        for key, value in changed.items():
            setattr(behavior, key, value)
        save_section(self._config, "behavior", changed)
        self._emit({"type": "behavior", "behavior": asdict(behavior)})

    def attach_channel(
        self, session: Session, channel: Channel | None, only_if: Channel | None = None
    ) -> None:
        """Connect or disconnect the agent's channel (its bridge's stream).

        Args:
            session: Session whose agent connected.
            channel: Pushes messages to the agent, or None when the stream closed.
            only_if: Disconnect only if this is still the connected channel.
        """
        if only_if is not None and session.channel is not only_if:
            return
        session.channel = channel
        self._update(session)

    def send_now(self) -> str:
        """Enter Talk and send the latest utterances now, without waiting for a pause.

        Returns:
            A short status for the UI.
        """
        session = self.current
        if session is None or session.state != "live":
            return "No live session."
        if session.agent is None or session.agent.state != "running":
            return "The session's agent is not running."
        self._enter_talk(session)
        session.send_now = True
        self._request(session, "talk")
        return "Sent to the agent." if session.channel else "Sent as soon as the agent is idle."

    def speak(self, session: Session, text: str) -> str:
        """Handle the ``speak`` tool call of a session's agent.

        Args:
            session: Calling session.
            text: What to say.

        Returns:
            Tool result for the agent.
        """
        text = text.strip()
        if not text:
            return "Nothing to say: text was empty."
        if session.id != self.current_id or not (
            session.state == "live" or session.wrap == "wrapping"
        ):
            return "Not spoken: the session is over."
        if self._config.behavior.talk == "off":
            return (
                "Not spoken: the user has turned talking off. "
                "Tell the user in a normal reply instead."
            )
        error = self.voice.say(text) if self.voice is not None else "speech output is off"
        now = time.time()
        session.log.append(Utterance("ai", text, now, now, now, 0.0))
        if error:
            return (
                f"Recorded in the transcript, but not heard: {error}. Tell the user in a "
                "normal reply what you wanted to say."
            )
        return "Speaking now."

    def _on_entry(self, session: Session, entry: LoggedUtterance) -> None:
        self._emit({"type": "utterance", "id": session.id, "utterance": entry.to_dict()})
        utterance = entry.utterance
        if utterance.speaker == "ai":
            return
        if session.wrap == "wrapping":
            if utterance.speaker == "me":  # others may still be heard after a meeting
                self._request(session, "wrapping")
            return
        if session.state != "live":
            return
        if self._talk_active(session, time.time()):
            self._request(session, "talk")
            return
        behavior = self._config.behavior
        if behavior.keyword and _mentions(utterance.text, behavior.keywords):
            self._enter_talk(session)
            self._request(session, "addressed")

    # ---- talk --------------------------------------------------------------------------

    def _talk_active(self, session: Session, now: float) -> bool:
        mode = self._config.behavior.talk
        return mode == "always" or (mode == "auto" and now < session.talk_until)

    def _enter_talk(self, session: Session) -> None:
        if self._config.behavior.talk == "auto":
            session.talk_until = time.time() + self._config.behavior.listen_after
            self._refresh_talking(session)

    def _refresh_talking(self, session: Session) -> None:
        now = time.time()
        if self.voice is not None and self.voice.is_active(now):
            # Speaking is Talk, which lasts until listen_after seconds after the voice stops.
            session.talk_until = max(session.talk_until, now + self._config.behavior.listen_after)
        talking = session.state == "live" and self._talk_active(session, now)
        if talking != session.talking:
            session.talking = talking
            self._update(session)

    # ---- delivery and endings ----------------------------------------------------------

    def _tick_loop(self) -> None:
        while not self._closed.wait(0.5):
            for session in list(self._sessions.values()):
                try:
                    self._tick(session)
                except Exception as exc:  # noqa: BLE001 - keep serving the other sessions
                    traceback.print_exc()
                    self._notice("error", f"Session “{session.title}” failed: {exc}")

    def _tick(self, session: Session) -> None:
        agent = session.agent
        if session.state == "ended" or agent is None:
            return
        if session.exit_requested_at is not None:
            if time.time() - session.exit_requested_at > _EXIT_GRACE:
                agent.terminate()
            return
        self._refresh_talking(session)
        behavior = self._config.behavior
        if (
            behavior.periodic
            and session.state == "live"
            and not session.pending
            and session.log.last_seq > session.delivered_seq
            and time.time() - session.delivered_at >= behavior.periodic_seconds
        ):
            self._request(session, "periodic")
        idle = agent.idle()
        if (
            session.pending
            and self._paused(session)
            and (session.channel is not None or (idle and agent.ready_for_input()))
        ):
            self._deliver(session)
            return
        if session.state == "ending" and session.wrap == "done" and not session.pending and idle:
            self._stop_agent(session)

    def _paused(self, session: Session) -> bool:
        """Whether pending requests may go: Send now, or nobody spoke for a while."""
        if session.send_now:
            return True
        quiet_since = self.quiet_since()
        return (
            quiet_since is not None
            and time.time() - quiet_since >= self._config.behavior.pause_seconds
        )

    def _request(self, session: Session, kind: RequestKind) -> None:
        if session.agent is None or session.agent.state != "running":
            return
        with self._lock:
            if all(r.kind != kind for r in session.pending):
                session.pending.append(_Request(kind))
        self._update(session)

    def _deliver(self, session: Session) -> None:
        assert session.agent is not None
        with self._lock:
            requests, session.pending = session.pending, []
        entries = session.log.since(session.delivered_seq)
        message = self._compose(session, entries, requests)
        if session.channel is not None:
            session.channel(
                {"content": message, "meta": {"kinds": ",".join(r.kind for r in requests)}}
            )
            sent = True
        else:
            sent = session.agent.submit(message, _MESSAGE_HEADER)
        if sent:
            session.send_now = False
            if entries:
                session.delivered_seq = entries[-1].seq
            session.delivered_at = time.time()
        else:
            with self._lock:
                session.pending = requests + session.pending
            self._notice(
                "error",
                "A dialog appeared while sending to the agent; the message was pasted but "
                "not submitted. Check the agent's terminal.",
            )
        self._update(session)

    def _compose(
        self, session: Session, entries: list[LoggedUtterance], requests: list[_Request]
    ) -> str:
        lines = [_MESSAGE_HEADER]
        reasons = [
            "the user pressed Send now"
            if r.kind == "talk" and session.send_now
            else _REASON[r.kind]
            for r in requests
            if r.kind != "wrap_up"
        ]
        if reasons:
            mode = self._config.behavior.talk
            state = (
                "Wrap-up: agree on the records with the user"
                if session.wrap == "wrapping"
                else _STATE.get((mode, session.talking), _STATE[(mode, mode == "always")])
            )
            lines.append(f"State: {state}.")
            lines.append(f"Sent because: {'; '.join(dict.fromkeys(reasons))}.")
        if not entries:
            lines.append("No new utterances since your last update.")
        else:
            pasted = [entry.to_line() for entry in entries]
            if len(pasted) <= _PASTE_MAX_LINES and sum(map(len, pasted)) <= _PASTE_MAX_CHARS:
                lines.append("New utterances since your last update:")
                lines += pasted
            else:
                first, last = entries[0].seq, entries[-1].seq
                lines.append(
                    f"{len(entries)} new utterances, #{first}-#{last}: read them with "
                    f"`get_transcript` (start={first}) before answering."
                )
        if any(r.kind == "wrap_up" for r in requests):
            lines.append("")
            lines.append(f"The session has ended. {self._wrap_up_text(session)}")
        return "\n".join(lines)

    def _wrap_up_text(self, session: Session) -> str:
        instructions = self._config.wrap_up_instructions.format(title=session.title)
        return f"{instructions}\n\n{_WRAP_UP_NOTE}"

    def _stop_agent(self, session: Session) -> None:
        agent = session.agent
        if agent is None or agent.state != "running":
            self._finalize(session)
            return
        session.exit_requested_at = time.time()
        if agent.ready_for_input():
            threading.Thread(target=agent.request_exit, daemon=True).start()
        else:
            agent.terminate()

    def _on_agent_exit(self, session: Session) -> None:
        if session.state == "live":
            session.pending.clear()
            self._notice("info", f"The agent of '{session.title}' exited; recording continues.")
            self._update(session)
            return
        if session.wrap == "wrapping":
            session.wrap = "unfinished"
        self._finalize(session)

    def _stop_voice(self) -> None:
        if self.voice is not None:
            self.voice.stop()

    def _finalize(self, session: Session) -> None:
        self._stop_voice()
        with self._lock:
            if session.state == "ended":
                return
            session.state = "ended"
            session.ended_at = time.time()
            session.pending.clear()
            was_current = self.current_id == session.id
            if was_current:
                self.current_id = None
        self._save(session)
        shutil.rmtree(session.run_dir, ignore_errors=True)  # holds the MCP secret
        self._update(session)
        self._emit({"type": "current", "id": self.current_id})
        if was_current:
            self.on_closed()

    # ---- helpers -----------------------------------------------------------------------

    def _save(self, session: Session) -> None:
        meta = {
            "id": session.id,
            "title": session.title,
            "workdir": str(session.workdir),
            "agent": {
                "name": session.preset.name,
                "kind": session.preset.kind,
                "command": list(session.preset.command),
            },
            "conversation": session.conversation,
            "started_at": session.started_at,
            "ended_at": session.ended_at,
            "wrap": session.wrap,
            "saved": session.saved,
            "archived": session.archived,
        }
        try:
            (session.dir / _META).write_text(
                json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError as exc:
            self._notice("error", f"Could not save {session.dir / _META}: {exc}")

    def _update(self, session: Session) -> None:
        self._emit({"type": "session", "session": session.info()})
        self._emit({"type": "current", "id": self.current_id})

    def _notice(self, level: str, text: str) -> None:
        self._emit({"type": "notice", "level": level, "text": text})
