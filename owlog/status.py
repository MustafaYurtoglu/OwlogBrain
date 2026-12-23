"""Health report and index rebuild from Markdown."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from owlog import readiness
from owlog.audit import confirmed_ids
from owlog.errors import Exit, OwlogError
from owlog.platform_compat import is_link_or_reparse, same_canonical_path
from owlog.identity import find_duplicates, load_bound_project, pointer_home_notice
from owlog.index import assert_fts5, rebuild
from owlog.lock import exclusive
from owlog.paths import global_db, global_memory, project_db, project_memory
from owlog.store import Scan, read_memory
from owlog.stub import NAMES, inspect, over_budget


def render(
    home: Path,
    project: Path | None,
    *,
    rebuild_index: bool,
    home_source: str | None = None,
) -> tuple[str, int, dict]:
    started = time.perf_counter()
    if not home.exists():
        if rebuild_index:
            raise OwlogError(Exit.USAGE, "Run owlog init before rebuilding an index.")
        absent_lines = ["home: absent"]
        if home_source:
            absent_lines.append(f"home_source: {home_source}")
        notice = pointer_home_notice(home, project)
        if notice:
            absent_lines.append(f"home_notice: {notice}")
        absent_lines.append("warning: syncing OWLOG_HOME with iCloud, Dropbox, or OneDrive is unsupported")
        text = "\n".join(absent_lines) + "\n"
        return text, Exit.OK, _bench("status", started, text, 0, 0)
    _probe_fts5()
    if rebuild_index:
        with exclusive(home):
            _rebuild_dir(home, global_db(home), global_memory(home), "global")
    audited = confirmed_ids(home)
    global_scan = read_memory(global_memory(home), "global", audited, home=home)
    lines = [f"home: {home}"]
    if home_source:
        lines.append(f"home_source: {home_source}")
    lines.extend([
        "schema_version: 1",
        *_scan_lines("global", global_scan),
        f"sqlite_global_bytes: {_bytes(global_db(home))}",
    ])
    exit_code = Exit.OK
    if project is not None and not project.exists():
        raise OwlogError(Exit.PATH, "Directory does not exist.")
    registration = load_bound_project(home, project) if project is not None else None
    if registration is None:
        lines.append("project: unregistered")
        notice = pointer_home_notice(home, project)
        if notice:
            lines.append(f"home_notice: {notice}")
    else:
        if rebuild_index:
            with exclusive(home):
                _rebuild_dir(
                    home,
                    project_db(home, registration.project_id),
                    project_memory(home, registration.project_id),
                    "project",
                )
                audited = confirmed_ids(home)
        scan = read_memory(
            project_memory(home, registration.project_id),
            "project",
            audited,
            home=home,
        )
        origin = registration.origin if registration.origin is not None else "none"
        lines.append(f"project: {registration.project_id}")
        lines.append(f"project_origin: {origin}")
        lines.append("project_paths: " + ",".join(registration.paths))
        lines.extend(_scan_lines("project", scan))
        lines.append(f"sqlite_project_bytes: {_bytes(project_db(home, registration.project_id))}")
        for item in find_duplicates(home, registration.origin, registration.project_id):
            lines.append(
                "duplicate: "
                f"id={item.project_id} origin={item.origin} paths={','.join(item.paths)}"
            )
        for name in NAMES:
            state = inspect(project / name)
            lines.append(f"stub_{name.split('.')[0].lower()}: {state}")
            if over_budget(project / name):
                exit_code = Exit.USAGE
        gemini_path = project / "GEMINI.md"
        if gemini_path.exists() or is_link_or_reparse(gemini_path):
            lines.append(f"stub_gemini: {inspect(gemini_path)}")
            if over_budget(gemini_path):
                exit_code = Exit.USAGE
        if any(same_canonical_path(path, Path.home()) for path in registration.paths):
            lines.append("warning: project root is the home directory")
        for name in _temps(project):
            lines.append(f"leftover_temp: {name}")
    if project is not None and project.is_dir() and not is_link_or_reparse(project):
        try:
            env = readiness.check(project)
            lines.append(f"readiness: {readiness.summary_line(env)}")
        except OwlogError:
            pass
    for name in global_scan.temps:
        lines.append(f"leftover_temp: memory/{name}")
    lines.append("warning: syncing OWLOG_HOME with iCloud, Dropbox, or OneDrive is unsupported")
    lines.append("trust_boundary: same-user processes can read and write this home")
    text = "\n".join(lines) + "\n"
    indexed = len(global_scan.active)
    if registration is not None:
        indexed += len(scan.active)
    elapsed = time.perf_counter() - started
    stats = _bench("status", started, text, indexed, _sqlite_total(home, registration.project_id if registration else None))
    stats["latency_ms"] = int(elapsed * 1000)
    if rebuild_index:
        stats["index_latency_ms"] = stats["latency_ms"]
    return text, exit_code, stats


def _rebuild_dir(home: Path, db: Path, memory: Path, scope: str) -> None:
    scan = read_memory(memory, scope, confirmed_ids(home), home=home)
    rebuild(db, scan.active, scan.superseded, home=home, observed=scan.observed)


def _scan_lines(prefix: str, scan: Scan) -> list[str]:
    lines = [
        f"{prefix}_indexed: {len(scan.active)}",
        f"{prefix}_observed: {len(scan.observed)}",
        f"{prefix}_superseded: {len(scan.superseded)}",
        f"{prefix}_ignored: {len(scan.ignored)}",
    ]
    for name, reason in scan.ignored:
        lines.append(f"ignored: {prefix}/{name} {reason}")
    for name in scan.symlinks:
        lines.append(f"symlink: {prefix}/{name}")
    return lines


def _bytes(path: Path) -> str:
    if not path.exists():
        return "missing"
    if is_link_or_reparse(path):
        return "symlink"
    return str(path.stat().st_size)


def _temps(directory: Path) -> list[str]:
    if not directory.exists():
        return []
    names = []
    for entry in directory.iterdir():
        if is_link_or_reparse(entry):
            continue
        if entry.is_file() and ".owlog-tmp" in entry.name:
            names.append(entry.name)
    return sorted(names)


def _sqlite_total(home: Path, project_id: str | None) -> int:
    total = 0
    for path in (global_db(home), project_db(home, project_id) if project_id else None):
        if path is not None and path.is_file() and not is_link_or_reparse(path):
            total += path.stat().st_size
    return total


def _bench(command: str, started: float, text: str, records: int, sqlite_bytes: int) -> dict:
    return {
        "command": command,
        "records": records,
        "chars": len(text),
        "token_estimate": len(text) // 4,
        "budget_chars": None,
        "budget_exceeded": False,
        "latency_ms": int((time.perf_counter() - started) * 1000),
        "sqlite_bytes": sqlite_bytes,
    }


def _probe_fts5() -> None:
    connection = sqlite3.connect(":memory:")
    try:
        assert_fts5(connection)
    finally:
        connection.close()
