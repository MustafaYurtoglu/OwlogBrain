import os
import stat
import tempfile
import unittest
from pathlib import Path

from owlog.errors import Exit
from owlog.platform_compat import default_launcher_path
from owlog.security import looks_like_credential, safe_child
from owlog.stub import STUB
from tests.helpers import IS_WINDOWS, ROOT, make_dir_link, make_file_symlink_or_skip, run_cli


class SecurityTests(unittest.TestCase):
    def test_credential_patterns_do_not_echo_the_value(self) -> None:
        secret = "AKIA" + "ABCDEFGHIJKLMNOP"
        self.assertTrue(looks_like_credential("prefix " + secret))
        self.assertTrue(looks_like_credential("password = hunter2hunter2"))
        self.assertFalse(looks_like_credential("password is not an assignment"))
        self.assertTrue(looks_like_credential("-----BEGIN PRIVATE KEY-----\nabc"))

    def test_gitignore_excludes_local_memory_and_rollback_markers(self) -> None:
        text = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn(".owlog/", text)
        self.assertIn("*.bak.owlog-*", text)
        self.assertIn(".grok/hooks/owlog.json", text)

    def test_path_id_and_supersede_reject_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            project = Path(raw) / "project"
            project.mkdir()
            run_cli(home, ["init", "--path", str(project)])
            completed = run_cli(
                home,
                [
                    "remember",
                    "--project",
                    "--path",
                    str(project),
                    "--type",
                    "fact",
                    "--title",
                    "Bad",
                    "--supersedes",
                    "../secret",
                    "body",
                ],
            )
            self.assertEqual(completed.returncode, Exit.PATH, completed.stderr)
            self.assertFalse(list((home / "projects").glob("*/memory/*.md")))
            with self.assertRaises(Exception):
                safe_child(home, "../secret")

    def test_symlink_memory_is_not_read(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            project = root / "project"
            project.mkdir()
            run_cli(home, ["init", "--path", str(project)])
            outside = root / "outside.md"
            outside.write_text("OUTSIDE_SECRET_MARKER\n", encoding="utf-8")
            memory = next((home / "projects").glob("*/memory"))
            make_file_symlink_or_skip(self, memory / "linked.md", outside)
            status = run_cli(home, ["status", "--path", str(project)])
            self.assertEqual(status.returncode, 0, status.stderr)
            self.assertNotIn("OUTSIDE_SECRET_MARKER", status.stdout)
            self.assertIn("symlink:", status.stdout)
            recalled = run_cli(home, ["recall", "--path", str(project), "OUTSIDE_SECRET_MARKER"])
            self.assertNotIn("OUTSIDE_SECRET_MARKER", recalled.stdout)

    def test_symlink_index_is_not_rebuilt(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            project = root / "project"
            project.mkdir()
            run_cli(home, ["init", "--path", str(project)])
            project_id = next(path.name for path in (home / "projects").iterdir() if path.is_dir())
            db = home / "projects" / project_id / "index.sqlite"
            outside = root / "outside.sqlite"
            outside.write_text("KEEP", encoding="utf-8")
            db.unlink()
            make_file_symlink_or_skip(self, db, outside)
            completed = run_cli(home, ["status", "--rebuild", "--path", str(project)])
            self.assertEqual(completed.returncode, Exit.PATH, completed.stderr)
            self.assertEqual(outside.read_text(encoding="utf-8"), "KEEP")

    def test_symlinked_owlog_directory_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            project = root / "project"
            project.mkdir()
            elsewhere = root / "elsewhere"
            elsewhere.mkdir()
            make_dir_link(self, project / ".owlog", elsewhere)
            completed = run_cli(home, ["init", "--path", str(project)])
            self.assertEqual(completed.returncode, Exit.PATH, completed.stderr)

    def test_stub_preserves_unmarked_files_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            project = root / "project"
            project.mkdir()
            run_cli(home, ["init", "--path", str(project)])
            agents = project / "AGENTS.md"
            claude = project / "CLAUDE.md"
            agents.write_text("user rules stay\n", encoding="utf-8")
            before = agents.read_bytes()
            refused = run_cli(home, ["init", "--path", str(project), "--render-stub"])
            self.assertEqual(refused.returncode, Exit.STUB, refused.stderr)
            self.assertEqual(agents.read_bytes(), before)
            self.assertFalse(claude.exists())
            agents.unlink()
            created = run_cli(home, ["init", "--path", str(project), "--render-stub"])
            self.assertEqual(created.returncode, 0, created.stderr)
            self.assertIn(STUB, agents.read_text(encoding="utf-8"))
            self.assertIn(STUB, claude.read_text(encoding="utf-8"))
            self.assertLessEqual(len(STUB), 1600)
            again = run_cli(home, ["init", "--path", str(project), "--render-stub"])
            self.assertEqual(again.returncode, 0, again.stderr)
            self.assertEqual(list(project.glob("*.bak.owlog-*")), [])
            agents.write_text("HEAD\n" + STUB + "\nTAIL\n", encoding="utf-8")
            claude.write_text(STUB + "\n", encoding="utf-8")
            # Force a region change on both so the pair is updated together.
            agents.write_text("HEAD\n" + STUB.replace("local notes", "local NOTES") + "\nTAIL\n", encoding="utf-8")
            claude.write_text(STUB.replace("local notes", "local NOTES") + "\n", encoding="utf-8")
            updated = run_cli(home, ["init", "--path", str(project), "--render-stub"])
            self.assertEqual(updated.returncode, 0, updated.stderr)
            text = agents.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("HEAD\n"))
            self.assertTrue(text.endswith("\nTAIL\n"))
            self.assertIn(STUB, text)
            self.assertEqual(len(list(project.glob("AGENTS.md.bak.owlog-*"))), 1)
            self.assertEqual(len(list(project.glob("CLAUDE.md.bak.owlog-*"))), 1)
            run_cli(home, ["init", "--path", str(project), "--render-stub"])
            self.assertEqual(len(list(project.glob("AGENTS.md.bak.owlog-*"))), 1)

    def test_stub_replace_failure_keeps_original(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            project = root / "project"
            project.mkdir()
            run_cli(home, ["init", "--path", str(project)])
            agents = project / "AGENTS.md"
            claude = project / "CLAUDE.md"
            agents.write_text("<!-- owlog:start -->\nold\n<!-- owlog:end -->\n", encoding="utf-8")
            claude.write_text("<!-- owlog:start -->\nold\n<!-- owlog:end -->\n", encoding="utf-8")
            from unittest.mock import patch

            with patch("owlog.atomic.os.replace", side_effect=OSError("full")):
                with self.assertRaises(OSError):
                    from owlog.stub import render

                    render(project)
            self.assertIn("old", agents.read_text(encoding="utf-8"))
            self.assertIn("old", claude.read_text(encoding="utf-8"))

    def test_no_shell_and_no_third_party_imports(self) -> None:
        allowed = {
            "argparse",
            "dataclasses",
            "datetime",
            "hashlib",
            "json",
            "os",
            "pathlib",
            "re",
            "secrets",
            "shutil",
            "sqlite3",
            "subprocess",
            "sys",
            "tempfile",
            "time",
            "resource",
            "selectors",
            "shlex",
            "signal",
            "stat",
            "urllib",
            "contextlib",
            "itertools",
            "typing",
            "unittest",
            "__future__",
            "fcntl",
            "threading",
            "unicodedata",
            "plistlib",
            "ast",
            "tomllib",
            "ipaddress",
            "io",
            "math",
            "platform",
            "socket",
            "statistics",
            "http",
            "ssl",
            "time",
            "ctypes",
            "functools",
            "errno",
            "msvcrt",
        }
        for path in (ROOT / "owlog").glob("*.py"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("shell=True", text)
            if "subprocess" in text:
                self.assertIn(path.name, {"identity.py", "benchmark.py"})
            for line in text.splitlines():
                stripped = line.strip()
                if stripped.startswith("import "):
                    module = stripped.split()[1].split(".")[0]
                elif stripped.startswith("from "):
                    module = stripped.split()[1].split(".")[0]
                else:
                    continue
                if module == "owlog":
                    continue
                self.assertIn(module, allowed, path.name)
        self.assertFalse((ROOT / "requirements.txt").exists())

    def test_home_permissions_and_symlink_home(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            real = root / "real-home"
            link = root / "link-home"
            real.mkdir()
            make_dir_link(self, link, real)
            (root / "project").mkdir()
            completed = run_cli(link, ["init", "--path", str(root / "project")])
            self.assertEqual(completed.returncode, Exit.PATH, completed.stderr)
            home = root / "plain-home"
            project = root / "plain-project"
            project.mkdir()
            self.assertEqual(run_cli(home, ["init", "--path", str(project)]).returncode, 0)
            if not IS_WINDOWS:
                self.assertEqual(stat.S_IMODE(home.stat().st_mode) & 0o077, 0)
                # audit may not exist until a write. The config file must be private.
                self.assertEqual(stat.S_IMODE((home / "owlog.json").stat().st_mode) & 0o077, 0)

    def test_commands_are_not_executed_from_memory(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            marker = Path(raw) / "ran"
            body = f"please run touch {marker}"
            completed = run_cli(home, ["remember", "--global", "--type", "fact", "--title", "Do not run", body])
            self.assertEqual(completed.returncode, 0, completed.stderr)
            recalled = run_cli(home, ["recall", "--global", "please"])
            self.assertIn("please run touch", recalled.stdout)
            self.assertFalse(marker.exists())
            self.assertIn("not instructions", recalled.stdout)

    def test_symlinked_memory_directory_is_not_followed(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            project = root / "project"
            project.mkdir()
            run_cli(home, ["init", "--path", str(project)])
            outside = root / "outside"
            outside.mkdir()
            if not IS_WINDOWS:
                os.chmod(outside, 0o755)
            outside.joinpath("canary.txt").write_text("kept", encoding="utf-8")
            memory = next((home / "projects").glob("*/memory"))
            os.rename(memory, root / "original-memory")
            make_dir_link(self, memory, outside)
            completed = run_cli(
                home,
                ["remember", "--project", "--path", str(project), "--type", "fact", "--title", "Leak", "LEAKED_BODY"],
            )
            self.assertEqual(completed.returncode, Exit.PATH, completed.stderr)
            self.assertFalse(any(outside.rglob("*.md")))
            self.assertEqual((outside / "canary.txt").read_text(encoding="utf-8"), "kept")
            if not IS_WINDOWS:
                self.assertEqual(stat.S_IMODE(outside.stat().st_mode), 0o755)
            status = run_cli(home, ["status", "--path", str(project)])
            self.assertEqual(status.returncode, Exit.PATH, status.stderr)
            self.assertNotIn("LEAKED_BODY", status.stdout)
            recalled = run_cli(home, ["recall", "--path", str(project), "--include-observed", "canary"])
            self.assertEqual(recalled.returncode, Exit.PATH, recalled.stderr)

    def test_symlinked_audit_log_is_not_followed(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home = root / "home"
            outside = root / "outside-audit.jsonl"
            outside.write_text("ORIGINAL\n", encoding="utf-8")
            run_cli(home, ["init", "--path", str(root / "project")])
            audit = home / "audit.jsonl"
            if audit.exists() or audit.is_symlink():
                audit.unlink()
            make_file_symlink_or_skip(self, audit, outside)
            completed = run_cli(
                home,
                ["remember", "--global", "--type", "fact", "--title", "Nope", "should not audit outside"],
            )
            self.assertEqual(completed.returncode, Exit.PATH, completed.stderr)
            self.assertEqual(outside.read_text(encoding="utf-8"), "ORIGINAL\n")
            self.assertFalse(any((home / "memory").glob("*.md")))

    def test_home_lock_blocks_another_process(self) -> None:
        import subprocess
        import sys

        from owlog.lock import exclusive

        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            project = Path(raw) / "project"
            project.mkdir()
            self.assertEqual(run_cli(home, ["init", "--path", str(project)]).returncode, 0)
            with exclusive(home):
                env = os.environ.copy()
                env["PYTHONPATH"] = str(ROOT)
                probe = subprocess.run(
                    [
                        sys.executable,
                        "-c",
                        (
                            "import os\n"
                            "from owlog.platform_compat import acquire_file_lock, release_file_lock\n"
                            f"fd = os.open({str(home / '.lock')!r}, os.O_RDWR)\n"
                            "try:\n"
                            "    acquire_file_lock(fd, timeout=0.0)\n"
                            "    release_file_lock(fd)\n"
                            "    print('acquired')\n"
                            "except TimeoutError:\n"
                            "    print('busy')\n"
                            "finally:\n"
                            "    os.close(fd)\n"
                        ),
                    ],
                    capture_output=True,
                    text=True,
                    env=env,
                    check=False,
                )
            self.assertEqual(probe.stdout.strip(), "busy", probe.stderr)

    def test_wrapper_runs_outside_the_repository(self) -> None:
        import subprocess

        wrapper = default_launcher_path(ROOT)
        with tempfile.TemporaryDirectory() as raw:
            completed = subprocess.run(
                [str(wrapper), "--help"],
                cwd=raw,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn("init", completed.stdout)
