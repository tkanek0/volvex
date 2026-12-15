"""Speech output: a queue of texts, synthesized sentence by sentence and handed to the
audio route (the virtual microphone heard by the meeting, and the monitor).

The next sentence is synthesized while the current one plays, so speech starts after
the first sentence is ready rather than after the whole text.
"""

from __future__ import annotations

import queue
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import numpy as np

_POLL_SECONDS = 0.02

_TAIL_SECONDS = 0.3
"""Speech is reported as still playing this long after the last chunk (device latency)."""

_SENTENCE_END = re.compile(r"(?<=[。！？!?])\s*|\n+")
_URL = re.compile(r"https?://\S+")
_MARKUP = re.compile(r"[*_`#>|~\[\]]")

Synthesize = Callable[[str], tuple[np.ndarray, int]]


class Sink(Protocol):
    """Where speech is played (``volvex.audio.router.AudioRouter``)."""

    def play(self, samples: np.ndarray, rate: int) -> None:
        """Queue samples after those already queued."""
        ...

    def pending(self) -> bool:
        """Whether queued samples are still to be played."""
        ...

    def clear(self) -> None:
        """Drop the queued samples."""
        ...


def split_sentences(text: str, readings: dict[str, str]) -> list[str]:
    """Clean text for speech and split it into sentences.

    Args:
        text: Text from the agent.
        readings: Replacements applied first, e.g. {"Claude": "クロード"}.

    Returns:
        Non-empty sentences.
    """
    for word, reading in sorted(readings.items(), key=lambda kv: -len(kv[0])):
        text = re.sub(re.escape(word), reading, text, flags=re.IGNORECASE)
    text = _MARKUP.sub("", _URL.sub("", text))
    return [s.strip() for s in _SENTENCE_END.split(text) if s and s.strip()]


@dataclass
class _Job:
    text: str
    generation: int


class Speaker:
    """Speaks queued texts in order on a background thread.

    Args:
        synthesize: Renders one sentence to mono float32 samples and a sample rate.
        sink: Plays the samples.
        readings: Word replacements applied before synthesis.
        on_state: Called with (speaking, queued texts) whenever that changes.
        on_error: Called with a message when synthesis or playback fails.
    """

    def __init__(
        self,
        synthesize: Synthesize,
        sink: Sink,
        readings: dict[str, str],
        on_state: Callable[[bool, int], None],
        on_error: Callable[[str], None],
    ) -> None:
        self._synthesize = synthesize
        self._sink = sink
        self.readings = readings
        self._on_state = on_state
        self._on_error = on_error
        self._jobs: queue.Queue[_Job] = queue.Queue()
        self._generation = 0
        self._speaking = False
        self._busy_until = 0.0
        self._lock = threading.Lock()
        threading.Thread(target=self._run, name="speaker", daemon=True).start()

    def say(self, text: str) -> None:
        """Queue ``text`` to be spoken after what is already queued."""
        with self._lock:
            self._jobs.put(_Job(text, self._generation))
        self._report()

    def stop(self) -> None:
        """Stop speaking now and drop everything queued."""
        with self._lock:
            self._generation += 1
            while not self._jobs.empty():
                self._jobs.get_nowait()
            self._sink.clear()
            if self._speaking:
                # Playback stops within one step; do not wait for the renderer to drain.
                self._speaking = False
                self._busy_until = time.time() + _TAIL_SECONDS
        self._report()

    def is_active(self, at: float | None = None) -> bool:
        """Whether speech is playing (or just finished) at time ``at`` (default: now).

        Used to keep the agent's own voice out of the meeting transcript.
        """
        return self._speaking or (at if at is not None else time.time()) < self._busy_until

    # ---- worker -----------------------------------------------------------------------

    def _report(self) -> None:
        self._on_state(self._speaking, self._jobs.qsize())

    def _current(self, job: _Job) -> bool:
        return job.generation == self._generation

    def _run(self) -> None:
        while True:
            job = self._jobs.get()
            if not self._current(job):
                continue
            try:
                self._speak(job)
            except Exception as exc:  # noqa: BLE001 - keep the speaker alive
                self._on_error(f"Speech output failed: {exc}")
            finally:
                with self._lock:
                    if self._current(job):  # after stop(), the state was already reset
                        self._speaking = False
                        self._busy_until = time.time() + _TAIL_SECONDS
                self._report()

    def _speak(self, job: _Job) -> None:
        sentences = split_sentences(job.text, self.readings)
        if not sentences:
            return
        rendered: queue.Queue[tuple[np.ndarray, int] | None] = queue.Queue(maxsize=2)

        def render() -> None:
            try:
                for sentence in sentences:
                    if not self._current(job):
                        break
                    rendered.put(self._synthesize(sentence))
            except Exception as exc:  # noqa: BLE001 - reported by the player side
                self._on_error(f"Speech synthesis failed: {exc}")
            finally:
                rendered.put(None)

        threading.Thread(target=render, name="speaker-render", daemon=True).start()
        while (item := rendered.get()) is not None:
            if not self._current(job):
                continue  # drain the renderer
            samples, rate = item
            with self._lock:  # so that stop() cannot clear the sink before this lands
                if not self._current(job):
                    continue
                self._speaking = True
                self._sink.play(samples, rate)
            self._report()
        # Sentences are queued back to back; speaking lasts until the sink has played them.
        while self._current(job) and self._sink.pending():
            time.sleep(_POLL_SECONDS)
