import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from volvex.config import AgentPreset, Config
from volvex.meeting import Meeting, MeetingManager
from volvex.transcript import MeetingLog, Utterance


@pytest.fixture
def setup(tmp_path: Path):
    path = tmp_path / "config.toml"
    path.write_text("", encoding="utf-8")
    manager = MeetingManager(Config(path=path), emit=lambda event: None)
    preset = AgentPreset("Claude", "claude", ("claude",), ("Claude", "クロード"))
    log = MeetingLog(tmp_path / "t.jsonl", tmp_path / "t.md", title="t", started_at=time.time())
    meeting = Meeting("m1", "t", tmp_path, tmp_path, preset, log)
    meeting.agent = SimpleNamespace(state="running", terminate=lambda: None)  # type: ignore[assignment]
    sent: list[dict] = []
    meeting.channel = sent.append
    log.subscribe(lambda entry: manager._on_entry(meeting, entry))
    manager._meetings[meeting.id] = meeting
    manager.current_id = meeting.id
    yield manager, meeting, sent
    manager.shutdown()


def say(meeting: Meeting, text: str, speaker: str = "others") -> None:
    now = time.time()
    meeting.log.append(Utterance(speaker, text, now, now, now, 0.0))


def deliver(manager: MeetingManager, meeting: Meeting) -> None:
    if meeting.pending:
        manager._deliver(meeting)


def test_auto_enters_talk_on_name_and_sends_follow_ups(setup) -> None:
    manager, meeting, sent = setup
    say(meeting, "雑談です")
    assert not meeting.pending
    say(meeting, "クロード、どう思う？")
    assert meeting.talking
    deliver(manager, meeting)
    assert sent[-1]["meta"]["kinds"] == "addressed"
    assert "雑談です" in sent[-1]["content"]
    say(meeting, "はい、続けて")
    deliver(manager, meeting)
    assert sent[-1]["meta"]["kinds"] == "talk"
    meeting.talk_until = time.time() - 1
    manager._refresh_talking(meeting)
    assert not meeting.talking
    say(meeting, "別の話")
    assert not meeting.pending


def test_off_sends_name_for_a_text_reply_only(setup) -> None:
    manager, meeting, sent = setup
    manager.set_talk("off")
    say(meeting, "Claude, any idea?")
    deliver(manager, meeting)
    assert "reply to the user in text" in sent[-1]["content"]
    assert not meeting.talking
    assert manager.speak(meeting, "hello").startswith("Not spoken")


def test_always_sends_every_utterance(setup) -> None:
    manager, meeting, sent = setup
    manager.set_talk("always")
    say(meeting, "これ見て")
    deliver(manager, meeting)
    assert sent[-1]["meta"]["kinds"] == "talk"


def test_periodic_sends_undelivered_utterances(setup) -> None:
    manager, meeting, sent = setup
    say(meeting, "進捗の話")
    meeting.delivered_at = time.time() - 1000
    meeting.agent.idle = lambda: False  # type: ignore[union-attr]
    manager._tick(meeting)
    assert sent[-1]["meta"]["kinds"] == "periodic"
    assert meeting.delivered_seq == meeting.log.last_seq
