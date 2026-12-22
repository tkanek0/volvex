"""VOICEVOX CORE: in-process Japanese speech synthesis.

The runtime, voice models and dictionary are fetched once with VOICEVOX's own
downloader (``volvex install``), which shows their terms and asks for consent. Using
the voices requires a credit such as "VOICEVOX:四国めたん".
"""

from __future__ import annotations

import asyncio
import io
import platform
import subprocess
import sys
import threading
import urllib.request
import wave
from collections.abc import Coroutine
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

import numpy as np

CORE_VERSION = "0.17.1"
T = TypeVar("T")
_DOWNLOADERS = {
    ("win32", "AMD64"): "download-windows-x64.exe",
    ("darwin", "arm64"): "download-osx-arm64",
    ("darwin", "x86_64"): "download-osx-x64",
    ("linux", "x86_64"): "download-linux-x64",
    ("linux", "aarch64"): "download-linux-arm64",
}


@dataclass(frozen=True)
class VoiceStyle:
    """One selectable voice.

    Attributes:
        id: VOICEVOX style id.
        character: Character name (used in the required credit).
        style: Style name, e.g. "ノーマル".
    """

    id: int
    character: str
    style: str

    @property
    def label(self) -> str:
        """Display name."""
        return f"{self.character}（{self.style}）"


def is_installed(home: Path) -> bool:
    """Whether the runtime, models and dictionary are present in ``home``."""
    return (
        any((home / "onnxruntime" / "lib").glob("*onnxruntime*"))
        and any((home / "models" / "vvms").glob("*.vvm"))
        and (home / "dict").is_dir()
    )


def run_setup(home: Path) -> int:
    """Download the VOICEVOX runtime, models and dictionary with the official downloader.

    The downloader shows the terms of use and asks the user to agree, so this must
    run in an interactive terminal.

    Args:
        home: Destination folder.

    Returns:
        The downloader's exit code.

    Raises:
        RuntimeError: If no downloader exists for this platform.
    """
    name = _DOWNLOADERS.get((sys.platform, platform.machine()))
    if name is None:
        raise RuntimeError(f"VOICEVOX has no downloader for {sys.platform}/{platform.machine()}")
    home.mkdir(parents=True, exist_ok=True)
    tool = home / name
    if not tool.exists():
        url = f"https://github.com/VOICEVOX/voicevox_core/releases/download/{CORE_VERSION}/{name}"
        print(f"Fetching {url}")
        urllib.request.urlretrieve(url, tool)
        tool.chmod(0o755)
    command = [str(tool), "--only", "onnxruntime", "models", "dict", "-o", str(home)]
    return subprocess.call(command)


class VoicevoxEngine:
    """Synthesizes speech with VOICEVOX CORE. Thread-safe; loads models on demand.

    VOICEVOX's blocking API holds the GIL while it synthesizes, which would stall audio
    capture and playback threads for a second or more. Its asyncio API does not, so the
    engine runs that API on a private event loop thread.

    Args:
        home: Folder prepared by ``run_setup``.
        threads: CPU threads for synthesis (0 = all cores).
    """

    def __init__(self, home: Path, threads: int = 0) -> None:
        if not is_installed(home):
            raise RuntimeError("VOICEVOX is not set up; run `volvex install` once.")
        self._home = home
        self._loop = asyncio.new_event_loop()
        threading.Thread(target=self._loop.run_forever, name="voicevox", daemon=True).start()
        self._styles: dict[int, tuple[VoiceStyle, Path]] = {}
        self._loaded: set[Path] = set()
        self._run(self._open(threads))

    def _run(self, coroutine: Coroutine[Any, Any, T]) -> T:
        return asyncio.run_coroutine_threadsafe(coroutine, self._loop).result()

    async def _open(self, threads: int) -> None:
        from voicevox_core.asyncio import Onnxruntime, OpenJtalk, VoiceModelFile

        self._model_file = VoiceModelFile
        library = next((self._home / "onnxruntime" / "lib").glob("*onnxruntime*.*"))
        self._runtime = await Onnxruntime.load_once(filename=str(library))
        dictionary = next(p for p in (self._home / "dict").iterdir() if p.is_dir())
        self._open_jtalk = await OpenJtalk.new(str(dictionary))
        self._synth = self._synthesizer(threads)
        self._lock = asyncio.Lock()
        for path in sorted((self._home / "models" / "vvms").glob("*.vvm")):
            async with await VoiceModelFile.open(path) as model:
                for character in model.metas:
                    for style in character.styles:
                        if style.type in ("talk", "streaming_talk"):
                            voice = VoiceStyle(style.id, character.name, style.name)
                            self._styles[style.id] = (voice, path)

    def _synthesizer(self, threads: int) -> Any:
        from voicevox_core.asyncio import Synthesizer

        return Synthesizer(self._runtime, self._open_jtalk, cpu_num_threads=threads)

    def set_threads(self, threads: int) -> None:
        """Rebuild the synthesizer with another thread count, reloading the voices in use.

        Synthesis waits until it is done (a few seconds).
        """
        self._run(self._rebuild(threads))

    async def _rebuild(self, threads: int) -> None:
        async with self._lock:
            self._synth = self._synthesizer(threads)
            for path in self._loaded:
                await self._load(path)

    async def _load(self, path: Path) -> None:
        async with await self._model_file.open(path) as model:
            await self._synth.load_voice_model(model)

    def styles(self) -> list[VoiceStyle]:
        """All talk voices, ordered by style id."""
        return [voice for voice, _ in sorted(self._styles.values(), key=lambda v: v[0].id)]

    def style(self, style_id: int) -> VoiceStyle:
        """Look up a voice.

        Raises:
            KeyError: If the id is unknown.
        """
        return self._styles[style_id][0]

    def synthesize(self, text: str, style_id: int, speed: float = 1.0) -> tuple[np.ndarray, int]:
        """Render ``text``.

        Args:
            text: Japanese text (one sentence or a few).
            style_id: Voice to use.
            speed: Speaking rate (1.0 = normal).

        Returns:
            Mono float32 samples and their sample rate.

        Raises:
            KeyError: If the voice is unknown.
        """
        data = self._run(self._synthesize(text, style_id, speed))
        with wave.open(io.BytesIO(data)) as wav:
            rate = wav.getframerate()
            pcm = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)
        return pcm.astype(np.float32) / 32768.0, rate

    async def _synthesize(self, text: str, style_id: int, speed: float) -> bytes:
        _, path = self._styles[style_id]
        async with self._lock:
            if path not in self._loaded:
                await self._load(path)
                self._loaded.add(path)
            query = await self._synth.create_audio_query(text, style_id)
            query.speed_scale = speed
            return await self._synth.synthesis(query, style_id)
