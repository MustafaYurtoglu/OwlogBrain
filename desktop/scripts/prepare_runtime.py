#!/usr/bin/env python3
"""Reproducible, SHA-256-verified bundled Python runtime preparer for OwlogBrain Desktop.

Downloads the pinned official python-build-standalone archive into gitignored
desktop/runtime-cache/, verifies SHA-256 and archive extraction safety before
unpacking, stages the untrimmed runtime alongside a clean read-only copy of
owlog/ and owlog_worker.py inside desktop/src-tauri/resources/, and runs an
isolated FTS5 + fts5vocab smoke verification.

macOS arm64 is verified in Phase 11.2/11.3. Windows x64 staging metadata is
recorded from official SHA256SUMS, while native Windows verification remains pending.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import posixpath
import shutil
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

RELEASE_TAG = "20261215"
PYTHON_VERSION = "3.13.18"
RELEASE_BASE = f"https://github.com/astral-sh/python-build-standalone/releases/download/{RELEASE_TAG}"

ARTIFACTS: dict[str, dict[str, object]] = {
    "darwin-arm64": {
        "filename": f"cpython-{PYTHON_VERSION}+{RELEASE_TAG}-aarch64-apple-darwin-install_only_stripped.tar.gz",
        "sha256": "d48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8",
        "size_bytes": 22986874,
        "python_relpath": "python/bin/python3",
        "verified": True,
    },
    "win32-x64": {
        "filename": f"cpython-{PYTHON_VERSION}+{RELEASE_TAG}-x86_64-pc-windows-msvc-install_only_stripped.tar.gz",
        "sha256": "8eeb270d51cc9cd544cb6c314719f170b251859b61016ec7915494d016ef5932",
        "size_bytes": 22419587,
        "python_relpath": "python/python.exe",
        "verified": False,
    },
}

BOOTSTRAPPER_SOURCE = """\"\"\"Isolated bootstrapper for the bundled OwlogBrain RPC worker.\"\"\"

from pathlib import Path
import sys

# Insert only the verified bundle resources root (isolated -I mode ignores PYTHONPATH/CWD).
_BUNDLE_ROOT = str(Path(__file__).resolve().parent)
if _BUNDLE_ROOT not in sys.path:
    sys.path.insert(0, _BUNDLE_ROOT)

from owlog.rpc import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
"""

CLI_BOOTSTRAPPER_SOURCE = """\"\"\"Isolated CLI entrypoint for the bundled OwlogBrain runtime.\"\"\"

from pathlib import Path
import sys

_BUNDLE_ROOT = str(Path(__file__).resolve().parent)
if _BUNDLE_ROOT not in sys.path:
    sys.path.insert(0, _BUNDLE_ROOT)

from owlog.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
"""

POSIX_LAUNCHER_SOURCE = """#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
exec "$ROOT/python/bin/python3" -I -B -u -X utf8=1 "$ROOT/owlog_cli.py" "$@"
"""

WINDOWS_LAUNCHER_SOURCE = """@echo off
setlocal EnableExtensions DisableDelayedExpansion
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
"%ROOT%\\python\\python.exe" -I -B -u -X utf8=1 "%ROOT%\\owlog_cli.py" %*
endlocal & exit /b %ERRORLEVEL%
"""


def _platform_key() -> str:
    if sys.platform == "darwin" and platform.machine() == "arm64":
        return "darwin-arm64"
    if sys.platform == "win32" and platform.machine().lower() in {"amd64", "x86_64"}:
        return "win32-x64"
    raise SystemExit(
        f"Unsupported host platform for bundled runtime staging: {sys.platform}/{platform.machine()}"
    )


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(65536)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _download_verified(url: str, dest: Path, expected_sha256: str) -> None:
    if dest.is_file() and _sha256_file(dest) == expected_sha256:
        print(f"Using verified cached archive: {dest.name}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "OwlogBrain-Runtime-Preparer"})
    digest = hashlib.sha256()
    total = 0
    print(f"Downloading {url} ...")
    with urllib.request.urlopen(req, timeout=180) as resp, open(tmp, "wb") as out:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            out.write(chunk)
            digest.update(chunk)
            total += len(chunk)
    actual = digest.hexdigest()
    if actual != expected_sha256:
        tmp.unlink(missing_ok=True)
        raise SystemExit(f"SHA-256 mismatch for {dest.name}: expected {expected_sha256}, got {actual}")
    os.replace(tmp, dest)
    print(f"Verified download: {dest.name} ({total} bytes, sha256={actual[:16]}...)")


def _audit_and_extract_tar(archive: Path, target_dir: Path) -> dict[str, int]:
    unsafe: list[str] = []
    symlinks = 0
    hardlinks = 0
    members_count = 0
    raw_bytes = 0
    with tarfile.open(archive, "r:gz") as tf:
        members = tf.getmembers()
        members_count = len(members)
        for member in members:
            name = member.name
            if name.startswith("/") or "\\" in name:
                unsafe.append(f"absolute_or_backslash:{name}")
                continue
            norm = posixpath.normpath(name)
            if norm == ".." or norm.startswith("../"):
                unsafe.append(f"traversal:{name}")
                continue
            if member.isdev() or member.isfifo():
                unsafe.append(f"special:{name}")
                continue
            if member.issym():
                target = member.linkname
                if target.startswith("/"):
                    unsafe.append(f"abs_symlink:{name}->{target}")
                    continue
                resolved = posixpath.normpath(posixpath.join(posixpath.dirname(norm), target))
                if resolved == ".." or resolved.startswith("../"):
                    unsafe.append(f"escaping_symlink:{name}->{target}")
                    continue
                symlinks += 1
            elif member.islnk():
                target = posixpath.normpath(member.linkname)
                if member.linkname.startswith("/") or target == ".." or target.startswith("../"):
                    unsafe.append(f"escaping_hardlink:{name}->{member.linkname}")
                    continue
                hardlinks += 1
            elif member.isfile():
                raw_bytes += member.size
        if unsafe:
            raise SystemExit(f"Refusing unsafe archive entries: {unsafe[:10]}")
        tf.extractall(path=target_dir, filter="tar")
    return {
        "members": members_count,
        "symlinks": symlinks,
        "hardlinks": hardlinks,
        "extracted_bytes": raw_bytes,
    }


def _make_writable_and_remove(path: Path) -> None:
    if not path.exists() and not path.is_symlink():
        return
    if path.is_symlink() or path.is_file():
        path.unlink(missing_ok=True)
        return
    for root, dirs, files in os.walk(path, topdown=False):
        for fname in files:
            fp = Path(root) / fname
            if not fp.is_symlink():
                try:
                    os.chmod(fp, 0o644)
                except OSError:
                    pass
        try:
            os.chmod(root, 0o755)
        except OSError:
            pass
    shutil.rmtree(path)


def _verify_staged_runtime(python_bin: Path, resources_dir: Path) -> dict[str, object]:
    probe = (
        "import json, platform, sqlite3, sys; "
        "c = sqlite3.connect(':memory:'); "
        "c.execute(\"CREATE VIRTUAL TABLE t USING fts5(x, tokenize='porter unicode61')\"); "
        "c.execute(\"INSERT INTO t VALUES ('alpha beta')\"); "
        "c.execute(\"CREATE VIRTUAL TABLE tv USING fts5vocab(t, row)\"); "
        "rows = c.execute('SELECT count(*) FROM tv').fetchone()[0]; "
        "c.close(); "
        "print(json.dumps({'version': '.'.join(map(str, sys.version_info[:3])), "
        "'machine': platform.machine(), 'sqlite': sqlite3.sqlite_version, "
        "'fts5vocab_rows': rows, 'isolated': sys.flags.isolated, "
        "'dont_write_bytecode': sys.flags.dont_write_bytecode}))"
    )
    poison_env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": "/nonexistent/poisoned/path",
        "PYTHONHOME": "/nonexistent/poisoned/home",
    }
    res = subprocess.run(
        [str(python_bin), "-I", "-B", "-u", "-X", "utf8=1", "-c", probe],
        env=poison_env,
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )
    info = json.loads(res.stdout)
    if info["version"] != PYTHON_VERSION:
        raise SystemExit(f"Expected Python {PYTHON_VERSION}, got {info['version']}")
    if info["fts5vocab_rows"] < 2:
        raise SystemExit("SQLite FTS5 / fts5vocab probe failed")
    if info["isolated"] != 1 or info["dont_write_bytecode"] != 1:
        raise SystemExit("Isolated runtime flags failed")

    # Verify read-only bootstrapper executes system.version over framed stdio
    worker = resources_dir / "owlog_worker.py"
    payload = b'{"jsonrpc":"2.0","id":1,"method":"system.version","params":{}}'
    frame = f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii") + payload
    proc = subprocess.run(
        [str(python_bin), "-I", "-B", "-u", "-X", "utf8=1", str(worker)],
        input=frame,
        env=poison_env,
        capture_output=True,
        timeout=20,
        check=True,
    )
    if b'"engine_version"' not in proc.stdout or b'"3.13.18"' not in proc.stdout:
        raise SystemExit(f"Bundled RPC smoke check failed: {proc.stdout!r} {proc.stderr!r}")
    return info


def main() -> int:
    desktop_dir = Path(__file__).resolve().parents[1]
    repo_root = desktop_dir.parent
    key = _platform_key()
    spec = ARTIFACTS[key]
    filename = str(spec["filename"])
    expected_sha = str(spec["sha256"])

    cache_archive = desktop_dir / "runtime-cache" / filename
    resources_dir = desktop_dir / "src-tauri" / "resources"
    resources_dir.mkdir(parents=True, exist_ok=True)

    _download_verified(f"{RELEASE_BASE}/{filename}", cache_archive, expected_sha)

    python_dest = resources_dir / "python"
    owlog_dest = resources_dir / "owlog"
    bin_dest = resources_dir / "bin"
    worker_dest = resources_dir / "owlog_worker.py"
    cli_dest = resources_dir / "owlog_cli.py"

    _make_writable_and_remove(python_dest)
    _make_writable_and_remove(owlog_dest)
    _make_writable_and_remove(bin_dest)
    worker_dest.unlink(missing_ok=True)
    cli_dest.unlink(missing_ok=True)

    stats = _audit_and_extract_tar(cache_archive, resources_dir)

    # Copy pure-Python owlog package (no __pycache__ or .pyc) and write bootstrappers + launcher
    shutil.copytree(
        repo_root / "owlog",
        owlog_dest,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
    )
    worker_dest.write_text(BOOTSTRAPPER_SOURCE, encoding="utf-8")
    cli_dest.write_text(CLI_BOOTSTRAPPER_SOURCE, encoding="utf-8")
    bin_dest.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        (bin_dest / "owlog.cmd").write_text(WINDOWS_LAUNCHER_SOURCE, encoding="utf-8", newline="\r\n")
    else:
        launcher = bin_dest / "owlog"
        launcher.write_text(POSIX_LAUNCHER_SOURCE, encoding="utf-8", newline="\n")
        os.chmod(launcher, 0o755)
        os.chmod(bin_dest, 0o755)

    # Keep staged owlog package and bootstrapper owner-writable for Tauri rebuilds;
    # runtime execution uses `python -I -B` so no bytecode is ever written into resources.
    if sys.platform != "win32":
        for root, dirs, files in os.walk(owlog_dest, topdown=False):
            for fname in files:
                os.chmod(Path(root) / fname, 0o644)
            os.chmod(root, 0o755)
        os.chmod(worker_dest, 0o644)
        os.chmod(cli_dest, 0o644)

    python_bin = resources_dir / str(spec["python_relpath"])
    probe_info = _verify_staged_runtime(python_bin, resources_dir)

    manifest = {
        "release_tag": RELEASE_TAG,
        "python_version": PYTHON_VERSION,
        "platform_key": key,
        "artifact": filename,
        "sha256": expected_sha,
        "archive_stats": stats,
        "probe": probe_info,
    }
    (resources_dir / "RUNTIME_MANIFEST.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print("Staged and verified bundled Python runtime successfully:")
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
