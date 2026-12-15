"""The agent's voice as the application uses it: engine loading, device choice, state."""

from __future__ import annotations

import threading
import traceback
from collections.abc import Callable
from typing import Any

from volvex.config import Config, save_section
from volvex.voice.speaker import Speaker
from volvex.voice.voicevox import VoicevoxEngine, is_installed

_VIRTUAL_MIC_HINTS = ("CABLE Input", "BlackHole")
TEST_TEXT = "こんにちは。ボルベックスの音声テストです。"


def _find_speaker(name: str) -> Any:
    import soundcard as sc

    for speaker in sc.all_speakers():
        if name.casefold() in speaker.name.casefold():
            return speaker
    return None


class VoiceOutput:
    """Loads VOICEVOX in the background and speaks through the configured devices.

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
        self._speaker = Speaker(
            synthesize=self._synthesize,
            outputs=self._devices,
            readings=config.voice.readings,
            on_state=self._on_state,
            on_error=lambda message: self._emit(
                {"type": "notice", "level": "error", "text": message}
            ),
        )
        if is_installed(config.voice.home):
            self._status = "loading"
            threading.Thread(target=self._load, name="voicevox-load", daemon=True).start()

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
                "output": voice.output,
                "monitor": voice.monitor,
                "monitor_device": voice.monitor_device,
            },
            "credit": self.credit(),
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
        """Change and persist voice settings.

        Args:
            values: Any of style_id, speed, output, monitor, monitor_device.
        """
        voice = self._config.voice
        if "style_id" in values:
            voice.style_id = int(values["style_id"])
        if "speed" in values:
            voice.speed = min(2.0, max(0.5, float(values["speed"])))
        for key in ("output", "monitor_device"):
            if key in values:
                setattr(voice, key, str(values[key]))
        if "monitor" in values:
            voice.monitor = bool(values["monitor"])
        keys = ("style_id", "speed", "output", "monitor", "monitor_device")
        save_section(self._config, "voice", {key: getattr(voice, key) for key in keys})
        self._emit(self.state())

    # ---- internals ---------------------------------------------------------------------

    def _load(self) -> None:
        try:
            self._engine = VoicevoxEngine(self._config.voice.home)
            self._status = "ready"
        except Exception:  # noqa: BLE001 - surface to the UI
            self._status = "error"
            self._error = traceback.format_exc(limit=2)
        self._emit(self.state())

    def _problem(self) -> str | None:
        if self._status == "missing":
            return "the voice is not set up (run `volvex voice-setup`)"
        if self._status == "loading":
            return "the voice is still loading"
        if self._status == "error":
            return "the voice failed to load"
        if self._virtual_mic() is None:
            return "no virtual microphone (e.g. VB-CABLE 'CABLE Input') was found"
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

    def _monitor_device(self) -> Any:
        import soundcard as sc

        name = self._config.voice.monitor_device
        return (_find_speaker(name) if name else None) or sc.default_speaker()

    def _devices(self) -> list[Any]:
        mic = self._virtual_mic()
        devices = [mic] if mic is not None else []
        if self._config.voice.monitor:
            monitor = self._monitor_device()
            if mic is None or monitor.id != mic.id:
                devices.append(monitor)
        return devices

    def _on_state(self, speaking: bool, queued: int) -> None:
        if (speaking, queued) != (self._speaking, self._queued):
            self._speaking, self._queued = speaking, queued
            self._emit({"type": "voice_activity", "speaking": speaking, "queued": queued})
