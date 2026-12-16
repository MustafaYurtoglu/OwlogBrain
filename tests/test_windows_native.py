"""Native Windows 10/11 integration and security test suite.

Clearly separates:
- ``WindowsNativeTests``: runs on ordinary unprivileged Windows 10/11 installations
  (no Administrator elevation, no Developer Mode, no WSL required).
- ``WindowsPrivilegedSymlinkTests``: tests Windows file symbolic links, which
  require Developer Mode or ``SeCreateSymbolicLinkPrivilege`` (explicitly skipped
  with a privilege diagnostic on ``WinError 1314``).

On macOS/Linux, every test in this module is explicitly skipped via
``@unittest.skipUnless(sys.platform == "win32", ...)`` and is NEVER counted as
a passed native Windows verification.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from owlog import atomic, audit, git_fingerprint, hooks, identity, index, lock, platform_compat
from owlog.errors import Exit, OwlogError
from tests.helpers import ROOT, git_repo, make_windows_junction, run_cli

_WINDOWS_ONLY = unittest.skipUnless(
    sys.platform == "win32",
    "Native Windows test — requires real Windows 10/11 OS (Phases 10.5.5-10.5.6)",
)


def _powershell_exe() -> str | None:
    return shutil.which("pwsh") or shutil.which("powershell")


@_WINDOWS_ONLY
class WindowsNativeTests(unittest.TestCase):
    """Unprivileged native Windows verification (ordinary Windows 10/11 user)."""

    def test_lockfileex_contention_timeout_and_crash_release(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            home.mkdir()
            ready_file = Path(raw) / "locked.ready"
            holder_code = (
                "from pathlib import Path\n"
                "import time\n"
                "from owlog.lock import exclusive\n"
                f"with exclusive(Path({str(home)!r})):\n"
                f"    Path({str(ready_file)!r}).write_text('ready', encoding='utf-8')\n"
                "    time.sleep(30)\n"
            )
            env = os.environ.copy()
            env["PYTHONPATH"] = str(ROOT)
            holder = subprocess.Popen(
                [sys.executable, "-B", "-c", holder_code],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                deadline = time.monotonic() + 5.0
                while not ready_file.exists() and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertTrue(ready_file.exists(), "Lock holder did not signal readiness")

                # Contending process/call times out cleanly while LockFileEx is held.
                fd = os.open(home / ".lock", os.O_RDWR)
                try:
                    with self.assertRaises(TimeoutError):
                        platform_compat.acquire_file_lock(fd, timeout=0.15)
                finally:
                    os.close(fd)

                # Hard-killing the holder must cause the Windows kernel to release LockFileEx.
                holder.kill()
                holder.wait(timeout=5.0)

                with lock.exclusive(home):
                    self.assertTrue((home / ".lock").is_file())
            finally:
                if holder.poll() is None:
                    holder.kill()
                    holder.wait(timeout=5.0)

    def test_ntfs_atomic_replacement_binary_integrity_and_audit_parity(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            home.mkdir()
            target = root / "binary.dat"
            payload = b"line1\nline2\r\n\x00\x1a\xffunicode:\xc4\xb0\xc4\x9f\xc5\x9f\n"
            expected_sha = hashlib.sha256(payload).hexdigest()

            atomic.atomic_write(target, payload, mode=0o600)
            self.assertEqual(target.read_bytes(), payload)
            self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(), expected_sha)

            updated = b"replaced\nsecond-line\r\n"
            atomic.atomic_write(target, updated, mode=0o600)
            self.assertEqual(target.read_bytes(), updated)
            self.assertEqual(list(root.glob("*.owlog-tmp*")), [])

            audit.append(
                home,
                command="remember",
                project_id="global",
                record_id="20261214T000000Z-win123",
                title="Binary parity",
                paths=[],
                exit_code=0,
                actor="user",
            )
            self.assertIn("20261214T000000Z-win123", audit.confirmed_ids(home))

    def test_windows_sqlite_fts5_fts5vocab_and_readonly_uri(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw) / "spaced & unicode İ dir"
            root.mkdir()
            home = root / "home"
            project = root / "project"
            project.mkdir()

            conn = sqlite3.connect(":memory:")
            try:
                index.assert_fts5(conn)
            finally:
                conn.close()

            self.assertEqual(run_cli(home, ["init", "--path", str(project)]).returncode, Exit.OK)
            remembered = run_cli(
                home,
                [
                    "remember",
                    "--project",
                    "--path",
                    str(project),
                    "--type",
                    "decision",
                    "--title",
                    "Windows FTS5",
                    "SQLite FTS5 and fts5vocab work natively on Windows 11.",
                ],
            )
            self.assertEqual(remembered.returncode, Exit.OK, remembered.stderr)
            recalled = run_cli(home, ["recall", "--path", str(project), "fts5vocab natively"])
            self.assertEqual(recalled.returncode, Exit.OK, recalled.stderr)
            self.assertIn("Windows FTS5", recalled.stdout)

            db = next((home / "projects").glob("*/index.sqlite"))
            uri = platform_compat.sqlite_readonly_uri(db)
            self.assertTrue(uri.startswith("file:///"))
            reader = index.open_reader(db)
            try:
                with self.assertRaises(sqlite3.OperationalError):
                    reader.execute("CREATE TABLE forbidden (x INT)")
            finally:
                reader.close()

    def test_unprivileged_ntfs_junction_rejected_across_home_memory_and_project(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            real_home = root / "real-home"
            real_home.mkdir()
            junction_home = root / "junction-home"
            make_windows_junction(junction_home, real_home)
            self.assertTrue(platform_compat.is_link_or_reparse(junction_home))

            project = root / "project"
            project.mkdir()
            blocked_home = run_cli(junction_home, ["init", "--path", str(project)])
            self.assertEqual(blocked_home.returncode, Exit.PATH, blocked_home.stderr)

            # Real home + junctioned project root -> refused by project-root operations;
            # junctioned .owlog directory inside a real project -> refused by init.
            junction_project = root / "junction-project"
            make_windows_junction(junction_project, project)
            blocked_cp = run_cli(real_home, ["checkpoint", "save", "--path", str(junction_project), "--task", "no"])
            self.assertEqual(blocked_cp.returncode, Exit.PATH, blocked_cp.stderr)
            blocked_agents = run_cli(real_home, ["agents", "status", "--path", str(junction_project)])
            self.assertEqual(blocked_agents.returncode, Exit.PATH, blocked_agents.stderr)

            outside_pointer = root / "outside-owlog"
            outside_pointer.mkdir()
            project_bad_ptr = root / "project-bad-ptr"
            project_bad_ptr.mkdir()
            make_windows_junction(project_bad_ptr / ".owlog", outside_pointer)
            blocked_ptr = run_cli(real_home, ["init", "--path", str(project_bad_ptr)])
            self.assertEqual(blocked_ptr.returncode, Exit.PATH, blocked_ptr.stderr)

            # Real init, then replace memory dir with NTFS junction -> refused.
            self.assertEqual(run_cli(real_home, ["init", "--path", str(project)]).returncode, Exit.OK)
            outside = root / "outside"
            outside.mkdir()
            memory = next((real_home / "projects").glob("*/memory"))
            memory.rename(root / "moved-memory")
            make_windows_junction(memory, outside)
            blocked_mem = run_cli(
                real_home,
                ["remember", "--project", "--path", str(project), "--type", "fact", "--title", "Leak", "Never write"],
            )
            self.assertEqual(blocked_mem.returncode, Exit.PATH, blocked_mem.stderr)
            self.assertEqual(list(outside.glob("*.md")), [])

    def test_reserved_names_and_ntfs_alternate_data_streams_rejected(self) -> None:
        for bad in ("CON", "NUL.txt", "COM1.md", "LPT9", "notes.md:hidden", "sub/AUX.py"):
            self.assertIsNone(platform_compat.validate_relative_path(bad), bad)
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            project = root / "project"
            project.mkdir()
            self.assertEqual(run_cli(home, ["init", "--path", str(project)]).returncode, Exit.OK)
            for bad_file in ("CON.txt", "README.md:secret"):
                res = run_cli(
                    home,
                    ["checkpoint", "save", "--path", str(project), "--task", "check", "--file", bad_file],
                )
                self.assertEqual(res.returncode, Exit.PATH, (bad_file, res.stderr))

    def test_project_identity_normalization_and_git_linked_worktree_fingerprinting(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repo = root / "MainRepo"
            git_repo(repo, "https://github.com/example/demo.git")
            (repo / "app.py").write_text("print('ok')\n", encoding="utf-8")
            subprocess.run(["git", "add", "app.py"], cwd=repo, check=True, capture_output=True)
            subprocess.run(
                ["git", "-c", "user.email=test@example.invalid", "-c", "user.name=Test", "commit", "-m", "init"],
                cwd=repo,
                check=True,
                capture_output=True,
            )

            # Equivalent Windows path spellings produce the same project_id.
            canonical_id = identity.path_project_id(repo.resolve())
            lower_id = identity.path_project_id(Path(str(repo.resolve()).lower()))
            self.assertEqual(canonical_id, lower_id)

            # Linked worktree fingerprinting works natively with Git for Windows.
            worktree = root / "LinkedWt"
            subprocess.run(
                ["git", "worktree", "add", "-b", "wt-branch", str(worktree)],
                cwd=repo,
                check=True,
                capture_output=True,
            )
            (worktree / "untracked.txt").write_text("hello\r\n", encoding="utf-8")
            facts = git_fingerprint.git_facts(worktree)
            self.assertEqual(facts["status"], "dirty")
            self.assertEqual(facts["branch"], "wt-branch")
            self.assertNotEqual(facts["commit"], "unknown")
            self.assertNotEqual(facts["dirty_fingerprint"], "unknown")
            self.assertEqual(facts["changes"]["coverage"], "complete")
            self.assertNotEqual(facts["changes"]["untracked"], "none")

    def test_bounded_command_timeout_terminates_descendant_tree(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            pid_file = Path(raw) / "child.pid"
            script = (
                "import subprocess, sys, time\n"
                "from pathlib import Path\n"
                "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])\n"
                f"Path({str(pid_file)!r}).write_text(str(child.pid), encoding='utf-8')\n"
                "time.sleep(30)\n"
            )
            started = time.monotonic()
            out = identity.bounded_command(
                [sys.executable, "-B", "-c", script],
                time.monotonic() + 0.6,
            )
            elapsed = time.monotonic() - started
            self.assertIsNone(out)
            self.assertLess(elapsed, 5.0)
            if pid_file.exists():
                child_pid = int(pid_file.read_text(encoding="utf-8").strip())
                # Verify grandchild is no longer running after taskkill /T /F.
                probe = subprocess.run(
                    ["tasklist", "/FI", f"PID eq {child_pid}"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    check=False,
                )
                self.assertNotIn(str(child_pid), probe.stdout)

    def test_cmd_and_powershell_launchers_args_unicode_exit_codes_and_version_guard(self) -> None:
        cmd_launcher = ROOT / "bin" / "owlog.cmd"
        ps1_launcher = ROOT / "bin" / "owlog.ps1"
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home with spaces"
            project = root / "Proje İğş Dir"
            project.mkdir()

            # 1. CMD launcher: init, remember with spaces + Unicode + literal '!', recall, non-zero exit code.
            cmd_init = subprocess.run(
                ["cmd.exe", "/d", "/c", str(cmd_launcher), "--home", str(home), "init", "--path", str(project)],
                cwd=str(root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(cmd_init.returncode, Exit.OK, cmd_init.stderr)

            cmd_rem = subprocess.run(
                [
                    "cmd.exe",
                    "/d",
                    "/c",
                    str(cmd_launcher),
                    "--home",
                    str(home),
                    "remember",
                    "--project",
                    "--path",
                    str(project),
                    "--type",
                    "fact",
                    "--title",
                    "Unicode İğş!",
                    "Bang! preserved with spaces and Türkçe characters.",
                ],
                cwd=str(root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(cmd_rem.returncode, Exit.OK, cmd_rem.stderr)

            cmd_bad = subprocess.run(
                ["cmd.exe", "/d", "/c", str(cmd_launcher), "unknown-subcommand-xyz"],
                cwd=str(root),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertNotEqual(cmd_bad.returncode, 0)

            # 2. CMD launcher rejects Microsoft Store redirect stub & CMD metachars in OWLOG_PYTHON.
            stub_env = os.environ.copy()
            stub_env["OWLOG_PYTHON"] = r"C:\Users\Test\AppData\Local\Microsoft\WindowsApps\python.exe"
            cmd_stub = subprocess.run(
                ["cmd.exe", "/d", "/c", str(cmd_launcher), "--help"],
                cwd=str(root),
                env=stub_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertNotEqual(cmd_stub.returncode, 0)
            self.assertIn("Microsoft Store", cmd_stub.stderr)

            # 3. PowerShell launcher (Bypass only for the child invocation, never mutating policy).
            pwsh = _powershell_exe()
            if pwsh:
                ps_recall = subprocess.run(
                    [
                        pwsh,
                        "-NoProfile",
                        "-ExecutionPolicy",
                        "Bypass",
                        "-File",
                        str(ps1_launcher),
                        "--home",
                        str(home),
                        "recall",
                        "--path",
                        str(project),
                        "Bang!",
                    ],
                    cwd=str(root),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    check=False,
                )
                self.assertEqual(ps_recall.returncode, Exit.OK, ps_recall.stderr)
                self.assertIn("Bang! preserved", ps_recall.stdout)

                ps_stub = subprocess.run(
                    [pwsh, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1_launcher), "--help"],
                    cwd=str(root),
                    env=stub_env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    check=False,
                )
                self.assertNotEqual(ps_stub.returncode, 0)

    def test_cwd_git_shadowing_and_hook_injection_refused_natively(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            poison = root / "git.cmd"
            poison.write_text("@echo poisoned\r\n", encoding="utf-8")
            prev = Path.cwd()
            try:
                os.chdir(root)
                found = platform_compat.find_git_executable(env_path=f".;{root}")
                if found is not None:
                    self.assertNotEqual(Path(found).resolve(), poison.resolve())
            finally:
                os.chdir(prev)

            home = root / "home"
            evil = root / "repo&whoami"
            evil.mkdir()
            with self.assertRaises(OwlogError):
                hooks.manage(home, evil, "claude", "preview", "")
            with self.assertRaises(OwlogError):
                hooks.manage(home, evil, "codex", "preview", "")


@_WINDOWS_ONLY
class WindowsPrivilegedSymlinkTests(unittest.TestCase):
    """Requires Developer Mode or SeCreateSymbolicLinkPrivilege on Windows."""

    def test_windows_file_symlink_rejected_when_privilege_available(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            outside = root / "outside.md"
            outside.write_text("SECRET\n", encoding="utf-8")
            link = root / "link.md"
            try:
                link.symlink_to(outside)
            except OSError as exc:
                if getattr(exc, "winerror", None) == 1314:
                    self.skipTest("Windows file symlinks require Developer Mode or SeCreateSymbolicLinkPrivilege")
                raise
            self.assertTrue(platform_compat.is_link_or_reparse(link))


if __name__ == "__main__":
    unittest.main()
