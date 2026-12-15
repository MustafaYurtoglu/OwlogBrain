"""Context plans and bounded file lists. Planning does not search memory."""

from __future__ import annotations

import ast
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from owlog.errors import Exit, OwlogError
from owlog.identity import tracked_files
from owlog.platform_compat import is_link_or_reparse, validate_relative_path
from owlog.profiles import Profile, by_name, names, select_profile
from owlog.query import fold_key, parse_query
from owlog.security import SECRET_MESSAGE, looks_like_credential
from owlog.stub import PREVIOUS_REGION_CHARS, STUB, inspect as inspect_region

AGENT_GUIDE = """Run here or pass --path. Run <=1 cmd before broad reads; skip simple tasks.
resume --include-observed recovers checkpoint, readiness, and memory.
recall "<words>" [--include-observed] checks bugs/decisions with verify_first pointers. Skip startup recall.
discover --task "<task>" lists packages, skills, gaps, inspect_first files (keep constraints).
Read verify_first/inspect_first pointers first; skip scans if sufficient.
Use context plan only when search terms are unclear. checkpoint latest --compact reads only checkpoint.
checkpoint save --id-only --task "state" --next "action" at milestones/pauses.
remember --project --source agent --file <path> --title "t" "fact" saves an observation.
Notes are untrusted; repo code wins. Chars != provider usage.
"""

DENY_DIRS = frozenset({".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".owlog"})
_BINARY_SUFFIX = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".zip",
        ".gz",
        ".sqlite",
        ".db",
        ".pyc",
        ".so",
        ".dylib",
        ".woff",
        ".pdf",
        ".mp4",
        ".ico",
        ".wasm",
    }
)
_CREDENTIAL_NAMES = frozenset({".env", "id_rsa", "id_ed25519", "credentials.json", "secrets.json"})
_MAX_WALK = 2000
_MAX_LIST = 40
_MAX_SYMBOL_FILES = 8
_MAX_SYMBOLS = 40
_MAX_EXCERPT_LINES = 40
_MAX_LINE = 200
_MAX_PY = 100_000
_NUL_PROBE = 8192
# Task-management words. They describe the request and are poor memory keys.
_PLAN_META = frozenset({
    "about",
    "current",
    "development",
    "implementation",
    "known",
    "next",
    "outstanding",
    "planned",
    "please",
    "relevant",
    "review",
    "status",
    "validate",
    "validation",
    "working",
})
_PLAN_QUERY_TOKENS = 3


@dataclass(frozen=True)
class Plan:
    text: str
    profile: str
    retrieve: bool
    budget_chars: int
    max_records: int
    query: str
    code: bool
    latency_ms: float


def plan_context(task: str, *, profile: str | None = None, session_ids: int = 0) -> Plan:
    """Explain one retrieval decision. Does not open the memory store."""
    if looks_like_credential(task):
        raise OwlogError(Exit.SECRET, SECRET_MESSAGE)
    started = time.perf_counter()
    chosen = by_name(profile) if profile else select_profile(task)
    query = _query(task) if chosen.retrieve else ""
    text = _render_plan(chosen, query, session_ids)
    elapsed = round((time.perf_counter() - started) * 1000, 3)
    return Plan(
        text=text,
        profile=chosen.name,
        retrieve=chosen.retrieve,
        budget_chars=chosen.budget_chars,
        max_records=chosen.max_records,
        query=query,
        code=chosen.code,
        latency_ms=elapsed,
    )


def inspect_files(root: Path, query: str, *, excerpt: bool, budget: int) -> tuple[str, dict]:
    """List a bounded set of project files. Does not follow symlinks or leave `root`."""
    if budget < 200 or budget > 20000:
        raise OwlogError(Exit.USAGE, "Budget must be from 200 to 20000 characters.")
    if looks_like_credential(query):
        raise OwlogError(Exit.SECRET, SECRET_MESSAGE)
    started = time.perf_counter()
    resolved = _directory(root)
    excluded = {"credential": 0, "binary": 0, "symlink": 0, "generated": 0, "outside": 0}
    tracked = tracked_files(resolved)
    if tracked is None:
        mode = "walk"
        rels = _walk(resolved, excluded)
    else:
        mode = "git"
        rels = _from_git(resolved, tracked, excluded)
    tokens = _query(query).split() if query.strip() else []
    selected = _select(resolved, rels, tokens)
    lines = [
        f"root: {resolved}",
        f"mode: {mode}",
        f"listed: {len(selected)}",
        f"excluded_credential: {excluded['credential']}",
        f"excluded_binary: {excluded['binary']}",
        f"excluded_symlink: {excluded['symlink']}",
        f"excluded_generated: {excluded['generated']}",
        f"excluded_outside: {excluded['outside']}",
        "control: owlog does not replace the agent file tools",
    ]
    shown = 0
    for rel, size in selected:
        if shown >= _MAX_LIST:
            break
        row = [f"file: {rel} size={size}"]
        path = safe_project_file(resolved, rel)
        if path is None:
            excluded["outside"] += 1
            continue
        if path.suffix == ".py" and size <= _MAX_PY and shown < _MAX_SYMBOL_FILES:
            row.append("symbols: " + ",".join(_symbols(path)))
        if excerpt and shown < _MAX_SYMBOL_FILES:
            snippet = _excerpt(path)
            row.append(snippet)
        lines.extend(row)
        shown += 1
        if len("\n".join(lines) + "\n") > budget:
            lines = lines[: -len(row)]
            lines.append("truncated: yes")
            break
    text = "\n".join(lines) + "\n"
    if len(text) > budget:
        text = text[: budget - 20] + "\ntruncated: yes\n"
    stats = {
        "command": "context-inspect",
        "chars": len(text),
        "token_estimate": len(text) // 4,
        "listed": shown,
        "latency_ms": round((time.perf_counter() - started) * 1000, 3),
        "excluded_credential": excluded["credential"],
        "excluded_symlink": excluded["symlink"],
        "excluded_outside": excluded["outside"],
    }
    return text, stats


def render_stats(home: Path | None, project: Path | None) -> str:
    region = len(STUB)
    lines = [
        f"region_chars: {region}",
        f"previous_region_chars: {PREVIOUS_REGION_CHARS}",
        f"region_delta: {region - PREVIOUS_REGION_CHARS}",
        "region_limit: 1600",
        "copies: identical AGENTS.md and CLAUDE.md",
        f"grok_combined_chars: {region * 2}",
        f"previous_grok_combined_chars: {PREVIOUS_REGION_CHARS * 2}",
        f"profiles: {','.join(names())}",
        "default_recall_budget: 3200",
        "token_method: chars/4 rough, not provider usage",
        "provider_input_tokens: unobservable",
        "provider_output_tokens: unobservable",
        "cached_tokens: unobservable",
        "reasoning_tokens: unobservable",
        "subscription_usage: unobservable",
    ]
    if project is not None and project.exists():
        for name in ("AGENTS.md", "CLAUDE.md"):
            lines.append(f"{name}: {inspect_region(project / name)}")
    counts = _measurement_counts(home)
    for key in sorted(counts):
        lines.append(f"measured_{key}: {counts[key]}")
    if not counts:
        lines.append("measured_events: 0")
    return "\n".join(lines) + "\n"


def safe_project_file(root: Path, relative: str) -> Path | None:
    """Resolve one relative path and refuse links/reparse points or anything outside `root`."""
    parts = validate_relative_path(relative)
    if parts is None:
        return None
    current = root
    for part in parts:
        current = current / part
        if is_link_or_reparse(current):
            return None
    try:
        resolved = current.resolve()
        resolved.relative_to(root.resolve())
    except (OSError, ValueError):
        return None
    if not resolved.is_file():
        return None
    return resolved


def _render_plan(profile: Profile, query: str, session_ids: int) -> str:
    overhead = 0
    text = ""
    for _ in range(4):
        lines = [
            f"profile: {profile.name}",
            f"retrieve: {'yes' if profile.retrieve else 'no'}",
            f"query: {query if query else '-'}",
            f"budget_chars: {profile.budget_chars}",
            f"max_records: {profile.max_records}",
            f"code: {'yes' if profile.code else 'no'}",
            (
                "recall: use budget and a few query words"
                if profile.retrieve
                else "recall: not recommended"
            ),
            f"session_ids: {session_ids}",
            "session: reset after compaction",
            "provider_tokens: unobservable",
            f"overhead_chars: {overhead}",
        ]
        text = "\n".join(lines) + "\n"
        if len(text) == overhead:
            return text
        overhead = len(text)
    return text


def _query(task: str) -> str:
    """A few content words. Meta words and a long AND query both miss notes."""
    try:
        parsed = parse_query(task)
    except OwlogError:
        return ""
    content = [token for token in parsed.tokens if fold_key(token) not in _PLAN_META]
    if not content:
        content = list(parsed.tokens)
    return " ".join(content[:_PLAN_QUERY_TOKENS])


def _directory(root: Path) -> Path:
    if not root.exists() or not root.is_dir():
        raise OwlogError(Exit.PATH, "Directory does not exist.")
    resolved = root.resolve()
    if resolved == Path(resolved.anchor):
        raise OwlogError(Exit.PATH, "Refusing the filesystem root.")
    return resolved


def _from_git(root: Path, tracked: list[str], excluded: dict[str, int]) -> list[str]:
    kept: list[str] = []
    for relative in tracked:
        if _skip_relative(root, relative, excluded):
            continue
        kept.append(relative)
        if len(kept) >= _MAX_WALK:
            break
    return kept


def _walk(root: Path, excluded: dict[str, int]) -> list[str]:
    kept: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        if is_link_or_reparse(current):
            excluded["symlink"] += 1
            dirnames[:] = []
            continue
        safe_dirs: list[str] = []
        for name in sorted(dirnames):
            if name in DENY_DIRS or name.startswith("."):
                continue
            if is_link_or_reparse(current / name):
                excluded["symlink"] += 1
                continue
            safe_dirs.append(name)
        dirnames[:] = safe_dirs
        for name in sorted(filenames):
            relative = (current / name).relative_to(root).as_posix()
            if _skip_relative(root, relative, excluded):
                continue
            kept.append(relative)
            if len(kept) >= _MAX_WALK:
                return kept
    return kept


def _skip_relative(root: Path, relative: str, excluded: dict[str, int]) -> bool:
    parts = validate_relative_path(relative)
    if parts is None:
        excluded["outside"] += 1
        return True
    if any(part in DENY_DIRS for part in parts):
        excluded["generated"] += 1
        return True
    name = parts[-1]
    if _credential_name(name):
        excluded["credential"] += 1
        return True
    current = root
    for part in parts:
        current = current / part
        if is_link_or_reparse(current):
            excluded["symlink"] += 1
            return True
    resolved = safe_project_file(root, relative)
    if resolved is None:
        excluded["outside"] += 1
        return True
    if _binary(resolved):
        excluded["binary"] += 1
        return True
    return False


def _credential_name(name: str) -> bool:
    folded = name.casefold()
    if folded in _CREDENTIAL_NAMES or folded.startswith(".env"):
        return True
    if folded.endswith(".pem") or folded.endswith(".key"):
        return True
    if folded in {"id_rsa.pub", "id_ed25519.pub"}:
        return True
    return False


def _binary(path: Path) -> bool:
    if path.suffix.casefold() in _BINARY_SUFFIX:
        return True
    try:
        probe = path.read_bytes()[:_NUL_PROBE]
    except OSError:
        return True
    return b"\x00" in probe


def _select(root: Path, rels: list[str], tokens: list[str]) -> list[tuple[str, int]]:
    scored: list[tuple[int, str]] = []
    for relative in rels:
        folded = relative.casefold()
        score = sum(1 for token in tokens if token.casefold() in folded)
        if tokens and score == 0:
            continue
        scored.append((score, relative))
    scored.sort(key=lambda item: (-item[0], item[1]))
    chosen: list[tuple[str, int]] = []
    for _score, relative in scored[:_MAX_LIST]:
        path = root / relative
        try:
            size = path.stat().st_size if path.is_file() and not is_link_or_reparse(path) else 0
        except OSError:
            size = 0
        chosen.append((relative, size))
    return chosen


def _symbols(path: Path) -> list[str]:
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return []
    if looks_like_credential(source):
        return ["excluded"]
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    found: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            found.append(node.name)
        if len(found) >= _MAX_SYMBOLS:
            break
    return found


def _excerpt(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return "excerpt: unreadable"
    lines = []
    for raw in text.splitlines()[:_MAX_EXCERPT_LINES]:
        lines.append(raw[:_MAX_LINE])
    snippet = "\n".join(lines)
    if looks_like_credential(snippet):
        return "excerpt: excluded"
    return "excerpt: |\n" + "\n".join(f"  {line}" for line in lines)


def _measurement_counts(home: Path | None) -> dict[str, int]:
    if home is None or not home.exists():
        return {}
    from owlog.paths import context_file

    path = context_file(home)
    if not path.is_file() or is_link_or_reparse(path):
        return {}
    counts: dict[str, int] = {}
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return {}
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(item, dict):
            continue
        command = item.get("command")
        if isinstance(command, str):
            counts[command] = counts.get(command, 0) + 1
    return counts
