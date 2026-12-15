"""Per-agent differences: options LoopIn appends, and how to read the agent's screen.

LoopIn only appends options to the configured command, so wrappers that pass
arguments through behave exactly like the plain command.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from loopin.config import AgentKind

Cell = tuple[str, bool, str]
"""One screen cell: (text, dim, foreground colour)."""

MCP_SERVER_NAME = "loopin"
TOOL_NAMES = ("speak", "get_transcript")


@dataclass(frozen=True)
class AgentTraits:
    """How to read an agent's screen and drive its TUI.

    Attributes:
        prompt: Matches the input line of a prompt (not a numbered menu option).
        marker: The prompt character that starts the input line.
        busy: Matches text shown while the agent is working.
        modal: Matches dialogs that must be answered by a human (trust, update,
            approvals). LoopIn never types into those.
        submit_delay: Seconds to wait after a paste before Enter. On Windows the paste
            arrives as fast keystrokes, and Codex treats an Enter inside that burst as
            a newline of the paste.
        exit_command: Command that ends the agent gracefully.
    """

    prompt: re.Pattern[str]
    marker: str
    busy: re.Pattern[str]
    modal: re.Pattern[str]
    submit_delay: float
    exit_command: str

    def is_idle(self, lines: list[str]) -> bool:
        """Whether the screen shows a prompt waiting for input.

        Args:
            lines: Visible screen lines.

        Returns:
            True if a prompt line is visible and no busy marker or dialog is shown.
        """
        text = "\n".join(lines)
        if self.busy.search(text) or self.modal.search(text):
            return False
        return any(self.prompt.search(line) for line in lines)

    def input_empty(self, cells: list[list[Cell]]) -> bool | None:
        """Whether the input box holds no typed text (a dimmed placeholder is fine).

        The box is the bottom-most prompt line plus the lines under it up to a blank
        line (Codex) or a horizontal rule (Claude), which hold typed multi-line text.

        Args:
            cells: Screen cells, row by row.

        Returns:
            True if empty, False if it holds text, None if no input box is visible.
        """
        rows = ["".join(cell[0] for cell in row) for row in cells]
        prompt_rows = [y for y, text in enumerate(rows) if self.prompt.search(text)]
        if not prompt_rows:
            return None
        top = prompt_rows[-1]
        for y in range(top, len(cells)):
            text = rows[y]
            if y > top and (not text.strip() or text.lstrip().startswith("─")):
                break
            row = cells[y]
            if y == top:  # skip up to and including the prompt marker
                start = next((x for x, cell in enumerate(row) if cell[0] == self.marker), -1)
                row = row[start + 1 :]
            if any(data.strip(" \xa0") and not dim for data, dim, _ in row):
                return False
        return True

    def input_contains(self, lines: list[str], text: str) -> bool:
        """Whether ``text`` sits in the current input line (typed but not submitted).

        Only the bottom-most prompt line counts: Claude also shows earlier messages
        with the prompt marker.

        Args:
            lines: Visible screen lines.
            text: Text to look for.

        Returns:
            True if the current input line contains ``text``.
        """
        prompts = [line for line in lines if self.prompt.search(line)]
        return bool(prompts) and text in prompts[-1]


_MODAL = re.compile(
    r"enter to confirm|esc to cancel|enter to continue|enter continue|press enter|"
    r"do you want to|would you like to|trust this folder|update now",
    re.IGNORECASE,
)

TRAITS: dict[AgentKind, AgentTraits] = {
    "claude": AgentTraits(
        prompt=re.compile(r"^\s*❯[\s\xa0](?!\s*\d+\.)"),
        marker="❯",
        busy=re.compile(r"esc to interrupt", re.IGNORECASE),
        modal=_MODAL,
        submit_delay=0.3,
        exit_command="/exit",
    ),
    "codex": AgentTraits(
        prompt=re.compile(r"^\s*›\s(?!\s*\d+\.)"),
        marker="›",
        busy=re.compile(r"esc to interrupt", re.IGNORECASE),
        modal=_MODAL,
        submit_delay=1.0,
        exit_command="/quit",
    ),
}


def extra_args(kind: AgentKind, mcp_url: str, run_dir: Path, instructions: str) -> list[str]:
    """Options appended to the launch command.

    Args:
        kind: Agent kind.
        mcp_url: URL of LoopIn's MCP endpoint for this meeting (includes its secret).
        run_dir: Private directory for files passed to the agent.
        instructions: Meeting instructions added to the agent's system prompt.

    Returns:
        Arguments to append.
    """
    if kind == "claude":
        run_dir.mkdir(parents=True, exist_ok=True)
        mcp_file = run_dir / "mcp.json"
        mcp_file.write_text(
            json.dumps({"mcpServers": {MCP_SERVER_NAME: {"type": "http", "url": mcp_url}}}),
            encoding="utf-8",
        )
        prompt_file = run_dir / "instructions.md"
        prompt_file.write_text(instructions, encoding="utf-8")
        tools = ",".join(f"mcp__{MCP_SERVER_NAME}__{name}" for name in TOOL_NAMES)
        # --allowedTools takes several values: pass exactly one so that nothing after
        # it is swallowed.
        return [
            "--mcp-config",
            str(mcp_file),
            "--allowedTools",
            tools,
            "--append-system-prompt-file",
            str(prompt_file),
        ]
    prefix = f"mcp_servers.{MCP_SERVER_NAME}"
    args = ["-c", f"{prefix}.url={json.dumps(mcp_url)}"]
    for name in TOOL_NAMES:
        args += ["-c", f'{prefix}.tools.{name}.approval_mode="approve"']
    # A JSON string literal is also a valid TOML basic string.
    args += ["-c", f"developer_instructions={json.dumps(instructions)}"]
    return args
