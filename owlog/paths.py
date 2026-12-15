"""Directories Owlog owns under the home root."""

from __future__ import annotations

from pathlib import Path

from owlog.security import require_project_id


def config_file(home: Path) -> Path:
    return home / "owlog.json"


def audit_file(home: Path) -> Path:
    return home / "audit.jsonl"


def bench_file(home: Path) -> Path:
    return home / "bench.jsonl"


def context_file(home: Path) -> Path:
    return home / "context.jsonl"


def sessions_root(home: Path) -> Path:
    return home / "sessions"


def session_file(home: Path, session_id: str) -> Path:
    return sessions_root(home) / f"{session_id}.json"


def global_memory(home: Path) -> Path:
    return home / "memory"


def global_db(home: Path) -> Path:
    return home / "global.sqlite"


def projects_root(home: Path) -> Path:
    return home / "projects"


def project_home(home: Path, project_id: str) -> Path:
    require_project_id(project_id)
    return projects_root(home) / project_id


def project_memory(home: Path, project_id: str) -> Path:
    return project_home(home, project_id) / "memory"


def project_db(home: Path, project_id: str) -> Path:
    return project_home(home, project_id) / "index.sqlite"


def registration_file(home: Path, project_id: str) -> Path:
    return project_home(home, project_id) / "project.json"


def pointer_dir(project: Path) -> Path:
    return project / ".owlog"


def pointer_file(project: Path) -> Path:
    return pointer_dir(project) / "project.json"


def checkpoint_dir(home: Path, project_id: str) -> Path:
    return project_home(home, project_id) / "checkpoints"


def hook_rollback_file(home: Path, project_id: str, agent: str) -> Path:
    return project_home(home, project_id) / "hook-rollback" / f"{agent}.json"
