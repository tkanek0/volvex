"""Cross-platform pseudo terminal (ConPTY on Windows, Unix PTY elsewhere)."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Protocol

# Variables describing the launching process's own state. Passing them on would make
# an agent think it runs nested inside another Claude Code session.
_STRIPPED_ENV = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")


class Pty(Protocol):
    """Minimal PTY process interface shared by pywinpty and ptyprocess."""

    pid: int

    def read(self, size: int = ...) -> str:
        """Read decoded output; raises ``EOFError`` when the process is gone."""
        ...

    def write(self, data: str) -> int:
        """Write text to the terminal input."""
        ...

    def setwinsize(self, rows: int, cols: int) -> None:
        """Resize the terminal."""
        ...

    def isalive(self) -> bool:
        """Whether the process is still running."""
        ...

    def terminate(self, force: bool = ...) -> bool:
        """Terminate the process."""
        ...


def spawn(argv: list[str], cwd: Path, cols: int = 120, rows: int = 40) -> Pty:
    """Start ``argv`` in a new pseudo terminal.

    Args:
        argv: Command and arguments; the command is resolved on ``PATH``.
        cwd: Working directory.
        cols: Initial terminal width.
        rows: Initial terminal height.

    Returns:
        The running PTY process.

    Raises:
        FileNotFoundError: If the command is not found.
    """
    executable = shutil.which(argv[0])
    if executable is None:
        raise FileNotFoundError(f"command not found: {argv[0]}")
    argv = [executable, *argv[1:]]
    env = {k: v for k, v in os.environ.items() if k not in _STRIPPED_ENV}
    env.setdefault("TERM", "xterm-256color")
    if sys.platform == "win32":
        from winpty import PtyProcess

        return PtyProcess.spawn(argv, cwd=str(cwd), env=env, dimensions=(rows, cols))
    from ptyprocess import PtyProcessUnicode

    return PtyProcessUnicode.spawn(argv, cwd=str(cwd), env=env, dimensions=(rows, cols))
