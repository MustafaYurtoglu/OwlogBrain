"""Exclusive lock for writers. Same-process callers may nest it."""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from pathlib import Path

from owlog.errors import Exit, OwlogError
from owlog.platform_compat import (
    IS_WINDOWS,
    acquire_file_lock,
    is_link_or_reparse,
    is_symlink_open_error,
    open_nofollow_flags,
    release_file_lock,
    set_fd_mode,
    set_path_mode,
)
from owlog.security import ensure_memory_home, memory_creation_owner, verify_memory_home

_local = threading.local()


@contextmanager
def exclusive(home: Path, *, timeout: float | None = None):
    """Block other processes at ~/.owlog/.lock. A nested call in this thread reenters."""
    with memory_creation_owner():
        with _exclusive(home, timeout=timeout):
            yield


@contextmanager
def _exclusive(home: Path, *, timeout: float | None):
    home_key = os.path.abspath(home) if IS_WINDOWS else None
    depth = getattr(_local, "depth", 0)
    if depth:
        if IS_WINDOWS and _local.home_key != home_key:
            raise OwlogError(Exit.PATH, "A nested Windows memory lock must use the same home.")
        _local.depth = depth + 1
        try:
            yield
        finally:
            _local.depth -= 1
        return
    if is_link_or_reparse(home):
        raise OwlogError(Exit.PATH, "OWLOG_HOME must not be a symlink.")
    if IS_WINDOWS:
        ensure_memory_home(home)
        verify_memory_home(home)
    elif not home.exists():
        home.mkdir(parents=True, exist_ok=True)
        if is_link_or_reparse(home) or not home.is_dir():
            raise OwlogError(Exit.PATH, "OWLOG_HOME must not be a symlink.")
        set_path_mode(home, 0o700)
    elif not home.is_dir():
        raise OwlogError(Exit.PATH, "Memory home is not a directory.")
    lock_path = home / ".lock"
    if is_link_or_reparse(lock_path):
        raise OwlogError(Exit.PATH, "Refusing a symlinked lock file.")
    flags = open_nofollow_flags(os.O_RDWR | os.O_CREAT)
    try:
        fd = os.open(lock_path, flags, 0o600)
    except OSError as exc:
        if is_symlink_open_error(exc):
            raise OwlogError(Exit.PATH, "Refusing a symlinked lock file.") from exc
        raise OwlogError(Exit.PATH, "Unable to open the lock file.") from exc
    locked = False
    try:
        set_fd_mode(fd, 0o600)
        try:
            acquire_file_lock(fd, timeout=timeout)
        except TimeoutError as exc:
            raise OwlogError(Exit.INDEX, str(exc)) from exc
        except OSError as exc:
            raise OwlogError(Exit.PATH, "Unable to acquire exclusive file lock.") from exc
        locked = True
        _local.depth = 1
        _local.home_key = home_key
        try:
            yield
        finally:
            _local.depth = 0
            del _local.home_key
            if locked:
                release_file_lock(fd)
    finally:
        os.close(fd)
