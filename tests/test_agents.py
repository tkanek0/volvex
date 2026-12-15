import pyte
import pytest

from volvex.session.agent import _DimScreen
from volvex.session.agents import TRAITS

RULE = "─" * 30


def _cells(text: str) -> list[list[tuple[str, bool, str]]]:
    screen = _DimScreen(40, 8)
    pyte.Stream(screen).feed(text)
    return [
        [(c.data, c.blink, c.fg) for c in (screen.buffer[y][x] for x in range(40))]
        for y in range(8)
    ]


@pytest.mark.parametrize(
    ("screen", "empty"),
    [
        (f"{RULE}\r\n❯ \r\n{RULE}", True),
        (f"{RULE}\r\n❯ \x1b[2mType here\x1b[22m\r\n{RULE}", True),
        (f"{RULE}\r\n❯ \x1b[38;2;153;153;153mfix the lint errors\x1b[0m\r\n{RULE}", True),
        (f'{RULE}\r\n❯ Try "how do I log an error?"\r\n{RULE}', True),
        (f"{RULE}\r\n❯ hello\r\n{RULE}", False),
        (f"❯ earlier message\r\n{RULE}\r\n❯ \r\n{RULE}", True),
        ("no input box", None),
    ],
)
def test_claude_input_empty(screen: str, empty: bool | None) -> None:
    assert TRAITS["claude"].input_empty(_cells(screen)) is empty


def test_codex_input_empty() -> None:
    codex = TRAITS["codex"]
    assert codex.input_empty(_cells("› \x1b[2mAsk Codex\x1b[22m\r\n\r\n")) is True
    assert codex.input_empty(_cells("› draft\r\n\r\n")) is False
