"""User settings in ``~/.volvex/config.toml``.

Audio settings are global; the working directory is chosen per session.
Agents are launch commands plus which agent they run, so that a wrapper command
works the same as plain ``claude``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Literal, cast

import tomlkit
from tomlkit.items import Table

AgentKind = Literal["claude", "codex"]

HOME_DIR = Path(os.environ.get("VOLVEX_HOME", Path.home() / ".volvex"))
CONFIG_PATH = HOME_DIR / "config.toml"

DEFAULT_WRAP_UP_INSTRUCTIONS = """\
Wrap up the session "{title}" with the user:
1. From the whole transcript (read it with `get_transcript`, page by page) and your work in \
this session, decide which records are worth keeping: for example minutes of a meeting or \
discussion, or a log of development work. Keeping nothing is fine.
2. Look for this working directory's rules for such records and follow them: CLAUDE.md, \
AGENTS.md, skills, and existing folders of records (e.g. minutes/, discussions/, devlog/) \
with their file names and format. Without rules, choose a fitting place and name.
3. Propose to the user, in a normal reply, what you will write: each file's path, name and \
contents (with `speak`, say only the gist and that the details are in your terminal). Wait \
for their approval or changes, then write the files.
4. Finally call the volvex `finish_session` tool with the files you wrote (an empty list \
if none); Volvex then closes the session.
The transcript comes from speech recognition and contains errors: correct obvious \
misrecognitions from context, and never invent facts."""

_RECENT_DIRS_MAX = 8

_DEFAULT_CONFIG = """\
# Volvex settings. Edited by hand or from the app; comments are kept.

[audio]
# Substring of the speaker whose output is captured as meeting audio ("" = default speaker).
speaker = ""
# Substring of your microphone ("" = default microphone).
mic = ""
# Transcription language code, or "auto".
language = "ja"
# "clean" drops fillers, "verbatim" keeps them.
mode = "clean"
# Silence (seconds) that ends an utterance.
min_silence = 0.5

[behavior]
# Talk mode: whether the agent is in Listen (does not speak) or Talk. "off" (always Listen;
# it replies in text), "auto" (Talk after a keyword or Send now, back to Listen listen_after
# seconds after it last spoke; when unsure it stays silent) or "always" (always Talk; it
# answers every turn, and when unsure it speaks).
talk = "auto"
listen_after = 10
# Sending triggers. A triggered send waits until nobody has spoken for pause_seconds.
# keyword: send when one of keywords is heard (English words match whole words only).
keyword = true
keywords = ["AI", "Claude", "クロード", "Codex", "コーデックス", "ChatGPT", "チャットGPT"]
# periodic: also send undelivered utterances every periodic_seconds, for context.
periodic = true
periodic_seconds = 60
pause_seconds = 2.0

[keys]
# Shortcuts in the Volvex window. "Mod" is Ctrl on Windows / Linux and Cmd on macOS.
send = "Mod+Enter"  # Send: enter Talk and send the latest utterances now
stop = "Mod+."      # stop the agent's voice

[voice]
# The agent's voice (VOICEVOX). `volvex install` downloads it.
# Using it requires a credit such as "VOICEVOX:四国めたん".
style_id = 2  # voice; pick it in the app (Settings)
speed = 1.0
# CPU threads for synthesis (0 = all cores). Fewer leave the CPU to the audio streams.
threads = 4
# Substring of the virtual microphone the meeting hears ("" = find "CABLE Input" or
# "BlackHole"). Set the meeting app's microphone to its other end.
output = ""
# Also play the voice to you, on the speaker of [audio] speaker.
monitor = true
# Play it to you this many ms later than to the meeting (keeps echo cancellation off it).
monitor_delay = 200
dir = ""  # "" = ~/.volvex/voicevox

[voice.readings]
# How words are read aloud.
Claude = "クロード"
Codex = "コーデックス"
AI = "エーアイ"
Volvex = "ボルベックス"

[sessions]
# The agent runs in the working directory chosen for each session. Volvex keeps the
# transcript in ~/.volvex/sessions/<YYYY-MM-DD-HHMM>-<title>/.
# Working directories chosen recently in the app (maintained by Volvex).
recent = []

[wrap_up]
# Request sent to the agent when a session ends: it proposes which records to keep and
# where, following the working directory's rules, and writes them once the user agrees.
# Placeholders: {title}.
# instructions = "..."

# Agents a session can be started with.
# kind: "claude" or "codex"; decides which options Volvex appends to the command.
# command: the launch command (a wrapper that passes its arguments on works too).

[[agents]]
name = "Claude"
kind = "claude"
command = ["claude"]

[[agents]]
name = "Codex"
kind = "codex"
command = ["codex"]
"""


@dataclass
class AudioConfig:
    """Global audio settings.

    Attributes:
        speaker: Substring of the speaker whose sound is captured ("" = default).
        mic: Substring of the microphone ("" = default).
        language: Transcription language code, or ``auto``.
        mode: ``clean`` or ``verbatim``.
        min_silence: Silence in seconds that ends an utterance.
    """

    speaker: str = ""
    mic: str = ""
    language: str = "ja"
    mode: str = "clean"
    min_silence: float = 0.5


TalkMode = Literal["off", "auto", "always"]

DEFAULT_KEYWORDS = ("AI", "Claude", "クロード", "Codex", "コーデックス", "ChatGPT", "チャットGPT")


@dataclass
class BehaviorConfig:
    """When utterances reach the agent and when it may talk.

    Attributes:
        talk: ``off``, ``auto`` or ``always`` (see the default config file).
        listen_after: Seconds after entering Talk or the agent's last speech until
            ``auto`` goes back to Listen.
        keyword: Send when one of ``keywords`` is heard.
        keywords: Words that may address the agent.
        periodic: Send undelivered utterances every ``periodic_seconds``.
        periodic_seconds: Interval of periodic sends.
        pause_seconds: Silence of every speaker that a triggered send waits for.
    """

    talk: TalkMode = "auto"
    listen_after: int = 10
    keyword: bool = True
    keywords: list[str] = field(default_factory=lambda: list(DEFAULT_KEYWORDS))
    periodic: bool = True
    periodic_seconds: int = 60
    pause_seconds: float = 2.0


@dataclass
class KeysConfig:
    """Shortcuts in the Volvex window (``Mod`` = Ctrl, or Cmd on macOS).

    Attributes:
        send: Send.
        stop: Stop the agent's voice.
    """

    send: str = "Mod+Enter"
    stop: str = "Mod+."


DEFAULT_READINGS = {
    "Claude": "クロード",
    "Codex": "コーデックス",
    "AI": "エーアイ",
    "Volvex": "ボルベックス",
}


@dataclass
class VoiceConfig:
    """The agent's voice.

    Attributes:
        style_id: VOICEVOX voice.
        speed: Speaking rate (1.0 = normal).
        threads: CPU threads for synthesis (0 = all cores).
        output: Substring of the virtual microphone ("" = auto-detect).
        monitor: Also play on the user's speaker (the one in ``AudioConfig.speaker``).
        monitor_delay: Milliseconds the monitor lags the virtual microphone.
        dir: VOICEVOX files ("" = ``~/.volvex/voicevox``).
        readings: Word replacements applied before synthesis.
    """

    style_id: int = 2
    speed: float = 1.0
    threads: int = 4
    output: str = ""
    monitor: bool = True
    monitor_delay: int = 200
    dir: str = ""
    readings: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_READINGS))

    @property
    def home(self) -> Path:
        """Resolved VOICEVOX folder."""
        return expand(self.dir) if self.dir else HOME_DIR / "voicevox"


@dataclass
class SessionsConfig:
    """Session history kept in the settings.

    Attributes:
        recent: Working directories chosen recently, newest first.
    """

    recent: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class AgentPreset:
    """How to launch an agent for a meeting.

    Attributes:
        name: Display name, unique among agents.
        kind: Which agent the command runs.
        command: Launch command and its own options.
    """

    name: str
    kind: AgentKind
    command: tuple[str, ...]


@dataclass
class Config:
    """All settings.

    Attributes:
        audio: Global audio settings.
        behavior: When the agent hears and talks.
        keys: Window shortcuts.
        voice: The agent's voice.
        sessions: Session history.
        wrap_up_instructions: Request sent to the agent when a session ends.
        agents: Agent presets.
        path: File the settings were read from.
    """

    audio: AudioConfig = field(default_factory=AudioConfig)
    behavior: BehaviorConfig = field(default_factory=BehaviorConfig)
    keys: KeysConfig = field(default_factory=KeysConfig)
    voice: VoiceConfig = field(default_factory=VoiceConfig)
    sessions: SessionsConfig = field(default_factory=SessionsConfig)
    wrap_up_instructions: str = DEFAULT_WRAP_UP_INSTRUCTIONS
    agents: list[AgentPreset] = field(default_factory=list)
    path: Path = CONFIG_PATH

    def agent(self, name: str) -> AgentPreset:
        """Find an agent preset by name.

        Args:
            name: Preset name.

        Returns:
            The matching preset.

        Raises:
            KeyError: If no preset has that name.
        """
        for preset in self.agents:
            if preset.name == name:
                return preset
        raise KeyError(name)


def expand(path: str) -> Path:
    """Expand ``~`` and environment variables in a user-entered path."""
    return Path(os.path.expandvars(os.path.expanduser(path)))


def _parse_agent(raw: dict[str, Any]) -> AgentPreset:
    kind = str(raw.get("kind", ""))
    if kind not in ("claude", "codex"):
        raise ValueError(f"agent {raw.get('name')!r}: kind must be 'claude' or 'codex'")
    command = raw.get("command")
    if not isinstance(command, list) or not command:
        raise ValueError(f"agent {raw.get('name')!r}: command must be a non-empty list")
    return AgentPreset(
        name=str(raw["name"]),
        kind=cast("AgentKind", kind),
        command=tuple(str(c) for c in command),
    )


def load_config(path: Path = CONFIG_PATH) -> Config:
    """Read settings, writing the defaults first if the file does not exist.

    Args:
        path: Settings file.

    Returns:
        Parsed settings.

    Raises:
        ValueError: If an agent entry is malformed.
    """
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_DEFAULT_CONFIG, encoding="utf-8")
    doc = tomlkit.parse(path.read_text(encoding="utf-8")).unwrap()
    audio = _load_dataclass(AudioConfig, doc.get("audio", {}))
    behavior = _load_dataclass(BehaviorConfig, doc.get("behavior", {}))
    if behavior.talk not in ("off", "auto", "always"):
        behavior.talk = "auto"
    keys = _load_dataclass(KeysConfig, doc.get("keys", {}))
    voice = _load_dataclass(VoiceConfig, doc.get("voice", {}))
    sessions = _load_dataclass(SessionsConfig, doc.get("sessions", {}))
    wrap_up = str(doc.get("wrap_up", {}).get("instructions", DEFAULT_WRAP_UP_INSTRUCTIONS))
    agents = [_parse_agent(a) for a in doc.get("agents", [])]
    return Config(
        audio=audio,
        behavior=behavior,
        keys=keys,
        voice=voice,
        sessions=sessions,
        wrap_up_instructions=wrap_up,
        agents=agents,
        path=path,
    )


def _load_dataclass[D](cls: type[D], raw: dict[str, Any]) -> D:
    """Build a flat settings dataclass from a TOML table, converting to the defaults' types."""
    defaults = cls()
    values = {
        f.name: type(getattr(defaults, f.name))(raw[f.name])
        for f in fields(cls)  # type: ignore[arg-type]
        if f.name in raw
    }
    return cls(**values)


def _section(doc: tomlkit.TOMLDocument, name: str) -> Table:
    section = doc.get(name)
    if not isinstance(section, Table):
        section = tomlkit.table()
        doc[name] = section
    return section


def save_section(config: Config, name: str, values: dict[str, Any]) -> None:
    """Write keys of one section back, keeping comments and the rest of the file.

    Args:
        config: Settings (gives the file).
        name: Section name, e.g. ``audio``.
        values: Keys and values to write.
    """
    doc = tomlkit.parse(config.path.read_text(encoding="utf-8"))
    section = _section(doc, name)
    for key, value in values.items():
        section[key] = value
    config.path.write_text(tomlkit.dumps(doc), encoding="utf-8")


def remember_dir(config: Config, path: str) -> None:
    """Put ``path`` first in the recently used working directories and persist the list.

    Args:
        config: Settings to update.
        path: Working directory.
    """
    recent = [path, *(r for r in config.sessions.recent if r != path)][:_RECENT_DIRS_MAX]
    config.sessions.recent = recent
    save_section(config, "sessions", {"recent": recent})
