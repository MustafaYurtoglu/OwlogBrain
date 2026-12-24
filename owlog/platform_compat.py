"""Minimal standard-library platform compatibility primitives for macOS and Windows.

Isolates OS-specific file locking, low-level binary I/O, bounded atomic
replacement retries, reparse-point/path security, portable SQLite read-only
URIs, launcher/shell quoting, Python/browser discovery, and optional process
memory measurements behind small interfaces.

Security note (Windows):
- ``os.chmod`` on Windows does not enforce owner-only NTFS ACLs; callers must
  not treat Windows permission calls as equivalent to POSIX ``0600``/``0700``.
- Native Windows integration verification (Phase 10.5.5 CI and Phase 10.5.6
  real-device testing) is still required before declaring Windows production
  support complete.
"""

from __future__ import annotations

import contextlib
import errno
import os
import re
import shutil
import stat
import sys
import threading
import time
from pathlib import Path, PurePath
from urllib.parse import quote

IS_WINDOWS = sys.platform == "win32"
IS_DARWIN = sys.platform == "darwin"

WINDOWS_ACL_LIMITATION = (
    "Windows os.chmod does not enforce owner-only NTFS ACLs; keep OWLOG_HOME "
    "inside a user-private profile directory."
)

_WIN_ERROR_INVALID_FUNCTION = 1
_WIN_ERROR_ACCESS_DENIED = 5
_WIN_ERROR_SHARING_VIOLATION = 32
_WIN_ERROR_LOCK_VIOLATION = 33
_WIN_ERROR_NOT_LOCKED = 158
_WIN_ERROR_IO_PENDING = 997

_LOCKFILE_FAIL_IMMEDIATELY = 0x00000001
_LOCKFILE_EXCLUSIVE_LOCK = 0x00000002
_LOCK_LEN_MAX = 0xFFFFFFFF

_FILE_ATTRIBUTE_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
_WINDOWS_RESERVED_DEVICES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(10)),
        *(f"LPT{i}" for i in range(10)),
        "COM¹",
        "COM²",
        "COM³",
        "LPT¹",
        "LPT²",
        "LPT³",
    }
)
_WINDOWS_INVALID_CHARS = frozenset('<>:"|?*')
_WINDOWS_DRIVE_ABS_RE = re.compile(r"^[A-Za-z]:[/\\]")
_WINDOWS_DRIVE_REL_RE = re.compile(r"^[A-Za-z]:(?![/\\])")


def _has_reparse_attribute(st: os.stat_result) -> bool:
    attrs = getattr(st, "st_file_attributes", 0)
    return bool(attrs & _FILE_ATTRIBUTE_REPARSE_POINT)


def is_link_or_reparse(
    path: Path,
    *,
    is_symlink_fn=None,
    is_junction_fn=None,
    lstat_fn=None,
) -> bool:
    """Return True if ``path`` is a POSIX symlink, Windows symlink, NTFS junction, or reparse point.

    Returns False when ``path`` does not exist. Fails closed (returns True) if
    ``lstat`` reports a reparse attribute or cannot verify a non-missing entry.
    """
    sym_check = (lambda p: p.is_symlink()) if is_symlink_fn is None else is_symlink_fn
    try:
        if sym_check(path):
            return True
    except OSError:
        return True

    if is_junction_fn is not None:
        try:
            if is_junction_fn(path):
                return True
        except OSError:
            return True
    elif hasattr(os.path, "isjunction"):
        try:
            if os.path.isjunction(path):
                return True
        except OSError:
            return True

    stat_call = os.lstat if lstat_fn is None else lstat_fn
    try:
        st = stat_call(path)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return True
    if stat.S_ISLNK(st.st_mode):
        return True
    return _has_reparse_attribute(st)


def is_reserved_windows_name(name: str) -> bool:
    """Return True if ``name`` matches a Windows reserved device name (with or without extension)."""
    if not name:
        return False
    cleaned = name.rstrip(" .")
    if not cleaned:
        return False
    stem = cleaned.split(".", 1)[0].rstrip(" ").upper()
    return stem in _WINDOWS_RESERVED_DEVICES


def has_windows_unsafe_component(name: str) -> bool:
    """Return True if a single path segment is unsafe or ambiguous on Windows or POSIX."""
    if not name or name in {".", ".."}:
        return True
    if "/" in name or "\\" in name or "\x00" in name:
        return True
    if any(ord(ch) < 32 for ch in name):
        return True
    if any(ch in _WINDOWS_INVALID_CHARS for ch in name):
        return True
    if name.endswith((" ", ".")):
        return True
    if is_reserved_windows_name(name):
        return True
    return False


def validate_relative_path(raw: str) -> tuple[str, ...] | None:
    """Validate an untrusted relative path string and return safe POSIX segments or None.

    Rejects POSIX/Windows absolute paths, UNC paths, device/extended namespaces,
    drive-relative paths (``C:foo``), rooted drive-less paths (``\\foo``),
    backslashes, home-tilde prefixes, traversal (``..``), ADS colons (``:``),
    reserved Windows device names, trailing spaces/dots, and control characters.
    """
    if not isinstance(raw, str):
        return None
    if not raw or "\x00" in raw or "\r" in raw or "\n" in raw or "\\" in raw:
        return None
    if raw.startswith(("/", "~")):
        return None
    if _WINDOWS_DRIVE_ABS_RE.match(raw) or _WINDOWS_DRIVE_REL_RE.match(raw):
        return None
    if ":" in raw:
        return None
    cleaned = raw
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if not cleaned or cleaned.endswith("/"):
        return None
    parts = cleaned.split("/")
    if any(has_windows_unsafe_component(part) for part in parts):
        return None
    return tuple(parts)


def validate_absolute_root_path(raw: str | PurePath, *, is_windows: bool | None = None) -> str | None:
    """Validate an absolute project/home root path. Returns an error message or None if valid.

    Allows legitimate macOS/POSIX roots (``/Users/...``) and Windows drive roots
    (``C:\\Users\\...``, ``D:/dev/...``). Rejects UNC paths, device namespaces,
    drive-relative paths, drive-less rooted Windows paths, ADS colons, reserved
    device segments, trailing spaces/dots, and NUL/control characters.
    """
    win = IS_WINDOWS if is_windows is None else is_windows
    text = os.fspath(raw)
    if not isinstance(text, str) or not text.strip():
        return "Path must not be empty."
    if "\x00" in text or any(ord(ch) < 32 for ch in text):
        return "Refusing a path containing NUL or control characters."
    if text.startswith(("\\\\.\\", "//./")):
        return "Refusing a Windows device namespace path."
    if text.startswith(("\\\\?\\UNC\\", "//?/UNC/")):
        return "Refusing an unsupported UNC network path."
    if text.startswith(("\\\\?\\", "//?/")):
        inner = text[4:]
        if not _WINDOWS_DRIVE_ABS_RE.match(inner):
            return "Refusing an unsupported extended-length namespace path."
        text = inner
    elif text.startswith(("\\\\", "//")):
        return "Refusing an unsupported UNC network path."

    if _WINDOWS_DRIVE_REL_RE.match(text):
        return "Refusing an ambiguous drive-relative Windows path (use an explicit drive root like C:\\...)."

    if _WINDOWS_DRIVE_ABS_RE.match(text):
        rest = text[3:]
        if ":" in rest:
            return "Refusing a path containing an alternate data stream or stray colon."
        segments = [seg for seg in re.split(r"[/\\]+", rest) if seg != ""]
        if any(has_windows_unsafe_component(seg) for seg in segments):
            return "Refusing a path with an invalid, reserved, or trailing-dot/space Windows component."
        return None

    if win:
        if text.startswith(("\\", "/")):
            return "Refusing a rooted Windows path without an explicit drive letter."
        return "Refusing a non-absolute or unsupported Windows path."

    # POSIX absolute path checks (preserve valid macOS/Linux paths while blocking NUL/control).
    if not text.startswith("/"):
        return None
    return None


def canonical_project_path(resolved: Path | PurePath | str, *, is_windows: bool | None = None) -> str:
    """Return canonical path string used for project identity.

    - macOS / Linux: returns ``str(resolved)`` verbatim (100% backward-compatible).
    - Windows: strips ``\\\\?\\`` drive prefix, normalizes to ``\\``, uppercases the
      drive letter, and trims non-root trailing separators.
    """
    win = IS_WINDOWS if is_windows is None else is_windows
    text = os.fspath(resolved)
    if not win:
        return text
    if text.startswith(("\\\\?\\", "//?/")):
        inner = text[4:]
        if _WINDOWS_DRIVE_ABS_RE.match(inner):
            text = inner
    normalized = text.replace("/", "\\")
    if len(normalized) >= 3 and normalized[0].isalpha() and normalized[1] == ":" and normalized[2] == "\\":
        drive = normalized[0].upper()
        tail = re.sub(r"\\+", r"\\", normalized[2:]).rstrip("\\")
        return f"{drive}:{tail}" if tail else f"{drive}:\\"
    return normalized


def path_identity_key(resolved: Path | PurePath | str, *, is_windows: bool | None = None) -> str:
    """Return comparison/hash key for a canonical project path.

    - macOS / Linux: exact ``str(resolved)`` (preserves all existing project IDs).
    - Windows: case-folded canonical drive path so equivalent Windows path
      spellings (``C:\\Repo``, ``c:/repo/``, ``\\\\?\\C:\\Repo``) map to one ID.
    """
    win = IS_WINDOWS if is_windows is None else is_windows
    canonical = canonical_project_path(resolved, is_windows=win)
    return canonical.casefold() if win else canonical


def same_canonical_path(left: Path | PurePath | str, right: Path | PurePath | str, *, is_windows: bool | None = None) -> bool:
    return path_identity_key(left, is_windows=is_windows) == path_identity_key(right, is_windows=is_windows)


def is_same_filesystem_entry(left: Path | str, right: Path | str) -> bool | None:
    """Return True if two existing paths refer to the same inode/file-index, False if distinct, None if absent.

    Used on Windows to detect distinct sibling directories whose names differ
    only by case inside a per-directory case-sensitive NTFS folder.
    """
    try:
        return os.path.samefile(left, right)
    except OSError:
        return None


def path_is_within_or_equal(child: Path | PurePath | str, parent: Path | PurePath | str, *, is_windows: bool | None = None) -> bool:
    """Return True if ``child`` equals or sits inside ``parent`` (case-aware on POSIX, case-folded on Windows)."""
    win = IS_WINDOWS if is_windows is None else is_windows
    c_key = path_identity_key(child, is_windows=win)
    p_key = path_identity_key(parent, is_windows=win)
    if c_key == p_key:
        return True
    sep = "\\" if win else "/"
    prefix = p_key if p_key.endswith(sep) else p_key + sep
    return c_key.startswith(prefix)


def find_git_executable(*, is_windows: bool | None = None, env_path: str | None = None) -> str | None:
    """Locate ``git`` without trusting executables in the current working directory."""
    win = IS_WINDOWS if is_windows is None else is_windows
    raw_path = os.environ.get("PATH", "") if env_path is None else env_path
    try:
        cwd_resolved: Path | None = Path.cwd().resolve()
        cwd_key = path_identity_key(cwd_resolved, is_windows=win)
    except OSError:
        cwd_resolved = None
        cwd_key = ""

    dirs: list[str] = []
    seen: set[str] = set()
    candidates = raw_path.split(os.pathsep) if raw_path else []
    if not win:
        candidates.extend([*os.defpath.split(os.pathsep), "/opt/homebrew/bin", "/usr/local/bin"])
    for item in candidates:
        cleaned = item.strip().strip('"')
        if not cleaned or cleaned in {".", "./", ".\\"}:
            continue
        p = Path(cleaned)
        if not p.is_absolute() or is_link_or_reparse(p):
            continue
        try:
            key = path_identity_key(p.resolve(), is_windows=win)
        except OSError:
            continue
        if cwd_key and key == cwd_key:
            continue
        if key not in seen:
            seen.add(key)
            dirs.append(cleaned)

    for directory in dirs:
        found = shutil.which("git", path=directory)
        if not found:
            continue
        fp = Path(found)
        if not fp.is_absolute():
            continue
        if is_link_or_reparse(fp):
            if win:
                continue
            try:
                resolved = fp.resolve(strict=True)
            except OSError:
                continue
            if not resolved.is_file() or not os.access(resolved, os.X_OK):
                continue
            if cwd_resolved is not None and path_is_within_or_equal(resolved, cwd_resolved, is_windows=False):
                continue
            return str(resolved)
        try:
            resolved = fp.resolve(strict=True)
        except OSError:
            continue
        if cwd_resolved is not None and path_is_within_or_equal(resolved, cwd_resolved, is_windows=win):
            continue
        return found

    if win:
        win_candidates = (
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "cmd" / "git.exe",
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Git" / "cmd" / "git.exe",
            Path(os.environ.get("LocalAppData", "")) / "Programs" / "Git" / "cmd" / "git.exe",
        )
        for cand in win_candidates:
            if cand.is_file() and not is_link_or_reparse(cand):
                return str(cand)
    return None


def safe_git_env(*, is_windows: bool | None = None, optional_locks: bool = False) -> dict[str, str]:
    """Build a minimal isolated environment for read-only Git inspection."""
    win = IS_WINDOWS if is_windows is None else is_windows
    if win:
        env: dict[str, str] = {
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_PAGER": "cat",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
        }
        for key in ("PATH", "PATHEXT", "SYSTEMROOT", "COMSPEC", "USERPROFILE", "HOME", "TEMP", "TMP"):
            val = os.environ.get(key)
            if val:
                env[key] = val
    else:
        path_parts = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p and p != "."]
        for extra in (*os.defpath.split(os.pathsep), "/opt/homebrew/bin", "/usr/local/bin"):
            if extra and extra not in path_parts:
                path_parts.append(extra)
        env = {
            "PATH": os.pathsep.join(path_parts),
            "HOME": os.environ.get("HOME", ""),
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_PAGER": "cat",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
        }
    if optional_locks:
        env["GIT_OPTIONAL_LOCKS"] = "0"
    return env


def supports_sigalrm_deadline(*, is_windows: bool | None = None) -> bool:
    """Return True when POSIX SIGALRM + setitimer is available on the main thread."""
    win = IS_WINDOWS if is_windows is None else is_windows
    if win or threading.current_thread() is not threading.main_thread():
        return False
    import signal

    return hasattr(signal, "SIGALRM") and hasattr(signal, "setitimer") and hasattr(signal, "ITIMER_REAL")


@contextlib.contextmanager
def deadline_guard(
    remaining: float,
    *,
    on_timeout=None,
    is_windows: bool | None = None,
):
    """Enforce a bounded deadline cleanly on both POSIX and Windows.

    - On POSIX main thread (when no conflicting ITIMER_REAL is active): arms
      ``SIGALRM`` + ``setitimer`` and restores the prior handler cleanly on exit.
    - On Windows (no SIGALRM) or non-main threads: yields cleanly without
      spawning uncontrolled background threads; callers pass ``remaining`` to
      OS socket and child-process timeouts and check monotonic deadlines cooperatively.
    """
    if remaining <= 0:
        if on_timeout is not None:
            on_timeout()
        raise TimeoutError("Deadline reached.")

    if not supports_sigalrm_deadline(is_windows=is_windows):
        yield False
        return

    import signal

    if any(signal.getitimer(signal.ITIMER_REAL)):
        yield False
        return

    def _handle(_signum, _frame):
        if on_timeout is not None:
            on_timeout()
        raise TimeoutError("Deadline reached.")

    previous = signal.signal(signal.SIGALRM, _handle)
    try:
        signal.setitimer(signal.ITIMER_REAL, remaining)
        yield True
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def open_nofollow_flags(flags: int) -> int:
    """Attach O_NOFOLLOW (POSIX) and O_BINARY (Windows) when supported by the OS."""
    result = flags
    if hasattr(os, "O_NOFOLLOW"):
        result |= os.O_NOFOLLOW
    if hasattr(os, "O_BINARY"):
        result |= os.O_BINARY
    return result


def is_symlink_open_error(exc: OSError) -> bool:
    """Return True when os.open failed specifically due to O_NOFOLLOW on a symlink."""
    symlink_errnos = {errno.ELOOP}
    emlink = getattr(errno, "EMLINK", None)
    if emlink is not None:
        symlink_errnos.add(emlink)
    return exc.errno in symlink_errnos


def set_fd_mode(fd: int, mode: int, *, is_windows: bool | None = None) -> None:
    """Apply POSIX file mode bits on an open descriptor; explicit no-op on Windows.

    Windows does not expose ``os.fchmod`` and ``os.chmod`` does not enforce
    owner-only NTFS ACLs.
    """
    win = IS_WINDOWS if is_windows is None else is_windows
    if not win and hasattr(os, "fchmod"):
        os.fchmod(fd, mode)


def set_path_mode(path: Path, mode: int, *, is_windows: bool | None = None) -> None:
    """Apply POSIX file/directory mode bits; explicit no-op on Windows.

    Calling ``os.chmod`` on Windows only toggles the legacy read-only attribute
    and does not provide POSIX owner-only protection.
    """
    win = IS_WINDOWS if is_windows is None else is_windows
    if not win:
        os.chmod(path, mode)


def write_all(fd: int, data: bytes) -> None:
    """Write every byte in ``data`` to raw descriptor ``fd``."""
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        if not written:
            raise OSError("Unable to finish writing file descriptor.")
        view = view[written:]


def read_tail_byte(fd: int, size: int, *, use_pread: bool | None = None) -> bytes:
    """Read the final byte of an open file descriptor without requiring os.pread on Windows.

    When falling back to seek/read on Windows, callers must hold the exclusive
    writer lock so no concurrent writer moves the descriptor offset.
    """
    if size <= 0:
        return b""
    can_pread = hasattr(os, "pread") if use_pread is None else use_pread
    if can_pread:
        return os.pread(fd, 1, size - 1)
    try:
        os.lseek(fd, size - 1, os.SEEK_SET)
        return os.read(fd, 1)
    finally:
        os.lseek(fd, 0, os.SEEK_END)


def is_retryable_replace_error(exc: OSError, *, is_windows: bool | None = None) -> bool:
    """Return True only for bounded-retry Windows sharing/access violations during os.replace."""
    win = IS_WINDOWS if is_windows is None else is_windows
    if not win or not isinstance(exc, PermissionError):
        return False
    winerr = getattr(exc, "winerror", None)
    return winerr in {None, _WIN_ERROR_ACCESS_DENIED, _WIN_ERROR_SHARING_VIOLATION}


def is_hardlink_unsupported_error(exc: OSError, *, is_windows: bool | None = None) -> bool:
    """Return True when os.link fails because the filesystem does not support hardlinks."""
    win = IS_WINDOWS if is_windows is None else is_windows
    if not win:
        return False
    winerr = getattr(exc, "winerror", None)
    return winerr == _WIN_ERROR_INVALID_FUNCTION or exc.errno in {errno.EPERM, errno.ENOTSUP, errno.EXDEV}


def replace_with_retry(
    src: Path,
    dst: Path,
    *,
    max_attempts: int = 6,
    base_delay: float = 0.01,
    sleep=None,
    replace_fn=None,
    is_windows: bool | None = None,
) -> None:
    """Atomically replace ``dst`` with ``src`` using bounded retries on Windows sharing locks.

    Never deletes ``dst`` before replacement and never falls back to a non-atomic
    copy/truncate. Retries only transient Windows sharing/access violations.
    """
    do_replace = os.replace if replace_fn is None else replace_fn
    do_sleep = time.sleep if sleep is None else sleep
    attempts = max(1, int(max_attempts))
    for attempt in range(1, attempts + 1):
        try:
            do_replace(src, dst)
            return
        except OSError as exc:
            if attempt >= attempts or not is_retryable_replace_error(exc, is_windows=is_windows):
                raise
            do_sleep(base_delay * (2 ** (attempt - 1)))


def acquire_file_lock(
    fd: int,
    *,
    timeout: float | None = None,
    poll_interval: float = 0.01,
    sleep=time.sleep,
    clock=time.monotonic,
    is_windows: bool | None = None,
    win32_lock=None,
) -> None:
    """Acquire an exclusive whole-file lock on ``fd`` (blocking or with timeout).

    Never silently returns without holding the lock. Raises ``TimeoutError`` on
    contention timeout and ``OSError`` on unexpected OS failures.
    """
    if timeout is not None and timeout < 0:
        raise ValueError("Lock timeout must be non-negative.")
    win = IS_WINDOWS if is_windows is None else is_windows
    if win:
        _acquire_win32_lock(
            fd,
            timeout=timeout,
            poll_interval=poll_interval,
            sleep=sleep,
            clock=clock,
            win32_lock=win32_lock,
        )
        return
    _acquire_posix_lock(fd, timeout=timeout, poll_interval=poll_interval, sleep=sleep, clock=clock)


def release_file_lock(fd: int, *, is_windows: bool | None = None, win32_unlock=None) -> None:
    """Release an exclusive whole-file lock previously acquired on ``fd``."""
    win = IS_WINDOWS if is_windows is None else is_windows
    if win:
        _release_win32_lock(fd, win32_unlock=win32_unlock)
        return
    import fcntl

    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
            return
        except InterruptedError:
            continue
        except OSError as exc:
            if exc.errno == errno.EINTR:
                continue
            raise


def _acquire_posix_lock(
    fd: int,
    *,
    timeout: float | None,
    poll_interval: float,
    sleep,
    clock,
) -> None:
    import fcntl

    if timeout is None:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                return
            except InterruptedError:
                continue
            except OSError as exc:
                if exc.errno == errno.EINTR:
                    continue
                raise

    deadline = clock() + timeout
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except InterruptedError:
            continue
        except OSError as exc:
            if exc.errno == errno.EINTR:
                continue
            if exc.errno in {errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK}:
                remaining = deadline - clock()
                if remaining <= 0:
                    raise TimeoutError(f"Timed out waiting for exclusive file lock after {timeout:.2f}s.") from exc
                sleep(min(poll_interval, remaining))
                continue
            raise


def _acquire_win32_lock(
    fd: int,
    *,
    timeout: float | None,
    poll_interval: float,
    sleep,
    clock,
    win32_lock=None,
) -> None:
    lock_fn = _win32_lock_once if win32_lock is None else win32_lock
    if timeout is None:
        err = lock_fn(fd, False)
        if err != 0:
            raise _win32_error(err, "Unable to acquire exclusive Windows file lock.")
        return

    deadline = clock() + timeout
    while True:
        err = lock_fn(fd, True)
        if err == 0:
            return
        if err in {_WIN_ERROR_LOCK_VIOLATION, _WIN_ERROR_SHARING_VIOLATION, _WIN_ERROR_IO_PENDING}:
            remaining = deadline - clock()
            if remaining <= 0:
                raise TimeoutError(f"Timed out waiting for exclusive file lock after {timeout:.2f}s.")
            sleep(min(poll_interval, remaining))
            continue
        raise _win32_error(err, "Unable to acquire exclusive Windows file lock.")


def _release_win32_lock(fd: int, *, win32_unlock=None) -> None:
    unlock_fn = _win32_unlock_once if win32_unlock is None else win32_unlock
    err = unlock_fn(fd)
    if err not in {0, _WIN_ERROR_NOT_LOCKED}:
        raise _win32_error(err, "Unable to release exclusive Windows file lock.")


def _win32_error(code: int, message: str) -> OSError:
    import ctypes

    win_error = getattr(ctypes, "WinError", None)
    if win_error is not None:
        return win_error(code)
    return OSError(code, f"{message} (winerror={code})")


def _win32_lock_once(fd: int, nonblocking: bool) -> int:
    import ctypes
    import msvcrt
    from ctypes import wintypes

    class _OVERLAPPED(ctypes.Structure):
        _fields_ = [
            ("Internal", ctypes.c_void_p),
            ("InternalHigh", ctypes.c_void_p),
            ("Offset", wintypes.DWORD),
            ("OffsetHigh", wintypes.DWORD),
            ("hEvent", wintypes.HANDLE),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LockFileEx.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(_OVERLAPPED),
    ]
    kernel32.LockFileEx.restype = wintypes.BOOL

    handle = msvcrt.get_osfhandle(fd)
    flags = _LOCKFILE_EXCLUSIVE_LOCK | (_LOCKFILE_FAIL_IMMEDIATELY if nonblocking else 0)
    overlapped = _OVERLAPPED()
    ok = kernel32.LockFileEx(handle, flags, 0, _LOCK_LEN_MAX, _LOCK_LEN_MAX, ctypes.byref(overlapped))
    return 0 if ok else ctypes.get_last_error()


def _win32_unlock_once(fd: int) -> int:
    import ctypes
    import msvcrt
    from ctypes import wintypes

    class _OVERLAPPED(ctypes.Structure):
        _fields_ = [
            ("Internal", ctypes.c_void_p),
            ("InternalHigh", ctypes.c_void_p),
            ("Offset", wintypes.DWORD),
            ("OffsetHigh", wintypes.DWORD),
            ("hEvent", wintypes.HANDLE),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.UnlockFileEx.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(_OVERLAPPED),
    ]
    kernel32.UnlockFileEx.restype = wintypes.BOOL

    handle = msvcrt.get_osfhandle(fd)
    overlapped = _OVERLAPPED()
    ok = kernel32.UnlockFileEx(handle, 0, _LOCK_LEN_MAX, _LOCK_LEN_MAX, ctypes.byref(overlapped))
    return 0 if ok else ctypes.get_last_error()


def sqlite_readonly_uri(path: Path | PurePath | str) -> str:
    """Build a portable SQLite ``file:`` URI with ``?mode=ro``.

    Handles POSIX paths, Windows drive-letter paths (preserving literal ``C:``),
    Windows UNC paths, extended-length ``\\\\?\\`` prefixes, spaces, Unicode, and
    URI-special characters (``#``, ``?``, ``%``, ``;``).
    """
    raw = os.fspath(path)
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("SQLite URI requires a non-empty absolute path.")

    # Handle Windows extended-length prefixes before normalizing separators.
    if raw.startswith("\\\\?\\UNC\\") or raw.startswith("//?/UNC/"):
        raw = "//" + raw[8:]
    elif raw.startswith("\\\\?\\") or raw.startswith("//?/"):
        raw = raw[4:]

    normalized = raw.replace("\\", "/")

    # Windows UNC path: //server/share/path/to/index.sqlite
    if normalized.startswith("//"):
        tail = normalized[2:]
        host, sep, rest = tail.partition("/")
        if not host or not sep or not rest:
            raise ValueError("SQLite URI UNC path must include host and share.")
        quoted_host = quote(host, safe=".-_:")
        quoted_rest = quote("/" + rest, safe="/")
        return f"file://{quoted_host}{quoted_rest}?mode=ro"

    # Windows drive-letter path: C:/Users/Alice/index.sqlite
    if len(normalized) >= 3 and normalized[0].isalpha() and normalized[1] == ":" and normalized[2] == "/":
        drive = normalized[0].upper()
        rest = normalized[2:]
        quoted_rest = quote(rest, safe="/")
        return f"file:///{drive}:{quoted_rest}?mode=ro"

    # POSIX absolute path: /Users/alice/index.sqlite
    if normalized.startswith("/"):
        quoted_path = quote(normalized, safe="/")
        return f"file://{quoted_path}?mode=ro"

    raise ValueError("SQLite URI requires an absolute path.")


def max_rss(*, platform_name: str | None = None, resource_mod=None) -> tuple[int | None, str]:
    """Return ``(peak_rss, unit)`` or ``(None, 'unavailable')`` without fabricating values.

    - macOS: ``(bytes, 'bytes')`` via ``resource.getrusage``
    - Linux/POSIX: ``(kilobytes, 'kilobytes')`` via ``resource.getrusage``
    - Windows: ``(bytes, 'bytes')`` via ``GetProcessMemoryInfo`` when available,
      otherwise ``(None, 'unavailable')``
    """
    plat = sys.platform if platform_name is None else platform_name
    if plat == "win32":
        value = _win32_peak_rss_bytes()
        if value is not None:
            return value, "bytes"
        return None, "unavailable"

    mod = resource_mod
    if mod is None:
        try:
            import resource as _resource
        except ImportError:
            return None, "unavailable"
        mod = _resource
    try:
        value = int(mod.getrusage(mod.RUSAGE_SELF).ru_maxrss)
    except (AttributeError, OSError, TypeError, ValueError):
        return None, "unavailable"
    return (value, "bytes") if plat == "darwin" else (value, "kilobytes")


def max_rss_bytes(*, platform_name: str | None = None, resource_mod=None) -> int | str:
    """Return peak RSS in bytes, or the literal string ``'unavailable'``."""
    value, unit = max_rss(platform_name=platform_name, resource_mod=resource_mod)
    if value is None:
        return "unavailable"
    if unit == "bytes":
        return value
    if unit == "kilobytes":
        return value * 1024
    return "unavailable"


_WINDOWS_LAUNCHER_SUFFIXES = frozenset({".cmd", ".bat", ".exe", ".ps1"})
_WINDOWS_HOOK_UNSAFE_CHARS = frozenset('&|<>^%!;`"$' + "'")


def default_launcher_path(repo_root: Path, *, is_windows: bool | None = None) -> Path:
    """Return the platform-appropriate CLI launcher under ``repo_root/bin``."""
    win = IS_WINDOWS if is_windows is None else is_windows
    base = Path(canonical_project_path(repo_root, is_windows=True)) if win else repo_root
    return base / "bin" / ("owlog.cmd" if win else "owlog")


def is_launcher_executable(path: Path, *, is_windows: bool | None = None) -> bool:
    """Verify ``path`` is a regular, non-link executable launcher for the current OS."""
    win = IS_WINDOWS if is_windows is None else is_windows
    if is_link_or_reparse(path) or not path.is_file():
        return False
    if win:
        return path.suffix.casefold() in _WINDOWS_LAUNCHER_SUFFIXES
    return os.access(path, os.X_OK)


def is_windows_store_python_stub(path: str | PurePath | None) -> bool:
    """Return True if ``path`` points to the Microsoft Store Python redirect stub."""
    if not path:
        return False
    normalized = os.fspath(path).replace("/", "\\").casefold()
    if "\\microsoft\\windowsapps\\" not in normalized:
        return False
    leaf = normalized.rsplit("\\", 1)[-1]
    return leaf in {"python", "python3", "python.exe", "python3.exe"} or (
        leaf.startswith("python3.") and leaf.endswith(".exe")
    )


def find_python_executable(
    *,
    lookup=shutil.which,
    is_windows: bool | None = None,
) -> str | None:
    """Locate a real Python 3 executable without triggering Microsoft Store stubs."""
    win = IS_WINDOWS if is_windows is None else is_windows
    if not win:
        found = lookup("python3")
        return found if found else None
    for candidate in ("py", "python", "python3"):
        found = lookup(candidate)
        if found and not is_windows_store_python_stub(found):
            return found
    return None


def windows_browser_candidates(env: dict[str, str] | None = None) -> tuple[str, ...]:
    """Return standard Windows Chrome, Chromium, and Edge executable candidates."""
    environ = os.environ if env is None else env
    pf = environ.get("ProgramFiles") or r"C:\Program Files"
    pf86 = environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)"
    local_app = environ.get("LocalAppData") or environ.get("LOCALAPPDATA") or ""
    raw = [
        f"{pf}\\Google\\Chrome\\Application\\chrome.exe",
        f"{pf86}\\Google\\Chrome\\Application\\chrome.exe",
    ]
    if local_app:
        raw.extend(
            [
                f"{local_app}\\Google\\Chrome\\Application\\chrome.exe",
                f"{local_app}\\Chromium\\Application\\chrome.exe",
            ]
        )
    raw.extend(
        [
            f"{pf86}\\Microsoft\\Edge\\Application\\msedge.exe",
            f"{pf}\\Microsoft\\Edge\\Application\\msedge.exe",
        ]
    )
    seen: set[str] = set()
    ordered: list[str] = []
    for item in raw:
        key = item.casefold()
        if key not in seen:
            seen.add(key)
            ordered.append(item)
    return tuple(ordered)


def windows_playwright_cache_dirs(root: Path, env: dict[str, str] | None = None) -> tuple[Path, ...]:
    """Return project-local and Windows user-local Playwright browser cache directories."""
    environ = os.environ if env is None else env
    dirs = [root / ".cache" / "ms-playwright"]
    local_app = environ.get("LocalAppData") or environ.get("LOCALAPPDATA") or ""
    if local_app:
        dirs.append(Path(local_app) / "ms-playwright")
    return tuple(dirs)


def is_safe_windows_hook_arg(value: str) -> bool:
    """Reject control chars and CMD/PowerShell metacharacters in Windows hook arguments."""
    if not isinstance(value, str) or not value:
        return False
    if any(ord(ch) < 32 or ch in _WINDOWS_HOOK_UNSAFE_CHARS for ch in value):
        return False
    return True


def quote_windows_cmdline(argv: list[str] | tuple[str, ...]) -> str:
    """Format an argument vector using Microsoft C runtime command-line quoting rules."""
    parts: list[str] = []
    for arg in argv:
        needquote = (" " in arg) or ("\t" in arg) or not arg
        if needquote:
            parts.append('"')
        bs_buf: list[str] = []
        for ch in arg:
            if ch == "\\":
                bs_buf.append(ch)
            elif ch == '"':
                parts.append("\\" * (len(bs_buf) * 2))
                bs_buf.clear()
                parts.append('\\"')
            else:
                if bs_buf:
                    parts.extend(bs_buf)
                    bs_buf.clear()
                parts.append(ch)
        if bs_buf:
            parts.extend(bs_buf)
        if needquote:
            parts.extend(bs_buf)
            parts.append('"')
        parts.append(" ")
    return "".join(parts).rstrip(" ")


def windows_global_agent_paths(
    home: Path | None = None,
    env: dict[str, str] | None = None,
) -> tuple[Path, ...]:
    """Return global agent configuration paths across home, APPDATA, and LOCALAPPDATA."""
    user_home = Path.home() if home is None else home
    environ = os.environ if env is None else env
    paths: list[Path] = [
        user_home / ".codex" / "hooks.json",
        user_home / ".codex" / "config.toml",
        user_home / ".claude" / "settings.json",
        user_home / ".claude" / "settings.local.json",
        user_home / ".claude.json",
        user_home / ".grok" / "config.toml",
        user_home / ".gemini" / "settings.json",
        user_home / ".gemini" / "config" / "hooks.json",
        user_home / ".gemini" / "config" / "mcp_config.json",
        user_home / ".agents" / "hooks.json",
        user_home / ".agents" / "mcp_config.json",
    ]
    for key in ("APPDATA", "LOCALAPPDATA", "AppData", "LocalAppData"):
        raw = environ.get(key)
        if not raw:
            continue
        base = Path(raw)
        paths.extend(
            [
                base / "Claude" / "claude_desktop_config.json",
                base / "Claude" / "settings.json",
                base / "Codex" / "config.toml",
                base / "Codex" / "hooks.json",
                base / "Grok" / "config.toml",
                base / "Antigravity" / "hooks.json",
                base / "Antigravity" / "mcp_config.json",
                base / "Gemini" / "settings.json",
            ]
        )
    seen: set[str] = set()
    unique: list[Path] = []
    for item in paths:
        key = os.fspath(item).replace("/", "\\").casefold()
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return tuple(unique)


def _win32_peak_rss_bytes() -> int | None:
    if not IS_WINDOWS:
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.argtypes = []
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        get_mem = getattr(kernel32, "K32GetProcessMemoryInfo", None)
        if get_mem is None:
            psapi = ctypes.WinDLL("psapi", use_last_error=True)
            get_mem = psapi.GetProcessMemoryInfo
        get_mem.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(_PROCESS_MEMORY_COUNTERS),
            wintypes.DWORD,
        ]
        get_mem.restype = wintypes.BOOL
        counters = _PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        handle = kernel32.GetCurrentProcess()
        if not get_mem(handle, ctypes.byref(counters), counters.cb):
            return None
        return int(counters.PeakWorkingSetSize)
    except (AttributeError, ImportError, OSError, TypeError, ValueError):
        return None
