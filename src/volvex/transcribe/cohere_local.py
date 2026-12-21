"""Local Cohere Transcribe 2 (Nano / 2B) via Hugging Face transformers."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

import numpy as np
import torch
from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

NANO_MODEL_ID = "CohereLabs/cohere-transcribe-2.0-nano"
NANO_REVISION = "d99838e261282b5198596c33d7a106ca66230ff0"
"""Pinned so that upstream updates never trigger a new ~1 GB download at startup."""

TranscriptMode = Literal["verbatim", "clean"]


class CohereLocalTranscriber:
    """``Transcriber`` running Cohere Transcribe 2 locally.

    The model card advises passing the language explicitly for clips under 4 s,
    which is typical for meeting utterances, hence ``language`` defaults to Japanese.

    Args:
        model_id: Hugging Face model id.
        revision: Model revision (commit) to load; ``None`` = latest.
        language: ISO language code, or ``None`` for auto-detection.
        mode: ``clean`` drops fillers; ``verbatim`` keeps them.
        dtype: Torch dtype for the weights; float32 is the safe choice on CPU.
        device: Torch device string.
    """

    def __init__(
        self,
        model_id: str = NANO_MODEL_ID,
        revision: str | None = NANO_REVISION,
        language: str | None = "ja",
        mode: TranscriptMode = "clean",
        dtype: torch.dtype = torch.float32,
        device: str = "cpu",
    ) -> None:
        self._language = language
        self._mode = mode
        self._processor = _cached_first(AutoProcessor.from_pretrained, model_id, revision)
        self._model = _cached_first(
            AutoModelForSpeechSeq2Seq.from_pretrained, model_id, revision, dtype=dtype
        ).to(device)
        self._model.eval()
        # The first call is much slower (lazy init); pay it here, not on the first utterance.
        self.transcribe(np.zeros(16_000, dtype=np.float32))

    def set_options(self, language: str | None, mode: TranscriptMode) -> None:
        """Change the language and mode used from the next utterance on (no reload).

        Args:
            language: ISO language code, or ``None`` for auto-detection.
            mode: ``clean`` drops fillers; ``verbatim`` keeps them.
        """
        self._language = language
        self._mode = mode

    def transcribe(self, audio: np.ndarray) -> str:
        """Transcribe a single 16 kHz mono utterance.

        Args:
            audio: Mono float32 samples at 16 kHz.

        Returns:
            The transcript with surrounding whitespace stripped.
        """
        inputs = self._processor.apply_transcription_request(
            audio, language=self._language, transcript_mode=self._mode
        ).to(self._model.device, dtype=self._model.dtype)
        with torch.inference_mode():
            outputs = self._model.generate(**inputs)
        texts = self._processor.decode(
            outputs, skip_special_tokens=True, audio_chunk_index=inputs["audio_chunk_index"]
        )
        return str(texts[0]).strip()


def _cached_first(
    load: Callable[..., Any], model_id: str, revision: str | None, **kwargs: Any
) -> Any:
    """Load from the local cache, and download only if it is not there.

    Online, ``from_pretrained`` asks the Hub about every file even when cached, which can
    take minutes on a network where IPv6 does not route (see docs/design.md).
    """
    try:
        return load(model_id, revision=revision, local_files_only=True, **kwargs)
    except OSError:
        return load(model_id, revision=revision, **kwargs)
