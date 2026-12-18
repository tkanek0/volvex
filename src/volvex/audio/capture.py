"""Audio capture: meeting audio from the speaker and own voice via microphone.

Both are exposed through the same ``AudioSource`` interface so that the rest of
the pipeline does not care which OS API sits behind it.
"""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np
import soundcard as sc

SAMPLE_RATE = 16_000
"""Sample rate used throughout the pipeline (required by Silero VAD and Cohere Transcribe)."""

BLOCK_SIZE = 512
"""Samples per block (32 ms at 16 kHz); Silero VAD expects exactly this size."""


class DeviceNotFoundError(RuntimeError):
    """Raised when no audio device matches the requested name."""


@dataclass(frozen=True)
class AudioBlock:
    """A fixed-size block of mono float32 audio.

    Attributes:
        samples: Mono samples in [-1, 1], ``BLOCK_SIZE`` long.
        captured_at: Wall-clock time (``time.time()``) when the block was received.
    """

    samples: np.ndarray
    captured_at: float


class AudioSource(Protocol):
    """A stream of audio blocks from one input."""

    label: str

    def blocks(self, stop: threading.Event) -> Iterator[AudioBlock]:
        """Yield audio blocks until ``stop`` is set."""
        ...


def init_thread_audio() -> None:
    """Initialize COM on the calling thread (needed by WASAPI outside the main thread)."""
    if sys.platform == "win32":
        import ctypes

        coinit_multithreaded = 0x0
        # S_FALSE (already initialized) is fine; other failures surface later in soundcard.
        ctypes.windll.ole32.CoInitializeEx(None, coinit_multithreaded)


class SoundcardSource:
    """``AudioSource`` backed by the ``soundcard`` library (WASAPI / Core Audio / PulseAudio).

    Args:
        device: A ``soundcard`` microphone object (a loopback device or a real microphone).
        label: Speaker label attached to everything captured from this source.
    """

    def __init__(self, device: Any, label: str) -> None:
        self._device = device
        self.label = label

    @property
    def device_name(self) -> str:
        """Human-readable name of the underlying device."""
        return str(self._device.name)

    def blocks(self, stop: threading.Event) -> Iterator[AudioBlock]:
        """Yield mono 16 kHz blocks until ``stop`` is set.

        Args:
            stop: Event that ends the stream when set.

        Yields:
            Captured audio blocks.
        """
        init_thread_audio()
        channels = max(1, int(self._device.channels))
        # No blocksize: macOS shares one buffer size among all clients of a device.
        with self._device.recorder(samplerate=SAMPLE_RATE, channels=channels) as recorder:
            while not stop.is_set():
                data = recorder.record(numframes=BLOCK_SIZE)
                mono = np.asarray(data, dtype=np.float32).mean(axis=1)
                yield AudioBlock(samples=mono, captured_at=time.time())


def _match(devices: list[Any], name: str) -> Any:
    """Return the first device whose name contains ``name`` (case-insensitive)."""
    needle = name.lower()
    for device in devices:
        if needle in str(device.name).lower():
            return device
    names = ", ".join(f"'{d.name}'" for d in devices) or "(none)"
    raise DeviceNotFoundError(f"No device matches '{name}'. Available: {names}")


def loopback_source(name: str | None = None, label: str = "others") -> AudioSource:
    """Capture what a speaker plays: WASAPI loopback, or a process tap on macOS.

    Args:
        name: Substring of the speaker name. Defaults to the default speaker.
        label: Speaker label attached to everything captured.

    Returns:
        An ``AudioSource`` for that speaker.

    Raises:
        DeviceNotFoundError: If no speaker matches.
    """
    name = name or str(sc.default_speaker().name)
    if sys.platform == "darwin":
        from volvex.audio.tap import ProcessTapSource

        return ProcessTapSource(_match(list(sc.all_speakers()), name), label=label)
    loopbacks = [m for m in sc.all_microphones(include_loopback=True) if m.isloopback]
    return SoundcardSource(_match(loopbacks, name), label=label)


def find_microphone(name: str | None = None) -> Any:
    """Find a real (non-loopback) microphone.

    Args:
        name: Substring of the microphone name. Defaults to the default microphone.

    Returns:
        A ``soundcard`` microphone object.

    Raises:
        DeviceNotFoundError: If no microphone matches.
    """
    if name is None:
        return sc.default_microphone()
    return _match(list(sc.all_microphones(include_loopback=False)), name)


def list_devices() -> dict[str, list[str]]:
    """List capture-relevant devices.

    Returns:
        Mapping with ``speakers`` (usable for ``loopback_source``) and ``microphones``;
        the default device of each kind is marked with ``*``.
    """
    default_speaker = str(sc.default_speaker().name)
    default_mic = str(sc.default_microphone().name)
    return {
        "speakers": [
            ("* " if s.name == default_speaker else "  ") + str(s.name) for s in sc.all_speakers()
        ],
        "microphones": [
            ("* " if m.name == default_mic else "  ") + str(m.name)
            for m in sc.all_microphones(include_loopback=False)
        ],
    }
