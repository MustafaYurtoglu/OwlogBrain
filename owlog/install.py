"""Project-local skill installation. Discovery is not approval.

No command in this module runs downloaded content, clones a repository,
or writes global agent configuration. Project-side writes (install, rollback,
remove) operate under the project directory's permissions and require a
trusted project directory; Owlog does not claim TOCTOU protection against
concurrent hostile co-writers inside a shared project directory.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import signal
import time
from datetime import datetime, timezone
from pathlib import Path

from owlog.atomic import atomic_write
from owlog.audit import append as audit_append
from owlog.discover import (
    FetchState,
    RawSkill,
    _front_value,
    _get_json,
    _inspect,
    _is_sha,
    _raw_text,
    _safe_relative,
    urllib_transport,
)
from owlog.errors import Exit, OwlogError
from owlog.identity import path_project_id
from owlog.lock import exclusive
from owlog.paths import audit_file
from owlog.platform_compat import (
    IS_WINDOWS,
    is_link_or_reparse,
    open_nofollow_flags,
    path_is_within_or_equal,
    same_canonical_path,
    set_fd_mode,
    set_path_mode,
    windows_global_agent_paths,
    write_all,
)
from owlog.security import (
    ensure_dir,
    ensure_memory_home,
    memory_creation_owner,
    open_verified_read,
    refuse_symlinks_under_home,
    resolve_directory,
    verify_memory_home,
    verify_memory_path,
    verify_open_file_fd,
)
from owlog.stack import detect

DESTINATIONS = {
    "codex": ".agents/skills",
    "claude": ".claude/skills",
    "grok": ".grok/skills",
    "antigravity": ".agents/skills",
    "gemini": ".gemini/skills",
}
SHARED_DESTINATIONS: dict[str, tuple[str, ...]] = {
    ".agents/skills": ("codex", "antigravity"),
}
MAX_FILES = 20
MAX_FILE_BYTES = 65_536
MAX_TOTAL_BYTES = 262_144
MAX_DEPTH = 4
MAX_REQUESTS = 12
MAX_SECONDS = 30
_PERMISSIVE = frozenset(
    {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "0BSD", "Unlicense", "Zlib"}
)
_RESTRICTIVE = frozenset(
    {
        "GPL-2.0-only",
        "GPL-3.0-only",
        "GPL-3.0",
        "AGPL-3.0-only",
        "AGPL-3.0",
        "LGPL-3.0",
        "SSPL-1.0",
        "BUSL-1.1",
        "EUPL-1.2",
    }
)
_LICENSE_NAMES = frozenset({"LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING", "COPYING.md"})
_EXTRA_NAMES = _LICENSE_NAMES | frozenset({"NOTICE", "NOTICE.md", "AUTHORS", "AUTHORS.md"})
_NAME = re.compile(r"^[a-z0-9]([a-z0-9-]{0,62}[a-z0-9])?$")
_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_ACTIVE = re.compile(r"(?i)(<script\b|javascript:|<\?php)")
_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
_HREF = re.compile(r"(?i)(?:href|src)\s*=\s*[\"']([^\"']+)[\"']")
_EXPLICIT = "explicit"
_BLOB_MODES = frozenset({"100644", "100755"})


@contextlib.contextmanager
def _defer_sigterm():
    """Defer POSIX SIGTERM during a short local atomic commit so cancellation cannot tear files."""
    if IS_WINDOWS or not hasattr(signal, "SIGTERM"):
        yield
        return
    received = False
    try:
        previous = signal.getsignal(signal.SIGTERM)
    except ValueError:
        # Not on the main thread; skip signal registration.
        yield
        return

    def _on_term(_signum, _frame):
        nonlocal received
        received = True

    try:
        signal.signal(signal.SIGTERM, _on_term)
    except (OSError, ValueError):
        yield
        return
    try:
        yield
    finally:
        try:
            signal.signal(signal.SIGTERM, previous)
        except (OSError, ValueError):
            pass
        if received:
            raise SystemExit(143)


def quarantine(
    home: Path,
    project: Path,
    *,
    repository: str,
    commit_sha: str,
    skill_path: str,
    transport=None,
    resolver=None,
) -> dict:
    """Download one pinned skill directory into the private quarantine."""
    root = _project(project)
    _separate_home(root, home)
    owner, repo = _repository(repository)
    if not _is_sha(commit_sha):
        raise OwlogError(Exit.USAGE, "Commit SHA must be 40 hexadecimal characters.")
    if not _safe_skill_path(skill_path) or Path(skill_path).name != "SKILL.md":
        raise OwlogError(Exit.PATH, "Skill path must be a relative SKILL.md path.")
    state = FetchState(limit=MAX_REQUESTS, deadline=time.monotonic() + MAX_SECONDS)
    transport = transport or urllib_transport
    revision = _get_json(
        f"https://api.github.com/repos/{owner}/{repo}/git/commits/{commit_sha}",
        transport,
        state,
        resolver,
    )
    if not isinstance(revision, dict):
        _fail(state, "The pinned commit could not be read.")
    if revision.get("sha") != commit_sha:
        raise OwlogError(Exit.PATH, "The pinned commit SHA does not match the source.")
    tree_info = revision.get("tree")
    tree_sha = tree_info.get("sha") if isinstance(tree_info, dict) else None
    if not _is_sha(tree_sha):
        raise OwlogError(Exit.PATH, "The commit did not include a tree SHA.")
    listing = _get_json(
        f"https://api.github.com/repos/{owner}/{repo}/git/trees/{tree_sha}?recursive=1",
        transport,
        state,
        resolver,
    )
    if not isinstance(listing, dict) or not isinstance(listing.get("tree"), list):
        _fail(state, "The pinned tree could not be read.")
    if listing.get("truncated") is True:
        raise OwlogError(Exit.PATH, "Refusing a truncated tree.")
    folder = _folder(skill_path)
    if not folder:
        _assert_bounded_root(listing["tree"], skill_path)
    selected = _select(listing["tree"], skill_path)
    chosen = {item["path"] for item in selected}
    extras = [item for item in _root_extra(listing["tree"], folder) if item[0] not in chosen]
    files: list[dict] = []
    total = 0
    for entry in selected:
        text, total = _take(owner, repo, commit_sha, entry["path"], transport, state, resolver, total)
        files.append({"path": entry["path"], "text": text, "executable": entry["executable"]})
    extra_files: list[tuple[str, str, bool]] = []
    for path, executable in extras:
        text, total = _take(owner, repo, commit_sha, path, transport, state, resolver, total)
        extra_files.append((Path(path).name, text, executable))
    if len(files) + len(extra_files) > MAX_FILES:
        raise OwlogError(Exit.PATH, "Refusing a skill with too many files.")
    license_text = next((text for name, text, _flag in extra_files if name in _LICENSE_NAMES), None)
    if license_text is None:
        for item in files:
            if Path(item["path"]).name in _LICENSE_NAMES:
                license_text = item["text"]
                break
    project_id = path_project_id(root)
    with _defer_sigterm():
        with exclusive(home):
            staged = _stage(
                home,
                project_id,
                owner,
                repo,
                commit_sha,
                skill_path,
                files,
                extra_files,
                license_text,
                tree_sha,
            )
            staged["requests"] = state.requests
            _audit(
                home,
                "skills-quarantine",
                project_id,
                staged["digest"],
                f"{owner}/{repo} {skill_path}",
                [skill_path],
            )
    return staged


def preview(home: Path, project: Path, *, digest: str, agent: str = "") -> dict:
    """Read a quarantine and the project. Write nothing in the project."""
    root = _project(project)
    manifest = _load_manifest(home, path_project_id(root), digest)
    before = _snapshot(root)
    existing_by_agent = {
        name: _existing(root / relative / manifest["name"]) for name, relative in DESTINATIONS.items()
    }
    selected = agent if agent in DESTINATIONS else ""
    existing = existing_by_agent.get(selected, [])
    report = _view(root, manifest, existing, "preview", existing_by_agent)
    report["target_agent"] = agent or "unspecified"
    if selected:
        report["target_destination"] = f"{DESTINATIONS[selected]}/{manifest['name']}"
    if _snapshot(root) != before:
        raise OwlogError(Exit.PATH, "Preview changed the project.")
    return report


@memory_creation_owner()
def approve(home: Path, project: Path, *, digest: str, agent: str, decision: str = "") -> dict:
    """Record one explicit decision. A preview or a recommendation is not approval."""
    root = _project(project)
    manifest = _load_manifest(home, path_project_id(root), digest)
    if decision != _EXPLICIT:
        raise OwlogError(
            Exit.USAGE,
            "Approval requires decision=explicit for this digest and agent. "
            "A preview, a recommendation, or yes is not a decision.",
        )
    if agent not in DESTINATIONS:
        raise OwlogError(
            Exit.USAGE,
            "Approval requires an explicit target agent: codex, claude, grok, antigravity, or gemini.",
        )
    if manifest["install_allowed"] is not True:
        raise OwlogError(Exit.PATH, "This candidate is not on the automatic installation path.")
    if manifest["agent"] not in {agent, ""}:
        raise OwlogError(Exit.PATH, "Approval agent does not match the quarantined candidate.")
    record = {
        "decision": _EXPLICIT,
        "project_id": manifest["project_id"],
        "agent": agent,
        "repository": manifest["repository"],
        "commit_sha": manifest["commit_sha"],
        "tree_sha": manifest["tree_sha"],
        "skill_path": manifest["skill_path"],
        "name": manifest["name"],
        "digest": manifest["digest"],
        "description_sha256": manifest["description_sha256"],
        "license_name": manifest["license_name"],
        "license_status": manifest["license_status"],
        "security": manifest["security"],
        "findings": list(manifest["findings"]),
        "self_contained": manifest["self_contained"],
        "destination": f"{DESTINATIONS[agent]}/{manifest['name']}",
        "approved_at": _now(),
    }
    path = _approval_path(home, manifest["project_id"], manifest["digest"], agent)
    verify_memory_path(home, path)
    ensure_dir(path.parent)
    _write_new(path, json.dumps(record, indent=2, sort_keys=True).encode("utf-8"), verify_home=home)
    ensure_dir(home)
    audit_append(
        home,
        command="skills-approve",
        project_id=manifest["project_id"],
        record_id=manifest["digest"],
        title=f"{agent} {manifest['repository']} {manifest['skill_path']}"[:180],
        paths=[record["destination"]],
        exit_code=0,
        actor="user",
    )
    record["audit"] = "skills-approve"
    record["same_user_forge"] = (
        "Another process running as this operating-system user can write the audit log "
        "and the approval file. The record is not a signature."
    )
    return record


def install(home: Path, project: Path, *, digest: str, agent: str) -> dict:
    """Copy an approved quarantine into the project. Re-check the digest first."""
    if agent not in DESTINATIONS:
        raise OwlogError(
            Exit.USAGE,
            "Install requires an explicit target agent: codex, claude, grok, antigravity, or gemini.",
        )
    root = _project(project)
    with exclusive(home):
        manifest = _revalidate(home, root, digest, agent)
        destination = root / manifest["approval"]["destination"]
        _inside(root, destination)
        _clear_staging(root, manifest)
        inventory = _read_inventory(home, manifest["project_id"])
        managed = _managed_entry(inventory, manifest["approval"]["destination"])
        if managed is not None:
            owners = _entry_owners(managed)
            other_owners = [owner for owner in owners if owner != agent]
            if managed.get("digest") == digest:
                if not destination.exists() or not _matches_entry(destination, managed):
                    raise OwlogError(Exit.PATH, "Installed files changed. Rollback was not attempted.")
                updated_owners = owners if agent in owners else [*owners, agent]
                if updated_owners != owners or managed.get("owners") != updated_owners:
                    updated_entry = {**managed, "owners": updated_owners}
                    inventory = [item for item in inventory if item["destination"] != updated_entry["destination"]]
                    inventory.append(updated_entry)
                    _write_inventory(home, manifest["project_id"], inventory)
                action = "shared" if agent not in owners else "unchanged"
                _audit(
                    home,
                    "skills-install",
                    manifest["project_id"],
                    digest,
                    f"{managed['destination']} ({action}:{agent})",
                    [managed["destination"]],
                )
                return {
                    "action": action,
                    "digest": digest,
                    "destination": managed["destination"],
                    "owners": updated_owners,
                    "verified": True,
                }
            if other_owners:
                raise OwlogError(
                    Exit.PATH,
                    "Shared destination is managed at a different digest for other agent(s): "
                    + ", ".join(other_owners)
                    + ". Detach or remove other owners before replacing.",
                )
        if destination.exists():
            if managed is None:
                raise OwlogError(Exit.PATH, "Refusing to overwrite an unmanaged skill directory.")
            if not _matches_entry(destination, managed):
                raise OwlogError(Exit.PATH, "Installed files changed. Rollback was not attempted.")
            _archive_previous(home, manifest["project_id"], managed, destination)
        staging = destination.parent / f".owlog-staging-{digest[:12]}"
        _copy_tree(home, manifest, staging)
        if destination.exists():
            backup = destination.parent / f".owlog-previous-{digest[:12]}"
            if backup.exists():
                raise OwlogError(Exit.PATH, "A previous install backup is still present.")
            destination.rename(backup)
        else:
            backup = None
        staging.rename(destination)
        if backup is not None:
            _remove_tree(backup)
        entry = _entry_from(manifest, agent, managed)
        inventory = [item for item in inventory if item["destination"] != entry["destination"]]
        inventory.append(entry)
        _write_inventory(home, manifest["project_id"], inventory)
        for item in entry["files"]:
            _chmod_file(destination / item["path"])
        installed = {
            "action": "installed",
            "digest": digest,
            "destination": entry["destination"],
            "owners": list(entry["owners"]),
            "verified": _matches_entry(destination, entry),
        }
        _audit(home, "skills-install", manifest["project_id"], digest, entry["destination"], [entry["destination"]])
        return installed


def list_installed(home: Path, project: Path) -> dict:
    root = _project(project)
    return {
        "project_id": path_project_id(root),
        "skills": _read_inventory(home, path_project_id(root)),
        "note": "Only Owlog-managed skills are listed. Unmanaged directories are not claimed.",
    }


def verify(home: Path, project: Path) -> dict:
    root = _project(project)
    project_id = path_project_id(root)
    rows = []
    for entry in _read_inventory(home, project_id):
        destination = root / entry["destination"]
        try:
            _inside(root, destination)
        except OwlogError:
            ok = False
        else:
            ok = _matches_entry(destination, entry)
        rows.append({"destination": entry["destination"], "digest": entry["digest"], "match": ok})
    return {"action": "verify", "results": rows}


def rollback(home: Path, project: Path, *, destination: str) -> dict:
    root = _project(project)
    with exclusive(home):
        project_id = path_project_id(root)
        inventory = _read_inventory(home, project_id)
        entry = _managed_entry(inventory, destination)
        if entry is None:
            raise OwlogError(Exit.PATH, "That destination is not an Owlog-managed skill.")
        owners = _entry_owners(entry)
        if len(owners) > 1:
            raise OwlogError(
                Exit.USAGE,
                f"Shared skill destination is owned by multiple agents ({', '.join(owners)}). "
                "Detach other owners with skills remove --agent before rolling back.",
            )
        current = root / destination
        _inside(root, current)
        if current.exists() and not _matches_entry(current, entry):
            raise OwlogError(Exit.PATH, "Installed files changed. They were left in place.")
        previous = entry.get("previous_digest")
        current_digest = entry.get("digest") or ""
        if previous:
            archived = _revision_dir(home, project_id, previous)
            manifest_path = archived / "manifest.json"
            refuse_symlinks_under_home(home, manifest_path)
            try:
                archived_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                files = archived_manifest["files"]
                restored_entry = archived_manifest["entry"]
                if (restored_entry["digest"] != previous or restored_entry["destination"] != destination
                        or restored_entry["files"] != files or not files):
                    raise ValueError("Invalid revision manifest")
                for item in files:
                    if not _safe_relative(item["path"]):
                        raise ValueError("Invalid revision path")
                    refuse_symlinks_under_home(home, archived / item["path"])
                _rehash(archived, files)
            except (OSError, TypeError, KeyError, ValueError) as exc:
                raise OwlogError(Exit.PATH, "Archived skill revision is unreadable.") from exc
            if _entry_owners(restored_entry) != owners:
                raise OwlogError(
                    Exit.PATH,
                    "Archived skill revision belonged to a different agent owner and cannot be restored automatically.",
                )
            if current.exists():
                _remove_tree(current)
            _restore(archived, current, files)
            entry = restored_entry
        else:
            if current.exists():
                _remove_tree(current)
            entry = None
        inventory = [item for item in inventory if item["destination"] != destination]
        if entry is not None:
            inventory.append(entry)
        _write_inventory(home, project_id, inventory)
        _audit(home, "skills-rollback", project_id, previous or current_digest, destination, [destination])
        return {"action": "rolled-back", "destination": destination, "restored": previous or ""}


def remove(home: Path, project: Path, *, destination: str, agent: str = "") -> dict:
    root = _project(project)
    with exclusive(home):
        project_id = path_project_id(root)
        inventory = _read_inventory(home, project_id)
        entry = _managed_entry(inventory, destination)
        if entry is None:
            raise OwlogError(Exit.PATH, "Refusing to remove a directory Owlog does not manage.")
        owners = _entry_owners(entry)
        if agent:
            if agent not in DESTINATIONS:
                raise OwlogError(
                    Exit.USAGE,
                    "Remove agent must be codex, claude, grok, antigravity, or gemini.",
                )
            if agent not in owners:
                raise OwlogError(
                    Exit.USAGE,
                    f"Agent '{agent}' does not own {destination} (owners: {', '.join(owners) or 'none'}).",
                )
        elif len(owners) > 1:
            raise OwlogError(
                Exit.USAGE,
                f"Shared skill destination is owned by multiple agents ({', '.join(owners)}). "
                "Pass --agent <agent> to detach one owner without affecting the other.",
            )
        current = root / destination
        _inside(root, current)
        if current.exists() and not _matches_entry(current, entry):
            raise OwlogError(Exit.PATH, "Installed files changed. They were left in place.")
        remaining = [owner for owner in owners if owner != agent] if agent else []
        if remaining:
            updated_entry = {**entry, "agent": remaining[0], "owners": remaining}
            inventory = [item for item in inventory if item["destination"] != destination]
            inventory.append(updated_entry)
            _write_inventory(home, project_id, inventory)
            _audit(
                home,
                "skills-remove",
                project_id,
                entry["digest"],
                f"{destination} (detached:{agent})",
                [destination],
            )
            return {
                "action": "detached",
                "destination": destination,
                "removed_agent": agent,
                "remaining_owners": remaining,
            }
        if current.exists():
            _remove_tree(current)
        inventory = [item for item in inventory if item["destination"] != destination]
        _write_inventory(home, project_id, inventory)
        _audit(home, "skills-remove", project_id, entry["digest"], destination, [destination])
        result = {"action": "removed", "destination": destination}
        if agent:
            result["removed_agent"] = agent
        return result


def render(report: dict, *, as_json: bool) -> str:
    if as_json:
        return json.dumps(report, indent=2, sort_keys=False) + "\n"
    lines = [f"{key}: {value}" for key, value in report.items() if not isinstance(value, (dict, list))]
    for key, value in report.items():
        if isinstance(value, list):
            lines.append(f"{key}:")
            for item in value:
                lines.append(f"  - {item}")
        elif isinstance(value, dict):
            lines.append(f"{key}:")
            for inner, inner_value in value.items():
                lines.append(f"  {inner}: {inner_value}")
    return "\n".join(lines) + "\n"


def _project(project: Path) -> Path:
    root, linked = resolve_directory(project)
    if linked:
        raise OwlogError(Exit.PATH, "Refusing a symlinked project directory.")
    detect(root)
    return root


def _separate_home(root: Path, home: Path) -> None:
    candidate = home if home.is_absolute() else Path.cwd() / home
    try:
        candidate.resolve().relative_to(root.resolve())
    except ValueError:
        return
    raise OwlogError(Exit.PATH, "OWLOG_HOME must not sit inside the project.")


def _fail(state: FetchState, fallback: str) -> None:
    detail = state.errors[-1] if state.errors else fallback
    if state.stopped:
        detail = f"{state.stopped}: {detail}"
    raise OwlogError(Exit.PATH, detail)


def _take(owner, repo, commit_sha, path, transport, state, resolver, total: int) -> tuple[str, int]:
    text = _raw_text(owner, repo, commit_sha, path, transport, state, resolver)
    if text is None:
        _fail(state, "A pinned file could not be read.")
    blob = text.encode("utf-8")
    if len(blob) > MAX_FILE_BYTES:
        raise OwlogError(Exit.PATH, "A skill file exceeds the size cap.")
    total += len(blob)
    if total > MAX_TOTAL_BYTES:
        raise OwlogError(Exit.PATH, "The skill exceeds the total size cap.")
    return text, total


def _repository(value: str) -> tuple[str, str]:
    parts = value.split("/")
    if len(parts) != 2 or not all(part and ".." not in part for part in parts):
        raise OwlogError(Exit.USAGE, "Repository must be owner/name.")
    return parts[0], parts[1]


def _select(tree: list, skill_path: str) -> list[dict]:
    folder = _folder(skill_path)
    prefix = f"{folder}/" if folder else ""
    found = []
    seen: set[str] = set()
    saw_skill = False
    for entry in tree:
        if not isinstance(entry, dict):
            continue
        path = entry.get("path")
        if not isinstance(path, str):
            continue
        if folder and path != skill_path and not path.startswith(prefix):
            continue
        if not folder and path != skill_path and Path(path).parent.as_posix() not in {".", ""}:
            if not path.startswith("scripts/"):
                continue
        if not _safe_skill_path(path):
            raise OwlogError(Exit.PATH, "Refusing an unsafe path in the pinned tree.")
        folded = path.casefold()
        if folded in seen:
            raise OwlogError(Exit.PATH, "Refusing a case-insensitive path collision.")
        seen.add(folded)
        if len(Path(path).parts) > MAX_DEPTH:
            raise OwlogError(Exit.PATH, "Refusing a skill path that is too deep.")
        kind = entry.get("type")
        mode = entry.get("mode")
        if kind == "tree" or mode == "040000":
            continue
        if kind in {"symlink", "commit"} or mode in {"120000", "160000"}:
            raise OwlogError(Exit.PATH, "Refusing a symlink or special file in the skill.")
        if kind != "blob":
            raise OwlogError(Exit.PATH, "Refusing a symlink or special file in the skill.")
        if mode not in _BLOB_MODES:
            raise OwlogError(Exit.PATH, "Refusing a Git blob mode that is not 100644 or 100755.")
        executable = mode == "100755"
        if executable or _is_script(path):
            found.append({"path": path, "executable": True})
        else:
            found.append({"path": path, "executable": False})
        if path == skill_path:
            saw_skill = True
        if len(found) > MAX_FILES:
            raise OwlogError(Exit.PATH, "Refusing a skill with too many files.")
    if not saw_skill:
        raise OwlogError(Exit.PATH, "The pinned revision does not contain that SKILL.md.")
    return found


def _is_script(path: str) -> bool:
    parts = Path(path).parts
    return "scripts" in parts or Path(path).suffix in {".py", ".sh", ".bash", ".js"}


def _root_extra(tree: list, folder: str) -> list[tuple[str, bool]]:
    found = []
    for entry in tree:
        if not isinstance(entry, dict) or entry.get("type") != "blob":
            continue
        path = entry.get("path")
        if not isinstance(path, str) or not _safe_skill_path(path):
            continue
        if Path(path).name not in _EXTRA_NAMES:
            continue
        parent = Path(path).parent.as_posix()
        if parent not in {".", ""} and parent != folder:
            continue
        mode = entry.get("mode")
        if mode not in _BLOB_MODES:
            raise OwlogError(Exit.PATH, "Refusing a Git blob mode that is not 100644 or 100755.")
        found.append((path, mode == "100755"))
        if len(found) >= 4:
            break
    return found


def _assert_bounded_root(tree: list, skill_path: str) -> None:
    """A root SKILL.md has no skill directory. Do not slice a whole repository."""
    for entry in tree:
        if not isinstance(entry, dict) or entry.get("type") != "blob":
            continue
        path = entry.get("path")
        if not isinstance(path, str) or path == skill_path:
            continue
        parent = Path(path).parent.as_posix()
        name = Path(path).name
        if parent not in {".", ""}:
            raise OwlogError(
                Exit.PATH,
                "Refusing a repository-root skill that shares its repository with other directories.",
            )
        if name in _EXTRA_NAMES or name.casefold().endswith(".md"):
            if not _safe_skill_path(path):
                raise OwlogError(Exit.PATH, "Refusing an unsafe path in the pinned tree.")
            continue
        raise OwlogError(
            Exit.PATH,
            "Refusing a repository-root skill that is not limited to documentation and license files.",
        )


def _safe_skill_path(path: str) -> bool:
    if not _safe_relative(path):
        return False
    return all(_SEGMENT.fullmatch(part) for part in Path(path).parts)


def _folder(skill_path: str) -> str:
    folder = Path(skill_path).parent.as_posix()
    return "" if folder == "." else folder


@memory_creation_owner()
def _stage(home, project_id, owner, repo, commit_sha, skill_path, files, extra_files, license_text, tree_sha) -> dict:
    skill_file = next(item for item in files if item["path"] == skill_path)
    name = _skill_name(skill_file["text"], skill_path)
    relative_files = []
    texts = []
    for item in files:
        relative = Path(item["path"]).relative_to(Path(skill_path).parent).as_posix()
        if relative == ".":
            relative = "SKILL.md"
        digest = hashlib.sha256(item["text"].encode("utf-8")).hexdigest()
        relative_files.append(
            {
                "path": relative,
                "sha256": digest,
                "bytes": len(item["text"].encode("utf-8")),
                "executable": bool(item["executable"]),
            }
        )
        texts.append(item["text"])
    blobs = list(
        zip(
            (item["path"] for item in relative_files),
            (item["text"].encode("utf-8") for item in files),
            strict=True,
        )
    )
    for extra_name, extra_text, extra_executable in extra_files:
        if any(path.casefold() == extra_name.casefold() for path, _blob in blobs):
            raise OwlogError(Exit.PATH, "Refusing a case-insensitive path collision.")
        encoded = extra_text.encode("utf-8")
        relative_files.append(
            {
                "path": extra_name,
                "sha256": hashlib.sha256(encoded).hexdigest(),
                "bytes": len(encoded),
                "executable": bool(extra_executable),
            }
        )
        blobs.append((extra_name, encoded))
        texts.append(extra_text)
    assessed = _assess(name, owner, repo, commit_sha, license_text, relative_files, texts)
    digest = _manifest_digest(relative_files)
    description = _front_value(skill_file["text"], "description") or ""
    payload = {
        "project_id": project_id,
        "repository": f"{owner}/{repo}",
        "commit_sha": commit_sha,
        "tree_sha": tree_sha,
        "skill_path": skill_path,
        "name": name,
        "digest": digest,
        "description_sha256": hashlib.sha256(description.encode("utf-8")).hexdigest(),
        "files": relative_files,
        "license_name": assessed["license_name"],
        "license_status": assessed["license_status"],
        "security": assessed["security"],
        "findings": assessed["findings"],
        "self_contained": assessed["self_contained"],
        "install_allowed": assessed["install_allowed"],
        "agent": "",
        "legal": "not a legal determination",
        "inspection": "static text scan, not a safety guarantee",
    }
    directory = _quarantine_dir(home, project_id, digest)
    ensure_memory_home(home)
    verify_memory_path(home, directory)
    if directory.exists():
        raise OwlogError(Exit.PATH, "That digest is already quarantined.")
    partial = directory.with_name(f".partial-{digest[:16]}")
    verify_memory_path(home, partial)
    if partial.exists():
        if is_link_or_reparse(partial):
            raise OwlogError(Exit.PATH, "Refusing a symlinked quarantine staging directory.")
        _remove_tree(partial)
    try:
        ensure_dir(partial)
        for relative, blob in blobs:
            target = partial / relative
            _refuse_escape(partial, target)
            ensure_dir(target.parent)
            _write_new(target, blob)
            if target.stat().st_nlink > 1:
                raise OwlogError(Exit.PATH, "Refusing a hard link in the quarantine.")
        _write_new(partial / "manifest.json", json.dumps(payload, indent=2, sort_keys=True).encode("utf-8"))
        set_path_mode(partial, 0o700)
        partial.rename(directory)
    except BaseException:
        if partial.exists() and not is_link_or_reparse(partial):
            _remove_tree(partial)
        raise
    return {key: value for key, value in payload.items() if key != "files"} | {
        "file_count": len(payload["files"]),
        "action": "quarantined",
    }


_LICENSE_MARKERS = (
    ("mit license", "MIT"),
    ("apache license", "Apache-2.0"),
    ("gnu affero", "AGPL-3.0"),
    ("gnu lesser general public license", "LGPL-3.0"),
    ("gnu general public license", "GPL-3.0"),
)


def _license_names(text: str) -> list[str]:
    """Every recognized heading. One document can name more than one license."""
    folded = text.casefold()
    found = []
    for needle, name in _LICENSE_MARKERS:
        if needle in folded and name not in found:
            found.append(name)
    return found


def _licenses(license_text: str | None, body: str) -> tuple[str, str]:
    names: list[str] = []
    for name in _license_names(license_text or "") + _license_names(body):
        if name not in names:
            names.append(name)
    if not names:
        return "missing", "missing"
    if len(names) >= 2:
        return " ".join(names), "conflicting"
    name = names[0]
    if name in _PERMISSIVE:
        return name, "known-permissive"
    if name in _RESTRICTIVE:
        return name, "potentially-restrictive"
    return name, "unknown"


def _skill_name(text: str, skill_path: str) -> str:
    from owlog.discover import _front_value

    value = _front_value(text, "name") or Path(skill_path).parent.name or "skill"
    folded = value.strip().casefold().replace(" ", "-")
    if not _NAME.fullmatch(folded):
        raise OwlogError(Exit.PATH, "The skill name is not a safe directory name.")
    return folded


def _manifest_digest(files: list[dict]) -> str:
    lines = []
    for item in sorted(files, key=lambda item: item["path"]):
        flag = "1" if item.get("executable") else "0"
        lines.append(f"{item['path']}\0{item['sha256']}\0{flag}")
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def _assess(name, owner, repo, commit_sha, license_text, relative_files, texts) -> dict:
    """Recompute the automatic-path decision from bytes, names, and modes."""
    problems = []
    for item, text in zip(relative_files, texts, strict=True):
        problem = _file_problem(item["path"], bool(item.get("executable")), text)
        if problem:
            problems.append(f"{item['path']}:{problem}")
    joined = "\n".join(texts)
    license_name, license_status = _licenses(license_text, joined)
    script_names = tuple(
        item["path"]
        for item in relative_files
        if item.get("executable") or not _allowed_documentation(item["path"])
    )
    findings, security = _inspect(
        RawSkill(
            name=name,
            description="",
            source_url=f"https://github.com/{owner}/{repo}",
            owner=owner,
            official="community",
            updated=None,
            stars=None,
            agents=(),
            technologies=(),
            license_spdx=None,
            license_text=license_text,
            commit=commit_sha,
            skill_text=joined[:32_768],
            support_chars=0,
            script_bytes=0,
            script_names=script_names,
            origin="quarantine",
        )
    )
    findings = list(findings)
    outside = _outside_refs(
        list(zip((item["path"] for item in relative_files), texts, strict=True)),
        {item["path"] for item in relative_files},
    )
    self_contained = not outside
    if problems and "unsupported-file" not in findings:
        findings.append("unsupported-file")
    if not self_contained and "external-reference" not in findings:
        findings.append("external-reference")
    install_allowed = (
        security == "no-known-blocker"
        and not problems
        and self_contained
        and license_status == "known-permissive"
    )
    return {
        "license_name": license_name,
        "license_status": license_status,
        "security": security,
        "findings": findings,
        "self_contained": self_contained,
        "install_allowed": install_allowed,
    }


def _allowed_documentation(path: str) -> bool:
    name = Path(path).name
    return name == "SKILL.md" or name in _EXTRA_NAMES or name.casefold().endswith(".md")


def _file_problem(path: str, executable: bool, text: str) -> str | None:
    if executable:
        return "executable-permission"
    if "\0" in text:
        return "binary-content"
    stripped = text.lstrip("\ufeff")
    if stripped.startswith("#!"):
        return "executable-content"
    if not _allowed_documentation(path):
        return "unsupported-file-type"
    if _ACTIVE.search(text):
        return "active-content"
    return None


def _front_key_present(text: str, key: str) -> bool:
    if not text.startswith("---"):
        return False
    for line in text.splitlines()[1:40]:
        if line.strip() == "---":
            break
        if line.startswith(f"{key}:"):
            return True
    return False


def _outside_target(target: str, names: set[str]) -> str | None:
    target = target.split("#", 1)[0].strip()
    if not target or target.startswith("#"):
        return None
    if "://" in target or target.startswith("mailto:"):
        return None
    if target.startswith(("/", "\\")) or ".." in Path(target).parts:
        return target
    relative = target[2:] if target.startswith("./") else target
    if relative not in names:
        return relative
    return None


def _outside_refs(documents: list[tuple[str, str]], names: set[str]) -> list[str]:
    """Flag structured dependencies and links that leave the skill directory."""
    found = []
    for path, text in documents:
        if Path(path).name == "SKILL.md":
            for key in ("allowed-tools", "dependencies", "requires"):
                if _front_key_present(text, key):
                    found.append(key)
        for pattern in (_LINK, _HREF):
            for match in pattern.finditer(text):
                target = _outside_target(match.group(1), names)
                if target:
                    found.append(target)
    return found


def _quarantine_dir(home: Path, project_id: str, digest: str) -> Path:
    return home / "quarantine" / project_id / digest


def _load_manifest(home: Path, project_id: str, digest: str) -> dict:
    if not _SHA256.fullmatch(digest):
        raise OwlogError(Exit.USAGE, "Digest must be a SHA-256 hex string.")
    path = _quarantine_dir(home, project_id, digest) / "manifest.json"
    if is_link_or_reparse(path) or not path.is_file():
        raise OwlogError(Exit.PATH, "No quarantine exists for that digest and project.")
    verify_memory_path(home, path)
    verify_memory_home(path.parent)
    with open_verified_read(home, path) as stream:
        payload = json.loads(stream.read().decode("utf-8"))
    if payload.get("digest") != digest or payload.get("project_id") != project_id:
        raise OwlogError(Exit.PATH, "Quarantine manifest does not match the requested digest.")
    directory = path.parent
    _rehash(directory, payload["files"])
    if _manifest_digest(payload["files"]) != digest:
        raise OwlogError(Exit.PATH, "Quarantine digest mismatch.")
    texts = [(directory / item["path"]).read_text(encoding="utf-8") for item in payload["files"]]
    skill_text = (directory / "SKILL.md").read_text(encoding="utf-8")
    description = _front_value(skill_text, "description") or ""
    if payload.get("description_sha256") != hashlib.sha256(description.encode("utf-8")).hexdigest():
        raise OwlogError(Exit.PATH, "The skill description no longer matches the approved bytes.")
    owner, repo = payload["repository"].split("/", 1)
    license_text = next(
        (
            text
            for item, text in zip(payload["files"], texts, strict=True)
            if Path(item["path"]).name in _LICENSE_NAMES
        ),
        None,
    )
    payload.update(
        _assess(
            _skill_name(skill_text, payload["skill_path"]),
            owner,
            repo,
            payload["commit_sha"],
            license_text,
            payload["files"],
            texts,
        )
    )
    return payload


def _rehash(directory: Path, files: list[dict]) -> None:
    for item in files:
        path = directory / item["path"]
        if is_link_or_reparse(path) or not path.is_file():
            raise OwlogError(Exit.PATH, "Quarantine file is missing.")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != item["sha256"]:
            raise OwlogError(Exit.PATH, "Quarantine digest mismatch.")


def _revalidate(home: Path, root: Path, digest: str, agent: str) -> dict:
    manifest = _load_manifest(home, path_project_id(root), digest)
    if agent not in DESTINATIONS:
        raise OwlogError(
            Exit.USAGE,
            "Install requires an explicit target agent: codex, claude, grok, antigravity, or gemini.",
        )
    if manifest["install_allowed"] is not True:
        raise OwlogError(Exit.PATH, "This candidate is not on the automatic installation path.")
    approval = _read_approval(home, manifest["project_id"], digest, agent)
    if approval.get("decision") != _EXPLICIT:
        raise OwlogError(Exit.PATH, "Approval was not an explicit decision for this digest and agent.")
    expected = {
        "project_id": manifest["project_id"],
        "agent": agent,
        "repository": manifest["repository"],
        "commit_sha": manifest["commit_sha"],
        "tree_sha": manifest["tree_sha"],
        "skill_path": manifest["skill_path"],
        "name": manifest["name"],
        "digest": digest,
        "description_sha256": manifest["description_sha256"],
        "license_name": manifest["license_name"],
        "license_status": manifest["license_status"],
        "security": manifest["security"],
        "self_contained": manifest["self_contained"],
        "destination": f"{DESTINATIONS[agent]}/{manifest['name']}",
    }
    for key, value in expected.items():
        if approval.get(key) != value:
            raise OwlogError(Exit.PATH, "Approval does not match the quarantined candidate.")
    if list(approval.get("findings") or []) != list(manifest["findings"]):
        raise OwlogError(Exit.PATH, "Approval does not match the quarantined security findings.")
    if not _audit_has(home, manifest["project_id"], digest):
        raise OwlogError(Exit.PATH, "No matching approval exists in the audit log.")
    manifest["approval"] = approval
    return manifest


def _approval_path(home: Path, project_id: str, digest: str, agent: str) -> Path:
    return home / "installs" / project_id / "approvals" / f"{digest}-{agent}.json"


def _read_approval(home: Path, project_id: str, digest: str, agent: str) -> dict:
    path = _approval_path(home, project_id, digest, agent)
    if is_link_or_reparse(path) or not path.is_file():
        raise OwlogError(Exit.PATH, "Missing approval for this project, agent, and digest.")
    return json.loads(path.read_text(encoding="utf-8"))


def _audit(home: Path, command: str, project_id: str, record_id: str, title: str, paths: list[str]) -> None:
    ensure_dir(home)
    audit_append(
        home,
        command=command,
        project_id=project_id,
        record_id=record_id,
        title=title[:180],
        paths=paths,
        exit_code=0,
        actor="user",
    )


def _audit_has(home: Path, project_id: str, digest: str) -> bool:
    path = audit_file(home)
    if not path.is_file() or is_link_or_reparse(path):
        return False
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if (
            item.get("command") == "skills-approve"
            and item.get("project_id") == project_id
            and item.get("record_id") == digest
            and item.get("exit_code") == 0
        ):
            return True
    return False


def _destination(root: Path, manifest: dict) -> Path:
    return root / ".agents" / "skills" / manifest["name"]


def _existing(destination: Path) -> list[str]:
    if not destination.exists() or is_link_or_reparse(destination):
        return []
    return sorted(
        path.relative_to(destination).as_posix()
        for path in destination.rglob("*")
        if path.is_file() and not is_link_or_reparse(path)
    )


def _view(root: Path, manifest: dict, existing: list[str], action: str, existing_by_agent: dict | None = None) -> dict:
    skill_bytes = sum(item["bytes"] for item in manifest["files"] if item["path"] == "SKILL.md")
    support_bytes = sum(item["bytes"] for item in manifest["files"] if item["path"] != "SKILL.md")
    duplicates = _duplicate_notes(root, manifest)
    warnings = list(manifest["findings"])
    if manifest["license_status"] != "known-permissive":
        warnings.append(f"license {manifest['license_status']}")
    if manifest["install_allowed"] is not True:
        warnings.append("not on the automatic installation path")
    warnings.extend(duplicates)
    if existing:
        warnings.append("the selected destination already has files")
    metadata = {
        "name": manifest["name"],
        "repository": manifest["repository"],
        "commit_sha": manifest["commit_sha"],
        "digest": manifest["digest"],
    }
    return {
        "action": action,
        "approval": "none" if action == "preview" else action,
        "warnings": warnings,
        "project_id": manifest["project_id"],
        "project": str(root),
        "repository": manifest["repository"],
        "commit_sha": manifest["commit_sha"],
        "tree_sha": manifest["tree_sha"],
        "skill_path": manifest["skill_path"],
        "name": manifest["name"],
        "digest": manifest["digest"],
        "description_sha256": manifest.get("description_sha256", ""),
        "license": manifest["license_name"],
        "license_status": manifest["license_status"],
        "security": manifest["security"],
        "findings": manifest["findings"],
        "duplicates": duplicates,
        "install_allowed": manifest["install_allowed"],
        "files": [item["path"] for item in manifest["files"]],
        "existing_files": existing,
        "existing_by_agent": existing_by_agent or {},
        "destinations": {agent: f"{path}/{manifest['name']}" for agent, path in DESTINATIONS.items()},
        "shared_destinations": {path: list(hosts) for path, hosts in SHARED_DESTINATIONS.items()},
        "permissions": [
            "write only the approved project-local destination",
            "new files mode 0600",
            "no package manager",
            "no execution of skill content",
            "no global agent configuration",
        ],
        "context_skill_bytes": skill_bytes,
        "context_support_bytes": support_bytes,
        "context_inventory_bytes": len(json.dumps(metadata, sort_keys=True)),
        "context_token_estimate": skill_bytes // 4,
        "context_metadata_note": "inventory metadata is separate and is not an always-loaded instruction",
        "provider_tokens": "unobservable",
        "copies": (
            "Codex and Antigravity share .agents/skills via multi-owner tracking without duplicating files; "
            "Claude uses .claude/skills, Grok uses .grok/skills, and Gemini CLI uses .gemini/skills. "
            "Owlog does not symlink agents together. Grok's installed user guide also loads .agents/skills "
            "and .claude/skills, so a second copy can be read twice. Provider-side context deduplication is unobservable."
        ),
        "rollback": "restore the previous managed digest, or remove the managed files if there is no previous digest",
        "legal": manifest["legal"],
        "inspection": manifest["inspection"],
        "same_user_forge": (
            "Another process running as this operating-system user can write the audit log "
            "and the approval file. The record is not a signature."
        ),
    }


def _duplicate_notes(root: Path, manifest: dict) -> list[str]:
    """Compare bytes and names. A shared name is not proof that two skills are the same."""
    skill_hash = next(item["sha256"] for item in manifest["files"] if item["path"] == "SKILL.md")
    notes = []
    for relative in dict.fromkeys(DESTINATIONS.values()):
        destination = root / relative / manifest["name"]
        if is_link_or_reparse(destination) or not destination.exists():
            continue
        skill = destination / "SKILL.md"
        label = f"{relative}/{manifest['name']}"
        if is_link_or_reparse(skill) or not skill.is_file():
            notes.append(f"{label}: existing directory, SKILL.md bytes were not compared")
            continue
        digest = hashlib.sha256(skill.read_bytes()).hexdigest()
        if digest == skill_hash:
            notes.append(f"{label}: same SKILL.md bytes")
        else:
            notes.append(f"{label}: existing directory with different SKILL.md bytes")
    return notes


def _snapshot(root: Path) -> list[tuple[str, int]]:
    rows = []
    for path in sorted(root.rglob("*")):
        if path.is_file() and not is_link_or_reparse(path):
            rows.append((path.relative_to(root).as_posix(), path.stat().st_size))
    return rows


def _copy_tree(home: Path, manifest: dict, staging: Path) -> None:
    source = _quarantine_dir(home, manifest["project_id"], manifest["digest"])
    ensure_dir(staging)
    marker = staging / ".owlog-staging"
    _write_new(marker, b"staging")
    for item in manifest["files"]:
        target = staging / item["path"]
        ensure_dir(target.parent)
        _write_new(target, (source / item["path"]).read_bytes())
    os.unlink(marker)


def _clear_staging(root: Path, manifest: dict) -> None:
    parent = root / Path(manifest["approval"]["destination"]).parent
    if not parent.exists() or is_link_or_reparse(parent):
        return
    for child in parent.iterdir():
        if child.name.startswith(".owlog-staging-") and child.is_dir() and not is_link_or_reparse(child):
            _remove_tree(child)


def _read_inventory(home: Path, project_id: str) -> list[dict]:
    path = home / "installs" / project_id / "inventory.json"
    if not path.exists():
        return []
    if is_link_or_reparse(path):
        raise OwlogError(Exit.PATH, "Refusing a symlinked inventory.")
    if IS_WINDOWS:
        verify_memory_path(home, path)
    with open_verified_read(home, path) as stream:
        payload = json.loads(stream.read().decode("utf-8"))
    skills = payload.get("skills")
    return skills if isinstance(skills, list) else []


def _write_inventory(home: Path, project_id: str, skills: list[dict]) -> None:
    path = home / "installs" / project_id / "inventory.json"
    ensure_dir(path.parent)
    blob = json.dumps({"skills": skills}, indent=2, sort_keys=True).encode("utf-8")
    atomic_write(path, blob, verify_home=home)


def _managed_entry(inventory: list[dict], destination: str) -> dict | None:
    for item in inventory:
        if item.get("destination") == destination:
            return item
    return None


def _matches_entry(destination: Path, entry: dict) -> bool:
    if is_link_or_reparse(destination) or not destination.is_dir():
        return False
    expected = {item["path"]: item["sha256"] for item in entry["files"]}
    found = {}
    for path in destination.rglob("*"):
        if is_link_or_reparse(path):
            return False
        if not path.is_file():
            continue
        relative = path.relative_to(destination).as_posix()
        found[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found == expected


def _entry_owners(entry: dict) -> list[str]:
    raw_owners = entry.get("owners")
    owners: list[str] = []
    if isinstance(raw_owners, list):
        for item in raw_owners:
            if isinstance(item, str) and item and item not in owners:
                owners.append(item)
    primary = entry.get("agent")
    if isinstance(primary, str) and primary and primary not in owners:
        owners.insert(0, primary)
    return owners


def _entry_from(manifest: dict, agent: str, previous: dict | None) -> dict:
    return {
        "name": manifest["name"],
        "repository": manifest["repository"],
        "commit_sha": manifest["commit_sha"],
        "tree_sha": manifest["tree_sha"],
        "skill_path": manifest["skill_path"],
        "digest": manifest["digest"],
        "description_sha256": manifest.get("description_sha256", ""),
        "destination": manifest["approval"]["destination"],
        "agent": agent,
        "owners": [agent],
        "installed_at": _now(),
        "approval": manifest["digest"],
        "files": [{"path": item["path"], "sha256": item["sha256"]} for item in manifest["files"]],
        "previous_digest": previous["digest"] if previous else "",
    }


def _archive_previous(home: Path, project_id: str, entry: dict, destination: Path) -> None:
    archived = _revision_dir(home, project_id, entry["digest"])
    if archived.exists():
        return
    ensure_dir(archived)
    for item in entry["files"]:
        target = archived / item["path"]
        ensure_dir(target.parent)
        _write_new(target, (destination / item["path"]).read_bytes())
    record = {"files": entry["files"], "entry": {**entry, "previous_digest": entry.get("previous_digest") or ""}}
    _write_new(archived / "manifest.json", json.dumps(record, indent=2, sort_keys=True).encode("utf-8"))


def _revision_dir(home: Path, project_id: str, digest: str) -> Path:
    return home / "installs" / project_id / "revisions" / digest


def _restore(archived: Path, destination: Path, files: list[dict]) -> None:
    ensure_dir(destination)
    for item in files:
        source = archived / item["path"]
        target = destination / item["path"]
        ensure_dir(target.parent)
        _write_new(target, source.read_bytes())


def _remove_tree(directory: Path) -> None:
    if is_link_or_reparse(directory):
        raise OwlogError(Exit.PATH, "Refusing to remove a symlink.")
    for path in sorted(directory.rglob("*"), reverse=True):
        if is_link_or_reparse(path):
            raise OwlogError(Exit.PATH, "Refusing to remove a symlink.")
        if path.is_file():
            path.unlink()
        elif path.is_dir():
            path.rmdir()
    directory.rmdir()


def _write_new(path: Path, blob: bytes, *, verify_home: Path | None = None) -> None:
    access = os.O_RDWR if verify_home is not None else os.O_WRONLY
    flags = open_nofollow_flags(os.O_CREAT | os.O_EXCL | access)
    fd = os.open(path, flags, 0o600)
    closed = False
    try:
        if verify_home is not None:
            verify_open_file_fd(fd, path, home=verify_home)
        set_fd_mode(fd, 0o600)
        write_all(fd, blob)
        os.fsync(fd)
        os.close(fd)
        closed = True
    except BaseException:
        if not closed:
            os.close(fd)
        path.unlink(missing_ok=True)
        raise


def _chmod_file(path: Path) -> None:
    set_path_mode(path, 0o600)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _inside(root: Path, path: Path) -> None:
    refuse_symlinks_under_home(root, path)
    resolved = path.resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise OwlogError(Exit.PATH, "Refusing a destination outside the project.") from exc
    _refuse_global(resolved)


def _refuse_escape(root: Path, path: Path) -> None:
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError as exc:
        raise OwlogError(Exit.PATH, "Refusing a path that escapes the quarantine.") from exc


def _refuse_global(
    path: Path,
    *,
    is_windows: bool | None = None,
    home: Path | None = None,
    env: dict[str, str] | None = None,
) -> None:
    text = path.as_posix().casefold()
    for forbidden in (
        ".codex/config.toml",
        ".claude.json",
        ".grok/config.toml",
        ".gemini/settings.json",
        ".gemini/config/mcp_config.json",
        ".gemini/config/hooks.json",
        "claude/claude_desktop_config.json",
    ):
        if text.endswith(forbidden):
            raise OwlogError(Exit.PATH, "Refusing a global agent configuration path.")
    for forbidden_path in windows_global_agent_paths(home, env):
        if same_canonical_path(path, forbidden_path, is_windows=is_windows) or path_is_within_or_equal(
            path, forbidden_path, is_windows=is_windows
        ):
            raise OwlogError(Exit.PATH, "Refusing a global agent configuration path.")
