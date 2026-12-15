"""Read-only project environment readiness checks.

Inspects manifests, lockfiles, local dependency directories, configured local
caches, and tool presence without executing project binaries, modifying files,
or using the network.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tomllib
from pathlib import Path

from owlog.context import safe_project_file
from owlog.errors import Exit, OwlogError
from owlog.platform_compat import (
    find_python_executable,
    is_link_or_reparse,
    validate_relative_path,
    windows_browser_candidates,
    windows_playwright_cache_dirs,
)
from owlog.security import resolve_directory
from owlog.stack import Stack, detect, local_capabilities

_MAX_NPMRC_BYTES = 16 * 1024
_MAX_LOCKFILE_BYTES = 2 * 1024 * 1024
_MAX_CACHE_INDEX_FILES = 1500
_MAX_CACHE_INDEX_BYTES = 4 * 1024 * 1024

_DARWIN_BROWSERS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
)
_LINUX_BROWSERS = (
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
)


def check(
    project: Path,
    *,
    stack: Stack | None = None,
    lookup=shutil.which,
    browser_exists=None,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> dict:
    """Assess local environment readiness without running tools or writing files."""
    resolved, linked = resolve_directory(project)
    if linked:
        raise OwlogError(Exit.PATH, "Refusing a symlinked project directory.")
    detected = stack if stack is not None else detect(resolved, include_purpose=False)
    tech_names = {item.name for item in detected.technologies}
    caps = local_capabilities(detected)
    exists_fn = browser_exists if browser_exists is not None else (lambda raw: Path(raw).is_file())
    plat = sys.platform if platform_name is None else platform_name
    is_win = plat == "win32"

    worktree = _worktree_kind(resolved)
    ecosystems: list[str] = []
    checks: dict[str, object] = {"worktree": worktree}
    issues: list[str] = []
    severity = "ready"

    def flag(level: str, message: str) -> None:
        nonlocal severity
        if message not in issues:
            issues.append(message)
        if level == "blocked" or (level == "degraded" and severity == "ready"):
            severity = level

    # Node.js / JavaScript / TypeScript
    js_lock = _first_present(resolved, ("package-lock.json", "pnpm-lock.yaml", "yarn.lock"))
    has_node = "nodejs" in tech_names or safe_project_file(resolved, "package.json") is not None or js_lock is not None
    if has_node:
        ecosystems.append("nodejs")
        node_info: dict[str, object] = {
            "node_binary": "present" if lookup("node") else "missing",
            "lockfile": js_lock or "none",
        }
        pm = "pnpm" if js_lock == "pnpm-lock.yaml" else "yarn" if js_lock == "yarn.lock" else "npm"
        node_info["package_manager"] = pm
        node_info["package_manager_binary"] = "present" if lookup(pm) else "missing"
        if node_info["node_binary"] == "missing":
            flag("blocked", "node binary not found in PATH")
        if node_info["package_manager_binary"] == "missing":
            flag("blocked", f"{pm} binary not found in PATH")

        nm_state = _dir_state(resolved / "node_modules")
        node_info["node_modules"] = nm_state
        needs_packages = (
            _lockfile_has_packages(resolved, js_lock)
            if js_lock
            else any(_package_json_has_deps(resolved / pkg) for pkg in detected.packages)
        )
        if nm_state == "symlink":
            flag("blocked", "node_modules is a symlink; verify workspace isolation")
        elif nm_state == "missing" and needs_packages:
            extra = " (linked git worktree does not inherit node_modules)" if worktree == "linked-worktree" else ""
            flag("blocked", f"node_modules is missing{extra}")

        cache_rel = _npmrc_cache(resolved)
        if cache_rel is None and (resolved / ".cache" / "npm").exists():
            cache_rel = ".cache/npm"
        if cache_rel is not None:
            cache_report = _npm_cache_status(resolved, cache_rel, js_lock)
            node_info["local_cache"] = cache_report
            if nm_state == "missing" and needs_packages:
                state = cache_report["status"]
                if state == "absent":
                    flag("degraded", f"project npm cache {cache_rel} is absent; offline install will need a cache")
                elif state == "partial":
                    flag(
                        "degraded",
                        f"project npm cache {cache_rel} is partial "
                        f"({cache_report['cached']}/{cache_report['required']} lockfile tarballs); offline npm ci may fail",
                    )
                elif state == "symlink":
                    flag("degraded", f"project npm cache {cache_rel} is a symlink")

        if "playwright" in caps:
            browser = _browser_status(resolved, exists_fn, platform_name=plat, env=env)
            node_info["playwright_browser"] = browser
            if browser == "absent":
                flag("degraded", "Playwright is configured but no installed Chrome/Chromium or project browser cache was found")

        checks["nodejs"] = node_info

    # Python
    has_python = "python" in tech_names or _first_present(
        resolved, ("pyproject.toml", "requirements.txt", "setup.cfg", "Pipfile", "poetry.lock", "uv.lock")
    ) is not None
    if has_python:
        ecosystems.append("python")
        py_bin = "present" if find_python_executable(lookup=lookup, is_windows=is_win) else "missing"
        venv = "present" if any(_dir_state(resolved / name) == "present" for name in (".venv", "venv")) else "absent"
        py_deps = _python_external_deps(resolved)
        py_info: dict[str, object] = {
            "python3_binary": py_bin,
            "virtualenv": venv,
            "dependencies": "external" if py_deps else "stdlib-only",
        }
        if py_bin == "missing":
            flag(
                "blocked",
                "python binary not found in PATH (Microsoft Store stubs ignored)"
                if is_win
                else "python3 binary not found in PATH",
            )
        if py_deps and venv == "absent":
            flag("degraded", "external Python dependencies declared and no project .venv/venv found")
        checks["python"] = py_info

    # Other compiled/mobile ecosystems
    for tech, binary in (("rust", "cargo"), ("go", "go"), ("flutter", "flutter")):
        if tech in tech_names:
            ecosystems.append(tech)
            present = "present" if lookup(binary) else "missing"
            checks[tech] = {f"{binary}_binary": present}
            if present == "missing":
                flag("blocked", f"{binary} binary not found in PATH")

    return {
        "status": severity,
        "project": str(resolved),
        "worktree": worktree,
        "ecosystems": ecosystems,
        "checks": checks,
        "issues": issues,
        "writes": False,
        "executed": False,
    }


def summary_line(report: dict) -> str:
    """One-line readiness summary suitable for status and resume views."""
    parts = [report["status"]]
    if report.get("worktree") == "linked-worktree":
        parts.append("linked-worktree")
    node = report.get("checks", {}).get("nodejs")
    if isinstance(node, dict):
        parts.append(f"node_modules={node.get('node_modules', 'unknown')}")
        cache = node.get("local_cache")
        if isinstance(cache, dict):
            if cache.get("status") == "partial":
                parts.append(f"npm_cache=partial({cache.get('cached')}/{cache.get('required')})")
            else:
                parts.append(f"npm_cache={cache.get('status')}")
        if "playwright_browser" in node:
            parts.append(f"browser={node['playwright_browser']}")
    py = report.get("checks", {}).get("python")
    if isinstance(py, dict):
        parts.append(f"python={py.get('dependencies', 'unknown')}")
    return "; ".join(parts)


def render(report: dict, *, as_json: bool = False) -> str:
    if as_json:
        return json.dumps(report, indent=2, sort_keys=False) + "\n"
    lines = [
        f"readiness: {report['status']}",
        f"project: {report['project']}",
        f"worktree: {report['worktree']}",
        "ecosystems: " + (", ".join(report["ecosystems"]) or "none"),
    ]
    for ecosystem in report["ecosystems"]:
        info = report["checks"].get(ecosystem)
        if not isinstance(info, dict):
            continue
        rendered_parts = []
        for key, value in info.items():
            if isinstance(value, dict):
                status = value.get("status", "unknown")
                if status == "partial":
                    rendered_parts.append(f"{key}=partial({value.get('cached')}/{value.get('required')})")
                elif status == "complete":
                    rendered_parts.append(f"{key}=complete({value.get('cached')}/{value.get('required')})")
                else:
                    rendered_parts.append(f"{key}={status}")
            else:
                rendered_parts.append(f"{key}={value}")
        lines.append(f"{ecosystem}: " + ", ".join(rendered_parts))
    if report["issues"]:
        lines.append("issues:")
        for issue in report["issues"]:
            lines.append(f"  - {issue}")
    else:
        lines.append("issues: none")
    lines.append("executed: no")
    lines.append("writes: no")
    return "\n".join(lines) + "\n"


def _worktree_kind(root: Path) -> str:
    git_entry = root / ".git"
    try:
        if is_link_or_reparse(git_entry):
            return "symlink"
        if git_entry.is_dir():
            return "checkout"
        if git_entry.is_file():
            return "linked-worktree"
    except OSError:
        return "unknown"
    return "none"


def _dir_state(path: Path) -> str:
    if is_link_or_reparse(path):
        return "symlink"
    if path.is_dir():
        return "present"
    return "missing"


def _first_present(root: Path, names: tuple[str, ...]) -> str | None:
    for name in names:
        if safe_project_file(root, name) is not None:
            return name
    return None


def _read_bounded(path: Path | None, limit: int) -> str | None:
    if path is None:
        return None
    try:
        if path.stat().st_nlink > 1:
            return None
        with path.open("rb") as stream:
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            return None
        return raw.decode("utf-8")
    except (OSError, UnicodeError):
        return None


def _package_json_has_deps(root: Path) -> bool:
    body = _read_bounded(safe_project_file(root, "package.json"), 65_536)
    if not body:
        return False
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        return False
    if not isinstance(data, dict):
        return False
    return any(
        isinstance(data.get(key), dict) and bool(data[key])
        for key in ("dependencies", "devDependencies", "optionalDependencies")
    )


def _lockfile_tarballs(root: Path, lockfile: str | None) -> list[str] | None:
    if lockfile != "package-lock.json":
        return None
    body = _read_bounded(safe_project_file(root, lockfile), _MAX_LOCKFILE_BYTES)
    if not body:
        return None
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict):
        return None
    packages = data.get("packages")
    if not isinstance(packages, dict):
        return None
    urls: set[str] = set()
    for entry in packages.values():
        if isinstance(entry, dict):
            resolved = entry.get("resolved")
            if isinstance(resolved, str) and resolved.startswith(("http://", "https://")):
                urls.add(resolved)
    return sorted(urls)


def _lockfile_has_packages(root: Path, lockfile: str) -> bool:
    urls = _lockfile_tarballs(root, lockfile)
    if urls is not None:
        return bool(urls)
    return _package_json_has_deps(root)


def _npmrc_cache(root: Path) -> str | None:
    body = _read_bounded(safe_project_file(root, ".npmrc"), _MAX_NPMRC_BYTES)
    if not body:
        return None
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", ";")):
            continue
        key, sep, value = stripped.partition("=")
        if sep and key.strip() == "cache":
            raw = value.strip().strip("'\"")
            if validate_relative_path(raw) is not None:
                return raw
    return None


def _npm_cache_status(root: Path, cache_rel: str, lockfile: str | None) -> dict[str, object]:
    cache_path = root / cache_rel
    if is_link_or_reparse(cache_path):
        return {"path": cache_rel, "status": "symlink"}
    if not cache_path.is_dir():
        return {"path": cache_rel, "status": "absent"}
    index_dir = cache_path / "_cacache" / "index-v5"
    if is_link_or_reparse(index_dir):
        return {"path": cache_rel, "status": "symlink"}
    if not index_dir.is_dir():
        return {"path": cache_rel, "status": "absent"}
    tarballs = _lockfile_tarballs(root, lockfile)
    if not tarballs:
        return {"path": cache_rel, "status": "present"}
    needed = set(tarballs)
    matched: set[str] = set()
    seen_files = 0
    seen_bytes = 0
    truncated = False
    for dirpath, dirnames, filenames in os.walk(index_dir, followlinks=False):
        current = Path(dirpath)
        if is_link_or_reparse(current):
            dirnames[:] = []
            continue
        dirnames[:] = sorted(name for name in dirnames if not is_link_or_reparse(current / name))
        for name in sorted(filenames):
            seen_files += 1
            if seen_files > _MAX_CACHE_INDEX_FILES or seen_bytes >= _MAX_CACHE_INDEX_BYTES:
                truncated = True
                break
            entry = current / name
            if is_link_or_reparse(entry) or not entry.is_file():
                continue
            try:
                raw = entry.read_bytes()[:65_536]
            except OSError:
                continue
            seen_bytes += len(raw)
            text = raw.decode("utf-8", errors="ignore")
            for url in list(needed - matched):
                if url in text:
                    matched.add(url)
        if truncated or len(matched) == len(needed):
            break
    required = len(needed)
    cached = len(matched)
    if cached == required:
        status = "complete"
    elif truncated:
        status = "unverified"
    elif cached == 0:
        status = "absent"
    else:
        status = "partial"
    return {"path": cache_rel, "status": status, "cached": cached, "required": required}


def _browser_status(
    root: Path,
    exists_fn,
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
) -> str:
    environ = os.environ if env is None else env
    plat = sys.platform if platform_name is None else platform_name
    env_browser = environ.get("OWLOG_BROWSER_PATH") or environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH")
    if env_browser and exists_fn(env_browser):
        return "present"
    if plat == "darwin":
        candidates = _DARWIN_BROWSERS
    elif plat == "win32":
        candidates = windows_browser_candidates(environ)
    else:
        candidates = _LINUX_BROWSERS
    if any(exists_fn(path) for path in candidates):
        return "present"
    cache_dirs = windows_playwright_cache_dirs(root, environ) if plat == "win32" else (root / ".cache" / "ms-playwright",)
    for local_pw in cache_dirs:
        if local_pw.is_dir() and not is_link_or_reparse(local_pw):
            try:
                if any(local_pw.iterdir()):
                    return "present"
            except OSError:
                pass
    return "absent"


def _python_external_deps(root: Path) -> bool:
    if _first_present(root, ("poetry.lock", "uv.lock", "requirements.txt", "Pipfile")) is not None:
        return True
    body = _read_bounded(safe_project_file(root, "pyproject.toml"), 65_536)
    if not body:
        return False
    try:
        data = tomllib.loads(body)
    except (tomllib.TOMLDecodeError, ValueError):
        return False
    if not isinstance(data, dict):
        return False
    project = data.get("project")
    if isinstance(project, dict):
        deps = project.get("dependencies")
        if isinstance(deps, list) and any(isinstance(item, str) and item.strip() for item in deps):
            return True
    tool = data.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    if isinstance(poetry, dict) and isinstance(poetry.get("dependencies"), dict):
        others = [name for name in poetry["dependencies"] if name.casefold() != "python"]
        if others:
            return True
    return False
