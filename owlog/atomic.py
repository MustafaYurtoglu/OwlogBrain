"""Atomic file replace in the same directory."""

from __future__ import annotations

import os
import stat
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
from owlog.security import verify_open_file_fd


def _verify_staged_fd(fd: int, path: Path, verify_home: Path | None) -> None:
    if verify_home is not None:
        verify_open_file_fd(fd, path, home=verify_home)
        return
    try:
        st = os.fstat(fd)
    except OSError as exc:
        raise OwlogError(Exit.PATH, "Unable to verify opened file descriptor.") from exc
    if not stat.S_ISREG(st.st_mode):
        raise OwlogError(Exit.PATH, "Refusing to write to a non-regular file.")


def atomic_write(path: Path, data: bytes, mode: int = 0o600, *, verify_home: Path | None = None) -> None:
    """Write data via a temp file and atomic replace. The previous file stays until replace."""
    _refuse_symlink_target(path)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".owlog-tmp", dir=path.parent)
    tmp_path = Path(tmp_name)
    closed = False
    try:
        _verify_staged_fd(fd, tmp_path, verify_home)
        set_fd_mode(fd, mode)
        write_all(fd, data)
        os.fsync(fd)
        os.close(fd)
        closed = True
    except BaseException:
        if not closed:
            os.close(fd)
        tmp_path.unlink(missing_ok=True)
        raise
    try:
        if is_link_or_reparse(path) or is_link_or_reparse(path.parent):
            raise OwlogError(Exit.PATH, "Refusing to replace a symlink.")
        replace_with_retry(tmp_path, path, replace_fn=os.replace)
    except OwlogError:
        tmp_path.unlink(missing_ok=True)
        raise
    except OSError as exc:
        if is_retryable_replace_error(exc):
            tmp_path.unlink(missing_ok=True)
        raise
    set_path_mode(path, mode)


def atomic_create(path: Path, data: bytes, mode: int = 0o600, *, verify_home: Path | None = None) -> None:
    """Create path only when it is absent. An existing file is left unchanged."""
    _refuse_symlink_target(path)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".owlog-tmp", dir=path.parent)
    tmp_path = Path(tmp_name)
    closed = False
    try:
        _verify_staged_fd(fd, tmp_path, verify_home)
        set_fd_mode(fd, mode)
        write_all(fd, data)
        os.fsync(fd)
        os.close(fd)
        closed = True
    except BaseException:
        if not closed:
            os.close(fd)
        tmp_path.unlink(missing_ok=True)
        raise
    try:
        if is_link_or_reparse(path) or is_link_or_reparse(path.parent):
            raise OwlogError(Exit.PATH, "Refusing to replace a symlink.")
        os.link(tmp_path, path)
    except FileExistsError as exc:
        raise OwlogError(Exit.PATH, "Refusing to overwrite an existing memory file.") from exc
    except OSError as exc:
        if not is_hardlink_unsupported_error(exc):
            raise
        _exclusive_create_fallback(path, data, mode, verify_home=verify_home)
    finally:
        tmp_path.unlink(missing_ok=True)
    set_path_mode(path, mode)


def _exclusive_create_fallback(path: Path, data: bytes, mode: int, *, verify_home: Path | None = None) -> None:
    """Windows non-NTFS fallback using O_CREAT | O_EXCL so an existing file is never overwritten."""
    # O_RDWR ensures FILE_READ_ATTRIBUTES and READ_CONTROL are available for post-open verification.
    flags = open_nofollow_flags(os.O_CREAT | os.O_EXCL | os.O_RDWR)
    try:
        fd = os.open(path, flags, mode)
    except FileExistsError as exc:
        raise OwlogError(Exit.PATH, "Refusing to overwrite an existing memory file.") from exc
    closed = False
    try:
        _verify_staged_fd(fd, path, verify_home)
        set_fd_mode(fd, mode)
        write_all(fd, data)
        os.fsync(fd)
        os.close(fd)
        closed = True
    except BaseException:
        if not closed:
            os.close(fd)
        path.unlink(missing_ok=True)
        raise


def _refuse_symlink_target(path: Path) -> None:
    if is_link_or_reparse(path):
        raise OwlogError(Exit.PATH, "Refusing to replace a symlink.")
    if is_link_or_reparse(path.parent):
        raise OwlogError(Exit.PATH, "Refusing to write through a symlink directory.")
    path.parent.mkdir(parents=True, exist_ok=True)
    if is_link_or_reparse(path.parent):
        raise OwlogError(Exit.PATH, "Refusing to write through a symlink directory.")
