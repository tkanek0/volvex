"""The agent's voice and the audio route as the application uses them: engine loading,
device choice, state."""

from __future__ import annotations

import threading
import traceback
from collections.abc import Callable
from typing import Any

from volvex.audio.capture import find_microphone
from volvex.audio.router import AudioRouter
from volvex.config import Config, save_section
from volvex.voice.speaker import Speaker
from volvex.voice.voicevox import VoicevoxEngine, is_installed

_VIRTUAL_MIC_HINTS = ("CABLE Input", "BlackHole")
TEST_TEXT = "こんにちは。ボルベックスの音声テストです。"


def is_virtual(name: str) -> bool:
    """Whether a device name looks like either end of a virtual audio cable."""
    return any(hint in name.casefold() for hint in ("vb-audio", "cable", "blackhole"))


def _find_speaker(name: str) -> Any:
    import soundcard as sc

    for speaker in sc.all_speakers():
        if name.casefold() in speaker.name.casefold():
            return speaker
    return None


class VoiceOutput:
    """Loads VOICEVOX in the background and keeps the audio route open: the microphone and
    the agent's voice go to the virtual microphone, the voice also to the monitor.

    Args:
        config: Settings (``config.voice`` is read on every use).
        emit: Receives ``voice`` events for the UI.
    """

    def __init__(self, config: Config, emit: Callable[[dict[str, Any]], None]) -> None:
        self._config = config
        self._emit = emit
        self._engine: VoicevoxEngine | None = None
        self._status = "missing"  # missing | loading | ready | error
        self._error = ""
        self._speaking = False
        self._queued = 0
        self._route_error = ""
        self._route_devices: dict[str, str] = {}
        self._route_key: dict[str, str] | None = None  # devices of the last (re)open
        self._stream_lost = False
        self.router = AudioRouter(on_error=self._on_stream_lost)
        self.router.monitor_delay = config.voice.monitor_delay / 1000
        self._speaker = Speaker(
            synthesize=self._synthesize,
            sink=self.router,
            readings=config.voice.readings,
            on_state=self._on_state,
            on_error=self._error_notice,
        )
        if is_installed(config.voice.home):
            self._status = "loading"
            threading.Thread(target=self._load, name="voicevox-load", daemon=True).start()
        threading.Thread(target=self.restart_route, name="route-start", daemon=True).start()

    # ---- state -------------------------------------------------------------------------

    def state(self) -> dict[str, Any]:
        """Current state for the UI."""
        voice = self._config.voice
        return {
            "type": "voice",
            "status": self._status,
            "error": self._error,
            "speaking": self._speaking,
            "queued": self._queued,
            "styles": (
                [{"id": s.id, "label": s.label} for s in self._engine.styles()]
                if self._engine
                else []
            ),
            "config": {
                "style_id": voice.style_id,
                "speed": voice.speed,
                "threads": voice.threads,
                "output": voice.output,
                "monitor": voice.monitor,
                "monitor_delay": voice.monitor_delay,
            },
            "credit": self.credit(),
            "route": {
                "open": self.router.running and not self._route_error,
                "error": self._route_error,
                "devices": self._route_devices,
            },
            "home": str(voice.home),
        }

    def credit(self) -> str:
        """Credit required by the VOICEVOX terms for the current voice."""
        if self._engine is None:
            return ""
        try:
            return f"VOICEVOX:{self._engine.style(self._config.voice.style_id).character}"
        except KeyError:
            return ""

    def is_active(self, at: float | None = None) -> bool:
        """Whether the agent's voice is playing (or just stopped) at ``at``."""
        return self._speaker.is_active(at)

    # ---- actions -----------------------------------------------------------------------

    def say(self, text: str) -> str | None:
        """Queue ``text``; returns why it cannot be spoken, or None."""
        problem = self._problem()
        if problem is None:
            self._speaker.say(text)
        return problem

    def stop(self) -> None:
        """Stop speaking and drop the queue."""
        self._speaker.stop()

    def restart_route(self) -> None:
        """(Re)open the audio route with the configured devices."""
        self._route_error = ""
        self._route_devices = {}
        self._route_key = None
        self._stream_lost = False
        try:
            devices = self._route_targets()
            self._route_key = _names(devices)
            if devices["output"] is None:
                self.router.close()
                self._route_failed(
                    "No virtual microphone (e.g. VB-CABLE 'CABLE Input') was found: the meeting "
                    "hears neither your microphone nor the agent."
                )
                return
            self.router.start(devices["output"], devices["mic"], devices["monitor"])
            self._route_devices = self._route_key
        except Exception as exc:  # noqa: BLE001 - surface to the UI
            self.router.close()
            self._route_failed(f"Could not open the audio route: {exc}")
            return
        self._emit(self.state())

    def refresh_route(self) -> None:
        """Reopen the audio route if one of its streams failed or it would open other devices.

        After a device is unplugged its stream may fail, or keep running on nothing while the
        default device moves to another one. A route that could not be opened is retried only
        once its devices change, so that refreshing does not repeat the same error.
        """
        try:
            key: dict[str, str] | None = _names(self._route_targets())
        except Exception:  # noqa: BLE001 - restart_route reports it
            key = None
        if self._stream_lost or key != self._route_key:
            self.restart_route()

    def close(self) -> None:
        """Close the audio route."""
        self._speaker.stop()
        self.router.close()

    def test(self) -> str | None:
        """Speak a sample on the user's own speaker only; returns a problem or None."""
        if self._engine is None:
            return self._problem()

        def run() -> None:
            try:
                voice = self._config.voice
                samples, rate = self._engine.synthesize(TEST_TEXT, voice.style_id, voice.speed)  # type: ignore[union-attr]
                self._monitor_device().play(samples, samplerate=rate)
            except Exception as exc:  # noqa: BLE001 - surface to the UI
                self._emit(
                    {"type": "notice", "level": "error", "text": f"Voice test failed: {exc}"}
                )

        threading.Thread(target=run, name="voice-test", daemon=True).start()
        return None

    def update(self, values: dict[str, Any]) -> None:
        """Change and persist voice settings; a device change reopens the audio route and a
        thread change rebuilds the synthesizer.

        Args:
            values: Any of style_id, speed, threads, output, monitor, monitor_delay.
        """
        voice = self._config.voice
        before = (voice.output, voice.monitor)
        threads = voice.threads
        if "style_id" in values:
            voice.style_id = int(values["style_id"])
        if "speed" in values:
            voice.speed = min(2.0, max(0.5, float(values["speed"])))
        if "threads" in values:
            voice.threads = max(0, int(values["threads"]))
        if "output" in values:
            voice.output = str(values["output"])
        if "monitor" in values:
            voice.monitor = bool(values["monitor"])
        if "monitor_delay" in values:
            voice.monitor_delay = min(1000, max(0, int(values["monitor_delay"])))
            self.router.monitor_delay = voice.monitor_delay / 1000
        keys = ("style_id", "speed", "threads", "output", "monitor", "monitor_delay")
        save_section(self._config, "voice", {key: getattr(voice, key) for key in keys})
        self._emit(self.state())
        if voice.threads != threads and self._engine is not None:
            self._engine.set_threads(voice.threads)
        if (voice.output, voice.monitor) != before:
            self.restart_route()

    # ---- internals ---------------------------------------------------------------------

    def _load(self) -> None:
        try:
            voice = self._config.voice
            self._engine = VoicevoxEngine(voice.home, voice.threads)
            self._status = "ready"
        except Exception as exc:  # noqa: BLE001 - surface to the UI, details to the log
            traceback.print_exc()
            self._status = "error"
            self._error = str(exc)
        self._emit(self.state())

    def _problem(self) -> str | None:
        if self._status == "missing":
            return "the voice is not set up (run `volvex install`)"
        if self._status == "loading":
            return "the voice is still loading"
        if self._status == "error":
            return "the voice failed to load"
        if not self.router.running:
            return "the virtual microphone (e.g. VB-CABLE 'CABLE Input') is not open"
        return None

    def _synthesize(self, text: str) -> tuple[Any, int]:
        assert self._engine is not None
        voice = self._config.voice
        return self._engine.synthesize(text, voice.style_id, voice.speed)

    def _virtual_mic(self) -> Any:
        name = self._config.voice.output
        if name:
            return _find_speaker(name)
        for hint in _VIRTUAL_MIC_HINTS:
            found = _find_speaker(hint)
            if found is not None:
                return found
        return None

    def _route_targets(self) -> dict[str, Any]:
        """The devices the route opens now: the virtual microphone, the microphone, the monitor."""
        output = self._virtual_mic()
        monitor = self._monitor_device() if self._config.voice.monitor else None
        if monitor is not None and output is not None and monitor.id == output.id:
            monitor = None
        mic = find_microphone(self._config.audio.mic or None) if output is not None else None
        return {"output": output, "mic": mic, "monitor": monitor}

    def _monitor_device(self) -> Any:
        """The user's own speaker: the one the meeting plays on (``[audio] speaker``)."""
        import soundcard as sc

        name = self._config.audio.speaker
        return (_find_speaker(name) if name else None) or sc.default_speaker()

    def _error_notice(self, message: str) -> None:
        self._emit({"type": "notice", "level": "error", "text": message})

    def _on_stream_lost(self, message: str) -> None:
        self._stream_lost = True
        self._route_failed(message)

    def _route_failed(self, message: str) -> None:
        self._route_error = message
        self._error_notice(message)
        self._emit(self.state())

    def _on_state(self, speaking: bool, queued: int) -> None:
        if (speaking, queued) != (self._speaking, self._queued):
            self._speaking, self._queued = speaking, queued
            self._emit({"type": "voice_activity", "speaking": speaking, "queued": queued})


def _names(devices: dict[str, Any]) -> dict[str, str]:
    return {role: str(device.name) for role, device in devices.items() if device is not None}
