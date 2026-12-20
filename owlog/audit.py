"""Append-only command log. Bodies and credential text are not written."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from owlog.errors import Exit, OwlogError
from owlog.lock import exclusive
from owlog.paths import audit_file
from owlog.platform_compat import (
    IS_WINDOWS,
    is_link_or_reparse,
    is_symlink_open_error,
    open_nofollow_flags,
    read_tail_byte,
    set_fd_mode,
)
from owlog.security import (
    ensure_dir,
    looks_like_credential,
    open_verified_read,
    refuse_symlinks_under_home,
    verify_memory_path,
    verify_open_file_fd,
)


def append(
    home: Path,
    *,
    command: str,
    project_id: str | None,
    record_id: str | None,
    title: str | None,
    paths: list[str],
    exit_code: int,
    dedup: bool = False,
    actor: str = "user",
) -> None:
    stored_title = title
    if title is not None and looks_like_credential(title):
        stored_title = None
    line = {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "command": command,
        "actor": actor if actor in {"user", "agent"} else "user",
        "project_id": project_id,
        "record_id": record_id,
        "title": stored_title,
        "paths": paths,
        "exit_code": exit_code,
        "secret_override": False,
        "dedup": dedup,
    }
    encoded = (json.dumps(line, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    with exclusive(home):
        _append_line(home, encoded)


def confirmed_ids(home: Path) -> set[str]:
    path = audit_file(home)
    if is_link_or_reparse(path):
        raise OwlogError(Exit.PATH, "Refusing a symlinked audit log.")
    if not path.exists():
        return set()
    verify_memory_path(home, path)
    found: set[str] = set()
    try:
        with open_verified_read(home, path) as handle:
            for raw in handle:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    item = json.loads(raw)
                except (json.JSONDecodeError, UnicodeError):
                    continue
                if not isinstance(item, dict) or item.get("command") != "remember" or item.get("exit_code") != 0:
                    continue
                record_id = item.get("record_id")
                if isinstance(record_id, str):
                    found.add(record_id)
    except FileNotFoundError:
        return set()
    return found


def _append_line(home: Path, encoded: bytes) -> None:
    ensure_dir(home)
    path = audit_file(home)
    refuse_symlinks_under_home(home, path)
    if is_link_or_reparse(path):
        raise OwlogError(Exit.PATH, "Refusing a symlinked audit log.")
    # Append-only open (never O_TRUNC) so post-open verification runs before any write.
    flags = open_nofollow_flags(os.O_APPEND | os.O_CREAT | os.O_RDWR)
    try:
        fd = os.open(path, flags, 0o600)
    except OSError as exc:
        if is_symlink_open_error(exc):
            raise OwlogError(Exit.PATH, "Refusing a symlinked audit log.") from exc
        raise OwlogError(Exit.INDEX, "The audit log could not be opened.") from exc
    # Single-owner descriptor: closefd=False keeps fd ownership in this try/finally.
    try:
        verify_open_file_fd(fd, path, home=home)
        set_fd_mode(fd, 0o600)
        size = os.fstat(fd).st_size
        with os.fdopen(fd, "ab", closefd=False) as stream:
            if size and read_tail_byte(fd, size) != b"\n":
                stream.write(b"\n")
            stream.write(encoded)
            stream.flush()
            os.fsync(fd)
    except OSError as exc:
        raise OwlogError(Exit.INDEX, "The audit log was not updated.") from exc
    finally:
        os.close(fd)
