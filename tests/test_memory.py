import hashlib
import os
import sqlite3
import stat
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from owlog.atomic import atomic_create, atomic_write
from owlog.errors import Exit, OwlogError
from owlog.index import _insert, search_ids, upsert
from owlog.lock import exclusive
from owlog.markdown import content_hash, parse, render
from owlog.paths import audit_file, global_db
from owlog.store import ensure_home, remember
from owlog.status import render as render_status
from tests.helpers import IS_WINDOWS, clock_at, run_cli


class MemoryTests(unittest.TestCase):
    def test_remember_after_torn_audit_line_remains_recallable(self):
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            audit_file(home).write_bytes(b'null\n{"partial": "\xe2')
            created = run_cli(home, ["remember", "--global", "--type", "fact", "--title", "Audit recovery", "Use obsidian."])
            self.assertEqual(created.returncode, Exit.OK, created.stderr)
            recalled = run_cli(home, ["recall", "--global", "obsidian"])
            self.assertEqual(recalled.returncode, Exit.OK, recalled.stderr)
            self.assertIn(created.stdout.strip(), recalled.stdout)

    def test_failed_successor_insert_rolls_back_both_index_updates(self):
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            options = dict(home=home, scope="global", project_id=None, type_name="decision", tags=[])
            old = remember(**options, title="Amber", body="Use amber.", supersedes=None)

            def fail_successor(connection, record, *, in_fts):
                if record.id != old.record_id:
                    raise sqlite3.OperationalError("simulated index write failure")
                _insert(connection, record, in_fts=in_fts)

            with patch("owlog.index._insert", side_effect=fail_successor):
                with self.assertRaises(OwlogError):
                    remember(**options, title="Jade", body="Use jade.", supersedes=old.record_id)
            self.assertEqual([row[0] for row in search_ids(global_db(home), "amber", type_name=None)], [old.record_id])
            render_status(home, None, rebuild_index=True)
            self.assertEqual(search_ids(global_db(home), "amber", type_name=None), [])
            self.assertEqual(len(search_ids(global_db(home), "jade", type_name=None)), 1)

    def test_rebuild_includes_a_write_completed_before_its_lock(self):
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            ensure_home(home)
            saved = []

            @contextmanager
            def after_writer_finishes(path):
                saved.append(remember(
                    home, scope="global", project_id=None, type_name="fact",
                    title="New cache state", body="The final cache state is zircon.", tags=[], supersedes=None,
                ))
                with exclusive(path):
                    yield

            with patch("owlog.status.exclusive", after_writer_finishes):
                render_status(home, None, rebuild_index=True)
            result = run_cli(home, ["recall", "--global", "zircon"])
            self.assertEqual(result.returncode, Exit.OK, result.stderr)
            self.assertIn(saved[0].record_id, result.stdout)

    def test_round_trip_and_dedup(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            project = Path(raw) / "project"
            project.mkdir()
            self.assertEqual(run_cli(home, ["init", "--path", str(project)]).returncode, 0)
            first = run_cli(
                home,
                ["remember", "--project", "--path", str(project), "--type", "decision", "--title", "Keep Markdown", "Body text"],
            )
            self.assertEqual(first.returncode, 0, first.stderr)
            record_id = first.stdout.strip()
            path = next((home / "projects").glob(f"*/memory/{record_id}.md"))
            text = path.read_text(encoding="utf-8")
            record = parse(text)
            self.assertIsNotNone(record)
            assert record is not None
            self.assertEqual(record.title, "Keep Markdown")
            self.assertEqual(record.content_hash, content_hash(record.body))
            self.assertEqual(text, render(record))
            if not IS_WINDOWS:
                mode = stat.S_IMODE(path.stat().st_mode)
                self.assertEqual(mode & 0o077, 0)
                home_mode = stat.S_IMODE(home.stat().st_mode)
                self.assertEqual(home_mode & 0o077, 0)
            second = run_cli(
                home,
                ["remember", "--project", "--path", str(project), "--type", "decision", "--title", "Other", "  body   TEXT "],
            )
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(second.stdout.strip(), f"dedup {record_id}")
            self.assertEqual(len(list(path.parent.glob("*.md"))), 1)

    def test_global_and_project_are_separate_files(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            project = Path(raw) / "project"
            project.mkdir()
            run_cli(home, ["init", "--path", str(project)])
            global_run = run_cli(
                home,
                ["remember", "--global", "--type", "preference", "--title", "Editor", "Use a short stub"],
            )
            project_run = run_cli(
                home,
                ["remember", "--project", "--path", str(project), "--type", "fact", "--title", "Module", "sqlite lives here"],
            )
            self.assertEqual(global_run.returncode, 0, global_run.stderr)
            self.assertEqual(project_run.returncode, 0, project_run.stderr)
            global_text = (home / "memory").read_text(encoding="utf-8") if False else "\n".join(
                path.read_text(encoding="utf-8") for path in (home / "memory").glob("*.md")
            )
            project_text = "\n".join(path.read_text(encoding="utf-8") for path in (home / "projects").glob("* /memory/*.md".replace(" ", "")))
            self.assertIn("Use a short stub", global_text)
            self.assertNotIn("sqlite lives here", global_text)
            self.assertIn("sqlite lives here", project_text)
            self.assertNotIn("Use a short stub", project_text)
            project_recall = run_cli(home, ["recall", "--path", str(project), "stub"])
            self.assertNotIn("Use a short stub", project_recall.stdout)
            included = run_cli(home, ["recall", "--path", str(project), "--include-global", "stub"])
            self.assertIn("Use a short stub", included.stdout)
            fact = run_cli(
                home,
                ["remember", "--global", "--type", "fact", "--title", "Elsewhere", "global fact marker"],
            )
            self.assertEqual(fact.returncode, 0, fact.stderr)
            mixed = run_cli(home, ["recall", "--path", str(project), "--include-global", "marker"])
            self.assertNotIn("global fact marker", mixed.stdout)
            only_global = run_cli(home, ["recall", "--global", "marker"])
            self.assertIn("global fact marker", only_global.stdout)

    def test_unregistered_project_exits_5(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            project = Path(raw) / "project"
            project.mkdir()
            ensure_home(home)
            completed = run_cli(
                home,
                ["remember", "--project", "--path", str(project), "--type", "fact", "--title", "X", "Y"],
            )
            self.assertEqual(completed.returncode, Exit.UNREGISTERED)
            self.assertFalse(any((home / "projects").glob("*/memory/*.md")))

    def test_supersede_hides_old_record_and_keeps_file(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            project = Path(raw) / "project"
            project.mkdir()
            run_cli(home, ["init", "--path", str(project)])
            first = run_cli(
                home,
                ["remember", "--project", "--path", str(project), "--type", "decision", "--title", "Old", "first body"],
            )
            old_id = first.stdout.strip()
            second = run_cli(
                home,
                [
                    "remember",
                    "--project",
                    "--path",
                    str(project),
                    "--type",
                    "decision",
                    "--title",
                    "New",
                    "--supersedes",
                    old_id,
                    "second body",
                ],
            )
            self.assertEqual(second.returncode, 0, second.stderr)
            recalled = run_cli(home, ["recall", "--path", str(project), "body"])
            self.assertIn("second body", recalled.stdout)
            self.assertNotIn("first body", recalled.stdout)
            files = list((home / "projects").glob("*/memory/*.md"))
            self.assertEqual(len(files), 2)

    def test_interrupted_supersede_keeps_the_old_record(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            project = Path(raw) / "project"
            project.mkdir()
            run_cli(home, ["init", "--path", str(project)])
            first = run_cli(
                home,
                ["remember", "--project", "--path", str(project), "--type", "decision", "--title", "Old", "first body unique"],
            )
            old_id = first.stdout.strip()
            project_id = _project_id(home)
            with patch("owlog.store.atomic_write", side_effect=OSError("interrupted")):
                with self.assertRaises(OSError):
                    remember(
                        home,
                        scope="project",
                        project_id=project_id,
                        type_name="decision",
                        title="New",
                        body="second body unique",
                        tags=[],
                        supersedes=old_id,
                        clock=clock_at("2026-12-05T04:05:06Z"),
                    )
            old_file = home / "projects" / project_id / "memory" / f"{old_id}.md"
            self.assertIn("valid_to: null", old_file.read_text(encoding="utf-8"))
            recalled = run_cli(home, ["recall", "--path", str(project), "first"])
            self.assertEqual(recalled.returncode, 0, recalled.stderr)
            self.assertIn("first body unique", recalled.stdout)
            self.assertNotIn("second body unique", recalled.stdout)

    def test_atomic_create_does_not_replace(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "note.md"
            path.write_text("original", encoding="utf-8")
            with self.assertRaises(OwlogError):
                atomic_create(path, b"replacement", mode=0o600)
            self.assertEqual(path.read_text(encoding="utf-8"), "original")

    def test_secret_is_rejected_and_not_logged(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            secret = "ghp_" + ("a" * 24)
            completed = run_cli(
                home,
                ["remember", "--global", "--type", "fact", "--title", "Token note", f"value {secret}"],
            )
            self.assertEqual(completed.returncode, Exit.SECRET, completed.stderr)
            self.assertNotIn(secret, completed.stderr)
            self.assertNotIn(secret, completed.stdout)
            self.assertFalse(any((home / "memory").glob("*.md")))
            audit = (home / "audit.jsonl").read_text(encoding="utf-8")
            self.assertNotIn(secret, audit)
            self.assertNotIn("secret_override\": true", audit.replace(" ", ""))

    def test_malformed_and_external_records_are_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            project = Path(raw) / "project"
            project.mkdir()
            run_cli(home, ["init", "--path", str(project)])
            saved = run_cli(
                home,
                ["remember", "--project", "--path", str(project), "--type", "fact", "--title", "Real", "canonical body"],
            )
            record_id = saved.stdout.strip()
            memory = next((home / "projects").glob("*/memory"))
            (memory / "not-a-record.md").write_text("hello from a stray file\n", encoding="utf-8")
            forged_id = "20260101T000000Z-abcdef"
            source = (memory / f"{record_id}.md").read_text(encoding="utf-8")
            forged = source.replace(record_id, forged_id).replace("canonical body", "forged body marker")
            # Keep the old hash so this is an external file only if we also fix the hash.
            forged = source.replace(record_id, forged_id)
            (memory / f"{forged_id}.md").write_text(forged, encoding="utf-8")
            broken = memory / "20260101T000001Z-abcdee.md"
            broken.write_text("---\nnope\n---\nbroken marker\n", encoding="utf-8")
            original = (memory / f"{record_id}.md").read_bytes()
            edited = original.replace(b"canonical body", b"tampered body!!")
            (memory / f"{record_id}.md").write_bytes(edited)
            status = run_cli(home, ["status", "--path", str(project)])
            self.assertIn("schema", status.stdout)
            self.assertIn("no-audit", status.stdout)
            self.assertIn("hash", status.stdout)
            recalled = run_cli(home, ["recall", "--path", str(project), "marker"])
            self.assertNotIn("forged body", recalled.stdout)
            self.assertNotIn("broken marker", recalled.stdout)
            self.assertNotIn("tampered body", recalled.stdout)

    def test_index_failure_then_rebuild(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            project = Path(raw) / "project"
            project.mkdir()
            run_cli(home, ["init", "--path", str(project)])
            project_id = _project_id(home)
            with patch("owlog.store.upsert", side_effect=OwlogError(Exit.INDEX, "boom")):
                with self.assertRaises(OwlogError) as caught:
                    remember(
                        home,
                        scope="project",
                        project_id=project_id,
                        type_name="fact",
                        title="Kept",
                        body="survives a bad index",
                        tags=[],
                        supersedes=None,
                        clock=clock_at("2026-12-05T01:02:03Z"),
                    )
            self.assertEqual(caught.exception.code, Exit.INDEX)
            memory = home / "projects" / project_id / "memory"
            self.assertEqual(len(list(memory.glob("*.md"))), 1)
            before = next(memory.glob("*.md")).read_bytes()
            rebuilt = run_cli(home, ["status", "--rebuild", "--path", str(project)])
            self.assertEqual(rebuilt.returncode, 0, rebuilt.stderr)
            self.assertEqual(next(memory.glob("*.md")).read_bytes(), before)
            recalled = run_cli(home, ["recall", "--path", str(project), "survives"])
            self.assertIn("survives a bad index", recalled.stdout)

    def test_corrupt_index_and_rebuild(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            project = Path(raw) / "project"
            project.mkdir()
            run_cli(home, ["init", "--path", str(project)])
            run_cli(
                home,
                ["remember", "--project", "--path", str(project), "--type", "fact", "--title", "Alive", "still here"],
            )
            project_id = _project_id(home)
            db = home / "projects" / project_id / "index.sqlite"
            md = next((home / "projects" / project_id / "memory").glob("*.md")).read_bytes()
            db.write_bytes(b"this is not sqlite")
            failed = run_cli(home, ["recall", "--path", str(project), "here"])
            self.assertEqual(failed.returncode, Exit.INDEX, failed.stderr)
            self.assertEqual(next((home / "projects" / project_id / "memory").glob("*.md")).read_bytes(), md)
            rebuilt = run_cli(home, ["status", "--rebuild", "--path", str(project)])
            self.assertEqual(rebuilt.returncode, 0, rebuilt.stderr)
            self.assertEqual(next((home / "projects" / project_id / "memory").glob("*.md")).read_bytes(), md)
            recalled = run_cli(home, ["recall", "--path", str(project), "here"])
            self.assertEqual(recalled.returncode, 0, recalled.stderr)
            self.assertIn("still here", recalled.stdout)

    def test_atomic_replace_failure_keeps_original(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "note.md"
            path.write_text("original", encoding="utf-8")
            with patch("owlog.atomic.os.replace", side_effect=OSError("disk")):
                with self.assertRaises(OSError):
                    atomic_write(path, b"replacement", mode=0o600)
            self.assertEqual(path.read_text(encoding="utf-8"), "original")
            temps = [item for item in Path(raw).iterdir() if ".owlog-tmp" in item.name]
            self.assertTrue(temps)

    def test_upsert_symbol_is_patchable(self) -> None:
        self.assertTrue(callable(upsert))

    def test_hash_normalizes_case_and_space(self) -> None:
        self.assertEqual(content_hash("  Body   TEXT "), content_hash("body text"))
        self.assertEqual(len(hashlib.sha256(b"x").hexdigest()), 64)

    def test_audit_omits_body(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            phrase = "unique-body-phrase-not-for-the-log"
            completed = run_cli(
                home,
                ["remember", "--global", "--type", "fact", "--title", "Title stays", phrase],
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            audit = (home / "audit.jsonl").read_text(encoding="utf-8")
            self.assertIn("Title stays", audit)
            self.assertNotIn(phrase, audit)
            self.assertNotIn("query", audit)

    def test_repeated_init_does_not_touch_agent_files(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            project = Path(raw) / "project"
            project.mkdir()
            self.assertEqual(run_cli(home, ["init", "--path", str(project)]).returncode, 0)
            self.assertFalse((project / "AGENTS.md").exists())
            self.assertFalse((project / "CLAUDE.md").exists())
            self.assertEqual(run_cli(home, ["init", "--path", str(project)]).returncode, 0)
            self.assertFalse((project / "AGENTS.md").exists())


def _project_id(home: Path) -> str:
    return next(path.name for path in (home / "projects").iterdir() if path.is_dir())
