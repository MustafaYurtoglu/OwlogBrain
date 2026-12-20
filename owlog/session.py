"""Explicit session dedup. A session does not survive compaction unless the caller keeps the id."""

from __future__ import annotations

import json
import re
from pathlib import Path

from owlog.atomic import atomic_write
from owlog.errors import Exit, OwlogError
from owlog.lock import exclusive
from owlog.paths import session_file, sessions_root
from owlog.platform_compat import is_link_or_reparse
from owlog.security import ensure_dir, open_verified_read, refuse_symlinks_under_home, verify_memory_path

_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def require_session(value: str) -> str:
    if not _ID.fullmatch(value):
        raise OwlogError(
            Exit.USAGE,
            "Session id must be 1-64 letters, digits, underscores, or hyphens.",
        )
    return value


def load_ids(home: Path, session_id: str) -> list[str]:
    """Return ids already returned in this session. Missing session is empty."""
    path = _checked(home, session_id)
    if not path.exists():
        return []
    try:
        with open_verified_read(home, path) as stream:
            data = json.loads(stream.read().decode("utf-8"))
        raw = data.get("ids", [])
    except FileNotFoundError:
        return []
    except (OSError, UnicodeError, json.JSONDecodeError, AttributeError) as exc:
        raise OwlogError(Exit.PATH, "Session file is unreadable.") from exc
    if not isinstance(raw, list):
        raise OwlogError(Exit.PATH, "Session file is unreadable.")
    return [item for item in raw if isinstance(item, str)]


def store_ids(home: Path, session_id: str, ids: list[str]) -> None:
    """Append ids that were actually included. Does not store memory text."""
    require_session(session_id)
    with exclusive(home):
        current = load_ids(home, session_id)
        for item in ids:
            if item not in current:
                current.append(item)
        _write(home, session_id, current)


def reset(home: Path, session_id: str) -> str:
    path = _checked(home, session_id)
    if not path.exists():
        return "absent"
    path.unlink()
    return "reset"


def _checked(home: Path, session_id: str) -> Path:
    require_session(session_id)
    path = session_file(home, session_id)
    if is_link_or_reparse(path):
        raise OwlogError(Exit.PATH, "Refusing a symlinked session file.")
    if home.exists():
        verify_memory_path(home, path if path.exists() else path.parent)
    return path


def _write(home: Path, session_id: str, ids: list[str]) -> None:
    ensure_dir(home)
    root = sessions_root(home)
    refuse_symlinks_under_home(home, root)
    ensure_dir(root)
    path = session_file(home, session_id)
    if is_link_or_reparse(path):
        raise OwlogError(Exit.PATH, "Refusing a symlinked session file.")
    payload = (json.dumps({"ids": ids}, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    atomic_write(path, payload, mode=0o600, verify_home=home)
