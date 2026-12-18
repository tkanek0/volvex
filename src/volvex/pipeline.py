"""Listen pipeline: capture threads -> VAD -> single transcription worker -> callback.

One capture thread per source keeps "me" and "others" strictly separate.
Transcription runs serially on one worker thread because running several CPU
inferences at once only slows each of them down.
"""

from __future__ import annotations

import queue
import threading
import time
import traceback
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import numpy as np

from volvex.audio import AudioSource
from volvex.audio.capture import AudioBlock
from volvex.transcribe import Transcriber
from volvex.transcript import Utterance
from volvex.vad import SpeechSegment, SpeechSegmenter, VadConfig
from volvex.wavio import write_wav

UtteranceHandler = Callable[[Utterance], None]
ErrorHandler = Callable[[str], None]
MutePredicate = Callable[[str, float], bool]
"""(source label, capture time) -> whether that audio must be ignored."""


class Listener:
    """Runs capture and transcription in background threads.

    Args:
        transcriber: Speech-to-text backend.
        on_utterance: Called on the worker thread for every non-empty transcript.
        on_error: Called when a capture source fails; the listener then stops.
        vad_config: Segmentation parameters.
        segment_dir: If given, each segment is also saved there as WAV (for ``volvex bench``).
        mute: Audio for which this returns True is replaced by silence, e.g. the
            agent's own voice coming back through the speaker loopback.
    """

    def __init__(
        self,
        transcriber: Transcriber,
        on_utterance: UtteranceHandler,
        on_error: ErrorHandler | None = None,
        vad_config: VadConfig | None = None,
        segment_dir: Path | None = None,
        mute: MutePredicate | None = None,
    ) -> None:
        self._transcriber = transcriber
        self._on_utterance = on_utterance
        self._on_error = on_error or (lambda message: print(message, flush=True))
        self._config = vad_config or VadConfig()
        self._segment_dir = segment_dir
        self._mute = mute
        self._segments: queue.Queue[SpeechSegment] = queue.Queue()
        self._stop = threading.Event()
        self._abort = threading.Event()
        self._capture_stop = threading.Event()
        self._swap_lock = threading.Lock()
        self._captures: list[threading.Thread] = []
        self._worker: threading.Thread | None = None
        self._activity_lock = threading.Lock()
        self._open: set[str] = set()
        self._untranscribed = 0
        self._heard_at = 0.0
        self._peaks: dict[str, float] = {}

    def levels(self) -> dict[str, float]:
        """Peak level (0-1) of each source label since the last call."""
        peaks, self._peaks = self._peaks, {}
        return peaks

    def quiet_since(self) -> float | None:
        """When speech was last heard, or None while someone speaks or a segment awaits text.

        Delivery waits on this so that one message carries a whole turn of speech.
        """
        with self._activity_lock:
            return None if self._open or self._untranscribed else self._heard_at

    @property
    def running(self) -> bool:
        """Whether the worker is still alive (it outlives capture while draining)."""
        return self._worker is not None and self._worker.is_alive()

    @property
    def capturing(self) -> bool:
        """Whether capture has not been asked to stop."""
        return self.running and not self._stop.is_set()

    def start(self, sources: list[AudioSource]) -> None:
        """Start capturing from ``sources``, each with a distinct speaker label.

        Args:
            sources: Audio sources to capture.

        Raises:
            RuntimeError: If already running.
        """
        if self.running:
            raise RuntimeError("listener already running")
        self._stop.clear()
        self._abort.clear()
        self._start_captures(sources)
        self._worker = threading.Thread(target=self._work_loop, name="transcribe", daemon=True)
        self._worker.start()

    def replace_sources(self, sources: list[AudioSource], vad_config: VadConfig) -> None:
        """Switch to other capture sources or VAD settings without stopping transcription.

        The old capture threads finish their current utterance (it is still
        transcribed) before the new ones start, so the switch leaves a short gap.

        Args:
            sources: The new audio sources.
            vad_config: The new segmentation parameters.
        """
        with self._swap_lock:
            if not self.capturing:
                return
            self._capture_stop.set()
            for thread in self._captures:
                thread.join()
            if self._stop.is_set():  # stopped while switching
                return
            self._config = vad_config
            self._start_captures(sources)

    def _start_captures(self, sources: list[AudioSource]) -> None:
        stop = threading.Event()
        self._capture_stop = stop
        captures = [
            threading.Thread(
                target=self._capture_loop,
                args=(source, stop),
                name=f"capture-{source.label}",
                daemon=True,
            )
            for source in sources
        ]
        for thread in captures:
            thread.start()
        self._captures = captures

    def stop(self, drain: bool = True) -> None:
        """Stop capturing. Returns immediately; use ``join`` to wait.

        Args:
            drain: If True, utterances already captured are still transcribed.
                If False, pending utterances are dropped (the one being
                transcribed still finishes).
        """
        self._stop.set()
        self._capture_stop.set()
        if not drain:
            self._abort.set()

    def join(self, timeout: float | None = None) -> None:
        """Wait for the worker to finish.

        Args:
            timeout: Seconds to wait at most, or None to wait indefinitely.
        """
        if self._worker is not None:
            self._worker.join(timeout)

    def _capture_loop(self, source: AudioSource, stop: threading.Event) -> None:
        segmenter = SpeechSegmenter(source.label, self._config)
        try:
            for block in source.blocks(stop):
                if len(block.samples):
                    peak = float(np.abs(block.samples).max())
                    self._peaks[source.label] = max(self._peaks.get(source.label, 0.0), peak)
                if self._mute is not None and self._mute(source.label, block.captured_at):
                    block = AudioBlock(np.zeros_like(block.samples), block.captured_at)
                self._queue(segmenter.feed(block), source.label, segmenter.in_speech)
            self._queue(segmenter.flush(), source.label, False)
        except Exception as exc:  # noqa: BLE001 - report and shut the whole pipeline down
            traceback.print_exc()
            self._on_error(f"Capturing '{source.label}' stopped: {exc}")
            self._stop.set()
            stop.set()  # ends the sibling captures too
            self._queue(None, source.label, False)

    def _queue(self, segment: SpeechSegment | None, label: str, in_speech: bool) -> None:
        """Queue a finished segment and track who is speaking for ``quiet_since``."""
        with self._activity_lock:
            if segment is not None:
                self._untranscribed += 1
                self._segments.put(segment)
            if in_speech:
                self._open.add(label)
            elif label in self._open:
                self._open.discard(label)
                self._heard_at = time.time()

    def _work_loop(self) -> None:
        while not self._abort.is_set():
            try:
                segment = self._segments.get(timeout=0.2)
            except queue.Empty:
                capture_done = not any(t.is_alive() for t in self._captures)
                if self._stop.is_set() and capture_done and not self._swap_lock.locked():
                    return
                continue
            try:
                self._process(segment)
            except Exception as exc:  # noqa: BLE001 - one bad segment must not kill the listener
                traceback.print_exc()
                self._on_error(f"Transcription failed: {exc}")
            finally:
                with self._activity_lock:
                    self._untranscribed -= 1

    def _process(self, segment: SpeechSegment) -> None:
        if self._segment_dir is not None:
            stamp = datetime.fromtimestamp(segment.started_at).strftime("%Y%m%d-%H%M%S-%f")
            write_wav(self._segment_dir / f"{stamp}-{segment.speaker}.wav", segment.audio)
        began = time.time()
        text = self._transcriber.transcribe(segment.audio)
        done = time.time()
        if text:
            self._on_utterance(
                Utterance(
                    speaker=segment.speaker,
                    text=text,
                    started_at=segment.started_at,
                    ended_at=segment.ended_at,
                    transcribed_at=done,
                    asr_seconds=round(done - began, 3),
                )
            )
