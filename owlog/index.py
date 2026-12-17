"""SQLite FTS5 cache. Markdown remains the source of truth."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import closing
from functools import lru_cache
from pathlib import Path

from owlog.errors import Exit, OwlogError
from owlog.lock import exclusive
from owlog.markdown import Record
from owlog.platform_compat import IS_WINDOWS, is_link_or_reparse, replace_with_retry, set_path_mode, sqlite_readonly_uri
from owlog.security import memory_creation_owner, refuse_symlinks_under_home

SCHEMA = """
CREATE TABLE records_meta (
    record_id TEXT PRIMARY KEY,
    path TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    trust TEXT NOT NULL,
    source TEXT NOT NULL,
    scope TEXT NOT NULL,
    type TEXT NOT NULL,
    valid_to TEXT,
    updated TEXT NOT NULL,
    audited INTEGER NOT NULL
);
CREATE VIRTUAL TABLE records_fts USING fts5(
    record_id UNINDEXED,
    title,
    tags,
    body,
    tokenize = 'porter unicode61'
);
"""


def assert_fts5(connection: sqlite3.Connection) -> None:
    try:
        connection.execute(
            "CREATE VIRTUAL TABLE temp.owlog_fts5_probe USING fts5(x, tokenize = 'porter unicode61')"
        )
    except sqlite3.OperationalError as exc:
        raise OwlogError(
            Exit.INDEX,
            "SQLite FTS5 (porter unicode61) is not available in this Python's sqlite3. "
            "Use a Python build compiled with SQLite FTS5 support.",
        ) from exc
    try:
        connection.execute(
            "CREATE VIRTUAL TABLE temp.owlog_fts5vocab_probe USING fts5vocab(owlog_fts5_probe, 'row')"
        )
    except sqlite3.OperationalError as exc:
        try:
            connection.execute("DROP TABLE temp.owlog_fts5_probe")
        except sqlite3.Error:
            pass
        raise OwlogError(
            Exit.INDEX,
            "SQLite FTS5 fts5vocab is not available in this Python's sqlite3. "
            "Use a Python build compiled with full SQLite FTS5 support.",
        ) from exc
    connection.execute("DROP TABLE temp.owlog_fts5vocab_probe")
    connection.execute("DROP TABLE temp.owlog_fts5_probe")


@memory_creation_owner()
def connect_rw(path: Path) -> sqlite3.Connection:
    if is_link_or_reparse(path):
        raise OwlogError(Exit.PATH, "Refusing to open a symlink index.")
    connection = _connect(path)
    connection.row_factory = sqlite3.Row
    return connection


@lru_cache(maxsize=1)
def _require_sqlite_memory_temp_store() -> None:
    # SQLITE_TEMP_STORE=0 overrides PRAGMA temp_store, even if it reads back as MEMORY.
    with closing(sqlite3.connect(":memory:")) as connection:
        options = {row[0] for row in connection.execute("PRAGMA compile_options")}
    if not options.intersection({"TEMP_STORE=1", "TEMP_STORE=2", "TEMP_STORE=3"}):
        raise OwlogError(Exit.INDEX, "Cannot verify SQLite in-memory temporary storage. "
                         "Use a Python sqlite3 build with memory temp storage enabled.")


def _connect(path: Path, *, readonly: bool = False) -> sqlite3.Connection:
    if IS_WINDOWS:
        from owlog.windows_acl import verify_object

        verify_object(path.parent)
        verify_object(path, missing_ok=True)
        for suffix in ("-journal", "-wal", "-shm"):
            verify_object(path.with_name(path.name + suffix), missing_ok=True)
        _require_sqlite_memory_temp_store()
    if readonly:
        connection = sqlite3.connect(sqlite_readonly_uri(path.resolve()), uri=True)
    else:
        connection = sqlite3.connect(path)
    if IS_WINDOWS:
        try:
            connection.execute("PRAGMA temp_store=MEMORY")
        except sqlite3.Error:
            connection.close()
            raise
    return connection


@memory_creation_owner()
def open_reader(path: Path) -> sqlite3.Connection:
    if is_link_or_reparse(path):
        raise OwlogError(Exit.PATH, "Refusing to open a symlink index.")
    if not path.exists():
        raise OwlogError(Exit.INDEX, "Index is missing. Run: owlog status --rebuild")
    try:
        connection = _connect(path, readonly=True)
    except (sqlite3.Error, OSError, ValueError) as exc:
        raise OwlogError(Exit.INDEX, "Index is corrupt. Run: owlog status --rebuild") from exc
    connection.row_factory = sqlite3.Row
    try:
        _require_schema(connection)
    except OwlogError:
        connection.close()
        raise
    return connection


def rebuild(
    path: Path,
    active: list[Record],
    superseded: list[Record],
    *,
    home: Path | None = None,
    observed: list[Record] | None = None,
) -> None:
    extra = list(observed or [])
    if home is not None:
        with exclusive(home):
            _rebuild(path, active, superseded, home, extra)
        return
    _rebuild(path, active, superseded, None, extra)


@memory_creation_owner()
def _rebuild(
    path: Path,
    active: list[Record],
    superseded: list[Record],
    home: Path | None,
    observed: list[Record],
) -> None:
    if is_link_or_reparse(path):
        raise OwlogError(Exit.PATH, "Refusing to rebuild through a symlink index.")
    if home is not None:
        refuse_symlinks_under_home(home, path if path.exists() else path.parent)
    if is_link_or_reparse(path.parent):
        raise OwlogError(Exit.PATH, "Refusing to rebuild through a symlink directory.")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.rebuild.owlog-tmp")
    if tmp.exists() or is_link_or_reparse(tmp):
        if is_link_or_reparse(tmp):
            raise OwlogError(Exit.PATH, "Refusing to remove a symlink temporary index.")
        tmp.unlink()
    connection = _connect(tmp)
    try:
        connection.row_factory = sqlite3.Row
        assert_fts5(connection)
        _create(connection)
        for record in active:
            _insert(connection, record, in_fts=record.source == "user" and record.trust == "confirmed")
        for record in list(superseded) + list(observed):
            _insert(connection, record, in_fts=False)
        connection.commit()
    except OwlogError:
        connection.close()
        tmp.unlink(missing_ok=True)
        raise
    except sqlite3.Error as exc:
        connection.close()
        tmp.unlink(missing_ok=True)
        raise OwlogError(Exit.INDEX, "Index rebuild failed. Markdown was not changed.") from exc
    connection.close()
    os_replace(tmp, path)


@memory_creation_owner()
def upsert(path: Path, record: Record, *, in_fts: bool, retired: Record | None = None) -> None:
    connection = connect_rw(path)
    try:
        _require_schema(connection)
        if retired is not None:
            _replace(connection, retired, in_fts=False)
        _replace(connection, record, in_fts=in_fts)
        connection.commit()
    except sqlite3.Error as exc:
        connection.rollback()
        raise OwlogError(
            Exit.INDEX,
            "The memory file was saved, but the index was not updated. Run: owlog status --rebuild",
        ) from exc
    finally:
        connection.close()


def _replace(connection: sqlite3.Connection, record: Record, *, in_fts: bool) -> None:
    connection.execute("DELETE FROM records_meta WHERE record_id = ?", (record.id,))
    _delete_fts(connection, record.id)
    _insert(connection, record, in_fts=in_fts)


@memory_creation_owner()
def search_ids(path: Path, match: str, *, type_name: str | None, limit: int | None = None) -> list[tuple[str, float, str]]:
    connection = open_reader(path)
    try:
        sql = """
            SELECT m.record_id, bm25(records_fts) AS score, m.updated
            FROM records_fts
            JOIN records_meta AS m ON m.record_id = records_fts.record_id
            WHERE records_fts MATCH ?
              AND m.valid_to IS NULL
              AND m.audited = 1
              AND m.trust = 'confirmed'
              AND m.source = 'user'
        """
        params: list[object] = [match]
        if type_name is not None:
            sql += " AND m.type = ?"
            params.append(type_name)
        sql += " ORDER BY score ASC, m.updated DESC, m.record_id ASC"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        try:
            rows = connection.execute(sql, params).fetchall()
        except sqlite3.Error as exc:
            raise OwlogError(Exit.INDEX, "Index is corrupt. Run: owlog status --rebuild") from exc
        return [(row["record_id"], float(row["score"]), row["updated"]) for row in rows]
    finally:
        connection.close()


@memory_creation_owner()
def has_retired_confirmed(path: Path) -> bool:
    connection = open_reader(path)
    try:
        return connection.execute(
            """SELECT 1 FROM records_meta
               WHERE valid_to IS NOT NULL AND audited = 1
               AND source = 'user' AND trust = 'confirmed' LIMIT 1"""
        ).fetchone() is not None
    except sqlite3.Error as exc:
        raise OwlogError(Exit.INDEX, "Index is corrupt. Run: owlog status --rebuild") from exc
    finally:
        connection.close()


def analyze_terms(text: str) -> list[str]:
    """Terms the Phase 1 tokenizer actually stores. Used to document stemming limits."""
    connection = _tokenizer()
    connection.execute("DELETE FROM t")
    connection.execute("INSERT INTO t(x) VALUES (?)", (text,))
    return [row[0] for row in connection.execute("SELECT term FROM v")]


def _tokenizer() -> sqlite3.Connection:
    """One in-memory tokenizer per thread. It does not read the memory store."""
    connection = getattr(_TOKENIZER, "connection", None)
    if connection is None:
        connection = sqlite3.connect(":memory:")
        assert_fts5(connection)
        connection.execute("CREATE VIRTUAL TABLE t USING fts5(x, tokenize = 'porter unicode61')")
        connection.execute("CREATE VIRTUAL TABLE v USING fts5vocab(t, 'row')")
        _TOKENIZER.connection = connection
    return connection


_TOKENIZER = threading.local()


def fts_query(text: str) -> str:
    """Strict match: AND of quoted whitespace tokens of length 2 or more.

    Single-digit tokens are dropped. `--strict` still uses this. The default
    recall path is `owlog.query`.
    """
    parts: list[str] = []
    for raw in text.split():
        if len(raw) < 2:
            continue
        escaped = raw.replace('"', '""')
        parts.append(f'"{escaped}"')
    if not parts:
        raise OwlogError(Exit.USAGE, "Query has no searchable token.")
    return " AND ".join(parts)


def _create(connection: sqlite3.Connection) -> None:
    connection.executescript(SCHEMA)
    connection.execute("PRAGMA user_version = 1")


def _require_schema(connection: sqlite3.Connection) -> None:
    try:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        names = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")
        }
    except sqlite3.Error as exc:
        raise OwlogError(Exit.INDEX, "Index is corrupt. Run: owlog status --rebuild") from exc
    if version != 1 or "records_meta" not in names or "records_fts" not in names:
        raise OwlogError(Exit.INDEX, "Index is corrupt. Run: owlog status --rebuild")


def _insert(connection: sqlite3.Connection, record: Record, *, in_fts: bool) -> None:
    connection.execute(
        """
        INSERT INTO records_meta (
            record_id, path, content_hash, trust, source, scope, type, valid_to, updated, audited
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
        """,
        (
            record.id,
            f"{record.id}.md",
            record.content_hash,
            record.trust,
            record.source,
            record.scope,
            record.type,
            record.valid_to,
            record.updated,
        ),
    )
    if in_fts:
        # Title is stored twice so a title hit outranks a single body mention.
        connection.execute(
            "INSERT INTO records_fts(record_id, title, tags, body) VALUES (?, ?, ?, ?)",
            (record.id, f"{record.title} {record.title}", " ".join((*record.tags, *record.files)), record.body),
        )


def _delete_fts(connection: sqlite3.Connection, record_id: str) -> None:
    row = connection.execute(
        "SELECT rowid FROM records_fts WHERE record_id = ?",
        (record_id,),
    ).fetchone()
    if row is not None:
        connection.execute("DELETE FROM records_fts WHERE rowid = ?", (row[0],))


def os_replace(tmp: Path, path: Path) -> None:
    set_path_mode(tmp, 0o600)
    try:
        replace_with_retry(tmp, path)
    except PermissionError as exc:
        tmp.unlink(missing_ok=True)
        raise OwlogError(
            Exit.INDEX,
            "Index file is in use by another process. Close active readers and retry: owlog status --rebuild",
        ) from exc
    except OSError:
        tmp.unlink(missing_ok=True)
        raise
    set_path_mode(path, 0o600)
