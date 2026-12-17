"""Native Windows checks for the private memory boundary."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from owlog.atomic import atomic_create, atomic_write
from owlog.checkpoint import history, save
from owlog.errors import Exit, OwlogError
from owlog.index import _require_sqlite_memory_temp_store, connect_rw
from owlog.install import _read_inventory
from owlog.lock import exclusive
from owlog.session import load_ids
from owlog.store import ensure_home, load_record, read_memory
from tests.helpers import make_file_symlink_or_skip, make_windows_junction, run_cli

if sys.platform == "win32":
    from owlog.windows_acl import _make_directory, current_user_sid, ensure_private_home, verify_object, verify_tree


@unittest.skipUnless(sys.platform == "win32", "Requires native Windows NTFS.")
class WindowsMemoryAclTests(unittest.TestCase):
    def test_fresh_home_and_artifacts_under_parent_with_inheritable_read_access(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            parent = Path(raw) / "permissive parent"
            user = current_user_sid()
            _make_directory(parent, f"O:{user}D:P(A;OICI;FA;;;{user})(A;OICI;FA;;;SY)(A;OICI;FR;;;BU)")
            home = parent / "memory \u0130 space"
            project = Path(raw) / "project"
            project.mkdir()
            with self.assertRaisesRegex(OwlogError, "another principal"):
                verify_object(parent, home=True)
            for args in (
                ["init", "--path", str(project)],
                ["remember", "--project", "--path", str(project), "--type", "fact", "--title", "ACL test",
                 "This isolated note should remain readable."],
                ["checkpoint", "save", "--path", str(project), "--task", "Verify private Windows memory"],
            ):
                result = run_cli(home, args)
                self.assertEqual(result.returncode, Exit.OK, result.stderr)

            self.assertTrue(verify_object(home, home=True, protected=True))
            verify_tree(home)
            self.assertTrue(any(home.rglob("*.md")))
            self.assertTrue(any(home.rglob("index.sqlite")))
            self.assertTrue(any(home.rglob("*/items/*.json")))
            for name in (".lock", "audit.jsonl", "global.sqlite"):
                self.assertTrue((home / name).is_file())
            with self.assertRaisesRegex(OwlogError, "another principal"):
                verify_object(parent, home=True)  # The parent ACL was not changed.
            nested = parent / "new parent" / "nested" / "memory"
            ensure_private_home(nested)
            self.assertTrue(verify_object(nested, home=True, protected=True))

    def test_existing_secure_home_and_insecure_child(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            parent = Path(raw) / "private parent"
            ensure_private_home(parent)
            home = parent / "legacy"
            home.mkdir()  # Compatible with a legacy owner-owned home inheriting a secure ACL.
            note = home / "existing.txt"
            note.write_bytes(b"existing data")
            ensure_home(home)
            self.assertEqual(note.read_bytes(), b"existing data")
            verify_tree(home)

            user = current_user_sid()
            insecure = home / "customized"
            _make_directory(insecure, f"O:{user}D:P(A;OICI;FA;;;{user})(A;OICI;FA;;;SY)(A;OICI;FR;;;BU)")
            data = insecure / "private.txt"
            data.write_bytes(b"original bytes")
            with self.assertRaisesRegex(OwlogError, "another principal"):
                ensure_home(home)
            _make_directory(home, f"O:{user}D:P(A;OICI;FA;;;{user})(A;OICI;FA;;;SY)")
            with self.assertRaisesRegex(OwlogError, "another principal"):
                verify_object(insecure)
            self.assertEqual(data.read_bytes(), b"original bytes")

    def test_existing_insecure_home_is_refused_before_lock_or_index_creation(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "legacy"
            user = current_user_sid()
            _make_directory(home, f"O:{user}D:P(A;OICI;FA;;;{user})(A;OICI;FA;;;SY)(A;OICI;FR;;;BU)")
            existing = home / "contents.md"
            existing.write_bytes(b"keep unchanged")
            with self.assertRaisesRegex(OwlogError, "another principal"):
                ensure_home(home)
            with self.assertRaisesRegex(OwlogError, "another principal"):
                verify_object(home, home=True)
            self.assertEqual(list(home.iterdir()), [existing])
            self.assertEqual(existing.read_bytes(), b"keep unchanged")

    def test_atomic_replacement_and_sqlite_auxiliary_files(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "private home"
            ensure_private_home(home)
            target = home / "note.md"
            atomic_create(target, b"original")
            with self.assertRaises(OwlogError):
                atomic_create(target, b"must not overwrite")
            self.assertEqual(target.read_bytes(), b"original")
            self.assertFalse(list(home.glob("*.owlog-tmp")))
            atomic_write(target, b"replacement")
            self.assertEqual(target.read_bytes(), b"replacement")
            verify_tree(home)

            database = home / "check.sqlite"
            connection = connect_rw(database)
            try:
                self.assertEqual(connection.execute("PRAGMA temp_store").fetchone()[0], 2)
                connection.execute("CREATE TABLE entries (body TEXT)")
                connection.execute("BEGIN IMMEDIATE")
                connection.execute("INSERT INTO entries VALUES ('rollback')")
                self.assertTrue(database.with_suffix(".sqlite-journal").is_file())
                verify_tree(home)
                connection.rollback()
                self.assertEqual(connection.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
                connection.execute("INSERT INTO entries VALUES ('wal')")
                connection.commit()
                for suffix in ("-wal", "-shm"):
                    self.assertTrue(database.with_name(database.name + suffix).is_file())
                verify_tree(home)
            finally:
                connection.close()

    def test_nested_lock_cannot_skip_acl_verification_for_another_home(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            private, other = base / "private", base / "other"
            ensure_private_home(private)
            user = current_user_sid()
            _make_directory(other, f"O:{user}D:P(A;OICI;FA;;;{user})(A;OICI;FA;;;SY)(A;OICI;FR;;;BU)")
            with exclusive(private):
                with exclusive(private):
                    self.assertTrue((private / ".lock").is_file())
                with self.assertRaisesRegex(OwlogError, "same home"):
                    with exclusive(other):
                        self.fail("An insecure second home must not inherit the active lock.")
            self.assertFalse((other / ".lock").exists())

    def test_direct_readers_refuse_insecure_artifacts_in_a_private_home(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            home, project, source = base / "private", base / "project", base / "source"
            ensure_private_home(home)
            project.mkdir()
            user = current_user_sid()
            _make_directory(source, f"O:{user}D:P(A;OICI;FA;;;{user})(A;OICI;FA;;;SY)(A;OICI;FR;;;BU)")
            first = save(home, project, task="Historical checkpoint")
            save(home, project, task="Current checkpoint")
            historical = home / "projects" / first["project_id"] / "checkpoints" / "items" / (
                first["checkpoint_id"] + ".json"
            )
            memory = home / "memory"
            record_id = "20260201T101112Z-000001"
            inventory_id = first["project_id"]
            cases = (
                (historical, historical.read_bytes(), lambda: history(home, project)),
                (home / "sessions" / "example.json", b'{"ids":["example"]}', lambda: load_ids(home, "example")),
                (home / "installs" / inventory_id / "inventory.json",
                 b'{"skills":[]}', lambda: _read_inventory(home, inventory_id)),
                (memory / f"{record_id}.md", b"Test note", lambda: load_record(memory, "global", record_id)),
                (memory / f"{record_id}.md", b"Test note", lambda: read_memory(memory, "global", set())),
            )
            for path, contents, read in cases:
                with self.subTest(path=path.name):
                    path.parent.mkdir(parents=True, exist_ok=True)
                    incoming = source / "incoming"
                    incoming.write_bytes(contents)
                    incoming.replace(path)  # NTFS keeps the descriptor on a same-volume rename.
                    with self.assertRaisesRegex(OwlogError, "another principal"):
                        read()

    def test_sqlite_disk_only_build_is_refused_before_opening_the_index(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "private"
            ensure_private_home(home)
            database = home / "index.sqlite"
            probe = Mock()
            probe.execute.return_value = [("TEMP_STORE=0",)]
            with (
                patch("owlog.index._require_sqlite_memory_temp_store", _require_sqlite_memory_temp_store.__wrapped__),
                patch("owlog.index.sqlite3.connect", return_value=probe) as connect,
            ):
                with self.assertRaisesRegex(OwlogError, "in-memory temporary storage"):
                    connect_rw(database)
            connect.assert_called_once_with(":memory:")
            probe.close.assert_called_once()
            self.assertFalse(database.exists())

    def test_junction_ancestor_and_sqlite_sidecar_are_refused(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            outside = base / "outside"
            outside.mkdir()
            junction = base / "junction"
            make_windows_junction(junction, outside)
            with self.assertRaisesRegex(OwlogError, "junction"):
                ensure_private_home(junction / "unexpected")
            self.assertEqual(list(outside.iterdir()), [])

            home = base / "private"
            ensure_private_home(home)
            make_windows_junction(home / "index.sqlite-journal", outside)
            with self.assertRaisesRegex(OwlogError, "reparse"):
                connect_rw(home / "index.sqlite")
            self.assertFalse((home / "index.sqlite").exists())
            self.assertEqual(list(outside.iterdir()), [])

    def test_file_symlink_refused_by_handle(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            outside = base / "outside.txt"
            outside.write_bytes(b"outside")
            home = base / "private"
            ensure_private_home(home)
            link = home / "link.txt"
            make_file_symlink_or_skip(self, link, outside)
            with self.assertRaisesRegex(OwlogError, "symlink"):
                verify_object(link)
            self.assertEqual(outside.read_bytes(), b"outside")
