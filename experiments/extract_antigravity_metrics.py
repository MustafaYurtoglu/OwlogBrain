"""Read-only Antigravity transcript metrics extractor for Phase 10.2 benchmarks.

Reads one Antigravity `transcript_full.jsonl` file and emits numeric session
metrics only. Never exports raw transcripts, prompts, thinking text, tool
outputs, credentials, or unrelated sessions.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from datetime import datetime
from pathlib import Path

_SHELL_READ_CMDS = frozenset({"cat", "head", "tail", "sed", "nl", "less", "more"})
_SUBAGENT_TOOLS = frozenset({"invoke_subagent", "swarm", "run_workflow"})
_OWLOG_CMD_RE = re.compile(r"(?:^|[;&|(\s])(?:\S*/)?(?:bin/)?owlog(?:\s|$)|python3?(?:\.\d+)?\s+-m\s+owlog(?:\s|$)")
_BROAD_SCAN_RE = re.compile(
    r"(?:^|[;&|(\s])(?:find\s|tree(?:\s|$)|git\s+ls-files\b|rg\s|grep\s+-[a-zA-Z]*[rR]|ls\s+(?:-[a-zA-Z]*[Rla]|[a-zA-Z0-9._/*-]+))",
)
_POINTER_LINE_RE = re.compile(
    r"^(?:#\s*verify_first|Inspect first|relevant_files):\s*(.+)$",
    re.MULTILINE,
)


def _strip_dot_slash(raw: str) -> str:
    """Strip leading './' prefixes and leading '/' without stripping dotfile names like '.agents/...'."""
    cleaned = raw.strip()
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned.lstrip("/")


def _normalize_rel_path(raw_path: str, workspace_root: Path | None) -> str:
    """Normalize a read path to a clean relative POSIX path when possible."""
    cleaned = raw_path.strip().strip("'\"")
    if not cleaned:
        return ""
    if workspace_root is not None:
        try:
            p = Path(cleaned)
            if p.is_absolute():
                return p.resolve().relative_to(workspace_root.resolve()).as_posix()
        except (OSError, ValueError):
            pass
    return _strip_dot_slash(cleaned)


def _extract_owlog_pointers(content: str) -> set[str]:
    """Extract normalized project-relative file pointers from Owlog CLI stdout."""
    found: set[str] = set()
    for match in _POINTER_LINE_RE.finditer(content):
        tail = match.group(1).strip()
        if not tail or tail.lower() == "none":
            continue
        # Remove parenthetical symbol annotations like "path.py (Foo, bar)" before splitting on commas.
        stripped = re.sub(r"\([^)]*\)", "", tail)
        for item in stripped.split(","):
            rel = _strip_dot_slash(item)
            if rel and not rel.startswith("(") and ("/" in rel or "." in rel):
                found.add(rel)
    return found


def _is_broad_repo_scan(cmd: str) -> bool:
    """Return True if a shell command performs a broad repository listing or recursive search."""
    if _OWLOG_CMD_RE.search(cmd):
        return False
    return bool(_BROAD_SCAN_RE.search(cmd))


def _path_matches_set(norm_path: str, targets: set[str], *, exact_only: bool = False) -> bool:
    """Match normalized path against project-relative targets (exact when workspace-relative)."""
    if not norm_path or not targets:
        return False
    if norm_path in targets:
        return True
    if exact_only:
        return False
    for target in targets:
        if norm_path.endswith("/" + target):
            return True
    return False


def _is_nonneg_int(value: object) -> bool:
    return type(value) is int and value >= 0


def _parse_iso(ts: object) -> datetime | None:
    if not isinstance(ts, str) or not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def _shell_read_paths(command: str) -> list[str]:
    """Best-effort extraction of explicit file arguments from simple read-only shell commands."""
    paths: list[str] = []
    for segment in re.split(r"[;&|]+", command):
        segment = segment.strip()
        if not segment:
            continue
        try:
            parts = shlex.split(segment)
        except ValueError:
            continue
        if not parts:
            continue
        idx = 0
        while idx < len(parts) and "=" in parts[idx] and not parts[idx].startswith("-"):
            idx += 1
        if idx >= len(parts):
            continue
        cmd = Path(parts[idx]).name
        if cmd not in _SHELL_READ_CMDS:
            continue
        skip_next = False
        for token in parts[idx + 1 :]:
            if skip_next:
                skip_next = False
                continue
            if token in {"-n", "-c", "-e", "-f"}:
                skip_next = True
                continue
            if token.startswith("-") or token in {">", ">>", "<", "2>&1"}:
                continue
            if cmd == "sed" and re.fullmatch(r"\d+(?:,\d+)?p", token):
                continue
            paths.append(token)
    return paths


def _validate_model_token_series(steps: list[dict]) -> dict:
    """Validate additive token semantics for one model's PLANNER_RESPONSE sequence."""
    if not steps:
        return {
            "steps": 0,
            "semantics": "no_steps",
            "verified": False,
            "uncached_input_tokens": "unknown",
            "cache_read_tokens": "unknown",
            "total_input_tokens": "unknown",
            "peak_prompt_tokens": "unknown",
            "output_tokens": "unknown",
        }

    for row in steps:
        if not (
            _is_nonneg_int(row.get("input_tokens"))
            and _is_nonneg_int(row.get("cache_read_tokens"))
            and _is_nonneg_int(row.get("output_tokens"))
        ):
            return {
                "steps": len(steps),
                "semantics": "missing_or_invalid_fields",
                "verified": False,
                "uncached_input_tokens": "unknown",
                "cache_read_tokens": "unknown",
                "total_input_tokens": "unknown",
                "peak_prompt_tokens": "unknown",
                "output_tokens": "unknown",
            }

    uncached_vals = [int(row["input_tokens"]) for row in steps]
    cache_vals = [int(row["cache_read_tokens"]) for row in steps]
    out_vals = [int(row["output_tokens"]) for row in steps]
    nonzero_cache = [idx for idx, val in enumerate(cache_vals) if val > 0]

    if not nonzero_cache:
        semantics = "additive_no_cache_hits"
        verified = True
    elif any(cache_vals[idx] > uncached_vals[idx] for idx in nonzero_cache):
        # Cache read exceeding input_tokens empirically proves input_tokens excludes cache_read_tokens.
        semantics = "additive_empirically_confirmed"
        verified = True
    else:
        # Check for inclusive-input hazard: if cache_read <= input on every cached step AND
        # input_tokens grows monotonically across cached steps without dropping when cache turns on,
        # input_tokens may already include cache_read_tokens — refuse to double-count.
        suspicious = False
        if len(nonzero_cache) >= 2:
            first_c = nonzero_cache[0]
            if first_c > 0 and uncached_vals[first_c] >= uncached_vals[first_c - 1] and cache_vals[first_c] > 0:
                if (uncached_vals[first_c] + cache_vals[first_c]) > max(uncached_vals[first_c - 1] * 1.5, uncached_vals[first_c - 1] + 5000):
                    suspicious = True
        if suspicious:
            return {
                "steps": len(steps),
                "semantics": "ambiguous_possible_inclusive_input",
                "verified": False,
                "uncached_input_tokens": "unknown",
                "cache_read_tokens": sum(cache_vals),
                "total_input_tokens": "unknown",
                "peak_prompt_tokens": "unknown",
                "output_tokens": sum(out_vals),
            }
        semantics = "additive_assumed_uncontradicted"
        verified = True

    prompt_totals = [u + c for u, c in zip(uncached_vals, cache_vals)]
    return {
        "steps": len(steps),
        "semantics": semantics,
        "verified": verified,
        "uncached_input_tokens": sum(uncached_vals),
        "cache_read_tokens": sum(cache_vals),
        "total_input_tokens": sum(prompt_totals),
        "peak_prompt_tokens": max(prompt_totals),
        "output_tokens": sum(out_vals),
    }


def extract_metrics(
    transcript_path: Path,
    *,
    expected_model: str | None = None,
    cell: str | None = None,
    max_turns: int | None = None,
    workspace_root: Path | str | None = None,
    relevant_files: set[str] | list[str] | tuple[str, ...] | None = None,
) -> dict:
    """Extract strictly numeric, privacy-safe benchmark metrics from one transcript."""
    if not transcript_path.is_file() or transcript_path.is_symlink():
        raise ValueError("Transcript must be a regular non-symlink file.")
    if max_turns is not None and (type(max_turns) is not int or max_turns < 1):
        raise ValueError("max_turns must be a positive integer (>= 1).")

    all_events: list[dict] = []
    for raw_line in transcript_path.read_text(encoding="utf-8").splitlines():
        if not raw_line.strip():
            continue
        parsed = json.loads(raw_line)
        if isinstance(parsed, dict):
            all_events.append(parsed)

    # Check step_index monotonicity across the full transcript before scoping.
    step_index_monotonic = True
    prev_step_index: int | None = None
    for event in all_events:
        si = event.get("step_index")
        if type(si) is int:
            if prev_step_index is not None and si < prev_step_index:
                step_index_monotonic = False
            prev_step_index = si

    # Partition events according to max_turns (opt-in turn-scoped extraction).
    events: list[dict] = []
    excluded_events: list[dict] = []
    total_user_turns = 0
    seen_user_turns = 0
    cutting = False
    for event in all_events:
        if event.get("type") == "USER_INPUT":
            total_user_turns += 1
            seen_user_turns += 1
            if max_turns is not None and seen_user_turns > max_turns:
                cutting = True
        if cutting:
            excluded_events.append(event)
        else:
            events.append(event)

    excluded_user_turns = sum(1 for e in excluded_events if e.get("type") == "USER_INPUT")
    excluded_planner_steps = sum(1 for e in excluded_events if e.get("type") == "PLANNER_RESPONSE")
    excluded_tool_calls = sum(
        len(e.get("tool_calls") or [])
        for e in excluded_events
        if e.get("type") == "PLANNER_RESPONSE" and isinstance(e.get("tool_calls"), list)
    )
    first_excluded_user_input_at: str | None = None
    for e in excluded_events:
        if e.get("type") == "USER_INPUT":
            ts_raw = e.get("created_at")
            if isinstance(ts_raw, str) and ts_raw:
                first_excluded_user_input_at = ts_raw
            break

    inc_steps = [e["step_index"] for e in events if type(e.get("step_index")) is int]
    exc_steps = [e["step_index"] for e in excluded_events if type(e.get("step_index")) is int]
    included_step_range = [inc_steps[0], inc_steps[-1]] if inc_steps else None
    excluded_step_range = [exc_steps[0], exc_steps[-1]] if exc_steps else None

    planner_steps: list[dict] = []
    by_model: dict[str, list[dict]] = {}
    tool_calls_by_name: dict[str, int] = {}
    tool_calls_total = 0
    owlog_commands = 0
    subagent_invocations = 0

    ws_root = Path(workspace_root) if workspace_root is not None else None
    exact_rel = ws_root is not None
    rel_target_set = (
        {_strip_dot_slash(item) for item in relevant_files if item and item.strip()}
        if relevant_files is not None
        else None
    )

    read_file_events: list[tuple[str, int | None, int | None]] = []
    shell_read_events: list[str] = []

    # Track pending tool call kinds in order so GENERIC tool results can be attributed to Owlog vs other tools.
    pending_tool_is_owlog: list[bool] = []
    tool_output_chars = 0
    owlog_output_chars = 0
    truncated_tool_outputs = 0

    # Pointer-first inspection timeline tracking (strictly numeric summary emitted; never raw paths).
    owlog_returned_pointers: set[str] = set()
    first_owlog_pointer_event_idx: int | None = None
    first_post_owlog_pointer_read_idx: int | None = None
    first_post_owlog_broad_scan_idx: int | None = None
    broad_scan_commands_total = 0
    post_owlog_broad_scan_commands = 0
    post_owlog_reads: list[tuple[int, str]] = []
    event_seq = 0

    first_user_ts: datetime | None = None
    last_planner_ts: datetime | None = None
    last_planner_event: dict | None = None
    user_turns = 0

    for event in events:
        etype = event.get("type")
        ts = _parse_iso(event.get("created_at"))

        if etype == "USER_INPUT":
            user_turns += 1
            if first_user_ts is None and ts is not None:
                first_user_ts = ts
            continue

        if etype == "PLANNER_RESPONSE":
            planner_steps.append(event)
            last_planner_event = event
            if ts is not None:
                last_planner_ts = ts
            model_name = event.get("model")
            model_key = model_name if isinstance(model_name, str) and model_name.strip() else "unknown"
            by_model.setdefault(model_key, []).append(event)

            calls = event.get("tool_calls") or []
            if isinstance(calls, list):
                for call in calls:
                    if not isinstance(call, dict):
                        continue
                    name = str(call.get("name") or "unknown")
                    args = call.get("args") if isinstance(call.get("args"), dict) else {}
                    tool_calls_total += 1
                    tool_calls_by_name[name] = tool_calls_by_name.get(name, 0) + 1
                    is_owlog = False
                    if name in _SUBAGENT_TOOLS:
                        subagent_invocations += 1
                    if name == "read_file":
                        raw_path = args.get("Path")
                        if isinstance(raw_path, str) and raw_path:
                            start = args.get("StartLine") if type(args.get("StartLine")) is int else None
                            end = args.get("EndLine") if type(args.get("EndLine")) is int else None
                            read_file_events.append((raw_path, start, end))
                            event_seq += 1
                            if first_owlog_pointer_event_idx is not None:
                                norm_p = _normalize_rel_path(raw_path, ws_root)
                                post_owlog_reads.append((event_seq, norm_p))
                                if first_post_owlog_pointer_read_idx is None and _path_matches_set(
                                    norm_p, owlog_returned_pointers, exact_only=exact_rel
                                ):
                                    first_post_owlog_pointer_read_idx = event_seq
                    elif name == "run_command":
                        cmd = args.get("CommandLine")
                        if isinstance(cmd, str):
                            if _OWLOG_CMD_RE.search(cmd):
                                owlog_commands += 1
                                is_owlog = True
                            elif _is_broad_repo_scan(cmd):
                                event_seq += 1
                                broad_scan_commands_total += 1
                                if first_owlog_pointer_event_idx is not None:
                                    post_owlog_broad_scan_commands += 1
                                    if first_post_owlog_broad_scan_idx is None:
                                        first_post_owlog_broad_scan_idx = event_seq
                            s_reads = _shell_read_paths(cmd)
                            shell_read_events.extend(s_reads)
                            if s_reads and first_owlog_pointer_event_idx is not None:
                                for sr in s_reads:
                                    event_seq += 1
                                    norm_p = _normalize_rel_path(sr, ws_root)
                                    post_owlog_reads.append((event_seq, norm_p))
                                    if first_post_owlog_pointer_read_idx is None and _path_matches_set(
                                        norm_p, owlog_returned_pointers, exact_only=exact_rel
                                    ):
                                        first_post_owlog_pointer_read_idx = event_seq
                    pending_tool_is_owlog.append(is_owlog)
            continue

        if etype == "GENERIC":
            truncated = event.get("truncated_fields") or []
            if isinstance(truncated, list) and "content" in truncated:
                truncated_tool_outputs += 1
            content = event.get("content")
            chars = len(content) if isinstance(content, str) else 0
            tool_output_chars += chars
            is_owlog_res = pending_tool_is_owlog.pop(0) if pending_tool_is_owlog else False
            if is_owlog_res:
                owlog_output_chars += chars
                if isinstance(content, str):
                    ptrs = _extract_owlog_pointers(content)
                    if ptrs:
                        owlog_returned_pointers.update(ptrs)
                        event_seq += 1
                        if first_owlog_pointer_event_idx is None:
                            first_owlog_pointer_event_idx = event_seq

    # Per-model token breakdown (avoids silent conflation of primary vs executor models).
    per_model_usage = {model: _validate_model_token_series(rows) for model, rows in sorted(by_model.items())}
    models_observed = sorted(per_model_usage.keys())
    multiple_models = len(models_observed) > 1
    model_consistent = (
        len(models_observed) == 1
        and (expected_model is None or models_observed[0] == expected_model)
    )

    # Aggregate session provider tokens ONLY when all observed models have verified additive semantics
    # AND no unaccounted subagent/executor split invalidates the single-session total.
    all_verified = bool(per_model_usage) and all(info["verified"] for info in per_model_usage.values())
    if all_verified and not multiple_models:
        only = next(iter(per_model_usage.values()))
        token_summary = {
            "semantics_verified": True,
            "semantics": only["semantics"],
            "uncached_input_tokens": only["uncached_input_tokens"],
            "cache_read_tokens": only["cache_read_tokens"],
            "total_input_tokens": only["total_input_tokens"],
            "peak_prompt_tokens": only["peak_prompt_tokens"],
            "output_tokens": only["output_tokens"],
            "cache_creation_tokens": "unobservable",
            "reasoning_tokens": "unobservable",
        }
    elif all_verified and multiple_models:
        # Keep combined sums only when every model series verified, AND flag multiple_models_detected
        # so the caller inspects per_model_usage separately.
        token_summary = {
            "semantics_verified": True,
            "semantics": "multi_model_separated",
            "uncached_input_tokens": sum(int(m["uncached_input_tokens"]) for m in per_model_usage.values()),
            "cache_read_tokens": sum(int(m["cache_read_tokens"]) for m in per_model_usage.values()),
            "total_input_tokens": sum(int(m["total_input_tokens"]) for m in per_model_usage.values()),
            "peak_prompt_tokens": max(int(m["peak_prompt_tokens"]) for m in per_model_usage.values()),
            "output_tokens": sum(int(m["output_tokens"]) for m in per_model_usage.values()),
            "cache_creation_tokens": "unobservable",
            "reasoning_tokens": "unobservable",
        }
    else:
        token_summary = {
            "semantics_verified": False,
            "semantics": "unverified",
            "uncached_input_tokens": "unknown",
            "cache_read_tokens": "unknown",
            "total_input_tokens": "unknown",
            "peak_prompt_tokens": "unknown",
            "output_tokens": "unknown",
            "cache_creation_tokens": "unobservable",
            "reasoning_tokens": "unobservable",
        }

    # File read and repeated read counts (no raw paths emitted).
    seen_paths: set[str] = set()
    seen_exact_ranges: set[tuple[str, int | None, int | None]] = set()
    repeated_file_reads = 0
    exact_duplicate_reads = 0
    for path_str, start, end in read_file_events:
        if path_str in seen_paths:
            repeated_file_reads += 1
        else:
            seen_paths.add(path_str)
        sig = (path_str, start, end)
        if sig in seen_exact_ranges:
            exact_duplicate_reads += 1
        else:
            seen_exact_ranges.add(sig)
    for path_str in shell_read_events:
        if path_str in seen_paths:
            repeated_file_reads += 1
        else:
            seen_paths.add(path_str)

    observed_interval_seconds: float | str
    if first_user_ts is not None and last_planner_ts is not None and last_planner_ts >= first_user_ts:
        observed_interval_seconds = round((last_planner_ts - first_user_ts).total_seconds(), 2)
    else:
        observed_interval_seconds = "unknown"

    last_planner_completed_ts = (
        _parse_iso(last_planner_event.get("completed_at")) if last_planner_event is not None else None
    )
    true_wall_clock_seconds: float | str
    if (
        first_user_ts is not None
        and last_planner_completed_ts is not None
        and last_planner_completed_ts >= first_user_ts
    ):
        true_wall_clock_seconds = round((last_planner_completed_ts - first_user_ts).total_seconds(), 2)
    else:
        true_wall_clock_seconds = "unknown (final response completion timestamp unavailable)"

    unresolved_tool_calls = len(pending_tool_is_owlog)
    clean_turn_boundary = (unresolved_tool_calls == 0) and step_index_monotonic

    scope_info = {
        "mode": "turn_scoped" if max_turns is not None else "full_session",
        "max_turns": max_turns,
        "total_user_turns_in_transcript": total_user_turns,
        "included_user_turns": user_turns,
        "excluded_user_turns": excluded_user_turns,
        "included_events": len(events),
        "excluded_events": len(excluded_events),
        "included_step_range": included_step_range,
        "excluded_step_range": excluded_step_range,
        "first_excluded_user_input_at": first_excluded_user_input_at,
        "excluded_planner_steps": excluded_planner_steps,
        "excluded_tool_calls": excluded_tool_calls,
        "unresolved_tool_calls_at_boundary": unresolved_tool_calls,
        "clean_turn_boundary": clean_turn_boundary,
    }

    warnings: list[str] = []
    if excluded_events:
        first_exc_step = excluded_step_range[0] if excluded_step_range is not None else "unknown"
        warnings.append(
            f"Turn-scoped extraction applied (max_turns={max_turns}): excluded {excluded_user_turns} "
            f"subsequent user turn(s), {excluded_planner_steps} planner step(s), and "
            f"{excluded_tool_calls} tool call(s) starting at step_index {first_exc_step} "
            f"({first_excluded_user_input_at or 'unknown timestamp'})."
        )
    if max_turns is not None and unresolved_tool_calls > 0:
        warnings.append(
            f"Turn boundary cut with {unresolved_tool_calls} unresolved tool call(s) pending; "
            "tool output metrics may be incomplete."
        )
    if not step_index_monotonic:
        warnings.append("Non-monotonic step_index detected across transcript events; verify turn boundary manually.")
    if multiple_models:
        warnings.append("Multiple models detected in PLANNER_RESPONSE steps; inspect per_model_usage separately.")
    if expected_model and not model_consistent:
        warnings.append(f"Observed models {models_observed} did not match expected model '{expected_model}'.")
    if subagent_invocations > 0:
        warnings.append(
            f"{subagent_invocations} subagent/workflow invocation(s) detected; child session tokens are not included in this transcript."
        )
    if truncated_tool_outputs > 0:
        warnings.append(
            f"{truncated_tool_outputs} truncated tool output(s) detected; pass transcript_full.jsonl for exact tool_output_chars."
        )
    if not token_summary["semantics_verified"]:
        warnings.append("Provider token field semantics could not be verified; affected metrics reported as unknown.")

    # Pointer-first inspection summary (strictly numeric/boolean, never emits raw paths).
    returned_pointers_read: set[str] = set()
    pointers_read_before_broad_scan: set[str] = set()
    if owlog_returned_pointers:
        for seq_idx, norm_p in post_owlog_reads:
            for ptr in owlog_returned_pointers:
                if norm_p == ptr or (not exact_rel and norm_p.endswith("/" + ptr)):
                    returned_pointers_read.add(ptr)
                    if first_post_owlog_broad_scan_idx is None or seq_idx < first_post_owlog_broad_scan_idx:
                        pointers_read_before_broad_scan.add(ptr)
        first_ptr_before_scan: bool | None = (
            first_post_owlog_pointer_read_idx is not None
            and (
                first_post_owlog_broad_scan_idx is None
                or first_post_owlog_pointer_read_idx < first_post_owlog_broad_scan_idx
            )
        )
        broad_scan_avoided: bool | None = post_owlog_broad_scan_commands == 0
    else:
        first_ptr_before_scan = None
        broad_scan_avoided = None

    pointer_first_summary = {
        "owlog_returned_pointer_count": len(owlog_returned_pointers),
        "returned_pointers_read_count": len(returned_pointers_read),
        "returned_pointers_read_before_broad_scan": len(pointers_read_before_broad_scan),
        "broad_scan_commands_total": broad_scan_commands_total,
        "post_owlog_broad_scan_commands": post_owlog_broad_scan_commands,
        "first_pointer_read_before_first_broad_scan": first_ptr_before_scan,
        "broad_scan_avoided_after_owlog": broad_scan_avoided,
    }

    # Optional relevant vs. peripheral unique file read classification (strictly numeric).
    file_classification: dict | None = None
    if rel_target_set is not None:
        norm_unique: set[str] = set()
        for raw_p in seen_paths:
            np = _normalize_rel_path(raw_p, ws_root)
            if np:
                norm_unique.add(np)
        relevant_cnt = 0
        control_cnt = 0
        peripheral_cnt = 0
        for np in norm_unique:
            if np == "AGENTS.md" or (not exact_rel and np.endswith("/AGENTS.md")):
                control_cnt += 1
            elif _path_matches_set(np, rel_target_set, exact_only=exact_rel):
                relevant_cnt += 1
            else:
                peripheral_cnt += 1
        file_classification = {
            "relevant_file_set_size": len(rel_target_set),
            "relevant_unique_files_read": relevant_cnt,
            "peripheral_unique_files_read": peripheral_cnt,
            "control_instruction_files_read": control_cnt,
        }

    result = {
        "cell": cell,
        "transcript_filename": transcript_path.name,
        "scope": scope_info,
        "user_turns": user_turns,
        "planner_steps": len(planner_steps),
        "models_observed": models_observed,
        "expected_model": expected_model,
        "model_consistent": model_consistent,
        "multiple_models_detected": multiple_models,
        "subagent_invocations": subagent_invocations,
        "provider_tokens": token_summary,
        "per_model_usage": per_model_usage,
        "tool_calls_total": tool_calls_total,
        "tool_calls_by_name": dict(sorted(tool_calls_by_name.items())),
        "owlog_commands": owlog_commands,
        "files_read_total": len(read_file_events) + len(shell_read_events),
        "read_file_tool_calls": len(read_file_events),
        "shell_file_reads": len(shell_read_events),
        "unique_files_read": len(seen_paths),
        "repeated_file_reads": repeated_file_reads,
        "exact_duplicate_read_ranges": exact_duplicate_reads,
        "pointer_first_inspection": pointer_first_summary,
        "tool_output_chars": (
            "unknown (truncated transcript)" if truncated_tool_outputs > 0 else tool_output_chars
        ),
        "owlog_output_chars": (
            "unknown (truncated transcript)" if truncated_tool_outputs > 0 else owlog_output_chars
        ),
        "tool_output_chars_unit": "characters (not provider tokens)",
        "elapsed_seconds": observed_interval_seconds,
        "observed_timestamp_interval_seconds": observed_interval_seconds,
        "observed_timestamp_interval_basis": (
            "last_planner_created_at - first_user_input_created_at "
            "(observed timestamp interval; excludes final response generation duration)"
        ),
        "true_wall_clock_duration_seconds": true_wall_clock_seconds,
        "subscription_quota": "unobservable",
        "warnings": warnings,
    }
    if file_classification is not None:
        result["file_read_classification"] = file_classification
    return result


def _resolve_transcript_arg(transcript: Path | None, conversation_id: str | None) -> Path:
    if transcript is not None:
        return transcript
    assert conversation_id is not None
    if not re.fullmatch(r"[0-9a-fA-F-]{8,64}", conversation_id):
        raise ValueError("Invalid conversation ID format.")
    app_data = Path.home() / ".gemini" / "antigravity" / "brain" / conversation_id / ".system_generated" / "logs"
    full = app_data / "transcript_full.jsonl"
    if full.is_file():
        return full
    raise ValueError(f"transcript_full.jsonl not found for conversation {conversation_id}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only Antigravity transcript metrics extractor (numeric metrics only, no raw transcript export)."
    )
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--transcript", type=Path, help="Path to transcript_full.jsonl.")
    src.add_argument("--conversation-id", help="Antigravity conversation UUID (reads its local transcript_full.jsonl).")
    parser.add_argument("--expected-model", default="gemini-4-neon-medium", help="Expected model ID per planner step.")
    parser.add_argument("--cell", help="Optional benchmark cell label (e.g., A1, B1).")
    parser.add_argument(
        "--max-turns",
        type=int,
        default=None,
        help="Optional positive integer limit on user turns to include (excludes subsequent turns transparently).",
    )
    parser.add_argument("--workspace-root", type=Path, default=None, help="Optional workspace root for relative file normalization.")
    parser.add_argument(
        "--relevant-files-manifest",
        type=Path,
        default=None,
        help="Optional fixture-manifest.json containing task_relevant_files for peripheral read classification.",
    )
    parser.add_argument("--task-id", default=None, help="Task ID key (e.g., T1, T2, T3, T4) inside --relevant-files-manifest.")
    args = parser.parse_args(argv)
    try:
        rel_files: list[str] | None = None
        if args.relevant_files_manifest is not None:
            manifest_data = json.loads(args.relevant_files_manifest.read_text(encoding="utf-8"))
            task_map = manifest_data.get("task_relevant_files", {})
            if not args.task_id or args.task_id not in task_map:
                raise ValueError(f"Task ID {args.task_id!r} not found in manifest task_relevant_files.")
            rel_files = list(task_map[args.task_id])
        path = _resolve_transcript_arg(args.transcript, args.conversation_id)
        report = extract_metrics(
            path,
            expected_model=args.expected_model,
            cell=args.cell,
            max_turns=args.max_turns,
            workspace_root=args.workspace_root,
            relevant_files=rel_files,
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, sort_keys=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
