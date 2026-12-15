"""Atomic file replace in the same directory."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from owlog.errors import Exit, OwlogError
from owlog.platform_compat import (
    is_hardlink_unsupported_error,
    is_link_or_reparse,
    is_retryable_replace_error,
    open_nofollow_flags,
    replace_with_retry,
    set_fd_mode,
    set_path_mode,
    write_all,
)


def atomic_write(path: Path, data: bytes, mode: int = 0o600) -> None:
    """Write data via a temp file and atomic replace. The previous file stays until replace."""
    _refuse_symlink_target(path)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".owlog-tmp", dir=path.parent)
    tmp_path = Path(tmp_name)
    try:
        set_fd_mode(fd, mode)
        write_all(fd, data)
        os.fsync(fd)
    except OSError:
        os.close(fd)
        tmp_path.unlink(missing_ok=True)
        raise
    os.close(fd)
    try:
        replace_with_retry(tmp_path, path, replace_fn=os.replace)
    except OSError as exc:
        if is_retryable_replace_error(exc):
            tmp_path.unlink(missing_ok=True)
        raise
    set_path_mode(path, mode)


def atomic_create(path: Path, data: bytes, mode: int = 0o600) -> None:
    """Create path only when it is absent. An existing file is left unchanged."""
    _refuse_symlink_target(path)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".owlog-tmp", dir=path.parent)
    tmp_path = Path(tmp_name)
    try:
        set_fd_mode(fd, mode)
        write_all(fd, data)
        os.fsync(fd)
    except OSError:
        os.close(fd)
        tmp_path.unlink(missing_ok=True)
        raise
    os.close(fd)
    try:
        os.link(tmp_path, path)
    except FileExistsError as exc:
        raise OwlogError(Exit.PATH, "Refusing to overwrite an existing memory file.") from exc
    except OSError as exc:
        if not is_hardlink_unsupported_error(exc):
            raise
        _exclusive_create_fallback(path, data, mode)
    finally:
        tmp_path.unlink(missing_ok=True)
    set_path_mode(path, mode)


def _exclusive_create_fallback(path: Path, data: bytes, mode: int) -> None:
    """Windows non-NTFS fallback using O_CREAT | O_EXCL so an existing file is never overwritten."""
    flags = open_nofollow_flags(os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        fd = os.open(path, flags, mode)
    except FileExistsError as exc:
        raise OwlogError(Exit.PATH, "Refusing to overwrite an existing memory file.") from exc
    try:
        set_fd_mode(fd, mode)
        write_all(fd, data)
        os.fsync(fd)
    except OSError:
        os.close(fd)
        path.unlink(missing_ok=True)
        raise
    os.close(fd)


def _refuse_symlink_target(path: Path) -> None:
    if is_link_or_reparse(path):
        raise OwlogError(Exit.PATH, "Refusing to replace a symlink.")
    if is_link_or_reparse(path.parent):
        raise OwlogError(Exit.PATH, "Refusing to write through a symlink directory.")
    path.parent.mkdir(parents=True, exist_ok=True)
    if is_link_or_reparse(path.parent):
        raise OwlogError(Exit.PATH, "Refusing to write through a symlink directory.")
