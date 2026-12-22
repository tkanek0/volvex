import time
from contextlib import contextmanager

import numpy as np

from volvex.audio.router import CHUNK, MIC_LIMIT, MIC_TARGET, RATE, AudioRouter, MicBuffer
from volvex.voice.speaker import Speaker


class FakeMic:
    channels = 1

    def __init__(self, level: float) -> None:
        self.level = level

    @contextmanager
    def recorder(self, samplerate: int, channels: int, blocksize: int | None = None):
        def record(numframes: int) -> np.ndarray:
            time.sleep(numframes / samplerate)
            return np.full((numframes, 1), self.level, dtype=np.float32)

        yield type("Recorder", (), {"record": staticmethod(record)})


class FakeOutput:
    def __init__(self) -> None:
        self.written: list[np.ndarray] = []

    @contextmanager
    def player(self, samplerate: int, blocksize: int | None = None):
        def play(data: np.ndarray, wait: bool = True) -> None:
            time.sleep(len(data) / samplerate)
            self.written.append(data[:, 0].copy())

        yield type("Player", (), {"play": staticmethod(play), "_queue": ()})

    def audio(self) -> np.ndarray:
        return np.concatenate(self.written) if self.written else np.zeros(0)


def test_mic_buffer_starts_at_target_and_cuts_backlog() -> None:
    buffer = MicBuffer()
    buffer.push(np.ones(MIC_TARGET - 1, dtype=np.float32))
    assert not buffer.pull(CHUNK).any()  # still filling up
    buffer.push(np.ones(MIC_LIMIT, dtype=np.float32))
    assert buffer.drops == 1
    assert buffer.pull(CHUNK).all()
    for _ in range(MIC_TARGET // CHUNK):
        buffer.pull(CHUNK)
    buffer.pull(CHUNK)
    assert buffer.underruns == 1


def test_router_mixes_mic_and_voice() -> None:
    router = AudioRouter(on_error=lambda message: None)
    output, monitor = FakeOutput(), FakeOutput()
    router.start(output, FakeMic(0.25), monitor)
    try:
        time.sleep(0.15)
        router.play(np.full(RATE // 10, 0.5, dtype=np.float32), RATE)
        time.sleep(0.25)
        assert np.isclose(output.audio(), 0.75).any()  # mic + voice
        levels = router.levels()
        assert np.isclose(levels["mic"], 0.25) and levels["output"] >= 0.75
        assert (
            np.isclose(monitor.audio(), 0.5).any() and not np.isclose(monitor.audio(), 0.25).any()
        )
    finally:
        router.close()
    assert router.levels() == {"mic": None, "output": None, "monitor": None}


class BrokenOutput:
    @contextmanager
    def player(self, samplerate: int, blocksize: int | None = None):
        def play(data: np.ndarray, wait: bool = True) -> None:
            raise RuntimeError("device invalidated")

        yield type("Player", (), {"play": staticmethod(play), "_queue": ()})


def test_a_failed_stream_does_not_hold_the_voice_back() -> None:
    errors: list[str] = []
    router = AudioRouter(on_error=errors.append)
    output = FakeOutput()
    router.start(output, monitor=BrokenOutput())
    try:
        time.sleep(0.1)
        router.play(np.full(RATE // 10, 0.5, dtype=np.float32), RATE)
        time.sleep(0.25)
        assert errors and np.isclose(output.audio(), 0.5).any()
        assert not router.pending() and router.running
    finally:
        router.close()


def test_speaker_plays_through_the_sink_and_stop_clears_it() -> None:
    router = AudioRouter(on_error=lambda message: None)
    output = FakeOutput()
    router.start(output)
    states: list[bool] = []
    speaker = Speaker(
        synthesize=lambda text: (np.full(RATE, 0.5, dtype=np.float32), RATE),
        sink=router,
        readings={},
        on_state=lambda speaking, queued: states.append(speaking),
        on_error=lambda message: None,
    )
    try:
        speaker.say("一文目。二文目。")
        time.sleep(0.2)
        assert speaker.is_active() and router.pending()
        speaker.stop()
        assert not router.pending()
        time.sleep(0.5)
        assert True in states and states[-1] is False
    finally:
        router.close()


def test_refreshing_reopens_the_route_only_when_it_is_stale(tmp_path, monkeypatch) -> None:
    from types import SimpleNamespace

    from volvex.config import Config
    from volvex.voice.output import VoiceOutput

    opened: list[str] = []
    router = SimpleNamespace(
        start=lambda output, mic, monitor: opened.append(mic.name),
        close=lambda: None,
        running=True,
    )
    monkeypatch.setattr("volvex.voice.output.AudioRouter", lambda on_error: router)
    mic = {"name": "USB mic"}

    def targets(self):
        if mic["name"] is None:
            raise RuntimeError("no microphone")
        device = SimpleNamespace(name="CABLE Input")
        return {"output": device, "mic": SimpleNamespace(name=mic["name"]), "monitor": None}

    monkeypatch.setattr(VoiceOutput, "_route_targets", targets)
    path = tmp_path / "config.toml"
    path.write_text("", encoding="utf-8")
    config = Config(path=path)
    config.voice.dir = str(tmp_path / "voicevox")  # no engine: nothing is loaded or played
    voice = VoiceOutput(config, emit=lambda event: None)
    voice.restart_route()
    opened.clear()
    voice.refresh_route()
    assert opened == []  # nothing changed
    voice._on_stream_lost("the microphone stream failed")
    voice.refresh_route()
    assert opened == ["USB mic"]  # replugged
    mic["name"] = "Built-in mic"  # the default moved after an unplug
    voice.refresh_route()
    assert opened == ["USB mic", "Built-in mic"]
    mic["name"] = None
    voice.refresh_route()
    voice.refresh_route()  # the same failure is not retried
    assert opened == ["USB mic", "Built-in mic"]
    mic["name"] = "USB mic"
    voice.refresh_route()
    assert opened[-1] == "USB mic"
