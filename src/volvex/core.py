"""Application core: ties settings, listening and meetings together.

The core knows nothing about the UI transport; it reports changes through ``emit``
(called from background threads) and is driven through plain method calls.
"""

from __future__ import annotations

import threading
import traceback
from dataclasses import asdict
from typing import TYPE_CHECKING, Any, Literal

from volvex.config import AudioConfig, Config, save_section
from volvex.meeting import Event, MeetingManager
from volvex.voice.output import VoiceOutput, is_virtual

if TYPE_CHECKING:
    from volvex.audio import AudioSource
    from volvex.transcribe.cohere_local import CohereLocalTranscriber
    from volvex.vad import VadConfig

ListenStatus = Literal["off", "loading", "on", "stopping"]


class Volvex:
    """The running application.

    Listening runs only while a meeting is live: starting a meeting starts it and
    ending a meeting stops it (after the last utterances are transcribed).

    Args:
        config: Loaded settings.
        emit: Receives events for the UI; may be called from any thread.
    """

    def __init__(self, config: Config, emit: Any) -> None:
        self.config = config
        self._emit = emit
        self.meetings = MeetingManager(config, emit)
        self.voice = VoiceOutput(config, emit)
        self.meetings.voice = self.voice
        self.meetings.quiet_since = self._quiet_since
        self._transcriber: CohereLocalTranscriber | None = None
        self._listener: Any = None  # volvex.pipeline.Listener, imported lazily
        self._listen_status: ListenStatus = "off"
        self._lock = threading.Lock()

    # ---- snapshot ----------------------------------------------------------------------

    def snapshot(self) -> Event:
        """Full state for a client that just connected."""
        meetings = self.meetings.meetings()
        return {
            "type": "snapshot",
            "audio": asdict(self.config.audio),
            "behavior": asdict(self.config.behavior),
            "keys": asdict(self.config.keys),
            "agents": [
                {"name": a.name, "kind": a.kind, "command": list(a.command)}
                for a in self.config.agents
            ],
            "recording": {
                "defaultRoot": str(self.config.recording.default_root),
                "recent": self.config.recording.recent,
            },
            "configPath": str(self.config.path),
            "meetings": [m.info() for m in meetings],
            "currentId": self.meetings.current_id,
            "listen": self._listen_status,
            "voice": self.voice.state(),
            "transcripts": {m.id: [e.to_dict() for e in m.log.recent(2000)] for m in meetings},
        }

    # ---- meetings ----------------------------------------------------------------------

    def start_meeting(self, title: str, root: str, agent: str, cols: int, rows: int) -> None:
        """Start a meeting, its agent, and listening.

        Args:
            title: Meeting title.
            root: Root folder for the record ("" = default).
            agent: Agent preset name.
            cols: Initial terminal width.
            rows: Initial terminal height.
        """
        try:
            self.meetings.start(title, root, agent, cols, rows)
        except Exception as exc:  # noqa: BLE001 - surface to the UI
            self._notice("error", f"Could not start the meeting: {exc}")
            return
        self._emit({"type": "recording", "recording": self._recording()})
        self.set_listening(True)

    def end_meeting(self, write_minutes: bool) -> None:
        """Stop listening, transcribe what is left, then end the meeting.

        Args:
            write_minutes: Ask the agent to write minutes before it exits.
        """
        if self.meetings.current is None:
            return
        self.meetings.mark_ending()

        def finish() -> None:
            listener = self._listener
            if listener is not None:
                self._set_status("stopping")
                listener.stop(drain=True)
                listener.join()
            self._set_status("off")
            self.meetings.end(write_minutes)

        threading.Thread(target=finish, name="end-meeting", daemon=True).start()

    # ---- listening ---------------------------------------------------------------------

    def set_listening(self, on: bool) -> None:
        """Pause or resume listening within the live meeting.

        Args:
            on: Desired state.
        """
        with self._lock:
            if on and self._listen_status == "off":
                current = self.meetings.current
                if current is None or current.state != "live":
                    self._notice("error", "Start a meeting first.")
                    return
                self._set_status("loading")
                threading.Thread(target=self._start_listening, daemon=True).start()
            elif not on and self._listen_status == "on":
                self._set_status("stopping")
                listener = self._listener
                threading.Thread(target=self._stop_listening, args=(listener,), daemon=True).start()

    def _start_listening(self) -> None:
        try:
            from volvex.pipeline import Listener

            self._capture_settings()  # fail fast on a missing device, before the model loads
            if self._transcriber is None:
                self._notice("info", "Loading the transcription model (first time takes ~1 min)...")
                self._transcriber = _load_transcriber(self.config.audio)
            # Settings may have changed while the model was loading.
            self._apply_transcript_options()
            sources, vad_config = self._capture_settings()
            listener = Listener(
                self._transcriber,
                on_utterance=self.meetings.on_utterance,
                on_error=lambda message: self._notice("error", message),
                vad_config=vad_config,
                # The agent's voice comes back through the speaker loopback ("others").
                mute=lambda label, at: label == "others" and self.voice.is_active(at),
            )
            listener.start(sources)
            self._listener = listener
            self._notice_sources(sources)
            self._set_status("on")
            listener.join()  # returns when capture fails or after stop
            with self._lock:
                if self._listen_status == "on":  # stopped by an error, not by the user
                    self._set_status("off")
        except Exception:  # noqa: BLE001 - surface to the UI
            self._notice("error", f"Could not start listening:\n{traceback.format_exc()}")
            self._set_status("off")

    def _quiet_since(self) -> float | None:
        listener = self._listener
        return listener.quiet_since() if listener is not None and listener.running else 0.0

    def _capture_settings(self) -> tuple[list[AudioSource], VadConfig]:
        from volvex.audio import SoundcardSource, find_loopback, find_microphone
        from volvex.vad import VadConfig

        audio = self.config.audio
        sources: list[AudioSource] = [
            SoundcardSource(find_loopback(audio.speaker or None), label="others"),
            SoundcardSource(find_microphone(audio.mic or None), label="me"),
        ]
        return sources, VadConfig(min_silence_s=audio.min_silence)

    def _notice_sources(self, sources: list[AudioSource]) -> None:
        names = ", ".join(f"{s.label} <- {getattr(s, 'device_name', '?')}" for s in sources)
        self._notice("info", f"Listening: {names}")

    def _apply_transcript_options(self) -> None:
        if self._transcriber is not None:
            audio = self.config.audio
            self._transcriber.set_options(*_transcript_options(audio))

    def _restart_capture(self) -> None:
        listener = self._listener
        if listener is None or self._listen_status != "on":
            return  # picked up when listening starts
        try:
            sources, vad_config = self._capture_settings()
        except Exception as exc:  # noqa: BLE001 - keep the current capture running
            self._notice("error", f"Kept the previous devices: {exc}")
            return
        listener.replace_sources(sources, vad_config)
        self._notice_sources(sources)

    def _stop_listening(self, listener: Any) -> None:
        if listener is not None:
            listener.stop(drain=True)
            listener.join()
        self._set_status("off")

    def _set_status(self, status: ListenStatus) -> None:
        self._listen_status = status
        self._emit({"type": "listen", "status": status})

    # ---- settings ----------------------------------------------------------------------

    def set_audio(self, values: dict[str, Any]) -> None:
        """Update, persist and apply audio settings, also while listening.

        Language and mode apply from the next utterance; a device or pause change
        restarts capture (a short gap) without interrupting transcription.

        Args:
            values: Keys of ``AudioConfig`` to change.
        """
        before = asdict(self.config.audio)
        current = {**before, **{k: v for k, v in values.items() if k in before}}
        current["min_silence"] = min(3.0, max(0.2, float(current["min_silence"])))
        self.config.audio = AudioConfig(**current)
        save_section(self.config, "audio", current)
        self._emit({"type": "audio", "audio": current})
        changed = {k for k in current if current[k] != before[k]}
        if changed & {"language", "mode"}:
            self._apply_transcript_options()
        if "mic" in changed:
            threading.Thread(
                target=self.voice.restart_route, name="restart-route", daemon=True
            ).start()
        if changed & {"speaker", "mic", "min_silence"}:
            threading.Thread(
                target=self._restart_capture, name="restart-capture", daemon=True
            ).start()

    def set_keys(self, values: dict[str, Any]) -> None:
        """Change and persist window shortcuts.

        Args:
            values: Keys of ``KeysConfig`` to change (e.g. ``{"send": "Mod+Enter"}``).
        """
        keys = self.config.keys
        changed = {k: str(v) for k, v in values.items() if k in asdict(keys)}
        for key, value in changed.items():
            setattr(keys, key, value)
        save_section(self.config, "keys", changed)
        self._emit({"type": "keys", "keys": asdict(keys)})

    def devices(self) -> Event:
        """Available speakers and microphones, the defaults, and problems in the audio route."""
        from volvex.audio.capture import list_devices

        found = list_devices()
        defaults = {
            kind: next((name[2:] for name in names if name.startswith("*")), "")
            for kind, names in found.items()
        }
        return {
            "type": "devices",
            "speakers": [name[2:] for name in found["speakers"]],
            "microphones": [name[2:] for name in found["microphones"]],
            "defaults": defaults,
            "warnings": self._route_warnings(defaults["speakers"], defaults["microphones"]),
        }

    def levels(self) -> Event:
        """Peak levels since the last call, for the meters in Settings, and route glitches."""
        listener = self._listener
        heard = listener.levels() if listener is not None and self._listen_status == "on" else {}
        return {
            "type": "levels",
            **self.voice.router.levels(),
            "meeting": heard.get("others"),
            **self.voice.router.stats,
        }

    def _route_warnings(self, default_speaker: str, default_mic: str) -> list[str]:
        audio, voice = self.config.audio, self.config.voice
        meeting_audio = audio.speaker or default_speaker
        mic = audio.mic or default_mic
        warnings = []
        if is_virtual(default_speaker):
            warnings.append(
                f"The Windows default speaker is '{default_speaker}': meeting sound would go "
                "back into the meeting. Make your headphones the default output."
            )
        if is_virtual(meeting_audio):
            warnings.append(
                f"Meeting audio is '{meeting_audio}': the transcript would hear you and the "
                "agent instead of the meeting. Choose the speaker the meeting plays on."
            )
        if is_virtual(mic):
            warnings.append(
                f"Microphone is '{mic}', the other end of the virtual microphone. Choose your "
                "real microphone."
            )
        if voice.monitor and voice.monitor_device and is_virtual(voice.monitor_device):
            warnings.append("Monitor is a virtual device: choose your headphones.")
        return warnings

    def shutdown(self) -> None:
        """Stop listening and close every meeting."""
        if self._listener is not None:
            self._listener.stop(drain=False)
        self.meetings.shutdown()
        self.voice.close()

    # ---- helpers -----------------------------------------------------------------------

    def _recording(self) -> dict[str, Any]:
        return {
            "defaultRoot": str(self.config.recording.default_root),
            "recent": self.config.recording.recent,
        }

    def _notice(self, level: str, text: str) -> None:
        self._emit({"type": "notice", "level": level, "text": text})


def _transcript_options(audio: AudioConfig) -> tuple[str | None, Literal["clean", "verbatim"]]:
    language = None if audio.language == "auto" else audio.language
    mode: Literal["clean", "verbatim"] = "verbatim" if audio.mode == "verbatim" else "clean"
    return language, mode


def _load_transcriber(audio: AudioConfig) -> CohereLocalTranscriber:
    from volvex.transcribe.cohere_local import CohereLocalTranscriber

    language, mode = _transcript_options(audio)
    return CohereLocalTranscriber(language=language, mode=mode)
