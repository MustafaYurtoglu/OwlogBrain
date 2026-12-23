"""Project-local agent adapters. Detection does not execute agent binaries."""

from __future__ import annotations

import json
import os
import plistlib
import re
import shutil
import sys
from pathlib import Path

from owlog import readiness, stub as instruction
from owlog.errors import OwlogError
from owlog.identity import path_project_id
from owlog.platform_compat import is_launcher_executable, is_link_or_reparse
from owlog.security import looks_like_credential
from owlog.stack import detect

_CODEX_BUNDLE = "com.openai.codex"
_CODEX_CANDIDATES = (
    "/Applications/Codex.app",
    "/Applications/ChatGPT.app",
    "~/Applications/Codex.app",
    "~/Applications/ChatGPT.app",
)
_ANTIGRAVITY_APPS = (
    "/Applications/Antigravity.app",
    "/Applications/Google Antigravity.app",
    "~/Applications/Antigravity.app",
    "~/Applications/Google Antigravity.app",
)
_VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._+-]{0,31}$")
_MAX_VERSION_BYTES = 4096

# support, reads, hooks, skills, mcp. Desktop rows use an app path instead of a PATH binary.
_ADAPTERS = (
    {
        "id": "codex",
        "support": "supported",
        "binary": "codex",
        "app": None,
        "reads": "AGENTS.md",
        "hooks": "supported",
        "skills": ".agents/skills",
        "mcp": "declared",
    },
    {
        "id": "claude",
        "support": "supported",
        "binary": "claude",
        "app": None,
        "reads": "CLAUDE.md",
        "hooks": "supported",
        "skills": ".claude/skills",
        "mcp": "declared",
    },
    {
        "id": "grok",
        "support": "supported",
        "binary": "grok",
        "app": None,
        "reads": "AGENTS.md,CLAUDE.md",
        "hooks": "supported",
        "skills": ".grok/skills",
        "mcp": "declared",
    },
    {
        "id": "antigravity",
        "support": "supported",
        "binary": "agy",
        "app": None,
        "reads": "AGENTS.md",
        "hooks": "supported",
        "skills": ".agents/skills",
        "mcp": "declared",
    },
    {
        "id": "gemini",
        "support": "supported",
        "binary": "gemini",
        "app": None,
        "reads": "GEMINI.md",
        "hooks": "manual",
        "skills": ".gemini/skills",
        "mcp": "declared",
    },
    {
        "id": "codex-desktop",
        "support": "unsupported",
        "binary": None,
        "app": "/Applications/Codex.app",
        "reads": "none",
        "hooks": "manual",
        "skills": "none",
        "mcp": "unsupported",
    },
    {
        "id": "claude-desktop",
        "support": "unsupported",
        "binary": None,
        "app": "/Applications/Claude.app",
        "reads": "none",
        "hooks": "manual",
        "skills": "none",
        "mcp": "unsupported",
    },
    {
        "id": "cursor",
        "support": "unsupported",
        "binary": "cursor",
        "app": None,
        "reads": "none",
        "hooks": "manual",
        "skills": "none",
        "mcp": "unsupported",
    },
    {
        "id": "windsurf",
        "support": "unsupported",
        "binary": "windsurf",
        "app": None,
        "reads": "none",
        "hooks": "manual",
        "skills": "none",
        "mcp": "unsupported",
    },
    {
        "id": "opencode",
        "support": "unsupported",
        "binary": "opencode",
        "app": None,
        "reads": "none",
        "hooks": "manual",
        "skills": "none",
        "mcp": "unsupported",
    },
    {
        "id": "copilot",
        "support": "unsupported",
        "binary": "copilot",
        "app": None,
        "reads": "none",
        "hooks": "manual",
        "skills": "none",
        "mcp": "unsupported",
    },
)


def format_status(
    project: Path | None,
    project_id: str | None,
    *,
    home: Path | None = None,
    lookup=shutil.which,
    app_exists=None,
    bundle_id=None,
    platform_name: str | None = None,
    user_home: Path | None = None,
) -> str:
    """Report detection and instruction-file state. Performs no writes and no recalls."""
    exists = app_exists if app_exists is not None else (lambda raw: Path(raw).is_dir())
    reader = bundle_id if bundle_id is not None else _info_bundle
    plat = sys.platform if platform_name is None else platform_name
    probe_home = user_home if user_home is not None else (Path.home() if lookup is shutil.which else None)
    lines = [
        f"project: {project_id if project_id is not None else 'unregistered'}",
        f"launcher: {instruction.launcher_path()}",
        f"launcher_state: {instruction.launcher_state()}",
        f"region_chars: {len(instruction.STUB)}",
        "region_limit: 1600",
        "memory_autoload: no",
        _hook_status(project, home),
        "skills: use skills list",
        "mcp: no Owlog-managed install; use mcp status",
        "global_config: not modified",
        "executed: no",
    ]
    for adapter in _ADAPTERS:
        if adapter["id"] == "codex-desktop":
            lines.append(_codex_desktop_line(exists, reader, platform_name=plat))
        elif adapter["id"] == "antigravity":
            lines.append(_antigravity_line(adapter, lookup, exists, platform_name=plat, user_home=probe_home))
        else:
            lines.append(_agent_line(adapter, lookup, exists, platform_name=plat))
    if project is not None:
        states: dict[str, str] = {}
        for name in instruction.ALL_NAMES:
            state = instruction.inspect(project / name)
            states[name] = state
            lines.append(f"{name}: {state}")
        lines.append(f"integration: {_integration(project)}")
        lines.append("grok_region_copies: 2")
        lines.append(f"grok_combined_chars: {len(instruction.STUB) * 2}")
        ag_copies = int(states["AGENTS.md"].isdigit()) + int(states["GEMINI.md"].isdigit())
        lines.append(f"antigravity_region_copies: {ag_copies}")
        lines.append(f"antigravity_combined_chars: {len(instruction.STUB) * ag_copies}")
    lines.append("writes: no")
    return "\n".join(lines) + "\n"


def format_preview(
    project: Path,
    project_id: str | None,
    *,
    merge: bool,
    summary: bool = False,
    home: Path | None = None,
    agents: tuple[str, ...] = (),
    include_gemini: bool = False,
) -> str:
    """Describe the apply result without writing."""
    state = instruction.launcher_state()
    target_names = instruction.resolve_target_names(agents, include_gemini=include_gemini)
    plans = instruction.managed_plans(project, merge=merge, names=target_names)
    code = instruction.apply_exit(plans, state)
    if summary:
        stack = detect(project)
        technologies = ", ".join(sorted({item.name for item in stack.technologies})) or "unknown"
        hosts = _detected_hosts()
        size = len(instruction.STUB)
        env_summary = readiness.summary_line(readiness.check(project, stack=stack))
        gemini_planned = "GEMINI.md" in target_names or instruction.inspect(project / "GEMINI.md").isdigit()
        ag_planned_chars = (2 * size) if ("AGENTS.md" in target_names and gemini_planned) else size
        lines = [
            f"project: {project}",
            f"project_id: {project_id or path_project_id(project)} ({'registered' if project_id else 'unregistered'})",
            *([f"home: {home}"] if home is not None else []),
            f"stack: {technologies}",
            f"readiness: {env_summary}",
            "detected hosts (presence only): " + (", ".join(hosts) or "none"),
            f"integration: {_integration(project)}",
            _hook_status(project, home),
            (
                f"estimated instruction chars per load: codex {size}, codex-desktop {size}, "
                f"claude {size}, grok {2 * size}, antigravity {ag_planned_chars}, gemini {size}"
            ),
            "recommendation: resolve instruction conflicts before applying" if code else
            "recommendation: use AGENTS.md (Codex, Antigravity, Grok) and CLAUDE.md (Claude, Grok); pass --agent gemini or --include-gemini for Gemini CLI",
            "approval: run init explicitly if unregistered, then agents apply; --merge permits append to unmarked files",
            "hooks: separate preview and explicit apply; host trust may also be required",
        ]
        for action, name, _payload in plans:
            lines.append(f"{name}: {instruction.inspect(project / name)} -> {action}; rollback: {instruction.backup_status(project / name)}")
            readers = instruction.shared_readers(name)
            if len(readers) > 1:
                lines.append(f"shared_readers ({name}): {', '.join(readers)}")
        lines.append(f"apply_exit: {code if project_id else 'requires registration'}")
        lines.append("writes: no")
        return "\n".join(lines) + "\n"
    lines = [
        f"project_id: {project_id}",
        f"launcher: {instruction.launcher_path()}",
        f"launcher_state: {state}",
        f"region_chars: {len(instruction.STUB)}",
        f"merge: {str(merge).lower()}",
    ]
    for action, name, _payload in plans:
        lines.append(f"{name}: {action}")
        readers = instruction.shared_readers(name)
        if len(readers) > 1:
            lines.append(f"shared_readers ({name}): {', '.join(readers)}")
    lines.append("writes: no")
    lines.append(f"apply_exit: {code}")
    lines.append("region:")
    lines.append(instruction.STUB)
    return "\n".join(lines) + "\n"


def _detected_hosts() -> list[str]:
    hosts: list[str] = []
    exists = lambda raw: Path(raw).is_dir()
    for adapter in _ADAPTERS:
        if adapter["id"] == "codex-desktop":
            if "support=supported" in _codex_desktop_line(exists, _info_bundle):
                hosts.append("codex-desktop")
            continue
        if adapter["id"] == "antigravity":
            line = _antigravity_line(adapter, shutil.which, exists, platform_name=sys.platform, user_home=Path.home())
            if "binary=absent" not in line:
                hosts.append("antigravity")
            continue
        if adapter["binary"] and shutil.which(adapter["binary"]):
            hosts.append(adapter["id"])
    return hosts


def _hook_status(project: Path | None, home: Path | None) -> str:
    if project is None or home is None:
        return "hooks: not inspected"
    from owlog.hooks import manage

    states = []
    for agent in ("codex", "claude", "grok", "antigravity"):
        try:
            state = manage(home, project, agent, "status", "")["status"]
        except (OSError, OwlogError):
            state = "unavailable"
        if state != "absent":
            states.append(f"{agent}={state}")
    return "hooks: " + (", ".join(states) or "not installed")


def _codex_desktop_line(app_exists, bundle_id, *, platform_name: str | None = None) -> str:
    """Verified on macOS when Info.plist says com.openai.codex. Desktop apps on Windows remain unverified."""
    plat = sys.platform if platform_name is None else platform_name
    if plat != "darwin":
        return "agent codex-desktop support=unsupported app=absent executed=no reads=none hooks=manual skills=none mcp=unsupported"
    for raw in _CODEX_CANDIDATES:
        if raw.startswith("~/"):
            expanded = Path(raw).expanduser()
            path = expanded.as_posix() if sys.platform != "darwin" else str(expanded)
        else:
            path = raw
        if not app_exists(path):
            continue
        found = bundle_id(path)
        if found == _CODEX_BUNDLE:
            return (
                "agent codex-desktop support=supported "
                f"app={path} executed=no bundle=com.openai.codex "
                "verified=bundle-id session=not-executed reads=AGENTS.md "
                "hooks=manual skills=none mcp=unsupported inferred=codex-docs"
            )
    return "agent codex-desktop support=unsupported app=absent executed=no reads=none hooks=manual skills=none mcp=unsupported"


def _read_agy_version(binary_path: str) -> str | None:
    """Read sibling agy.version.json without executing the Antigravity binary."""
    candidate = Path(binary_path)
    if is_link_or_reparse(candidate):
        return None
    meta = candidate.with_name("agy.version.json")
    if is_link_or_reparse(meta) or not meta.is_file():
        return None
    try:
        with meta.open("rb") as stream:
            raw = stream.read(_MAX_VERSION_BYTES + 1)
        if len(raw) > _MAX_VERSION_BYTES:
            return None
        data = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None
    version = data.get("version")
    if not isinstance(version, str) or not _VERSION_RE.fullmatch(version) or looks_like_credential(version):
        return None
    return version


def _antigravity_line(
    adapter: dict,
    lookup,
    app_exists,
    *,
    platform_name: str | None = None,
    user_home: Path | None = None,
) -> str:
    """Detect Antigravity CLI/App without executing any binary."""
    plat = sys.platform if platform_name is None else platform_name
    found = lookup("agy")
    if not found and user_home is not None:
        win = plat == "win32"
        candidates = (
            [user_home / ".gemini" / "bin" / "agy.exe", user_home / ".gemini" / "bin" / "agy.cmd"]
            if win
            else [user_home / ".gemini" / "bin" / "agy"]
        )
        for cand in candidates:
            if is_launcher_executable(cand, is_windows=win):
                found = str(cand)
                break
        if not found and win:
            local_app = os.environ.get("LOCALAPPDATA") or os.environ.get("LocalAppData")
            if local_app:
                win_exe = Path(local_app) / "Programs" / "Antigravity" / "Antigravity.exe"
                if is_launcher_executable(win_exe, is_windows=True):
                    found = str(win_exe)

    version = _read_agy_version(found) if found else None
    app_found: str | None = None
    if not found and plat == "darwin":
        for raw in _ANTIGRAVITY_APPS:
            if raw.startswith("~/"):
                if user_home is None:
                    continue
                path = str(user_home / raw[2:])
            else:
                path = raw
            if app_exists(path):
                app_found = path
                break

    if found:
        where = f"binary={found}"
    elif app_found:
        where = f"app={app_found}"
    else:
        where = "binary=absent"

    extra = f" version={version}" if version else ""
    return (
        f"agent {adapter['id']} support={adapter['support']} {where} "
        f"executed=no reads={adapter['reads']} "
        f"hooks={adapter['hooks']} skills={adapter['skills']} mcp={adapter['mcp']}{extra}"
    )


def _info_bundle(app: str) -> str | None:
    plist = Path(app) / "Contents" / "Info.plist"
    if is_link_or_reparse(plist) or not plist.is_file():
        return None
    try:
        with plist.open("rb") as handle:
            data = plistlib.load(handle)
    except (OSError, plistlib.InvalidFileException, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    value = data.get("CFBundleIdentifier")
    return value if isinstance(value, str) else None


def _agent_line(adapter: dict, lookup, app_exists, *, platform_name: str | None = None) -> str:
    plat = sys.platform if platform_name is None else platform_name
    if adapter["app"] is not None:
        located = adapter["app"] if (plat == "darwin" and app_exists(adapter["app"])) else "absent"
        where = f"app={located}"
    else:
        found = lookup(adapter["binary"])
        where = f"binary={found if found else 'absent'}"
    return (
        f"agent {adapter['id']} support={adapter['support']} {where} "
        f"executed=no reads={adapter['reads']} "
        f"hooks={adapter['hooks']} skills={adapter['skills']} mcp={adapter['mcp']}"
    )


def _integration(project: Path) -> str:
    states = [instruction.inspect(project / name) for name in ("AGENTS.md", "CLAUDE.md")]
    gemini_state = instruction.inspect(project / "GEMINI.md")
    if any(state == "symlink" for state in (*states, gemini_state)):
        return "blocked"
    if all(state.isdigit() for state in states):
        return "applied"
    if all(state == "not rendered" for state in states):
        if gemini_state.isdigit():
            return "partial"
        if gemini_state == "missing markers":
            return "unmanaged"
        return "not-applied"
    if any(state == "missing markers" for state in states):
        return "unmanaged"
    return "partial"
