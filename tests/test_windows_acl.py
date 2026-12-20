"""Native Windows checks for the private memory boundary."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from owlog.atomic import atomic_create, atomic_write
from owlog.checkpoint import history, save
from owlog.cli import main
from owlog.errors import Exit, OwlogError
from owlog.index import _require_sqlite_memory_temp_store, connect_rw
from owlog.install import _read_inventory
from owlog.lock import exclusive
from owlog.session import load_ids
from owlog.store import ensure_home, load_record, read_memory
from tests.helpers import ROOT, make_file_symlink_or_skip, make_windows_junction, run_cli

if sys.platform == "win32":
    from owlog import windows_acl
    from owlog.windows_acl import _make_directory, current_user_sid, ensure_private_home, verify_object, verify_tree


@unittest.skipUnless(sys.platform == "win32", "Requires native Windows NTFS.")
class WindowsMemoryAclTests(unittest.TestCase):
    def test_unsupported_namespace_and_remote_drive_refused_before_open(self) -> None:
        acl = windows_acl
        with patch.object(acl, "_open_acl_handle") as open_handle:
            for path in (r"\\?\UNC\example.invalid\share\home", r"\\?\Volume{fixture}\home",
                         r"\\.\C:\home"):
                with self.subTest(path=path), self.assertRaises(OwlogError):
                    with acl._checked_handle(Path(path), missing_ok=False):
                        self.fail("Unsupported namespace reached ACL verification.")
            with patch.object(acl, "_drive_type", return_value=4):  # DRIVE_REMOTE
                with self.assertRaisesRegex(OwlogError, "fixed local NTFS volume"):
                    with acl._checked_handle(Path(r"\\?\Z:\home"), missing_ok=False):
                        self.fail("A remote drive reached ACL verification.")
            open_handle.assert_not_called()

    def test_extended_dos_home_and_drive_root(self) -> None:
        acl = windows_acl
        with tempfile.TemporaryDirectory() as raw:
            parent = Path(raw).resolve() / "Long parent \u011f with spaces"
            parent.mkdir()
            extended = Path(acl._DOS_PREFIX + str(parent))
            for root in (Path(parent.anchor), Path(extended.anchor)):
                with acl._checked_handle(root, missing_ok=False) as (handle, directory):
                    self.assertTrue(directory)
                    acl._require_ntfs(handle)
            ensure_private_home(extended / "home")
            with exclusive(extended / "home"):
                self.assertTrue((parent / "home" / ".lock").is_file())
            self.assertTrue(verify_object(parent / "home", home=True, protected=True))

    def test_short_dos_home_uses_the_same_ntfs_object(self) -> None:
        acl = windows_acl
        short_name = acl._bind(acl._kernel, "GetShortPathNameW", acl.w.DWORD,
                               acl.w.LPCWSTR, acl.w.LPWSTR, acl.w.DWORD)
        with tempfile.TemporaryDirectory() as raw:
            parent = Path(raw).resolve() / "Long parent \u011f with spaces"
            parent.mkdir()
            buffer = acl.c.create_unicode_buffer(32768)
            length = short_name(str(parent), buffer, len(buffer))
            self.assertGreater(length, 0, f"GetShortPathNameW failed ({acl.c.get_last_error()}).")
            self.assertLess(length, len(buffer))
            short = Path(buffer.value)
            if short.name == parent.name:
                self.skipTest("The disposable NTFS volume did not generate a short name.")
            self.assertTrue(short.samefile(parent))
            home = short / "home"
            ensure_private_home(home)
            with exclusive(home):
                self.assertTrue((parent / "home" / ".lock").is_file())
            self.assertTrue(verify_object(parent / "home", home=True, protected=True))

    def test_similar_dos_names_with_different_file_ids_are_refused(self) -> None:
        acl = windows_acl
        with tempfile.TemporaryDirectory() as raw:
            parent = Path(raw).resolve()
            first, other = parent / "Report 1", parent / "Report 2"
            ensure_private_home(first)
            ensure_private_home(other)
            with patch.object(acl, "_dos_path", return_value=acl._DOS_PREFIX + str(other)):
                with self.assertRaisesRegex(OwlogError, "resolved to an unexpected path"):
                    verify_object(first, home=True)

    def test_case_sensitive_dos_names_with_different_file_ids_are_refused(self) -> None:
        acl = windows_acl
        set_file_info = acl._bind(acl._kernel, "SetFileInformationByHandle", acl.w.BOOL,
                                   acl.w.HANDLE, acl.c.c_int, acl._ptr, acl.w.DWORD)
        with tempfile.TemporaryDirectory() as raw:
            parent = Path(raw).resolve() / "case-sensitive"
            parent.mkdir()
            handle = acl._open(str(parent), 0x100, acl._FILE_SHARE_ALL, None, acl._OPEN_EXISTING,
                               acl._OPEN_REPARSE_POINT | acl._BACKUP_SEMANTICS, None)
            self.assertNotEqual(handle, acl._INVALID_HANDLE)
            try:
                flags = acl.w.ULONG(1)  # FILE_CS_FLAG_CASE_SENSITIVE_DIR
                if not set_file_info(handle, 23, acl.c.byref(flags), acl.c.sizeof(flags)):
                    code = acl.c.get_last_error()
                    if code in {1, 5, 50, 87, 1314}:
                        self.skipTest(f"Cannot set per-directory case sensitivity on disposable NTFS (Windows error {code}).")
                    self.fail(f"Unexpected SetFileInformationByHandle failure ({code}).")
            finally:
                acl._close(handle)
            first, other = parent / "Report", parent / "report"
            first.write_text("first", encoding="utf-8")
            other.write_text("other", encoding="utf-8")
            self.assertFalse(first.samefile(other))
            with patch.object(acl, "_dos_path", return_value=acl._DOS_PREFIX + str(other)):
                with self.assertRaisesRegex(OwlogError, "resolved to an unexpected path"):
                    verify_object(first)

    def test_alias_check_refuses_an_intermediate_junction_to_the_same_object(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            parent = Path(raw).resolve()
            target, junction = parent / "target", parent / "junction"
            target.mkdir()
            ensure_private_home(target / "home")
            make_windows_junction(junction, target)
            with self.assertRaisesRegex(OwlogError, "reparse point"):
                verify_object(junction / "home", home=True)
            self.assertTrue(verify_object(target / "home", home=True, protected=True))

    def test_creation_owner_restores_existing_token_and_is_thread_local(self) -> None:
        acl = windows_acl
        access = acl._TOKEN_QUERY | acl._TOKEN_DUPLICATE | acl._TOKEN_IMPERSONATE
        process, previous = acl.w.HANDLE(), acl.w.HANDLE()
        real_set, real_sid = acl._set_thread_token, acl._token_sid

        def thread_identity():
            handle = acl.w.HANDLE()
            if not acl._open_thread_token(acl._current_thread(), acl._TOKEN_QUERY, True, acl.c.byref(handle)):
                return None
            try:
                size = acl.w.DWORD()
                acl._token_info(handle, 10, None, 0, acl.c.byref(size))  # TokenStatistics
                data = acl.c.create_string_buffer(size.value)
                self.assertTrue(acl._token_info(handle, 10, data, size, acl.c.byref(size)))
                return acl.c.c_uint64.from_buffer(data).value  # TokenId LUID
            finally:
                acl._close(handle)

        self.assertIsNone(thread_identity())
        self.assertTrue(acl._open_token(acl._current_process(), acl._TOKEN_QUERY | acl._TOKEN_DUPLICATE,
                                       acl.c.byref(process)))
        try:
            self.assertTrue(acl._duplicate_token(process, access, None, 2, 2, acl.c.byref(previous)))
            self.assertTrue(real_set(None, previous))
            try:
                original_id = thread_identity()
                self.assertIsNotNone(original_id)

                def query_identity(handle, kind):
                    if kind == acl._TOKEN_OWNER and thread_identity() == original_id:
                        return acl._ADMINS
                    return real_sid(handle, kind)

                with patch.object(acl, "_token_sid", side_effect=query_identity):
                    with acl.creation_owner():
                        scoped_id = thread_identity()
                        self.assertIsNotNone(scoped_id)
                        self.assertNotEqual(scoped_id, original_id)
                        with acl.creation_owner():
                            self.assertEqual(thread_identity(), scoped_id)
                        other = []
                        worker = threading.Thread(target=lambda: other.append(thread_identity()))
                        worker.start()
                        worker.join()
                        self.assertEqual(other, [None])
                    self.assertEqual(thread_identity(), original_id)

                    def interrupt_assignment(thread, handle):
                        result = real_set(thread, handle)
                        if thread_identity() != original_id:
                            raise KeyboardInterrupt()
                        return result

                    with patch.object(acl, "_set_thread_token", side_effect=interrupt_assignment):
                        with self.assertRaises(KeyboardInterrupt):
                            with acl.creation_owner():
                                self.fail("Interrupted setup must not enter the scope.")
                    self.assertEqual(thread_identity(), original_id)
            finally:
                self.assertTrue(real_set(None, None))
        finally:
            if previous:
                acl._close(previous)
            acl._close(process)
        self.assertIsNone(thread_identity())

    def test_unrestorable_creation_owner_terminates_process(self) -> None:
        child = """
from unittest.mock import patch
from owlog import windows_acl as acl
real_set, real_sid = acl._set_thread_token, acl._token_sid

def query_identity(handle, kind):
    return acl._ADMINS if kind == acl._TOKEN_OWNER else real_sid(handle, kind)

def set_thread_token(thread, handle):
    return real_set(thread, handle) if handle else False

with patch.object(acl, "_token_sid", side_effect=query_identity):
    with patch.object(acl, "_set_thread_token", side_effect=set_thread_token):
        with acl.creation_owner():
            print("entered scope", flush=True)
print("continued with the wrong security context", flush=True)
"""
        result = subprocess.run([sys.executable, "-B", "-c", child], cwd=ROOT, capture_output=True,
                                text=True, timeout=15, check=False)
        self.assertEqual(result.returncode, Exit.PATH, result.stderr)
        self.assertEqual(result.stdout.strip(), "entered scope")

    def test_storage_uses_token_user_when_default_owner_differs(self) -> None:
        acl = windows_acl
        original = acl._token_sid

        def thread_token_sid(kind):
            handle = acl.w.HANDLE()
            if not acl._open_thread_token(acl._current_thread(), acl._TOKEN_QUERY, True, acl.c.byref(handle)):
                self.assertEqual(acl.c.get_last_error(), 1008)  # ERROR_NO_TOKEN
                return None
            try:
                return original(handle, kind)
            finally:
                acl._close(handle)

        def query_identity(handle, kind):
            if kind == acl._TOKEN_OWNER and thread_token_sid(kind) is None:
                # Model the runner's mismatched default owner. The duplicate,
                # impersonation, filesystem creation and ACL reads remain native.
                return acl._ADMINS
            return original(handle, kind)

        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            home, project = base / "home", base / "project"
            project.mkdir()
            with patch.object(acl, "_token_sid", side_effect=query_identity):
                with self.assertRaisesRegex(RuntimeError, "fixture"):
                    with exclusive(home):
                        self.assertEqual(thread_token_sid(acl._TOKEN_OWNER), current_user_sid())
                        verify_object(home / ".lock")
                        raise RuntimeError("fixture")
                self.assertIsNone(thread_token_sid(acl._TOKEN_OWNER))

                for args in (
                    ["init"],
                    ["remember", "--project", "--type", "fact", "--title", "Ownership check",
                     "New memory files must use the current user SID."],
                    ["checkpoint", "save", "--task", "Verify ownership"],
                    ["status", "--rebuild"],
                ):
                    self.assertEqual(main(["--home", str(home), *args, "--path", str(project)]), Exit.OK)
                    self.assertIsNone(thread_token_sid(acl._TOKEN_OWNER))
            verify_tree(home)

            with patch.object(acl, "current_user_sid", return_value=acl._ADMINS):
                with self.assertRaisesRegex(OwlogError, "current user is not the owner"):
                    verify_object(home / ".lock")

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

    def test_untrusted_ancestor_permissions_and_ownership_refused(self) -> None:
        acl = windows_acl
        user = current_user_sid()
        # Each SDDL grants an untrusted principal (BUILTIN\Users) a destructive/control right on parent.
        unsafe_sddls = (
            ("delete", f"O:{user}D:P(A;OICI;FA;;;{user})(A;OICI;FA;;;SY)(A;;SD;;;BU)"),
            ("delete-child", f"O:{user}D:P(A;OICI;FA;;;{user})(A;OICI;FA;;;SY)(A;;0x00000040;;;BU)"),
            ("write-dac", f"O:{user}D:P(A;OICI;FA;;;{user})(A;OICI;FA;;;SY)(A;;WD;;;BU)"),
            ("write-owner", f"O:{user}D:P(A;OICI;FA;;;{user})(A;OICI;FA;;;SY)(A;;WO;;;BU)"),
            ("generic-write", f"O:{user}D:P(A;OICI;FA;;;{user})(A;OICI;FA;;;SY)(A;;GW;;;BU)"),
            ("generic-all", f"O:{user}D:P(A;OICI;FA;;;{user})(A;OICI;FA;;;SY)(A;;GA;;;BU)"),
            # Deny ACE must NEVER cancel a dangerous allow ACE for the same principal.
            ("deny-plus-allow-delete", f"O:{user}D:P(D;;SD;;;BU)(A;OICI;FA;;;{user})(A;OICI;FA;;;SY)(A;;SD;;;BU)"),
        )
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw).resolve()
            for label, sddl in unsafe_sddls:
                with self.subTest(case=label):
                    parent = base / f"parent-{label}"
                    _make_directory(parent, sddl)
                    home = parent / "home"
                    with self.assertRaisesRegex(OwlogError, "ancestor directory grants destructive"):
                        ensure_private_home(home)
                    self.assertFalse(home.exists())

            # Inherit-only (IO) modify ACE on an ancestor does not grant effective access to the ancestor itself
            # and is not inherited by our protected home creation.
            io_parent = base / "parent-io-only"
            _make_directory(
                io_parent,
                f"O:{user}D:P(A;OICI;FA;;;{user})(A;OICI;FA;;;SY)(A;OICIIO;FA;;;BU)",
            )
            io_home = io_parent / "nested" / "home"
            ensure_private_home(io_home)
            self.assertTrue(verify_object(io_home, home=True, protected=True))
            # Newly created intermediate directory also received a protected DACL without inheriting BU.
            self.assertTrue(verify_object(io_parent / "nested", home=True, protected=True))

            # Untrusted ancestor owner is refused (even if DACL looks clean).
            safe_parent = base / "safe-parent"
            ensure_private_home(safe_parent)
            real_sid_string = acl._sid_string
            with patch.object(acl, "_sid_string", side_effect=lambda ptr: "S-1-5-21-1-2-3-9999"):
                with self.assertRaisesRegex(OwlogError, "not owned by the current user or system"):
                    acl.verify_ancestors(safe_parent / "home")
            self.assertEqual(real_sid_string, acl._sid_string)

            # Drive-root diagnostic must display the drive anchor (never an empty label).
            root_path = Path(base.anchor)
            err = acl._insecure(root_path, "an ancestor directory is not owned by the current user or system")
            self.assertIn(f"for {root_path.anchor}:", err.message)
            ext_root = Path(acl._DOS_PREFIX + root_path.anchor)
            ext_err = acl._insecure(ext_root, "an ancestor directory is not owned by the current user or system")
            self.assertIn(f"for {root_path.anchor}:", ext_err.message)

            # Unsupported ACE type (e.g. ACCESS_ALLOWED_CALLBACK_ACE_TYPE = 9) fails closed.
            real_read_ace = acl._read_ace_header

            def inject_callback_ace(dacl, index):
                addr, _ace_type, flags, size = real_read_ace(dacl, index)
                return addr, 9, flags, size

            with patch.object(acl, "_read_ace_header", side_effect=inject_callback_ace):
                with self.assertRaisesRegex(OwlogError, "Cannot verify Windows memory ACL protection"):
                    acl.verify_ancestors(safe_parent / "home")

    def test_handle_relative_parent_creation_closes_all_handles_and_refuses_raced_junction(self) -> None:
        acl = windows_acl
        active: set[int] = set()
        open_count = [0]
        close_count = [0]
        real_open_or_create = acl._open_or_create_relative_dir
        real_close = acl._close

        def track_create(parent_handle, leaf, descriptor):
            handle, created = real_open_or_create(parent_handle, leaf, descriptor)
            val = handle.value
            self.assertNotIn(val, active)
            active.add(val)
            open_count[0] += 1
            return handle, created

        def track_close(handle):
            val = handle.value if hasattr(handle, "value") else handle
            if val in active:
                active.remove(val)
                close_count[0] += 1
            return real_close(handle)

        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw).resolve()
            nested = base / "a" / "b" / "home"
            with (
                patch.object(acl, "_open_or_create_relative_dir", side_effect=track_create),
                patch.object(acl, "_close", side_effect=track_close),
            ):
                ensure_private_home(nested)
            self.assertEqual(open_count[0], 3)
            self.assertEqual(close_count[0], 3)
            self.assertEqual(active, set())

            # Simulate failure mid-chain: every already-opened child handle is still closed exactly once.
            active.clear()
            open_count[0] = 0
            close_count[0] = 0
            nested_fail = base / "x" / "y" / "home"
            calls = [0]

            def fail_second(parent_handle, leaf, descriptor):
                calls[0] += 1
                if calls[0] == 2:
                    raise OSError(5, "Access denied")
                return track_create(parent_handle, leaf, descriptor)

            with (
                patch.object(acl, "_open_or_create_relative_dir", side_effect=fail_second),
                patch.object(acl, "_close", side_effect=track_close),
            ):
                with self.assertRaises(OwlogError):
                    ensure_private_home(nested_fail)
            self.assertEqual(open_count[0], 1)
            self.assertEqual(close_count[0], 1)
            self.assertEqual(active, set())

            # Pre-existing junction at an intermediate segment is refused without modifying outside target.
            outside = base / "outside-target"
            outside.mkdir()
            junc_root = base / "junc-root"
            junc_root.mkdir()
            make_windows_junction(junc_root / "mid", outside)
            with self.assertRaisesRegex(OwlogError, "reparse point|junction"):
                ensure_private_home(junc_root / "mid" / "home")
            self.assertEqual(list(outside.iterdir()), [])

    def test_post_open_fd_verification_blocks_insecure_or_misdirected_fd_and_closes_once(self) -> None:
        acl = windows_acl
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw).resolve()
            home = base / "private"
            ensure_private_home(home)
            good = home / "note.md"
            atomic_create(good, b"safe", verify_home=home)

            # 1. Post-open verification succeeds on valid open fd and never closes borrowed handle.
            fd = os.open(good, os.O_RDONLY | os.O_BINARY)
            try:
                acl.verify_open_fd(fd, good, home=home)
                # fd must still be open and readable after verify_open_fd!
                self.assertEqual(os.read(fd, 16), b"safe")
            finally:
                os.close(fd)

            # 2. Misdirected path identity is rejected on open fd.
            other = home / "other.md"
            atomic_create(other, b"other", verify_home=home)
            fd = os.open(good, os.O_RDONLY | os.O_BINARY)
            try:
                with patch.object(acl, "_dos_path", return_value=acl._DOS_PREFIX + str(other)):
                    with self.assertRaisesRegex(OwlogError, "unexpected path"):
                        acl.verify_open_fd(fd, good, home=home)
            finally:
                os.close(fd)

            # 3. Lock open refuses before acquiring lock and closes fd cleanly once when post-open verify fails.
            closed_fds: list[int] = []
            real_os_close = os.close

            def track_os_close(descriptor):
                closed_fds.append(descriptor)
                return real_os_close(descriptor)

            with (
                patch("owlog.lock.verify_open_file_fd", side_effect=OwlogError(Exit.PATH, "bad fd")),
                patch("owlog.lock.acquire_file_lock") as lock_mock,
                patch("owlog.lock.os.close", side_effect=track_os_close),
            ):
                with self.assertRaisesRegex(OwlogError, "bad fd"):
                    with exclusive(home):
                        self.fail("Must not enter lock after post-open verification failure.")
                lock_mock.assert_not_called()
            self.assertEqual(len(closed_fds), 1)

            # 4. atomic_write cleans up temp file and closes fd once if post-open verification fails before write.
            closed_fds.clear()
            target = home / "atomic-check.md"
            target.write_bytes(b"original")
            with (
                patch("owlog.atomic.verify_open_file_fd", side_effect=OwlogError(Exit.PATH, "bad staged fd")),
                patch("owlog.atomic.write_all") as write_mock,
                patch("owlog.atomic.os.close", side_effect=track_os_close),
            ):
                with self.assertRaisesRegex(OwlogError, "bad staged fd"):
                    atomic_write(target, b"new-bytes", verify_home=home)
                write_mock.assert_not_called()
            self.assertEqual(len(closed_fds), 1)
            self.assertEqual(target.read_bytes(), b"original")
            self.assertFalse(list(home.glob("*.owlog-tmp")))
