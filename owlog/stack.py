"""Read-only project technology detection.

Manifests and distinctive file groups are evidence. One ambiguous source
file is not. File bytes are read only for an allowlisted manifest or the
README. Remote content is never involved.
"""

from __future__ import annotations

import json
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from owlog.context import DENY_DIRS, safe_project_file
from owlog.errors import Exit, OwlogError
from owlog.identity import tracked_files
from owlog.platform_compat import is_link_or_reparse, validate_relative_path

MAX_FILES = 2000
MAX_PACKAGES = 20
MAX_MANIFEST_BYTES = 65_536
MAX_README_CHARS = 2_000


def excluded_project_names() -> frozenset[str]:
    """Return user-configured directory names excluded via OWLOG_EXCLUDE_PROJECTS."""
    raw = os.environ.get("OWLOG_EXCLUDE_PROJECTS", "")
    if not raw.strip():
        return frozenset()
    return frozenset(part.strip().casefold() for part in raw.split(",") if part.strip())
_READ_NAMES = frozenset(
    {
        "pyproject.toml",
        "setup.cfg",
        "requirements.txt",
        "pipfile",
        "package.json",
        "tsconfig.json",
        "next.config.js",
        "next.config.mjs",
        "next.config.ts",
        "pubspec.yaml",
        "project.godot",
        "cargo.toml",
        "go.mod",
        "pom.xml",
        "build.gradle",
        "build.gradle.kts",
        "package.swift",
        "podfile",
        "projectversion.txt",
    }
)
_LOCK_NAMES = frozenset(
    {
        "poetry.lock",
        "uv.lock",
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "cargo.lock",
        "pubspec.lock",
        "go.sum",
        "package.resolved",
        "packages.lock.json",
    }
)
_JS_PACKAGES = {
    "react": "react",
    "next": "nextjs",
    "phaser": "phaser",
    "babylonjs": "babylonjs",
    "@babylonjs/core": "babylonjs",
    "typescript": "typescript",
}


@dataclass(frozen=True)
class Technology:
    name: str
    version: str | None
    confidence: str
    evidence: tuple[str, ...]
    package: str


@dataclass(frozen=True)
class Stack:
    root: str
    mode: str
    purpose: str
    packages: tuple[str, ...]
    technologies: tuple[Technology, ...]
    files_considered: int
    truncated: bool
    skipped_symlink: int
    skipped_secret: int
    skipped_generated: int


def detect(root: Path, *, include_purpose: bool = True) -> Stack:
    """Detect technologies in `root`. Does not write and does not follow symlinks."""
    resolved = _directory(root)
    _refuse_scope(resolved)
    rels, mode, skipped, truncated = _inventory(resolved)
    packages = _packages(rels)
    technologies: list[Technology] = []
    for package in packages:
        technologies.extend(_package_technologies(resolved, package, rels))
    technologies.sort(key=lambda item: (item.package, item.name, item.confidence, item.evidence))
    return Stack(
        root=str(resolved),
        mode=mode,
        purpose=_purpose(resolved) if include_purpose else "unknown",
        packages=packages,
        technologies=tuple(technologies),
        files_considered=len(rels),
        truncated=truncated or len(packages) >= MAX_PACKAGES,
        skipped_symlink=skipped["symlink"],
        skipped_secret=skipped["secret"],
        skipped_generated=skipped["generated"],
    )


def _directory(root: Path) -> Path:
    if not root.exists() or not root.is_dir():
        raise OwlogError(Exit.PATH, "Directory does not exist.")
    if is_link_or_reparse(root):
        raise OwlogError(Exit.PATH, "Refusing a symlinked project directory.")
    resolved = root.resolve()
    if resolved == Path(resolved.anchor):
        raise OwlogError(Exit.PATH, "Refusing the filesystem root.")
    return resolved


def _refuse_scope(root: Path) -> None:
    excluded = excluded_project_names()
    if excluded and any(part.casefold() in excluded for part in root.parts):
        raise OwlogError(Exit.PATH, "That project is out of scope for skill discovery.")


def _inventory(root: Path) -> tuple[list[str], str, dict[str, int], bool]:
    skipped = {"symlink": 0, "secret": 0, "generated": 0}
    tracked = tracked_files(root)
    truncated = False
    if tracked is None:
        mode = "walk"
        rels = _walk(root, skipped)
    else:
        mode = "git"
        rels = []
        for relative in tracked:
            if _skip(root, relative, skipped):
                continue
            rels.append(relative)
            if len(rels) >= MAX_FILES:
                truncated = True
                break
    if len(rels) >= MAX_FILES:
        truncated = True
    return rels, mode, skipped, truncated


def _walk(root: Path, skipped: dict[str, int]) -> list[str]:
    kept: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        if is_link_or_reparse(current):
            skipped["symlink"] += 1
            dirnames[:] = []
            continue
        safe_dirs: list[str] = []
        for name in sorted(dirnames):
            if name in DENY_DIRS or name.startswith("."):
                continue
            if is_link_or_reparse(current / name):
                skipped["symlink"] += 1
                continue
            safe_dirs.append(name)
        dirnames[:] = safe_dirs
        for name in sorted(filenames):
            relative = (current / name).relative_to(root).as_posix()
            if _skip(root, relative, skipped):
                continue
            kept.append(relative)
            if len(kept) >= MAX_FILES:
                return kept
    return kept


def _skip(root: Path, relative: str, skipped: dict[str, int]) -> bool:
    parts = validate_relative_path(relative)
    if parts is None:
        return True
    if any(part in DENY_DIRS for part in parts):
        skipped["generated"] += 1
        return True
    name = parts[-1]
    if _secret_name(name):
        skipped["secret"] += 1
        return True
    current = root
    for part in parts:
        current = current / part
        if is_link_or_reparse(current):
            skipped["symlink"] += 1
            return True
    if safe_project_file(root, relative) is None:
        return True
    return False


def _secret_name(name: str) -> bool:
    folded = name.casefold()
    if folded in {".env", "id_rsa", "id_ed25519", "credentials.json", "secrets.json"}:
        return True
    if folded.startswith(".env.") or folded.endswith((".pem", ".key")):
        return True
    return False


def _packages(rels: list[str]) -> tuple[str, ...]:
    found: list[str] = ["."]
    for relative in rels:
        path = Path(relative)
        if path.name.casefold() not in _READ_NAMES and path.name.casefold() not in _LOCK_NAMES:
            if not _is_project_marker(path):
                continue
        package = path.parent.as_posix() if str(path.parent) != "." else "."
        if package not in found:
            found.append(package)
        if len(found) >= MAX_PACKAGES:
            break
    return tuple(found)


def _is_project_marker(path: Path) -> bool:
    return path.name == "project.pbxproj" or path.name.casefold() == "projectversion.txt"


def _package_technologies(root: Path, package: str, rels: list[str]) -> list[Technology]:
    prefix = "" if package == "." else package + "/"
    owned = [rel for rel in rels if rel == package or rel.startswith(prefix)]
    # A nested manifest belongs to its own package, not the parent.
    nested = {item for item in _packages(rels) if item != package and item.startswith(prefix)}
    files = []
    for rel in owned:
        parent = Path(rel).parent.as_posix() if str(Path(rel).parent) != "." else "."
        if any(parent == item or parent.startswith(item + "/") for item in nested):
            continue
        files.append(rel)
    names = {Path(rel).name.casefold(): rel for rel in files}
    found: dict[str, Technology] = {}

    def add(name: str, version: str | None, confidence: str, evidence: str) -> None:
        current = found.get(name)
        if current is None or (current.confidence != "high" and confidence == "high"):
            found[name] = Technology(name, version, confidence, (evidence,), package)
        elif current.version is None and version is not None and current.confidence == confidence:
            found[name] = Technology(name, version, confidence, current.evidence + (evidence,), package)
        elif evidence not in current.evidence:
            found[name] = Technology(
                current.name,
                current.version,
                current.confidence,
                current.evidence + (evidence,),
                package,
            )

    text = {key: _read_manifest(root, names[key]) for key in names if key in _READ_NAMES}
    if "pyproject.toml" in names or "setup.cfg" in names or "requirements.txt" in names or "pipfile" in names:
        add("python", _python_version(text.get("pyproject.toml")), "high", _evidence_name(names, "pyproject.toml", "setup.cfg", "requirements.txt", "pipfile"))
    elif "poetry.lock" in names or "uv.lock" in names:
        add("python", None, "high", _evidence_name(names, "poetry.lock", "uv.lock"))
    if "package.json" in names:
        add("nodejs", _node_version(text.get("package.json")), "high", names["package.json"])
        _from_package_json(text.get("package.json"), names["package.json"], add)
    if any(name in names for name in ("package-lock.json", "pnpm-lock.yaml", "yarn.lock")) and "nodejs" not in found:
        add("nodejs", None, "high", _evidence_name(names, "package-lock.json", "pnpm-lock.yaml", "yarn.lock"))
    if "tsconfig.json" in names and "typescript" not in found:
        add("typescript", None, "medium", names["tsconfig.json"])
    if any(name in names for name in ("next.config.js", "next.config.mjs", "next.config.ts")):
        add("nextjs", None, "high", _evidence_name(names, "next.config.js", "next.config.mjs", "next.config.ts"))
    if "pubspec.yaml" in names:
        _from_pubspec(text.get("pubspec.yaml"), names["pubspec.yaml"], add)
    if "project.godot" in names:
        version = _godot_version(text.get("project.godot"))
        add("godot", version, "high", names["project.godot"])
        add("gdscript", version, "high", names["project.godot"])
    if "cargo.toml" in names:
        add("rust", _cargo_version(text.get("cargo.toml")), "high", names["cargo.toml"])
    if "go.mod" in names:
        add("go", _go_version(text.get("go.mod")), "high", names["go.mod"])
    if "pom.xml" in names:
        add("java", None, "high", names["pom.xml"])
        if text.get("pom.xml") and "kotlin" in text["pom.xml"].casefold():
            add("kotlin", None, "high", names["pom.xml"])
    if "build.gradle" in names or "build.gradle.kts" in names:
        gradle_name = "build.gradle.kts" if "build.gradle.kts" in names else "build.gradle"
        body = text.get(gradle_name) or ""
        if gradle_name.endswith(".kts") or "kotlin" in body.casefold():
            add("kotlin", None, "high", names[gradle_name])
        add("java", None, "high", names[gradle_name])
    if "package.swift" in names:
        add("swift", None, "high", names["package.swift"])
        if text.get("package.swift") and ".ios" in text["package.swift"].casefold():
            add("ios", None, "high", names["package.swift"])
    if "podfile" in names:
        add("ios", None, "high", names["podfile"])
    if "projectversion.txt" in names:
        add("unity", _unity_version(text.get("projectversion.txt")), "high", names["projectversion.txt"])
        add("csharp", _unity_version(text.get("projectversion.txt")), "high", names["projectversion.txt"])
    if any(rel.endswith(".xcodeproj/project.pbxproj") for rel in files):
        add("ios", None, "medium", next(rel for rel in files if rel.endswith(".xcodeproj/project.pbxproj")))
    _from_suffixes(files, found, add)
    return list(found.values())


def _evidence_name(names: dict[str, str], *keys: str) -> str:
    for key in keys:
        if key in names:
            return names[key]
    return keys[0]


def _from_suffixes(files: list[str], found: dict[str, Technology], add) -> None:
    counts: dict[str, int] = {}
    for rel in files:
        suffix = Path(rel).suffix.casefold()
        counts[suffix] = counts.get(suffix, 0) + 1
    if counts.get(".py", 0) >= 3 and "python" not in found:
        add("python", None, "medium", f"{counts['.py']} .py files")
    if counts.get(".gd", 0) >= 3 and "gdscript" not in found:
        add("gdscript", None, "medium", f"{counts['.gd']} .gd files")
        add("godot", None, "medium", f"{counts['.gd']} .gd files")
    if counts.get(".dart", 0) >= 3 and "dart" not in found:
        add("dart", None, "medium", f"{counts['.dart']} .dart files")
    if counts.get(".go", 0) >= 3 and "go" not in found:
        add("go", None, "medium", f"{counts['.go']} .go files")
    if counts.get(".rs", 0) >= 3 and "rust" not in found:
        add("rust", None, "medium", f"{counts['.rs']} .rs files")
    if counts.get(".kt", 0) >= 3 and "kotlin" not in found:
        add("kotlin", None, "medium", f"{counts['.kt']} .kt files")
    if counts.get(".swift", 0) >= 3 and "swift" not in found:
        add("swift", None, "medium", f"{counts['.swift']} .swift files")
    if counts.get(".java", 0) >= 3 and "java" not in found:
        add("java", None, "medium", f"{counts['.java']} .java files")


def _from_package_json(body: str | None, evidence: str, add) -> None:
    if not body:
        return
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return
    if not isinstance(data, dict):
        return
    deps: dict[str, str] = {}
    for key in ("dependencies", "devDependencies"):
        raw = data.get(key)
        if isinstance(raw, dict):
            for name, value in raw.items():
                if isinstance(name, str) and isinstance(value, str):
                    deps[name] = value
    for package, technology in _JS_PACKAGES.items():
        if package in deps:
            add(technology, _clean_version(deps[package]), "high", evidence)
    if "typescript" not in deps and "javascript" not in deps:
        add("javascript", None, "medium", evidence)


def _from_pubspec(body: str | None, evidence: str, add) -> None:
    flutter = False
    sdk = None
    if body:
        for line in body.splitlines():
            stripped = line.strip()
            if stripped.startswith("sdk:") and "flutter" in stripped:
                flutter = True
            if stripped.startswith("sdk:") and sdk is None and "flutter" not in stripped:
                sdk = stripped.split(":", 1)[1].strip().strip("'\"")
            if stripped == "flutter:":
                flutter = True
    if flutter:
        add("flutter", _first_number(sdk), "high", evidence)
        add("dart", _first_number(sdk), "high", evidence)
    else:
        add("dart", _first_number(sdk), "high", evidence)


def _read_manifest(root: Path, relative: str) -> str | None:
    path = safe_project_file(root, relative)
    if path is None:
        return None
    try:
        if path.stat().st_nlink != 1:
            return None
        with path.open("rb") as stream:
            data = stream.read(MAX_MANIFEST_BYTES + 1)
        return data.decode("utf-8") if len(data) <= MAX_MANIFEST_BYTES else None
    except (OSError, UnicodeError):
        return None


_PLAYWRIGHT_CONFIGS = (
    "playwright.config.ts",
    "playwright.config.js",
    "playwright.config.mjs",
    "playwright.config.cjs",
)
_YANDEX_EXACT = frozenset({"ysdk", "yandex-sdk", "yandex-games-sdk", "@types/ysdk"})
_YANDEX_SUFFIXES = ("/yandex-sdk", "/yandex-games-sdk", "/ysdk")


def _is_yandex_sdk_name(name: str) -> bool:
    folded = name.strip().casefold()
    return folded in _YANDEX_EXACT or folded.endswith(_YANDEX_SUFFIXES)


def package_dependencies(stack: Stack, names: frozenset[str]) -> dict[str, set[str]]:
    """Return curated dependency matches grouped by detected package root."""
    root = Path(stack.root)
    grouped: dict[str, set[str]] = {}
    for package in stack.packages:
        matched: set[str] = set()
        for filename in ("package.json", "pyproject.toml", "requirements.txt"):
            body = _read_manifest(root, (Path(package) / filename).as_posix())
            if not body:
                continue
            try:
                if filename == "package.json":
                    data = json.loads(body)
                    if isinstance(data, dict):
                        for section in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
                            dependencies = data.get(section)
                            if isinstance(dependencies, dict):
                                matched.update(names.intersection(dependencies))
                    continue
                if filename == "pyproject.toml":
                    data = tomllib.loads(body)
                    project = data.get("project")
                    tool = data.get("tool")
                    poetry = tool.get("poetry") if isinstance(tool, dict) else None
                    if isinstance(poetry, dict) and isinstance(poetry.get("dependencies"), dict):
                        matched.update(names.intersection(poetry["dependencies"]))
                    entries = [project.get("dependencies")] if isinstance(project, dict) else []
                    for extras in (project.get("optional-dependencies") if isinstance(project, dict) else None,
                                   data.get("dependency-groups")):
                        if isinstance(extras, dict):
                            entries.extend(extras.values())
                else:
                    entries = [body.splitlines()]
                for group in entries:
                    if not isinstance(group, list):
                        continue
                    for entry in group:
                        if not isinstance(entry, str):
                            continue
                        match = re.match(r"\s*([a-zA-Z0-9][a-zA-Z0-9._-]*)(?=\s|[!<>=~;\[@]|$)", entry)
                        if match and match[1].casefold() in names:
                            matched.add(match[1].casefold())
            except (ValueError, RecursionError):
                continue
        if matched:
            grouped[package] = matched
    return grouped


def known_dependencies(stack: Stack, names: frozenset[str]) -> set[str]:
    """Check for a curated set of dependencies within the detected package roots."""
    found: set[str] = set()
    for matched in package_dependencies(stack, names).values():
        found.update(matched)
    return found


def local_capabilities(stack: Stack) -> dict[str, tuple[str, ...]]:
    """Detect local platform adapters, workspace layout and test runners from manifests."""
    root = Path(stack.root)
    found: dict[str, set[str]] = {}
    for package in stack.packages:
        body = _read_manifest(root, (Path(package) / "package.json").as_posix())
        if body:
            try:
                data = json.loads(body)
            except (ValueError, RecursionError):
                data = None
            if isinstance(data, dict):
                if package == "." and isinstance(data.get("workspaces"), (list, dict)) and data.get("workspaces"):
                    found.setdefault("workspaces", set()).add(".")
                pkg_name = data.get("name")
                if isinstance(pkg_name, str) and _is_yandex_sdk_name(pkg_name):
                    found.setdefault("yandex-sdk", set()).add(package)
                for section in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
                    deps = data.get(section)
                    if not isinstance(deps, dict):
                        continue
                    for dep_name in deps:
                        if not isinstance(dep_name, str):
                            continue
                        if _is_yandex_sdk_name(dep_name):
                            found.setdefault("yandex-sdk", set()).add(package)
                        if dep_name in {"playwright", "@playwright/test"}:
                            found.setdefault("playwright", set()).add(package)
        for cfg in _PLAYWRIGHT_CONFIGS:
            rel = cfg if package == "." else f"{package}/{cfg}"
            if safe_project_file(root, rel) is not None:
                found.setdefault("playwright", set()).add(package)
                break
    return {key: tuple(sorted(values)) for key, values in sorted(found.items())}


def _python_version(body: str | None) -> str | None:
    if not body:
        return None
    try:
        data = tomllib.loads(body)
    except tomllib.TOMLDecodeError:
        return None
    project = data.get("project")
    if isinstance(project, dict) and isinstance(project.get("requires-python"), str):
        return project["requires-python"]
    return None


def _node_version(body: str | None) -> str | None:
    if not body:
        return None
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return None
    engines = data.get("engines") if isinstance(data, dict) else None
    if isinstance(engines, dict) and isinstance(engines.get("node"), str):
        return engines["node"]
    return None


def _cargo_version(body: str | None) -> str | None:
    if not body:
        return None
    try:
        data = tomllib.loads(body)
    except tomllib.TOMLDecodeError:
        return None
    package = data.get("package")
    if isinstance(package, dict) and isinstance(package.get("rust-version"), str):
        return package["rust-version"]
    return None


def _go_version(body: str | None) -> str | None:
    if not body:
        return None
    for line in body.splitlines():
        if line.startswith("go "):
            parts = line.split()
            if len(parts) >= 2:
                return parts[1]
    return None


def _godot_version(body: str | None) -> str | None:
    """Map Godot's config_version. 5 means Godot 4. 4 means Godot 3."""
    if not body:
        return None
    for line in body.splitlines():
        if line.startswith("config_version="):
            raw = line.split("=", 1)[1].strip()
            if raw == "5":
                return "4"
            if raw == "4":
                return "3"
            return None
    return None


def _unity_version(body: str | None) -> str | None:
    if not body:
        return None
    for line in body.splitlines():
        if line.startswith("m_EditorVersion:"):
            return line.split(":", 1)[1].strip() or None
    return None


def _purpose(root: Path) -> str:
    path = safe_project_file(root, "README.md")
    if path is None:
        return "unknown"
    try:
        if path.stat().st_size > MAX_MANIFEST_BYTES:
            text = path.read_text(encoding="utf-8")[:MAX_README_CHARS]
        else:
            text = path.read_text(encoding="utf-8")[:MAX_README_CHARS]
    except (OSError, UnicodeError):
        return "unknown"
    from owlog.security import looks_like_credential

    if looks_like_credential(text):
        return "withheld"
    for line in text.splitlines():
        stripped = line.strip().lstrip("#").strip()
        if stripped:
            return stripped[:160]
    return "unknown"


def _clean_version(value: str) -> str | None:
    cleaned = value.strip().lstrip("^~>=< ")
    if not cleaned or any(char in cleaned for char in " \n'\"{}"):
        return None
    return cleaned


def _first_number(value: str | None) -> str | None:
    if not value:
        return None
    digits = []
    started = False
    for char in value:
        if char.isdigit() or (started and char == "."):
            digits.append(char)
            started = True
        elif started:
            break
    return "".join(digits) or None
