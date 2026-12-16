import json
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
    preset = AgentPreset("Claude", "claude", ("claude",))
    log = MeetingLog(tmp_path / "t.jsonl", tmp_path / "t.md", title="t", started_at=time.time())
    meeting = Meeting("m1", "t", tmp_path, tmp_path, preset, log)
    meeting.agent = SimpleNamespace(  # type: ignore[assignment]
        state="running", terminate=lambda: None, idle=lambda: True
    )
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
    assert "when unsure, stay silent" in sent[-1]["content"]
    meeting.talk_until = time.time() - 1
    manager._refresh_talking(meeting)
    assert not meeting.talking
    say(meeting, "別の話")
    assert not meeting.pending


def test_keywords_match_english_as_whole_words(setup) -> None:
    _, meeting, _ = setup
    say(meeting, "He said the email was sent")
    assert not meeting.pending
    say(meeting, "AIの意見も聞きたい")
    assert [r.kind for r in meeting.pending] == ["addressed"]


def test_triggered_sends_wait_for_a_pause_but_send_does_not(setup) -> None:
    manager, meeting, sent = setup
    manager.quiet_since = lambda: None  # someone is speaking
    say(meeting, "ChatGPT, what do you think?")
    manager._tick(meeting)
    assert not sent
    manager.quiet_since = lambda: time.time() - 0.5
    manager._tick(meeting)
    assert not sent
    manager.quiet_since = lambda: time.time() - 2
    manager._tick(meeting)
    assert sent[-1]["meta"]["kinds"] == "addressed"
    manager.quiet_since = lambda: None
    manager.send_now()
    manager._tick(meeting)
    assert sent[-1]["meta"]["kinds"] == "talk"
    assert "the user pressed Send now" in sent[-1]["content"]
    assert not meeting.send_now


def test_off_sends_name_for_a_text_reply_only(setup) -> None:
    manager, meeting, sent = setup
    manager.set_talk("off")
    say(meeting, "Claude, any idea?")
    deliver(manager, meeting)
    assert "State: Listen (Talk mode Off)" in sent[-1]["content"]
    assert not meeting.talking
    assert manager.speak(meeting, "hello").startswith("Not spoken")


def test_always_sends_every_utterance(setup) -> None:
    manager, meeting, sent = setup
    manager.set_talk("always")
    say(meeting, "これ見て")
    deliver(manager, meeting)
    assert sent[-1]["meta"]["kinds"] == "talk"
    assert "when unsure, speak" in sent[-1]["content"]


def test_periodic_sends_undelivered_utterances(setup) -> None:
    manager, meeting, sent = setup
    say(meeting, "進捗の話")
    meeting.delivered_at = time.time() - 1000
    meeting.agent.idle = lambda: False  # type: ignore[union-attr]
    manager._tick(meeting)
    assert sent[-1]["meta"]["kinds"] == "periodic"
    assert meeting.delivered_seq == meeting.log.last_seq


def test_wrap_up_closes_the_session_only_through_finish_session(setup) -> None:
    manager, meeting, sent = setup
    exits: list[bool] = []
    meeting.agent.ready_for_input = lambda: True  # type: ignore[union-attr]
    meeting.agent.request_exit = lambda: exits.append(True)  # type: ignore[union-attr]
    assert manager.finish_session(meeting, []).startswith("Not finished")
    say(meeting, "最後の発言")
    manager.end(wrap_up=True)
    manager._tick(meeting)
    assert sent[-1]["meta"]["kinds"] == "wrap_up"
    assert "The session has ended" in sent[-1]["content"]
    assert "最後の発言" in sent[-1]["content"]
    manager._tick(meeting)
    assert meeting.state == "ending" and meeting.exit_requested_at is None
    manager.finish_session(meeting, ["devlog/2026.md", " "])
    assert meeting.saved == ["devlog/2026.md"]
    manager._tick(meeting)
    assert meeting.exit_requested_at is not None


def test_known_dirs_offer_recent_and_trusted_work_folders(tmp_path: Path, monkeypatch) -> None:
    from volvex.workdirs import known_dirs, list_dir

    work, repo, hidden = tmp_path / "work", tmp_path / "repo", tmp_path / ".state"
    for folder in (work, repo / "src", hidden):
        folder.mkdir(parents=True)
    claude = {
        "projects": {
            str(repo): {"hasTrustDialogAccepted": True},
            str(hidden): {"hasTrustDialogAccepted": True},
        }
    }
    (tmp_path / ".claude.json").write_text(json.dumps(claude), encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "none"))
    assert known_dirs([str(work), str(tmp_path / "gone")]) == [str(work), str(repo)]
    listing = list_dir(str(repo))
    assert [e["name"] for e in listing["entries"]] == ["src"]
    assert listing["parent"] == str(tmp_path.resolve())


def test_listener_is_quiet_only_when_nobody_speaks_and_all_is_transcribed() -> None:
    from volvex.pipeline import Listener

    listener = Listener(transcriber=None, on_utterance=lambda u: None)  # type: ignore[arg-type]
    assert listener.quiet_since() == 0.0
    listener._queue(None, "others", True)
    assert listener.quiet_since() is None
    listener._queue(SimpleNamespace(), "others", False)  # type: ignore[arg-type]
    assert listener.quiet_since() is None  # still to be transcribed
    listener._untranscribed -= 1
    assert time.time() - (listener.quiet_since() or 0) < 1
