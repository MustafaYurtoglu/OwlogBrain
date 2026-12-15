"""Deterministic Phase 10.5.2 cross-platform core abstraction tests.

Clearly separates:
- Native macOS/POSIX verification (real flock contention, real sqlite3 URI with
  special characters, real POSIX 0600/0700 modes, real subprocess import isolation).
- Simulated Windows behavior (Win32 LockFileEx retry/timeout, Windows sharing
  violation replace retries, PureWindowsPath SQLite URIs, O_EXCL non-NTFS fallback).
Real Windows kernel locking, NTFS junctions, and Windows sqlite3.dll builds still
require native Windows verification in Phases 10.5.5-10.5.6.
"""

from __future__ import annotations

import errno
import hashlib
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path, PurePosixPath, PureWindowsPath
from unittest import mock

from owlog import atomic, audit, bench, index, lock, mcp, platform_compat
from owlog.errors import Exit, OwlogError
from owlog.identity import init_project
from owlog.paths import audit_file, global_db
from owlog.store import ensure_home, remember
from tests.helpers import ROOT, git_repo, run_cli


class PlatformImportAndResourceTests(unittest.TestCase):
    def test_cli_imports_cleanly_without_unix_only_modules(self) -> None:
        script = (
            "import sys\n"
            "for mod in ('fcntl', 'resource', 'pwd', 'grp', 'termios', 'syslog'):\n"
            "    sys.modules[mod] = None\n"
            "import owlog.cli, owlog.lock, owlog.atomic, owlog.audit, owlog.bench, owlog.index, owlog.mcp\n"
            "from owlog.platform_compat import max_rss, max_rss_bytes\n"
            "assert max_rss(platform_name='linux') == (None, 'unavailable')\n"
            "assert max_rss_bytes(platform_name='linux') == 'unavailable'\n"
            "if sys.platform == 'win32':\n"
            "    val, unit = max_rss()\n"
            "    assert (val is None and unit == 'unavailable') or (isinstance(val, int) and val > 0 and unit == 'bytes')\n"
            "else:\n"
            "    assert max_rss() == (None, 'unavailable')\n"
            "    assert max_rss_bytes() == 'unavailable'\n"
            "print('IMPORT_OK')\n"
        )
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT)
        proc = subprocess.run(
            [sys.executable, "-B", "-c", script],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("IMPORT_OK", proc.stdout)

    def test_max_rss_preserves_macos_bytes_and_reports_unavailable_without_fabrication(self) -> None:
        if sys.platform == "darwin":
            val, unit = platform_compat.max_rss()
            self.assertIsInstance(val, int)
            assert isinstance(val, int)
            self.assertGreater(val, 0)
            self.assertEqual(unit, "bytes")
            self.assertEqual(platform_compat.max_rss_bytes(), val)

        class _BrokenResource:
            def getrusage(self, _who):
                raise OSError("unavailable")

        self.assertEqual(
            platform_compat.max_rss(platform_name="linux", resource_mod=_BrokenResource()),
            (None, "unavailable"),
        )
        self.assertEqual(
            platform_compat.max_rss_bytes(platform_name="linux", resource_mod=_BrokenResource()),
            "unavailable",
        )

        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            with mock.patch("owlog.bench.max_rss", return_value=(None, "unavailable")):
                bench.record(home, {"event": "probe"})
            import json

            row = json.loads((home / "bench.jsonl").read_text(encoding="utf-8").strip())
            self.assertEqual(row["ru_maxrss"], "unavailable")
            self.assertEqual(row["ru_maxrss_unit"], "unavailable")


class CrossPlatformLockingTests(unittest.TestCase):
    def test_native_exclusive_lock_reentry_exception_release_and_contention_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)

            # Reentrant same-thread acquisition and clean release on exception.
            with self.assertRaises(RuntimeError):
                with lock.exclusive(home):
                    with lock.exclusive(home):
                        raise RuntimeError("boom")
            # Lock must be released after exception.
            with lock.exclusive(home, timeout=0.2):
                pass

            # Native cross-process contention: child holds lock, parent times out and never silently proceeds.
            holder_code = (
                "import sys, time\n"
                "from pathlib import Path\n"
                "from owlog.lock import exclusive\n"
                "home = Path(sys.argv[1])\n"
                "with exclusive(home):\n"
                "    print('LOCKED', flush=True)\n"
                "    sys.stdin.readline()\n"
            )
            env = os.environ.copy()
            env["PYTHONPATH"] = str(ROOT)
            with subprocess.Popen(
                [sys.executable, "-B", "-c", holder_code, str(home)],
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            ) as child:
                try:
                    assert child.stdout is not None and child.stdin is not None
                    line = child.stdout.readline().strip()
                    self.assertEqual(line, "LOCKED")
                    with self.assertRaises(OwlogError) as caught:
                        with lock.exclusive(home, timeout=0.05):
                            self.fail("Must never enter locked section while another process holds the lock.")
                    self.assertEqual(caught.exception.code, Exit.INDEX)
                    self.assertIn("Timed out", caught.exception.message)
                    child.stdin.write("release\n")
                    child.stdin.flush()
                    child.wait(timeout=5)
                    self.assertEqual(child.returncode, 0)
                finally:
                    if child.poll() is None:
                        child.kill()
                        child.wait(timeout=5)

            # After holder terminates, lock is immediately acquirable.
            with lock.exclusive(home, timeout=0.5):
                pass

    def test_simulated_windows_lock_contention_retry_timeout_and_release(self) -> None:
        # 1. Contention clears on attempt 3 -> acquires cleanly.
        attempts = [33, 33, 0]
        sleeps: list[float] = []
        now = [0.0]

        def fake_clock() -> float:
            return now[0]

        def fake_sleep(dt: float) -> None:
            sleeps.append(dt)
            now[0] += dt

        platform_compat.acquire_file_lock(
            42,
            timeout=0.5,
            poll_interval=0.02,
            sleep=fake_sleep,
            clock=fake_clock,
            is_windows=True,
            win32_lock=lambda _fd, _nb: attempts.pop(0),
        )
        self.assertEqual(len(sleeps), 2)

        # 2. Persistent contention -> raises TimeoutError (never silently succeeds).
        now[0] = 0.0
        with self.assertRaises(TimeoutError):
            platform_compat.acquire_file_lock(
                42,
                timeout=0.05,
                poll_interval=0.02,
                sleep=fake_sleep,
                clock=fake_clock,
                is_windows=True,
                win32_lock=lambda _fd, _nb: 33,
            )

        # 3. Unexpected Windows error fails immediately without waiting.
        with self.assertRaises(OSError):
            platform_compat.acquire_file_lock(
                42,
                timeout=1.0,
                is_windows=True,
                win32_lock=lambda _fd, _nb: 6,  # ERROR_INVALID_HANDLE
            )

        # 4. Unlock ignores ERROR_NOT_LOCKED (158) and raises on unexpected error.
        platform_compat.release_file_lock(42, is_windows=True, win32_unlock=lambda _fd: 158)
        with self.assertRaises(OSError):
            platform_compat.release_file_lock(42, is_windows=True, win32_unlock=lambda _fd: 6)


class PortableBinaryIOAndAtomicWriteTests(unittest.TestCase):
    def test_replace_with_retry_handles_simulated_windows_sharing_violations_and_preserves_target(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            dst = root / "target.md"
            src = root / "target.tmp"
            dst.write_bytes(b"original-content\n")
            src.write_bytes(b"updated-content\n")

            # Recovers on 3rd attempt under simulated Windows sharing violation (WinError 32).
            calls = 0
            sleeps: list[float] = []

            def flaky_replace(a: Path, b: Path) -> None:
                nonlocal calls
                calls += 1
                if calls < 3:
                    err = PermissionError(13, "sharing violation")
                    err.winerror = 32  # type: ignore[attr-defined]
                    raise err
                os.replace(a, b)

            platform_compat.replace_with_retry(
                src,
                dst,
                max_attempts=5,
                base_delay=0.005,
                sleep=sleeps.append,
                replace_fn=flaky_replace,
                is_windows=True,
            )
            self.assertEqual(calls, 3)
            self.assertEqual(sleeps, [0.005, 0.01])
            self.assertEqual(dst.read_bytes(), b"updated-content\n")

            # Exhausted Windows sharing retries leave destination untouched and clean up temp file.
            locked_err = PermissionError(13, "sharing violation")
            locked_err.winerror = 32  # type: ignore[attr-defined]
            with mock.patch("owlog.atomic.replace_with_retry", side_effect=locked_err), mock.patch(
                "owlog.atomic.is_retryable_replace_error", return_value=True
            ):
                with self.assertRaises(PermissionError):
                    atomic.atomic_write(dst, b"never-partial\n", mode=0o600)
            self.assertEqual(dst.read_bytes(), b"updated-content\n")
            self.assertEqual(list(root.glob("*.owlog-tmp")), [])

            # Write-phase failure also cleans up partial temp file and keeps destination untouched.
            with mock.patch("owlog.atomic.write_all", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    atomic.atomic_write(dst, b"never-partial\n", mode=0o600)
            self.assertEqual(dst.read_bytes(), b"updated-content\n")
            self.assertEqual(list(root.glob("*.owlog-tmp")), [])

            # POSIX PermissionError is NOT retried.
            posix_calls = 0

            def posix_denied(_a: Path, _b: Path) -> None:
                nonlocal posix_calls
                posix_calls += 1
                raise PermissionError(errno.EACCES, "denied")

            with self.assertRaises(PermissionError):
                platform_compat.replace_with_retry(
                    src, dst, max_attempts=5, sleep=lambda _d: None, replace_fn=posix_denied, is_windows=False
                )
            self.assertEqual(posix_calls, 1)

    def test_binary_sha256_parity_tail_byte_fallback_and_non_ntfs_atomic_create(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            # LF-only binary payload stays byte-identical with matching SHA-256.
            payload = b"---\nid: 20261214T000000Z-abcdef\n---\nline1\nline2\n\x00\xff\n"
            expected_sha = hashlib.sha256(payload).hexdigest()
            target = root / "note.bin"
            atomic.atomic_write(target, payload, mode=0o600)
            self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(), expected_sha)
            if sys.platform != "win32":
                self.assertEqual(stat.S_IMODE(target.stat().st_mode) & 0o077, 0)

            # read_tail_byte fallback matches pread on empty, non-LF, and LF files.
            sample = root / "audit.jsonl"
            sample.write_bytes(b'{"a":1}')
            fd = os.open(sample, os.O_RDWR)
            try:
                self.assertEqual(platform_compat.read_tail_byte(fd, 0, use_pread=False), b"")
                self.assertEqual(platform_compat.read_tail_byte(fd, 7, use_pread=False), b"}")
                if hasattr(os, "pread"):
                    self.assertEqual(
                        platform_compat.read_tail_byte(fd, 7, use_pread=True),
                        platform_compat.read_tail_byte(fd, 7, use_pread=False),
                    )
            finally:
                os.close(fd)

            # Audit append works cleanly when using the non-pread fallback path.
            home = root / "home"
            ensure_home(home)
            af = audit_file(home)
            af.write_bytes(b'{"command":"init","exit_code":0}')  # missing trailing LF
            with mock.patch("owlog.audit.read_tail_byte", side_effect=lambda f, s: platform_compat.read_tail_byte(f, s, use_pread=False)):
                audit.append(home, command="remember", project_id=None, record_id="20261214T000000Z-123456", title="t", paths=[], exit_code=0)
            lines = af.read_bytes().splitlines()
            self.assertEqual(len(lines), 2)

            # Simulated Windows non-NTFS atomic_create fallback creates absent file and refuses overwrite.
            created = root / "created.md"
            unsupported = OSError(errno.ENOTSUP, "hardlinks unsupported")
            with mock.patch("owlog.atomic.os.link", side_effect=unsupported), mock.patch(
                "owlog.atomic.is_hardlink_unsupported_error", return_value=True
            ):
                atomic.atomic_create(created, b"first\n", mode=0o600)
                self.assertEqual(created.read_bytes(), b"first\n")
                with self.assertRaises(OwlogError) as caught:
                    atomic.atomic_create(created, b"second\n", mode=0o600)
                self.assertEqual(caught.exception.code, Exit.PATH)
                self.assertEqual(created.read_bytes(), b"first\n")


class PortableSQLiteURIsAndFTS5Tests(unittest.TestCase):
    def test_sqlite_readonly_uri_covers_posix_windows_unc_spaces_unicode_and_special_chars(self) -> None:
        self.assertEqual(
            platform_compat.sqlite_readonly_uri(PurePosixPath("/Users/alice/.owlog/index.sqlite")),
            "file:///Users/alice/.owlog/index.sqlite?mode=ro",
        )
        self.assertEqual(
            platform_compat.sqlite_readonly_uri(PureWindowsPath(r"C:\Users\Alice\.owlog\index.sqlite")),
            "file:///C:/Users/Alice/.owlog/index.sqlite?mode=ro",
        )
        self.assertEqual(
            platform_compat.sqlite_readonly_uri(r"c:\Users\Developer\My Notes\a#b?c%20\index.sqlite"),
            "file:///C:/Users/Developer/My%20Notes/a%23b%3Fc%2520/index.sqlite?mode=ro",
        )
        self.assertEqual(
            platform_compat.sqlite_readonly_uri(r"\\?\D:\Data\ğüş\index.sqlite"),
            "file:///D:/Data/%C4%9F%C3%BC%C5%9F/index.sqlite?mode=ro",
        )
        self.assertEqual(
            platform_compat.sqlite_readonly_uri(r"\\fileserver\team share\owlog\index.sqlite"),
            "file://fileserver/team%20share/owlog/index.sqlite?mode=ro",
        )
        with self.assertRaises(ValueError):
            platform_compat.sqlite_readonly_uri("relative/index.sqlite")

    def test_native_sqlite_open_reader_works_with_spaces_unicode_and_uri_special_chars(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            # Windows NTFS forbids '?' in filenames; URI '?' escaping is tested above.
            folder_name = "my #home % ğüş" if sys.platform == "win32" else "my #home?% ğüş"
            tricky = Path(raw) / folder_name
            tricky.mkdir()
            ensure_home(tricky)
            remember(
                tricky,
                scope="global",
                project_id=None,
                type_name="fact",
                title="URI edge test",
                body="Portable SQLite URI works with special path characters.",
                tags=("uri",),
                supersedes=None,
            )
            db = global_db(tricky)
            conn = index.open_reader(db)
            try:
                rows = conn.execute("SELECT record_id FROM records_meta").fetchall()
                self.assertEqual(len(rows), 1)
            finally:
                conn.close()

    def test_fts5_and_fts5vocab_diagnostics_and_index_replace_busy_error(self) -> None:
        # Native FTS5 + fts5vocab probe succeeds on current runtime.
        mem = sqlite3.connect(":memory:")
        try:
            index.assert_fts5(mem)
        finally:
            mem.close()

        # Missing fts5vocab raises actionable OwlogError mentioning fts5vocab.
        class _NoVocabConn:
            def __init__(self) -> None:
                self.dropped: list[str] = []

            def execute(self, sql: str, *_args):
                if "fts5vocab" in sql:
                    raise sqlite3.OperationalError("no such module: fts5vocab")
                if sql.startswith("DROP TABLE"):
                    self.dropped.append(sql)
                return None

        fake = _NoVocabConn()
        with self.assertRaises(OwlogError) as caught:
            index.assert_fts5(fake)  # type: ignore[arg-type]
        self.assertEqual(caught.exception.code, Exit.INDEX)
        self.assertIn("fts5vocab", caught.exception.message)
        self.assertTrue(fake.dropped)

        # Index replace cleans up temp file and surfaces actionable error on persistent Windows lock.
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            tmp = root / ".index.sqlite.rebuild.owlog-tmp"
            dst = root / "index.sqlite"
            tmp.write_bytes(b"new-db")
            dst.write_bytes(b"old-db")
            with mock.patch("owlog.index.replace_with_retry", side_effect=PermissionError("in use")):
                with self.assertRaises(OwlogError) as caught2:
                    index.os_replace(tmp, dst)
            self.assertEqual(caught2.exception.code, Exit.INDEX)
            self.assertIn("in use", caught2.exception.message)
            self.assertFalse(tmp.exists())
            self.assertEqual(dst.read_bytes(), b"old-db")

    def test_existing_memory_and_checkpoint_compatibility_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            project = root / "repo"
            git_repo(project, None)
            (project / "app.py").write_text("def ok(): return True\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=project, check=True, capture_output=True)
            init_project(home, project, share_with=None, stamp="2026-12-14T00:00:00Z")
            rem = run_cli(
                home,
                ["remember", "--project", "--path", str(project), "--type", "decision", "--title", "Core", "SQLite cache stays rebuildable."],
            )
            self.assertEqual(rem.returncode, Exit.OK, rem.stderr)
            rec = run_cli(home, ["recall", "--path", str(project), "rebuildable"])
            self.assertEqual(rec.returncode, Exit.OK, rec.stderr)
            self.assertIn("SQLite cache stays rebuildable.", rec.stdout)
            chk = run_cli(
                home,
                ["checkpoint", "save", "--path", str(project), "--id-only", "--current-task", "Core check", "--next-action", "Verify"],
            )
            self.assertEqual(chk.returncode, Exit.OK, chk.stderr)
            res = run_cli(home, ["resume", "--path", str(project)])
            self.assertEqual(res.returncode, Exit.OK, res.stderr)
            self.assertIn("Core check", res.stdout)


if __name__ == "__main__":
    unittest.main()
