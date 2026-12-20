"""Deterministic Phase 10.5.3 cross-platform security, Git, and deadline tests.

Clearly separates:
- Native macOS/POSIX verification (real symlinks, real git repos & linked worktrees,
  real subprocess timeout/output-cap termination, real macOS project_id invariance,
  real SIGALRM restoration).
- Simulated Windows verification (NTFS junctions & FILE_ATTRIBUTE_REPARSE_POINT,
  Windows reserved device names/ADS/UNC/drive-relative paths, case-folded Windows
  canonical identity, portable dir_fd-free Git probe, non-SIGALRM deadline paths).
Real Windows NTFS junctions, kernel ACLs, and Git for Windows still require native
Windows verification in Phases 10.5.5-10.5.6.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from owlog import context, discover, evidence, git_fingerprint, identity, lifecycle, markdown, platform_compat, security, unified
from owlog.errors import Exit, OwlogError
from owlog.store import ensure_home
from tests.helpers import IS_WINDOWS, git_repo, make_dir_link, run_cli


class WindowsPathValidationTests(unittest.TestCase):
    def test_reserved_device_names_ads_unc_drive_relative_and_trailing_space_dot_rejected(self) -> None:
        bad_names = (
            "CON",
            "con",
            "NUL",
            "PRN.txt",
            "AUX.md",
            "COM1",
            "com9.py",
            "LPT1.json",
            "CON .txt",
            "note.md:hidden",
            "app.py:Zone.Identifier",
            "trailing.",
            "trailing ",
            "bad<name>.py",
            "bad|name.py",
            "bad?name.py",
            "bad*name.py",
            "bad\x01name.py",
        )
        for name in bad_names:
            self.assertTrue(platform_compat.has_windows_unsafe_component(name), name)

        bad_relatives = (
            "CON",
            "src/NUL.py",
            "src/COM1/index.ts",
            "src/app.py:stream",
            "C:relative/file.py",
            "C:\\Users\\alice\\file.py",
            "C:/Users/alice/file.py",
            "\\Windows\\System32\\cmd.exe",
            "\\\\server\\share\\file.py",
            "//server/share/file.py",
            "\\\\?\\C:\\file.py",
            "\\\\.\\PhysicalDrive0",
            "src\\mixed/path.py",
            "src/trailing./file.py",
            "src/trailing /file.py",
            "../escape.py",
            "~/.ssh/id_rsa",
        )
        for rel in bad_relatives:
            self.assertIsNone(platform_compat.validate_relative_path(rel), rel)
            self.assertIsNone(evidence.normalize_relative_file(rel), rel)
            self.assertFalse(markdown._safe_file_ref(rel), rel)

        # Valid relative paths still pass.
        for ok in ("src/app.py", "packages/ui/index.tsx", ".agents/skills/demo/SKILL.md", "docs/adr/ADR-001.md"):
            self.assertIsNotNone(platform_compat.validate_relative_path(ok), ok)
            self.assertEqual(evidence.normalize_relative_file(ok), ok)

        # safe_child rejects reserved Windows names and ADS.
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            for bad in ("CON.md", "NUL", "note.md:ads", "space ", "dot."):
                with self.assertRaises(OwlogError, msg=bad) as caught:
                    security.safe_child(root, bad)
                self.assertEqual(caught.exception.code, Exit.PATH)

    def test_absolute_root_validation_accepts_valid_windows_and_macos_and_rejects_ambiguous(self) -> None:
        # Legitimate Windows absolute paths allowed.
        for valid_win in (r"C:\Users\Alice\Projects\OwlogBrain", "D:/dev/my-app", r"\\?\C:\Users\Alice\Repo"):
            self.assertIsNone(platform_compat.validate_absolute_root_path(valid_win, is_windows=True), valid_win)
        # Legitimate macOS absolute paths allowed.
        self.assertIsNone(platform_compat.validate_absolute_root_path("/Users/alice/dev/OwlogBrain", is_windows=False))

        # Unsupported/ambiguous Windows root forms rejected with actionable diagnostics.
        for invalid_win in (
            r"\\fileserver\share\repo",
            "//fileserver/share/repo",
            r"\\?\UNC\fileserver\share\repo",
            r"\\.\PhysicalDrive0",
            r"C:relative\repo",
            r"\Users\Alice\Repo",
            r"C:\Users\Alice\Repo:ads",
            r"C:\Users\Alice\CON\Repo",
            r"C:\Users\Alice\Repo.",
            r"C:\Users\Alice\Repo ",
        ):
            msg = platform_compat.validate_absolute_root_path(invalid_win, is_windows=True)
            self.assertIsNotNone(msg, invalid_win)


class ReparsePointAndIntermediateLinkSecurityTests(unittest.TestCase):
    def test_simulated_windows_junction_and_reparse_attribute_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            target = Path(raw) / "dir"
            target.mkdir()
            # 1. Simulated NTFS junction (is_symlink=False, isjunction=True).
            self.assertTrue(
                platform_compat.is_link_or_reparse(
                    target,
                    is_symlink_fn=lambda _p: False,
                    is_junction_fn=lambda _p: True,
                )
            )
            # 2. Simulated reparse point attribute (is_symlink=False, isjunction=False, FILE_ATTRIBUTE_REPARSE_POINT set).
            fake_stat = SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_file_attributes=0x0400)
            self.assertTrue(
                platform_compat.is_link_or_reparse(
                    target,
                    is_symlink_fn=lambda _p: False,
                    is_junction_fn=lambda _p: False,
                    lstat_fn=lambda _p: fake_stat,
                )
            )
            # 3. Normal non-reparse directory returns False.
            clean_stat = SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_file_attributes=0x0010)
            self.assertFalse(
                platform_compat.is_link_or_reparse(
                    target,
                    is_symlink_fn=lambda _p: False,
                    is_junction_fn=lambda _p: False,
                    lstat_fn=lambda _p: clean_stat,
                )
            )
            # 4. Unexpected lstat OSError fails closed (returns True).
            self.assertTrue(
                platform_compat.is_link_or_reparse(
                    target,
                    is_symlink_fn=lambda _p: False,
                    is_junction_fn=lambda _p: False,
                    lstat_fn=lambda _p: (_ for _ in ()).throw(PermissionError("unreadable")),
                )
            )

    def test_intermediate_symlink_directory_rejected_across_context_and_home_guards(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            outside = root / "outside"
            outside.mkdir()
            (outside / "secret.py").write_text("x = 1\n", encoding="utf-8")

            proj = root / "proj"
            proj.mkdir()
            make_dir_link(self, proj / "linked_dir", outside)

            # context.safe_project_file refuses intermediate symlink directory.
            self.assertIsNone(context.safe_project_file(proj, "linked_dir/secret.py"))

            # security.refuse_symlinks_under_home refuses intermediate junction/reparse point.
            home = root / "home"
            sub = home / "projects" / "path-0123456789abcdef" / "memory"
            sub.mkdir(parents=True)
            note = sub / "20261214T000000Z-abcdef.md"
            note.write_text("hi\n", encoding="utf-8")
            with mock.patch(
                "owlog.security.is_link_or_reparse",
                side_effect=lambda p: p == sub,
            ):
                with self.assertRaises(OwlogError) as caught:
                    security.refuse_symlinks_under_home(home, note)
                self.assertEqual(caught.exception.code, Exit.PATH)


class ProjectIdentityNormalizationTests(unittest.TestCase):
    def test_windows_equivalent_paths_match_and_macos_project_id_stays_exact(self) -> None:
        # Windows canonicalization & case-folded equality.
        variants = (
            r"C:\Users\Alice\Projects\OwlogBrain",
            r"c:\users\alice\projects\owlogbrain\\",
            "C:/Users/Alice/Projects/OwlogBrain/",
            r"\\?\C:\Users\Alice\Projects\OwlogBrain",
        )
        keys = {platform_compat.path_identity_key(v, is_windows=True) for v in variants}
        self.assertEqual(len(keys), 1)
        self.assertTrue(platform_compat.same_canonical_path(variants[0], variants[2], is_windows=True))
        self.assertFalse(
            platform_compat.same_canonical_path(
                r"C:\Users\Alice\Repo",
                r"D:\Users\Alice\Repo",
                is_windows=True,
            )
        )
        # Overlap detection is case-insensitive on Windows.
        self.assertTrue(
            platform_compat.path_is_within_or_equal(
                r"c:\users\alice\home\nested\proj",
                r"C:\Users\Alice\Home",
                is_windows=True,
            )
        )

        # macOS / POSIX project_id hash MUST remain byte-identical to str(resolved).
        posix_sample = "/Users/alice/development/OwlogBrain"
        self.assertEqual(
            platform_compat.path_identity_key(posix_sample, is_windows=False),
            posix_sample,
        )
        sample = Path(posix_sample)
        expected_key = platform_compat.path_identity_key(sample)
        expected = "path-" + hashlib.sha256(expected_key.encode("utf-8")).hexdigest()[:16]
        self.assertEqual(identity.path_project_id(sample), expected)
        if not IS_WINDOWS:
            self.assertEqual(expected_key, posix_sample)


class PortableBoundedSubprocessAndGitFingerprintTests(unittest.TestCase):
    def test_bounded_command_returns_if_pipe_writer_cannot_be_terminated(self) -> None:
        command = [sys.executable, "-c", "import time; time.sleep(10)"]
        with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
            try:
                with (
                    mock.patch("owlog.identity.subprocess.Popen", return_value=process),
                    mock.patch("owlog.identity._terminate_process_tree"),
                ):
                    started = time.monotonic()
                    self.assertIsNone(identity.bounded_command(command, started + 0.15))
                    self.assertLess(time.monotonic() - started, 5.0)
            finally:
                process.kill()
                process.wait(timeout=5.0)

    def test_bounded_command_enforces_deadline_and_output_cap_without_leaking(self) -> None:
        # 1. Normal bounded output succeeds.
        out = identity.bounded_command([sys.executable, "-B", "-c", "print('hello')"], time.monotonic() + 3.0)
        self.assertEqual((out or b"").strip(), b"hello")

        # 2. Timeout kills slow child quickly and returns None.
        started = time.monotonic()
        timed_out = identity.bounded_command(
            [sys.executable, "-B", "-c", "import time; time.sleep(5)"],
            time.monotonic() + 0.15,
        )
        self.assertIsNone(timed_out)
        self.assertLess(time.monotonic() - started, 2.0)

        # 3. Exceeding max_bytes terminates chatty child cleanly and returns None.
        capped = identity.bounded_command(
            [sys.executable, "-B", "-c", "import sys; sys.stdout.buffer.write(b'x' * 50000)"],
            time.monotonic() + 3.0,
            max_bytes=1024,
        )
        self.assertIsNone(capped)

    def test_find_git_executable_never_trusts_cwd_and_safe_git_env_isolates_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            fake_cwd = Path(raw)
            fake_git = fake_cwd / ("git.cmd" if IS_WINDOWS else "git")
            fake_git.write_text("@echo poisoned\r\n" if IS_WINDOWS else "#!/bin/sh\necho poisoned\n", encoding="utf-8")
            if not IS_WINDOWS:
                os.chmod(fake_git, 0o755)
            prev = Path.cwd()
            try:
                os.chdir(fake_cwd)
                found = platform_compat.find_git_executable(env_path=f".{os.pathsep}{fake_cwd}")
                if found is not None:
                    self.assertNotEqual(Path(found).resolve(), fake_git.resolve())
            finally:
                os.chdir(prev)

        with mock.patch.dict(
            os.environ,
            {"OPENAI_API_KEY": "sk-secret-value-1234567890", "SYSTEMROOT": r"C:\Windows", "PATHEXT": ".COM;.EXE;.BAT;.CMD"},
            clear=False,
        ):
            win_env = platform_compat.safe_git_env(is_windows=True, optional_locks=True)
            self.assertNotIn("OPENAI_API_KEY", win_env)
            self.assertEqual(win_env["GIT_TERMINAL_PROMPT"], "0")
            self.assertEqual(win_env["GIT_OPTIONAL_LOCKS"], "0")
            self.assertEqual(win_env["GIT_CONFIG_NOSYSTEM"], "1")
            self.assertEqual(win_env["GIT_CONFIG_GLOBAL"], "/dev/null")
            self.assertEqual(win_env["SYSTEMROOT"], r"C:\Windows")

        if not IS_WINDOWS:
            # Homebrew-style symlinked git outside CWD is accepted and resolved;
            # a symlink in PATH pointing back into CWD is rejected.
            with tempfile.TemporaryDirectory() as raw:
                base = Path(raw)
                cellar = base / "cellar" / "bin"
                brew_bin = base / "brew" / "bin"
                cwd_dir = base / "cwd"
                cellar.mkdir(parents=True)
                brew_bin.mkdir(parents=True)
                cwd_dir.mkdir(parents=True)
                real_git = cellar / "git"
                real_git.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
                os.chmod(real_git, 0o755)
                (brew_bin / "git").symlink_to(real_git)
                cwd_git = cwd_dir / "git"
                cwd_git.write_text("#!/bin/sh\necho poisoned\n", encoding="utf-8")
                os.chmod(cwd_git, 0o755)
                poison_bin = base / "poison-bin"
                poison_bin.mkdir()
                (poison_bin / "git").symlink_to(cwd_git)

                prev = Path.cwd()
                try:
                    os.chdir(cwd_dir)
                    found_brew = platform_compat.find_git_executable(env_path=str(brew_bin))
                    self.assertEqual(found_brew, str(real_git.resolve()))
                    found_poison = platform_compat.find_git_executable(
                        env_path=f"{poison_bin}{os.pathsep}{brew_bin}"
                    )
                    self.assertEqual(found_poison, str(real_git.resolve()))
                finally:
                    os.chdir(prev)

    def test_portable_git_probe_parity_security_race_detection_and_linked_worktree(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repo = root / "repo"
            git_repo(repo, None)
            (repo / "src").mkdir()
            clean_file = repo / "src" / "mod.py"
            clean_file.write_text("def answer():\n    return 42\n", encoding="utf-8", newline="\n")
            subprocess.run(["git", "add", "src/mod.py"], cwd=repo, check=True, capture_output=True)
            subprocess.run(
                ["git", "-c", "user.email=test@example.invalid", "-c", "user.name=Test", "commit", "-m", "init"],
                cwd=repo,
                check=True,
                capture_output=True,
            )

            # Portable probe matches POSIX dir_fd probe byte-for-byte on regular file.
            portable_bytes = git_fingerprint.probe(repo, Path("src/mod.py"), portable=True)
            self.assertEqual(portable_bytes, b"\x00def answer():\n    return 42\n")
            if not IS_WINDOWS:
                posix_bytes = git_fingerprint.probe(repo, Path("src/mod.py"), portable=False)
                self.assertEqual(portable_bytes, posix_bytes)

            # Portable probe returns None for missing file.
            self.assertIsNone(git_fingerprint.probe(repo, Path("src/absent.py"), portable=True))

            # Portable probe refuses symlinks, intermediate symlinks, hardlinks, credentials, and reserved names.
            outside = root / "outside.py"
            outside.write_text("x = 1\n", encoding="utf-8")
            try:
                (repo / "src" / "link.py").symlink_to(outside)
            except OSError as exc:
                if getattr(exc, "winerror", None) != 1314:
                    raise
            else:
                with self.assertRaises(ValueError):
                    git_fingerprint.probe(repo, Path("src/link.py"), portable=True)

            (repo / "src" / "hard.py").hardlink_to(clean_file)
            with self.assertRaises(ValueError):
                git_fingerprint.probe(repo, Path("src/hard.py"), portable=True)
            (repo / "src" / "hard.py").unlink()

            secret_file = repo / "src" / "leak.py"
            secret_file.write_text("API_KEY = 'supersecretvalue123456'\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                git_fingerprint.probe(repo, Path("src/leak.py"), portable=True)
            secret_file.unlink()

            with self.assertRaises(ValueError):
                git_fingerprint.probe(repo, Path("src/CON.py"), portable=True)

            # Simulate the target changing after the descriptor was read.
            real_lstat = os.lstat
            real_fstat = os.fstat
            descriptor_stats = 0

            def count_fstat(fd):
                nonlocal descriptor_stats
                descriptor_stats += 1
                return real_fstat(fd)

            def racing_lstat(p):
                st = real_lstat(p)
                if descriptor_stats >= 2 and Path(p) == target:
                    fields = {name: getattr(st, name) for name in dir(st) if name.startswith("st_")}
                    fields["st_mtime_ns"] += 1
                    return SimpleNamespace(**fields)
                return st

            target = (repo / "src" / "mod.py").resolve()
            with (
                mock.patch("owlog.git_fingerprint.os.fstat", side_effect=count_fstat),
                mock.patch("owlog.git_fingerprint.os.lstat", side_effect=racing_lstat),
            ):
                with self.assertRaisesRegex(ValueError, "file changed during fingerprint"):
                    git_fingerprint.probe(repo, Path("src/mod.py"), portable=True)

            # On Windows CPython 3.12+, fstat().st_ctime_ns (ChangeTime) can legitimately
            # differ from lstat().st_ctime_ns (CreationTime) even when the file is untouched.
            def win_ctime_fstat(fd):
                st = real_fstat(fd)
                return SimpleNamespace(
                    st_ino=st.st_ino,
                    st_dev=st.st_dev,
                    st_mtime_ns=st.st_mtime_ns,
                    st_ctime_ns=st.st_ctime_ns + 1000,
                    st_birthtime_ns=getattr(st, "st_birthtime_ns", st.st_ctime_ns),
                    st_size=st.st_size,
                    st_mode=st.st_mode,
                    st_nlink=st.st_nlink,
                )

            def win_ctime_lstat(p):
                st = real_lstat(p)
                return SimpleNamespace(
                    st_ino=st.st_ino,
                    st_dev=st.st_dev,
                    st_mtime_ns=st.st_mtime_ns,
                    st_ctime_ns=st.st_ctime_ns,
                    st_birthtime_ns=getattr(st, "st_birthtime_ns", st.st_ctime_ns),
                    st_size=st.st_size,
                    st_mode=st.st_mode,
                    st_nlink=st.st_nlink,
                    st_file_attributes=getattr(st, "st_file_attributes", 0),
                    st_reparse_tag=getattr(st, "st_reparse_tag", 0),
                )

            with (
                mock.patch("owlog.git_fingerprint.IS_WINDOWS", True),
                mock.patch("owlog.git_fingerprint.os.fstat", side_effect=win_ctime_fstat),
                mock.patch("owlog.git_fingerprint.os.lstat", side_effect=win_ctime_lstat),
            ):
                self.assertEqual(
                    git_fingerprint.probe(repo, Path("src/mod.py"), portable=True),
                    b"\x00def answer():\n    return 42\n",
                )

            # Cleanly handles linked Git worktree + dirty tracked/untracked/deleted state.
            wt = root / "linked-wt"
            subprocess.run(["git", "worktree", "add", "-b", "wt-branch", str(wt)], cwd=repo, check=True, capture_output=True)
            (wt / "src" / "mod.py").write_text("def answer():\n    return 99\n", encoding="utf-8")
            (wt / "src" / "new.py").write_text("def added(): return 1\n", encoding="utf-8")
            facts = git_fingerprint.git_facts(wt)
            self.assertEqual(facts["status"], "dirty")
            self.assertEqual(facts["changes"]["coverage"], "complete")
            self.assertNotEqual(facts["dirty_fingerprint"], "unknown")
            self.assertNotEqual(facts["changes"]["unstaged"], "none")
            self.assertNotEqual(facts["changes"]["untracked"], "none")


class PortableDeadlineTests(unittest.TestCase):
    def test_non_sigalrm_deadline_guard_enforces_discovery_and_lifecycle_bounds(self) -> None:
        # 1. Expired deadline triggers on_timeout and raises TimeoutError without SIGALRM.
        fired = [False]
        with self.assertRaises(TimeoutError):
            with platform_compat.deadline_guard(0.0, on_timeout=lambda: fired.__setitem__(0, True), is_windows=True):
                pass
        self.assertTrue(fired[0])

        # 2. ResearchBudget._read aborts mid-stream on monotonic deadline when SIGALRM is disabled.
        now = [0.0]

        class _SlowStream:
            def __init__(self) -> None:
                self.length = None
                self._closed = False

            def isclosed(self) -> bool:
                return self._closed

            def read1(self, _n: int) -> bytes:
                now[0] += 0.2
                return b"chunk"

        profile = unified.Profile(3, 1024, 0.1, 1750)
        budget = unified.ResearchBudget(profile, started=0.0, clock=lambda: now[0])
        with self.assertRaises(TimeoutError):
            budget._read(_SlowStream())
        self.assertEqual(budget.stopped, "time limit")

        # 3. ResearchBudget.get works in simulated Windows mode (no SIGALRM) and forwards timeout to urllib_transport.
        captured_timeout: list[float | None] = []

        def fake_urllib(url, **kwargs):
            captured_timeout.append(kwargs.get("timeout"))
            return 200, {}, b"{}"

        b2 = unified.ResearchBudget(unified.Profile(3, 1024, 5.0, 1750), started=time.monotonic())
        with mock.patch("owlog.platform_compat.supports_sigalrm_deadline", return_value=False), mock.patch(
            "owlog.unified.discover.urllib_transport", side_effect=fake_urllib
        ):
            status, _headers, body = b2.get("https://api.github.com/search/repositories")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"{}")
        self.assertEqual(len(captured_timeout), 1)
        self.assertIsNotNone(captured_timeout[0])
        assert captured_timeout[0] is not None
        self.assertGreater(captured_timeout[0], 0.0)
        self.assertLessEqual(captured_timeout[0], 5.0)

        # 4. lifecycle.dispatch works without SIGALRM and returns safe empty body on deadline overrun.
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            proj = root / "proj"
            git_repo(proj, None)
            ensure_home(home)
            payload = io.BytesIO(json.dumps({"session_id": "s1", "cwd": str(proj)}).encode("utf-8"))
            with mock.patch("owlog.platform_compat.supports_sigalrm_deadline", return_value=False):
                out = lifecycle.dispatch(home, proj, "codex", "Stop", payload)
            self.assertEqual(json.loads(out), {})

            # Simulated overrun after read -> returns safe empty JSON without raising.
            ticks = iter([0.0, 10.0, 10.0])
            with mock.patch("owlog.platform_compat.supports_sigalrm_deadline", return_value=False), mock.patch(
                "owlog.lifecycle.time.monotonic", side_effect=lambda: next(ticks)
            ):
                out2 = lifecycle.dispatch(home, proj, "codex", "Stop", io.BytesIO(b"{}"))
            self.assertEqual(json.loads(out2), {})

    def test_case_sensitive_windows_directory_collision_refused_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            dir_a = root / "App"
            dir_b = root / "app-distinct"
            dir_a.mkdir()
            dir_b.mkdir()
            with (
                mock.patch("owlog.identity.IS_WINDOWS", True),
                mock.patch("owlog.identity.canonical_project_path", side_effect=lambda p: str(p)),
                mock.patch("owlog.identity.path_project_id", return_value="path-0123456789abcdef"),
                mock.patch("owlog.identity.same_canonical_path", return_value=True),
                mock.patch("owlog.identity.is_same_filesystem_entry", return_value=False),
            ):
                identity.init_project(home, dir_a, share_with=None, stamp="2026-12-14T00:00:00Z")
                with self.assertRaises(OwlogError) as caught:
                    identity.init_project(home, dir_b, share_with=None, stamp="2026-12-14T00:00:00Z")
                self.assertEqual(caught.exception.code, Exit.PATH)
                self.assertIn("collision", caught.exception.message.casefold())

    def test_entrypoint_enforces_python_3_12_minimum_without_3_12_syntax(self) -> None:
        main_path = Path(__file__).resolve().parents[1] / "owlog" / "__main__.py"
        text = main_path.read_text(encoding="utf-8")
        self.assertIn("MIN_PYTHON = (3, 12)", text)
        self.assertIn("sys.version_info < MIN_PYTHON", text)
        self.assertLess(text.index("sys.version_info < MIN_PYTHON"), text.index("from owlog.cli import main"))

    def test_ci_workflow_pins_actions_and_enforces_least_privilege_matrix(self) -> None:
        ci_path = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml"
        self.assertTrue(ci_path.is_file())
        text = ci_path.read_text(encoding="utf-8")
        self.assertIn("contents: read", text)
        self.assertIn("cancel-in-progress: true", text)
        self.assertIn("timeout-minutes:", text)
        self.assertIn("persist-credentials: false", text)
        self.assertIn("macos-latest", text)
        self.assertIn("windows-latest", text)
        for ver in ('"3.12"', '"3.13"', '"3.14"'):
            self.assertIn(ver, text)
        self.assertNotIn("secrets.", text)
        # Every third-party action must be pinned to a full 40-hex commit SHA.
        import re

        uses_lines = [line.strip() for line in text.splitlines() if line.strip().startswith("uses:")]
        self.assertGreaterEqual(len(uses_lines), 2)
        for line in uses_lines:
            self.assertRegex(line, r"^uses:\s+[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}(\s+#.*)?$", line)


class PosixAncestorAndDescriptorOwnershipTests(unittest.TestCase):
    def test_posix_ancestor_trust_rejects_non_sticky_group_and_world_writable_and_foreign_owners(self) -> None:
        sample = Path("/private/tmp/work/owlog").resolve(strict=False)
        p_work, p_tmp, p_private, p_root = sample.parents[0], sample.parents[1], sample.parents[2], sample.parents[3]

        def make_stat(table: dict[Path, tuple[int, int]]):
            def _stat(p: Path):
                if p not in table:
                    raise FileNotFoundError(str(p))
                uid, mode = table[p]
                return SimpleNamespace(st_uid=uid, st_mode=stat.S_IFDIR | mode)
            return _stat

        # 1. Trusted macOS-style hierarchy under sticky /private/tmp: passes.
        trusted = {
            p_root: (0, 0o755),
            p_private: (0, 0o755),
            p_tmp: (0, 0o1777),
            p_work: (501, 0o700),
        }
        security.verify_posix_ancestors(sample, stat_fn=make_stat(trusted), geteuid_fn=lambda: 501)

        # 2. Sticky group-writable directory owned by current user: passes.
        sticky_group = {**trusted, p_work: (501, 0o1775)}
        security.verify_posix_ancestors(sample, stat_fn=make_stat(sticky_group), geteuid_fn=lambda: 501)

        # 3. Non-sticky group-writable owned by euid (NOT safe if group has other members): REFUSED.
        group_euid = {**trusted, p_work: (501, 0o775)}
        with self.assertRaisesRegex(OwlogError, "group- or world-writable non-sticky"):
            security.verify_posix_ancestors(sample, stat_fn=make_stat(group_euid), geteuid_fn=lambda: 501)

        # 4. Non-sticky group-writable owned by root: REFUSED.
        group_root = {**trusted, p_work: (0, 0o775)}
        with self.assertRaisesRegex(OwlogError, "group- or world-writable non-sticky"):
            security.verify_posix_ancestors(sample, stat_fn=make_stat(group_root), geteuid_fn=lambda: 501)

        # 5. Non-sticky world-writable: REFUSED.
        world_non_sticky = {**trusted, p_tmp: (0, 0o777)}
        with self.assertRaisesRegex(OwlogError, "group- or world-writable non-sticky"):
            security.verify_posix_ancestors(sample, stat_fn=make_stat(world_non_sticky), geteuid_fn=lambda: 501)

        # 6. Foreign UID owner (not euid and not root): REFUSED even with 0755.
        foreign_owner = {**trusted, p_work: (502, 0o755)}
        with self.assertRaisesRegex(OwlogError, "owned by another user"):
            security.verify_posix_ancestors(sample, stat_fn=make_stat(foreign_owner), geteuid_fn=lambda: 501)

        # 7. Root-owned symlink alias (like macOS /tmp -> private/tmp) passes; foreign-owned symlink ancestor is refused.
        with mock.patch.object(Path, "resolve", return_value=sample):
            # When unresolved p_tmp is a foreign-owned symlink, it must be rejected even if resolved path looks trusted.
            alias = Path("/tmp/work/owlog")
            alias_tmp = alias.parents[1]

            def alias_stat(p: Path):
                if p == alias_tmp:
                    return SimpleNamespace(st_uid=502, st_mode=stat.S_IFLNK | 0o777)
                if p in trusted:
                    uid, mode = trusted[p]
                    return SimpleNamespace(st_uid=uid, st_mode=stat.S_IFDIR | mode)
                raise FileNotFoundError(str(p))

            with self.assertRaisesRegex(OwlogError, "symlink ancestor owned by another user"):
                security.verify_posix_ancestors(alias, stat_fn=alias_stat, geteuid_fn=lambda: 501)

            def root_alias_stat(p: Path):
                if p == alias_tmp:
                    return SimpleNamespace(st_uid=0, st_mode=stat.S_IFLNK | 0o777)
                if p in trusted:
                    uid, mode = trusted[p]
                    return SimpleNamespace(st_uid=uid, st_mode=stat.S_IFDIR | mode)
                raise FileNotFoundError(str(p))

            security.verify_posix_ancestors(alias, stat_fn=root_alias_stat, geteuid_fn=lambda: 501)

        # 8. Unreadable ancestor stat fails closed.
        def failing_stat(_p: Path):
            raise PermissionError("denied")

        with self.assertRaisesRegex(OwlogError, "Cannot verify POSIX ancestor"):
            security.verify_posix_ancestors(sample, stat_fn=failing_stat, geteuid_fn=lambda: 501)

    def test_open_verified_read_closes_fd_once_on_verification_error(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            security.ensure_memory_home(home)
            note = home / "note.txt"
            note.write_bytes(b"hello")
            with security.open_verified_read(home, note) as stream:
                self.assertEqual(stream.read(), b"hello")

            closed: list[int] = []
            real_close = os.close

            def track_close(fd: int) -> None:
                closed.append(fd)
                real_close(fd)

            with (
                mock.patch("owlog.security.verify_open_file_fd", side_effect=OwlogError(Exit.PATH, "reject")),
                mock.patch("owlog.security.os.close", side_effect=track_close),
            ):
                with self.assertRaisesRegex(OwlogError, "reject"):
                    with security.open_verified_read(home, note):
                        self.fail("Must not yield unverified stream.")
            self.assertEqual(len(closed), 1)


class DnsDeadlineHardeningTests(unittest.TestCase):
    def test_successful_subprocess_dns_resolution_and_pinning(self) -> None:
        helper = 'import json, sys; assert sys.argv[1] == "api.github.com"; print(json.dumps(["93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"]))'
        with mock.patch("owlog.discover._DNS_HELPER_CODE", helper):
            ip = discover._first_public_ip("api.github.com", None, timeout=2.0)
            self.assertEqual(str(ip), "93.184.216.34")
            discover.assert_public("api.github.com", None, timeout=2.0)

        # Verify _pinned_get pins TCP connection to the exact validated IP and uses remaining timeout.
        connect_calls: list[tuple[tuple[str, int], float]] = []

        class _FakeConn:
            def __init__(self, host, port, timeout=None, context=None):
                self.host = host
                self.timeout = timeout
                self.sock = None

            def request(self, method, path, headers=None):
                self.connect()

            def getresponse(self):
                resp = mock.Mock()
                resp.status = 200
                resp.getheaders.return_value = []
                resp.read.return_value = b"ok"
                return resp

            def close(self):
                pass

        def fake_create_conn(addr, timeout):
            connect_calls.append((addr, timeout))
            return mock.Mock()

        with (
            mock.patch("owlog.discover._DNS_HELPER_CODE", helper),
            mock.patch("owlog.discover.http.client.HTTPSConnection", _FakeConn),
            mock.patch("owlog.discover.socket.create_connection", side_effect=fake_create_conn),
            mock.patch("owlog.discover.ssl.create_default_context") as ssl_ctx,
        ):
            ssl_ctx.return_value.wrap_socket.return_value = mock.Mock()
            status, _headers, body = discover.urllib_transport("https://api.github.com/ping", timeout=3.0)
        self.assertEqual((status, body), (200, b"ok"))
        self.assertEqual(len(connect_calls), 1)
        self.assertEqual(connect_calls[0][0], ("93.184.216.34", 443))
        self.assertGreater(connect_calls[0][1], 0.0)
        self.assertLessEqual(connect_calls[0][1], 3.0)

    def test_dns_resolver_timeout_kills_hung_subprocess_without_orphan(self) -> None:
        # Real sleeping subprocess simulates a blocked C getaddrinfo() call that ignores socket timeouts.
        with tempfile.TemporaryDirectory() as raw:
            pid_file = Path(raw) / "dns.pid"
            hung_helper = (
                "import pathlib, sys, time\n"
                f"pathlib.Path({str(pid_file)!r}).write_text(str(__import__('os').getpid()), encoding='utf-8')\n"
                "time.sleep(30)\n"
            )
            started = time.monotonic()
            with mock.patch("owlog.discover._DNS_HELPER_CODE", hung_helper):
                with self.assertRaisesRegex(OwlogError, "timed out"):
                    discover.urllib_transport("https://api.github.com/hung-dns", timeout=0.35)
            elapsed = time.monotonic() - started
            self.assertLess(elapsed, 4.0)
            if pid_file.exists():
                pid = int(pid_file.read_text(encoding="utf-8").strip())
                # Verify the hung resolver subprocess is no longer alive (no orphan process).
                if IS_WINDOWS:
                    probe = subprocess.run(
                        ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertNotIn(str(pid), probe.stdout)
                else:
                    with self.assertRaises(ProcessLookupError):
                        os.kill(pid, 0)

    def test_private_prohibited_and_mixed_ip_responses_rejected(self) -> None:
        prohibited = (
            "127.0.0.1",
            "::1",
            "10.0.0.1",
            "172.16.0.5",
            "192.168.1.1",
            "100.64.0.1",
            "169.254.169.254",
            "fe80::1",
            "fe80::1%eth0",
            "0.0.0.0",
            "::",
            "224.0.0.1",
            "::ffff:127.0.0.1",
            "::ffff:169.254.169.254",
            "::ffff:8.8.8.8",
        )
        for bad_ip in prohibited:
            with self.subTest(ip=bad_ip):
                resolver = lambda h, p, type=0, addr=bad_ip: [(None, None, None, None, (addr, p))]
                with self.assertRaises(OwlogError):
                    discover._first_public_ip("api.github.com", resolver)
                with self.assertRaises(OwlogError):
                    discover.assert_public("api.github.com", resolver)

        # Dual-record response mixing a public IP and a private IP must be rejected fail-closed.
        mixed = lambda h, p, type=0: [
            (None, None, None, None, ("93.184.216.34", p)),
            (None, None, None, None, ("127.0.0.1", p)),
        ]
        with self.assertRaisesRegex(OwlogError, "private address"):
            discover._first_public_ip("api.github.com", mixed)

    def test_dns_failures_and_malformed_responses_fail_closed(self) -> None:
        # 1. Subprocess exits with gaierror code 2.
        with mock.patch("owlog.discover._DNS_HELPER_CODE", "raise SystemExit(2)"):
            with self.assertRaisesRegex(OwlogError, "did not resolve"):
                discover._first_public_ip("api.github.com", None, timeout=2.0)

        # 2. Malformed subprocess payloads.
        malformed_payloads = (
            b"not-json",
            b"{}",
            b"[]",
            b"[123]",
            b'["not-an-ip"]',
            json.dumps(["93.184.216.34"] * 33).encode("utf-8"),
        )
        for payload in malformed_payloads:
            with self.subTest(payload=payload[:32]):
                with mock.patch("owlog.discover.bounded_command", return_value=payload):
                    with self.assertRaisesRegex(OwlogError, "malformed"):
                        discover._first_public_ip("api.github.com", None, timeout=2.0)

        # 3. Malformed custom resolver return shapes and gaierror.
        import socket as _socket

        def raise_gai(_h, _p, type=0):
            raise _socket.gaierror("NXDOMAIN")

        with self.assertRaisesRegex(OwlogError, "did not resolve"):
            discover._first_public_ip("api.github.com", raise_gai)

        with self.assertRaisesRegex(OwlogError, "malformed"):
            discover._first_public_ip("api.github.com", lambda _h, _p, type=0: [("bad-tuple",)])

        # 4. Expired budget rejected immediately without spawning subprocess.
        with mock.patch("owlog.discover.bounded_command") as bc:
            with self.assertRaisesRegex(OwlogError, "timed out"):
                discover.urllib_transport("https://api.github.com/test", timeout=0.0)
            bc.assert_not_called()

    def test_shared_deadline_and_windows_dns_env_isolation(self) -> None:
        # 1. ResearchBudget marks 'time limit' and raises TimeoutError when DNS exhausts shared deadline without SIGALRM.
        hung_helper = "import time; time.sleep(10)"
        profile = unified.Profile(3, 1024, 0.3, 1750)
        budget = unified.ResearchBudget(profile, started=time.monotonic())
        started = time.monotonic()
        with (
            mock.patch("owlog.platform_compat.supports_sigalrm_deadline", return_value=False),
            mock.patch("owlog.discover._DNS_HELPER_CODE", hung_helper),
        ):
            with self.assertRaises(TimeoutError):
                budget.get("https://api.github.com/search/repositories")
        self.assertLess(time.monotonic() - started, 4.0)
        self.assertEqual(budget.stopped, "time limit")
        self.assertEqual(budget.requests, 1)

        # 2. _safe_dns_env strips secrets on both Windows and POSIX while preserving Winsock essentials on Windows.
        with mock.patch.dict(
            os.environ,
            {
                "OPENAI_API_KEY": "sk-secret-dns-test-1234567890",
                "GITHUB_TOKEN": "ghp_secret012345678901234567890123456789",
                "SYSTEMROOT": r"C:\Windows",
                "WINDIR": r"C:\Windows",
                "COMSPEC": r"C:\Windows\System32\cmd.exe",
                "SYSTEMDRIVE": "C:",
            },
            clear=False,
        ):
            win_env = discover._safe_dns_env(is_windows=True)
            self.assertNotIn("OPENAI_API_KEY", win_env)
            self.assertNotIn("GITHUB_TOKEN", win_env)
            self.assertEqual(win_env["SYSTEMROOT"], r"C:\Windows")
            self.assertEqual(win_env["WINDIR"], r"C:\Windows")
            posix_env = discover._safe_dns_env(is_windows=False)
            self.assertEqual(posix_env, {})

        # 3. Offline-by-default discover.suggest never invokes DNS subprocess.
        with tempfile.TemporaryDirectory() as raw:
            proj = Path(raw) / "proj"
            proj.mkdir()
            (proj / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
            with mock.patch("owlog.discover.bounded_command") as bc:
                report = discover.suggest(proj, task="testing", online=False)
            self.assertEqual(report["mode"], "offline")
            bc.assert_not_called()

    def test_slow_streaming_response_and_redirect_hops_cannot_extend_deadline(self) -> None:
        # 1. Trickling HTTPResponse chunks cannot reset the total wall-clock deadline in _read_bounded.
        now = [100.0]
        timeouts_set: list[float] = []

        class _FakeSock:
            def settimeout(self, value: float) -> None:
                timeouts_set.append(value)

        class _SlowHTTPResponse(discover.http.client.HTTPResponse):
            def __init__(self) -> None:
                pass

            def read1(self, n: int = -1) -> bytes:
                now[0] += 0.4
                return b"a"

        with mock.patch("owlog.discover.time.monotonic", side_effect=lambda: now[0]):
            with self.assertRaisesRegex(TimeoutError, "timed out"):
                discover._read_bounded(_SlowHTTPResponse(), deadline=101.0, limit=1024, sock=_FakeSock())
        self.assertGreaterEqual(len(timeouts_set), 2)
        self.assertLess(timeouts_set[-1], timeouts_set[0])  # Remaining timeout strictly shrinks per chunk.

        # 2. Redirect hop inherits the original monotonic deadline (never resets timeout).
        now2 = [200.0]
        observed_timeouts: list[float] = []

        def fake_first_ip(host, resolver, allowed=None, *, timeout=2.0, deadline=None):
            observed_timeouts.append(deadline - now2[0])
            now2[0] += 0.6
            return discover.ipaddress.ip_address("93.184.216.34")

        class _RedirectConn:
            def __init__(self, host, port, timeout=None, context=None):
                self.sock = None

            def request(self, method, path, headers=None):
                pass

            def getresponse(self):
                resp = mock.Mock()
                resp.status = 302
                resp.getheaders.return_value = [("Location", "https://raw.githubusercontent.com/org/repo/main/SKILL.md")]
                resp.read.return_value = b""
                return resp

            def close(self):
                pass

        with (
            mock.patch("owlog.discover.time.monotonic", side_effect=lambda: now2[0]),
            mock.patch("owlog.discover._first_public_ip", side_effect=fake_first_ip),
            mock.patch("owlog.discover.http.client.HTTPSConnection", _RedirectConn),
        ):
            with self.assertRaisesRegex(OwlogError, "timed out"):
                discover.urllib_transport("https://api.github.com/hop1", timeout=1.0)
        # First hop had 1.0s left, consumed 0.6s; second hop got 0.4s left and expired before connect.
        self.assertEqual(len(observed_timeouts), 2)
        self.assertAlmostEqual(observed_timeouts[0], 1.0, places=3)
        self.assertAlmostEqual(observed_timeouts[1], 0.4, places=3)


if __name__ == "__main__":
    unittest.main()
