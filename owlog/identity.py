"""Project identity. Copies do not share memory unless --share-with names an id."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from owlog.errors import Exit, OwlogError
from owlog.lock import exclusive
from owlog.paths import pointer_dir, pointer_file, project_home, project_memory, projects_root, registration_file
from owlog.platform_compat import (
    IS_WINDOWS,
    canonical_project_path,
    find_git_executable,
    is_link_or_reparse,
    is_same_filesystem_entry,
    path_identity_key,
    safe_git_env,
    same_canonical_path,
    validate_absolute_root_path,
)
from owlog.security import (
    check_memory_home_path,
    default_home,
    ensure_dir,
    open_verified_read,
    refuse_overlapping_home,
    refuse_symlinks_under_home,
    require_project_id,
    resolve_directory,
    resolve_home,
    verify_memory_path,
)


@dataclass(frozen=True)
class Registration:
    project_id: str
    origin: str | None
    paths: tuple[str, ...]
    created: str
    requested_symlink: bool


@dataclass(frozen=True)
class InitResult:
    project_id: str
    shared: bool
    duplicates: tuple[Registration, ...]
    created_new: bool


def _matches_registered_path(existing: str, resolved: Path, resolved_text: str) -> bool:
    """Check whether ``resolved`` refers to the same registered directory without colliding on case-sensitive NTFS."""
    if not same_canonical_path(existing, resolved_text):
        return False
    if IS_WINDOWS and existing != resolved_text:
        same_entry = is_same_filesystem_entry(existing, resolved)
        if same_entry is False:
            return False
    return True


def path_project_id(resolved: Path) -> str:
    text = path_identity_key(resolved).encode("utf-8")
    return "path-" + hashlib.sha256(text).hexdigest()[:16]


def normalize_origin(url: str) -> str:
    value = url.strip()
    if value.endswith(".git"):
        value = value[: -len(".git")]
    if value.endswith("/"):
        value = value[:-1]
    if "://" not in value and "@" in value:
        userhost, sep, path = value.partition(":")
        if sep and "@" in userhost and "/" not in userhost:
            user, host = userhost.rsplit("@", 1)
            return f"{user}@{host.lower()}:{path}"
    parts = urlsplit(value)
    if parts.scheme and parts.hostname:
        host = parts.hostname.lower()
        userinfo = ""
        if "@" in parts.netloc:
            userinfo = parts.netloc.rsplit("@", 1)[0] + "@"
        port = f":{parts.port}" if parts.port else ""
        netloc = f"{userinfo}{host}{port}"
        path = parts.path[:-1] if parts.path.endswith("/") else parts.path
        return urlunsplit((parts.scheme, netloc, path, parts.query, parts.fragment))
    return value


def git_origin(directory: Path) -> str | None:
    if not _git_true(directory, "rev-parse", "--is-inside-work-tree"):
        return None
    raw = _git_output(directory, "config", "--local", "--get", "remote.origin.url")
    if raw is None:
        return None
    return normalize_origin(raw)


def init_project(
    home: Path,
    directory: Path,
    *,
    share_with: str | None,
    stamp: str,
) -> InitResult:
    if IS_WINDOWS:
        resolved, _ = resolve_directory(directory)
        refuse_overlapping_home(resolved, home)
    with exclusive(home):
        return _init_project(home, directory, share_with=share_with, stamp=stamp)


def _init_project(
    home: Path,
    directory: Path,
    *,
    share_with: str | None,
    stamp: str,
) -> InitResult:
    resolved, requested_symlink = resolve_directory(directory)
    refuse_overlapping_home(resolved, home)
    if share_with is not None:
        require_project_id(share_with)
    pointer = _read_pointer(resolved)
    origin = git_origin(resolved)
    resolved_text = canonical_project_path(resolved)
    if share_with and pointer and pointer != share_with:
        if _has_memory(home, pointer):
            raise OwlogError(
                Exit.PATH,
                "This directory already has a different project id with stored memory. Refusing to rebind it.",
            )
        _discard_empty_binding(home, pointer, resolved_text)
        pointer = None
    target_id = share_with or pointer
    if target_id and _registration_path(home, target_id).exists():
        registration = load_registration(home, target_id)
        if any(_matches_registered_path(existing, resolved, resolved_text) for existing in registration.paths):
            _write_pointer(resolved, target_id, home=home)
            dupes = find_duplicates(home, origin, target_id)
            return InitResult(target_id, False, tuple(dupes), False)
        if share_with != target_id:
            raise OwlogError(
                Exit.PATH,
                "This directory points at existing project memory but is not registered. "
                f"Re-run with --share-with {target_id} to confirm sharing.",
            )
        _append_path(home, registration, resolved_text, requested_symlink)
        _write_pointer(resolved, target_id, home=home)
        dupes = find_duplicates(home, origin, target_id)
        return InitResult(target_id, True, tuple(dupes), False)
    if share_with:
        raise OwlogError(Exit.PATH, "No project is registered with that id.")
    project_id = path_project_id(resolved)
    reg_path = _registration_path(home, project_id)
    if reg_path.exists():
        registration = load_registration(home, project_id)
        if not any(_matches_registered_path(existing, resolved, resolved_text) for existing in registration.paths):
            raise OwlogError(Exit.PATH, "Project id collision. Refusing to attach this directory.")
        _write_pointer(resolved, project_id, home=home)
        dupes = find_duplicates(home, origin, project_id)
        return InitResult(project_id, False, tuple(dupes), False)
    _write_registration(
        home,
        Registration(
            project_id=project_id,
            origin=origin,
            paths=(resolved_text,),
            created=stamp,
            requested_symlink=requested_symlink,
        ),
    )
    _write_pointer(resolved, project_id, home=home)
    dupes = find_duplicates(home, origin, project_id)
    return InitResult(project_id, False, tuple(dupes), True)


def _has_memory(home: Path, project_id: str) -> bool:
    memory = project_memory(home, project_id)
    if not memory.exists() or is_link_or_reparse(memory):
        return False
    for entry in memory.iterdir():
        if is_link_or_reparse(entry):
            continue
        if entry.is_file() and entry.suffix == ".md" and ".owlog-tmp" not in entry.name:
            return True
    return False


def _discard_empty_binding(home: Path, project_id: str, resolved: str) -> None:
    folder = project_home(home, project_id)
    if is_link_or_reparse(folder):
        raise OwlogError(Exit.PATH, "Refusing to remove a symlinked project directory.")
    registration = load_registration(home, project_id)
    if _has_memory(home, project_id):
        raise OwlogError(Exit.PATH, "Refusing to drop a project that still has memory files.")
    remaining = tuple(path for path in registration.paths if not same_canonical_path(path, resolved))
    if remaining:
        updated = Registration(
            project_id=registration.project_id,
            origin=registration.origin,
            paths=remaining,
            created=registration.created,
            requested_symlink=registration.requested_symlink,
        )
        _atomic_json(registration_file(home, project_id), _registration_bytes(updated), verify_home=home)
        return
    shutil.rmtree(folder)


def load_bound_project(home: Path, directory: Path) -> Registration | None:
    """Return the registration when this directory was initialized and the path is listed."""
    if not directory.exists():
        raise OwlogError(Exit.PATH, "Directory does not exist.")
    resolved = directory.resolve(strict=True)
    if not resolved.is_dir():
        raise OwlogError(Exit.PATH, "Path is not a directory.")
    pointer = _read_pointer(resolved)
    if pointer is None:
        return None
    path = _registration_path(home, pointer)
    if not path.exists():
        return None
    registration = load_registration(home, pointer)
    resolved_text = canonical_project_path(resolved)
    if not any(_matches_registered_path(existing, resolved, resolved_text) for existing in registration.paths):
        return None
    return registration


def find_duplicates(home: Path, origin: str | None, except_id: str) -> list[Registration]:
    if not origin:
        return []
    found = []
    for registration in list_registrations(home):
        if registration.project_id == except_id:
            continue
        if registration.origin == origin:
            found.append(registration)
    return found


def list_registrations(home: Path) -> list[Registration]:
    root = projects_root(home)
    if not root.exists():
        return []
    found = []
    for child in sorted(root.iterdir(), key=lambda item: item.name):
        if is_link_or_reparse(child) or not child.is_dir():
            continue
        path = child / "project.json"
        if is_link_or_reparse(path) or not path.is_file():
            continue
        try:
            require_project_id(child.name)
            found.append(load_registration(home, child.name))
        except OwlogError:
            continue
    return found


def load_registration(home: Path, project_id: str) -> Registration:
    require_project_id(project_id)
    path = _registration_path(home, project_id)
    verify_memory_path(home, path)
    try:
        with open_verified_read(home, path) as stream:
            data = json.loads(stream.read().decode("utf-8"))
        raw_paths = data["paths"]
        origin = data["origin"]
        created = data["created"]
        symlink = bool(data.get("requested_symlink", False))
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise OwlogError(Exit.PATH, "Project registration is unreadable.") from exc
    if not isinstance(raw_paths, list) or not all(isinstance(item, str) for item in raw_paths):
        raise OwlogError(Exit.PATH, "Project registration is unreadable.")
    if origin is not None and not isinstance(origin, str):
        raise OwlogError(Exit.PATH, "Project registration is unreadable.")
    if not isinstance(created, str):
        raise OwlogError(Exit.PATH, "Project registration is unreadable.")
    return Registration(project_id, origin, tuple(raw_paths), created, symlink)


def _registration_path(home: Path, project_id: str) -> Path:
    return registration_file(home, project_id)


def read_pointer_details(project: Path) -> tuple[str, str | None] | None:
    folder = pointer_dir(project)
    if is_link_or_reparse(folder):
        raise OwlogError(Exit.PATH, "Refusing a symlinked .owlog directory.")
    path = pointer_file(project)
    if not path.exists():
        return None
    if is_link_or_reparse(path):
        raise OwlogError(Exit.PATH, "Refusing a symlinked project pointer.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        project_id = data["project_id"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise OwlogError(Exit.PATH, "Project pointer is unreadable.") from exc
    if not isinstance(project_id, str):
        raise OwlogError(Exit.PATH, "Project pointer is unreadable.")
    raw_home = data.get("home")
    if raw_home is not None:
        if not isinstance(raw_home, str) or not raw_home.strip() or "\x00" in raw_home:
            raise OwlogError(Exit.PATH, "Project pointer is unreadable.")
    return require_project_id(project_id), raw_home


def _verified_pointer_home(project: Path, pointer_id: str, raw_home: str) -> Path | None:
    candidate = Path(raw_home)
    if (
        not candidate.is_absolute()
        or ".." in candidate.parts
        or is_link_or_reparse(candidate)
        or validate_absolute_root_path(raw_home) is not None
    ):
        return None
    try:
        check_memory_home_path(candidate)
    except OwlogError:
        return None
    resolved_home = candidate.resolve(strict=False)
    if resolved_home == Path(resolved_home.anchor) or is_link_or_reparse(resolved_home):
        return None
    try:
        refuse_overlapping_home(project, resolved_home)
    except OwlogError:
        return None
    if not resolved_home.exists() or not resolved_home.is_dir():
        return None
    try:
        registration = load_bound_project(resolved_home, project)
    except OwlogError:
        return None
    if registration is None or registration.project_id != pointer_id:
        return None
    return resolved_home


def resolve_home_for_project(raw: str | None, project: Path | None) -> tuple[Path, str]:
    """Resolve Owlog home with precedence: --home > OWLOG_HOME > verified .owlog/project.json > ~/.owlog."""
    if raw:
        return resolve_home(raw), "flag"
    if os.environ.get("OWLOG_HOME"):
        return resolve_home(None), "env"
    if project is not None and project.exists() and not is_link_or_reparse(project) and project.is_dir():
        resolved = project.resolve(strict=True)
        try:
            details = read_pointer_details(resolved)
        except OwlogError:
            details = None
        if details is not None and details[1] is not None:
            verified = _verified_pointer_home(resolved, details[0], details[1])
            if verified is not None:
                return verified, "project-pointer"
    return default_home(), "default"


def pointer_home_notice(home: Path, project: Path | None) -> str | None:
    """Explain when a project pointer does not match the active Owlog home."""
    if project is None or not project.exists() or is_link_or_reparse(project) or not project.is_dir():
        return None
    resolved = project.resolve(strict=True)
    try:
        details = read_pointer_details(resolved)
    except OwlogError:
        return None
    if details is None:
        return None
    pointer_id, raw_home = details
    if raw_home is not None:
        candidate = Path(raw_home)
        if (
            not candidate.is_absolute()
            or ".." in candidate.parts
            or is_link_or_reparse(candidate)
            or validate_absolute_root_path(raw_home) is not None
        ):
            return "project pointer specifies an unsafe custom home; ignored"
        resolved_candidate = candidate.resolve(strict=False)
        if not same_canonical_path(resolved_candidate, home):
            if not resolved_candidate.exists():
                return "project pointer references an unavailable custom home; check --home or OWLOG_HOME"
            verified = _verified_pointer_home(resolved, pointer_id, raw_home)
            if verified is None:
                return "project pointer custom home does not bind this directory; check --home or OWLOG_HOME"
            return "project pointer references a different custom home than the active --home or OWLOG_HOME"
    if not home.exists():
        return "project has a local .owlog pointer but is not registered in this home; check --home or OWLOG_HOME"
    try:
        bound = load_bound_project(home, resolved)
    except OwlogError:
        bound = None
    if bound is None:
        return "project has a local .owlog pointer but is not registered in this home; check --home or OWLOG_HOME"
    return None


def _read_pointer(project: Path) -> str | None:
    details = read_pointer_details(project)
    return details[0] if details is not None else None


def _write_pointer(project: Path, project_id: str, *, home: Path | None = None) -> None:
    folder = pointer_dir(project)
    if is_link_or_reparse(folder):
        raise OwlogError(Exit.PATH, "Refusing a symlinked .owlog directory.")
    ensure_dir(folder)
    path = pointer_file(project)
    if is_link_or_reparse(path):
        raise OwlogError(Exit.PATH, "Refusing a symlinked project pointer.")
    body: dict[str, object] = {"schema_version": 1, "project_id": project_id}
    if home is not None:
        resolved_home = home.resolve(strict=False)
        try:
            is_default = same_canonical_path(resolved_home, default_home())
        except OwlogError:
            is_default = False
        if not is_default:
            body["home"] = canonical_project_path(resolved_home)
    payload = json.dumps(body, sort_keys=True) + "\n"
    _atomic_json(path, payload.encode("utf-8"))


def _write_registration(home: Path, registration: Registration) -> None:
    folder = registration_file(home, registration.project_id).parent
    ensure_dir(projects_root(home))
    ensure_dir(folder)
    ensure_dir(folder / "memory")
    _atomic_json(
        registration_file(home, registration.project_id),
        _registration_bytes(registration),
        verify_home=home,
    )


def _append_path(home: Path, registration: Registration, path: str, requested_symlink: bool) -> None:
    paths = registration.paths
    if not any(same_canonical_path(existing, path) for existing in paths):
        paths = paths + (path,)
    updated = Registration(
        project_id=registration.project_id,
        origin=registration.origin,
        paths=paths,
        created=registration.created,
        requested_symlink=registration.requested_symlink or requested_symlink,
    )
    _atomic_json(registration_file(home, registration.project_id), _registration_bytes(updated), verify_home=home)


def _registration_bytes(registration: Registration) -> bytes:
    payload = {
        "schema_version": 1,
        "project_id": registration.project_id,
        "origin": registration.origin,
        "paths": list(registration.paths),
        "created": registration.created,
        "requested_symlink": registration.requested_symlink,
    }
    return (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _atomic_json(path: Path, data: bytes, *, verify_home: Path | None = None) -> None:
    from owlog.atomic import atomic_write

    atomic_write(path, data, mode=0o600, verify_home=verify_home)


def tracked_files(directory: Path) -> list[str] | None:
    """Return git-tracked paths relative to `directory`, or None when it is not a work tree.

    Uses `git ls-files -z` only. Does not run hooks. A missing git binary returns None.
    """
    inside = _git_output(directory, "rev-parse", "--is-inside-work-tree")
    if inside != "true":
        return None
    raw = _git_output(directory, "ls-files", "-z", raw=True)
    if raw is None:
        return []
    return [part for part in raw.split("\0") if part]


def _git_true(directory: Path, *args: str) -> bool:
    output = _git_output(directory, *args)
    return output == "true"


def _git_output(directory: Path, *args: str, raw: bool = False) -> str | None:
    git_bin = find_git_executable()
    if git_bin is None:
        return None
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        completed = subprocess.run(
            [git_bin, "-C", str(directory), *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
            env=safe_git_env(),
            creationflags=creationflags,
        )
    except FileNotFoundError:
        return None
    except subprocess.TimeoutExpired as exc:
        raise OwlogError(Exit.USAGE, "git timed out.") from exc
    if completed.returncode != 0:
        return None
    if raw:
        return completed.stdout
    return completed.stdout.strip()


_GIT_OUTPUT = 48 * 1024


def bounded_command(
    command: list[str],
    deadline: float,
    *,
    env: dict[str, str] | None = None,
    codes: tuple[int, ...] = (0,),
    max_bytes: int = _GIT_OUTPUT,
) -> bytes | None:
    """Run a command with a monotonic deadline, output byte cap, and bounded cleanup.

    Portable across macOS, Windows, and Linux (does not use selectors on pipes).
    """
    if time.monotonic() >= deadline:
        return None
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if IS_WINDOWS:
        creationflags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    try:
        process = subprocess.Popen(
            command,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
    except OSError:
        return None

    result = bytearray()
    exceeded = False
    read_error = False

    def _drain() -> None:
        nonlocal exceeded, read_error
        stream = process.stdout
        if stream is None:
            return
        try:
            with stream:
                while True:
                    chunk = stream.read(8192)
                    if not chunk:
                        return
                    remaining_cap = (max_bytes + 1) - len(result)
                    if remaining_cap > 0:
                        result.extend(chunk[:remaining_cap])
                    if len(result) > max_bytes:
                        exceeded = True
                        return
        except (OSError, ValueError):
            read_error = True

    reader = threading.Thread(target=_drain, daemon=True)
    reader.start()
    try:
        remaining = max(0.0, deadline - time.monotonic())
        reader.join(timeout=remaining)
        if reader.is_alive() or exceeded or read_error:
            return None
        remaining_wait = max(0.001, deadline - time.monotonic())
        rc = process.wait(timeout=remaining_wait)
        return bytes(result) if rc in codes else None
    except (OSError, subprocess.TimeoutExpired):
        return None
    finally:
        if process.poll() is None:
            _terminate_process_tree(process)
        # The reader owns the pipe. Closing it here could block on a descendant
        # that still holds the write end after process-tree termination failed.
        try:
            process.wait(timeout=1.0)
        except (OSError, subprocess.TimeoutExpired):
            pass
        reader.join(timeout=0.5)


def _terminate_process_tree(process: subprocess.Popen[bytes]) -> None:
    """Terminate a timed-out child process (and its Windows descendant tree when possible)."""
    if IS_WINDOWS:
        taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
        if taskkill.is_file():
            try:
                subprocess.run(
                    [str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=2.0,
                    check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
    if process.poll() is None:
        try:
            process.kill()
        except OSError:
            pass


def bounded_git(root: Path, deadline: float, *args: str, codes: tuple[int, ...] = (0,)) -> bytes | None:
    git_bin = find_git_executable()
    if git_bin is None:
        return None
    env = safe_git_env(optional_locks=True)
    if args and args[0] != "check-ignore":
        env["GIT_LITERAL_PATHSPECS"] = "1"
    command = [git_bin, "-C", str(root), "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false", *args]
    return bounded_command(command, deadline, env=env, codes=codes, max_bytes=_GIT_OUTPUT)
