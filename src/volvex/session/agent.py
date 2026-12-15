"""An agent process in a PTY: output capture, screen model, and safe typing."""

from __future__ import annotations

import contextlib
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import pyte

from volvex.config import AgentPreset
from volvex.session import pty
from volvex.session.agents import TRAITS, AgentTraits

AgentState = Literal["running", "exited"]

_REPLAY_LIMIT = 2_000_000
"""Characters of terminal output kept for clients that connect later."""

_IDLE_STABLE = 1.5
"""Seconds the prompt must stay idle before Volvex types into it. Screens are drawn in
pieces, so a prompt glimpsed mid-redraw (e.g. before a trust dialog) must not count."""

_OUTPUT_QUIET = 0.5
"""Seconds without any output required before typing."""

_SUBMIT_CHECK_DELAY = 1.5
"""Seconds after Enter before checking that the message actually left the input box."""

_SUBMIT_GIVE_UP = 10.0
"""Seconds after which Volvex stops pressing Enter for a message stuck in the input box."""

_USER_QUIET = 3.0
"""Seconds since the user's last keystroke before Volvex may type into the terminal."""

_NOT_TYPING = frozenset({"\x1b[I", "\x1b[O"})
"""Terminal input that is not typing: focus in / focus out reports."""


class _DimScreen(pyte.Screen):
    """A pyte screen that keeps the "dim" attribute (SGR 2), which pyte drops.

    Agents draw placeholders in the input box dimmed; telling them from typed text
    needs it. Dim is stored in the cell's ``blink`` flag, which Volvex never needs.
    """

    def select_graphic_rendition(self, *attrs: int, **kwargs: object) -> None:
        mapped: list[int] = []
        i = 0
        while i < len(attrs):
            attr = attrs[i]
            if attr in (38, 48):  # extended colour: copy its arguments untouched
                length = {5: 3, 2: 5}.get(attrs[i + 1] if i + 1 < len(attrs) else -1, 1)
                mapped.extend(attrs[i : i + length])
                i += length
                continue
            if attr == 2:
                mapped.append(5)
            elif attr == 22:  # "normal intensity" ends both bold and dim
                mapped.extend((22, 25))
            elif attr not in (5, 25):  # real blink is ignored
                mapped.append(attr)
            i += 1
        if attrs and not mapped:
            return
        super().select_graphic_rendition(*mapped, **kwargs)


class AgentProcess:
    """A running agent TUI.

    Output is read on a background thread and passed to ``on_output``; when the
    process ends, ``on_exit`` is called.

    Args:
        preset: How the agent was launched.
        argv: Full command line.
        cwd: Working directory.
        cols: Initial terminal width.
        rows: Initial terminal height.
        on_output: Receives decoded output chunks.
        on_exit: Called once the process has ended.
    """

    def __init__(
        self,
        preset: AgentPreset,
        argv: list[str],
        cwd: Path,
        cols: int,
        rows: int,
        on_output: Callable[[str], None],
        on_exit: Callable[[], None],
    ) -> None:
        self.preset = preset
        self.traits: AgentTraits = TRAITS[preset.kind]
        self.state: AgentState = "running"
        self._on_output = on_output
        self._on_exit = on_exit
        self._lock = threading.Lock()
        self._screen = _DimScreen(cols, rows)
        self._stream = pyte.Stream(self._screen)
        self._replay: deque[str] = deque()
        self._replay_size = 0
        self._last_output_at = time.time()
        self._idle_since: float | None = None
        self._user_input_at = 0.0
        self._process = pty.spawn(argv, cwd=cwd, cols=cols, rows=rows)
        threading.Thread(target=self._read_loop, name="pty-reader", daemon=True).start()

    # ---- output ------------------------------------------------------------------------

    def _read_loop(self) -> None:
        try:
            while True:
                data = self._process.read(65536)
                if data:
                    self._feed(data)
                    self._on_output(data)
        except EOFError:
            pass
        finally:
            self.state = "exited"
            self._on_exit()

    def _feed(self, data: str) -> None:
        with self._lock:
            self._last_output_at = time.time()
            # An exotic escape sequence must not kill the session.
            with contextlib.suppress(Exception):
                self._stream.feed(data)
            self._replay.append(data)
            self._replay_size += len(data)
            while self._replay_size > _REPLAY_LIMIT and len(self._replay) > 1:
                self._replay_size -= len(self._replay.popleft())

    def replay(self) -> str:
        """Output kept for clients that attach later."""
        with self._lock:
            return "".join(self._replay)

    def _lines(self) -> list[str]:
        # pyte's Screen.display raises IndexError on cells with empty data that do not
        # follow a wide character (seen with Codex output), so render the cells directly.
        # A wide character's trailing cell holds "", so plain joining is correct.
        with self._lock:
            screen = self._screen
            return [
                "".join(screen.buffer[y][x].data for x in range(screen.columns))
                for y in range(screen.lines)
            ]

    def _cells(self) -> list[list[tuple[str, bool, str]]]:
        """Screen cells as (text, dim, foreground colour)."""
        with self._lock:
            screen = self._screen
            return [
                [
                    (cell.data, cell.blink, cell.fg)
                    for cell in (screen.buffer[y][x] for x in range(screen.columns))
                ]
                for y in range(screen.lines)
            ]

    # ---- screen ------------------------------------------------------------------------

    def shows_dialog(self) -> bool:
        """Whether a dialog that only a human may answer is visible."""
        return bool(self.traits.modal.search("\n".join(self._lines())))

    def idle(self) -> bool:
        """Whether the agent has been waiting at its prompt for a while. Call periodically."""
        now = time.time()
        if self.state != "running" or not self.traits.is_idle(self._lines()):
            self._idle_since = None
            return False
        if self._idle_since is None:
            self._idle_since = now
        return (
            now - self._idle_since >= _IDLE_STABLE and now - self._last_output_at >= _OUTPUT_QUIET
        )

    def ready_for_input(self) -> bool:
        """Whether Volvex may type into the terminal now. Call periodically.

        Besides being idle, the user must not have typed for a few seconds and the
        input box must be empty, so Volvex's message never mixes with the user's text.
        """
        return (
            self.idle()
            and not self.user_typing()
            and self.traits.input_empty(self._cells()) is True
        )

    def user_typing(self) -> bool:
        """Whether the user typed into the terminal in the last few seconds."""
        return time.time() - self._user_input_at < _USER_QUIET

    # ---- input -------------------------------------------------------------------------

    def user_input(self, data: str) -> None:
        """Send what the user typed in the terminal pane, noting the time.

        Args:
            data: Keystrokes or pasted text from the terminal pane.
        """
        if data not in _NOT_TYPING:
            self._user_input_at = time.time()
        self.write(data)

    def write(self, data: str) -> None:
        """Send raw input to the terminal (ignored once exited)."""
        if self.state == "running":
            with contextlib.suppress(EOFError):
                self._process.write(data)

    def submit(self, message: str, marker: str) -> bool:
        """Paste ``message`` into the prompt and press Enter. Call only when ready.

        Args:
            message: Text to send.
            marker: Text from the message's first line, used to detect that the
                message is still sitting unsent in the input line.

        Returns:
            False if a dialog appeared after pasting; Enter was then not pressed.
        """
        self.write("\x1b[200~" + message + "\x1b[201~")
        time.sleep(self.traits.submit_delay)
        if self.shows_dialog():
            return False  # never let our Enter answer a dialog
        self.write("\r")
        # Codex on Windows reads a long paste as fast typing and may take the Enter as a
        # line break: press Enter again while the message still sits in the input box.
        deadline = time.time() + _SUBMIT_GIVE_UP
        while time.time() < deadline:
            time.sleep(_SUBMIT_CHECK_DELAY)
            if (
                not self.traits.input_contains(self._lines(), marker)
                or self.shows_dialog()
                or self.user_typing()  # the input box may now hold the user's text too
            ):
                break
            self.write("\r")
        return True

    def request_exit(self) -> None:
        """Ask the agent to quit via its own command (it may still be busy)."""
        self.write(self.traits.exit_command)
        time.sleep(self.traits.submit_delay)
        self.write("\r")

    def resize(self, cols: int, rows: int) -> None:
        """Resize the PTY and the screen model."""
        with self._lock:
            self._screen.resize(rows, cols)
        if self.state == "running":
            with contextlib.suppress(Exception):
                self._process.setwinsize(rows, cols)

    def terminate(self) -> None:
        """Kill the process."""
        if self.state == "running":
            with contextlib.suppress(Exception):
                self._process.terminate(force=True)
