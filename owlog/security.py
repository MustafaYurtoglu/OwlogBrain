"""Path confinement, symlink refusal, and crude credential checks.

Pattern checks miss many secrets. Filesystem modes do not stop the same
user account: any process that can write ~/.owlog can append the audit log
and forge a record. Phase 1 does not execute text stored in memory.
"""

from __future__ import annotations

import os
import re
import stat
from contextlib import contextmanager
from pathlib import Path

from owlog.errors import Exit, OwlogError
from owlog.platform_compat import (
    IS_WINDOWS,
    has_windows_unsafe_component,
    is_link_or_reparse,
    is_symlink_open_error,
    open_nofollow_flags,
    path_is_within_or_equal,
    same_canonical_path,
    set_path_mode,
    validate_absolute_root_path,
)

PROJECT_ID_RE = re.compile(r"^path-[0-9a-f]{16}$")
RECORD_ID_RE = re.compile(r"^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{6}$")

_PEM = "-----BEGIN "
_AWS = re.compile(r"AKIA[0-9A-Z]{16}")
_GITHUB = re.compile(r"(?:ghp_|github_pat_)[A-Za-z0-9_]+")
_SLACK = re.compile(r"xox[bpas]-[A-Za-z0-9-]+")
_ASSIGNED = re.compile(
    r"(?i)(?:api[_-]?key|secret|password|token)\s*[:=]\s*\S{8,}"
)

SECRET_MESSAGE = (
    "Refused: the text looks like a credential. "
    "Pattern matching does not catch every secret. Nothing was stored."
)

MAX_BODY_CHARS = 100_000
MAX_TITLE_CHARS = 200
MAX_QUERY_CHARS = 500


def looks_like_credential(*parts: str) -> bool:
    """Return True when any part matches the crude patterns. Never return the match."""
    for part in parts:
        if not part:
            continue
        if _PEM in part or _AWS.search(part) or _GITHUB.search(part):
            return True
        if _SLACK.search(part) or _ASSIGNED.search(part):
            return True
    return False


def require_project_id(value: str) -> str:
    if not PROJECT_ID_RE.fullmatch(value):
        raise OwlogError(Exit.PATH, "Invalid project id.")
    return value


def require_record_id(value: str) -> str:
    if not RECORD_ID_RE.fullmatch(value):
        raise OwlogError(Exit.PATH, "Invalid memory id.")
    return value


def default_home() -> Path:
    path = Path("~/.owlog").expanduser()
    if is_link_or_reparse(path):
        raise OwlogError(Exit.PATH, "OWLOG_HOME must not be a symlink.")
    check_memory_home_path(path)
    return path.resolve(strict=False)


def resolve_home(raw: str | None) -> Path:
    raw_text = raw if raw else os.environ.get("OWLOG_HOME", "~/.owlog")
    path = Path(raw_text).expanduser()
    if path.is_absolute():
        problem = validate_absolute_root_path(path)
        if problem is not None:
            raise OwlogError(Exit.PATH, problem)
    elif raw_text:
        problem = validate_absolute_root_path(raw_text) if (":" in raw_text or raw_text.startswith(("\\\\", "//"))) else None
        if problem is not None:
            raise OwlogError(Exit.PATH, problem)
    if is_link_or_reparse(path):
        raise OwlogError(Exit.PATH, "OWLOG_HOME must not be a symlink.")
    check_memory_home_path(path)
    resolved = path.resolve(strict=False)
    problem = validate_absolute_root_path(resolved)
    if problem is not None:
        raise OwlogError(Exit.PATH, problem)
    return resolved


def resolve_directory(raw: Path) -> tuple[Path, bool]:
    """Return the resolved directory and whether the requested path was a symlink/reparse point."""
    raw_text = os.fspath(raw)
    if raw.is_absolute() or raw_text.startswith(("\\\\", "//")) or (len(raw_text) >= 2 and raw_text[1] == ":"):
        problem = validate_absolute_root_path(raw_text)
        if problem is not None:
            raise OwlogError(Exit.PATH, problem)
    if not raw.exists():
        raise OwlogError(Exit.PATH, "Directory does not exist.")
    requested_symlink = is_link_or_reparse(raw)
    resolved = raw.resolve(strict=True)
    if not resolved.is_dir():
        raise OwlogError(Exit.PATH, "Path is not a directory.")
    problem = validate_absolute_root_path(resolved)
    if problem is not None:
        raise OwlogError(Exit.PATH, problem)
    if resolved == Path(resolved.anchor):
        raise OwlogError(Exit.PATH, "Refusing the filesystem root.")
    return resolved, requested_symlink


def refuse_overlapping_home(project: Path, home: Path) -> None:
    if (
        project == home
        or home.is_relative_to(project)
        or project.is_relative_to(home)
        or path_is_within_or_equal(project, home)
        or path_is_within_or_equal(home, project)
    ):
        raise OwlogError(
            Exit.PATH,
            "The project directory must not contain or sit inside OWLOG_HOME.",
        )


def ensure_dir(path: Path) -> None:
    if is_link_or_reparse(path):
        raise OwlogError(Exit.PATH, "Refusing a symlink directory.")
    path.mkdir(parents=True, exist_ok=True)
    if is_link_or_reparse(path) or not path.is_dir():
        raise OwlogError(Exit.PATH, "Refusing a symlink directory.")
    set_path_mode(path, 0o700)


def verify_posix_ancestors(home: Path, *, stat_fn=None, geteuid_fn=None) -> None:
    """Verify existing POSIX ancestors of home against cross-user replacement.

    Checks UID ownership (current user or root), directory type, and writable mode bits
    with sticky-directory semantics. Group-writable directories without the sticky bit are
    rejected even when owned by the current user or root (a shared group still allows
    other members to rename or replace children).

    Platform limitation: standard-library ``os.stat`` inspects POSIX mode bits and UIDs
    only; it does not inspect POSIX.1e or macOS extended ACLs (``chmod +a`` / ``setfacl``).
    """
    stat_call = os.lstat if stat_fn is None else stat_fn
    euid_call = getattr(os, "geteuid", None) if geteuid_fn is None else geteuid_fn
    if euid_call is None:
        raise OwlogError(Exit.PATH, "Cannot verify POSIX ancestor ownership on this platform.")
    euid = euid_call()
    # Inspect unresolved ancestors first so a foreign-owned symlink cannot be hidden by resolve().
    # Root-owned OS aliases such as macOS /tmp -> private/tmp and /var -> private/var remain allowed.
    for raw_ancestor in home.parents:
        try:
            raw_st = stat_call(raw_ancestor)
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise OwlogError(Exit.PATH, "Cannot verify POSIX ancestor directory permissions.") from exc
        if stat.S_ISLNK(raw_st.st_mode) and raw_st.st_uid not in {euid, 0}:
            raise OwlogError(Exit.PATH, "Refusing an OWLOG_HOME symlink ancestor owned by another user.")
    resolved = home.resolve(strict=False)
    for ancestor in resolved.parents:
        try:
            st = stat_call(ancestor)
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise OwlogError(Exit.PATH, "Cannot verify POSIX ancestor directory permissions.") from exc
        if not stat.S_ISDIR(st.st_mode):
            raise OwlogError(Exit.PATH, "Memory home ancestor is not a directory.")
        if st.st_uid not in {euid, 0}:
            raise OwlogError(Exit.PATH, "Refusing an OWLOG_HOME ancestor owned by another user.")
        mode = stat.S_IMODE(st.st_mode)
        sticky = bool(mode & stat.S_ISVTX)
        if mode & (stat.S_IWGRP | stat.S_IWOTH) and not sticky:
            raise OwlogError(
                Exit.PATH,
                "Refusing an OWLOG_HOME under a group- or world-writable non-sticky ancestor directory.",
            )


def _ensure_posix_home(home: Path) -> None:
    """Create missing POSIX home directories step-by-step with mode 0700 without mutating foreign dirs."""
    verify_posix_ancestors(home)
    euid = os.geteuid()
    resolved = home.resolve(strict=False)
    parents = list(resolved.parents)
    ancestor_idx = next((idx for idx, parent in enumerate(parents) if parent.exists()), None)
    if ancestor_idx is None:
        raise OwlogError(Exit.PATH, "Cannot locate an existing ancestor for OWLOG_HOME.")
    steps = list(reversed([resolved, *parents[:ancestor_idx]]))
    for idx, step in enumerate(steps):
        is_leaf = idx == len(steps) - 1
        if is_link_or_reparse(step):
            raise OwlogError(Exit.PATH, "OWLOG_HOME must not be a symlink.")
        try:
            os.mkdir(step, 0o700)
        except FileExistsError:
            pass
        try:
            st = os.lstat(step)
        except OSError as exc:
            raise OwlogError(Exit.PATH, "Unable to verify OWLOG_HOME directory.") from exc
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            raise OwlogError(Exit.PATH, "OWLOG_HOME must not be a symlink.")
        if st.st_uid != euid:
            if is_leaf:
                raise OwlogError(Exit.PATH, "Refusing an OWLOG_HOME owned by another user.")
            if st.st_uid != 0:
                raise OwlogError(Exit.PATH, "Refusing an OWLOG_HOME ancestor owned by another user.")
        mode = stat.S_IMODE(st.st_mode)
        if is_leaf:
            if mode & 0o077:
                set_path_mode(step, 0o700)
        elif mode & (stat.S_IWGRP | stat.S_IWOTH) and not (mode & stat.S_ISVTX):
            raise OwlogError(
                Exit.PATH,
                "Refusing an OWLOG_HOME under a group- or world-writable non-sticky ancestor directory.",
            )


def check_memory_home_path(home: Path) -> None:
    if IS_WINDOWS:
        from owlog.windows_acl import check_home_path

        check_home_path(Path(os.path.abspath(home)))


def verify_memory_home(home: Path) -> None:
    if IS_WINDOWS:
        from owlog.windows_acl import verify_tree

        verify_tree(home)
    else:
        verify_posix_ancestors(home)


def ensure_memory_home(home: Path) -> None:
    if IS_WINDOWS:
        from owlog.windows_acl import ensure_private_home

        ensure_private_home(home)
    else:
        _ensure_posix_home(home)


@contextmanager
def memory_creation_owner():
    """Scope the Windows default owner to the current user for storage writes."""
    if IS_WINDOWS:
        from owlog.windows_acl import creation_owner

        with creation_owner():
            yield
    else:
        yield


def verify_open_file_fd(fd: int, expected: Path, *, home: Path | None = None) -> None:
    """Verify an already-open file descriptor before reading, writing, or locking.

    Borrows ``fd`` and never closes it; the caller retains descriptor ownership.
    """
    try:
        st = os.fstat(fd)
    except OSError as exc:
        raise OwlogError(Exit.PATH, "Unable to verify opened file descriptor.") from exc
    if not stat.S_ISREG(st.st_mode):
        raise OwlogError(Exit.PATH, "Refusing a non-regular file inside OWLOG_HOME.")
    if IS_WINDOWS:
        from owlog.windows_acl import verify_open_fd

        verify_open_fd(fd, expected, home=home)
    elif home is not None and hasattr(os, "geteuid"):
        if st.st_uid != os.geteuid():
            raise OwlogError(Exit.PATH, "Refusing a memory file owned by another user.")


@contextmanager
def open_verified_read(home: Path, path: Path):
    """Open a regular file inside OWLOG_HOME and verify the opened descriptor before yielding.

    Single-owner descriptor lifecycle: ``fd`` is closed directly on any failure prior to
    ``os.fdopen``, after which the returned binary stream owns and closes ``fd`` once.
    """
    refuse_symlinks_under_home(home, path)
    flags = open_nofollow_flags(os.O_RDONLY)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if is_symlink_open_error(exc):
            raise OwlogError(Exit.PATH, "Refusing a symlink inside OWLOG_HOME.") from exc
        raise
    stream = None
    try:
        verify_open_file_fd(fd, path, home=home)
        stream = os.fdopen(fd, "rb")
    except BaseException:
        if stream is None:
            os.close(fd)
        else:
            stream.close()
        raise
    with stream:
        yield stream


def verify_memory_path(home: Path, target: Path) -> None:
    """Check a private path used directly by a memory reader."""
    refuse_symlinks_under_home(home, target)
    if IS_WINDOWS:
        from owlog.windows_acl import verify_object

        check_memory_home_path(home)
        verify_object(home, home=True, missing_ok=True)
        current = target
        while current != home:
            verify_object(current, missing_ok=True)
            current = current.parent
    else:
        verify_posix_ancestors(home)


def refuse_symlinks_under_home(home: Path, target: Path) -> None:
    """Reject a symlink/junction/reparse point at target or any component between home and target.

    Parents of home are not inspected here. On macOS /tmp is a symlink, and a
    temporary home is allowed to live under it.
    """
    if is_link_or_reparse(home):
        raise OwlogError(Exit.PATH, "OWLOG_HOME must not be a symlink.")
    try:
        target.relative_to(home)
    except ValueError as exc:
        raise OwlogError(Exit.PATH, "Refusing a path outside OWLOG_HOME.") from exc
    if not path_is_within_or_equal(target, home):
        raise OwlogError(Exit.PATH, "Refusing a path outside OWLOG_HOME.")
    current = target
    while current != home:
        if is_link_or_reparse(current):
            raise OwlogError(Exit.PATH, "Refusing a symlink inside OWLOG_HOME.")
        parent = current.parent
        if parent == current:
            raise OwlogError(Exit.PATH, "Refusing a path outside OWLOG_HOME.")
        current = parent


def safe_child(root: Path, name: str) -> Path:
    """Join a single filename that cannot escape root or use unsafe Windows device/ADS names."""
    if name != Path(name).name or has_windows_unsafe_component(name):
        raise OwlogError(Exit.PATH, "Refusing a path that leaves the memory directory.")
    candidate = root / name
    if is_link_or_reparse(candidate):
        raise OwlogError(Exit.PATH, "Refusing a symlink inside the memory directory.")
    resolved = candidate.resolve(strict=False)
    if not same_canonical_path(resolved.parent, root.resolve()):
        raise OwlogError(Exit.PATH, "Refusing a path that leaves the memory directory.")
    return candidate
