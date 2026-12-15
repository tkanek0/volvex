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
    def recorder(self, samplerate: int, channels: int, blocksize: int):
        def record(numframes: int) -> np.ndarray:
            time.sleep(numframes / samplerate)
            return np.full((numframes, 1), self.level, dtype=np.float32)

        yield type("Recorder", (), {"record": staticmethod(record)})


class FakeOutput:
    def __init__(self) -> None:
        self.written: list[np.ndarray] = []

    @contextmanager
    def player(self, samplerate: int, blocksize: int):
        def play(data: np.ndarray) -> None:
            time.sleep(len(data) / samplerate)
            self.written.append(data[:, 0].copy())

        yield type("Player", (), {"play": staticmethod(play)})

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


def test_router_mixes_mic_and_voice_and_mutes() -> None:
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
        router.mic_to_meeting = False
        time.sleep(0.05)
        tail = len(output.written)
        time.sleep(0.05)
        assert not np.concatenate(output.written[tail:]).any()
    finally:
        router.close()
    assert router.levels() == {"mic": None, "output": None, "monitor": None}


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
