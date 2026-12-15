"""Voice activity detection: cut a continuous stream into utterance-sized segments.

Cohere Transcribe 2 does not accept streaming input, so we emulate streaming by
transcribing each detected utterance as soon as it ends.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np
import torch
from silero_vad import load_silero_vad

from loopin.audio import BLOCK_SIZE, SAMPLE_RATE, AudioBlock

_BLOCK_SECONDS = BLOCK_SIZE / SAMPLE_RATE


@dataclass(frozen=True)
class VadConfig:
    """Segmentation parameters.

    Attributes:
        start_threshold: Speech probability that starts an utterance.
        end_threshold: Speech probability below which a block counts as silence
            (lower than ``start_threshold`` for hysteresis).
        min_silence_s: Silence length that ends an utterance. Directly adds to latency.
        min_speech_s: Utterances shorter than this are dropped as noise.
        max_speech_s: Utterances are force-split at this length to bound latency.
        pre_roll_s: Audio kept before the detected start so word onsets are not clipped.
    """

    start_threshold: float = 0.5
    end_threshold: float = 0.35
    min_silence_s: float = 0.5
    min_speech_s: float = 0.25
    max_speech_s: float = 15.0
    pre_roll_s: float = 0.2


@dataclass(frozen=True)
class SpeechSegment:
    """One detected utterance.

    Attributes:
        speaker: Label of the source it came from (e.g. ``me`` / ``others``).
        audio: Mono float32 16 kHz samples.
        started_at: Approximate wall-clock start of speech.
        ended_at: Wall-clock time of the last block judged as speech.
    """

    speaker: str
    audio: np.ndarray
    started_at: float
    ended_at: float

    @property
    def duration(self) -> float:
        """Length of the audio in seconds."""
        return len(self.audio) / SAMPLE_RATE


def _blocks_for(seconds: float) -> int:
    return max(1, round(seconds / _BLOCK_SECONDS))


class SpeechSegmenter:
    """Stateful segmenter for a single audio source.

    Each source needs its own instance because Silero VAD keeps per-stream state.

    Args:
        speaker: Label attached to produced segments.
        config: Segmentation parameters.
    """

    def __init__(self, speaker: str, config: VadConfig | None = None) -> None:
        self.speaker = speaker
        self._config = config or VadConfig()
        # ONNX: single-threaded and avoids the deprecated torch.jit loader.
        self._model = load_silero_vad(onnx=True)
        self._min_silence = _blocks_for(self._config.min_silence_s)
        self._min_speech = _blocks_for(self._config.min_speech_s)
        self._max_speech = _blocks_for(self._config.max_speech_s)
        self._pre_roll: deque[AudioBlock] = deque(maxlen=_blocks_for(self._config.pre_roll_s))
        self._buffer: list[AudioBlock] = []
        self._silence = 0
        self._last_speech_at = 0.0

    @property
    def in_speech(self) -> bool:
        """Whether an utterance is currently open."""
        return bool(self._buffer)

    def feed(self, block: AudioBlock) -> SpeechSegment | None:
        """Process one block.

        Args:
            block: Next audio block from the source.

        Returns:
            A finished segment if this block closed one, otherwise ``None``.
        """
        with torch.inference_mode():
            prob = float(self._model(torch.from_numpy(block.samples), SAMPLE_RATE).item())

        if not self._buffer:
            if prob >= self._config.start_threshold:
                self._buffer = [*self._pre_roll, block]
                self._pre_roll.clear()
                self._silence = 0
                self._last_speech_at = block.captured_at
            else:
                self._pre_roll.append(block)
            return None

        self._buffer.append(block)
        if prob < self._config.end_threshold:
            self._silence += 1
        else:
            self._silence = 0
            self._last_speech_at = block.captured_at

        if self._silence >= self._min_silence or len(self._buffer) >= self._max_speech:
            return self._finish()
        return None

    def flush(self) -> SpeechSegment | None:
        """Close any open utterance (e.g. on shutdown)."""
        return self._finish() if self._buffer else None

    def _finish(self) -> SpeechSegment | None:
        blocks, silence = self._buffer, self._silence
        self._buffer, self._silence = [], 0
        self._model.reset_states()
        if len(blocks) - silence < self._min_speech:
            return None
        audio = np.concatenate([b.samples for b in blocks])
        started_at = blocks[0].captured_at - _BLOCK_SECONDS
        return SpeechSegment(
            speaker=self.speaker,
            audio=audio,
            started_at=started_at,
            ended_at=self._last_speech_at,
        )
