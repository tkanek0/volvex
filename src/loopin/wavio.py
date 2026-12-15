"""Minimal 16-bit PCM WAV read/write for saved segments and benchmarks."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from loopin.audio import SAMPLE_RATE


def write_wav(path: Path, audio: np.ndarray) -> None:
    """Write mono float32 16 kHz audio as 16-bit PCM.

    Args:
        path: Destination file.
        audio: Mono samples in [-1, 1].
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SAMPLE_RATE)
        f.writeframes(pcm.tobytes())


def read_wav(path: Path) -> np.ndarray:
    """Read a 16-bit PCM 16 kHz WAV as mono float32 (channels are averaged).

    Args:
        path: Source file.

    Returns:
        Mono float32 samples.

    Raises:
        ValueError: If the file is not 16-bit PCM at 16 kHz.
    """
    with wave.open(str(path), "rb") as f:
        if f.getsampwidth() != 2 or f.getframerate() != SAMPLE_RATE:
            raise ValueError(f"{path}: expected 16-bit PCM at {SAMPLE_RATE} Hz")
        channels = f.getnchannels()
        pcm = np.frombuffer(f.readframes(f.getnframes()), dtype="<i2")
    return (pcm.reshape(-1, channels).mean(axis=1) / 32768).astype(np.float32)
