"""Meetings: one recorded meeting with one agent attached.

A meeting owns a record folder (transcript, minutes) and an agent process. Volvex
does not interpret the meeting itself: it records what is said, hands the record to
the agent when the agent is addressed or the user asks, and relays what the agent
chooses to say.
"""

from __future__ import annotations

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

from volvex.config import HOME_DIR, AgentPreset, Config, expand, remember_root, save_section
from volvex.session.agent import AgentProcess
from volvex.session.agents import extra_args
from volvex.transcript import LoggedUtterance, MeetingLog, Utterance

Event = dict[str, Any]
MeetingState = Literal["live", "ending", "ended"]
MinutesState = Literal["none", "writing", "done", "skipped", "failed"]
RequestKind = Literal["addressed", "talk", "periodic", "minutes"]
Channel = Callable[[Event], None]
"""Pushes ``{"content", "meta"}`` to the agent's channel (see volvex.channel)."""

_PASTE_MAX_LINES = 30
_PASTE_MAX_CHARS = 4000
"""Beyond this, new utterances are referenced by line range instead of pasted."""

_EXIT_GRACE = 10.0
"""Seconds an agent gets to quit on its own before it is terminated."""

_MESSAGE_HEADER = "[Volvex] Meeting update"

_INSTRUCTIONS = """\
You are connected to a live online meeting through Volvex, as an assistant to the user. \
In the transcript the user is "me", the other participants are "others", and your own \
earlier speech is "ai".

Meeting: {title}
Record folder: {meeting_dir}
Transcript (updated live, one utterance per line): {transcript_path}

- Messages starting with [Volvex] are sent by Volvex, not typed by the user (they may \
arrive through the volvex-channel channel). They carry new meeting utterances \
(transcribed automatically, so expect recognition errors) and say why they were sent. \
Utterances you received earlier stay valid context; together they are the whole meeting \
so far.
- Every other message is typed by the user, who sees your terminal during the meeting. \
Before working on it, call `get_transcript` to catch up on what was said since the last \
[Volvex] message (Volvex delivers utterances only from time to time), and do the work \
with that meeting context. Answer in a normal reply, do not speak unless asked to, and \
save files you produce in the record folder.
- To say something in the meeting, call the volvex `speak` tool. Only text passed to \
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
- The first time you speak in a meeting, make clear that you are an AI assistant. Speak \
conversationally, in the language of the meeting; no markdown, lists or URLs in speech. \
Usually say two or three sentences. When a full answer needs more, do not cut its \
content: say the main point first, then ask whether to continue (in Japanese, \
"続けてもよろしいですか？") and go on in the next `speak` once they agree. \
Speech is read aloud by a Japanese voice: write English words and names in katakana \
(e.g. クロード, エーピーアイ).
- Do not state facts you are not sure of. If you need the user's input, ask them in a \
normal reply instead of speaking.
- At the end Volvex asks you to write the minutes.
"""

_REASON: dict[str, str] = {
    "addressed": "a keyword was heard (it may not be meant for you)",
    "talk": "you are in Talk",
    "periodic": "periodic update, for context only (reply with one short line at most)",
}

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
class Meeting:
    """One meeting and its agent.

    Attributes:
        id: Short unique id.
        title: Meeting title.
        root: Root folder chosen for the record (the agent's working directory).
        dir: The meeting's record folder.
        preset: Agent preset.
        log: Transcript.
    """

    id: str
    title: str
    root: Path
    dir: Path
    preset: AgentPreset
    log: MeetingLog
    token: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    started_at: float = field(default_factory=time.time)
    ended_at: float | None = None
    state: MeetingState = "live"
    minutes: MinutesState = "none"
    agent: AgentProcess | None = None
    delivered_seq: int = 0
    delivered_at: float = field(default_factory=time.time)
    talk_until: float = 0.0
    talking: bool = False
    send_now: bool = False
    channel: Channel | None = None
    pending: list[_Request] = field(default_factory=list)
    minutes_requested_at: float = 0.0
    exit_requested_at: float | None = None

    @property
    def transcript_path(self) -> Path:
        """Human-readable transcript."""
        return self.dir / "transcript.md"

    @property
    def minutes_path(self) -> Path:
        """Minutes written by the agent at the end."""
        return self.dir / "minutes.md"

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
            "agent": self.preset.name,
            "kind": self.preset.kind,
            "command": list(self.preset.command),
            "state": self.state,
            "agentState": self.agent.state if self.agent else "exited",
            "talking": self.talking,
            "channel": self.channel is not None,
            "pending": [r.kind for r in self.pending],
            "minutes": self.minutes,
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
    safe = _TITLE_UNSAFE.sub(" ", title).strip(" .") or "meeting"
    return f"{datetime.fromtimestamp(started_at):%Y-%m-%d-%H%M}-{'-'.join(safe.split())}"


class MeetingManager:
    """Runs meetings; at most one is live (or ending) at a time.

    Args:
        config: Settings.
        emit: Receives events for the UI; called from background threads.
    """

    def __init__(self, config: Config, emit: Any) -> None:
        self._config = config
        self._emit = emit
        self._meetings: dict[str, Meeting] = {}
        self._lock = threading.RLock()
        self.current_id: str | None = None
        self.base_url = ""
        """Set by the server once it knows its port, e.g. ``http://127.0.0.1:1234``."""
        self.voice: Any = None
        """Speech output (``say(text) -> str | None`` error, ``stop()``); set by the core."""
        self.quiet_since: Callable[[], float | None] = lambda: 0.0
        """When speech was last heard, None while someone speaks; set by the core."""
        self._closed = threading.Event()
        threading.Thread(target=self._tick_loop, name="meeting-ticker", daemon=True).start()

    # ---- queries -----------------------------------------------------------------------

    @property
    def current(self) -> Meeting | None:
        """The live (or ending) meeting."""
        return self._meetings.get(self.current_id or "")

    def get(self, meeting_id: str) -> Meeting | None:
        """Look up a meeting by id."""
        return self._meetings.get(meeting_id)

    def meetings(self) -> list[Meeting]:
        """All meetings in start order."""
        return sorted(self._meetings.values(), key=lambda m: m.started_at)

    def by_token(self, token: str) -> Meeting | None:
        """Look up a meeting by its MCP secret (constant-time comparison)."""
        for meeting in list(self._meetings.values()):
            if secrets.compare_digest(meeting.token, token):
                return meeting
        return None

    # ---- lifecycle ---------------------------------------------------------------------

    def start(self, title: str, root: str, agent_name: str, cols: int, rows: int) -> Meeting:
        """Create the record folder and launch the agent in the root folder.

        Args:
            title: Meeting title.
            root: Root folder for the record ("" = the configured default).
            agent_name: Agent preset to launch.
            cols: Initial terminal width.
            rows: Initial terminal height.

        Returns:
            The new meeting.

        Raises:
            RuntimeError: If a meeting is already running or the server is not ready.
        """
        with self._lock:
            if self.current is not None:
                raise RuntimeError("end the current meeting first")
            if not self.base_url:
                raise RuntimeError("MCP endpoint not ready")
            preset = self._config.agent(agent_name)
            root_path = expand(root) if root else self._config.recording.default_root
            started_at = time.time()
            base = root_path / _folder_name(title, started_at)
            folder, n = base, 2
            while folder.exists():
                folder, n = base.with_name(f"{base.name}-{n}"), n + 1
            folder.mkdir(parents=True)
            log = MeetingLog(
                folder / "transcript.jsonl",
                folder / "transcript.md",
                title=title or "Meeting",
                started_at=started_at,
            )
            meeting = Meeting(
                id=uuid.uuid4().hex[:8],
                title=title or "Meeting",
                root=root_path,
                dir=folder,
                preset=preset,
                log=log,
                started_at=started_at,
            )
            log.subscribe(lambda entry: self._on_entry(meeting, entry))
            self._meetings[meeting.id] = meeting
            self.current_id = meeting.id
        if root:
            remember_root(self._config, root)
        instructions = _INSTRUCTIONS.format(
            title=meeting.title, meeting_dir=meeting.dir, transcript_path=meeting.transcript_path
        )
        argv = [
            *preset.command,
            *extra_args(
                preset.kind,
                f"{self.base_url}/mcp/?token={meeting.token}",
                f"{self.base_url}/channel?token={meeting.token}",
                meeting.run_dir,
                instructions,
            ),
        ]
        try:
            meeting.agent = AgentProcess(
                preset,
                argv,
                cwd=root_path,
                cols=cols,
                rows=rows,
                on_output=lambda data: self._emit({"type": "term", "id": meeting.id, "data": data}),
                on_exit=lambda: self._on_agent_exit(meeting),
            )
        except Exception as exc:  # noqa: BLE001 - keep recording without an agent
            self._notice("error", f"Could not start the agent '{preset.name}': {exc}")
        self._update(meeting)
        return meeting

    def end(self, write_minutes: bool) -> None:
        """End the current meeting. Call after the last utterances were transcribed.

        Args:
            write_minutes: Ask the agent to write minutes before it exits.
        """
        meeting = self.current
        if meeting is None or meeting.state == "ended":
            return
        meeting.state = "ending"
        if write_minutes and meeting.agent is not None and meeting.agent.state == "running":
            meeting.minutes = "writing"
            meeting.minutes_requested_at = time.time()
            with self._lock:
                meeting.pending.append(_Request("minutes"))
        else:
            meeting.minutes = "skipped"
            self._stop_agent(meeting)
        self._update(meeting)

    def mark_ending(self) -> None:
        """Show the current meeting as ending while the last utterances are transcribed."""
        meeting = self.current
        if meeting is not None:
            meeting.state = "ending"
            self._update(meeting)

    def finish_now(self, meeting_id: str) -> None:
        """Stop waiting for the agent and close the meeting.

        Args:
            meeting_id: Meeting to close.
        """
        meeting = self._meetings.get(meeting_id)
        if meeting is None or meeting.state == "ended":
            return
        if meeting.agent is not None:
            meeting.agent.terminate()
        if meeting.minutes == "writing":
            meeting.minutes = "done" if self._minutes_written(meeting) else "skipped"
        self._finalize(meeting)

    def remove(self, meeting_id: str) -> None:
        """Forget an ended meeting (its record folder stays).

        Args:
            meeting_id: Meeting to remove.
        """
        with self._lock:
            meeting = self._meetings.get(meeting_id)
            if meeting is None or meeting.state != "ended":
                return
            del self._meetings[meeting_id]
        self._emit({"type": "meeting_removed", "id": meeting_id})

    def shutdown(self) -> None:
        """Close every meeting without minutes."""
        self._closed.set()
        for meeting in list(self._meetings.values()):
            if meeting.state != "ended":
                self.finish_now(meeting.id)

    # ---- meeting bridge ----------------------------------------------------------------

    def on_utterance(self, utterance: Utterance) -> None:
        """Record a transcribed utterance in the current meeting.

        Args:
            utterance: Utterance from the listener.
        """
        meeting = self.current
        if meeting is not None:
            meeting.log.append(utterance)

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
        meeting = self.current
        if meeting is not None:
            meeting.talk_until = 0.0
            self._refresh_talking(meeting)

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
        self, meeting: Meeting, channel: Channel | None, only_if: Channel | None = None
    ) -> None:
        """Connect or disconnect the agent's channel (its bridge's stream).

        Args:
            meeting: Meeting whose agent connected.
            channel: Pushes messages to the agent, or None when the stream closed.
            only_if: Disconnect only if this is still the connected channel.
        """
        if only_if is not None and meeting.channel is not only_if:
            return
        meeting.channel = channel
        self._update(meeting)

    def send_now(self) -> str:
        """Enter Talk and send the latest utterances now, without waiting for a pause.

        Returns:
            A short status for the UI.
        """
        meeting = self.current
        if meeting is None or meeting.state != "live":
            return "No live meeting."
        if meeting.agent is None or meeting.agent.state != "running":
            return "The meeting's agent is not running."
        self._enter_talk(meeting)
        meeting.send_now = True
        self._request(meeting, "talk")
        return "Sent to the agent." if meeting.channel else "Sent as soon as the agent is idle."

    def speak(self, meeting: Meeting, text: str) -> str:
        """Handle the ``speak`` tool call of a meeting's agent.

        Args:
            meeting: Calling meeting.
            text: What to say.

        Returns:
            Tool result for the agent.
        """
        text = text.strip()
        if not text:
            return "Nothing to say: text was empty."
        if meeting.state != "live" or meeting.id != self.current_id:
            return "Not spoken: the meeting is over."
        if self._config.behavior.talk == "off":
            return (
                "Not spoken: the user has turned talking off. "
                "Tell the user in a normal reply instead."
            )
        error = self.voice.say(text) if self.voice is not None else "speech output is off"
        now = time.time()
        meeting.log.append(Utterance("ai", text, now, now, now, 0.0))
        if error:
            return (
                f"Recorded in the transcript, but not heard: {error}. Tell the user in a "
                "normal reply what you wanted to say."
            )
        return "Speaking in the meeting now."

    def _on_entry(self, meeting: Meeting, entry: LoggedUtterance) -> None:
        self._emit({"type": "utterance", "id": meeting.id, "utterance": entry.to_dict()})
        utterance = entry.utterance
        if utterance.speaker == "ai" or meeting.state != "live":
            return
        if self._talk_active(meeting, time.time()):
            self._request(meeting, "talk")
            return
        behavior = self._config.behavior
        if behavior.keyword and _mentions(utterance.text, behavior.keywords):
            self._enter_talk(meeting)
            self._request(meeting, "addressed")

    # ---- talk --------------------------------------------------------------------------

    def _talk_active(self, meeting: Meeting, now: float) -> bool:
        mode = self._config.behavior.talk
        return mode == "always" or (mode == "auto" and now < meeting.talk_until)

    def _enter_talk(self, meeting: Meeting) -> None:
        if self._config.behavior.talk == "auto":
            meeting.talk_until = time.time() + self._config.behavior.listen_after
            self._refresh_talking(meeting)

    def _refresh_talking(self, meeting: Meeting) -> None:
        now = time.time()
        if self.voice is not None and self.voice.is_active(now):
            # Speaking is Talk, which lasts until listen_after seconds after the voice stops.
            meeting.talk_until = max(meeting.talk_until, now + self._config.behavior.listen_after)
        talking = meeting.state == "live" and self._talk_active(meeting, now)
        if talking != meeting.talking:
            meeting.talking = talking
            self._update(meeting)

    # ---- delivery and endings ----------------------------------------------------------

    def _tick_loop(self) -> None:
        while not self._closed.wait(0.5):
            for meeting in list(self._meetings.values()):
                try:
                    self._tick(meeting)
                except Exception:  # noqa: BLE001 - keep serving the other meetings
                    self._notice("error", traceback.format_exc())

    def _tick(self, meeting: Meeting) -> None:
        agent = meeting.agent
        if meeting.state == "ended" or agent is None:
            return
        if meeting.exit_requested_at is not None:
            if time.time() - meeting.exit_requested_at > _EXIT_GRACE:
                agent.terminate()
            return
        self._refresh_talking(meeting)
        behavior = self._config.behavior
        if (
            behavior.periodic
            and meeting.state == "live"
            and not meeting.pending
            and meeting.log.last_seq > meeting.delivered_seq
            and time.time() - meeting.delivered_at >= behavior.periodic_seconds
        ):
            self._request(meeting, "periodic")
        idle = agent.idle()
        if (
            meeting.pending
            and self._paused(meeting)
            and (meeting.channel is not None or (idle and agent.ready_for_input()))
        ):
            self._deliver(meeting)
            return
        if (
            meeting.state == "ending"
            and meeting.minutes == "writing"
            and not meeting.pending
            and idle
            and self._minutes_written(meeting)
        ):
            meeting.minutes = "done"
            self._stop_agent(meeting)
            self._update(meeting)

    def _paused(self, meeting: Meeting) -> bool:
        """Whether pending requests may go: Send, the end, or nobody spoke for a while."""
        if meeting.send_now or meeting.state != "live":
            return True
        quiet_since = self.quiet_since()
        return (
            quiet_since is not None
            and time.time() - quiet_since >= self._config.behavior.pause_seconds
        )

    def _request(self, meeting: Meeting, kind: RequestKind) -> None:
        if meeting.agent is None or meeting.agent.state != "running":
            return
        with self._lock:
            if all(r.kind != kind for r in meeting.pending):
                meeting.pending.append(_Request(kind))
        self._update(meeting)

    def _deliver(self, meeting: Meeting) -> None:
        assert meeting.agent is not None
        with self._lock:
            requests, meeting.pending = meeting.pending, []
        entries = meeting.log.since(meeting.delivered_seq)
        message = self._compose(meeting, entries, requests)
        if meeting.channel is not None:
            meeting.channel(
                {"content": message, "meta": {"kinds": ",".join(r.kind for r in requests)}}
            )
            sent = True
        else:
            sent = meeting.agent.submit(message, _MESSAGE_HEADER)
        if sent:
            meeting.send_now = False
            if entries:
                meeting.delivered_seq = entries[-1].seq
            meeting.delivered_at = time.time()
        else:
            with self._lock:
                meeting.pending = requests + meeting.pending
            self._notice(
                "error",
                "A dialog appeared while sending to the agent; the message was pasted but "
                "not submitted. Check the agent's terminal.",
            )
        self._update(meeting)

    def _compose(
        self, meeting: Meeting, entries: list[LoggedUtterance], requests: list[_Request]
    ) -> str:
        lines = [_MESSAGE_HEADER]
        reasons = [
            "the user pressed Send now"
            if r.kind == "talk" and meeting.send_now
            else _REASON[r.kind]
            for r in requests
            if r.kind != "minutes"
        ]
        if reasons:
            mode = self._config.behavior.talk
            lines.append(
                f"State: {_STATE.get((mode, meeting.talking), _STATE[(mode, mode == 'always')])}."
            )
            lines.append(f"Sent because: {'; '.join(dict.fromkeys(reasons))}.")
        if not entries:
            lines.append("No new utterances since your last update.")
        else:
            pasted = [entry.to_line() for entry in entries]
            if len(pasted) <= _PASTE_MAX_LINES and sum(map(len, pasted)) <= _PASTE_MAX_CHARS:
                lines.append("New utterances since your last update:")
                lines += pasted
            else:
                first = meeting.log.line_of(entries[0].seq)
                last = meeting.log.line_of(entries[-1].seq)
                lines.append(
                    f"{len(entries)} new utterances are in {meeting.transcript_path}, lines "
                    f"{first}-{last}. Read them before answering."
                )
        if any(r.kind == "minutes" for r in requests):
            lines.append("")
            lines.append(
                "The meeting has ended. "
                + self._config.minutes_instructions.format(
                    minutes_path=meeting.minutes_path,
                    transcript_path=meeting.transcript_path,
                    title=meeting.title,
                )
            )
        return "\n".join(lines)

    def _minutes_written(self, meeting: Meeting) -> bool:
        path = meeting.minutes_path
        return path.exists() and path.stat().st_mtime >= meeting.minutes_requested_at

    def _stop_agent(self, meeting: Meeting) -> None:
        agent = meeting.agent
        if agent is None or agent.state != "running":
            self._finalize(meeting)
            return
        meeting.exit_requested_at = time.time()
        if agent.ready_for_input():
            threading.Thread(target=agent.request_exit, daemon=True).start()
        else:
            agent.terminate()

    def _on_agent_exit(self, meeting: Meeting) -> None:
        if meeting.state == "live":
            meeting.pending.clear()
            self._notice("info", f"The agent of '{meeting.title}' exited; recording continues.")
            self._update(meeting)
            return
        if meeting.minutes == "writing":
            meeting.minutes = "done" if self._minutes_written(meeting) else "failed"
        self._finalize(meeting)

    def _stop_voice(self) -> None:
        if self.voice is not None:
            self.voice.stop()

    def _finalize(self, meeting: Meeting) -> None:
        self._stop_voice()
        with self._lock:
            if meeting.state == "ended":
                return
            meeting.state = "ended"
            meeting.ended_at = time.time()
            meeting.pending.clear()
            if self.current_id == meeting.id:
                self.current_id = None
        meeting.log.close()
        shutil.rmtree(meeting.run_dir, ignore_errors=True)  # holds the MCP secret
        self._update(meeting)
        self._emit({"type": "current", "id": self.current_id})

    # ---- helpers -----------------------------------------------------------------------

    def _update(self, meeting: Meeting) -> None:
        self._emit({"type": "meeting", "meeting": meeting.info()})
        self._emit({"type": "current", "id": self.current_id})

    def _notice(self, level: str, text: str) -> None:
        self._emit({"type": "notice", "level": level, "text": text})
