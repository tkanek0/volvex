"""Audio route: the user's microphone and the agent's voice, mixed into the virtual microphone.

The meeting app hears the virtual microphone (e.g. VB-CABLE "CABLE Input"), so Volvex keeps
a stream to it open and writes the microphone and the agent's voice into it continuously.
The agent's voice also goes to the monitor (the user's headphones) on a stream of its own.
See docs/design.md.
"""

from __future__ import annotations

import sys
import threading
import time
import traceback
from collections import deque
from collections.abc import Callable
from typing import Any

import numpy as np

from volvex.audio.capture import init_thread_audio

RATE = 48_000
CHUNK = 480
"""Frames mixed and written per step (10 ms)."""

_PLAYER_BLOCK = 1440
"""Output buffer of each stream (30 ms): the latency added on top of the device's own."""

_MAC = sys.platform == "darwin"

MIC_TARGET = 1920
"""Microphone frames kept buffered (40 ms) to absorb jitter and the drift between clocks."""

MIC_LIMIT = 4800
"""Beyond this backlog (100 ms) the oldest microphone audio is dropped back to the target."""


def resample(samples: np.ndarray, rate: int) -> np.ndarray:
    """Convert mono samples to ``RATE`` by linear interpolation (enough for speech)."""
    if rate == RATE or len(samples) == 0:
        return samples.astype(np.float32)
    n = round(len(samples) * RATE / rate)
    return np.interp(np.linspace(0, len(samples) - 1, n), np.arange(len(samples)), samples).astype(
        np.float32
    )


class SampleQueue:
    """FIFO of mono samples, read in fixed-size steps and padded with silence."""

    def __init__(self) -> None:
        self._parts: deque[np.ndarray] = deque()
        self._size = 0
        self._lock = threading.Lock()

    def __len__(self) -> int:
        return self._size

    def push(self, samples: np.ndarray) -> None:
        """Append samples."""
        with self._lock:
            self._parts.append(samples.astype(np.float32))
            self._size += len(samples)

    def clear(self) -> None:
        """Drop everything queued."""
        with self._lock:
            self._parts.clear()
            self._size = 0

    def pull(self, n: int) -> np.ndarray:
        """Take ``n`` samples, padding with silence when fewer are queued."""
        with self._lock:
            return self._take(n)

    def drop(self, n: int) -> None:
        """Discard the oldest ``n`` samples."""
        with self._lock:
            self._take(n)

    def _take(self, n: int) -> np.ndarray:
        out = np.zeros(n, dtype=np.float32)
        filled = 0
        while filled < n and self._parts:
            part = self._parts[0]
            take = min(n - filled, len(part))
            out[filled : filled + take] = part[:take]
            filled += take
            if take == len(part):
                self._parts.popleft()
            else:
                self._parts[0] = part[take:]
        self._size -= filled
        return out


class MicBuffer:
    """Microphone audio between its capture clock and the virtual microphone's clock.

    It starts (and restarts after running dry) only once ``MIC_TARGET`` frames are
    buffered, and drops the oldest audio when the backlog passes ``MIC_LIMIT``, so the
    delay stays near the target whichever clock runs faster.
    """

    def __init__(self) -> None:
        self._queue = SampleQueue()
        self._priming = True
        self.underruns = 0
        """Times the output ran dry (audible as a short gap)."""
        self.drops = 0
        """Times the backlog was cut (audible as a short skip)."""

    def push(self, samples: np.ndarray) -> None:
        """Add captured samples."""
        self._queue.push(samples)
        if len(self._queue) > MIC_LIMIT:
            self._queue.drop(len(self._queue) - MIC_TARGET)
            self.drops += 1

    def pull(self, n: int) -> np.ndarray:
        """Take ``n`` samples for output (silence while filling up)."""
        if self._priming:
            if len(self._queue) < MIC_TARGET:
                return np.zeros(n, dtype=np.float32)
            self._priming = False
        if len(self._queue) < n:
            self._priming = True
            self.underruns += 1
        return self._queue.pull(n)


class AudioRouter:
    """Streams the microphone and the agent's voice to the virtual microphone, and the voice
    to the monitor, until closed.

    Args:
        on_error: Called with a message when a stream fails (the others keep running).
    """

    def __init__(self, on_error: Callable[[str], None]) -> None:
        self._on_error = on_error
        self._mic = MicBuffer()
        self._voice: dict[str, SampleQueue] = {}
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._lock = threading.Lock()
        self._peaks: dict[str, float] = {}
        self._lagging: deque[np.ndarray] = deque()
        self.monitor_delay = 0.0
        """Seconds the monitor lags the virtual microphone (read on every step)."""

    @property
    def running(self) -> bool:
        """Whether the virtual microphone stream is open."""
        return "output" in self._voice

    @property
    def stats(self) -> dict[str, int]:
        """Counts of audible glitches on the microphone path."""
        return {"underruns": self._mic.underruns, "drops": self._mic.drops}

    def levels(self) -> dict[str, float | None]:
        """Peak level (0-1) of each stream since the last call; None where it is not open."""
        peaks, self._peaks = self._peaks, {name: 0.0 for name in self._peaks}
        return {name: peaks.get(name) for name in ("mic", "output", "monitor")}

    def start(self, output: Any, mic: Any = None, monitor: Any = None) -> None:
        """(Re)open the streams.

        Args:
            output: The virtual microphone (a ``soundcard`` speaker).
            mic: The user's microphone, or None to send only the voice.
            monitor: The user's speaker for the voice, or None.
        """
        with self._lock:
            self._close()
            self._stop = threading.Event()
            self._mic = MicBuffer()
            self._voice = {"output": SampleQueue()}
            self._peaks = {"output": 0.0}
            targets: list[tuple[Callable[..., None], tuple[Any, ...]]] = [
                (self._render, (output, "output", True))
            ]
            if monitor is not None:
                self._voice["monitor"] = SampleQueue()
                self._peaks["monitor"] = 0.0
                targets.append((self._render, (monitor, "monitor", False)))
            if mic is not None:
                self._peaks["mic"] = 0.0
                targets.append((self._capture, (mic,)))
            self._threads = [
                threading.Thread(
                    target=self._guard, args=(fn, args), name="audio-route", daemon=True
                )
                for fn, args in targets
            ]
            for thread in self._threads:
                thread.start()

    def close(self) -> None:
        """Close every stream."""
        with self._lock:
            self._close()
            self._voice = {}
            self._peaks = {}

    def play(self, samples: np.ndarray, rate: int) -> None:
        """Queue the agent's voice on the virtual microphone and the monitor."""
        data = resample(samples, rate)
        for queue in list(self._voice.values()):
            queue.push(data)

    def pending(self) -> bool:
        """Whether queued voice is still to be played."""
        return any(len(q) > 0 for q in list(self._voice.values())) or any(
            chunk.any() for chunk in list(self._lagging)
        )

    def clear(self) -> None:
        """Drop the queued voice (it stops within one step)."""
        for queue in list(self._voice.values()):
            queue.clear()

    # ---- streams -----------------------------------------------------------------------

    def _close(self) -> None:
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=2)
        self._threads = []

    def _guard(self, fn: Callable[..., None], args: tuple[Any, ...]) -> None:
        try:
            init_thread_audio()
            fn(*args)
        except Exception as exc:  # noqa: BLE001 - report; the other streams keep running
            traceback.print_exc()
            self._on_error(f"Audio route failed: {exc}")

    def _capture(self, mic: Any) -> None:
        stop, buffer = self._stop, self._mic
        channels = max(1, int(mic.channels))
        with mic.recorder(samplerate=RATE, channels=channels) as recorder:
            while not stop.is_set():
                data = recorder.record(numframes=CHUNK)
                samples = np.asarray(data, dtype=np.float32).mean(axis=1)
                self._peak("mic", samples)
                buffer.push(samples)

    def _render(self, device: Any, name: str, with_mic: bool) -> None:
        stop, voice, mic = self._stop, self._voice[name], self._mic
        lagging: deque[np.ndarray] = deque()
        if name == "monitor":
            self._lagging = lagging
        try:
            # macOS shares one buffer size among all clients of a device, so keep the device's own.
            blocksize = None if _MAC else _PLAYER_BLOCK
            with device.player(samplerate=RATE, blocksize=blocksize) as player:
                while not stop.is_set():
                    chunk = voice.pull(CHUNK)
                    if name == "monitor":
                        chunk = _lag(lagging, chunk, round(self.monitor_delay * RATE / CHUNK))
                    if with_mic:
                        chunk = np.clip(chunk + mic.pull(CHUNK), -1.0, 1.0)
                    self._peak(name, chunk)
                    _play(player, chunk.reshape(-1, 1))  # one channel is copied to all of them
        except Exception:
            # Forget the failed stream, or its queue would never drain and speech never end.
            if self._voice.get(name) is voice:
                del self._voice[name]
            lagging.clear()
            raise

    def _peak(self, name: str, samples: np.ndarray) -> None:
        if name in self._peaks and len(samples):
            self._peaks[name] = max(self._peaks[name], float(np.abs(samples).max()))


def _lag(line: deque[np.ndarray], chunk: np.ndarray, steps: int) -> np.ndarray:
    """Pass ``chunk`` through a delay line of ``steps`` chunks, resized as ``steps`` changes."""
    line.append(chunk)
    while len(line) <= steps:
        line.appendleft(np.zeros_like(chunk))
    while len(line) > steps + 1:
        line.popleft()
    return line.popleft()


def _play(player: Any, chunk: np.ndarray) -> None:
    """Write one chunk, returning once the device has room for the next.

    On macOS ``soundcard``'s blocking ``play`` returns only when its queue is empty, so every
    device callback would pad the rest of its buffer with silence. There we queue without
    waiting and keep ``_PLAYER_BLOCK`` frames ahead instead (``_queue`` is soundcard's own).
    """
    if not _MAC:
        player.play(chunk)
        return
    player.play(chunk, wait=False)
    while sum(len(block) for block in list(player._queue)) > _PLAYER_BLOCK:
        time.sleep(0.001)
