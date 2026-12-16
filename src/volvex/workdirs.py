"""Working directories offered when a session starts.

The user picks one explicitly: from those used recently, those trusted in Claude Code or
Codex, or any other folder found with a simple folder browser.
"""

from __future__ import annotations

import json
import os
import string
import tomllib
from pathlib import Path
from typing import Any


def _claude_trusted() -> list[str]:
    """Folders whose trust dialog was accepted in Claude Code (``~/.claude.json``)."""
    base = os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home())
    try:
        projects = json.loads((Path(base) / ".claude.json").read_text(encoding="utf-8"))
    except OSError, ValueError:
        return []
    projects = projects.get("projects", {}) if isinstance(projects, dict) else {}
    return [
        path
        for path, info in projects.items()
        if isinstance(info, dict) and info.get("hasTrustDialogAccepted") is True
    ]


def _codex_trusted() -> list[str]:
    """Folders trusted in Codex (``[projects."<dir>"] trust_level = "trusted"``)."""
    base = os.environ.get("CODEX_HOME") or str(Path.home() / ".codex")
    try:
        config = tomllib.loads((Path(base) / "config.toml").read_text(encoding="utf-8"))
    except OSError, ValueError:
        return []
    return [
        path
        for path, info in config.get("projects", {}).items()
        if isinstance(info, dict) and info.get("trust_level") == "trusted"
    ]


def _offered(path: Path) -> bool:
    """Whether a trusted folder is a place to work: not hidden, not app data or temp."""
    home = Path.home()
    if any(part.startswith(".") for part in path.parts):
        return False  # e.g. ~/.ssh, ~/.volvex/sessions, ~/.config
    return not path.is_relative_to(home / "AppData")


def known_dirs(recent: list[str]) -> list[str]:
    """Existing folders to offer: the recent ones first, then the trusted ones, sorted.

    Args:
        recent: Working directories used recently, newest first.

    Returns:
        Folder paths without duplicates.
    """
    trusted = [p for p in map(_plain, _claude_trusted() + _codex_trusted()) if _offered(p)]
    seen: set[str] = set()
    result: list[str] = []
    for path in [*map(_plain, recent), *sorted(trusted, key=lambda p: str(p).lower())]:
        key = os.path.normcase(str(path))
        if key not in seen and path.is_dir():
            seen.add(key)
            result.append(str(path))
    return result


def _plain(path: str) -> Path:
    """The path without the Windows long-path prefix (``\\\\?\\``)."""
    return Path(path.removeprefix("\\\\?\\"))


def _roots() -> list[str]:
    """Where browsing starts: the home folder and, on Windows, every drive."""
    roots = [str(Path.home())]
    if os.name == "nt":
        roots += [f"{d}:\\" for d in string.ascii_uppercase if Path(f"{d}:\\").exists()]
    return roots


def list_dir(path: str) -> dict[str, Any]:
    """Subfolders of ``path`` for the folder browser ("" = the starting points).

    Args:
        path: Folder to list.

    Returns:
        ``path``, ``parent`` ("" = back to the starting points) and ``entries``
        (``{"name", "path"}`` of each visible subfolder).

    Raises:
        OSError: If the folder cannot be read.
    """
    if not path:
        return {"path": "", "parent": None, "entries": [{"name": r, "path": r} for r in _roots()]}
    folder = Path(path).resolve()
    names = sorted(
        (e.name for e in os.scandir(folder) if e.is_dir() and e.name[0] not in ".$"),
        key=str.lower,
    )
    return {
        "path": str(folder),
        "parent": str(folder.parent) if folder.parent != folder else "",
        "entries": [{"name": n, "path": str(folder / n)} for n in names],
    }
