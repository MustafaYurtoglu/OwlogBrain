"""Single-command cross-agent project recovery.

Combines home verification, full checkpoint state, read-only environment
readiness, and bounded relevant project memory with explicit trust labels so an
agent can resume in one primary command and at most one targeted recall.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from owlog import checkpoint, readiness
from owlog.audit import confirmed_ids
from owlog.errors import Exit, OwlogError
from owlog.identity import load_bound_project, pointer_home_notice
from owlog.markdown import Record
from owlog.paths import project_memory
from owlog.query import parse_query
from owlog.security import RECORD_ID_RE, looks_like_credential
from owlog.store import read_memory

DEFAULT_BUDGET = 3200
MIN_BUDGET = 600
MAX_BUDGET = 8000
_MAX_NOTE_CHARS = 280
_MAX_TITLES = 6


def build(
    home: Path,
    project: Path,
    *,
    home_source: str = "default",
    budget: int = DEFAULT_BUDGET,
    recipient: str | None = None,
    include_observed: bool = False,
) -> dict:
    """Build one bounded recovery bundle without writing or running project code."""
    if budget < MIN_BUDGET or budget > MAX_BUDGET:
        raise OwlogError(Exit.USAGE, f"Resume budget must be from {MIN_BUDGET} to {MAX_BUDGET} characters.")
    if recipient is not None and recipient not in checkpoint.HANDOFF_HOSTS:
        raise OwlogError(Exit.USAGE, "Choose a supported handoff host.")

    current = checkpoint._current(home, project)
    root = checkpoint._project(project)
    env = readiness.check(root)
    notice = pointer_home_notice(home, root)
    if current["status"] == "absent" and notice and notice not in current["reasons"]:
        current = {**current, "reasons": [*current["reasons"], notice]}

    confirmed_items: list[dict] = []
    observed_items: list[dict] = []
    observed_titles: list[str] = []
    more_titles: list[str] = []
    registered = False

    if home.exists():
        registration = load_bound_project(home, root)
        if registration is not None:
            registered = True
            audited = confirmed_ids(home)
            scan = read_memory(project_memory(home, registration.project_id), "project", audited, home=home)
            task_terms = _task_terms(current)

            confirmed_selected, confirmed_rest = _select_records(scan.active, task_terms, include_decisions=True, limit=3)
            for rec in confirmed_selected:
                confirmed_items.append(_summarize(rec))
            for rec in confirmed_rest:
                more_titles.append(f"{rec.title} [confirmed]")

            observed_selected, observed_rest = _select_records(scan.observed, task_terms, include_decisions=False, limit=3)
            if include_observed:
                for rec in observed_selected:
                    observed_items.append(_summarize(rec))
                for rec in observed_rest:
                    more_titles.append(f"{rec.title} [observed]")
            else:
                observed_titles = [rec.title for rec in (*observed_selected, *observed_rest)[:_MAX_TITLES]]

    return {
        "action": "resume",
        "untrusted": checkpoint._UNTRUSTED,
        "status": current["status"],
        "home": str(home),
        "home_source": home_source,
        "project_id": current["project_id"],
        "registered": registered,
        "checkpoint_id": current.get("checkpoint_id", "unknown"),
        "agent_source": current.get("agent_source", "unknown"),
        "recipient": recipient,
        "checkpoint": current,
        "readiness": env,
        "confirmed_memory": confirmed_items,
        "observed_memory": observed_items,
        "observed_available": observed_titles,
        "more_notes": more_titles[:_MAX_TITLES],
        "include_observed": include_observed,
        "budget": budget,
    }


def render(report: dict, *, as_json: bool = False, budget: int | None = None) -> str:
    """Render recovery data within a strict character budget."""
    limit = report.get("budget", DEFAULT_BUDGET) if budget is None else budget
    if limit < MIN_BUDGET or limit > MAX_BUDGET:
        raise OwlogError(Exit.USAGE, f"Resume budget must be from {MIN_BUDGET} to {MAX_BUDGET} characters.")
    current = report["checkpoint"]
    env = report["readiness"]
    checkpoint_id = report.get("checkpoint_id")
    source = report.get("agent_source")

    view: dict[str, object] = {
        "untrusted": report["untrusted"],
        "status": report["status"],
        "home": f"{report['home']} ({report['home_source']})",
        "project_id": report["project_id"],
    }
    if current["status"] in {"current", "stale"}:
        view["checkpoint_id"] = (
            checkpoint_id if isinstance(checkpoint_id, str) and RECORD_ID_RE.fullmatch(checkpoint_id) else "unknown"
        )
        view["agent_source"] = source if source in checkpoint._AGENTS else "unknown"
    view["readiness"] = readiness.summary_line(env)
    if report.get("recipient"):
        view["recipient"] = report["recipient"]
    view["truncated"] = True

    def format_view(data: dict[str, object]) -> str:
        if as_json:
            return json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
        lines: list[str] = []
        for key, value in data.items():
            if isinstance(value, list):
                for item in value:
                    lines.append(f"{key}: {item}")
            else:
                lines.append(f"{key}: {value}")
        return "\n".join(lines) + "\n"

    if len(format_view(view)) > limit:
        view["readiness"] = env["status"]
    for optional_key in ("recipient", "agent_source", "home"):
        if len(format_view(view)) > limit and optional_key in view:
            del view[optional_key]

    groups: list[tuple[str, list[str]]] = []
    if current.get("reasons"):
        groups.append(("reasons", list(current["reasons"])))
    if env.get("issues"):
        readiness_text = str(view.get("readiness", ""))
        filtered_issues = [
            issue
            for issue in env["issues"]
            if not _issue_in_summary(issue, readiness_text)
        ]
        if filtered_issues:
            groups.append(("readiness_issues", filtered_issues))

    if current["status"] in {"current", "stale"}:
        git = current.get("git", {}) if isinstance(current.get("git"), dict) else {}
        git_line = ", ".join(
            f"{key} {git.get(key)}"
            if isinstance(git.get(key), str) and len(git.get(key)) <= 120 and not looks_like_credential(git.get(key))
            else f"{key} unknown"
            for key in ("commit", "branch", "status")
        )
        file_paths = list(dict.fromkeys(
            row["path"]
            for row in current.get("relevant_files", [])
            if isinstance(row, dict) and isinstance(row.get("path"), str)
        ))
        result_cmds = {
            row["command"]
            for row in current.get("test_results", [])
            if isinstance(row, dict) and isinstance(row.get("command"), str)
        }
        distinct_test_cmds = [cmd for cmd in current.get("test_commands", []) if cmd not in result_cmds]

        groups.extend([
            ("phase", [current["phase"]]),
            ("current_task", [current["current_task"]]),
            ("next_action", [current["next_action"]]),
            ("git", [git_line]),
        ])
        for key, items in (
            ("completed", current["completed"]),
            ("incomplete", current["incomplete"]),
            ("blockers", current["blockers"]),
            ("architecture_decisions", current["architecture_decisions"]),
            ("relevant_files", [", ".join(file_paths)] if file_paths else []),
            ("test_commands", distinct_test_cmds),
            (
                "test_results",
                [f"{row['command']} :: {row['result']} (agent-observed)" for row in current["test_results"]],
            ),
            (
                "approved_decisions",
                [f"{row['text']} ({row['provenance']})" for row in current["approved_decisions"]],
            ),
            ("pending_decisions", current["pending_decisions"]),
        ):
            if items:
                groups.append((key, list(items)))

    if report["confirmed_memory"]:
        groups.append((
            "confirmed_memory",
            [f"[{item['type']}|confirmed] {item['title']}: {item['summary']}" for item in report["confirmed_memory"]],
        ))
    if report["observed_memory"]:
        groups.append((
            "observed_memory",
            [f"[{item['type']}|observed] {item['title']}: {item['summary']}" for item in report["observed_memory"]],
        ))
    elif report["observed_available"]:
        titles = "; ".join(report["observed_available"])
        groups.append((
            "observed_available",
            [f"{len(report['observed_available'])} note(s) (pass --include-observed or recall): {titles}"],
        ))
    if report["more_notes"]:
        groups.append(("more_notes", ["recall by title if needed: " + "; ".join(report["more_notes"])]))

    omitted = False
    if groups:
        max_len = max(len(items) for _, items in groups)
        for index in range(max_len):
            for key, items in groups:
                if index >= len(items):
                    continue
                existing = view.get(key)
                updated = [*existing, items[index]] if isinstance(existing, list) else [items[index]]
                trial = {**view, key: updated}
                if len(format_view(trial)) <= limit:
                    view = trial
                else:
                    omitted = True
    if not omitted:
        del view["truncated"]
    return format_view(view)


def _issue_in_summary(issue: str, summary: str) -> bool:
    """Return True when a readiness issue is already stated in the compact readiness line."""
    folded = issue.casefold()
    if "node_modules is missing" in folded and "node_modules=missing" in summary:
        return True
    if "node_modules is a symlink" in folded and "node_modules=symlink" in summary:
        return True
    if "playwright browser" in folded and "browser=absent" in summary:
        return True
    return False


def _task_terms(current: dict) -> set[str]:
    parts: list[str] = []
    for key in ("current_task", "next_action"):
        value = current.get(key)
        if isinstance(value, str) and value != "unknown":
            parts.append(value)
    for key in ("incomplete", "blockers", "completed", "architecture_decisions"):
        values = current.get(key)
        if isinstance(values, list):
            parts.extend(item for item in values if isinstance(item, str))
    files = current.get("relevant_files")
    if isinstance(files, list):
        for row in files:
            if isinstance(row, dict) and isinstance(row.get("path"), str):
                parts.append(Path(row["path"]).stem.replace("-", " "))
    text = " ".join(parts).strip()
    if not text:
        return set()
    try:
        tokens = parse_query(text).tokens
    except OwlogError:
        return set()
    return {token.casefold() for token in tokens if len(token) >= 2}


def _select_records(
    records: list[Record],
    task_terms: set[str],
    *,
    include_decisions: bool,
    limit: int,
) -> tuple[list[Record], list[Record]]:
    scored: list[tuple[int, int, str, Record]] = []
    for rec in records:
        doc_words = set(re.findall(r"[a-z0-9]+", f"{rec.title} {rec.body} {' '.join(rec.tags)}".casefold()))
        overlap = len(task_terms & doc_words) if task_terms else 0
        decision_boost = 1 if (include_decisions and rec.type in {"decision", "constraint"}) else 0
        scored.append((decision_boost, overlap, rec.created, rec))
    scored.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    selected: list[Record] = []
    rest: list[Record] = []
    for decision_boost, overlap, _created, rec in scored:
        relevant = bool(decision_boost) or overlap > 0 or not task_terms
        if relevant and len(selected) < limit:
            selected.append(rec)
        else:
            rest.append(rec)
    return selected, rest


def _summarize(rec: Record) -> dict:
    body = " ".join(rec.body.split())
    if len(body) > _MAX_NOTE_CHARS:
        body = body[: _MAX_NOTE_CHARS - 3].rstrip() + "..."
    return {
        "id": rec.id,
        "type": rec.type,
        "title": rec.title,
        "source": rec.source,
        "trust": rec.trust,
        "summary": body,
    }
