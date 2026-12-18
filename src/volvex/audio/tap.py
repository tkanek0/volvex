"""Speaker capture on macOS, which has no loopback: a Core Audio process tap.

The tap runs in the Swift helper ``tap.swift``, built on first use; see docs/design.md.
"""

from __future__ import annotations

import subprocess
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np

from volvex.audio.capture import BLOCK_SIZE, AudioBlock

_DIR = Path(__file__).parent
HELPER = _DIR / "volvex-tap"
_SOURCES = (_DIR / "tap.swift", _DIR / "tap.plist")


def build_helper() -> Path:
    """Build and sign the helper unless it is newer than its sources.

    Returns:
        Path to the helper.

    Raises:
        RuntimeError: If the Swift compiler is missing or the build fails.
    """
    if HELPER.exists() and HELPER.stat().st_mtime >= max(s.stat().st_mtime for s in _SOURCES):
        return HELPER
    swift, plist = (str(s) for s in _SOURCES)
    link_plist = ["-Xlinker", "-sectcreate", "-Xlinker", "__TEXT", "-Xlinker", "__info_plist"]
    commands = [
        ["swiftc", "-O", "-o", str(HELPER), swift, *link_plist, "-Xlinker", plist],
        ["codesign", "--force", "--sign", "-", "--identifier", "com.volvex.tap", str(HELPER)],
    ]
    for command in commands:
        try:
            result = subprocess.run(command, check=False, capture_output=True, text=True)
        except FileNotFoundError as exc:
            raise RuntimeError(
                f"{command[0]} not found: install the Xcode command line tools "
                "(xcode-select --install)"
            ) from exc
        if result.returncode != 0:
            raise RuntimeError(f"Building the audio tap failed:\n{result.stderr}")
    return HELPER


class ProcessTapSource:
    """``AudioSource`` with what plays on one speaker, through the process tap helper.

    Args:
        speaker: A ``soundcard`` speaker object.
        label: Speaker label attached to everything captured from this source.
    """

    def __init__(self, speaker: Any, label: str) -> None:
        self._speaker = speaker
        self.label = label
        self._helper = build_helper()

    @property
    def device_name(self) -> str:
        """Human-readable name of the tapped speaker."""
        return str(self._speaker.name)

    def blocks(self, stop: threading.Event) -> Iterator[AudioBlock]:
        """Yield mono 16 kHz blocks until ``stop`` is set.

        Args:
            stop: Event that ends the stream when set.

        Yields:
            Captured audio blocks.

        Raises:
            RuntimeError: If the helper stops on its own.
        """
        size = BLOCK_SIZE * 4
        process = subprocess.Popen(
            [str(self._helper), self.device_name],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert process.stdout is not None and process.stderr is not None
        # Reads block while macOS asks for the permission, so stopping ends the helper.
        threading.Thread(
            target=lambda: (stop.wait(), process.terminate()), name="tap-stop", daemon=True
        ).start()
        try:
            while not stop.is_set():
                data = process.stdout.read(size)
                if stop.is_set():
                    return
                if len(data) < size:
                    error = process.stderr.read().decode(errors="replace").strip()
                    raise RuntimeError(f"The audio tap stopped: {error or 'no output'}")
                samples = np.frombuffer(data, dtype=np.float32).copy()
                yield AudioBlock(samples=samples, captured_at=time.time())
        finally:
            process.terminate()
            process.wait()
