"""User settings in ``~/.volvex/config.toml``.

Audio settings are global. Recording settings decide where meeting records go.
Agents are launch commands plus which agent they run, so that a wrapper command
works the same as plain ``claude``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, Literal, TypeVar, cast

import tomlkit
from tomlkit.items import Table

AgentKind = Literal["claude", "codex"]

HOME_DIR = Path(os.environ.get("VOLVEX_HOME", Path.home() / ".volvex"))
CONFIG_PATH = HOME_DIR / "config.toml"

DEFAULT_MINUTES_INSTRUCTIONS = """\
Write the minutes of this meeting in Markdown to {minutes_path}, in the language of the \
meeting. Base them on the whole transcript in {transcript_path} (read it again in full). \
Include: title and date, participants if identifiable, a short summary, decisions, action \
items (owner and due date when mentioned) and open questions. The transcript comes from \
speech recognition and contains errors: correct obvious misrecognitions from context, and \
never invent facts."""

_RECENT_ROOTS_MAX = 8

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
listen_after = 20
# Sending triggers. A triggered send waits until nobody has spoken for pause_seconds.
# keyword: send when one of keywords is heard (English words match whole words only).
keyword = true
keywords = ["AI", "Claude", "クロード", "Codex", "コーデックス", "ChatGPT", "チャットGPT"]
# periodic: also send undelivered utterances every periodic_seconds, for context.
periodic = true
periodic_seconds = 180
pause_seconds = 1.5

[keys]
# Shortcuts in the Volvex window. "Mod" is Ctrl on Windows / Linux and Cmd on macOS.
send = "Mod+Enter"  # Send: enter Talk and send the latest utterances now
stop = "Mod+."      # stop the agent's voice

[voice]
# The agent's voice (VOICEVOX). Run `volvex voice-setup` once to download it.
# Using it requires a credit such as "VOICEVOX:四国めたん".
style_id = 2  # voice; pick it in the app (Settings)
speed = 1.0
# Substring of the virtual microphone the meeting hears ("" = find "CABLE Input" or
# "BlackHole"). Set the meeting app's microphone to its other end.
output = ""
# Send your microphone to the meeting through the virtual microphone (false = muted).
mic_to_meeting = true
# Also play the voice on your own speaker / headphones.
monitor = true
monitor_device = ""  # "" = default speaker
dir = ""  # "" = ~/.volvex/voicevox

[voice.readings]
# How words are read aloud.
Claude = "クロード"
Codex = "コーデックス"
AI = "エーアイ"
Volvex = "ボルベックス"

[recording]
# Each meeting gets a folder <root>/<YYYY-MM-DD-HHMM>-<title>/ with its transcript and
# minutes. The agent runs in <root>, so its agent (Claude / Codex) asks once per root
# whether to trust the folder.
root = ""  # "" = ~/.volvex/sessions
# Roots chosen recently in the app (maintained by Volvex).
recent = []

[minutes]
# Request sent to the agent when a meeting ends.
# Placeholders: {minutes_path}, {transcript_path}, {title}.
# instructions = "..."

# Agents a meeting can be started with.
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
        speaker: Substring of the speaker captured via loopback ("" = default).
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
    listen_after: int = 20
    keyword: bool = True
    keywords: list[str] = field(default_factory=lambda: list(DEFAULT_KEYWORDS))
    periodic: bool = True
    periodic_seconds: int = 180
    pause_seconds: float = 1.5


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
        output: Substring of the virtual microphone ("" = auto-detect).
        mic_to_meeting: Mix the user's microphone into the virtual microphone.
        monitor: Also play on the user's speaker.
        monitor_device: Substring of that speaker ("" = default).
        dir: VOICEVOX files ("" = ``~/.volvex/voicevox``).
        readings: Word replacements applied before synthesis.
    """

    style_id: int = 2
    speed: float = 1.0
    output: str = ""
    mic_to_meeting: bool = True
    monitor: bool = True
    monitor_device: str = ""
    dir: str = ""
    readings: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_READINGS))

    @property
    def home(self) -> Path:
        """Resolved VOICEVOX folder."""
        return expand(self.dir) if self.dir else HOME_DIR / "voicevox"


@dataclass
class RecordingConfig:
    """Where meeting records go.

    Attributes:
        root: Default root folder ("" = ``~/.volvex/sessions``).
        recent: Roots chosen recently, newest first.
    """

    root: str = ""
    recent: list[str] = field(default_factory=list)

    @property
    def default_root(self) -> Path:
        """Resolved default root."""
        return expand(self.root) if self.root else HOME_DIR / "sessions"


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
        recording: Where meeting records go.
        minutes_instructions: Request sent to the agent when a meeting ends.
        agents: Agent presets.
        path: File the settings were read from.
    """

    audio: AudioConfig = field(default_factory=AudioConfig)
    behavior: BehaviorConfig = field(default_factory=BehaviorConfig)
    keys: KeysConfig = field(default_factory=KeysConfig)
    voice: VoiceConfig = field(default_factory=VoiceConfig)
    recording: RecordingConfig = field(default_factory=RecordingConfig)
    minutes_instructions: str = DEFAULT_MINUTES_INSTRUCTIONS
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
    recording = _load_dataclass(RecordingConfig, doc.get("recording", {}))
    minutes = str(doc.get("minutes", {}).get("instructions", DEFAULT_MINUTES_INSTRUCTIONS))
    agents = [_parse_agent(a) for a in doc.get("agents", [])]
    return Config(
        audio=audio,
        behavior=behavior,
        keys=keys,
        voice=voice,
        recording=recording,
        minutes_instructions=minutes,
        agents=agents,
        path=path,
    )


_D = TypeVar("_D")


def _load_dataclass(cls: type[_D], raw: dict[str, Any]) -> _D:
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


def remember_root(config: Config, root: str) -> None:
    """Put ``root`` first in the recently used roots and persist the list.

    Args:
        config: Settings to update.
        root: Root folder as entered by the user.
    """
    recent = [root, *(r for r in config.recording.recent if r != root)][:_RECENT_ROOTS_MAX]
    config.recording.recent = recent
    doc = tomlkit.parse(config.path.read_text(encoding="utf-8"))
    _section(doc, "recording")["recent"] = recent
    config.path.write_text(tomlkit.dumps(doc), encoding="utf-8")
