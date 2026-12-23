"""Preview and manage one project's lifecycle hook files. Preview writes nothing."""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import stat
from pathlib import Path

from owlog.atomic import atomic_write
from owlog.checkpoint import _separate_home
from owlog.errors import Exit, OwlogError
from owlog.identity import path_project_id
from owlog.lifecycle import EVENTS, project_root
from owlog.lock import exclusive
from owlog.paths import hook_rollback_file
from owlog.platform_compat import (
    IS_WINDOWS,
    is_launcher_executable,
    is_link_or_reparse,
    is_safe_windows_hook_arg,
    path_is_within_or_equal,
    quote_windows_cmdline,
    same_canonical_path,
    windows_global_agent_paths,
)
from owlog.security import ensure_dir, refuse_symlinks_under_home
from owlog.stub import launcher_path

_FILES = {
    "codex": Path(".codex/hooks.json"),
    "claude": Path(".claude/settings.json"),
    "grok": Path(".grok/hooks/owlog.json"),
    "antigravity": Path(".agents/hooks.json"),
}
_SAFE = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_./-")
_SAFE_WINDOWS = _SAFE | {":", "\\"}
_MAX_EXISTING = 262_144


def _launcher() -> Path:
    path = launcher_path()
    if not is_launcher_executable(path):
        raise OwlogError(Exit.PATH, "The local Owlog launcher is not a regular executable.")
    return path


def _argv(root: Path, agent: str, event: str) -> list[str]:
    return [
        str(_launcher()),
        "hooks",
        "dispatch",
        "--path",
        str(root),
        "--agent",
        agent,
        "--event",
        event,
    ]


def _handler(root: Path, agent: str, event: str, *, is_windows: bool | None = None) -> dict:
    win = IS_WINDOWS if is_windows is None else is_windows
    argv = _argv(root, agent, event)
    if agent == "codex":
        allowed = _SAFE_WINDOWS if win else _SAFE
        if any(any(char not in allowed for char in part) for part in argv):
            raise OwlogError(
                Exit.PATH,
                "Codex runs hook commands through a shell. This path is not limited to a static safe command.",
            )
        return {"type": "command", "command": " ".join(argv), "timeout": 3}
    if agent in {"claude", "antigravity"}:
        if win:
            if any(not is_safe_windows_hook_arg(part) for part in argv):
                label = "Antigravity" if agent == "antigravity" else "Claude"
                raise OwlogError(
                    Exit.PATH,
                    f"{label} hook path contains characters that are unsafe for a Windows command shell.",
                )
            return {"type": "command", "command": quote_windows_cmdline(argv), "timeout": 5}
        if agent == "antigravity" and any(any(ord(ch) < 32 or ch == "~" for ch in part) for part in argv):
            raise OwlogError(
                Exit.PATH,
                "Antigravity hook path contains control characters or '~' that are unsafe for hook command expansion.",
            )
        return {"type": "command", "command": shlex.join(argv), "timeout": 5}
    return {"type": "command", "command": argv[0], "args": argv[1:], "timeout": 5}


def _document(root: Path, agent: str) -> dict:
    if agent == "gemini":
        raise OwlogError(
            Exit.USAGE,
            "Gemini CLI lifecycle hooks are not locally verified. Use manual resume (owlog resume --include-observed).",
        )
    if agent not in _FILES:
        raise OwlogError(
            Exit.USAGE,
            "Choose codex, claude, grok, or antigravity. Codex Desktop and Gemini CLI are not locally verified for automatic hooks.",
        )
    if agent == "antigravity":
        return {
            "owlog": {
                event: [_handler(root, agent, event)]
                for event in EVENTS[agent]
            }
        }
    hooks = {}
    for event in EVENTS[agent]:
        hooks[event] = [{"hooks": [_handler(root, agent, event)]}]
    return {"hooks": hooks}


def _target(root: Path, agent: str) -> Path:
    relative = _FILES[agent]
    if any(part in {"", ".", ".."} for part in relative.parts):
        raise OwlogError(Exit.PATH, "Refusing a hook path that leaves the project.")
    target = root.joinpath(relative)
    home = Path.home()
    try:
        resolved_root = root.resolve()
        resolved_home = home.resolve()
        if same_canonical_path(resolved_root, resolved_home) or resolved_root == Path(resolved_root.anchor):
            raise OwlogError(Exit.PATH, "Refusing to manage hooks in a home directory or filesystem root.")
    except OSError as exc:
        raise OwlogError(Exit.PATH, "Refusing an unsafe project path.") from exc
    banned = windows_global_agent_paths(home)
    current = target
    while True:
        if is_link_or_reparse(current):
            raise OwlogError(Exit.PATH, "Refusing a symlink in the hook configuration path.")
        if current == root:
            break
        if current == current.parent:
            raise OwlogError(Exit.PATH, "Refusing a hook path outside the project.")
        current = current.parent
    if target.name.casefold() in {"config.toml", ".claude.json", "mcp_config.json"}:
        raise OwlogError(Exit.PATH, "Refusing to edit agent configuration that is not a hook file.")
    if any(same_canonical_path(target, bp) or path_is_within_or_equal(target, bp) for bp in banned):
        raise OwlogError(Exit.PATH, "Refusing to edit a global agent configuration.")
    grok_global_hooks = home / ".grok" / "hooks"
    if path_is_within_or_equal(target, grok_global_hooks):
        raise OwlogError(Exit.PATH, "Refusing to edit a global agent configuration.")
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise OwlogError(Exit.PATH, "Refusing a hook path outside the project.") from exc
    return target


def _read(target: Path) -> tuple[bytes | None, dict | None]:
    if not target.exists():
        return None, None
    if is_link_or_reparse(target) or not target.is_file():
        raise OwlogError(Exit.USAGE, "Existing hook configuration is unmanaged or changed. It was preserved.")
    with target.open("rb") as stream:
        raw = stream.read(_MAX_EXISTING + 1)
    if len(raw) > _MAX_EXISTING:
        raise OwlogError(Exit.USAGE, "Existing hook configuration is unmanaged or changed. It was preserved.")
    try:
        value = json.loads(raw, object_pairs_hook=_unique_keys)
    except (ValueError, RecursionError) as exc:
        raise OwlogError(Exit.USAGE, "Existing hook configuration is unmanaged or changed. It was preserved.") from exc
    if not isinstance(value, dict):
        raise OwlogError(Exit.USAGE, "Existing hook configuration is unmanaged or changed. It was preserved.")
    return raw, value


def _unique_keys(pairs: list[tuple]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate hook configuration key.")
    return result


def _ours(handler: dict, expected: dict) -> bool:
    return handler == expected


def _conflicts(handler: dict, expected: dict, *, is_windows: bool | None = None) -> bool:
    if not isinstance(handler, dict):
        return True
    if handler.get("type") != "command":
        return False
    command = handler.get("command")
    if command == expected.get("command"):
        return handler != expected
    if isinstance(handler.get("args"), list) and all(isinstance(arg, str) for arg in handler["args"]):
        if isinstance(command, str):
            win = IS_WINDOWS if is_windows is None else is_windows
            formatted = (
                quote_windows_cmdline([command, *handler["args"]])
                if win
                else shlex.join([command, *handler["args"]])
            )
            if formatted == expected["command"]:
                return True
    return False


def _merge(existing: dict | None, fresh: dict, *, agent: str = "") -> dict:
    if existing is None:
        return fresh
    if agent == "antigravity":
        merged = dict(existing)
        if "owlog" in merged:
            if merged["owlog"] == fresh["owlog"]:
                return merged
            raise OwlogError(
                Exit.USAGE,
                "Existing 'owlog' hook entry in .agents/hooks.json is unmanaged or changed. It was preserved.",
            )
        merged["owlog"] = fresh["owlog"]
        return merged
    merged = dict(existing)
    hooks = merged.get("hooks", {})
    if not isinstance(hooks, dict):
        raise OwlogError(Exit.USAGE, "Existing hook configuration is unmanaged or changed. It was preserved.")
    hooks = dict(hooks)
    for event, groups in fresh["hooks"].items():
        expected = groups[0]["hooks"][0]
        current = hooks.get(event, [])
        if not isinstance(current, list):
            raise OwlogError(Exit.USAGE, "Existing hook configuration is unmanaged or changed. It was preserved.")
        found = False
        for group in current:
            if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                raise OwlogError(Exit.USAGE, "Existing hook configuration is unmanaged or changed. It was preserved.")
            for handler in group["hooks"]:
                if _conflicts(handler, expected):
                    raise OwlogError(
                        Exit.USAGE,
                        "An Owlog hook command is already present with different arguments. It was preserved.",
                    )
                if isinstance(handler, dict) and _ours(handler, expected):
                    found = True
        if not found:
            hooks[event] = [*current, groups[0]]
    merged["hooks"] = hooks
    return merged


def _encode(document: dict) -> bytes:
    return (json.dumps(document, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _snapshot(
    home: Path, project_id: str, agent: str, previous: bytes | None, written: bytes, mode: int
) -> None:
    if previous is not None and len(previous) > _MAX_EXISTING:
        raise OwlogError(Exit.USAGE, "Existing hook configuration is too large to roll back safely.")
    path = hook_rollback_file(home, project_id, agent)
    refuse_symlinks_under_home(home, path)
    ensure_dir(path.parent)
    payload = {
        "schema": 1,
        "existed": previous is not None,
        "previous_sha256": _sha(previous) if previous is not None else None,
        "previous_bytes": list(previous) if previous is not None else None,
        "previous_mode": mode if previous is not None else None,
        "written_sha256": _sha(written),
    }
    atomic_write(path, (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8"))


def _load_snapshot(home: Path, project_id: str, agent: str) -> dict | None:
    path = hook_rollback_file(home, project_id, agent)
    refuse_symlinks_under_home(home, path)
    if not path.exists():
        return None
    if is_link_or_reparse(path):
        raise OwlogError(Exit.PATH, "Refusing a symlinked hook rollback file.")
    try:
        with path.open("rb") as stream:
            value = json.loads(stream.read(_MAX_EXISTING * 4 + 513))
    except (OSError, ValueError, RecursionError) as exc:
        raise OwlogError(Exit.PATH, "Hook rollback file is unreadable.") from exc
    if not isinstance(value, dict) or value.get("schema") != 1:
        raise OwlogError(Exit.PATH, "Hook rollback file is unreadable.")
    return value


def manage(home: Path, project: Path, agent: str, action: str, decision: str) -> dict:
    root = project_root(project)
    _separate_home(root, home)
    fresh = _document(root, agent)
    target = _target(root, agent)
    try:
        _walk_safe(root, target)
        current, existing = _read(target)
        merged = _merge(existing, fresh, agent=agent) if action != "remove" else None
    except OwlogError as exc:
        if action in {"apply", "remove"}:
            raise
        return _report(agent, target, "conflict", fresh if action == "preview" else None, exc.message)
    writes = False
    if action in {"apply", "remove"}:
        if decision != "explicit":
            raise OwlogError(Exit.USAGE, "Pass --decision explicit after reviewing hooks preview. Nothing was written.")
        with exclusive(home):
            _walk_safe(root, target)
            current, existing = _read(target)
            project_id = path_project_id(root)
            if action == "apply":
                merged = _merge(existing, fresh, agent=agent)
                if existing != merged:
                    encoded = _encode(merged)
                    if len(encoded) > _MAX_EXISTING:
                        raise OwlogError(Exit.USAGE, "Merged hook configuration would exceed the safe size limit.")
                    mode = stat.S_IMODE(target.stat().st_mode) & 0o777 if current is not None else 0o644
                    _snapshot(home, project_id, agent, current, encoded, mode)
                    ensure_dir(target.parent)
                    atomic_write(target, encoded, mode=mode)
                    existing = merged
                    writes = True
            else:
                _restore(home, project_id, agent, target, fresh, current)
                writes = True
                _, existing = _read(target)
                try:
                    merged = _merge(existing, fresh, agent=agent)
                except OwlogError as exc:
                    return _report(agent, target, "conflict", None, exc.message, writes=True)
    status = "absent" if existing is None else "managed" if existing == merged else "unmanaged"
    return _report(agent, target, status, fresh if action == "preview" else None, "", writes=writes)


def _report(agent: str, target: Path, status: str, configuration: dict | None, error: str, *, writes: bool = False) -> dict:
    return {
        "agent": agent,
        "path": str(target),
        "status": status,
        "events": list(EVENTS.get(agent, ())),
        "launcher": str(_launcher()),
        "writes": writes,
        "authorization": "explicit decision required before apply or remove",
        "codex_desktop": "not independently verified; no hook is proposed",
        "gemini_cli": "not locally verified; use manual resume (owlog resume --include-observed)",
        "configuration": configuration,
        "error": error,
    }


def _walk_safe(root: Path, target: Path) -> None:
    current = target
    while current != root:
        if is_link_or_reparse(current):
            raise OwlogError(Exit.PATH, "Refusing a symlink in the hook configuration path.")
        if current == current.parent:
            raise OwlogError(Exit.PATH, "Refusing a hook path outside the project.")
        current = current.parent


def _restore(home: Path, project_id: str, agent: str, target: Path, fresh: dict, current: bytes | None) -> None:
    snapshot = _load_snapshot(home, project_id, agent)
    if snapshot is None:
        if current == _encode(fresh):
            target.unlink()
            return
        raise OwlogError(Exit.USAGE, "No managed hook snapshot exists. The file was preserved.")
    if current is None or _sha(current) != snapshot.get("written_sha256"):
        raise OwlogError(Exit.USAGE, "Hook configuration changed after apply. It was preserved.")
    if snapshot.get("existed"):
        try:
            raw = bytes(snapshot["previous_bytes"])
        except (KeyError, TypeError, ValueError) as exc:
            raise OwlogError(Exit.PATH, "Hook rollback file is unreadable.") from exc
        if hashlib.sha256(raw).hexdigest() != snapshot.get("previous_sha256"):
            raise OwlogError(Exit.PATH, "Hook rollback file is unreadable.")
        mode = stat.S_IMODE(target.stat().st_mode) & 0o777
        original_mode = snapshot.get("previous_mode")
        if type(original_mode) is int:
            mode &= original_mode
        atomic_write(target, raw, mode=mode)
    elif target.exists():
        target.unlink()
    path = hook_rollback_file(home, project_id, agent)
    if path.exists() and not is_link_or_reparse(path):
        path.unlink()
