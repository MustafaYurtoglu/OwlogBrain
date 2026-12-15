"""Shared fixtures. Every test uses a temporary directory, never ~/.owlog."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IS_WINDOWS = sys.platform == "win32"


def run_cli(home: Path, args: list[str], *, cwd: Path | None = None, stdin: str | None = None):
    env = os.environ.copy()
    env.pop("OWLOG_BENCH", None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-m", "owlog", "--home", str(home), *args],
        cwd=str(cwd or ROOT),
        input=stdin,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        env=env,
        check=False,
    )


def git_repo(path: Path, origin: str | None) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init"], cwd=path, check=True, capture_output=True, text=True)
    if origin is not None:
        subprocess.run(
            ["git", "config", "--local", "remote.origin.url", origin],
            cwd=path,
            check=True,
            capture_output=True,
            text=True,
        )


def make_windows_junction(link: Path, target: Path) -> None:
    """Create an unprivileged NTFS directory junction on Windows."""
    completed = subprocess.run(
        ["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if completed.returncode != 0:
        raise OSError(f"mklink /J failed ({completed.returncode}): {completed.stderr or completed.stdout}")


def make_dir_link(test_case, link: Path, target: Path) -> None:
    """Create a directory symlink (POSIX / privileged Windows) or NTFS junction (unprivileged Windows)."""
    if not IS_WINDOWS:
        link.symlink_to(target, target_is_directory=True)
        return
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            make_windows_junction(link, target)
            return
        raise


def make_file_symlink_or_skip(test_case, link: Path, target: Path) -> None:
    """Create a file symlink, skipping explicitly only on unprivileged Windows (WinError 1314)."""
    if not IS_WINDOWS:
        link.symlink_to(target)
        return
    try:
        link.symlink_to(target)
    except OSError as exc:
        if getattr(exc, "winerror", None) == 1314:
            test_case.skipTest(
                "Windows file symbolic links require Developer Mode or SeCreateSymbolicLinkPrivilege"
            )
        raise


def clock_at(stamp: str):
    moment = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)

    def clock():
        return moment

    return clock
