"""Application core: ties settings, listening and sessions together.

The core knows nothing about the UI transport; it reports changes through ``emit``
(called from background threads) and is driven through plain method calls.
"""

from __future__ import annotations

import threading
import traceback
from dataclasses import asdict
from typing import TYPE_CHECKING, Any, Literal

from volvex.audio.capture import DeviceNotFoundError
from volvex.config import AudioConfig, Config, save_section
from volvex.sessions import Event, SessionManager
from volvex.voice.output import VoiceOutput, is_virtual
from volvex.workdirs import known_dirs, list_dir

if TYPE_CHECKING:
    from volvex.audio import AudioSource
    from volvex.transcribe.cohere_local import CohereLocalTranscriber
    from volvex.vad import VadConfig

ListenStatus = Literal["off", "loading", "on", "stopping"]


_TRANSCRIPT_SENT = 2000
"""Most utterances of a session sent to the UI when it opens the session."""


class Volvex:
    """The running application.

    Listening runs only while a session is live: starting a session starts it and
    ending a session stops it (after the last utterances are transcribed).

    Args:
        config: Loaded settings.
        emit: Receives events for the UI; may be called from any thread.
    """

    def __init__(self, config: Config, emit: Any) -> None:
        self.config = config
        self._emit = emit
        self.sessions = SessionManager(config, emit)
        self.voice = VoiceOutput(config, emit)
        self.sessions.voice = self.voice
        self.sessions.quiet_since = self._quiet_since
        self.sessions.on_closed = lambda: self.set_listening(False)
        self._transcriber: CohereLocalTranscriber | None = None
        self._listener: Any = None  # volvex.pipeline.Listener, imported lazily
        self._listen_status: ListenStatus = "off"
        self._listen_gen = 0  # bumped on every start and stop: a stale start gives up
        self._lock = threading.Lock()
        self._load_lock = threading.Lock()

    # ---- snapshot ----------------------------------------------------------------------

    def snapshot(self) -> Event:
        """Full state for a client that just connected."""
        sessions = self.sessions.sessions()
        return {
            "type": "snapshot",
            "audio": asdict(self.config.audio),
            "behavior": asdict(self.config.behavior),
            "keys": asdict(self.config.keys),
            "agents": [
                {"name": a.name, "kind": a.kind, "command": list(a.command)}
                for a in self.config.agents
            ],
            "configPath": str(self.config.path),
            "sessions": [m.info() for m in sessions],
            "currentId": self.sessions.current_id,
            "listen": self._listen_status,
            "voice": self.voice.state(),
        }

    def transcript(self, session_id: str) -> Event:
        """A session's transcript, for a client that opens the session.

        Args:
            session_id: Session to read.

        Returns:
            The ``transcript`` event (no utterances for an unknown session).
        """
        session = self.sessions.get(session_id)
        entries = session.log.recent(_TRANSCRIPT_SENT) if session is not None else []
        return {
            "type": "transcript",
            "id": session_id,
            "utterances": [e.to_dict() for e in entries],
        }

    # ---- sessions ----------------------------------------------------------------------

    def start_session(self, title: str, workdir: str, agent: str, cols: int, rows: int) -> None:
        """Start a session, its agent, and listening.

        Args:
            title: Session title.
            workdir: The agent's working directory.
            agent: Agent preset name.
            cols: Initial terminal width.
            rows: Initial terminal height.
        """
        try:
            self.sessions.start(title, workdir, agent, cols, rows)
        except Exception as exc:  # noqa: BLE001 - surface to the UI
            self._notice("error", f"Could not start the session: {exc}")
            return
        self.set_listening(True)

    def resume_session(self, session_id: str, cols: int, rows: int) -> None:
        """Resume an ended session, its agent's conversation, and listening.

        Args:
            session_id: Session to resume.
            cols: Initial terminal width.
            rows: Initial terminal height.
        """
        try:
            self.sessions.resume(session_id, cols, rows)
        except Exception as exc:  # noqa: BLE001 - surface to the UI
            self._notice("error", f"Could not resume the session: {exc}")
            return
        self.set_listening(True)

    def end_session(self, wrap_up: bool) -> None:
        """End the session: with a wrap-up, listening goes on until the session closes.

        Without, stop listening and transcribe what is left first.

        Args:
            wrap_up: Ask the agent to wrap up with the user before the session closes.
        """
        current = self.sessions.current
        if current is None:
            return
        if wrap_up and current.agent is not None and current.agent.state == "running":
            self.sessions.end(True)  # listening goes on through the wrap-up
            return
        self.sessions.mark_ending()

        def finish() -> None:
            with self._lock:
                self._listen_gen += 1  # a start still loading the model gives up
                listener = self._listener
            if listener is not None:
                self._set_status("stopping")
                listener.stop(drain=True)
                listener.join()
            self._set_status("off")
            self.sessions.end(wrap_up)

        threading.Thread(target=finish, name="end-session", daemon=True).start()

    # ---- listening ---------------------------------------------------------------------

    def set_listening(self, on: bool) -> None:
        """Pause or resume listening within the live session (or its wrap-up).

        Args:
            on: Desired state.
        """
        with self._lock:
            if on and self._listen_status == "off":
                current = self.sessions.current
                if current is None or not (current.state == "live" or current.wrap == "wrapping"):
                    self._notice("error", "Start a session first.")
                    return
                self._listen_gen += 1
                self._set_status("loading")
                threading.Thread(
                    target=self._start_listening, args=(self._listen_gen,), daemon=True
                ).start()
            elif not on and self._listen_status == "loading":
                self._listen_gen += 1
                self._set_status("off")
            elif not on and self._listen_status == "on":
                self._listen_gen += 1
                self._set_status("stopping")
                listener = self._listener
                threading.Thread(target=self._stop_listening, args=(listener,), daemon=True).start()

    def _start_listening(self, gen: int) -> None:
        """Load the model and start the listener, unless listening was stopped meanwhile.

        Args:
            gen: ``_listen_gen`` when this start was requested.
        """
        try:
            from volvex.pipeline import Listener

            self._capture_settings()  # fail fast on a missing device, before the model loads
            with self._load_lock:
                if self._transcriber is None:
                    self._notice(
                        "info", "Loading the transcription model (first time takes ~1 min)..."
                    )
                    self._transcriber = _load_transcriber(self.config.audio)
            # Settings may have changed while the model was loading.
            self._apply_transcript_options()
            sources, vad_config = self._capture_settings()
            listener = Listener(
                self._transcriber,
                on_utterance=self.sessions.on_utterance,
                on_error=lambda message: self._notice("error", message),
                vad_config=vad_config,
                # The agent's voice comes back through the speaker loopback ("others").
                mute=lambda label, at: label == "others" and self.voice.is_active(at),
            )
            with self._lock:
                if gen != self._listen_gen:
                    return  # stopped, or the session ended, while the model loaded
                listener.start(sources)
                self._listener = listener
                self._set_status("on")
            self._notice_sources(sources)
            listener.join()  # returns when capture fails or after stop
            with self._lock:
                if gen == self._listen_gen:  # stopped by an error, not by the user
                    self._set_status("off")
        except DeviceNotFoundError as exc:
            self._start_failed(gen, f"{exc} Choose another in Settings → Audio.")
        except Exception as exc:  # noqa: BLE001 - surface to the UI, details to the log
            traceback.print_exc()
            self._start_failed(gen, str(exc))

    def _start_failed(self, gen: int, reason: str) -> None:
        self._notice("error", f"Could not start listening: {reason}")
        with self._lock:
            if gen == self._listen_gen:
                self._set_status("off")

    def _quiet_since(self) -> float | None:
        listener = self._listener
        return listener.quiet_since() if listener is not None and listener.running else 0.0

    def _capture_settings(self) -> tuple[list[AudioSource], VadConfig]:
        from volvex.audio import SoundcardSource, find_microphone, loopback_source
        from volvex.vad import VadConfig

        audio = self.config.audio
        sources: list[AudioSource] = [
            loopback_source(audio.speaker or None),
            SoundcardSource(find_microphone(audio.mic or None), label="me"),
        ]
        return sources, VadConfig(min_silence_s=audio.min_silence)

    def _notice_sources(self, sources: list[AudioSource]) -> None:
        lines = "\n".join(f"{s.label} -> {getattr(s, 'device_name', '?')}" for s in sources)
        self._notice("info", f"Listening:\n{lines}")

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
        if changed & {"mic", "speaker"}:  # the monitor plays on the speaker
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
        """Available speakers and microphones, the defaults, and problems in the audio route.

        The audio route is reopened first if it failed or its devices changed, so that
        refreshing the list after a device comes or goes brings it back.
        """
        from volvex.audio.capture import list_devices

        self.voice.refresh_route()
        found = list_devices()
        defaults = {
            kind: next((name[2:] for name in names if name.startswith("*")), "")
            for kind, names in found.items()
        }
        names = {kind: [name[2:] for name in found[kind]] for kind in found}
        return {
            "type": "devices",
            "speakers": [name for name in names["speakers"] if not is_virtual(name)],
            "microphones": [name for name in names["microphones"] if not is_virtual(name)],
            "virtual": [name for name in names["speakers"] if is_virtual(name)],
            "defaults": defaults,
            "warnings": self._route_warnings(defaults, names),
        }

    def dirs(self, path: str) -> Event:
        """Folders for choosing a session's working directory.

        Args:
            path: Folder to list ("" = the starting points, plus the known folders).
        """
        try:
            listing = list_dir(path)
        except OSError as exc:
            return {"type": "dirs", "path": path, "error": str(exc)}
        known = known_dirs(self.config.sessions.recent) if not path else None
        return {"type": "dirs", **listing, "known": known}

    def levels(self) -> Event:
        """Peak levels since the last call, for the meters in Settings, and route glitches."""
        listener = self._listener
        heard = listener.levels() if listener is not None and self._listen_status == "on" else {}
        return {
            "type": "levels",
            **self.voice.router.levels(),
            "others": heard.get("others"),
            **self.voice.router.stats,
        }

    def _route_warnings(self, defaults: dict[str, str], names: dict[str, list[str]]) -> list[str]:
        audio = self.config.audio
        speaker = audio.speaker or defaults["speakers"]
        mic = audio.mic or defaults["microphones"]
        warnings = [
            f"{label} “{chosen}” is not connected."
            for label, chosen, found in (
                ("Others' voice:", audio.speaker, names["speakers"]),
                ("Your voice:", audio.mic, names["microphones"]),
            )
            if chosen and not any(chosen.lower() in name.lower() for name in found)
        ]
        if is_virtual(speaker):
            warnings.append(f"Others' voice is a virtual device ({speaker}). Choose your speaker.")
        if is_virtual(mic):
            warnings.append(f"Your voice is a virtual device ({mic}). Choose your microphone.")
        return warnings

    def shutdown(self) -> None:
        """Stop listening and close every session."""
        if self._listener is not None:
            self._listener.stop(drain=False)
        self.sessions.shutdown()
        self.voice.close()

    # ---- helpers -----------------------------------------------------------------------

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
