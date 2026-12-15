"""Read-only repository evidence, pointer validation, and bounded workspace inventory.

All paths and symbols come from verified project files or stored records; this
module never invents paths or symbols, never executes repository code, never
follows symlinks, and never reads outside the project root.
"""

from __future__ import annotations

import ast
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from owlog.context import DENY_DIRS, _binary, _credential_name, safe_project_file
from owlog.errors import Exit, OwlogError
from owlog.identity import tracked_files
from owlog.markdown import Record
from owlog.platform_compat import is_link_or_reparse, validate_relative_path
from owlog.security import SECRET_MESSAGE, looks_like_credential
from owlog.stack import Stack, _read_manifest

MAX_RECORD_FILES = 16
MAX_FILE_REF_CHARS = 200
MAX_SCAN_FILES = 200
MAX_SYMBOL_FILES = 60
MAX_SOURCE_BYTES = 65_536

_EXTRA_CREDENTIAL_NAMES = frozenset({".netrc", ".npmrc", ".pypirc", "secrets.yaml", "secrets.yml", "credentials.yaml", "credentials.yml"})
_SAFE_REL_RE = re.compile(r"^[A-Za-z0-9._/@+-]+$")
_PATH_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_./~\\@-])"
    r"((?:\.{0,2}/)?(?:[A-Za-z0-9._-]+/)+[A-Za-z0-9._-]+(?:\.[A-Za-z0-9_-]+)?|"
    r"[A-Za-z0-9._-]+\.(?:py|ts|tsx|js|jsx|mjs|cjs|go|rs|java|kt|swift|dart|md|json|toml|ya?ml|ini|cfg|sql|sh))"
    r"(?![A-Za-z0-9_/-])"
)
_ENUM_SEGMENT_RE = re.compile(r"^[A-Z0-9_-]+$")
_CAMEL_SYM_RE = re.compile(r"\b([A-Z][a-z0-9]+[A-Z][A-Za-z0-9]*|[a-z]+[A-Z][A-Za-z0-9]*)\b")
_SNAKE_SYM_RE = re.compile(r"\b([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\b")
_CALL_SYM_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]{2,60})\s*\(")
_BACKTICK_SYM_RE = re.compile(r"`([A-Za-z_][A-Za-z0-9_.]{2,60})`")

_JS_EXPORT_RE = re.compile(
    r"^\s*export\s+(?:default\s+)?(?:declare\s+)?(?:async\s+)?"
    r"(?:function|class|const|let|var|interface|type|enum)\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.MULTILINE,
)
_JS_TOP_DEF_RE = re.compile(
    r"^(?:async\s+)?(?:function|class)\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.MULTILINE,
)
_GO_RUST_DEF_RE = re.compile(
    r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:fn|func|struct|trait|enum|interface|type|class)\s+"
    r"(?:\([^)]*\)\s*)?([A-Za-z_][A-Za-z0-9_]*)",
    re.MULTILINE,
)

_IGNORED_SYMBOLS = frozenset(
    {
        "owlog",
        "markdown",
        "sqlite",
        "python",
        "typescript",
        "javascript",
        "nodejs",
        "react",
        "playwright",
        "phaser",
        "babylon",
        "babylonjs",
        "godot",
        "unity",
        "flutter",
        "nextjs",
        "vite",
        "pytest",
        "unittest",
        "vitest",
        "github",
        "yandex",
        "oauth",
        "mock",
        "json",
        "csv",
        "http",
        "https",
        "html",
        "css",
        "utf",
        "ascii",
        "todo",
        "fixme",
        "true",
        "false",
        "none",
        "null",
        "self",
        "this",
        "return",
        "import",
        "export",
        "default",
        "const",
        "function",
        "class",
        "interface",
        "readonly",
        "string",
        "number",
        "boolean",
        "object",
        "array",
        "promise",
        "record",
        "error",
        "valueerror",
        "typeerror",
        "runtimeerror",
        "path",
        "dict",
        "list",
        "tuple",
        "set",
        "str",
        "int",
        "float",
        "bool",
        "bytes",
        "any",
        "void",
        "unknown",
        "source",
        "trust",
        "confirmed",
        "observed",
        "agent",
        "user",
        "project",
        "global",
        "token_estimate",
        "token_method",
        "budget_chars",
        "budget_exceeded",
        "latency_ms",
        "content_hash",
        "valid_to",
        "created_at",
        "updated_at",
        "node_modules",
        "package_json",
    }
)

_SOURCE_SUFFIXES = frozenset({".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs", ".java", ".kt", ".swift", ".dart"})
_TEXT_DOC_SUFFIXES = frozenset({".md", ".txt", ".json", ".toml", ".yaml", ".yml", ".ini", ".cfg", ".sql", ".sh"})
_KNOWN_CONFIG_NAMES = (
    "package.json",
    "playwright.config.ts",
    "playwright.config.js",
    "playwright.config.mjs",
    "playwright.config.cjs",
    "tsconfig.json",
    "vite.config.ts",
    "vite.config.js",
    "vite.config.mjs",
    "vitest.config.ts",
    "vitest.config.js",
    "pyproject.toml",
    "pytest.ini",
    "setup.cfg",
    "Cargo.toml",
    "go.mod",
    "pubspec.yaml",
    "project.godot",
)
_STOP_TASK_WORDS = frozenset(
    {
        "a", "an", "the", "and", "or", "for", "with", "from", "into", "in", "on", "of", "to", "by",
        "is", "are", "be", "that", "this", "use", "using", "only", "read", "add", "build", "create",
        "implement", "plan", "prepare", "concrete", "feature", "existing", "mode", "without", "not",
        "no", "do", "files", "file", "code", "task", "project", "workspace", "local", "verified",
        "verify", "check", "report", "stop", "following", "automated",
    }
)


@dataclass(frozen=True)
class FilePointer:
    path: str
    symbols: tuple[str, ...] = ()
    from_metadata: bool = False


@dataclass(frozen=True)
class EvidenceSummary:
    verified: tuple[FilePointer, ...]
    stale_refs: tuple[str, ...]
    unverified_claims: tuple[str, ...]


def is_credential_path(relative: str) -> bool:
    """Return True if any segment looks like a secret/credential file or Owlog internal path."""
    parts = Path(relative).parts
    if not parts:
        return True
    for part in parts:
        folded = part.casefold()
        if part in DENY_DIRS or folded == ".owlog":
            return True
        if _credential_name(part) or folded in _EXTRA_CREDENTIAL_NAMES:
            return True
        if folded.endswith((".p12", ".pfx", ".jks", ".kdbx")):
            return True
        if folded.startswith("secret") and Path(part).suffix.casefold() in {".json", ".yaml", ".yml", ".toml", ".env"}:
            return True
        if folded.startswith("credential") and Path(part).suffix.casefold() in {".json", ".yaml", ".yml", ".toml", ".env"}:
            return True
    return False


def normalize_relative_file(raw: str) -> str | None:
    """Return a clean POSIX project-relative file path, or None if unsafe/invalid."""
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    if not cleaned or len(cleaned) > MAX_FILE_REF_CHARS:
        return None
    cleaned = cleaned.rstrip("/")
    parts = validate_relative_path(cleaned)
    if parts is None:
        return None
    joined = "/".join(parts)
    if not _SAFE_REL_RE.fullmatch(joined):
        return None
    if is_credential_path(joined):
        return None
    if looks_like_credential(joined):
        return None
    return joined


def validate_file_refs(raw_files: list[str] | tuple[str, ...], *, project_root: Path | None = None) -> tuple[str, ...]:
    """Validate optional `--file` metadata for `owlog remember`. Refuses unsafe paths/symlinks."""
    if len(raw_files) > MAX_RECORD_FILES:
        raise OwlogError(Exit.USAGE, f"At most {MAX_RECORD_FILES} file references per record.")
    resolved_root = project_root.resolve() if project_root is not None and project_root.exists() else None
    seen: list[str] = []
    for item in raw_files:
        if looks_like_credential(item):
            raise OwlogError(Exit.SECRET, SECRET_MESSAGE)
        normalized = normalize_relative_file(item)
        if normalized is None:
            raise OwlogError(
                Exit.PATH,
                f"Refused unsafe or non-relative file reference: {item!r}. Use safe project-relative paths only.",
            )
        if resolved_root is not None:
            _refuse_symlink_chain(resolved_root, normalized)
        if normalized not in seen:
            seen.append(normalized)
    return tuple(seen)


def _refuse_symlink_chain(resolved_root: Path, relative: str) -> None:
    current = resolved_root
    for part in Path(relative).parts:
        current = current / part
        if is_link_or_reparse(current):
            raise OwlogError(Exit.PATH, f"Refused symlinked file reference: {relative}")
        if current.exists():
            try:
                current.resolve().relative_to(resolved_root)
            except (OSError, ValueError) as exc:
                raise OwlogError(Exit.PATH, f"Refused file reference escaping project root: {relative}") from exc


def _has_symlink_component(resolved_root: Path, relative: str) -> bool:
    current = resolved_root
    for part in Path(relative).parts:
        current = current / part
        if is_link_or_reparse(current):
            return True
    return False


def _project_files(root: Path) -> list[str]:
    """List bounded, safe, non-symlink, non-credential project-relative files."""
    resolved = root.resolve()
    raw_seen: list[str] = []
    seen_set: set[str] = set()

    def add_raw(rel: str) -> None:
        if rel not in seen_set:
            seen_set.add(rel)
            raw_seen.append(rel)

    tracked = tracked_files(resolved)
    if tracked is not None:
        for rel in tracked:
            add_raw(rel)
            if len(raw_seen) >= MAX_SCAN_FILES * 2:
                break

    if len(raw_seen) < MAX_SCAN_FILES * 2:
        for dirpath, dirnames, filenames in os.walk(resolved, followlinks=False):
            current = Path(dirpath)
            if is_link_or_reparse(current):
                dirnames[:] = []
                continue
            dirnames[:] = sorted(
                name
                for name in dirnames
                if name not in DENY_DIRS
                and (not name.startswith(".") or name == ".agents")
                and not is_link_or_reparse(current / name)
            )
            for name in sorted(filenames):
                add_raw((current / name).relative_to(resolved).as_posix())
                if len(raw_seen) >= MAX_SCAN_FILES * 2:
                    break
            if len(raw_seen) >= MAX_SCAN_FILES * 2:
                break

    candidates: list[str] = []
    for rel in raw_seen:
        norm = normalize_relative_file(rel)
        if norm is None or _has_symlink_component(resolved, norm):
            continue
        checked = safe_project_file(resolved, norm)
        if checked is None:
            continue
        if _binary(checked):
            continue
        candidates.append(norm)
        if len(candidates) >= MAX_SCAN_FILES:
            break
    return candidates


def _file_symbols(root: Path, rel: str) -> tuple[str, ...]:
    """Extract defined class/function/export symbol names from one verified source file."""
    path = safe_project_file(root, rel)
    if path is None:
        return ()
    suffix = path.suffix.casefold()
    if suffix not in _SOURCE_SUFFIXES:
        return ()
    try:
        if path.stat().st_size > MAX_SOURCE_BYTES:
            return ()
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ()

    found: list[str] = []
    if suffix == ".py":
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return ()
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if not node.name.startswith("_"):
                    found.append(node.name)
                if isinstance(node, ast.ClassDef):
                    for child in node.body:
                        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and not child.name.startswith("_"):
                            found.append(child.name)
    elif suffix in {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}:
        for match in _JS_EXPORT_RE.finditer(text):
            found.append(match.group(1))
        if not found:
            for match in _JS_TOP_DEF_RE.finditer(text):
                found.append(match.group(1))
    else:
        for match in _GO_RUST_DEF_RE.finditer(text):
            found.append(match.group(1))
    return tuple(dict.fromkeys(found))[:24]


def _looks_like_enum_slash_token(token: str) -> bool:
    """Return True for slash-separated uppercase enum/method tokens like CLOSED/OPEN/HALF_OPEN."""
    if "/" not in token or "." in token:
        return False
    parts = token.split("/")
    if len(parts) < 2:
        return False
    return all(
        bool(part)
        and bool(_ENUM_SEGMENT_RE.fullmatch(part))
        and any("A" <= ch <= "Z" for ch in part)
        for part in parts
    )


def _extract_raw_path_candidates(text: str) -> list[str]:
    """Extract literal path-like strings from untrusted note text."""
    found: list[str] = []
    for match in _PATH_TOKEN_RE.finditer(text):
        token = match.group(1).strip("`'\"()[]{}<>").rstrip(".,;:")
        if not token or token.startswith("@"):
            continue
        start = match.start(1)
        # Ignore scoped npm package names like @scope/package-name.
        if start > 0 and text[start - 1] == "@":
            continue
        # Ignore URL paths or version strings like 3.14.6.
        if start >= 3 and text[max(0, start - 8) : start].endswith(("://", "http:", "https:")):
            continue
        if re.fullmatch(r"\d+(?:\.\d+)+", token):
            continue
        # Ignore slash-separated uppercase enum values like CLOSED/OPEN/HALF_OPEN or GET/POST.
        if _looks_like_enum_slash_token(token):
            continue
        found.append(token)
    return list(dict.fromkeys(found))


def _extract_symbol_candidates(text: str) -> tuple[list[str], set[str]]:
    """Extract literal code-like symbol identifiers from untrusted note text.

    Returns `(all_candidates, explicit_claims)`:
    - `all_candidates` includes plain-prose CamelCase so real repo classes/types still resolve.
    - `explicit_claims` holds symbols formatted explicitly as code (backticks, `name()`, dotted
      `Class.method`, or `snake_case`) so brand/product names in prose do not spam `unverified_claims`.
    """
    candidates: list[str] = []
    explicit: set[str] = set()
    # Strip URLs and file paths first so path segments aren't mistaken for symbols.
    stripped = _PATH_TOKEN_RE.sub(" ", text)
    for is_explicit, regex in (
        (True, _BACKTICK_SYM_RE),
        (True, _CALL_SYM_RE),
        (True, _SNAKE_SYM_RE),
        (False, _CAMEL_SYM_RE),
    ):
        for match in regex.finditer(stripped):
            raw = match.group(1)
            dotted = "." in raw
            parts = raw.split(".") if dotted else [raw]
            for part in parts:
                if len(part) < 3 or len(part) > 60:
                    continue
                if part.startswith("_") or part.isdigit():
                    continue
                if part.casefold() in _IGNORED_SYMBOLS:
                    continue
                has_shape = (
                    "_" in part
                    or (any(c.isupper() for c in part) and any(c.islower() for c in part))
                )
                if not has_shape and not (is_explicit and regex is _CALL_SYM_RE):
                    continue
                candidates.append(part)
                if is_explicit or dotted:
                    explicit.add(part)
    return list(dict.fromkeys(candidates)), explicit


def _is_unsafe_raw_ref(token: str) -> bool:
    cleaned = token.strip()
    if not cleaned:
        return True
    if cleaned.startswith(("/", "~")) or "\\" in cleaned or ".." in Path(cleaned).parts:
        return True
    if is_credential_path(cleaned) or looks_like_credential(cleaned):
        return True
    return False


def _looks_like_explicit_repo_path(token: str, *, resolved_root: Path | None = None) -> bool:
    """Return True if a safe token clearly names a repository file rather than prose."""
    suffix = Path(token).suffix.casefold()
    if suffix in (_SOURCE_SUFFIXES | _TEXT_DOC_SUFFIXES | {".html", ".css", ".scss", ".svelte", ".vue", ".lock"}):
        return True
    if "/" not in token:
        return False
    parts = token.split("/")
    if len(parts) >= 3:
        return True
    if resolved_root is not None and parts[0]:
        top = resolved_root / parts[0]
        if top.is_dir() and not is_link_or_reparse(top):
            return True
    return False


def resolve_memory_evidence(
    project_root: Path | None,
    records: list[Record],
    *,
    query_terms: set[str] | None = None,
    max_verified: int = 6,
    max_stale: int = 4,
    max_unverified: int = 4,
) -> EvidenceSummary:
    """Verify file and symbol pointers from matched records against `project_root`.

    Never invents paths or symbols. Distinguishes:
    - verified: safe files confirmed to exist in `project_root` (with verified symbols),
    - stale_refs: safe file references explicitly named in notes that do not exist,
    - unverified_claims: concrete symbols named in notes not defined in scanned repo files.
    """
    if project_root is None or not records or not project_root.exists() or not project_root.is_dir():
        return EvidenceSummary((), (), ())
    if is_link_or_reparse(project_root):
        return EvidenceSummary((), (), ())
    resolved_root = project_root.resolve()
    repo_files = _project_files(resolved_root)
    repo_set = set(repo_files)
    qterms = {t.casefold() for t in (query_terms or set()) if len(t) >= 2}

    verified_map: dict[str, set[str]] = {}
    meta_files: set[str] = set()
    stale: list[str] = []
    symbol_candidates: list[str] = []
    explicit_claims: set[str] = set()
    file_priority: dict[str, int] = {}

    def record_file_ref(raw_token: str, *, from_meta: bool, rank_idx: int) -> None:
        if _is_unsafe_raw_ref(raw_token):
            return
        norm = normalize_relative_file(raw_token)
        if norm is None:
            return
        # Explicitly check symlinks anywhere along path inside root.
        if _has_symlink_component(resolved_root, norm):
            return
        if safe_project_file(resolved_root, norm) is not None and norm in repo_set:
            verified_map.setdefault(norm, set())
            if from_meta:
                meta_files.add(norm)
            file_priority[norm] = min(file_priority.get(norm, 999), rank_idx)
        elif not from_meta and (resolved_root / norm).is_dir():
            # An existing project directory mentioned in prose is not a stale reference.
            return
        elif from_meta or _looks_like_explicit_repo_path(norm, resolved_root=resolved_root):
            # Also check if a bare filename (e.g. client.py) exists uniquely in repo_files.
            if "/" not in norm:
                matches = [f for f in repo_files if Path(f).name == norm]
                if len(matches) == 1:
                    verified_map.setdefault(matches[0], set())
                    if from_meta:
                        meta_files.add(matches[0])
                    file_priority[matches[0]] = min(file_priority.get(matches[0], 999), rank_idx)
                    return
            if norm not in stale:
                stale.append(norm)

    for idx, rec in enumerate(records):
        for fref in rec.files:
            record_file_ref(fref, from_meta=True, rank_idx=idx)
        text = f"{rec.title}\n{rec.body}"
        for raw_path in _extract_raw_path_candidates(text):
            record_file_ref(raw_path, from_meta=False, rank_idx=idx)
        extracted_syms, extracted_explicit = _extract_symbol_candidates(text)
        explicit_claims.update(extracted_explicit)
        for sym in extracted_syms:
            if sym not in symbol_candidates:
                symbol_candidates.append(sym)

    # Resolve symbol candidates strictly against verified repo source files.
    unverified: list[str] = []
    if symbol_candidates:
        # Prioritize source files (not tests first, then tests) bounded by MAX_SYMBOL_FILES.
        source_files = [
            f for f in repo_files if Path(f).suffix.casefold() in _SOURCE_SUFFIXES
        ]
        # Order: already-referenced files first, then non-test sources, then tests.
        source_files.sort(
            key=lambda f: (
                0 if f in verified_map else 1,
                1 if (f.startswith("tests/") or "/tests/" in f or Path(f).name.startswith("test_")) else 0,
                f,
            )
        )
        symbol_index: dict[str, list[str]] = {}
        for rel in source_files[:MAX_SYMBOL_FILES]:
            for sym in _file_symbols(resolved_root, rel):
                symbol_index.setdefault(sym, []).append(rel)

        verified_stems = {Path(rel).stem for rel in verified_map}
        for sym in symbol_candidates:
            holders = symbol_index.get(sym, [])
            if holders:
                # Prefer non-test definition file when symbol appears in both source and tests.
                non_tests = [h for h in holders if not (h.startswith("tests/") or Path(h).name.startswith("test_"))]
                chosen_files = non_tests[:2] if non_tests else holders[:1]
                for rel in chosen_files:
                    verified_map.setdefault(rel, set()).add(sym)
                    file_priority.setdefault(rel, 50)
            elif sym in explicit_claims and sym not in verified_stems:
                if sym not in unverified:
                    unverified.append(sym)

    def _pointer_sort_key(item: tuple[str, set[str]]) -> tuple[object, ...]:
        rel, syms = item
        path_words = set(re.findall(r"[a-z0-9]+", rel.casefold()))
        sym_words = set(re.findall(r"[a-z0-9]+", " ".join(syms).casefold()))
        q_overlap = len(qterms & (path_words | sym_words)) if qterms else 0
        is_src = rel.startswith(("src/", "services/", "packages/", "owlog/", "lib/", "app/", "cmd/", "pkg/"))
        is_test = rel.startswith("tests/") or Path(rel).name.startswith("test_")
        is_meta = rel in meta_files
        parent = Path(rel).parent.as_posix()
        return (
            0 if is_meta else 1,
            0 if is_src else (1 if is_test else 2),
            -q_overlap,
            0 if syms else 1,
            parent,
            file_priority.get(rel, 999),
            rel,
        )

    ordered = sorted(verified_map.items(), key=_pointer_sort_key)[:max_verified]
    verified = tuple(
        FilePointer(path=rel, symbols=tuple(sorted(syms)[:3]), from_metadata=rel in meta_files)
        for rel, syms in ordered
    )
    return EvidenceSummary(
        verified=verified,
        stale_refs=tuple(stale[:max_stale]),
        unverified_claims=tuple(unverified[:max_unverified]),
    )


def format_pointer(pointer: FilePointer) -> str:
    if pointer.symbols:
        return f"{pointer.path} ({', '.join(pointer.symbols)})"
    return pointer.path


def workspace_inventory(
    stack: Stack,
    task_text: str,
    *,
    installed_skills: list[dict] | None = None,
    memory_records: list[Record] | None = None,
    max_packages: int = 5,
    max_inspect: int = 6,
) -> dict:
    """Build a bounded, strictly offline, read-only local workspace capability inventory."""
    root = Path(stack.root)
    if is_link_or_reparse(root) or not root.is_dir():
        return {}
    resolved = root.resolve()
    repo_files = _project_files(resolved)
    repo_set = set(repo_files)
    raw_words = set(re.findall(r"[a-z0-9]+", task_text.casefold()))
    task_words = {w for w in raw_words if len(w) >= 2 and w not in _STOP_TASK_WORDS}
    # Add light singular forms for matching (e.g. exports -> export, tests -> test).
    expanded_words = set(task_words)
    for w in task_words:
        if len(w) > 4 and w.endswith("s"):
            expanded_words.add(w[:-1])

    # 1. Root package.json scripts, runners, and configs
    scripts: list[str] = []
    runners: list[str] = []
    configs: list[str] = []
    readiness_gaps: list[str] = []
    root_deps: dict[str, str] = {}
    has_react = False
    has_react_dom = False

    root_pkg_body = _read_manifest(resolved, "package.json")
    if root_pkg_body:
        try:
            root_pkg = json.loads(root_pkg_body)
        except (ValueError, RecursionError):
            root_pkg = None
        if isinstance(root_pkg, dict):
            raw_scripts = root_pkg.get("scripts")
            if isinstance(raw_scripts, dict):
                for sname in sorted(raw_scripts):
                    sval = raw_scripts[sname]
                    if isinstance(sname, str) and isinstance(sval, str) and not looks_like_credential(sval):
                        scripts.append(f"{sname}={sval[:48]}")
            for sec in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
                sec_map = root_pkg.get(sec)
                if isinstance(sec_map, dict):
                    for dname, dver in sec_map.items():
                        if isinstance(dname, str) and isinstance(dver, str):
                            root_deps[dname] = dver
                            if dname == "react":
                                has_react = True
                            if dname == "react-dom":
                                has_react_dom = True
            for tool in ("@playwright/test", "playwright", "vitest", "jest", "vite", "typescript", "pytest"):
                if tool in root_deps:
                    ver = root_deps[tool].strip().lstrip("^~>=< ")
                    runners.append(f"{tool}@{ver}" if ver and " " not in ver else tool)

    for cfg in _KNOWN_CONFIG_NAMES:
        if cfg in repo_set:
            configs.append(cfg)

    # Detect Python, Go, and Rust test runners when present
    has_py_tests = any(f.startswith("tests/") and f.endswith(".py") for f in repo_files)
    py_manifest = "\n".join(
        _read_manifest(resolved, name) or ""
        for name in ("pyproject.toml", "pytest.ini", "setup.cfg", "requirements.txt", "requirements-dev.txt")
    ).casefold()
    if "pytest" in py_manifest and "pytest" not in runners:
        runners.append("pytest")
    elif has_py_tests and "pytest" not in runners and "python unittest" not in runners:
        runners.append("python unittest")
    if "go.mod" in repo_set and "go test ./..." not in runners:
        runners.append("go test ./...")
    if "Cargo.toml" in repo_set and "cargo test" not in runners:
        runners.append("cargo test")

    # 2. Sub-packages inventory (packages/*, apps/*, etc.)
    raw_pkgs: list[dict] = []
    scope_counts: dict[str, int] = {}
    for pkg in stack.packages:
        if pkg == ".":
            continue
        pkg_norm = normalize_relative_file(pkg)
        if pkg_norm is None:
            continue
        pkg_json_rel = f"{pkg_norm}/package.json"
        pkg_name = pkg_norm
        exports_rel: list[str] = []
        key_deps: list[str] = []
        body = _read_manifest(resolved, pkg_json_rel)
        if body:
            try:
                pdata = json.loads(body)
            except (ValueError, RecursionError):
                pdata = None
            if isinstance(pdata, dict):
                if isinstance(pdata.get("name"), str) and pdata["name"].strip():
                    pkg_name = pdata["name"].strip()
                raw_exp = pdata.get("exports")
                if isinstance(raw_exp, str):
                    exports_rel.append(raw_exp)
                elif isinstance(raw_exp, dict):
                    for k, v in list(raw_exp.items())[:3]:
                        if isinstance(v, str):
                            exports_rel.append(f"{k}:{v}")
                for sec in ("dependencies", "peerDependencies", "devDependencies"):
                    sec_map = pdata.get(sec)
                    if isinstance(sec_map, dict):
                        for dname, dver in sec_map.items():
                            if not isinstance(dname, str) or not isinstance(dver, str):
                                continue
                            if dname == "react":
                                has_react = True
                            if dname == "react-dom":
                                has_react_dom = True
                            if dname in {"react", "react-dom", "next", "phaser", "babylonjs", "@babylonjs/core", "vite", "typescript"}:
                                ver = dver.strip().lstrip("^~>=< ")
                                key_deps.append(f"{dname}@{ver}" if ver else dname)

        if pkg_name.startswith("@") and "/" in pkg_name:
            scope_word = pkg_name[1:].split("/", 1)[0].casefold()
            if scope_word:
                scope_counts[scope_word] = scope_counts.get(scope_word, 0) + 1

        prefix = pkg_norm + "/"
        pkg_srcs = [
            f for f in repo_files
            if f.startswith(prefix) and Path(f).suffix.casefold() in _SOURCE_SUFFIXES
        ][:6]
        symbols: list[str] = []
        for sf in pkg_srcs:
            for sym in _file_symbols(resolved, sf):
                if sym not in symbols:
                    symbols.append(sym)
                if len(symbols) >= 6:
                    break
            if len(symbols) >= 6:
                break

        raw_pkgs.append(
            {
                "name": pkg_name,
                "path": pkg_norm,
                "deps": key_deps[:3],
                "exports": exports_rel[:2],
                "files": pkg_srcs[:4],
                "symbols": symbols[:5],
            }
        )

    # Ignore shared monorepo npm scopes (e.g. @beaconops/*) during relevance scoring so
    # naming one scoped package in --task does not score unrelated sibling packages.
    shared_scopes = {scope for scope, count in scope_counts.items() if count >= 2}
    scoring_words = expanded_words - shared_scopes
    mem_records = list(memory_records or ())
    mem_haystack = "\n".join(f"{r.title}\n{r.body}\n{' '.join(r.files)}" for r in mem_records).casefold()

    pkg_entries: list[tuple[tuple[int, int, str], dict]] = []
    for entry in raw_pkgs:
        unscoped_name = entry["name"].split("/", 1)[1] if entry["name"].startswith("@") and "/" in entry["name"] else entry["name"]
        haystack = set(
            re.findall(
                r"[a-z0-9]+",
                f"{unscoped_name} {entry['path']} {' '.join(entry['symbols'])} {' '.join(entry['deps'])} {' '.join(entry['files'])}".casefold(),
            )
        ) - shared_scopes
        overlap = len(scoring_words & haystack)
        mem_mentioned = bool(
            mem_haystack
            and (
                entry["name"].casefold() in mem_haystack
                or entry["path"].casefold() in mem_haystack
            )
        )
        entry["overlap"] = overlap
        entry["mem_mentioned"] = mem_mentioned
        pkg_entries.append(((-overlap, 0 if mem_mentioned else 1, entry["path"]), entry))

    pkg_entries.sort(key=lambda item: item[0])
    selected_pkgs = [entry for _score, entry in pkg_entries[:max_packages]]

    # 3. Readiness gaps (only when JS/TS workspace or React/browser task signals exist)
    ui_task = bool(expanded_words & {"react", "panel", "ui", "browser", "component", "page", "view", "e2e"})
    if root_pkg_body:
        if not (resolved / "node_modules").exists():
            readiness_gaps.append("node_modules missing")
        if not any((resolved / lock).is_file() for lock in ("package-lock.json", "pnpm-lock.yaml", "yarn.lock")):
            readiness_gaps.append("package-lock.json missing")
        if ("typescript" in root_deps or any("typescript" in r for r in runners)) and "tsconfig.json" not in repo_set:
            readiness_gaps.append("tsconfig.json missing")
        if has_react and not has_react_dom and ui_task:
            readiness_gaps.append("react-dom not listed")
        if (
            has_react
            and ("vite" in root_deps or any("vite" in r for r in runners))
            and ui_task
            and not any(f == "index.html" or f.endswith("/index.html") for f in repo_files)
        ):
            readiness_gaps.append("index.html mount missing")
        if any(c.startswith("playwright.config.") for c in configs) and not any(
            f.startswith(("tests/e2e/", "e2e/")) or f.endswith((".spec.ts", ".spec.js", ".spec.tsx"))
            for f in repo_files
        ):
            readiness_gaps.append("no Playwright e2e specs found")

    # 4. Exact local skill paths
    local_skills: list[dict] = []
    for item in installed_skills or ():
        raw_path = item.get("path")
        name = str(item.get("name") or "").strip()
        if not raw_path or not name:
            continue
        try:
            rel_skill = Path(raw_path).resolve().relative_to(resolved).as_posix()
        except (OSError, ValueError):
            continue
        norm_skill = normalize_relative_file(rel_skill)
        if norm_skill is None or safe_project_file(resolved, norm_skill) is None:
            continue
        skill_words = set(item.get("tokens") or ()) | set(re.findall(r"[a-z0-9]+", name.casefold()))
        matched = bool(expanded_words & skill_words)
        local_skills.append({"name": name, "path": norm_skill, "matched": matched})
    local_skills.sort(key=lambda s: (0 if s["matched"] else 1, s["name"]))

    # 5. Memory evidence (titles + trust + verified file pointers; NEVER raw body prose!)
    mem_ev = resolve_memory_evidence(resolved, mem_records, query_terms=expanded_words, max_verified=5, max_stale=3, max_unverified=0)
    memory_evidence: list[dict] = []
    for rec in mem_records[:3]:
        if looks_like_credential(rec.title):
            continue
        rec_ev = resolve_memory_evidence(resolved, [rec], query_terms=expanded_words, max_verified=3, max_stale=2, max_unverified=0)
        memory_evidence.append(
            {
                "title": " ".join(rec.title.split())[:80],
                "trust": rec.trust,
                "files": [format_pointer(p) for p in rec_ev.verified[:3]],
                "stale_refs": list(rec_ev.stale_refs[:2]),
            }
        )

    # 6. Prioritized bounded `inspect_first` file list (task-relevant, excluding unrelated files & CLAUDE.md dup)
    inspect_candidates: list[tuple[tuple[int, int, str], str]] = []
    seen_inspect: set[str] = set()

    def add_inspect(rel: str, tier: int, score: int) -> None:
        if rel in seen_inspect or rel not in repo_set:
            return
        if rel == "CLAUDE.md" and "AGENTS.md" in repo_set:
            return
        seen_inspect.add(rel)
        inspect_candidates.append(((tier, -score, rel), rel))

    # Tier 0: matched local skills
    for sk in local_skills:
        if sk["matched"]:
            add_inspect(sk["path"], 0, 10)

    # Tier 1: memory-verified files
    for ptr in mem_ev.verified:
        add_inspect(ptr.path, 1, 8 + len(ptr.symbols))

    # Tier 2: relevant workspace package files
    for pkg in selected_pkgs:
        if pkg["overlap"] > 0 or pkg.get("mem_mentioned"):
            for sf in pkg["files"][:2]:
                add_inspect(sf, 2, pkg["overlap"] + (2 if pkg["overlap"] > 0 else 1))

    # Tier 3: relevant config / ADR / contract docs & relevant top-level source files
    for rel in repo_files:
        if rel in seen_inspect or rel in {"AGENTS.md", "CLAUDE.md", "README.md", ".gitignore"}:
            continue
        pwords = set(re.findall(r"[a-z0-9]+", rel.casefold())) - shared_scopes
        overlap = len(scoring_words & pwords)
        if rel.startswith("playwright.config.") and bool(expanded_words & {"browser", "e2e", "playwright", "test", "tests", "verification", "verify"}):
            add_inspect(rel, 2, 6)
        elif overlap >= 2:
            tier = 2 if rel.startswith(("src/", "services/", "packages/", "owlog/", "lib/", "app/", "pkg/", "cmd/")) else 3
            add_inspect(rel, tier, overlap)
        elif overlap == 1 and rel.startswith(("docs/adr/", "docs/api/", "src/", "services/", "pkg/", "cmd/", "app/", "tests/")):
            add_inspect(rel, 3, overlap)

    inspect_candidates.sort(key=lambda item: item[0])
    inspect_first = [rel for _k, rel in inspect_candidates[:max_inspect]]

    return {
        "workspace_packages": [
            {
                "name": p["name"],
                "path": p["path"],
                **({"deps": p["deps"]} if p["deps"] else {}),
                **({"exports": p["exports"]} if p["exports"] else {}),
                **({"symbols": p["symbols"]} if p["symbols"] else {}),
            }
            for p in selected_pkgs
        ],
        "scripts": scripts[:6],
        "runners": runners[:5],
        "configs": configs[:6],
        "readiness_gaps": readiness_gaps[:6],
        "local_skills": local_skills[:5],
        "memory_evidence": memory_evidence,
        "stale_refs": list(mem_ev.stale_refs),
        "inspect_first": inspect_first,
    }
