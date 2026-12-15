"""Lexical recall. Memory text is loaded as data and is never executed."""

from __future__ import annotations

import time
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from typing import Iterable, Protocol

from owlog.audit import confirmed_ids
from owlog.budget import fit, format_block
from owlog.errors import Exit, OwlogError
from owlog.platform_compat import is_link_or_reparse
from owlog.index import analyze_terms, fts_query, has_retired_confirmed, search_ids
from owlog.markdown import Record
from owlog.query import (
    ParsedQuery, and_expr, approximate_match, document_words, equivalent_terms, exact_anchors,
    expansion_query, fold_key, has_exact_anchors, or_expr, parse_query, phrase_expr, token_options,
)
from owlog.security import MAX_QUERY_CHARS, RECORD_ID_RE, looks_like_credential, refuse_symlinks_under_home, safe_child
from owlog.paths import global_db, global_memory, project_db, project_memory
from owlog.store import load_record, read_memory

# Partial search only reads this many OR hits. A note past the cap is not ranked.
CANDIDATE_CAP = 50
SEMANTIC_CAP = 10


class SemanticBackend(Protocol):
    """Optional caller-supplied local ID lookup, scoped to one memory corpus."""

    def candidates(self, query: str, *, project_id: str | None, limit: int) -> Iterable[str]: ...


@dataclass(frozen=True)
class RecallStats:
    text: str
    records: int
    chars: int
    token_estimate: int
    budget_chars: int
    budget_exceeded: bool
    latency_ms: float
    sqlite_bytes: int
    scope: str
    duplicates_skipped: int = 0
    included_ids: tuple[str, ...] = ()
    verified_files: tuple[str, ...] = ()
    stale_refs: tuple[str, ...] = ()
    unverified_claims: tuple[str, ...] = ()


def recall(
    home: Path,
    query: str,
    *,
    project_id: str | None,
    global_only: bool,
    include_global: bool,
    budget: int,
    trace: list[Path] | None = None,
    strict: bool = False,
    include_observed: bool = False,
    max_records: int | None = None,
    session_skip: set[str] | None = None,
    semantic_backend: SemanticBackend | None = None,
    project_root: Path | None = None,
) -> RecallStats:
    if len(query) > MAX_QUERY_CHARS:
        raise OwlogError(Exit.USAGE, "Query is too long.")
    parsed: ParsedQuery | None = None
    match = ""
    if strict:
        match = fts_query(query)
    else:
        parsed = parse_query(query)
    if global_only or project_id is None:
        scope = "global"
    elif include_global:
        scope = "project+preferences"
    else:
        scope = "project"
    audited = confirmed_ids(home)
    started = time.perf_counter()
    ranked: list[Record] = []
    seen_hash: set[str] = set()
    sqlite_bytes = 0
    if scope != "global":
        assert project_id is not None
        ranked.extend(
            _scope_hits(
                home,
                project_db(home, project_id),
                project_memory(home, project_id),
                "project",
                match,
                None,
                audited,
                trace,
                parsed,
                strict,
                seen_hash,
            )
        )
        sqlite_bytes += _size(project_db(home, project_id))
    if scope == "global":
        ranked.extend(
            _scope_hits(
                home,
                global_db(home),
                global_memory(home),
                "global",
                match,
                None,
                audited,
                trace,
                parsed,
                strict,
                seen_hash,
            )
        )
        sqlite_bytes += _size(global_db(home))
    elif include_global:
        ranked.extend(
            _scope_hits(
                home,
                global_db(home),
                global_memory(home),
                "global",
                match,
                "preference",
                audited,
                trace,
                parsed,
                strict,
                seen_hash,
            )
        )
        sqlite_bytes += _size(global_db(home))
    if (semantic_backend is not None and not ranked and parsed is not None
            and not exact_anchors(parsed.tokens) and not looks_like_credential(query)):
        selected_id = project_id if scope != "global" else None
        memory = project_memory(home, selected_id) if selected_id is not None else global_memory(home)
        selected_scope = "project" if selected_id is not None else "global"
        ranked.extend(_semantic_hits(semantic_backend, query, selected_id, memory, selected_scope, audited, trace))
        seen_hash.update(record.content_hash for record in ranked)
    if include_observed:
        ranked.extend(
            _observed_hits(
                home,
                scope=scope,
                project_id=project_id,
                include_global=include_global,
                parsed=parsed,
                strict=strict,
                query=query,
                audited=audited,
                seen_hash=seen_hash,
            )
        )
    latency_ms = round((time.perf_counter() - started) * 1000, 3)
    limit = len(ranked) if max_records is None else max_records
    # A hard count must not drop a note that ties the last kept note. The
    # character budget still stops the list. Recency and id are not the tie.
    if parsed is not None and max_records is not None and 0 < limit < len(ranked):
        boundary = _content_band(ranked[limit - 1], parsed)
        while limit < len(ranked) and _content_band(ranked[limit], parsed) == boundary:
            limit += 1
    window = ranked[:limit]
    skipped = 0
    if session_skip:
        unseen = [record for record in window if record.id not in session_skip]
        skipped = len(window) - len(unseen)
        window = unseen
    blocks = [_block(record) for record in window]
    extra_lines: list[str] = []
    if skipped:
        extra_lines.append(f"session_skipped: {skipped}; reset after compaction")
    if not include_observed and not window:
        observed_candidates = _observed_hits(
            home,
            scope=scope,
            project_id=project_id,
            include_global=include_global,
            parsed=parsed,
            strict=strict,
            query=query,
            audited=audited,
            seen_hash=set(seen_hash),
        )
        if session_skip:
            observed_candidates = [record for record in observed_candidates if record.id not in session_skip]
        if observed_candidates:
            titles = "; ".join(" ".join(record.title.split()) for record in observed_candidates[:3])
            if len(titles) > 120:
                titles = titles[:117].rstrip() + "..."
            extra_lines.append(
                f"observed_matches: {len(observed_candidates)} (unconfirmed; pass --include-observed): {titles}"
            )
    base_extra = tuple(extra_lines)
    try:
        base_text, base_exceeded = fit(scope, blocks, budget, base_extra)
    except OwlogError:
        if not base_extra:
            raise
        base_extra = ()
        base_text, base_exceeded = fit(scope, blocks, budget)
    base_included_count = _count_included(blocks, base_text)

    verified_files: tuple[str, ...] = ()
    stale_refs: tuple[str, ...] = ()
    unverified_claims: tuple[str, ...] = ()
    text = base_text
    exceeded = base_exceeded

    if project_root is not None and base_included_count > 0 and scope != "global":
        from owlog.evidence import format_pointer, resolve_memory_evidence

        query_terms = (
            set(parsed.tokens)
            if parsed is not None
            else {part for part in query.split() if len(part) >= 2}
        )
        ev = resolve_memory_evidence(
            project_root,
            window[:base_included_count],
            query_terms=query_terms,
            max_verified=6,
            max_stale=4,
            max_unverified=4,
        )
        verified_files = tuple(ptr.path for ptr in ev.verified)
        stale_refs = ev.stale_refs
        unverified_claims = ev.unverified_claims

        ev_candidates: list[tuple[str, ...]] = []
        v_full = [format_pointer(ptr) for ptr in ev.verified]
        v_short = v_full[:3]
        g_line = (
            "inspect_guidance: check verify_first files first before broad scans; expand only if evidence is incomplete, stale, or contradictory"
            if v_full
            else ""
        )
        s_line = f"stale_refs: {', '.join(ev.stale_refs)} (missing in repo; verify before relying)" if ev.stale_refs else ""
        u_line = f"unverified_claims: {', '.join(ev.unverified_claims)} (not found in scanned repo files)" if ev.unverified_claims else ""
        vf_full = f"verify_first: {', '.join(v_full)}" if v_full else ""
        vf_short = f"verify_first: {', '.join(v_short)}" if v_short else ""

        for combo in (
            tuple(x for x in (vf_full, s_line, u_line, g_line) if x),
            tuple(x for x in (vf_full, s_line, u_line) if x),
            tuple(x for x in (vf_full, s_line) if x),
            tuple(x for x in (vf_short, s_line) if x),
            tuple(x for x in (vf_short,) if x),
            tuple(x for x in (s_line,) if x),
        ):
            if combo and combo not in ev_candidates:
                ev_candidates.append(combo)

        for ev_lines in ev_candidates:
            try:
                trial_text, trial_exceeded = fit(scope, blocks, budget, base_extra + ev_lines)
            except OwlogError:
                continue
            if _count_included(blocks, trial_text) >= base_included_count:
                text = trial_text
                exceeded = trial_exceeded
                break

    included = window[:_count_included(blocks, text)]
    return RecallStats(
        text=text,
        records=len(included),
        chars=len(text),
        token_estimate=len(text) // 4,
        budget_chars=budget,
        budget_exceeded=exceeded,
        latency_ms=latency_ms,
        sqlite_bytes=sqlite_bytes,
        scope=scope,
        duplicates_skipped=skipped,
        included_ids=tuple(record.id for record in included),
        verified_files=verified_files,
        stale_refs=stale_refs,
        unverified_claims=unverified_claims,
    )


def _content_band(record: Record, parsed: ParsedQuery) -> tuple[bool, int, int]:
    """Title and coverage only. Equal bands stay together under a record cap."""
    options = [token_options(token, expand_i=parsed.expand_i) for token in parsed.tokens]
    title_terms = set(analyze_terms(record.title))
    doc_terms = set(analyze_terms(_document(record)))
    title_hits = sum(1 for option in options if any(parts <= title_terms for parts in option))
    coverage = sum(1 for option in options if any(parts <= doc_terms for parts in option))
    try:
        exact = tuple(fold_key(token) for token in parse_query(record.title).tokens) == tuple(
            fold_key(token) for token in parsed.tokens
        )
    except OwlogError:
        exact = False
    return (exact, title_hits, coverage)


def _block(record: Record) -> str:
    return format_block(
        record.id,
        record.title,
        record.type,
        record.body,
        record.source,
        record.trust,
        files=record.files,
    )


def _observed_hits(
    home: Path,
    *,
    scope: str,
    project_id: str | None,
    include_global: bool,
    parsed: ParsedQuery | None,
    strict: bool,
    query: str,
    audited: set[str],
    seen_hash: set[str],
) -> list[Record]:
    """Score agent observations in memory. They are not inserted into FTS."""
    found: list[Record] = []

    def take(memory: Path, mem_scope: str, type_name: str | None) -> None:
        ranked = _rank_observed(memory, mem_scope, parsed, strict, query, type_name, audited)
        for record in ranked:
            if record.content_hash in seen_hash:
                continue
            seen_hash.add(record.content_hash)
            found.append(record)

    if scope != "global":
        assert project_id is not None
        take(project_memory(home, project_id), "project", None)
    if scope == "global":
        take(global_memory(home), "global", None)
    elif include_global:
        take(global_memory(home), "global", "preference")
    return found


def _rank_observed(
    memory: Path,
    scope: str,
    parsed: ParsedQuery | None,
    strict: bool,
    query: str,
    type_name: str | None,
    audited: set[str],
) -> list[Record]:
    records = [
        record
        for record in read_memory(memory, scope, audited).observed
        if type_name is None or record.type == type_name
    ]
    if not records:
        return []
    if strict or parsed is None:
        tokens = tuple(part for part in query.split() if len(part) >= 2)
        if not tokens:
            return []
        matched: list[Record] = []
        for record in records:
            document = set(analyze_terms(f"{record.title}\n{record.body}\n{' '.join(record.tags)}\n{' '.join(record.files)}"))
            options = [token_options(token, expand_i=False) for token in tokens]
            if all(any(parts <= document for parts in option) for option in options):
                matched.append(record)
        return sorted(matched, key=lambda record: (_rev_stamp(record.updated), record.id))
    return _memory_rank(records, parsed)


def _select_scored(
    scored: list[tuple[Record, float]],
    coverage: dict[str, int],
    matched_idx: dict[str, set[int]],
    tokens: tuple[str, ...],
    expand_i: bool,
) -> list[tuple[Record, float]]:
    """Choose relevant records deterministically across short and verbose multi-term queries."""
    count = len(tokens)
    if count <= 1:
        return [(record, score) for record, score in scored if coverage.get(record.id, 0) >= 1]
    options = [token_options(token, expand_i=expand_i) for token in tokens]

    def _meta_hit_indices(record: Record) -> set[int]:
        meta_terms = set(analyze_terms(f"{record.title}\n{' '.join(record.tags)}\n{' '.join(record.files)}"))
        return {idx for idx, option in enumerate(options) if any(parts <= meta_terms for parts in option)}

    if count <= 4:
        floors = [max(2, (2 * count + 2) // 3)]
        if count >= 3:
            floors.append(count - 1)
        chosen: list[tuple[Record, float]] = []
        for floor in sorted(set(floors), reverse=True):
            chosen = [(record, score) for record, score in scored if coverage.get(record.id, 0) >= floor]
            if chosen:
                break
        if not chosen:
            return []
        if count == 4:
            primary_covered: set[int] = set()
            for record, _score in chosen:
                primary_covered.update(matched_idx.get(record.id, set()))
            if len(primary_covered) < count:
                primary_ids = {record.id for record, _score in chosen}
                for record, score in scored:
                    if record.id in primary_ids or coverage.get(record.id, 0) < 2:
                        continue
                    novel = matched_idx.get(record.id, set()) - primary_covered
                    if novel and (novel & _meta_hit_indices(record)):
                        chosen.append((record, score))
        return chosen

    # Verbose multi-term queries (5+ tokens): keep all notes meeting a clear relevance floor,
    # and rescue focused 2-term secondary notes when they add novel coverage with a title/tag/file hit.
    secondary_floor = max(3, (count + 2) // 3)
    primary = [(record, score) for record, score in scored if coverage.get(record.id, 0) >= secondary_floor]

    if not primary:
        # Never accept a lone loose 2-of-N match; only rescue when >= 2 distinct focused notes
        # genuinely partition a multi-topic query across distinct tokens.
        focused = [
            (record, score)
            for record, score in scored
            if coverage.get(record.id, 0) >= 2 and bool(_meta_hit_indices(record))
        ]
        if len(focused) >= 2:
            union_hits: set[int] = set()
            for record, _score in focused:
                union_hits.update(matched_idx.get(record.id, set()))
            if len(union_hits) >= max(4, (count + 1) // 2):
                return focused
        return []

    primary_covered_union: set[int] = set()
    for record, _score in primary:
        primary_covered_union.update(matched_idx.get(record.id, set()))
    primary_ids = {record.id for record, _score in primary}
    chosen = list(primary)
    for record, score in scored:
        if record.id in primary_ids or coverage.get(record.id, 0) < 2:
            continue
        novel = matched_idx.get(record.id, set()) - primary_covered_union
        if not novel:
            continue
        if _meta_hit_indices(record):
            chosen.append((record, score))
    return chosen


def _memory_rank(records: list[Record], parsed: ParsedQuery) -> list[Record]:
    tokens = parsed.tokens
    anchors = exact_anchors(tokens)
    options = [token_options(token, expand_i=parsed.expand_i) for token in tokens]
    loaded: list[tuple[Record, float]] = []
    coverage: dict[str, int] = {}
    matched_idx: dict[str, set[int]] = {}
    for record in records:
        text = _document(record)
        if not has_exact_anchors(text, anchors):
            continue
        document = set(analyze_terms(text))
        hits = {idx for idx, option in enumerate(options) if any(parts <= document for parts in option)}
        coverage[record.id] = len(hits)
        matched_idx[record.id] = hits
        loaded.append((record, 0.0))
    chosen = _select_scored(loaded, coverage, matched_idx, tokens, parsed.expand_i)
    return _order(chosen, tokens, parsed.expand_i, coverage, set()) if chosen else []


def _count_included(blocks: list[str], text: str) -> int:
    body = text.split("\n\n", 1)[1] if "\n\n" in text else ""
    count = 0
    remaining = body
    for block in blocks:
        if remaining.startswith(block):
            count += 1
            remaining = remaining[len(block) :]
        else:
            break
    return count


def _scope_hits(
    home: Path,
    db: Path,
    memory: Path,
    scope: str,
    match: str,
    type_name: str | None,
    audited: set[str],
    trace: list[Path] | None,
    parsed: ParsedQuery | None,
    strict: bool,
    seen_hash: set[str],
) -> list[Record]:
    refuse_symlinks_under_home(home, db)
    refuse_symlinks_under_home(home, memory)
    if strict:
        found = _hits(db, memory, scope, match, type_name, audited, trace)
    else:
        assert parsed is not None
        found = _smart_hits(db, memory, scope, parsed, type_name, audited, trace)
        if not found and has_retired_confirmed(db):
            found = _current_replacements(memory, scope, parsed, type_name, audited)
        if not found:
            found = _expanded_hits(db, memory, scope, parsed, type_name, audited, trace)
    unique: list[Record] = []
    for record in found:
        if record.content_hash in seen_hash:
            continue
        seen_hash.add(record.content_hash)
        unique.append(record)
    return unique


def _current_replacements(
    memory: Path, scope: str, parsed: ParsedQuery, type_name: str | None, audited: set[str],
) -> list[Record]:
    scan = read_memory(memory, scope, audited)
    retired = [record for record in scan.superseded if record.trust == "confirmed"]
    matches = _memory_rank([r for r in retired if type_name is None or r.type == type_name], parsed)
    if not matches:
        return []
    children: dict[str, list[Record]] = {}
    for record in retired + scan.active:
        for previous_id in record.supersedes:
            children.setdefault(previous_id, []).append(record)
    pending = list(matches)
    seen: set[str] = set()
    found: list[Record] = []
    for record in pending:
        if record.id in seen:
            continue
        seen.add(record.id)
        if record.valid_to is not None:
            pending.extend(children.get(record.id, ()))
        elif type_name is None or record.type == type_name:
            found.append(record)
    return found


def _smart_hits(
    db: Path,
    memory: Path,
    scope: str,
    parsed: ParsedQuery,
    type_name: str | None,
    audited: set[str],
    trace: list[Path] | None,
) -> list[Record]:
    tokens = parsed.tokens
    phrase_ids: set[str] = set()
    if len(tokens) >= 2:
        phrase_ids = {
            record_id
            for record_id, _score, _updated in search_ids(db, phrase_expr(tokens), type_name=type_name)
        }
    rows = search_ids(db, and_expr(tokens, expand_i=parsed.expand_i), type_name=type_name)
    coverage = {record_id: len(tokens) for record_id, _score, _updated in rows}
    anchors = exact_anchors(tokens)
    loaded = _load(memory, scope, rows, type_name, audited, trace)
    if anchors:
        loaded = [(record, score) for record, score in loaded if has_exact_anchors(_document(record), anchors)]
    if (not loaded and len(tokens) >= 2) or len(tokens) >= 5:
        partial_loaded, partial_coverage = _partial(db, memory, scope, parsed, type_name, audited, trace)
        if not loaded:
            loaded, coverage = partial_loaded, partial_coverage
        else:
            seen_ids = {record.id for record, _score in loaded}
            for record, score in partial_loaded:
                if record.id not in seen_ids:
                    seen_ids.add(record.id)
                    loaded.append((record, score))
                    coverage[record.id] = partial_coverage.get(record.id, 0)
    return _order(loaded, tokens, parsed.expand_i, coverage, phrase_ids)


def _partial(
    db: Path,
    memory: Path,
    scope: str,
    parsed: ParsedQuery,
    type_name: str | None,
    audited: set[str],
    trace: list[Path] | None,
) -> tuple[list[tuple[Record, float]], dict[str, int]]:
    tokens = parsed.tokens
    anchors = exact_anchors(tokens)
    match = or_expr(tokens, expand_i=parsed.expand_i)
    if anchors:
        match = f"({and_expr(anchors, expand_i=False)}) AND ({match})"
    rows = search_ids(db, match, type_name=type_name, limit=CANDIDATE_CAP)
    loaded = _load(memory, scope, rows, type_name, audited, trace)
    options = [token_options(token, expand_i=parsed.expand_i) for token in tokens]
    scored: list[tuple[Record, float]] = []
    coverage: dict[str, int] = {}
    matched_idx: dict[str, set[int]] = {}
    for record, score in loaded:
        text = _document(record)
        if not has_exact_anchors(text, anchors):
            continue
        doc_terms = set(analyze_terms(text))
        hits = {idx for idx, option in enumerate(options) if any(parts <= doc_terms for parts in option)}
        coverage[record.id] = len(hits)
        matched_idx[record.id] = hits
        scored.append((record, score))
    chosen = _select_scored(scored, coverage, matched_idx, tokens, parsed.expand_i)
    return (chosen, coverage) if chosen else ([], {})


def _expanded_hits(
    db: Path, memory: Path, scope: str, parsed: ParsedQuery, type_name: str | None,
    audited: set[str], trace: list[Path] | None,
) -> list[Record]:
    match = expansion_query(parsed)
    if match is None:
        return []
    rows = search_ids(db, match, type_name=type_name, limit=CANDIDATE_CAP)
    loaded = _load(memory, scope, rows, type_name, audited, trace)
    anchors = exact_anchors(parsed.tokens)
    tokens = [(fold_key(token.rstrip(".")), token_options(token, expand_i=parsed.expand_i), equivalent_terms(token))
              for token in parsed.tokens]
    candidates = []
    for record, score in loaded:
        text = _document(record)
        if not has_exact_anchors(text, anchors):
            continue
        terms = set(analyze_terms(text))
        words = document_words(text)
        missing = []
        used = set()
        for word, options, aliases in tokens:
            if word in anchors or any(option <= terms for option in options):
                for option in options:
                    used.update(option)
            else:
                missing.append((word, aliases))
        literal = len(tokens) - len(missing)
        if not literal:
            continue
        approximate = 0
        for word, aliases in missing:
            equivalent = (aliases & terms) - used
            if equivalent:
                used.add(min(equivalent))
                continue
            if approximate or not any(
                approximate_match(word, other, turkish=parsed.expand_i) and not used.intersection(analyze_terms(other))
                for other in words
            ):
                break
            approximate += 1
        else:
            candidates.append((-literal, approximate, score, record.id, record))
    if not candidates:
        return []
    ranked = sorted(candidates)
    return [item[-1] for item in ranked if item[:2] == ranked[0][:2]]


def _document(record: Record) -> str:
    return f"{record.title}\n{record.body}\n{' '.join(record.tags)}\n{' '.join(record.files)}"


def _semantic_hits(
    backend: SemanticBackend, query: str, project_id: str | None, memory: Path, scope: str,
    audited: set[str], trace: list[Path] | None,
) -> list[Record]:
    try:
        proposed = list(islice(backend.candidates(query, project_id=project_id, limit=SEMANTIC_CAP), SEMANTIC_CAP))
    except (ImportError, OSError, RuntimeError, ValueError, TypeError):
        return []
    rows = [(item, 0.0, "") for item in proposed if isinstance(item, str) and RECORD_ID_RE.fullmatch(item)]
    unique = {}
    for record, _ in _load(memory, scope, rows, None, audited, trace):
        unique.setdefault(record.content_hash, record)
    return list(unique.values())


def _order(
    loaded: list[tuple[Record, float]],
    tokens: tuple[str, ...],
    expand_i: bool,
    coverage: dict[str, int],
    phrase_ids: set[str],
) -> list[Record]:
    query_keys = tuple(fold_key(token) for token in tokens)
    options = [token_options(token, expand_i=expand_i) for token in tokens]

    def key(item: tuple[Record, float]) -> tuple[object, ...]:
        record, score = item
        title_terms = set(analyze_terms(record.title))
        title_hits = sum(1 for option in options if any(parts <= title_terms for parts in option))
        try:
            exact = tuple(fold_key(token) for token in parse_query(record.title).tokens) == query_keys
        except OwlogError:
            exact = False
        return (
            0 if exact else 1,
            0 if record.id in phrase_ids else 1,
            -title_hits,
            -coverage.get(record.id, 0),
            score,
            _rev_stamp(record.updated),
            record.id,
        )

    return [record for record, _score in sorted(loaded, key=key)]


def _rev_stamp(stamp: str) -> str:
    return "".join(chr(255 - ord(ch)) for ch in stamp)


def _hits(
    db: Path,
    memory: Path,
    scope: str,
    match: str,
    type_name: str | None,
    audited: set[str],
    trace: list[Path] | None,
) -> list[Record]:
    return [
        record
        for record, _score in _load(
            memory,
            scope,
            search_ids(db, match, type_name=type_name),
            type_name,
            audited,
            trace,
        )
    ]


def _load(
    memory: Path,
    scope: str,
    rows: list[tuple[str, float, str]],
    type_name: str | None,
    audited: set[str],
    trace: list[Path] | None,
) -> list[tuple[Record, float]]:
    found: list[tuple[Record, float]] = []
    seen: set[str] = set()
    for record_id, score, _updated in rows:
        if record_id in seen:
            continue
        seen.add(record_id)
        try:
            path = safe_child(memory, f"{record_id}.md")
        except OwlogError as exc:
            raise OwlogError(
                Exit.INDEX,
                "Index contains an unsafe record id. Run: owlog status --rebuild",
            ) from exc
        if trace is not None:
            trace.append(path)
        record = load_record(memory, scope, record_id)
        if record is None or record.id not in audited or record.valid_to is not None or record.trust != "confirmed":
            continue
        if type_name is not None and record.type != type_name:
            continue
        found.append((record, score))
    return found


def _size(path: Path) -> int:
    if is_link_or_reparse(path) or not path.is_file():
        return 0
    return path.stat().st_size
