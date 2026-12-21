import threading
import time
from pathlib import Path
from types import SimpleNamespace

from volvex.config import Config
from volvex.core import Volvex

started: list[object] = []


class FakeListener:
    def __init__(self, *_, **__) -> None:
        self._stop = threading.Event()

    def start(self, sources) -> None:
        started.append(self)

    def stop(self, drain: bool = True) -> None:
        self._stop.set()

    def join(self, timeout: float | None = None) -> None:
        self._stop.wait(timeout)


def wait_for(condition, timeout: float = 5.0) -> None:
    deadline = time.time() + timeout
    while not condition():
        assert time.time() < deadline, "timed out"
        time.sleep(0.01)


def test_stops_while_the_model_loads_leave_one_listener(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("volvex.sessions.HOME_DIR", tmp_path)
    monkeypatch.setattr(
        "volvex.core.VoiceOutput", lambda config, emit: SimpleNamespace(is_active=lambda at: False)
    )
    release, loads = threading.Event(), []

    def load(audio):
        loads.append(audio)
        release.wait(5)
        return SimpleNamespace(set_options=lambda *args: None)

    monkeypatch.setattr("volvex.core._load_transcriber", load)
    monkeypatch.setattr(Volvex, "_capture_settings", lambda self: ([], None))
    monkeypatch.setattr("volvex.pipeline.Listener", FakeListener)
    started.clear()
    path = tmp_path / "config.toml"
    path.write_text("", encoding="utf-8")
    core = Volvex(Config(path=path), emit=lambda event: None)
    core.sessions = SimpleNamespace(  # type: ignore[assignment]
        current=SimpleNamespace(state="live", wrap="none", agent=None),
        mark_ending=lambda: None,
        end=lambda wrap_up: None,
        on_utterance=lambda utterance: None,
    )

    core.set_listening(True)
    core.set_listening(False)  # paused while the model loads
    assert core._listen_status == "off"
    core.set_listening(True)
    core.end_session(False)  # the session ends while the model loads
    wait_for(lambda: core._listen_status == "off")
    core.set_listening(True)  # the next session
    release.set()
    wait_for(lambda: core._listen_status == "on")
    time.sleep(0.2)
    assert len(started) == 1
    assert len(loads) == 1
    core.set_listening(False)
    wait_for(lambda: core._listen_status == "off")
