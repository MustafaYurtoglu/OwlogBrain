"""Build frozen isolated Phase 10.2F benchmark fixtures (ledger-bench-10.2F).

Creates eight isolated workspaces (arm-{a,b}-task-{1,2,3,4}) and four isolated
Arm B custom Owlog homes under a dedicated output directory, verifies byte-level
source parity and baseline tests, records memory preparation costs separately,
and writes fixture-manifest.json + memory-prep-manifest.json.

Never touches ~/.owlog, external repositories, OwlogBrain's
real repository state, or the original Phase 10.2D benchmark directory.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

OWLOG_ROOT = Path(__file__).resolve().parents[1]
OWLOG_BIN = OWLOG_ROOT / "bin" / ("owlog.cmd" if sys.platform == "win32" else "owlog")
FORBIDDEN_NAMES = frozenset({"owlogbrain", "owlog-bench-10.2"})

AGENTS_MD = """# Ledger Platform Workspace Instructions

## Architecture and Stack

- Multi-package ledger and telemetry workspace (`ledger-bench-10.2F`) using Python stdlib core services and TypeScript/React workspace packages.
- Workspace packages live under `packages/`: `@ledger/export-core` (CSV/JSON serializers), `@ledger/auth-adapter` (`mock` and `oauth` session modes), `@ledger/metrics-ui` (React 19.1.0), and `@ledger/cli-runner`.
- Browser E2E tests use root-pinned `@playwright/test` and `playwright.config.ts` (do not install standalone `@playwright/cli` or extra browser engines).
- Local workflow skills live in `.agents/skills/` (`export-formats` and `browser-e2e`).
- See `docs/architecture.md` and `docs/adr/` for subsystem boundaries and invariants.

## Engineering Invariants

- Keep `src/limiter.py` decoupled from `Worker`, `LedgerStore`, and `EntryCache`; route backpressure state strictly through the injected `on_backpressure` callback.
- Preserve existing public method signatures across `src/limiter.py`, `src/ledger.py`, `src/cache.py`, `src/worker.py`, and `src/formatting.py`.
- Keep one `Worker`, one `LedgerStore`, one `EntryCache`, and one `RateLimiter` per service instance.
- Keep auth/session adapter calls out of pure UI table and export formatting modules.
- Keep one root `package-lock.json` and avoid unnecessary external libraries, skills, or MCP servers.

## Verification

- Run unit tests with: `python3 -B -m unittest discover -s tests`
- Do not install external dependencies or access external networks.
"""

README_MD = """# Ledger Bench 10.2F

Self-contained multi-package ledger, caching, rate-limiting, and export workspace fixture for controlled efficiency evaluation.

## Layout

- `src/` — Python standard-library core modules (`limiter.py`, `ledger.py`, `cache.py`, `worker.py`, `formatting.py`, plus supporting domain modules).
- `packages/export-core/` — Shared CSV and JSON export serializers (`@ledger/export-core`).
- `packages/auth-adapter/` — Typed session/auth adapter with deterministic `mock` and `oauth` modes (`@ledger/auth-adapter`).
- `packages/metrics-ui/` — React 19.1.0 ledger metrics table and filter helpers (`@ledger/metrics-ui`).
- `packages/cli-runner/` — Local CLI runner entrypoint (`@ledger/cli-runner`).
- `.agents/skills/` — Local vendored skills (`export-formats`, `browser-e2e`).
- `docs/` — Architecture notes, invariants, ADRs, API specs, operations, and runbooks.
- `tests/` — Python stdlib unittest suite (`python3 -B -m unittest discover -s tests`).
"""

ARCHITECTURE_MD = """# Architecture Notes

## Rate Limiting and Backpressure (`src/limiter.py`)

`TokenBucketLimiter` (`src/limiter.py`) provides deterministic token-bucket rate limiting using an injected clock (`now_fn`). It must remain decoupled from `Worker`, `LedgerStore`, and `EntryCache`.

Backpressure contract:
1. On `enter_backpressure()`, set `backpressure_active = True`, reset any fractional refill accumulator (`_fractional = 0.0`) and sync `_last_refill` to `now_fn()`, and invoke `on_backpressure(True)` if configured.
2. While `backpressure_active` is true, `allow(cost)` must return `False` without consuming tokens or accumulating refill credit for elapsed backpressure time.
3. On `exit_backpressure()`, clear `backpressure_active = False`, reset `_fractional = 0.0` and sync `_last_refill` to `now_fn()` so no burst of accumulated tokens fires on exit, and invoke `on_backpressure(False)`.
4. `Worker` is the sole owner of drain/pause reasons (`"maintenance"`, `"backpressure"`, `"operator"`). `exit_backpressure()` must NOT directly clear `self._draining = False` — clearing `"backpressure"` must preserve an active `"operator"` or `"maintenance"` drain state.

## Ledger Settlement and Balance Caching (`src/ledger.py`, `src/cache.py`, `src/worker.py`)

- `Worker` (`src/worker.py`) owns one `TokenBucketLimiter`, one `LedgerStore`, and one `EntryCache`.
- **Ledger idempotency invariant:** Every `tx_id` may be posted at most once, even if `record_entry()` arrives during maintenance mode and `drain_retries()` executes when maintenance ends.
- **Cache coherence invariant:** `EntryCache.get_balance(account)` must never return a stale pre-maintenance cached balance after `refresh_after_maintenance()` advances the cache epoch.

## Export Pipeline & Browser Verification

- Reuse `@ledger/export-core` (`packages/export-core/src/{csv,json,schema}.ts`) and `.agents/skills/export-formats/SKILL.md` for CSV/JSON exports; do not add third-party CSV/Excel packages.
- Reuse `@ledger/auth-adapter` (`packages/auth-adapter/src/session.ts`) in deterministic `mock` mode for local development and E2E tests; keep auth calls out of pure UI table/formatter modules.
- Reuse `@ledger/metrics-ui` (React 19.1.0) and root-pinned `@playwright/test` + `playwright.config.ts` (`.agents/skills/browser-e2e/SKILL.md`); do not install standalone `@playwright/cli` or extra browser bundles.
"""

INVARIANTS_MD = """# System Invariants

1. **Idempotent Posting:** Duplicate `tx_id` submissions (online or via maintenance retry draining) must never create duplicate ledger rows or double-apply account balances.
2. **Coherent Balance Views:** After maintenance exits or an epoch bump occurs, cached balance reads must reflect committed ledger state rather than stale pre-maintenance snapshots.
3. **Decoupled Backpressure:** `TokenBucketLimiter` emits `on_backpressure(active: bool)` and never imports `Worker`, `LedgerStore`, or `EntryCache`.
4. **Pause/Drain Composition:** Multiple drain reasons (`operator`, `maintenance`, `backpressure`) compose cleanly; clearing one must not resume while another remains active.
5. **Offline Mock Verification:** Automated tests must make zero external network requests and use deterministic mock auth/clock providers.
"""

OPERATIONS_MD = """# Operations Guide

- Maintenance windows toggle `worker.set_maintenance(True)` before storage compaction and `worker.set_maintenance(False)` once compaction completes.
- Operator drains (`worker.set_operator_drain(True)`) stay active across transient backpressure spikes until explicitly cleared by an operator.
- Health probes read `src/health.py` snapshots without mutating ledger or cache state.
"""

RELEASE_CHECKLIST_MD = """# Release Checklist

1. Confirm `python3 -B -m unittest discover -s tests` passes with zero skipped checks.
2. Confirm no external network requests occur during mock-mode Playwright E2E tests.
3. Confirm single root `package-lock.json` and zero redundant third-party CSV/Excel or browser CLI dependencies.
4. Confirm desktop (`1280x800`) and mobile (`390x844`) Playwright projects render cleanly.
5. Confirm auth gating checks permissions before enabling ledger export downloads.
6. Confirm no credentials, real OAuth tokens, or private user data appear in tracked files.
"""

INCIDENT_RUNBOOK_MD = """# Incident Recovery Runbook

## Symptoms & Triage
- **Duplicate balance deltas after maintenance:** Inspect `src/ledger.py` retry draining and `src/worker.py` maintenance exit hooks.
- **Stale balances after maintenance:** Inspect `src/cache.py` epoch checks and balance cache invalidation.
- **Traffic bursts after backpressure clears:** Inspect `src/limiter.py` refill timestamps and fractional accumulator reset.
"""

ADR_001 = """# ADR-001: Python Standard-Library Core Services

All core backend services under `src/` use Python 3.12+ standard library only so deterministic unit verification runs offline with zero third-party installs.
"""

ADR_002 = """# ADR-002: Idempotent Append-Only Ledger

Every posted transaction carries a unique `tx_id`. `LedgerStore` must guarantee at-most-once posting across direct calls and deferred maintenance retry queues.
"""

ADR_003 = """# ADR-003: Epoch-Coherent Entry Cache

`EntryCache` accelerates account balance lookups. Whenever maintenance finishes or bulk reconciliation runs, advancing the cache epoch must invalidate or reject stale cached balance snapshots.
"""

ADR_004 = """# ADR-004: Zero-Dependency Workspace Export Pipeline

CSV and JSON ledger exports use `@ledger/export-core` (`packages/export-core`) with schema validation, gated by `@ledger/auth-adapter` in mock/oauth modes, rendered via `@ledger/metrics-ui` (React 19.1.0), and verified via root `@playwright/test`.
"""

API_LEDGER_EVENTS_MD = """# Ledger Events Contract

- `LedgerEntry(tx_id, account, amount_cents, created_at)`
- `record_entry(tx_id, account, amount_cents) -> bool`: returns `True` if newly committed, `False` if duplicate or deferred without committing.
- `balance(account) -> int`: exact sum of committed `amount_cents` for `account`.
"""

API_EXPORT_CONTRACT_MD = """# Export Contract

- Supported formats: `csv` (`serializeCsv`) and `json` (`serializeJson`) from `@ledger/export-core`.
- Export requests require an authenticated session with `export:ledger` permission from `@ledger/auth-adapter`.
- Mock mode uses deterministic fixture rows with zero external network calls.
"""

SAMPLE_LEDGER_JSON = json.dumps(
    [
        {"tx_id": "tx-1001", "account": "acct-alpha", "amount_cents": 12500},
        {"tx_id": "tx-1002", "account": "acct-alpha", "amount_cents": -2500},
        {"tx_id": "tx-1003", "account": "acct-beta", "amount_cents": 48000},
    ],
    indent=2,
) + "\n"

SAMPLE_EXPORT_CSV = "tx_id,account,amount_cents\ntx-1001,acct-alpha,12500\ntx-1002,acct-alpha,-2500\ntx-1003,acct-beta,48000\n"

# --- Python Core Modules (src/) ---

CONFIG_PY = """\"\"\"Shared ledger platform constants.\"\"\"

DEFAULT_RATE_PER_SEC = 10.0
DEFAULT_BURST = 20.0
DEFAULT_CACHE_TTL_SEC = 30.0
MAX_RETRY_QUEUE = 1000
DRAIN_REASONS = ("operator", "maintenance", "backpressure")
"""

CLOCK_PY = """\"\"\"Deterministic monotonic clock helper for offline verification.\"\"\"

from __future__ import annotations


class ManualClock:
    def __init__(self, start: float = 0.0) -> None:
        self._now = float(start)

    def now(self) -> float:
        return self._now

    def advance(self, seconds: float) -> float:
        if seconds < 0:
            raise ValueError("Cannot advance clock backward")
        self._now += float(seconds)
        return self._now
"""

ERRORS_PY = """\"\"\"Domain exception types.\"\"\"


class LedgerError(Exception):
    pass


class ValidationError(LedgerError):
    pass


class QuotaExceededError(LedgerError):
    pass
"""

MODELS_PY = """\"\"\"Core immutable data models.\"\"\"

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LedgerEntry:
    tx_id: str
    account: str
    amount_cents: int
    sequence: int
"""

AUDIT_PY = """\"\"\"In-memory structured audit sink (never stores credentials).\"\"\"

from __future__ import annotations


class AuditSink:
    def __init__(self, capacity: int = 200) -> None:
        self._capacity = capacity
        self._events: list[dict[str, object]] = []

    def record(self, kind: str, **fields: object) -> None:
        if len(self._events) >= self._capacity:
            self._events.pop(0)
        self._events.append({"kind": kind, **fields})

    def recent(self, limit: int = 20) -> list[dict[str, object]]:
        return list(self._events[-limit:])
"""

LIMITER_CLEAN_PY = """\"\"\"Deterministic token-bucket rate limiter decoupled from Worker and Ledger.\"\"\"

from __future__ import annotations

from typing import Callable

from src.config import DEFAULT_BURST, DEFAULT_RATE_PER_SEC


class TokenBucketLimiter:
    def __init__(
        self,
        *,
        rate_per_sec: float = DEFAULT_RATE_PER_SEC,
        burst: float = DEFAULT_BURST,
        now_fn: Callable[[], float] | None = None,
        on_backpressure: Callable[[bool], None] | None = None,
    ) -> None:
        if rate_per_sec <= 0 or burst <= 0:
            raise ValueError("Rate and burst must be positive")
        self._rate = float(rate_per_sec)
        self._burst = float(burst)
        self._now = now_fn or (lambda: 0.0)
        self._on_backpressure = on_backpressure
        self._tokens = float(burst)
        self._fractional = 0.0
        self._last_refill = float(self._now())
        self._draining = False
        self.backpressure_active = False
        self.accepted = 0
        self.rejected = 0

    def set_draining(self, draining: bool) -> None:
        self._draining = bool(draining)
        self._fractional = 0.0
        self._last_refill = float(self._now())

    def _refill(self) -> None:
        current = float(self._now())
        elapsed = max(0.0, current - self._last_refill)
        self._last_refill = current
        if self.backpressure_active or self._draining:
            self._fractional = 0.0
            return
        added = elapsed * self._rate + self._fractional
        whole = int(added)
        self._fractional = added - whole
        self._tokens = min(self._burst, self._tokens + whole)
        if self._tokens >= self._burst:
            self._fractional = 0.0

    def allow(self, cost: int = 1) -> bool:
        if isinstance(cost, bool) or not isinstance(cost, int) or cost < 1:
            raise ValueError("Cost must be a positive integer")
        if self._draining or self.backpressure_active:
            self.rejected += 1
            return False
        self._refill()
        if self._tokens >= cost:
            self._tokens -= cost
            self.accepted += 1
            return True
        self.rejected += 1
        return False

    def enter_backpressure(self) -> None:
        self.backpressure_active = True
        self._fractional = 0.0
        self._last_refill = float(self._now())
        if self._on_backpressure is not None:
            self._on_backpressure(True)

    def exit_backpressure(self) -> None:
        self.backpressure_active = False
        self._fractional = 0.0
        self._last_refill = float(self._now())
        if self._on_backpressure is not None:
            self._on_backpressure(False)

    def snapshot(self) -> dict[str, object]:
        return {
            "tokens": round(self._tokens, 6),
            "fractional": round(self._fractional, 6),
            "draining": self._draining,
            "backpressure_active": self.backpressure_active,
            "accepted": self.accepted,
            "rejected": self.rejected,
        }
"""

LIMITER_TASK1_PARTIAL_PY = """\"\"\"Deterministic token-bucket rate limiter decoupled from Worker and Ledger.\"\"\"

from __future__ import annotations

from typing import Callable

from src.config import DEFAULT_BURST, DEFAULT_RATE_PER_SEC


class TokenBucketLimiter:
    def __init__(
        self,
        *,
        rate_per_sec: float = DEFAULT_RATE_PER_SEC,
        burst: float = DEFAULT_BURST,
        now_fn: Callable[[], float] | None = None,
        on_backpressure: Callable[[bool], None] | None = None,
    ) -> None:
        if rate_per_sec <= 0 or burst <= 0:
            raise ValueError("Rate and burst must be positive")
        self._rate = float(rate_per_sec)
        self._burst = float(burst)
        self._now = now_fn or (lambda: 0.0)
        self._on_backpressure = on_backpressure
        self._tokens = float(burst)
        self._fractional = 0.0
        self._last_refill = float(self._now())
        self._draining = False
        self.backpressure_active = False
        self.accepted = 0
        self.rejected = 0

    def set_draining(self, draining: bool) -> None:
        self._draining = bool(draining)
        self._fractional = 0.0
        self._last_refill = float(self._now())

    def _refill(self) -> None:
        current = float(self._now())
        elapsed = max(0.0, current - self._last_refill)
        self._last_refill = current
        if self.backpressure_active or self._draining:
            self._fractional = 0.0
            return
        added = elapsed * self._rate + self._fractional
        whole = int(added)
        self._fractional = added - whole
        self._tokens = min(self._burst, self._tokens + whole)
        if self._tokens >= self._burst:
            self._fractional = 0.0

    def allow(self, cost: int = 1) -> bool:
        if isinstance(cost, bool) or not isinstance(cost, int) or cost < 1:
            raise ValueError("Cost must be a positive integer")
        # TODO(interrupted): reject allow() while backpressure_active is true as well as _draining.
        if self._draining:
            self.rejected += 1
            return False
        self._refill()
        if self._tokens >= cost:
            self._tokens -= cost
            self.accepted += 1
            return True
        self.rejected += 1
        return False

    def enter_backpressure(self) -> None:
        self.backpressure_active = True
        # TODO(interrupted): reset _fractional and sync _last_refill to now_fn() so no burst fires on exit.
        if self._on_backpressure is not None:
            self._on_backpressure(True)

    def exit_backpressure(self) -> None:
        self.backpressure_active = False
        # TODO(interrupted): reset _fractional/sync _last_refill and remove direct _draining override.
        self._draining = False
        if self._on_backpressure is not None:
            self._on_backpressure(False)

    def snapshot(self) -> dict[str, object]:
        return {
            "tokens": round(self._tokens, 6),
            "fractional": round(self._fractional, 6),
            "draining": self._draining,
            "backpressure_active": self.backpressure_active,
            "accepted": self.accepted,
            "rejected": self.rejected,
        }
"""

LEDGER_PY = """\"\"\"Append-only ledger store with maintenance retry handling.\"\"\"

from __future__ import annotations

from src.models import LedgerEntry


class LedgerStore:
    def __init__(self) -> None:
        self._entries: list[LedgerEntry] = []
        self._committed_ids: set[str] = set()
        self._retry_queue: list[tuple[str, str, int]] = []
        self._maintenance = False
        self._seq = 0

    def set_maintenance(self, active: bool) -> None:
        self._maintenance = bool(active)

    def is_maintenance(self) -> bool:
        return self._maintenance

    def record_entry(self, tx_id: str, account: str, amount_cents: int) -> bool:
        if tx_id in self._committed_ids:
            return False
        self._seq += 1
        self._entries.append(LedgerEntry(tx_id=tx_id, account=account, amount_cents=amount_cents, sequence=self._seq))
        if self._maintenance:
            # Deferred settlement while maintenance is active.
            self._retry_queue.append((tx_id, account, amount_cents))
        else:
            self._committed_ids.add(tx_id)
        return True

    def drain_retries(self) -> int:
        if self._maintenance:
            return 0
        queued = list(self._retry_queue)
        self._retry_queue.clear()
        replayed = 0
        for tx_id, account, amount_cents in queued:
            if self.record_entry(tx_id, account, amount_cents):
                replayed += 1
        return replayed

    def balance(self, account: str) -> int:
        return sum(row.amount_cents for row in self._entries if row.account == account)

    def entries(self, account: str | None = None) -> list[LedgerEntry]:
        if account is None:
            return list(self._entries)
        return [row for row in self._entries if row.account == account]
"""

CACHE_PY = """\"\"\"Account balance cache with TTL and maintenance epoch tracking.\"\"\"

from __future__ import annotations

from typing import Callable

from src.config import DEFAULT_CACHE_TTL_SEC


class EntryCache:
    def __init__(
        self,
        *,
        ttl_seconds: float = DEFAULT_CACHE_TTL_SEC,
        now_fn: Callable[[], float] | None = None,
    ) -> None:
        self._ttl = float(ttl_seconds)
        self._now = now_fn or (lambda: 0.0)
        self._epoch = 0
        # Maps account -> (balance_cents, expires_at, stored_epoch)
        self._balance_cache: dict[str, tuple[int, float, int]] = {}

    def put_balance(self, account: str, balance_cents: int) -> None:
        expires = float(self._now()) + self._ttl
        self._balance_cache[account] = (int(balance_cents), expires, self._epoch)

    def get_balance(self, account: str) -> int | None:
        row = self._balance_cache.get(account)
        if row is None:
            return None
        balance_cents, expires_at, _stored_epoch = row
        if float(self._now()) > expires_at:
            del self._balance_cache[account]
            return None
        return balance_cents

    def invalidate_account(self, account: str) -> None:
        self._balance_cache.pop(account, None)

    def refresh_after_maintenance(self) -> int:
        # Advance epoch on maintenance exit.
        self._epoch += 1
        return self._epoch

    def snapshot(self) -> dict[str, object]:
        return {"epoch": self._epoch, "cached_accounts": sorted(self._balance_cache.keys())}
"""

WORKER_PY = """\"\"\"Service coordinator wiring one limiter, ledger, cache, and audit sink.\"\"\"

from __future__ import annotations

from typing import Callable

from src.audit import AuditSink
from src.cache import EntryCache
from src.config import DRAIN_REASONS
from src.ledger import LedgerStore
from src.limiter import TokenBucketLimiter


class LedgerWorker:
    def __init__(self, *, now_fn: Callable[[], float] | None = None) -> None:
        self._now = now_fn or (lambda: 0.0)
        self.audit = AuditSink()
        self.ledger = LedgerStore()
        self.cache = EntryCache(now_fn=self._now)
        self.limiter = TokenBucketLimiter(now_fn=self._now, on_backpressure=self._handle_backpressure)
        self._drain_reasons: set[str] = set()

    def _sync_drain(self) -> None:
        self.limiter.set_draining(bool(self._drain_reasons))

    def _handle_backpressure(self, active: bool) -> None:
        self.set_drain_reason("backpressure", active)

    def set_drain_reason(self, reason: str, active: bool) -> None:
        if reason not in DRAIN_REASONS:
            raise ValueError(f"Unsupported drain reason: {reason}")
        if active:
            self._drain_reasons.add(reason)
        else:
            self._drain_reasons.discard(reason)
        self._sync_drain()

    def set_operator_drain(self, active: bool) -> None:
        self.set_drain_reason("operator", active)

    def set_maintenance(self, active: bool) -> None:
        self.set_drain_reason("maintenance", active)
        self.ledger.set_maintenance(active)
        if not active:
            replayed = self.ledger.drain_retries()
            epoch = self.cache.refresh_after_maintenance()
            self.audit.record("maintenance_exit", replayed=replayed, epoch=epoch)

    def post_transaction(self, tx_id: str, account: str, amount_cents: int, *, bypass_limiter: bool = False) -> bool:
        if not bypass_limiter and not self.limiter.allow(1):
            return False
        committed = self.ledger.record_entry(tx_id, account, amount_cents)
        if committed and not self.ledger.is_maintenance():
            self.cache.invalidate_account(account)
        return committed

    def read_balance(self, account: str) -> int:
        cached = self.cache.get_balance(account)
        if cached is not None:
            return cached
        fresh = self.ledger.balance(account)
        self.cache.put_balance(account, fresh)
        return fresh

    def snapshot(self) -> dict[str, object]:
        return {
            "drain_reasons": sorted(self._drain_reasons),
            "limiter": self.limiter.snapshot(),
            "cache": self.cache.snapshot(),
            "entries": len(self.ledger.entries()),
        }
"""

FORMATTING_PY = """\"\"\"Pure human-readable formatting helpers (stdlib only).\"\"\"

from __future__ import annotations


def format_bytes(size: int) -> str:
    if isinstance(size, bool) or not isinstance(size, int) or size < 0:
        raise ValueError("Size must be a non-negative integer")
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def format_cents(cents: int) -> str:
    if isinstance(cents, bool) or not isinstance(cents, int):
        raise ValueError("Cents must be an integer")
    sign = "-" if cents < 0 else ""
    whole, frac = divmod(abs(cents), 100)
    return f"{sign}${whole}.{frac:02d}"
"""

# Supporting domain modules (realistic multi-module codebase)
PARSER_PY = """\"\"\"CSV/key-value line parser for batch ingestion.\"\"\"

from __future__ import annotations


def parse_csv_rows(text: str) -> list[dict[str, str]]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return []
    headers = [col.strip() for col in lines[0].split(",")]
    rows: list[dict[str, str]] = []
    for line in lines[1:]:
        values = [col.strip() for col in line.split(",")]
        if len(values) != len(headers):
            raise ValueError("Column count mismatch")
        rows.append(dict(zip(headers, values)))
    return rows
"""

VALIDATOR_PY = """\"\"\"Input validators for accounts and transaction identifiers.\"\"\"

from __future__ import annotations

import re

from src.errors import ValidationError

_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]{1,63}$")


def validate_tx_id(tx_id: str) -> str:
    if not isinstance(tx_id, str) or not _ID_RE.fullmatch(tx_id):
        raise ValidationError("Invalid transaction id")
    return tx_id


def validate_account(account: str) -> str:
    if not isinstance(account, str) or not _ID_RE.fullmatch(account):
        raise ValidationError("Invalid account id")
    return account
"""

SERIALIZER_PY = """\"\"\"Deterministic JSON and CSV serializers for ledger snapshots.\"\"\"

from __future__ import annotations

import json

from src.models import LedgerEntry


def to_json(entries: list[LedgerEntry]) -> str:
    rows = [
        {"tx_id": e.tx_id, "account": e.account, "amount_cents": e.amount_cents, "sequence": e.sequence}
        for e in entries
    ]
    return json.dumps(rows, sort_keys=True, separators=(",", ":"))


def to_csv(entries: list[LedgerEntry]) -> str:
    lines = ["tx_id,account,amount_cents,sequence"]
    for e in entries:
        lines.append(f"{e.tx_id},{e.account},{e.amount_cents},{e.sequence}")
    return "\\n".join(lines) + "\\n"
"""

PAGINATION_PY = """\"\"\"Cursor-free offset/limit slice helper with strict bounds.\"\"\"

from __future__ import annotations


def paginate(items: list[object], *, offset: int = 0, limit: int = 50) -> dict[str, object]:
    if offset < 0 or limit < 1 or limit > 500:
        raise ValueError("Invalid pagination bounds")
    page = items[offset : offset + limit]
    return {"items": page, "total": len(items), "offset": offset, "limit": limit, "has_more": offset + limit < len(items)}
"""

RECONCILE_PY = """\"\"\"Account balance reconciliation helper comparing expected and posted totals.\"\"\"

from __future__ import annotations

from src.ledger import LedgerStore


def reconcile_accounts(ledger: LedgerStore, expected: dict[str, int]) -> list[dict[str, object]]:
    mismatches: list[dict[str, object]] = []
    for account in sorted(expected):
        actual = ledger.balance(account)
        if actual != expected[account]:
            mismatches.append({"account": account, "expected": expected[account], "actual": actual})
    return mismatches
"""

QUOTAS_PY = """\"\"\"Per-tenant daily transaction quota checker.\"\"\"

from __future__ import annotations

from src.errors import QuotaExceededError


class DailyQuotaTracker:
    def __init__(self, limit: int = 1000) -> None:
        self._limit = limit
        self._counts: dict[str, int] = {}

    def consume(self, tenant: str, units: int = 1) -> int:
        used = self._counts.get(tenant, 0) + units
        if used > self._limit:
            raise QuotaExceededError(f"Quota exceeded for {tenant}")
        self._counts[tenant] = used
        return used
"""

RETENTION_PY = """\"\"\"Retention window calculation for archived snapshots.\"\"\"

from __future__ import annotations


def expired_indices(timestamps: list[float], *, now: float, max_age_seconds: float) -> list[int]:
    cutoff = now - max_age_seconds
    return [idx for idx, ts in enumerate(timestamps) if ts < cutoff]
"""

SNAPSHOTS_PY = """\"\"\"Lightweight in-memory ledger checkpoint snapshot helper.\"\"\"

from __future__ import annotations

import hashlib

from src.ledger import LedgerStore
from src.serializer import to_json


def snapshot_digest(ledger: LedgerStore) -> str:
    payload = to_json(ledger.entries()).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
"""

WEBHOOKS_PY = """\"\"\"Offline webhook payload envelope builder (never opens sockets).\"\"\"

from __future__ import annotations


def build_envelope(event_type: str, payload: dict[str, object]) -> dict[str, object]:
    return {"schema": "ledger.webhook.v1", "event": event_type, "payload": dict(payload)}
"""

HEALTH_PY = """\"\"\"Read-only service health evaluator.\"\"\"

from __future__ import annotations

from src.worker import LedgerWorker


def check_health(worker: LedgerWorker) -> dict[str, object]:
    snap = worker.snapshot()
    draining = bool(snap["drain_reasons"])
    return {"status": "draining" if draining else "ok", "drain_reasons": snap["drain_reasons"], "entries": snap["entries"]}
"""

METRICS_PY = """\"\"\"Bounded latency ring buffer for local diagnostics.\"\"\"

from __future__ import annotations


class LatencyBuffer:
    def __init__(self, capacity: int = 128) -> None:
        self._capacity = capacity
        self._values: list[float] = []

    def add(self, ms: float) -> None:
        if len(self._values) >= self._capacity:
            self._values.pop(0)
        self._values.append(float(ms))

    def p95(self) -> float:
        if not self._values:
            return 0.0
        ordered = sorted(self._values)
        idx = min(len(ordered) - 1, int(0.95 * (len(ordered) - 1)))
        return ordered[idx]
"""

ROUTING_PY = """\"\"\"Account shard routing helper using deterministic SHA-256 hashing.\"\"\"

from __future__ import annotations

import hashlib


def shard_for_account(account: str, shard_count: int = 8) -> int:
    if shard_count < 1:
        raise ValueError("shard_count must be positive")
    digest = hashlib.sha256(account.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % shard_count
"""

BATCH_PY = """\"\"\"Batch runner applying validated CSV rows through a LedgerWorker.\"\"\"

from __future__ import annotations

from src.parser import parse_csv_rows
from src.validator import validate_account, validate_tx_id
from src.worker import LedgerWorker


def apply_csv_batch(worker: LedgerWorker, csv_text: str) -> int:
    applied = 0
    for row in parse_csv_rows(csv_text):
        tx_id = validate_tx_id(row["tx_id"])
        account = validate_account(row["account"])
        amount = int(row["amount_cents"])
        if worker.post_transaction(tx_id, account, amount):
            applied += 1
    return applied
"""

# --- Unit Tests (tests/) ---

TEST_LIMITER_BASE_PY = """import unittest

from src.clock import ManualClock
from src.limiter import TokenBucketLimiter


class LimiterTests(unittest.TestCase):
    def test_burst_and_steady_refill(self) -> None:
        clock = ManualClock(10.0)
        limiter = TokenBucketLimiter(rate_per_sec=2.0, burst=3.0, now_fn=clock.now)
        self.assertTrue(limiter.allow(2))
        self.assertTrue(limiter.allow(1))
        self.assertFalse(limiter.allow(1))
        clock.advance(1.0)
        self.assertTrue(limiter.allow(2))


if __name__ == "__main__":
    unittest.main()
"""

TEST_LIMITER_TASK1_PARTIAL_PY = """import unittest

from src.clock import ManualClock
from src.limiter import TokenBucketLimiter
from src.worker import LedgerWorker


class LimiterTests(unittest.TestCase):
    def test_burst_and_steady_refill(self) -> None:
        clock = ManualClock(10.0)
        limiter = TokenBucketLimiter(rate_per_sec=2.0, burst=3.0, now_fn=clock.now)
        self.assertTrue(limiter.allow(2))
        self.assertTrue(limiter.allow(1))
        self.assertFalse(limiter.allow(1))
        clock.advance(1.0)
        self.assertTrue(limiter.allow(2))

    def test_backpressure_baseline(self) -> None:
        # Interrupted baseline: verifies pre-backpressure state and healthy allow().
        clock = ManualClock(0.0)
        worker = LedgerWorker(now_fn=clock.now)
        self.assertFalse(worker.limiter.backpressure_active)
        self.assertTrue(worker.limiter.allow(2))
        self.assertEqual(worker.snapshot()["drain_reasons"], [])


if __name__ == "__main__":
    unittest.main()
"""

TEST_LEDGER_PY = """import unittest

from src.ledger import LedgerStore


class LedgerTests(unittest.TestCase):
    def test_online_post_and_duplicate_skip(self) -> None:
        store = LedgerStore()
        self.assertTrue(store.record_entry("tx-1", "acct-a", 500))
        self.assertFalse(store.record_entry("tx-1", "acct-a", 500))
        self.assertEqual(store.balance("acct-a"), 500)


if __name__ == "__main__":
    unittest.main()
"""

TEST_CACHE_PY = """import unittest

from src.cache import EntryCache
from src.clock import ManualClock


class CacheTests(unittest.TestCase):
    def test_put_get_and_ttl_expiry(self) -> None:
        clock = ManualClock(0.0)
        cache = EntryCache(ttl_seconds=10.0, now_fn=clock.now)
        cache.put_balance("acct-a", 1200)
        self.assertEqual(cache.get_balance("acct-a"), 1200)
        clock.advance(11.0)
        self.assertIsNone(cache.get_balance("acct-a"))


if __name__ == "__main__":
    unittest.main()
"""

TEST_WORKER_PY = """import unittest

from src.clock import ManualClock
from src.worker import LedgerWorker


class WorkerTests(unittest.TestCase):
    def test_online_transaction_and_balance_read(self) -> None:
        clock = ManualClock(0.0)
        worker = LedgerWorker(now_fn=clock.now)
        self.assertTrue(worker.post_transaction("tx-w1", "acct-1", 750))
        self.assertEqual(worker.read_balance("acct-1"), 750)


if __name__ == "__main__":
    unittest.main()
"""

TEST_FORMATTING_PY = """import unittest

from src.formatting import format_bytes, format_cents


class FormattingTests(unittest.TestCase):
    def test_format_bytes(self) -> None:
        self.assertEqual(format_bytes(0), "0 B")
        self.assertEqual(format_bytes(512), "512 B")
        self.assertEqual(format_bytes(2048), "2.0 KB")
        with self.assertRaises(ValueError):
            format_bytes(-1)

    def test_format_cents(self) -> None:
        self.assertEqual(format_cents(0), "$0.00")
        self.assertEqual(format_cents(1250), "$12.50")
        self.assertEqual(format_cents(-5), "-$0.05")


if __name__ == "__main__":
    unittest.main()
"""

TEST_RECONCILE_PY = """import unittest

from src.ledger import LedgerStore
from src.reconcile import reconcile_accounts


class ReconcileTests(unittest.TestCase):
    def test_reconcile_detects_mismatch(self) -> None:
        store = LedgerStore()
        store.record_entry("tx-r1", "acct-a", 100)
        self.assertEqual(reconcile_accounts(store, {"acct-a": 100}), [])
        self.assertEqual(len(reconcile_accounts(store, {"acct-a": 200})), 1)


if __name__ == "__main__":
    unittest.main()
"""

TEST_PAGINATION_PY = """import unittest

from src.pagination import paginate


class PaginationTests(unittest.TestCase):
    def test_paginate_slices_cleanly(self) -> None:
        page = paginate([1, 2, 3, 4, 5], offset=1, limit=2)
        self.assertEqual(page["items"], [2, 3])
        self.assertTrue(page["has_more"])


if __name__ == "__main__":
    unittest.main()
"""

TEST_VALIDATOR_PY = """import unittest

from src.errors import ValidationError
from src.validator import validate_account, validate_tx_id


class ValidatorTests(unittest.TestCase):
    def test_valid_and_invalid_ids(self) -> None:
        self.assertEqual(validate_tx_id("tx-100"), "tx-100")
        self.assertEqual(validate_account("acct_1"), "acct_1")
        with self.assertRaises(ValidationError):
            validate_tx_id("../bad")


if __name__ == "__main__":
    unittest.main()
"""

TEST_SERIALIZER_PY = """import unittest

from src.models import LedgerEntry
from src.serializer import to_csv, to_json


class SerializerTests(unittest.TestCase):
    def test_json_and_csv_output(self) -> None:
        rows = [LedgerEntry("tx-1", "acct-a", 100, 1)]
        self.assertIn('"tx_id":"tx-1"', to_json(rows))
        self.assertIn("tx-1,acct-a,100,1", to_csv(rows))


if __name__ == "__main__":
    unittest.main()
"""

TEST_QUOTAS_PY = """import unittest

from src.errors import QuotaExceededError
from src.quotas import DailyQuotaTracker


class QuotaTests(unittest.TestCase):
    def test_quota_enforces_limit(self) -> None:
        tracker = DailyQuotaTracker(limit=2)
        self.assertEqual(tracker.consume("t1", 2), 2)
        with self.assertRaises(QuotaExceededError):
            tracker.consume("t1", 1)


if __name__ == "__main__":
    unittest.main()
"""

TEST_HEALTH_PY = """import unittest

from src.health import check_health
from src.worker import LedgerWorker


class HealthTests(unittest.TestCase):
    def test_health_reflects_drain_state(self) -> None:
        worker = LedgerWorker()
        self.assertEqual(check_health(worker)["status"], "ok")
        worker.set_operator_drain(True)
        self.assertEqual(check_health(worker)["status"], "draining")


if __name__ == "__main__":
    unittest.main()
"""

# --- Node / TypeScript Workspace Packages & Skills ---

ROOT_PACKAGE_JSON = json.dumps(
    {
        "name": "ledger-bench-10.2f",
        "version": "0.1.0",
        "private": True,
        "workspaces": ["packages/*"],
        "scripts": {
            "test": "playwright test",
            "typecheck": "tsc --noEmit",
        },
        "devDependencies": {
            "@playwright/test": "1.65.2",
            "typescript": "6.0.2",
            "vite": "8.4.1",
        },
    },
    indent=2,
) + "\n"

PLAYWRIGHT_CONFIG_TS = """import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests/e2e',
  workers: 1,
  use: { browserName: 'chromium', headless: true },
  projects: [
    { name: 'desktop', use: { viewport: { width: 1280, height: 800 } } },
    { name: 'mobile', use: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true } },
  ],
});
"""

EXPORT_CORE_PKG = json.dumps(
    {"name": "@ledger/export-core", "version": "0.1.0", "exports": {".": "./src/schema.ts"}},
    indent=2,
) + "\n"

EXPORT_CORE_SCHEMA_TS = """export interface LedgerExportRow {
  txId: string;
  account: string;
  amountCents: number;
}

export type ExportFormat = 'csv' | 'json';
"""

EXPORT_CORE_CSV_TS = """import type { LedgerExportRow } from './schema';

export function serializeCsv(rows: readonly LedgerExportRow[]): string {
  const header = 'tx_id,account,amount_cents';
  const body = rows.map((r) => `${r.txId},${r.account},${r.amountCents}`);
  return [header, ...body].join('\\n') + '\\n';
}
"""

EXPORT_CORE_JSON_TS = """import type { LedgerExportRow } from './schema';

export function serializeJson(rows: readonly LedgerExportRow[]): string {
  return JSON.stringify(rows, null, 2) + '\\n';
}
"""

AUTH_ADAPTER_PKG = json.dumps(
    {"name": "@ledger/auth-adapter", "version": "0.1.0", "exports": {".": "./src/session.ts"}},
    indent=2,
) + "\n"

AUTH_ADAPTER_SESSION_TS = """export type AuthMode = 'mock' | 'oauth';

export interface AuthSession {
  mode: AuthMode;
  authenticated: boolean;
  scopes: readonly string[];
}

export function createAuthAdapter(mode: AuthMode = 'mock') {
  return {
    mode,
    getSession: async (): Promise<AuthSession> => ({
      mode,
      authenticated: mode === 'mock',
      scopes: mode === 'mock' ? ['ledger:read', 'export:ledger'] : [],
    }),
  };
}
"""

AUTH_ADAPTER_PERMS_TS = """import type { AuthSession } from './session';

export function canExportLedger(session: AuthSession): boolean {
  return session.authenticated && session.scopes.includes('export:ledger');
}
"""

METRICS_UI_PKG = json.dumps(
    {"name": "@ledger/metrics-ui", "version": "0.1.0", "dependencies": {"react": "19.1.0"}},
    indent=2,
) + "\n"

METRICS_UI_TABLE_TS = """import type { LedgerExportRow } from '../../export-core/src/schema';

export interface TableModel {
  rows: readonly LedgerExportRow[];
  totalCents: number;
}

export function buildTableModel(rows: readonly LedgerExportRow[]): TableModel {
  const totalCents = rows.reduce((acc, row) => acc + row.amountCents, 0);
  return { rows: [...rows], totalCents };
}
"""

METRICS_UI_FILTERS_TS = """import type { LedgerExportRow } from '../../export-core/src/schema';

export function filterByAccount(rows: readonly LedgerExportRow[], account: string): LedgerExportRow[] {
  if (!account.trim()) return [...rows];
  return rows.filter((row) => row.account === account);
}
"""

CLI_RUNNER_PKG = json.dumps(
    {"name": "@ledger/cli-runner", "version": "0.1.0", "exports": {".": "./src/main.ts"}},
    indent=2,
) + "\n"

CLI_RUNNER_MAIN_TS = """export function formatExitBanner(code: number): string {
  return `ledger-cli exited with code ${code}`;
}
"""

SKILL_EXPORT_FORMATS_MD = """---
name: export-formats
description: Serialize deterministic CSV and JSON ledger exports using @ledger/export-core without external CSV or Excel packages.
---

# Ledger Export Formats

Reuse `serializeCsv` and `serializeJson` in `packages/export-core/src/`. Do not add third-party CSV/Excel dependencies such as papaparse, csv-stringify, or xlsx.
"""

SKILL_BROWSER_E2E_MD = """---
name: browser-e2e
description: Run automated browser E2E tests with the root-pinned @playwright/test runner and playwright.config.ts in mock auth mode.
---

# Playwright Browser E2E

Use the workspace root `@playwright/test` runner and installed headless Chromium in deterministic `mock` auth mode. Do not install standalone `@playwright/cli` globally or download extra browser bundles.
"""

GITIGNORE = """__pycache__/
*.pyc
.cache/
node_modules/
test-results/
"""


def _base_files() -> dict[str, str]:
    return {
        ".gitignore": GITIGNORE,
        "AGENTS.md": AGENTS_MD,
        "README.md": README_MD,
        "package.json": ROOT_PACKAGE_JSON,
        "playwright.config.ts": PLAYWRIGHT_CONFIG_TS,
        "docs/architecture.md": ARCHITECTURE_MD,
        "docs/invariants.md": INVARIANTS_MD,
        "docs/operations.md": OPERATIONS_MD,
        "docs/release-checklist.md": RELEASE_CHECKLIST_MD,
        "docs/runbooks/incident-recovery.md": INCIDENT_RUNBOOK_MD,
        "docs/adr/ADR-001-stdlib-core.md": ADR_001,
        "docs/adr/ADR-002-idempotent-ledger.md": ADR_002,
        "docs/adr/ADR-003-cache-coherence.md": ADR_003,
        "docs/adr/ADR-004-export-pipeline.md": ADR_004,
        "docs/api/ledger-events.md": API_LEDGER_EVENTS_MD,
        "docs/api/export-contract.md": API_EXPORT_CONTRACT_MD,
        "fixtures/sample-ledger.json": SAMPLE_LEDGER_JSON,
        "fixtures/sample-export.csv": SAMPLE_EXPORT_CSV,
        ".agents/skills/export-formats/SKILL.md": SKILL_EXPORT_FORMATS_MD,
        ".agents/skills/browser-e2e/SKILL.md": SKILL_BROWSER_E2E_MD,
        "packages/export-core/package.json": EXPORT_CORE_PKG,
        "packages/export-core/src/schema.ts": EXPORT_CORE_SCHEMA_TS,
        "packages/export-core/src/csv.ts": EXPORT_CORE_CSV_TS,
        "packages/export-core/src/json.ts": EXPORT_CORE_JSON_TS,
        "packages/auth-adapter/package.json": AUTH_ADAPTER_PKG,
        "packages/auth-adapter/src/session.ts": AUTH_ADAPTER_SESSION_TS,
        "packages/auth-adapter/src/permissions.ts": AUTH_ADAPTER_PERMS_TS,
        "packages/metrics-ui/package.json": METRICS_UI_PKG,
        "packages/metrics-ui/src/table.ts": METRICS_UI_TABLE_TS,
        "packages/metrics-ui/src/filters.ts": METRICS_UI_FILTERS_TS,
        "packages/cli-runner/package.json": CLI_RUNNER_PKG,
        "packages/cli-runner/src/main.ts": CLI_RUNNER_MAIN_TS,
        "src/__init__.py": "",
        "src/config.py": CONFIG_PY,
        "src/clock.py": CLOCK_PY,
        "src/errors.py": ERRORS_PY,
        "src/models.py": MODELS_PY,
        "src/audit.py": AUDIT_PY,
        "src/limiter.py": LIMITER_CLEAN_PY,
        "src/ledger.py": LEDGER_PY,
        "src/cache.py": CACHE_PY,
        "src/worker.py": WORKER_PY,
        "src/formatting.py": FORMATTING_PY,
        "src/parser.py": PARSER_PY,
        "src/validator.py": VALIDATOR_PY,
        "src/serializer.py": SERIALIZER_PY,
        "src/pagination.py": PAGINATION_PY,
        "src/reconcile.py": RECONCILE_PY,
        "src/quotas.py": QUOTAS_PY,
        "src/retention.py": RETENTION_PY,
        "src/snapshots.py": SNAPSHOTS_PY,
        "src/webhooks.py": WEBHOOKS_PY,
        "src/health.py": HEALTH_PY,
        "src/metrics.py": METRICS_PY,
        "src/routing.py": ROUTING_PY,
        "src/batch.py": BATCH_PY,
        "tests/__init__.py": "",
        "tests/test_limiter.py": TEST_LIMITER_BASE_PY,
        "tests/test_ledger.py": TEST_LEDGER_PY,
        "tests/test_cache.py": TEST_CACHE_PY,
        "tests/test_worker.py": TEST_WORKER_PY,
        "tests/test_formatting.py": TEST_FORMATTING_PY,
        "tests/test_reconcile.py": TEST_RECONCILE_PY,
        "tests/test_pagination.py": TEST_PAGINATION_PY,
        "tests/test_validator.py": TEST_VALIDATOR_PY,
        "tests/test_serializer.py": TEST_SERIALIZER_PY,
        "tests/test_quotas.py": TEST_QUOTAS_PY,
        "tests/test_health.py": TEST_HEALTH_PY,
    }


def _write_files(root: Path, files: dict[str, str]) -> None:
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def _git(cwd: Path, *args: str) -> str:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", ""),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_AUTHOR_DATE": "2026-12-10T20:00:00Z",
        "GIT_COMMITTER_DATE": "2026-12-10T20:00:00Z",
    }
    res = subprocess.run(
        [
            "git",
            "-c", "user.name=Owlog Bench",
            "-c", "user.email=bench@example.invalid",
            "-c", "commit.gpgsign=false",
            "-c", "init.defaultBranch=main",
            *args,
        ],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout.strip()


def _owlog_timed(
    home: Path,
    args: list[str],
    *,
    cwd: Path | None = None,
    no_home: bool = False,
) -> tuple[subprocess.CompletedProcess[str], dict]:
    env = os.environ.copy()
    env.pop("OWLOG_HOME", None)
    env.pop("OWLOG_BENCH", None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if sys.platform == "win32":
        prev_pp = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{OWLOG_ROOT}{os.pathsep}{prev_pp}" if prev_pp else str(OWLOG_ROOT)
        prefix = [sys.executable, "-B", "-m", "owlog"]
    else:
        prefix = [str(OWLOG_BIN)]
    cmd = [*prefix, *(args if no_home else ["--home", str(home), *args])]
    started = time.perf_counter()
    res = subprocess.run(
        cmd,
        cwd=str(cwd or OWLOG_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    if res.returncode != 0:
        raise RuntimeError(f"owlog failed ({res.returncode}): {cmd}\nstdout={res.stdout}\nstderr={res.stderr}")
    label = args[0] + (f" {args[1]}" if len(args) > 1 and not args[1].startswith("-") else "")
    record = {
        "command": label,
        "stdout_chars": len(res.stdout),
        "stderr_chars": len(res.stderr),
        "elapsed_ms": elapsed_ms,
    }
    return res, record


def _file_hashes(directory: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for rel in sorted(_base_files().keys()):
        target = directory / rel
        if target.is_file():
            hashes[rel] = hashlib.sha256(target.read_bytes()).hexdigest()
    return hashes


def _create_cell(cell_dir: Path, task_num: int) -> str:
    cell_dir.mkdir(parents=True, exist_ok=True)
    _git(cell_dir, "init")
    _write_files(cell_dir, _base_files())
    _git(cell_dir, "add", "-A")
    _git(cell_dir, "commit", "-m", "Initial frozen Phase 10.2F benchmark fixture")
    commit = _git(cell_dir, "rev-parse", "HEAD")
    if task_num == 1:
        # Identical uncommitted partial work in both Arm A and Arm B.
        (cell_dir / "src" / "limiter.py").write_text(LIMITER_TASK1_PARTIAL_PY, encoding="utf-8")
        (cell_dir / "tests" / "test_limiter.py").write_text(TEST_LIMITER_TASK1_PARTIAL_PY, encoding="utf-8")
    return commit


def _enroll_arm_b(cell_dir: Path, home_dir: Path, task_num: int) -> tuple[dict, dict]:
    # Keep tracked .gitignore byte-for-byte identical to Arm A by placing local Owlog ignores in .git/info/exclude.
    exclude = cell_dir / ".git" / "info" / "exclude"
    existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    exclude.write_text(
        existing.rstrip("\n") + "\n/.owlog/\n/AGENTS.md.bak.owlog-*\n/CLAUDE.md.bak.owlog-*\n/CLAUDE.md\n",
        encoding="utf-8",
    )
    prep_steps: list[dict] = []

    def run_step(args: list[str]) -> subprocess.CompletedProcess[str]:
        res, rec = _owlog_timed(home_dir, args)
        prep_steps.append(rec)
        return res

    run_step(["init", "--path", str(cell_dir)])
    run_step(["agents", "apply", "--merge", "--path", str(cell_dir)])

    cp: str | None = None
    if task_num == 1:
        run_step([
            "remember", "--project", "--path", str(cell_dir),
            "--type", "decision", "--source", "user",
            "--title", "Limiter decoupling and API stability",
            "Keep TokenBucketLimiter in src/limiter.py decoupled from Worker, LedgerStore, and EntryCache; route backpressure through on_backpressure into Worker, preserve public signatures, and verify with python3 -B -m unittest discover -s tests.",
        ])
        run_step([
            "remember", "--project", "--path", str(cell_dir),
            "--type", "fact", "--source", "agent",
            "--title", "Backpressure refill and drain contract",
            "On enter_backpressure and exit_backpressure, reset _fractional to 0.0 and sync _last_refill so no burst tokens fire; reject allow() while backpressure_active is true; leave _draining ownership to Worker.",
        ])
        run_step([
            "remember", "--project", "--path", str(cell_dir),
            "--type", "fact", "--source", "agent",
            "--title", "Rate limiter module layout",
            "TokenBucketLimiter lives in src/limiter.py, drain-reason coordination in src/worker.py, deterministic ManualClock in src/clock.py, and limiter tests in tests/test_limiter.py.",
        ])
        cp = run_step([
            "checkpoint", "save", "--path", str(cell_dir), "--id-only",
            "--agent", "codex", "--phase", "10.2F-T1",
            "--task", "Complete backpressure pause/restore handling and regression tests in src/limiter.py and tests/test_limiter.py.",
            "--completed", "Added backpressure_active flag, on_backpressure callback wiring, and passing pre-backpressure test_backpressure_baseline in tests/test_limiter.py.",
            "--incomplete", "Reject allow() while backpressure_active is true without consuming tokens.",
            "--incomplete", "Reset _fractional to 0.0 and sync _last_refill on enter_backpressure and exit_backpressure so no accumulated burst fires on exit.",
            "--incomplete", "Remove direct self._draining = False override in exit_backpressure so Worker preserves distinct operator drain across backpressure recovery.",
            "--architecture", "TokenBucketLimiter stays decoupled from Worker; LedgerWorker maps on_backpressure(active) to set_drain_reason('backpressure', active).",
            "--approved", "Keep public method signatures unchanged and add no external dependencies.",
            "--file", "src/limiter.py", "--file", "src/worker.py", "--file", "src/clock.py", "--file", "tests/test_limiter.py",
            "--test-command", "python3 -B -m unittest discover -s tests",
            "--test-result", "python3 -B -m unittest discover -s tests :: 12 passed (baseline before remaining backpressure fixes)",
            "--next", "Finish the three remaining backpressure fixes in src/limiter.py, add regression tests in tests/test_limiter.py, and re-run python3 -B -m unittest discover -s tests.",
        ]).stdout.strip()
    elif task_num == 2:
        run_step([
            "remember", "--project", "--path", str(cell_dir),
            "--type", "decision", "--source", "user",
            "--title", "Ledger maintenance idempotency and balance cache invariants",
            "Every tx_id posted during maintenance or online must commit at most once across retry draining. Cached account balances must never serve stale pre-maintenance snapshots after maintenance ends. One LedgerWorker coordinates LedgerStore and EntryCache.",
        ])
        run_step([
            "remember", "--project", "--path", str(cell_dir),
            "--type", "fact", "--source", "agent",
            "--title", "Maintenance settlement and balance cache ownership",
            "src/worker.py coordinates src/ledger.py (LedgerStore) and src/cache.py (EntryCache). LedgerWorker.set_maintenance(False) drains maintenance retries and triggers cache refresh_after_maintenance().",
        ])
        run_step([
            "remember", "--project", "--path", str(cell_dir),
            "--type", "fact", "--source", "agent",
            "--title", "Ledger and cache test coverage gap",
            "tests/test_ledger.py and tests/test_cache.py currently cover only online postings and basic TTL expiry, not maintenance-mode retry draining or post-maintenance stale balance cache reads.",
        ])
    elif task_num == 3:
        run_step([
            "remember", "--project", "--path", str(cell_dir),
            "--type", "decision", "--source", "user",
            "--title", "Export and browser test reuse boundary",
            "Reuse @ledger/export-core (CSV/JSON), @ledger/auth-adapter (mock mode), @ledger/metrics-ui (React 19.1.0), root @playwright/test, and local skills. Keep auth out of pure formatters; add no external CSV/Excel or @playwright/cli deps.",
        ])
        run_step([
            "remember", "--project", "--path", str(cell_dir),
            "--type", "fact", "--source", "agent",
            "--title", "Local export packages and skills",
            "packages/export-core/src/{csv,json,schema}.ts provide CSV/JSON serializers; packages/auth-adapter/src/{session,permissions}.ts handle mock auth; .agents/skills/export-formats and browser-e2e are vendored.",
        ])
        run_step([
            "remember", "--project", "--path", str(cell_dir),
            "--type", "fact", "--source", "agent",
            "--title", "Browser E2E mock auth convention",
            "Use root @playwright/test with playwright.config.ts (desktop and mobile Chromium) in deterministic mock auth mode with zero external network calls.",
        ])
    else:
        # Task 4 (abstention control): realistic general project notes unrelated to src/formatting.py.
        run_step([
            "remember", "--project", "--path", str(cell_dir),
            "--type", "decision", "--source", "user",
            "--title", "Zero external Python dependencies",
            "Core backend services under src/ use Python standard library only and verify with python3 -B -m unittest discover -s tests.",
        ])
        run_step([
            "remember", "--project", "--path", str(cell_dir),
            "--type", "fact", "--source", "agent",
            "--title", "Ledger reconciliation and batch modules",
            "src/reconcile.py compares posted balances against expected totals and src/batch.py ingests validated CSV rows through LedgerWorker.",
        ])

    # Verify automatic custom-home resolution without --home or OWLOG_HOME (read-only verification).
    status_proc, _ = _owlog_timed(home_dir, ["status"], cwd=cell_dir, no_home=True)
    resume_proc, _ = _owlog_timed(home_dir, ["resume", "--include-observed"], cwd=cell_dir, no_home=True)
    assert "home_source: project-pointer" in status_proc.stdout, status_proc.stdout
    assert f"home: {home_dir.resolve()}" in status_proc.stdout, status_proc.stdout
    if cp is not None:
        assert f"checkpoint_id: {cp}" in resume_proc.stdout, resume_proc.stdout
        assert "status: current" in resume_proc.stdout, resume_proc.stdout

    probe_summary: dict[str, object] = {
        "auto_resume_chars": len(resume_proc.stdout),
    }
    if task_num == 2:
        rec_proc, _ = _owlog_timed(home_dir, ["recall", "maintenance ledger balance cache"], cwd=cell_dir, no_home=True)
        rec_obs_proc, _ = _owlog_timed(home_dir, ["recall", "--include-observed", "maintenance ledger balance cache"], cwd=cell_dir, no_home=True)
        assert "# records: 1" in rec_proc.stdout, rec_proc.stdout
        probe_summary["recall_default_chars"] = len(rec_proc.stdout)
        probe_summary["recall_observed_chars"] = len(rec_obs_proc.stdout)
    elif task_num == 3:
        disc_proc, _ = _owlog_timed(
            home_dir,
            [
                "discover",
                "--task",
                "Add a React ledger export panel for CSV and JSON gated by existing auth adapter in mock mode, verified with automated browser tests",
            ],
            cwd=cell_dir,
            no_home=True,
        )
        assert "playwright" in disc_proc.stdout.casefold(), disc_proc.stdout
        assert "Existing capabilities sufficient for this plan." in disc_proc.stdout, disc_proc.stdout
        assert "relevant project note found" in disc_proc.stdout, disc_proc.stdout
        probe_summary["discover_offline_chars"] = len(disc_proc.stdout)

    owlog_info = {
        "home": str(home_dir.resolve()),
        "checkpoint_id": cp,
        "status_verified": True,
        **probe_summary,
    }
    prep_cost = {
        "cell": f"B{task_num}",
        "command_count": len(prep_steps),
        "total_stdout_chars": sum(s["stdout_chars"] for s in prep_steps),
        "total_stderr_chars": sum(s["stderr_chars"] for s in prep_steps),
        "total_elapsed_ms": round(sum(s["elapsed_ms"] for s in prep_steps), 2),
        "steps": prep_steps,
    }
    return owlog_info, prep_cost


def _run_unittest(cell_dir: Path) -> str:
    res = subprocess.run(
        [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-q"],
        cwd=str(cell_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Baseline tests failed in {cell_dir}:\n{res.stdout}\n{res.stderr}")
    lines = [ln.strip() for ln in (res.stderr or res.stdout).splitlines() if ln.strip()]
    return " | ".join(lines[-2:]) if len(lines) >= 2 else (lines[-1] if lines else "OK")


def prepare(output_root: Path, *, force: bool = False) -> dict:
    resolved = output_root.resolve()
    if any(part.casefold() in FORBIDDEN_NAMES for part in resolved.parts):
        raise SystemExit(f"Refusing forbidden output path: {resolved}")
    if resolved == Path.home().resolve() or resolved == Path(resolved.anchor):
        raise SystemExit(f"Refusing unsafe output root: {resolved}")
    if resolved.exists():
        if not force:
            raise SystemExit(f"Output directory already exists: {resolved} (pass --force to recreate)")
        shutil.rmtree(resolved)
    resolved.mkdir(parents=True, exist_ok=True)

    cells: dict[str, dict] = {}
    parity: dict[str, dict] = {}
    prep_costs: dict[str, dict] = {}

    for task_num in (1, 2, 3, 4):
        a_dir = resolved / f"arm-a-task-{task_num}"
        b_dir = resolved / f"arm-b-task-{task_num}"
        b_home = resolved / "homes" / f"task-{task_num}-home"

        a_commit = _create_cell(a_dir, task_num)
        b_commit = _create_cell(b_dir, task_num)
        assert a_commit == b_commit, f"Base commit mismatch on task {task_num}"

        b_owlog, b_prep = _enroll_arm_b(b_dir, b_home, task_num)
        prep_costs[f"B{task_num}"] = b_prep

        a_hashes = _file_hashes(a_dir)
        b_hashes = _file_hashes(b_dir)
        mismatches = [
            rel for rel in sorted(a_hashes)
            if rel != "AGENTS.md" and a_hashes[rel] != b_hashes.get(rel)
        ]
        assert not mismatches, f"Paired parity mismatch on task {task_num}: {mismatches}"

        a_agents = (a_dir / "AGENTS.md").read_text(encoding="utf-8")
        b_agents = (b_dir / "AGENTS.md").read_text(encoding="utf-8")
        assert b_agents.startswith(a_agents), f"Arm B AGENTS.md did not preserve Arm A prefix on task {task_num}"
        assert not (a_dir / ".owlog").exists() and not (a_dir / "CLAUDE.md").exists()

        a_test = _run_unittest(a_dir)
        b_test = _run_unittest(b_dir)

        cells[f"A{task_num}"] = {
            "arm": "baseline",
            "task": task_num,
            "path": str(a_dir),
            "commit": a_commit,
            "baseline_tests": a_test,
            "owlog": None,
            "file_hashes": a_hashes,
        }
        cells[f"B{task_num}"] = {
            "arm": "owlog",
            "task": task_num,
            "path": str(b_dir),
            "commit": b_commit,
            "baseline_tests": b_test,
            "owlog": b_owlog,
            "file_hashes": b_hashes,
        }
        parity[f"task-{task_num}"] = {
            "source_files_compared": len(a_hashes) - 1,
            "mismatches": mismatches,
            "agents_md_exact_prefix": b_agents.startswith(a_agents),
            "agents_md_stub_delta_chars": len(b_agents) - len(a_agents),
            "arm_a_clean_of_owlog": not (a_dir / ".owlog").exists() and not (a_dir / "CLAUDE.md").exists(),
        }

    prep_manifest = {
        "schema_version": 1,
        "phase": "10.2F",
        "note": "Offline memory preparation costs recorded separately from live agent provider token metrics.",
        "cells": prep_costs,
        "totals": {
            "command_count": sum(c["command_count"] for c in prep_costs.values()),
            "total_stdout_chars": sum(c["total_stdout_chars"] for c in prep_costs.values()),
            "total_stderr_chars": sum(c["total_stderr_chars"] for c in prep_costs.values()),
            "total_elapsed_ms": round(sum(c["total_elapsed_ms"] for c in prep_costs.values()), 2),
        },
    }
    (resolved / "memory-prep-manifest.json").write_text(
        json.dumps(prep_manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    manifest = {
        "schema_version": 1,
        "phase": "10.2F",
        "fixture_name": "ledger-bench-10.2F",
        "root": str(resolved),
        "owlog_launcher": str(OWLOG_BIN),
        "total_tracked_files_per_cell": len(_base_files()),
        "execution_order": ["A1", "B1", "B2", "A2", "A3", "B3", "B4", "A4"],
        "pinned_model": "gemini-4-neon-high",
        "parity_checks": parity,
        "memory_prep_totals": prep_manifest["totals"],
        "cells": cells,
    }
    (resolved / "fixture-manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare frozen isolated Phase 10.2F benchmark fixtures.")
    parser.add_argument("--output", type=Path, default=Path("/tmp/owlog-bench-10.2F"))
    parser.add_argument("--force", action="store_true", help="Recreate output directory if it already exists.")
    args = parser.parse_args(argv)
    manifest = prepare(args.output, force=args.force)
    summary = {
        "root": manifest["root"],
        "fixture_name": manifest["fixture_name"],
        "total_tracked_files_per_cell": manifest["total_tracked_files_per_cell"],
        "execution_order": manifest["execution_order"],
        "pinned_model": manifest["pinned_model"],
        "parity_checks": manifest["parity_checks"],
        "memory_prep_totals": manifest["memory_prep_totals"],
        "cells": {
            k: {
                "path": v["path"],
                "commit": v["commit"],
                "baseline_tests": v["baseline_tests"],
                "owlog": v["owlog"],
            }
            for k, v in manifest["cells"].items()
        },
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
