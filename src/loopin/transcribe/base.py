"""Common interface for speech-to-text backends."""

from __future__ import annotations

from typing import Protocol

import numpy as np


class Transcriber(Protocol):
    """Turns one utterance of audio into text."""

    def transcribe(self, audio: np.ndarray) -> str:
        """Transcribe a single utterance.

        Args:
            audio: Mono float32 samples at 16 kHz.

        Returns:
            The transcript, or an empty string if nothing was recognized.
        """
        ...
