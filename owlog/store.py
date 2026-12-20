"""Markdown memory files and the commands that write them."""

from __future__ import annotations

import json
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from owlog.atomic import atomic_create, atomic_write
from owlog.audit import append as audit_append
from owlog.audit import confirmed_ids
from owlog.errors import Exit, OwlogError
from owlog.index import rebuild as rebuild_index
from owlog.index import upsert
from owlog.lock import exclusive
from owlog.markdown import Record, content_hash, make_record, parse, render, validate_new
from owlog.paths import config_file, global_db, global_memory, project_db, project_memory, projects_root
from owlog.platform_compat import IS_WINDOWS, is_link_or_reparse
from owlog.security import (
    RECORD_ID_RE,
    SECRET_MESSAGE,
    ensure_dir,
    ensure_memory_home,
    looks_like_credential,
    open_verified_read,
    refuse_symlinks_under_home,
    require_record_id,
    safe_child,
    verify_memory_path,
)


@dataclass(frozen=True)
class Scan:
    active: list[Record]
    superseded: list[Record]
    ignored: list[tuple[str, str]]
    symlinks: list[str]
    temps: list[str]
    observed: list[Record] = field(default_factory=list)


@dataclass(frozen=True)
class RememberResult:
    record_id: str
    dedup: bool


def ensure_home(home: Path) -> None:
    if is_link_or_reparse(home):
        raise OwlogError(Exit.PATH, "OWLOG_HOME must not be a symlink.")
    ensure_memory_home(home)
    with exclusive(home):
        _ensure_home(home)


def _ensure_home(home: Path) -> None:
    ensure_dir(home)
    for directory in (global_memory(home), projects_root(home)):
        refuse_symlinks_under_home(home, directory)
        ensure_dir(directory)
    path = config_file(home)
    if path.exists():
        if is_link_or_reparse(path):
            raise OwlogError(Exit.PATH, "Refusing a symlinked owlog.json.")
        try:
            with open_verified_read(home, path) as stream:
                data = json.loads(stream.read().decode("utf-8"))
            version = data["schema_version"]
        except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
            raise OwlogError(Exit.PATH, "owlog.json is unreadable.") from exc
        if version != 1:
            raise OwlogError(Exit.USAGE, "This owlog home uses a newer schema than this CLI.")
    else:
        atomic_write(path, b'{"schema_version": 1}\n', mode=0o600, verify_home=home)
    db = global_db(home)
    refuse_symlinks_under_home(home, db if db.exists() else db.parent)
    if not db.exists():
        rebuild_index(db, [], [], home=home)


def remember(
    home: Path,
    *,
    scope: str,
    project_id: str | None,
    type_name: str,
    title: str,
    body: str,
    tags: list[str],
    supersedes: str | None,
    clock=None,
    source: str = "user",
    files: list[str] | tuple[str, ...] | None = None,
    project_root: Path | None = None,
) -> RememberResult:
    with exclusive(home):
        return _remember(
            home,
            scope=scope,
            project_id=project_id,
            type_name=type_name,
            title=title,
            body=body,
            tags=tags,
            supersedes=supersedes,
            clock=clock,
            source=source,
            files=files,
            project_root=project_root,
        )


def _remember(
    home: Path,
    *,
    scope: str,
    project_id: str | None,
    type_name: str,
    title: str,
    body: str,
    tags: list[str],
    supersedes: str | None,
    clock=None,
    source: str = "user",
    files: list[str] | tuple[str, ...] | None = None,
    project_root: Path | None = None,
) -> RememberResult:
    validate_new(title, body, type_name, tags)
    if source not in {"user", "agent"}:
        raise OwlogError(Exit.USAGE, "Source must be user or agent.")
    raw_files = list(files or ())
    if raw_files and scope != "project":
        raise OwlogError(Exit.USAGE, "Project-relative --file metadata requires --project scope.")
    actor = "agent" if source == "agent" else "user"
    if looks_like_credential(title, body, *tags, *raw_files):
        audit_append(
            home,
            command="remember",
            project_id=project_id,
            record_id=None,
            title=title,
            paths=[],
            exit_code=Exit.SECRET,
            actor=actor,
        )
        raise OwlogError(Exit.SECRET, SECRET_MESSAGE)
    validated_files: tuple[str, ...] = ()
    if raw_files:
        from owlog.evidence import validate_file_refs

        validated_files = validate_file_refs(raw_files, project_root=project_root)
    memory = _memory_dir(home, scope, project_id)
    refuse_symlinks_under_home(home, memory)
    ensure_dir(memory)
    audited = confirmed_ids(home)
    scan = read_memory(memory, scope, audited, home=home)
    digest = content_hash(body)
    # Same words in the other trust pair stay a separate record.
    pool = scan.observed if source == "agent" else scan.active
    for record in pool:
        if record.content_hash == digest:
            if record.id not in audited:
                audit_append(
                    home,
                    command="remember",
                    project_id=project_id,
                    record_id=record.id,
                    title=record.title,
                    paths=[_rel(scope, project_id, f"{record.id}.md")],
                    exit_code=Exit.OK,
                    dedup=True,
                    actor=actor,
                )
            else:
                audit_append(
                    home,
                    command="remember",
                    project_id=project_id,
                    record_id=record.id,
                    title=record.title,
                    paths=[],
                    exit_code=Exit.OK,
                    dedup=True,
                    actor=actor,
                )
            return RememberResult(record.id, True)
    stamp = _stamp(clock)
    old = None
    if supersedes:
        require_record_id(supersedes)
        old = _load_active(memory, scope, supersedes, audited)
        if source == "agent" and old.trust == "confirmed":
            raise OwlogError(Exit.USAGE, "An observation cannot supersede a confirmed record.")
    record = make_record(
        record_id=_new_id(memory, clock),
        type_name=type_name,
        scope=scope,
        title=title,
        body=body,
        tags=tags,
        supersedes=[supersedes] if supersedes else [],
        stamp=stamp,
        source=source,
        files=validated_files,
    )
    filename = f"{record.id}.md"
    atomic_create(safe_child(memory, filename), render(record).encode("utf-8"), mode=0o600, verify_home=home)
    # Confirm the new record before retiring the old one. A crash in between
    # leaves both active, which status --rebuild can still see.
    audit_append(
        home,
        command="remember",
        project_id=project_id,
        record_id=record.id,
        title=record.title,
        paths=[_rel(scope, project_id, filename)],
        exit_code=Exit.OK,
        actor=actor,
    )
    retired = old.with_valid_to(stamp) if old is not None else None
    if retired is not None:
        atomic_write(safe_child(memory, f"{retired.id}.md"), render(retired).encode("utf-8"), mode=0o600, verify_home=home)
    db = _db_path(home, scope, project_id)
    refuse_symlinks_under_home(home, db if db.exists() else db.parent)
    try:
        if not db.exists():
            rebuild_index(db, [], [], home=home)
        upsert(db, record, in_fts=source == "user", retired=retired)
    except OwlogError as exc:
        if exc.code == Exit.INDEX:
            raise
        raise OwlogError(
            Exit.INDEX,
            f"Saved {record.id}, but the index was not updated. Run: owlog status --rebuild",
        ) from exc
    return RememberResult(record.id, False)


def read_memory(memory: Path, scope: str, audited: set[str], *, home: Path | None = None) -> Scan:
    active: list[Record] = []
    superseded: list[Record] = []
    ignored: list[tuple[str, str]] = []
    symlinks: list[str] = []
    temps: list[str] = []
    observed: list[Record] = []
    if home is not None:
        verify_memory_path(home, memory)
    elif IS_WINDOWS:
        verify_memory_path(memory, memory)
    elif is_link_or_reparse(memory):
        raise OwlogError(Exit.PATH, "Refusing a symlinked memory directory.")
    if not memory.exists():
        return Scan(active, superseded, ignored, symlinks, temps)
    for entry in sorted(memory.iterdir(), key=lambda item: item.name):
        name = entry.name
        if is_link_or_reparse(entry):
            symlinks.append(name)
            continue
        if not entry.is_file():
            continue
        if ".owlog-tmp" in name:
            temps.append(name)
            continue
        if not name.endswith(".md"):
            continue
        stem = name[:-3]
        if not RECORD_ID_RE.fullmatch(stem):
            ignored.append((name, "schema"))
            continue
        verify_root = home if home is not None else memory
        try:
            with open_verified_read(verify_root, entry) as stream:
                text = stream.read().decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        except (OSError, UnicodeError):
            ignored.append((name, "schema"))
            continue
        record = parse(text)
        if record is None or record.id != stem:
            ignored.append((name, "schema"))
            continue
        if record.scope != scope:
            ignored.append((name, "scope"))
            continue
        if record.content_hash != content_hash(record.body):
            ignored.append((name, "hash"))
            continue
        if record.id not in audited:
            ignored.append((name, "no-audit"))
            continue
        if record.valid_to is not None:
            superseded.append(record)
        elif record.trust == "observed":
            observed.append(record)
        else:
            active.append(record)
    return Scan(active, superseded, ignored, symlinks, temps, observed)


def load_record(memory: Path, scope: str, record_id: str) -> Record | None:
    path = safe_child(memory, f"{record_id}.md")
    if not path.is_file() or is_link_or_reparse(path):
        return None
    if IS_WINDOWS:
        verify_memory_path(memory, path)
    try:
        with open_verified_read(memory, path) as stream:
            text = stream.read().decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except (OSError, UnicodeError):
        return None
    record = parse(text)
    if record is None or record.id != record_id or record.scope != scope:
        return None
    if record.content_hash != content_hash(record.body):
        return None
    return record


def _load_active(memory: Path, scope: str, record_id: str, audited: set[str]) -> Record:
    record = load_record(memory, scope, record_id)
    if record is None or record.valid_to is not None or record.id not in audited:
        raise OwlogError(Exit.USAGE, "The memory id to supersede is not an active record in this scope.")
    return record


def _memory_dir(home: Path, scope: str, project_id: str | None) -> Path:
    if scope == "global":
        return global_memory(home)
    if project_id is None:
        raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
    return project_memory(home, project_id)


def _db_path(home: Path, scope: str, project_id: str | None) -> Path:
    if scope == "global":
        return global_db(home)
    if project_id is None:
        raise OwlogError(Exit.UNREGISTERED, "This directory is not a registered project.")
    return project_db(home, project_id)


def _rel(scope: str, project_id: str | None, name: str) -> str:
    if scope == "global":
        return f"memory/{name}"
    return f"projects/{project_id}/memory/{name}"


def _stamp(clock) -> str:
    moment = clock() if clock else datetime.now(timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _new_id(memory: Path, clock) -> str:
    moment = clock() if clock else datetime.now(timezone.utc)
    prefix = moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ-")
    for _ in range(8):
        record_id = prefix + secrets.token_hex(3)
        candidate = memory / f"{record_id}.md"
        if not candidate.exists():
            return record_id
    raise OwlogError(Exit.USAGE, "Could not allocate a memory id.")
