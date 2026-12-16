"""Bounded fingerprints of relevant dirty Git files. Never retain file bytes."""
from __future__ import annotations

import hashlib
import os
import stat
import time
from pathlib import Path

from owlog.identity import bounded_git as _git
from owlog.platform_compat import (
    IS_WINDOWS,
    is_link_or_reparse,
    open_nofollow_flags,
    same_canonical_path,
    validate_relative_path,
)
from owlog.security import looks_like_credential

MAX_FILE = 256 * 1024
MAX_BYTES = 2 * 1024 * 1024
MAX_PATHS = 96
_SKIP = {".git", ".owlog", ".ssh", ".aws", "node_modules", "vendor", ".venv", "__pycache__",
         ".cache", "secrets", "credentials", "dist", "build"}
_SAFE_SUFFIXES = {".py", ".ts", ".tsx", ".js", ".mjs", ".md", ".txt", ".json", ".toml", ".yaml",
                  ".yml", ".css", ".html", ".go", ".rs", ".sh", ".sql", ".lock"}


def eligible(path: Path) -> bool:
    for part in path.parts:
        lower = part.lower()
        if (lower in _SKIP or lower.startswith(".env") or lower.startswith(("secret.", "credentials.", "id_rsa", "id_ed25519"))
                or lower.endswith((".key", ".pem", ".p12", ".pfx", ".keystore")) or looks_like_credential(part)):
            return False
    return path.suffix.lower() in _SAFE_SUFFIXES or path.name in {".gitignore", "Dockerfile", "Makefile", "owlog"}


def probe(root: Path, path: Path, *, portable: bool | None = None) -> bytes | None:
    """Read a bounded regular file without following symlinks or reparse points in any component."""
    rel_posix = path.as_posix()
    if (
        not path.parts
        or path.is_absolute()
        or ".." in path.parts
        or validate_relative_path(rel_posix) is None
        or not eligible(path)
    ):
        raise ValueError("path is outside the fingerprint policy")
    use_portable = (
        portable
        if portable is not None
        else (IS_WINDOWS or not (hasattr(os, "O_DIRECTORY") and hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_NONBLOCK")))
    )
    if use_portable:
        return _probe_portable(root, path)
    return _probe_posix_dirfd(root, path)


def _probe_posix_dirfd(root: Path, path: Path) -> bytes | None:
    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for name in path.parts[:-1]:
            child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_FILE or before.st_nlink > 1:
                raise ValueError("path is not a small ordinary file")
            content = stream.read(MAX_FILE + 1)
            after = os.fstat(stream.fileno())
            current = os.stat(path.name, dir_fd=directory, follow_symlinks=False)
            tags = lambda s: (s.st_ino, s.st_dev, s.st_mtime_ns, s.st_ctime_ns, s.st_size, s.st_mode)
            if tags(before) != tags(after) or tags(after) != tags(current) or len(content) != before.st_size:
                raise ValueError("file changed during fingerprint")
            if looks_like_credential(content.decode("utf-8")):
                raise ValueError("credential-like file excluded")
            return bytes([bool(before.st_mode & stat.S_IXUSR)]) + content
    except FileNotFoundError:
        return None
    finally:
        os.close(directory)


def _probe_portable(root: Path, path: Path) -> bytes | None:
    """Windows-compatible bounded regular-file probe with reparse-point and race verification."""
    if is_link_or_reparse(root):
        raise ValueError("root is a symlink or reparse point")
    resolved_root = root.resolve(strict=True)
    current = resolved_root
    for part in path.parts[:-1]:
        current = current / part
        if not current.exists():
            return None
        if is_link_or_reparse(current) or not current.is_dir():
            raise ValueError("directory component is a symlink, reparse point, or non-directory")
    target = current / path.name
    if not target.exists() and not is_link_or_reparse(target):
        return None
    if is_link_or_reparse(target):
        raise ValueError("target is a symlink or reparse point")
    try:
        resolved_parent = target.parent.resolve(strict=True)
        resolved_parent.relative_to(resolved_root)
    except (OSError, ValueError) as exc:
        raise ValueError("path escapes project root") from exc
    try:
        pre = os.lstat(target)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(pre.st_mode) or pre.st_size > MAX_FILE or pre.st_nlink > 1:
        raise ValueError("path is not a small ordinary file")
    try:
        fd = os.open(target, open_nofollow_flags(os.O_RDONLY))
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_FILE or before.st_nlink > 1:
            raise ValueError("path is not a small ordinary file")
        if pre.st_ino and before.st_ino and (pre.st_ino != before.st_ino or pre.st_dev != before.st_dev):
            raise ValueError("file changed during open")
        content = stream.read(MAX_FILE + 1)
        after = os.fstat(stream.fileno())
        if is_link_or_reparse(target):
            raise ValueError("target changed to symlink or reparse point")
        post = os.lstat(target)
        # On Windows CPython 3.12+, os.fstat().st_ctime_ns reports NTFS ChangeTime
        # while os.lstat().st_ctime_ns preserves legacy CreationTime (st_birthtime_ns).
        # Compare full tags within the same stat API, and cross-check all API-consistent
        # identity/content/mode fields between fstat and lstat.
        same_api_tags = lambda s: (s.st_ino, s.st_dev, s.st_mtime_ns, s.st_ctime_ns, s.st_size, s.st_mode)
        cross_api_tags = lambda s: (
            (s.st_ino, s.st_dev, s.st_mtime_ns, s.st_size, s.st_mode, getattr(s, "st_birthtime_ns", None))
            if IS_WINDOWS
            else same_api_tags(s)
        )
        if (
            same_api_tags(before) != same_api_tags(after)
            or same_api_tags(pre) != same_api_tags(post)
            or cross_api_tags(after) != cross_api_tags(post)
            or len(content) != before.st_size
        ):
            raise ValueError("file changed during fingerprint")
        if looks_like_credential(content.decode("utf-8")):
            raise ValueError("credential-like file excluded")
        exec_bit = False if IS_WINDOWS else bool(before.st_mode & stat.S_IXUSR)
        return bytes([exec_bit]) + content


def git_facts(root: Path) -> dict:
    # A dirty fingerprint can start nine Git processes. Git for Windows needs
    # more startup time, especially when multiple CLI processes are active.
    deadline = time.monotonic() + (2.0 if IS_WINDOWS else 0.8)
    top = _git(root, deadline, "rev-parse", "--show-toplevel")
    local = False
    if top is not None:
        try:
            top_path = Path(os.fsdecode(top.rstrip(b"\r\n"))).resolve()
            local = same_canonical_path(top_path, root.resolve())
        except OSError:
            local = False
    if not local:
        return {
            "commit": "unknown",
            "branch": "unknown",
            "status": "unknown",
            "dirty_fingerprint": "unknown",
            "changes": {
                "coverage": "unknown",
                "staged": "unknown",
                "unstaged": "unknown",
                "untracked": "unknown",
                "deleted": "unknown",
            },
            "provenance": "repository",
            "note": "An enclosing Git repository is outside the requested project.",
        }
    commit = _git(root, deadline, "rev-parse", "HEAD")
    branch = _git(root, deadline, "rev-parse", "--abbrev-ref", "HEAD")
    status_args = ("status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames", "--ignore-submodules=dirty")
    # Git status can launch a configured external clean/process filter.
    filters = _git(root, deadline, "config", "--name-only", "--get-regexp", r"^filter\.", codes=(0, 1))
    status = _git(root, deadline, *status_args) if filters == b"" and not (root / ".gitmodules").exists() else None
    tree = "unknown" if status is None else "dirty" if status else "clean"
    fingerprint = "unknown"
    changes = {"coverage": "unknown", "staged": "unknown", "unstaged": "unknown", "untracked": "unknown", "deleted": "unknown"}
    if status:
        rows = status.rstrip(b"\0").split(b"\0")
        try:
            if len(rows) > MAX_PATHS or any(len(row) < 4 or row[2] != 32 for row in rows):
                raise ValueError("status exceeds supported scope")
            paths = [Path(row[3:].decode("utf-8")) for row in rows]
            if any(path.is_absolute() or not path.parts or ".." in path.parts or not eligible(path) for path in paths):
                raise ValueError("status includes paths outside the fingerprint policy")
            names = [path.as_posix() for path in paths]
            if any(name.startswith(":") or any(char in name for char in "*?[]") for name in names):
                raise ValueError("unsupported Git pathspec")
            ignored = _git(root, deadline, "check-ignore", "--no-index", "--", *names, codes=(0, 1))
            staged = _git(root, deadline, "ls-files", "--stage", "-z", "--", *names)
            if ignored is None or ignored or staged is None or b"160000 " in staged:
                raise ValueError("ignored or unsupported Git state")
            digest = hashlib.sha256(b"owlog-dirty-v1\0" + status + b"\0" + staged)
            parts = {name: hashlib.sha256(name.encode("ascii")) for name in ("staged", "unstaged", "untracked", "deleted")}
            counts = {name: 0 for name in parts}
            total = 0
            for row, path in zip(rows, paths):
                content = probe(root, path)
                if content is not None:
                    total += len(content)
                    if total > MAX_BYTES or time.monotonic() >= deadline:
                        raise ValueError("fingerprint budget exceeded")
                    piece = hashlib.sha256(row).digest() + hashlib.sha256(content).digest()
                elif b"D" in row[:2]:
                    piece = hashlib.sha256(row).digest() + b"deleted"
                else:
                    raise ValueError("path changed during fingerprint")
                digest.update(piece)
                mark = row[:2]
                if b"D" in mark:
                    parts["deleted"].update(piece)
                    counts["deleted"] += 1
                if mark == b"??":
                    parts["untracked"].update(piece)
                    counts["untracked"] += 1
                else:
                    if mark[0:1] not in (b" ", b"?"):
                        parts["staged"].update(piece)
                        counts["staged"] += 1
                    if mark[1:2] not in (b" ", b"?"):
                        parts["unstaged"].update(piece)
                        counts["unstaged"] += 1
            if _git(root, deadline, *status_args) == status and _git(root, deadline, "ls-files", "--stage", "-z", "--", *names) == staged:
                fingerprint = digest.hexdigest()
                changes = {"coverage": "complete"}
                changes.update(
                    {name: parts[name].hexdigest() if counts[name] else "none" for name in parts}
                )
        except (OSError, ValueError):
            pass
    def label(raw: bytes | None) -> str:
        text = (raw or b"").decode("utf-8", errors="replace").strip()
        return text if 0 < len(text) <= 150 and not looks_like_credential(text) else "unknown"
    if tree == "clean":
        fingerprint = hashlib.sha256(b"owlog-clean-v1").hexdigest()
        changes = {"coverage": "complete", "staged": "none", "unstaged": "none", "untracked": "none", "deleted": "none"}
    elif fingerprint == "unknown":
        changes = {"coverage": "unknown", "staged": "unknown", "unstaged": "unknown", "untracked": "unknown", "deleted": "unknown"}
    return {"commit": label(commit), "branch": label(branch), "status": tree, "dirty_fingerprint": fingerprint,
            "changes": changes,
            "provenance": "repository",
            "note": (
                "A clean tree is not a test result. A complete dirty fingerprint covers only the inspected "
                "Git status entries. It does not prove ignored, unread, or over-cap files are unchanged."
            )}
