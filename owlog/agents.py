"""Project-local agent adapters. Detection does not execute agent binaries."""

from __future__ import annotations

import plistlib
import shutil
import sys
from pathlib import Path

from owlog import readiness, stub as instruction
from owlog.errors import OwlogError
from owlog.identity import path_project_id
from owlog.platform_compat import is_link_or_reparse
from owlog.stack import detect

_CODEX_BUNDLE = "com.openai.codex"
_CODEX_CANDIDATES = (
    "/Applications/Codex.app",
    "/Applications/ChatGPT.app",
    "~/Applications/Codex.app",
    "~/Applications/ChatGPT.app",
)

# support, reads. Desktop rows use an app path instead of a PATH binary.
_ADAPTERS = (
    {
        "id": "codex",
        "support": "supported",
        "binary": "codex",
        "app": None,
        "reads": "AGENTS.md",
    },
    {
        "id": "claude",
        "support": "supported",
        "binary": "claude",
        "app": None,
        "reads": "CLAUDE.md",
    },
    {
        "id": "grok",
        "support": "supported",
        "binary": "grok",
        "app": None,
        "reads": "AGENTS.md,CLAUDE.md",
    },
    {
        "id": "codex-desktop",
        "support": "unsupported",
        "binary": None,
        "app": "/Applications/Codex.app",
        "reads": "none",
    },
    {
        "id": "claude-desktop",
        "support": "unsupported",
        "binary": None,
        "app": "/Applications/Claude.app",
        "reads": "none",
    },
    {
        "id": "cursor",
        "support": "unsupported",
        "binary": "cursor",
        "app": None,
        "reads": "none",
    },
    {
        "id": "windsurf",
        "support": "unsupported",
        "binary": "windsurf",
        "app": None,
        "reads": "none",
    },
    {
        "id": "gemini",
        "support": "unsupported",
        "binary": "gemini",
        "app": None,
        "reads": "none",
    },
    {
        "id": "antigravity",
        "support": "unsupported",
        "binary": "agy",
        "app": None,
        "reads": "none",
    },
    {
        "id": "opencode",
        "support": "unsupported",
        "binary": "opencode",
        "app": None,
        "reads": "none",
    },
    {
        "id": "copilot",
        "support": "unsupported",
        "binary": "copilot",
        "app": None,
        "reads": "none",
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
) -> str:
    """Report detection and instruction-file state. Performs no writes and no recalls."""
    exists = app_exists if app_exists is not None else (lambda raw: Path(raw).is_dir())
    reader = bundle_id if bundle_id is not None else _info_bundle
    plat = sys.platform if platform_name is None else platform_name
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
        else:
            lines.append(_agent_line(adapter, lookup, exists, platform_name=plat))
    if project is not None:
        for name in ("AGENTS.md", "CLAUDE.md"):
            lines.append(f"{name}: {instruction.inspect(project / name)}")
        lines.append(f"integration: {_integration(project)}")
        lines.append("grok_region_copies: 2")
        lines.append(f"grok_combined_chars: {len(instruction.STUB) * 2}")
    lines.append("writes: no")
    return "\n".join(lines) + "\n"


def format_preview(
    project: Path, project_id: str | None, *, merge: bool, summary: bool = False, home: Path | None = None
) -> str:
    """Describe the apply result without writing."""
    state = instruction.launcher_state()
    plans = instruction.managed_plans(project, merge=merge)
    code = instruction.apply_exit(plans, state)
    if summary:
        stack = detect(project)
        technologies = ", ".join(sorted({item.name for item in stack.technologies})) or "unknown"
        hosts = [adapter["id"] for adapter in _ADAPTERS if adapter["binary"] and shutil.which(adapter["binary"])]
        if "support=supported" in _codex_desktop_line(lambda raw: Path(raw).is_dir(), _info_bundle):
            hosts.append("codex-desktop")
        size = len(instruction.STUB)
        env_summary = readiness.summary_line(readiness.check(project, stack=stack))
        lines = [
            f"project: {project}",
            f"project_id: {project_id or path_project_id(project)} ({'registered' if project_id else 'unregistered'})",
            *( [f"home: {home}"] if home is not None else [] ),
            f"stack: {technologies}",
            f"readiness: {env_summary}",
            "detected hosts (presence only): " + (", ".join(hosts) or "none"),
            f"integration: {_integration(project)}",
            _hook_status(project, home),
            f"estimated instruction chars per load: codex {size}, codex-desktop {size}, claude {size}, grok {2 * size}",
            "recommendation: resolve instruction conflicts before applying" if code else
            "recommendation: use the AGENTS.md and CLAUDE.md managed regions; other hosts can use manual handoff",
            "approval: run init explicitly if unregistered, then agents apply; --merge permits append to unmarked files",
            "hooks: separate preview and explicit apply; host trust may also be required",
        ]
        for action, name, _payload in plans:
            lines.append(f"{name}: {instruction.inspect(project / name)} -> {action}; rollback: {instruction.backup_status(project / name)}")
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
    lines.append("writes: no")
    lines.append(f"apply_exit: {code}")
    lines.append("region:")
    lines.append(instruction.STUB)
    return "\n".join(lines) + "\n"


def _hook_status(project: Path | None, home: Path | None) -> str:
    if project is None or home is None:
        return "hooks: not inspected"
    from owlog.hooks import manage

    states = []
    for agent in ("codex", "claude", "grok"):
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
        return "agent codex-desktop support=unsupported app=absent executed=no reads=none"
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
                "verified=bundle-id session=not-executed reads=AGENTS.md inferred=codex-docs"
            )
    return "agent codex-desktop support=unsupported app=absent executed=no reads=none"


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
        f"executed=no reads={adapter['reads']}"
    )


def _integration(project: Path) -> str:
    states = [instruction.inspect(project / name) for name in ("AGENTS.md", "CLAUDE.md")]
    if any(state == "symlink" for state in states):
        return "blocked"
    if all(state.isdigit() for state in states):
        return "applied"
    if all(state == "not rendered" for state in states):
        return "not-applied"
    if any(state == "missing markers" for state in states):
        return "unmanaged"
    return "partial"
