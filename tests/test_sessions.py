import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from volvex.config import AgentPreset, Config
from volvex.sessions import Session, SessionManager
from volvex.transcript import SessionLog, Utterance


@pytest.fixture
def setup(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("volvex.sessions.HOME_DIR", tmp_path)
    path = tmp_path / "config.toml"
    path.write_text("", encoding="utf-8")
    manager = SessionManager(Config(path=path), emit=lambda event: None)
    preset = AgentPreset("Claude", "claude", ("claude",))
    folder = tmp_path / "sessions" / "s1"
    folder.mkdir(parents=True)
    log = SessionLog(folder / "transcript.jsonl", folder / "transcript.md", title="t")
    session = Session("m1", "t", tmp_path, folder, preset, log, conversation="c-1")
    session.agent = SimpleNamespace(  # type: ignore[assignment]
        state="running", terminate=lambda: None, idle=lambda: True
    )
    sent: list[dict] = []
    session.channel = sent.append
    log.subscribe(lambda entry: manager._on_entry(session, entry))
    manager._sessions[session.id] = session
    manager.current_id = session.id
    yield manager, session, sent
    manager.shutdown()


def say(session: Session, text: str, speaker: str = "others") -> None:
    now = time.time()
    session.log.append(Utterance(speaker, text, now, now, now, 0.0))


def deliver(manager: SessionManager, session: Session) -> None:
    if session.pending:
        manager._deliver(session)


def test_auto_enters_talk_on_name_and_sends_follow_ups(setup) -> None:
    manager, session, sent = setup
    say(session, "雑談です")
    assert not session.pending
    say(session, "クロード、どう思う？")
    assert session.talking
    deliver(manager, session)
    assert sent[-1]["meta"]["kinds"] == "addressed"
    assert "雑談です" in sent[-1]["content"]
    say(session, "はい、続けて")
    deliver(manager, session)
    assert sent[-1]["meta"]["kinds"] == "talk"
    assert "when unsure, stay silent" in sent[-1]["content"]
    session.talk_until = time.time() - 1
    manager._refresh_talking(session)
    assert not session.talking
    say(session, "別の話")
    assert not session.pending


def test_keywords_match_english_as_whole_words(setup) -> None:
    _, session, _ = setup
    say(session, "He said the email was sent")
    assert not session.pending
    say(session, "AIの意見も聞きたい")
    assert [r.kind for r in session.pending] == ["addressed"]


def test_triggered_sends_wait_for_a_pause_but_send_does_not(setup) -> None:
    manager, session, sent = setup
    manager.quiet_since = lambda: None  # someone is speaking
    say(session, "ChatGPT, what do you think?")
    manager._tick(session)
    assert not sent
    manager.quiet_since = lambda: time.time() - 0.5
    manager._tick(session)
    assert not sent
    manager.quiet_since = lambda: time.time() - 2
    manager._tick(session)
    assert sent[-1]["meta"]["kinds"] == "addressed"
    manager.quiet_since = lambda: None
    manager.send_now()
    manager._tick(session)
    assert sent[-1]["meta"]["kinds"] == "talk"
    assert "the user pressed Send now" in sent[-1]["content"]
    assert not session.send_now


def test_off_sends_name_for_a_text_reply_only(setup) -> None:
    manager, session, sent = setup
    manager.set_talk("off")
    say(session, "Claude, any idea?")
    deliver(manager, session)
    assert "State: Listen (Talk mode Off)" in sent[-1]["content"]
    assert not session.talking
    assert manager.speak(session, "hello").startswith("Not spoken")


def test_always_sends_every_utterance(setup) -> None:
    manager, session, sent = setup
    manager.set_talk("always")
    say(session, "これ見て")
    deliver(manager, session)
    assert sent[-1]["meta"]["kinds"] == "talk"
    assert "when unsure, speak" in sent[-1]["content"]


def test_periodic_sends_undelivered_utterances(setup) -> None:
    manager, session, sent = setup
    say(session, "進捗の話")
    session.delivered_at = time.time() - 1000
    session.agent.idle = lambda: False  # type: ignore[union-attr]
    manager._tick(session)
    assert sent[-1]["meta"]["kinds"] == "periodic"
    assert session.delivered_seq == session.log.last_seq


def test_wrap_up_closes_the_session_only_through_finish_session(setup) -> None:
    manager, session, sent = setup
    exits: list[bool] = []
    session.agent.ready_for_input = lambda: True  # type: ignore[union-attr]
    session.agent.request_exit = lambda: exits.append(True)  # type: ignore[union-attr]
    assert manager.finish_session(session, []).startswith("Not finished")
    say(session, "最後の発言")
    manager.end(wrap_up=True)
    manager._tick(session)
    assert sent[-1]["meta"]["kinds"] == "wrap_up"
    assert "The session has ended" in sent[-1]["content"]
    assert "最後の発言" in sent[-1]["content"]
    manager._tick(session)
    assert session.state == "ending" and session.exit_requested_at is None
    manager.finish_session(session, ["devlog/2026.md", " "])
    assert session.saved == ["devlog/2026.md"]
    manager._tick(session)
    assert session.exit_requested_at is not None


def test_end_session_tool_starts_a_wrap_up_heard_by_voice(setup) -> None:
    manager, session, sent = setup
    result = manager.end_session(session)
    assert result.startswith("The session has ended") and "finish_session" in result
    assert session.state == "ending" and session.wrap == "wrapping"
    assert manager.end_session(session).startswith("Not ended")
    say(session, "会議は終わりです", speaker="others")
    assert not session.pending
    say(session, "議事録はそれでお願い", speaker="me")
    manager._tick(session)
    assert sent[-1]["meta"]["kinds"] == "wrapping"
    assert "State: Wrap-up" in sent[-1]["content"]
    assert not manager.speak(session, "承知しました").startswith("Not spoken: the session")


def test_ended_sessions_reload_and_resume_their_conversation(setup, monkeypatch) -> None:
    manager, session, _ = setup
    say(session, "前回の話")
    manager.finish_now(session.id)
    manager.archive(session.id, True)

    launched: list[list[str]] = []

    def fake_agent(preset, argv, **_):
        launched.append(argv)
        return SimpleNamespace(state="running", terminate=lambda: None, idle=lambda: True)

    monkeypatch.setattr("volvex.sessions.AgentProcess", fake_agent)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(session.workdir))
    (session.workdir / "projects" / "folder").mkdir(parents=True)
    (session.workdir / "projects" / "folder" / "c-1.jsonl").write_text("{}", encoding="utf-8")
    again = SessionManager(manager._config, emit=lambda event: None)
    again.base_url = "http://127.0.0.1:1"
    loaded = again.get(session.id)
    assert loaded is not None and loaded.state == "ended" and loaded.archived
    assert [e.utterance.text for e in loaded.log.since(0)] == ["前回の話"]
    again.resume(session.id, 80, 24)
    assert loaded.state == "live" and not loaded.archived
    assert launched[0][1:3] == ["--resume", "c-1"]
    assert [r.kind for r in loaded.pending] == ["resumed"]
    say(loaded, "続きです")
    assert loaded.log.last_seq == 2
    lines = (loaded.dir / "transcript.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    again.shutdown()


def test_only_saved_conversations_are_resumed(tmp_path: Path, monkeypatch) -> None:
    from volvex.session.agents import saved_conversation

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    (tmp_path / "projects" / "folder").mkdir(parents=True)
    (tmp_path / "projects" / "folder" / "c-1.jsonl").write_text("{}", encoding="utf-8")
    assert saved_conversation("claude", "c-1", "", 0) == "c-1"
    assert saved_conversation("claude", "c-2", "", 0) == ""  # no message yet: not saved

    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    day = tmp_path / "sessions" / "2026" / "12" / "17"
    day.mkdir(parents=True)
    for name, marker in (("a", "Volvex session other"), ("b", "Volvex session m1")):
        meta = {"type": "session_meta", "payload": {"id": f"id-{name}"}}
        text = json.dumps(meta) + "\n" + json.dumps({"text": marker}) + "\n"
        (day / f"rollout-{name}.jsonl").write_text(text, encoding="utf-8")
    assert saved_conversation("codex", "", "Volvex session m1", 0) == "id-b"
    assert saved_conversation("codex", "", "Volvex session m1", time.time() + 60) == ""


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
