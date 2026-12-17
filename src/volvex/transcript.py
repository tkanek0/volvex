"""Utterance logs: the in-memory session log and the console/JSONL writer."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from types import TracebackType
from typing import Self, TextIO


@dataclass(frozen=True)
class Utterance:
    """One transcribed utterance.

    Attributes:
        speaker: ``me`` or ``others`` (by input source, not diarization).
        text: Transcript.
        started_at: Wall-clock start of speech.
        ended_at: Wall-clock end of speech.
        transcribed_at: Wall-clock time the transcript became available.
        asr_seconds: Time spent in the transcriber itself.
    """

    speaker: str
    text: str
    started_at: float
    ended_at: float
    transcribed_at: float
    asr_seconds: float

    @property
    def latency(self) -> float:
        """Seconds from end of speech to transcript (includes VAD silence wait and queueing)."""
        return self.transcribed_at - self.ended_at


@dataclass(frozen=True)
class LoggedUtterance:
    """An utterance with its position in the session log.

    Attributes:
        seq: 1-based sequence number, increasing in order of arrival.
        utterance: The utterance.
    """

    seq: int
    utterance: Utterance

    def to_line(self) -> str:
        """Format as ``[HH:MM:SS] speaker: text`` for agents."""
        clock = datetime.fromtimestamp(self.utterance.started_at).strftime("%H:%M:%S")
        return f"[{clock}] {self.utterance.speaker}: {self.utterance.text}"

    def to_markdown(self) -> str:
        """Format as one Markdown list line (newlines in the text are flattened)."""
        clock = datetime.fromtimestamp(self.utterance.started_at).strftime("%H:%M:%S")
        text = " ".join(self.utterance.text.split())
        return f"- [{clock}] **{self.utterance.speaker}**: {text}"

    def to_dict(self) -> dict[str, object]:
        """Serialize for the UI."""
        return {"seq": self.seq, **asdict(self.utterance)}


class SessionLog:
    """Thread-safe in-memory log of a session, mirrored to JSONL and Markdown files.

    Speakers are ``me`` and ``others`` (from audio) and ``ai`` (what the agent said). An
    existing JSONL file is read back, and new utterances continue it (a resumed session).
    Each append opens the files briefly, so ended sessions hold no open files.

    Args:
        jsonl: JSONL file to read and append to, or ``None``.
        markdown: Human-readable transcript to append to, or ``None``.
        title: Session title for the Markdown header.
        started_at: Session start (wall clock) for the Markdown header.
    """

    def __init__(
        self,
        jsonl: Path | None,
        markdown: Path | None = None,
        title: str = "Session",
        started_at: float | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._jsonl = jsonl
        self._markdown = markdown
        self._items = [
            LoggedUtterance(seq, utterance) for seq, utterance in enumerate(_read(jsonl), 1)
        ]
        if markdown is not None and not markdown.exists():
            markdown.parent.mkdir(parents=True, exist_ok=True)
            started = datetime.fromtimestamp(started_at or time.time())
            header = [f"# {title}", "", f"Started: {started:%Y-%m-%d %H:%M}", ""]
            markdown.write_text("\n".join(header) + "\n", encoding="utf-8")
        self._listeners: list[Callable[[LoggedUtterance], None]] = []

    def subscribe(self, listener: Callable[[LoggedUtterance], None]) -> None:
        """Register a callback invoked (on the appending thread) for each new entry.

        Args:
            listener: Callback receiving the new entry.
        """
        self._listeners.append(listener)

    def append(self, utterance: Utterance) -> LoggedUtterance:
        """Add an utterance and notify subscribers.

        Args:
            utterance: The utterance to add.

        Returns:
            The logged entry.
        """
        with self._lock:
            entry = LoggedUtterance(seq=len(self._items) + 1, utterance=utterance)
            self._items.append(entry)
            if self._jsonl is not None:
                with self._jsonl.open("a", encoding="utf-8") as file:
                    file.write(_record(utterance) + "\n")
            if self._markdown is not None:
                with self._markdown.open("a", encoding="utf-8") as file:
                    file.write(entry.to_markdown() + "\n")
        for listener in self._listeners:
            listener(entry)
        return entry

    def since(self, seq: int) -> list[LoggedUtterance]:
        """Entries with a sequence number greater than ``seq``.

        Args:
            seq: Last sequence number already seen (0 for all).

        Returns:
            Newer entries in order.
        """
        with self._lock:
            return self._items[seq:]

    def recent(self, limit: int) -> list[LoggedUtterance]:
        """The last ``limit`` entries.

        Args:
            limit: Maximum number of entries.

        Returns:
            Entries in order.
        """
        with self._lock:
            return self._items[-limit:] if limit > 0 else []

    @property
    def last_seq(self) -> int:
        """Sequence number of the newest entry (0 if empty)."""
        with self._lock:
            return len(self._items)


def _record(utterance: Utterance) -> str:
    """One JSONL line for an utterance."""
    return json.dumps(
        {**asdict(utterance), "latency": round(utterance.latency, 3)}, ensure_ascii=False
    )


def _read(jsonl: Path | None) -> list[Utterance]:
    """Utterances of a JSONL file written by ``_record`` (none if it does not exist)."""
    if jsonl is None or not jsonl.exists():
        return []
    fields = Utterance.__dataclass_fields__
    with jsonl.open(encoding="utf-8") as file:
        records = [json.loads(line) for line in file if line.strip()]
    return [Utterance(**{k: v for k, v in r.items() if k in fields}) for r in records]


class TranscriptLog:
    """Sink for utterances.

    Args:
        path: JSONL file to append to, or ``None`` for console only.
        echo: Whether to print each utterance to the console.
    """

    def __init__(self, path: Path | None, echo: bool = True) -> None:
        self._echo = echo
        self._file: TextIO | None = None
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            self._file = path.open("a", encoding="utf-8")

    def append(self, utterance: Utterance) -> None:
        """Print an utterance and persist it.

        Args:
            utterance: The utterance to record.
        """
        if self._echo:
            clock = datetime.fromtimestamp(utterance.started_at).strftime("%H:%M:%S")
            print(
                f"[{clock}] {utterance.speaker:<6} ({utterance.latency:4.1f}s) {utterance.text}",
                flush=True,
            )
        if self._file is not None:
            self._file.write(_record(utterance) + "\n")
            self._file.flush()

    def close(self) -> None:
        """Close the underlying file."""
        if self._file is not None:
            self._file.close()
            self._file = None

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
