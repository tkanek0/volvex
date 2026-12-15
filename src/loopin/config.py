"""User settings in ``~/.loopin/config.toml``.

Audio settings are global. Recording settings decide where meeting records go.
Agents are launch commands plus which agent they run, so that a wrapper command
works the same as plain ``claude``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

import tomlkit
from tomlkit.items import Table

AgentKind = Literal["claude", "codex"]

HOME_DIR = Path(os.environ.get("LOOPIN_HOME", Path.home() / ".loopin"))
CONFIG_PATH = HOME_DIR / "config.toml"

DEFAULT_ALIASES: dict[AgentKind, tuple[str, ...]] = {
    "claude": ("Claude", "クロード"),
    "codex": ("Codex", "コーデックス"),
}

DEFAULT_MINUTES_INSTRUCTIONS = """\
Write the minutes of this meeting in Markdown to {minutes_path}, in the language of the \
meeting. Base them on the whole transcript in {transcript_path} (read it again in full). \
Include: title and date, participants if identifiable, a short summary, decisions, action \
items (owner and due date when mentioned) and open questions. The transcript comes from \
speech recognition and contains errors: correct obvious misrecognitions from context, and \
never invent facts."""

_RECENT_ROOTS_MAX = 8

_DEFAULT_CONFIG = """\
# LoopIn settings. Edited by hand or from the app; comments are kept.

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

[voice]
# The agent's voice (VOICEVOX). Run `li voice-setup` once to download it.
# Using it requires a credit such as "VOICEVOX:四国めたん".
style_id = 2  # voice; pick it in the app (Settings)
speed = 1.0
# Substring of the virtual microphone the meeting hears ("" = find "CABLE Input" or
# "BlackHole"). Set the meeting app's microphone to its other end.
output = ""
# Also play the voice on your own speaker / headphones.
monitor = true
monitor_device = ""  # "" = default speaker
dir = ""  # "" = ~/.loopin/voicevox

[voice.readings]
# How words are read aloud.
Claude = "クロード"
Codex = "コーデックス"
AI = "エーアイ"
LoopIn = "ループイン"

[recording]
# Each meeting gets a folder <root>/<YYYY-MM-DD-HHMM>-<title>/ with its transcript and
# minutes. The agent runs in <root>, so its agent (Claude / Codex) asks once per root
# whether to trust the folder.
root = ""  # "" = ~/.loopin/sessions
# Roots chosen recently in the app (maintained by LoopIn).
recent = []

[minutes]
# Request sent to the agent when a meeting ends.
# Placeholders: {minutes_path}, {transcript_path}, {title}.
# instructions = "..."

# Agents a meeting can be started with.
# kind: "claude" or "codex"; decides which options LoopIn appends to the command.
# command: the launch command (a wrapper that passes its arguments on works too).
# aliases: names that, when heard in the meeting, hand the conversation to the agent.

[[agents]]
name = "Claude"
kind = "claude"
command = ["claude"]
aliases = ["Claude", "クロード"]

[[agents]]
name = "Codex"
kind = "codex"
command = ["codex"]
aliases = ["Codex", "コーデックス"]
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


DEFAULT_READINGS = {
    "Claude": "クロード",
    "Codex": "コーデックス",
    "AI": "エーアイ",
    "LoopIn": "ループイン",
}


@dataclass
class VoiceConfig:
    """The agent's voice.

    Attributes:
        style_id: VOICEVOX voice.
        speed: Speaking rate (1.0 = normal).
        output: Substring of the virtual microphone ("" = auto-detect).
        monitor: Also play on the user's speaker.
        monitor_device: Substring of that speaker ("" = default).
        dir: VOICEVOX files ("" = ``~/.loopin/voicevox``).
        readings: Word replacements applied before synthesis.
    """

    style_id: int = 2
    speed: float = 1.0
    output: str = ""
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
        root: Default root folder ("" = ``~/.loopin/sessions``).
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
        aliases: Names that hand the conversation to the agent when heard.
    """

    name: str
    kind: AgentKind
    command: tuple[str, ...]
    aliases: tuple[str, ...]


@dataclass
class Config:
    """All settings.

    Attributes:
        audio: Global audio settings.
        voice: The agent's voice.
        recording: Where meeting records go.
        minutes_instructions: Request sent to the agent when a meeting ends.
        agents: Agent presets.
        path: File the settings were read from.
    """

    audio: AudioConfig = field(default_factory=AudioConfig)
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
    agent_kind = cast("AgentKind", kind)
    aliases = raw.get("aliases")
    return AgentPreset(
        name=str(raw["name"]),
        kind=agent_kind,
        command=tuple(str(c) for c in command),
        aliases=tuple(str(a) for a in aliases) if aliases else DEFAULT_ALIASES[agent_kind],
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
    audio_raw = doc.get("audio", {})
    defaults = AudioConfig()
    audio = AudioConfig(
        speaker=str(audio_raw.get("speaker", defaults.speaker)),
        mic=str(audio_raw.get("mic", defaults.mic)),
        language=str(audio_raw.get("language", defaults.language)),
        mode=str(audio_raw.get("mode", defaults.mode)),
        min_silence=float(audio_raw.get("min_silence", defaults.min_silence)),
    )
    voice_raw = doc.get("voice", {})
    vd = VoiceConfig()
    voice = VoiceConfig(
        style_id=int(voice_raw.get("style_id", vd.style_id)),
        speed=float(voice_raw.get("speed", vd.speed)),
        output=str(voice_raw.get("output", vd.output)),
        monitor=bool(voice_raw.get("monitor", vd.monitor)),
        monitor_device=str(voice_raw.get("monitor_device", vd.monitor_device)),
        dir=str(voice_raw.get("dir", vd.dir)),
        readings={str(k): str(v) for k, v in voice_raw.get("readings", vd.readings).items()},
    )
    recording_raw = doc.get("recording", {})
    recording = RecordingConfig(
        root=str(recording_raw.get("root", "")),
        recent=[str(r) for r in recording_raw.get("recent", [])],
    )
    minutes = str(doc.get("minutes", {}).get("instructions", DEFAULT_MINUTES_INSTRUCTIONS))
    agents = [_parse_agent(a) for a in doc.get("agents", [])]
    return Config(
        audio=audio,
        voice=voice,
        recording=recording,
        minutes_instructions=minutes,
        agents=agents,
        path=path,
    )


def _section(doc: tomlkit.TOMLDocument, name: str) -> Table:
    section = doc.get(name)
    if not isinstance(section, Table):
        section = tomlkit.table()
        doc[name] = section
    return section


def save_audio(config: Config) -> None:
    """Write the audio section back, keeping comments and the rest of the file.

    Args:
        config: Settings whose ``audio`` should be persisted.
    """
    doc = tomlkit.parse(config.path.read_text(encoding="utf-8"))
    section = _section(doc, "audio")
    for key, value in vars(config.audio).items():
        section[key] = value
    config.path.write_text(tomlkit.dumps(doc), encoding="utf-8")


def save_voice(config: Config) -> None:
    """Write the voice settings chosen in the app back (readings are edited by hand).

    Args:
        config: Settings whose ``voice`` should be persisted.
    """
    doc = tomlkit.parse(config.path.read_text(encoding="utf-8"))
    section = _section(doc, "voice")
    for key in ("style_id", "speed", "output", "monitor", "monitor_device"):
        section[key] = getattr(config.voice, key)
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
