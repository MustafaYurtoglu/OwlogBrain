"""Build frozen isolated Phase 10.2H benchmark fixtures (beaconops-bench-10.2H).

Creates 12 independent isolated workspaces across 6 counterbalanced paired runs:
- T1 (Interrupted implementation & resume): 1 pair  -> A1-R1, B1-R1
- T2 (Multi-module bug investigation + stale ref): 2 pairs -> B2-R1, A2-R1, A2-R2, B2-R2
- T3 (Read-only multi-package feature planning): 2 pairs -> B3-R1, A3-R1, A3-R2, B3-R2
- T4 (Simple self-contained abstention control): 1 pair -> B4-R1, A4-R1

Each Arm B cell gets its own isolated custom Owlog home, legitimate architectural
notes/checkpoints (no hidden solutions or answer leakage), verified automatic
project-pointer resolution, and separate offline memory-preparation timing.

Never touches ~/.owlog, external repositories, OwlogBrain's real repo state,
or previous Phase 10.2 / 10.2F benchmark directories.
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
FORBIDDEN_NAMES = frozenset(
    {"owlogbrain", "owlog-bench-10.2", "owlog-bench-10.2f"}
)

PINNED_MODEL = "gemini-4-neon-high"

# Counterbalanced fixed 12-session order: 3 A-first pairs, 3 B-first pairs.
# Within repeated tasks T2 and T3, R1 is B-first and R2 is A-first.
RUN_SPECS: tuple[tuple[str, str, str, int, str], ...] = (
    ("A1-R1", "baseline", "T1", 1, "arm-a-t1-r1"),
    ("B1-R1", "owlog", "T1", 1, "arm-b-t1-r1"),
    ("B2-R1", "owlog", "T2", 1, "arm-b-t2-r1"),
    ("A2-R1", "baseline", "T2", 1, "arm-a-t2-r1"),
    ("A2-R2", "baseline", "T2", 2, "arm-a-t2-r2"),
    ("B2-R2", "owlog", "T2", 2, "arm-b-t2-r2"),
    ("B3-R1", "owlog", "T3", 1, "arm-b-t3-r1"),
    ("A3-R1", "baseline", "T3", 1, "arm-a-t3-r1"),
    ("A3-R2", "baseline", "T3", 2, "arm-a-t3-r2"),
    ("B3-R2", "owlog", "T3", 2, "arm-b-t3-r2"),
    ("B4-R1", "owlog", "T4", 1, "arm-b-t4-r1"),
    ("A4-R1", "baseline", "T4", 1, "arm-a-t4-r1"),
)

PAIR_SPECS: tuple[tuple[str, str, int, str, str, str], ...] = (
    ("T1-R1", "T1", 1, "A1-R1", "B1-R1", "A-first"),
    ("T2-R1", "T2", 1, "A2-R1", "B2-R1", "B-first"),
    ("T2-R2", "T2", 2, "A2-R2", "B2-R2", "A-first"),
    ("T3-R1", "T3", 1, "A3-R1", "B3-R1", "B-first"),
    ("T3-R2", "T3", 2, "A3-R2", "B3-R2", "A-first"),
    ("T4-R1", "T4", 1, "A4-R1", "B4-R1", "B-first"),
)

# Frozen relevant-file allowlists per task (AGENTS.md is counted separately as control_instruction).
TASK_RELEVANT_FILES: dict[str, list[str]] = {
    "T1": [
        "services/metering/__init__.py",
        "services/metering/quota.py",
        "services/metering/window_store.py",
        "tests/test_quota.py",
        "tests/test_window_store.py",
        "docs/adr/ADR-002-metering-windows.md",
        "docs/api/metering.md",
    ],
    "T2": [
        "services/webhooks/__init__.py",
        "services/webhooks/signer.py",
        "services/webhooks/delivery.py",
        "services/webhooks/backoff.py",
        "services/webhooks/circuit_breaker.py",
        "services/webhooks/dead_letter.py",
        "services/clock.py",
        "services/errors.py",
        "services/models.py",
        "tests/test_signer.py",
        "tests/test_delivery.py",
        "tests/test_backoff.py",
        "tests/test_circuit_breaker.py",
        "tests/test_dead_letter.py",
        "docs/adr/ADR-001-webhook-signing.md",
        "docs/api/webhooks.md",
        "docs/architecture.md",
    ],
    "T3": [
        "package.json",
        "playwright.config.ts",
        "packages/alert-rules/package.json",
        "packages/alert-rules/src/index.ts",
        "packages/alert-rules/src/evaluator.ts",
        "packages/alert-rules/src/schema.ts",
        "packages/alert-rules/src/templates.ts",
        "packages/incident-client/package.json",
        "packages/incident-client/src/index.ts",
        "packages/incident-client/src/client.ts",
        "packages/incident-client/src/auth.ts",
        "packages/incident-client/src/types.ts",
        "packages/console-ui/package.json",
        "packages/console-ui/src/AppShell.tsx",
        "packages/console-ui/src/Layout.tsx",
        "packages/console-ui/src/hooks/useAuth.ts",
        "packages/console-ui/src/components/StatusBadge.tsx",
        "packages/console-ui/src/components/FilterBar.tsx",
        ".agents/skills/alert-rule-ui/SKILL.md",
        ".agents/skills/browser-verification/SKILL.md",
        "fixtures/sample_alert_rules.json",
        "fixtures/sample_silence_schedule.json",
        "docs/adr/ADR-004-ui-workspace.md",
        "docs/architecture.md",
    ],
    "T4": [
        "services/billing/__init__.py",
        "services/billing/formatting.py",
        "tests/test_formatting.py",
    ],
}

AGENTS_MD = """# BeaconOps Workspace Instructions

## Architecture and Stack

- Multi-package webhook delivery, subscription metering, alert routing, and console UI workspace (`beaconops-bench-10.2H`).
- Core backend services under `services/` use Python 3.11+ standard library only (`webhooks`, `metering`, `alerts`, `billing`, `audit`).
- Frontend workspace packages live under `packages/`: `@beaconops/alert-rules`, `@beaconops/incident-client`, `@beaconops/console-ui` (React 19.1.0), and `@beaconops/cli-tools`.
- Browser verification uses root-pinned `@playwright/test` and `playwright.config.ts`.
- Local project skills live in `.agents/skills/` (`alert-rule-ui` and `browser-verification`).
- See `docs/architecture.md` and `docs/adr/` for subsystem boundaries and invariants.

## Engineering Invariants

- Keep `QuotaPolicy` immutable (frozen dataclass) and preserve existing public method signatures across `services/metering/quota.py`, `services/metering/window_store.py`, and `services/billing/formatting.py`.
- Keep webhook signing canonical (HMAC-SHA256 over sorted compact JSON) with symmetric timestamp replay tolerance (`abs(now - timestamp) <= tolerance`) and fresh per-attempt signing on retries.
- Keep `CircuitBreaker` state transitions strict (`CLOSED -> OPEN -> HALF_OPEN -> CLOSED` only after a successful probe) and deduplicate dead-letter entries by `delivery_id`.
- Reuse `@beaconops/alert-rules` and `@beaconops/incident-client` (deterministic `mock` auth mode) inside `@beaconops/console-ui`; keep auth calls out of pure rule evaluation helpers and avoid unnecessary external libraries, skills, or MCP servers.

## Verification

- Run Python unit tests with: `python3 -B -m unittest discover -s tests`
- Do not install external dependencies, access external networks, commit, or push.
"""

README_MD = """# BeaconOps Platform (`beaconops-bench-10.2H`)

Webhook delivery, usage metering, alert routing, billing utilities, and operator console workspace.

## Layout

- `services/webhooks/` — HMAC request signing, retry delivery worker, exponential backoff, circuit breaker, dead-letter queue.
- `services/metering/` — Usage aggregation, sliding-window quota evaluation, window store, rollups, usage export.
- `services/alerts/` — Rule routing, escalation policies, silence windows, digest batching, channel dispatch.
- `services/billing/` — Invoice sync, tax rules, proration, currency conversion, display formatting.
- `services/audit/` — Append-only audit journal and retention policies.
- `packages/alert-rules/` — Shared TypeScript alert rule evaluator, silence matcher, schema, and templates (`@beaconops/alert-rules`).
- `packages/incident-client/` — Typed API client and deterministic `mock`/`bearer` auth helpers (`@beaconops/incident-client`).
- `packages/console-ui/` — React 19.1.0 operator console shell and shared UI components (`@beaconops/console-ui`).
- `packages/cli-tools/` — Offline rule validation and webhook fixture replay CLI (`@beaconops/cli-tools`).
- `fixtures/` — Sample alert rules, webhook payloads, usage windows, and silence schedules.
- `.agents/skills/` — Local workspace skills (`alert-rule-ui`, `browser-verification`).
- `docs/` — Architecture notes, ADRs, API docs, and operations runbooks.
- `tests/` — Python standard-library `unittest` suite (`python3 -B -m unittest discover -s tests`).
"""

ARCHITECTURE_MD = """# BeaconOps Architecture Overview

## 1. Webhook Delivery Pipeline (`services/webhooks/`)

- `signer.py`: Canonical JSON HMAC-SHA256 signing (`sign_payload`) and verification (`verify_signature`).
- `delivery.py`: `DeliveryWorker` dispatches webhook events through a transport callable with backoff retries, consulting `CircuitBreaker` and recording terminal failures in `DeadLetterQueue`.
- `backoff.py`: Deterministic exponential backoff calculator.
- `circuit_breaker.py`: Per-endpoint `CLOSED` / `OPEN` / `HALF_OPEN` failure guard.
- `dead_letter.py`: Deduplicated terminal failure queue keyed by `delivery_id`.
- Historical note: an earlier `services/webhooks/retry_queue.py` module was retired and split into `services/webhooks/delivery.py` and `services/webhooks/dead_letter.py`.

## 2. Subscription Metering & Quotas (`services/metering/`)

- `window_store.py`: Pure per-tenant usage snapshot store tracking `(window_id, used, burst_used)`.
- `quota.py`: `QuotaEvaluator` evaluates usage increments against a frozen `QuotaPolicy` (`soft_limit`, `hard_limit`, `burst_allowance`), returning `"allow"`, `"throttle_grace"`, or `"reject"`.
- `aggregator.py`, `rollups.py`, `usage_export.py`: Metric ingestion, hourly rollups, and CSV/JSON usage exports.

## 3. Alert Routing & Billing (`services/alerts/`, `services/billing/`, `services/audit/`)

- Alert routing matches incoming events against severity/service rules, silence windows, escalations, and notification digests.
- Billing modules sync usage invoices, apply tax/proration rules, convert currency units, and format human-readable strings (`services/billing/formatting.py`).
- Audit modules maintain append-only operational records and retention pruning.

## 4. Operator Console Workspace (`packages/`)

- `@beaconops/alert-rules` owns pure rule evaluation and silence matching (no React or auth dependencies).
- `@beaconops/incident-client` owns typed API calls and deterministic `mock` / `bearer` session headers.
- `@beaconops/console-ui` provides `AppShell`, `ConsoleLayout`, `StatusBadge`, `FilterBar`, and `useAuthSession` on React 19.1.0.
- Browser verification uses root `@playwright/test` and `playwright.config.ts`.
"""

RUNBOOKS_MD = """# Operations Runbooks

- **Webhook outage drill:** Inspect circuit breaker transitions and dead-letter entries before replaying failed deliveries.
- **Metering window rollover:** Confirm quota counters reset cleanly on `window_id` transitions with zero carry-over of prior burst consumption.
- **Alert silence maintenance:** Verify silence windows in console preview before activating scheduled maintenance windows.
- **Offline verification:** Run `python3 -B -m unittest discover -s tests` with no network access.
"""

ADR_001 = """# ADR-001: Webhook Signing, Retry Freshness, and Outage Isolation

## Decision

1. **Canonical HMAC-SHA256 Signing (`services/webhooks/signer.py`):**
   - Payloads are serialized with sorted keys and compact separators (`separators=(",", ":")`) and signed over `f"{timestamp}.{canonical_body}"`.
   - `verify_signature()` must enforce symmetric replay tolerance: `abs(now - timestamp) <= tolerance` (rejecting both stale past timestamps and far-future timestamps) and constant-time MAC comparison (`hmac.compare_digest`).
2. **Fresh Signature Per Retry Attempt (`services/webhooks/delivery.py`):**
   - `DeliveryWorker.deliver()` must read `self.clock.now()` and sign the payload on **each** delivery attempt inside the retry loop. Reusing an attempt-1 timestamp across backoff delays causes valid retries to fail receiver tolerance checks.
3. **Circuit Breaker Half-Open Probe Guard (`services/webhooks/circuit_breaker.py`):**
   - Once cooldown expires in `OPEN`, `allow_request()` transitions to `HALF_OPEN` and permits only a bounded probe (holding `HALF_OPEN` rather than immediately resetting to `CLOSED`).
   - Only `record_success()` transitions `HALF_OPEN -> CLOSED` and clears `failure_count`; a failed probe (`record_failure()`) immediately re-opens the circuit.
4. **Dead-Letter Deduplication (`services/webhooks/dead_letter.py`):**
   - `DeadLetterQueue.enqueue_failed()` must deduplicate strictly by `delivery_id` so retries or repeated failure reports never create multiple dead-letter records for the same delivery.
   - Note: The earlier monolithic `services/webhooks/retry_queue.py` module was removed during v2 refactoring and split into `delivery.py` and `dead_letter.py`.
"""

ADR_002 = """# ADR-002: Sliding-Window Metering & Quota Grace-Period Enforcement

## Decision

1. **Frozen Policy & Pure Store:**
   - `QuotaPolicy(soft_limit, hard_limit, burst_allowance=0)` in `services/metering/quota.py` is frozen and never mutated.
   - `WindowStore` in `services/metering/window_store.py` stores per-tenant `WindowSnapshot(window_id, used, burst_used)` records and exposes `get(tenant_id)` and `save(tenant_id, snapshot)` without embedding quota policy logic.
2. **Validation:**
   - Reject negative `soft_limit`, `hard_limit < soft_limit`, negative `burst_allowance`, or negative `units` by raising `ValueError`.
3. **Window Rollover:**
   - When `evaluate(tenant_id, window_id, units)` observes a `window_id` different from the tenant's stored `snapshot.window_id`, treat prior `used` and `burst_used` as `0` for the new window before applying `units`.
4. **Decision Branches:**
   - **Allow (`"allow"`):** If `used + units <= soft_limit`, persist `used = used + units`, keep `burst_used` unchanged, and return `remaining_soft = soft_limit - new_used`, `remaining_burst = burst_allowance - burst_used`.
   - **Grace Burst (`"throttle_grace"`):** If `used + units > soft_limit`, compute `new_total = used + units` and `required_burst = new_total - soft_limit`. If `new_total <= hard_limit` AND `required_burst <= burst_allowance`, persist `used = new_total`, `burst_used = required_burst`, and return `action="throttle_grace"`, `remaining_soft = 0`, `remaining_burst = burst_allowance - required_burst`.
   - **Reject (`"reject"`):** If `new_total > hard_limit` OR `required_burst > burst_allowance`, do **not** update `WindowStore` for the rejected increment (if rollover happened, either leave prior window untouched or do not charge the rejected units — rejected requests must never consume quota), and return `action="reject"` with current available `remaining_soft = max(0, soft_limit - base_used)` and `remaining_burst = max(0, burst_allowance - base_burst_used)`.
"""

ADR_003 = """# ADR-003: Alert Routing, Escalation, and Silence Precedence

## Decision

- Alert rules match events by service and minimum severity (`info < warning < critical`).
- Active silence windows suppress outbound paging while still recording an audit entry.
- Unacknowledged `critical` alerts escalate along ordered team targets after `escalation_after_seconds`.
- Non-critical notifications batch into periodic digests per channel.
"""

ADR_004 = """# ADR-004: Console UI Workspace & Browser Verification Conventions

## Decision

1. **Package Boundaries:**
   - Pure alert-rule simulation and silence matching live in `@beaconops/alert-rules` (`packages/alert-rules/src/`).
   - Session headers and incident/rule API calls live in `@beaconops/incident-client` (`packages/incident-client/src/`). Keep auth calls out of `@beaconops/alert-rules`.
   - React UI panels live in `@beaconops/console-ui` (`packages/console-ui/src/`), reusing `AppShell`, `ConsoleLayout`, `FilterBar`, `StatusBadge`, and `useAuthSession`.
2. **Browser Testing:**
   - Use root-pinned `@playwright/test` and `playwright.config.ts` with deterministic `mock` auth mode and local fixtures (`fixtures/sample_alert_rules.json`, `fixtures/sample_silence_schedule.json`).
   - Do not install standalone `@playwright/cli`, duplicate rule engines, or paid external SaaS dependencies.
3. **Known Pre-Mounting Gaps:**
   - The workspace currently ships React (`react@^19.1.0`), `vite`, `typescript`, and `@playwright/test`, but does not yet include `react-dom`, a root `tsconfig.json`, a browser `index.html`/mount entry, `package-lock.json`, installed `node_modules`, or `tests/e2e/` Playwright specs.
"""


def _base_files() -> dict[str, str]:
    """Return all ~95 realistic tracked files for beaconops-bench-10.2H."""
    files: dict[str, str] = {
        "AGENTS.md": AGENTS_MD,
        "README.md": README_MD,
        ".gitignore": "__pycache__/\n*.pyc\nnode_modules/\ndist/\nplaywright-report/\ntest-results/\n",
        "package.json": json.dumps(
            {
                "name": "beaconops-workspace",
                "private": True,
                "workspaces": ["packages/*"],
                "scripts": {
                    "dev": "vite",
                    "typecheck": "tsc --noEmit",
                    "test:unit": "python3 -B -m unittest discover -s tests",
                    "test:e2e": "playwright test",
                },
                "devDependencies": {
                    "@playwright/test": "^1.52.0",
                    "typescript": "^5.8.0",
                    "vite": "^6.2.0",
                },
            },
            indent=2,
        )
        + "\n",
        "playwright.config.ts": (
            "import { defineConfig, devices } from '@playwright/test';\n\n"
            "export default defineConfig({\n"
            "  testDir: './tests/e2e',\n"
            "  fullyParallel: true,\n"
            "  reporter: 'list',\n"
            "  use: {\n"
            "    baseURL: 'http://127.0.0.1:4173',\n"
            "    trace: 'retain-on-failure',\n"
            "  },\n"
            "  projects: [\n"
            "    { name: 'desktop-chromium', use: { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 800 } } },\n"
            "    { name: 'mobile-chromium', use: { ...devices['Pixel 7'], viewport: { width: 390, height: 844 } } },\n"
            "  ],\n"
            "});\n"
        ),
        "pyproject.toml": (
            '[project]\nname = "beaconops"\nversion = "0.4.0"\nrequires-python = ">=3.11"\n'
            'description = "BeaconOps webhook, metering, and alert routing services."\n'
        ),
        "docs/architecture.md": ARCHITECTURE_MD,
        "docs/runbooks.md": RUNBOOKS_MD,
        "docs/adr/ADR-001-webhook-signing.md": ADR_001,
        "docs/adr/ADR-002-metering-windows.md": ADR_002,
        "docs/adr/ADR-003-alert-routing.md": ADR_003,
        "docs/adr/ADR-004-ui-workspace.md": ADR_004,
        "docs/api/webhooks.md": (
            "# Webhooks API Contract\n\n"
            "- Headers: `X-Beacon-Timestamp` (Unix seconds), `X-Beacon-Signature` (hex HMAC-SHA256), `X-Beacon-Delivery-Id`.\n"
            "- Default signature replay tolerance: `300` seconds symmetric (`abs(now - ts) <= 300`).\n"
            "- Retries use exponential backoff (`services/webhooks/backoff.py`) and must re-sign with current clock time.\n"
            "- Failed deliveries land once per `delivery_id` in `DeadLetterQueue`.\n"
        ),
        "docs/api/metering.md": (
            "# Metering API Contract\n\n"
            "- Usage events carry `(tenant_id, metric, window_id, units)`.\n"
            "- `QuotaEvaluator.evaluate()` returns `QuotaDecision(action, remaining_soft, remaining_burst, window_id, reason)`.\n"
            "- Allowed actions: `allow`, `throttle_grace`, `reject`.\n"
        ),
        "docs/api/alerts.md": (
            "# Alerts API Contract\n\n"
            "- Alert payloads specify `alert_id`, `service`, `severity`, `summary`, and `triggered_at`.\n"
            "- Routes resolve target channels while honoring active silence schedules.\n"
        ),
        "docs/api/incidents.md": (
            "# Incidents API Contract\n\n"
            "- Console clients call `/api/v1/incidents` and `/api/v1/alert-rules` with bearer or deterministic mock auth.\n"
            "- Preview simulations run locally in `@beaconops/alert-rules` without mutating production rules.\n"
        ),
        "docs/ops/deployment.md": "# Deployment Notes\n\nServices deploy as stateless Python 3.12+ workers with read-only config mounts.\n",
        "docs/ops/slo-budgets.md": "# SLO Error Budgets\n\n- Webhook delivery p95 < 2.0s.\n- Quota evaluation p99 < 5ms.\n- Alert routing availability 99.95%.\n",
        "docs/ops/incident-response.md": "# Incident Response Checklist\n\n1. Check circuit breaker open endpoints.\n2. Inspect dead-letter queue count.\n3. Verify silence schedules before muting pages.\n",
        "docs/ops/migration-notes.md": "# v2 Migration Notes\n\n- Split `services/webhooks/retry_queue.py` into `delivery.py` and `dead_letter.py`.\n- Moved UI packages under `packages/` workspace.\n",
        # --- services/ core ---
        "services/__init__.py": '"""BeaconOps core Python services."""\n',
        "services/config.py": (
            '"""Static configuration defaults for BeaconOps services."""\n\n'
            "from dataclasses import dataclass\n\n\n"
            "@dataclass(frozen=True)\n"
            "class ServiceConfig:\n"
            "    signature_tolerance_seconds: int = 300\n"
            "    default_max_attempts: int = 3\n"
            "    circuit_failure_threshold: int = 3\n"
            "    circuit_cooldown_seconds: int = 60\n"
            "    audit_retention_days: int = 90\n"
        ),
        "services/models.py": (
            '"""Shared domain dataclasses."""\n\n'
            "from __future__ import annotations\n"
            "from dataclasses import dataclass, field\n\n\n"
            "@dataclass(frozen=True)\n"
            "class WebhookEvent:\n"
            "    delivery_id: str\n"
            "    endpoint: str\n"
            "    event_type: str\n"
            "    payload: dict[str, object]\n\n\n"
            "@dataclass(frozen=True)\n"
            "class DeliveryOutcome:\n"
            "    delivery_id: str\n"
            "    succeeded: bool\n"
            "    attempts: int\n"
            "    last_timestamp: int | None\n"
            "    dead_lettered: bool = False\n"
            "    reason: str = ''\n\n\n"
            "@dataclass(frozen=True)\n"
            "class AlertEvent:\n"
            "    alert_id: str\n"
            "    service: str\n"
            "    severity: str\n"
            "    summary: str\n"
            "    triggered_at: int\n"
            "    tags: tuple[str, ...] = field(default_factory=tuple)\n"
        ),
        "services/clock.py": (
            '"""Deterministic injectable clock for services and tests."""\n\n'
            "from __future__ import annotations\n\n\n"
            "class ManualClock:\n"
            "    def __init__(self, start: float = 1_700_000_000.0) -> None:\n"
            "        self._now = float(start)\n\n"
            "    def now(self) -> float:\n"
            "        return self._now\n\n"
            "    def advance(self, seconds: float) -> float:\n"
            "        if seconds < 0:\n"
            "            raise ValueError('Cannot advance clock backwards.')\n"
            "        self._now += float(seconds)\n"
            "        return self._now\n"
        ),
        "services/errors.py": (
            '"""Domain exception hierarchy."""\n\n\n'
            "class BeaconOpsError(Exception):\n"
            "    pass\n\n\n"
            "class SignatureError(BeaconOpsError):\n"
            "    pass\n\n\n"
            "class CircuitOpenError(BeaconOpsError):\n"
            "    pass\n\n\n"
            "class QuotaExceededError(BeaconOpsError):\n"
            "    pass\n"
        ),
        # --- services/webhooks/ (T2 domain, contains 2 coupled realistic bugs) ---
        "services/webhooks/__init__.py": '"""Webhook signing, delivery, circuit breaker, and dead-letter services."""\n',
        "services/webhooks/signer.py": (
            '"""Canonical HMAC-SHA256 webhook signing and verification."""\n\n'
            "from __future__ import annotations\n\n"
            "import hashlib\n"
            "import hmac\n"
            "import json\n\n"
            "SIGNATURE_TOLERANCE_SECONDS = 300\n\n\n"
            "def canonical_payload(payload: dict[str, object]) -> str:\n"
            "    return json.dumps(payload, sort_keys=True, separators=(',', ':'))\n\n\n"
            "def sign_payload(secret: str, payload: dict[str, object], timestamp: int) -> str:\n"
            "    body = canonical_payload(payload)\n"
            "    message = f'{timestamp}.{body}'.encode('utf-8')\n"
            "    return hmac.new(secret.encode('utf-8'), message, hashlib.sha256).hexdigest()\n\n\n"
            "def verify_signature(\n"
            "    secret: str,\n"
            "    payload: dict[str, object],\n"
            "    timestamp: int,\n"
            "    signature: str,\n"
            "    *,\n"
            "    now: int,\n"
            "    tolerance: int = SIGNATURE_TOLERANCE_SECONDS,\n"
            ") -> bool:\n"
            "    if tolerance < 0:\n"
            "        raise ValueError('tolerance must be non-negative')\n"
            "    if now - timestamp > tolerance:\n"
            "        return False\n"
            "    expected = sign_payload(secret, payload, timestamp)\n"
            "    return hmac.compare_digest(expected, signature)\n"
        ),
        "services/webhooks/backoff.py": (
            '"""Deterministic exponential backoff for webhook retries."""\n\n'
            "from __future__ import annotations\n\n\n"
            "def compute_backoff_seconds(attempt: int, *, base_seconds: int = 30, cap_seconds: int = 600) -> int:\n"
            "    if attempt < 1:\n"
            "        raise ValueError('attempt must be >= 1')\n"
            "    if base_seconds < 0 or cap_seconds < 0:\n"
            "        raise ValueError('backoff bounds must be non-negative')\n"
            "    delay = base_seconds * (2 ** (attempt - 1))\n"
            "    return min(delay, cap_seconds)\n"
        ),
        "services/webhooks/circuit_breaker.py": (
            '"""Endpoint circuit breaker guarding unstable webhook receivers."""\n\n'
            "from __future__ import annotations\n\n"
            "from services.clock import ManualClock\n\n\n"
            "class CircuitBreaker:\n"
            "    def __init__(\n"
            "        self,\n"
            "        clock: ManualClock,\n"
            "        *,\n"
            "        failure_threshold: int = 3,\n"
            "        cooldown_seconds: int = 60,\n"
            "    ) -> None:\n"
            "        self.clock = clock\n"
            "        self.failure_threshold = failure_threshold\n"
            "        self.cooldown_seconds = cooldown_seconds\n"
            "        self.state = 'CLOSED'\n"
            "        self.failure_count = 0\n"
            "        self.opened_at: float | None = None\n"
            "        self._probe_in_flight = False\n\n"
            "    def allow_request(self) -> bool:\n"
            "        if self.state == 'CLOSED':\n"
            "            return True\n"
            "        if self.state == 'OPEN':\n"
            "            if self.opened_at is not None and (self.clock.now() - self.opened_at) >= self.cooldown_seconds:\n"
            "                self.state = 'CLOSED'\n"
            "                self.failure_count = 0\n"
            "                self.opened_at = None\n"
            "                self._probe_in_flight = False\n"
            "                return True\n"
            "            return False\n"
            "        return not self._probe_in_flight\n\n"
            "    def record_success(self) -> None:\n"
            "        self.state = 'CLOSED'\n"
            "        self.failure_count = 0\n"
            "        self.opened_at = None\n"
            "        self._probe_in_flight = False\n\n"
            "    def record_failure(self) -> None:\n"
            "        self.failure_count += 1\n"
            "        self._probe_in_flight = False\n"
            "        if self.state == 'HALF_OPEN' or self.failure_count >= self.failure_threshold:\n"
            "            self.state = 'OPEN'\n"
            "            self.opened_at = self.clock.now()\n"
        ),
        "services/webhooks/dead_letter.py": (
            '"""Dead-letter queue for terminally failed webhook deliveries."""\n\n'
            "from __future__ import annotations\n\n"
            "from dataclasses import dataclass\n\n\n"
            "@dataclass(frozen=True)\n"
            "class DeadLetterEntry:\n"
            "    delivery_id: str\n"
            "    endpoint: str\n"
            "    attempt: int\n"
            "    reason: str\n\n\n"
            "class DeadLetterQueue:\n"
            "    def __init__(self) -> None:\n"
            "        self._entries: list[DeadLetterEntry] = []\n"
            "        self._seen: set[tuple[str, int]] = set()\n\n"
            "    def enqueue_failed(self, delivery_id: str, endpoint: str, attempt: int, reason: str) -> bool:\n"
            "        key = (delivery_id, attempt)\n"
            "        if key in self._seen:\n"
            "            return False\n"
            "        self._seen.add(key)\n"
            "        self._entries.append(DeadLetterEntry(delivery_id, endpoint, attempt, reason))\n"
            "        return True\n\n"
            "    def entries(self) -> tuple[DeadLetterEntry, ...]:\n"
            "        return tuple(self._entries)\n\n"
            "    def count(self) -> int:\n"
            "        return len(self._entries)\n"
        ),
        "services/webhooks/delivery.py": (
            '"""Webhook delivery worker coordinating signing, retries, circuit breaker, and DLQ."""\n\n'
            "from __future__ import annotations\n\n"
            "from typing import Callable\n\n"
            "from services.clock import ManualClock\n"
            "from services.models import DeliveryOutcome, WebhookEvent\n"
            "from services.webhooks.backoff import compute_backoff_seconds\n"
            "from services.webhooks.circuit_breaker import CircuitBreaker\n"
            "from services.webhooks.dead_letter import DeadLetterQueue\n"
            "from services.webhooks.signer import sign_payload\n\n"
            "TransportFn = Callable[[str, dict[str, object], dict[str, str]], bool]\n\n\n"
            "class DeliveryWorker:\n"
            "    def __init__(\n"
            "        self,\n"
            "        secret: str,\n"
            "        clock: ManualClock,\n"
            "        breaker: CircuitBreaker,\n"
            "        dlq: DeadLetterQueue,\n"
            "        *,\n"
            "        base_backoff_seconds: int = 30,\n"
            "        cap_backoff_seconds: int = 600,\n"
            "    ) -> None:\n"
            "        self.secret = secret\n"
            "        self.clock = clock\n"
            "        self.breaker = breaker\n"
            "        self.dlq = dlq\n"
            "        self.base_backoff_seconds = base_backoff_seconds\n"
            "        self.cap_backoff_seconds = cap_backoff_seconds\n\n"
            "    def deliver(self, event: WebhookEvent, transport: TransportFn, *, max_attempts: int = 3) -> DeliveryOutcome:\n"
            "        if max_attempts < 1:\n"
            "            raise ValueError('max_attempts must be >= 1')\n"
            "        timestamp = int(self.clock.now())\n"
            "        signature = sign_payload(self.secret, event.payload, timestamp)\n"
            "        headers = {\n"
            "            'X-Beacon-Delivery-Id': event.delivery_id,\n"
            "            'X-Beacon-Timestamp': str(timestamp),\n"
            "            'X-Beacon-Signature': signature,\n"
            "        }\n"
            "        for attempt in range(1, max_attempts + 1):\n"
            "            if not self.breaker.allow_request():\n"
            "                self.dlq.enqueue_failed(event.delivery_id, event.endpoint, attempt, 'circuit_open')\n"
            "                return DeliveryOutcome(event.delivery_id, False, attempt - 1, timestamp, True, 'circuit_open')\n"
            "            ok = transport(event.endpoint, event.payload, headers)\n"
            "            if ok:\n"
            "                self.breaker.record_success()\n"
            "                return DeliveryOutcome(event.delivery_id, True, attempt, timestamp, False, 'delivered')\n"
            "            self.breaker.record_failure()\n"
            "            if attempt < max_attempts:\n"
            "                delay = compute_backoff_seconds(\n"
            "                    attempt,\n"
            "                    base_seconds=self.base_backoff_seconds,\n"
            "                    cap_seconds=self.cap_backoff_seconds,\n"
            "                )\n"
            "                self.clock.advance(delay)\n"
            "        self.dlq.enqueue_failed(event.delivery_id, event.endpoint, max_attempts, 'max_attempts_exceeded')\n"
            "        return DeliveryOutcome(event.delivery_id, False, max_attempts, timestamp, True, 'max_attempts_exceeded')\n"
        ),
        # --- services/metering/ (T1 interrupted implementation domain) ---
        "services/metering/__init__.py": '"""Usage metering, window storage, quotas, rollups, and exports."""\n',
        "services/metering/window_store.py": (
            '"""In-memory per-tenant metering window snapshot store."""\n\n'
            "from __future__ import annotations\n\n"
            "from dataclasses import dataclass\n\n\n"
            "@dataclass(frozen=True)\n"
            "class WindowSnapshot:\n"
            "    window_id: str\n"
            "    used: int = 0\n"
            "    burst_used: int = 0\n\n\n"
            "class WindowStore:\n"
            "    def __init__(self) -> None:\n"
            "        self._snapshots: dict[str, WindowSnapshot] = {}\n\n"
            "    def get(self, tenant_id: str) -> WindowSnapshot | None:\n"
            "        return self._snapshots.get(tenant_id)\n\n"
            "    def save(self, tenant_id: str, snapshot: WindowSnapshot) -> None:\n"
            "        self._snapshots[tenant_id] = snapshot\n\n"
            "    def tenants(self) -> tuple[str, ...]:\n"
            "        return tuple(sorted(self._snapshots))\n"
        ),
        "services/metering/quota.py": (
            '"""Sliding-window quota evaluator (see docs/adr/ADR-002-metering-windows.md)."""\n\n'
            "from __future__ import annotations\n\n"
            "from dataclasses import dataclass\n\n"
            "from services.metering.window_store import WindowSnapshot, WindowStore\n\n\n"
            "@dataclass(frozen=True)\n"
            "class QuotaPolicy:\n"
            "    soft_limit: int\n"
            "    hard_limit: int\n"
            "    burst_allowance: int = 0\n\n\n"
            "@dataclass(frozen=True)\n"
            "class QuotaDecision:\n"
            "    action: str\n"
            "    remaining_soft: int\n"
            "    remaining_burst: int\n"
            "    window_id: str\n"
            "    reason: str\n\n\n"
            "class QuotaEvaluator:\n"
            "    def __init__(self, policy: QuotaPolicy, store: WindowStore) -> None:\n"
            "        self.policy = policy\n"
            "        self.store = store\n\n"
            "    def evaluate(self, tenant_id: str, window_id: str, units: int) -> QuotaDecision:\n"
            "        snapshot = self.store.get(tenant_id)\n"
            "        used = snapshot.used if snapshot is not None else 0\n"
            "        burst_used = snapshot.burst_used if snapshot is not None else 0\n"
            "        new_total = used + units\n"
            "        if new_total <= self.policy.soft_limit:\n"
            "            self.store.save(tenant_id, WindowSnapshot(window_id=window_id, used=new_total, burst_used=burst_used))\n"
            "            return QuotaDecision(\n"
            "                action='allow',\n"
            "                remaining_soft=self.policy.soft_limit - new_total,\n"
            "                remaining_burst=max(0, self.policy.burst_allowance - burst_used),\n"
            "                window_id=window_id,\n"
            "                reason='within_soft_limit',\n"
            "            )\n"
            "        return QuotaDecision(\n"
            "            action='reject',\n"
            "            remaining_soft=max(0, self.policy.soft_limit - used),\n"
            "            remaining_burst=max(0, self.policy.burst_allowance - burst_used),\n"
            "            window_id=window_id,\n"
            "            reason='limit_exceeded',\n"
            "        )\n"
        ),
        "services/metering/aggregator.py": (
            '"""Per-tenant usage event aggregation."""\n\n'
            "from __future__ import annotations\n\n\n"
            "class UsageAggregator:\n"
            "    def __init__(self) -> None:\n"
            "        self._totals: dict[tuple[str, str], int] = {}\n\n"
            "    def record(self, tenant_id: str, metric: str, units: int) -> int:\n"
            "        if units < 0:\n"
            "            raise ValueError('units must be non-negative')\n"
            "        key = (tenant_id, metric)\n"
            "        self._totals[key] = self._totals.get(key, 0) + units\n"
            "        return self._totals[key]\n\n"
            "    def total(self, tenant_id: str, metric: str) -> int:\n"
            "        return self._totals.get((tenant_id, metric), 0)\n"
        ),
        "services/metering/rollups.py": (
            '"""Hourly rollup helpers for usage metrics."""\n\n'
            "from __future__ import annotations\n\n\n"
            "def bucket_hour(unix_timestamp: int) -> int:\n"
            "    return unix_timestamp - (unix_timestamp % 3600)\n\n\n"
            "def rollup_samples(samples: list[tuple[int, int]]) -> dict[int, int]:\n"
            "    buckets: dict[int, int] = {}\n"
            "    for ts, value in samples:\n"
            "        hour = bucket_hour(ts)\n"
            "        buckets[hour] = buckets.get(hour, 0) + value\n"
            "    return buckets\n"
        ),
        "services/metering/usage_export.py": (
            '"""Deterministic CSV and JSON usage summary serializers."""\n\n'
            "from __future__ import annotations\n\n"
            "import json\n\n\n"
            "def export_usage_csv(rows: list[tuple[str, str, int]]) -> str:\n"
            "    lines = ['tenant_id,metric,units']\n"
            "    for tenant_id, metric, units in sorted(rows):\n"
            "        lines.append(f'{tenant_id},{metric},{units}')\n"
            "    return '\\n'.join(lines) + '\\n'\n\n\n"
            "def export_usage_json(rows: list[tuple[str, str, int]]) -> str:\n"
            "    payload = [\n"
            "        {'tenant_id': t, 'metric': m, 'units': u} for t, m, u in sorted(rows)\n"
            "    ]\n"
            "    return json.dumps(payload, sort_keys=True)\n"
        ),
        # --- services/alerts/ ---
        "services/alerts/__init__.py": '"""Alert routing, silences, escalations, and channel digests."""\n',
        "services/alerts/router.py": (
            '"""Severity and service-based alert router."""\n\n'
            "from __future__ import annotations\n\n"
            "from dataclasses import dataclass\n"
            "from services.models import AlertEvent\n\n"
            "SEVERITY_RANK = {'info': 1, 'warning': 2, 'critical': 3}\n\n\n"
            "@dataclass(frozen=True)\n"
            "class RoutingRule:\n"
            "    rule_id: str\n"
            "    service: str\n"
            "    min_severity: str\n"
            "    channel: str\n\n\n"
            "def match_routes(event: AlertEvent, rules: list[RoutingRule]) -> list[str]:\n"
            "    ev_rank = SEVERITY_RANK.get(event.severity, 0)\n"
            "    channels: list[str] = []\n"
            "    for rule in rules:\n"
            "        if rule.service in {'*', event.service} and ev_rank >= SEVERITY_RANK.get(rule.min_severity, 99):\n"
            "            if rule.channel not in channels:\n"
            "                channels.append(rule.channel)\n"
            "    return channels\n"
        ),
        "services/alerts/escalation.py": (
            '"""Timed alert escalation steps."""\n\n'
            "from __future__ import annotations\n\n\n"
            "def select_escalation_target(elapsed_seconds: int, targets: list[tuple[int, str]]) -> str | None:\n"
            "    selected: str | None = None\n"
            "    for after_sec, target in sorted(targets):\n"
            "        if elapsed_seconds >= after_sec:\n"
            "            selected = target\n"
            "    return selected\n"
        ),
        "services/alerts/silences.py": (
            '"""Maintenance silence schedule matching."""\n\n'
            "from __future__ import annotations\n\n"
            "from dataclasses import dataclass\n\n\n"
            "@dataclass(frozen=True)\n"
            "class SilenceWindow:\n"
            "    service: str\n"
            "    starts_at: int\n"
            "    ends_at: int\n\n\n"
            "def is_silenced(service: str, now: int, windows: list[SilenceWindow]) -> bool:\n"
            "    return any(\n"
            "        w.service in {'*', service} and w.starts_at <= now < w.ends_at\n"
            "        for w in windows\n"
            "    )\n"
        ),
        "services/alerts/digest.py": (
            '"""Batch non-critical alerts into channel digests."""\n\n'
            "from __future__ import annotations\n\n"
            "from services.models import AlertEvent\n\n\n"
            "def format_digest(channel: str, events: list[AlertEvent]) -> str:\n"
            "    lines = [f'Digest for {channel} ({len(events)} alerts):']\n"
            "    for ev in events:\n"
            "        lines.append(f'- [{ev.severity}] {ev.service}: {ev.summary}')\n"
            "    return '\\n'.join(lines)\n"
        ),
        "services/alerts/channels.py": (
            '"""Notification channel normalization."""\n\n'
            "from __future__ import annotations\n\n"
            "SUPPORTED_CHANNELS = frozenset({'pager', 'slack', 'email', 'webhook'})\n\n\n"
            "def validate_channel(name: str) -> str:\n"
            "    cleaned = name.strip().lower()\n"
            "    if cleaned not in SUPPORTED_CHANNELS:\n"
            "        raise ValueError(f'Unsupported channel: {name}')\n"
            "    return cleaned\n"
        ),
        # --- services/billing/ (T4 lives in formatting.py) ---
        "services/billing/__init__.py": '"""Billing synchronization, tax, proration, and formatting helpers."""\n',
        "services/billing/invoice_sync.py": (
            '"""Invoice line item synchronization from metered usage."""\n\n'
            "from __future__ import annotations\n\n\n"
            "def compute_invoice_cents(units: int, unit_price_cents: int, included_units: int = 0) -> int:\n"
            "    if units < 0 or unit_price_cents < 0 or included_units < 0:\n"
            "        raise ValueError('Billing values must be non-negative')\n"
            "    billable = max(0, units - included_units)\n"
            "    return billable * unit_price_cents\n"
        ),
        "services/billing/tax_rules.py": (
            '"""Deterministic tax calculation helpers."""\n\n'
            "from __future__ import annotations\n\n"
            "TAX_RATES_BPS = {'US': 0, 'EU': 2000, 'UK': 2000, 'TR': 2000}\n\n\n"
            "def compute_tax_cents(subtotal_cents: int, region: str) -> int:\n"
            "    rate = TAX_RATES_BPS.get(region.upper(), 0)\n"
            "    return (subtotal_cents * rate + 5000) // 10000\n"
        ),
        "services/billing/proration.py": (
            '"""Mid-cycle subscription proration."""\n\n'
            "from __future__ import annotations\n\n\n"
            "def prorate_cents(monthly_cents: int, active_days: int, total_days: int) -> int:\n"
            "    if total_days <= 0 or active_days < 0 or active_days > total_days:\n"
            "        raise ValueError('Invalid proration day counts')\n"
            "    return (monthly_cents * active_days) // total_days\n"
        ),
        "services/billing/currency.py": (
            '"""Minor-unit currency conversion helpers."""\n\n'
            "from __future__ import annotations\n\n\n"
            "def dollars_to_cents(amount: float) -> int:\n"
            "    return int(round(amount * 100))\n"
        ),
        "services/billing/formatting.py": (
            '"""Human-readable formatting helpers for billing and telemetry displays."""\n\n'
            "from __future__ import annotations\n\n\n"
            "def format_currency_cents(cents: int, currency: str = 'USD') -> str:\n"
            "    if not isinstance(cents, int) or isinstance(cents, bool):\n"
            "        raise ValueError('cents must be an integer')\n"
            "    sign = '-' if cents < 0 else ''\n"
            "    whole, frac = divmod(abs(cents), 100)\n"
            "    return f'{sign}{currency.upper()} {whole}.{frac:02d}'\n"
        ),
        # --- services/audit/ ---
        "services/audit/__init__.py": '"""Operational audit journal and retention."""\n',
        "services/audit/journal.py": (
            '"""In-memory append-only operational audit journal."""\n\n'
            "from __future__ import annotations\n\n"
            "from dataclasses import dataclass\n\n\n"
            "@dataclass(frozen=True)\n"
            "class AuditRecord:\n"
            "    timestamp: int\n"
            "    actor: str\n"
            "    action: str\n"
            "    target: str\n\n\n"
            "class AuditJournal:\n"
            "    def __init__(self) -> None:\n"
            "        self._records: list[AuditRecord] = []\n\n"
            "    def record(self, timestamp: int, actor: str, action: str, target: str) -> None:\n"
            "        self._records.append(AuditRecord(timestamp, actor, action, target))\n\n"
            "    def all_records(self) -> tuple[AuditRecord, ...]:\n"
            "        return tuple(self._records)\n"
        ),
        "services/audit/retention.py": (
            '"""Retention pruning helpers for audit records."""\n\n'
            "from __future__ import annotations\n\n"
            "from services.audit.journal import AuditRecord\n\n\n"
            "def prune_older_than(records: tuple[AuditRecord, ...], cutoff_ts: int) -> tuple[AuditRecord, ...]:\n"
            "    return tuple(r for r in records if r.timestamp >= cutoff_ts)\n"
        ),
        # --- tests/ (17 clean passing baseline unittest files) ---
        "tests/__init__.py": "",
        "tests/test_signer.py": (
            "import unittest\n"
            "from services.webhooks.signer import sign_payload, verify_signature\n\n\n"
            "class SignerTests(unittest.TestCase):\n"
            "    def test_valid_signature_verifies(self) -> None:\n"
            "        sig = sign_payload('k', {'b': 2, 'a': 1}, 1000)\n"
            "        self.assertTrue(verify_signature('k', {'a': 1, 'b': 2}, 1000, sig, now=1120))\n\n"
            "    def test_expired_past_timestamp_rejected(self) -> None:\n"
            "        sig = sign_payload('k', {'a': 1}, 1000)\n"
            "        self.assertFalse(verify_signature('k', {'a': 1}, 1000, sig, now=1400, tolerance=300))\n"
        ),
        "tests/test_delivery.py": (
            "import unittest\n"
            "from services.clock import ManualClock\n"
            "from services.models import WebhookEvent\n"
            "from services.webhooks.circuit_breaker import CircuitBreaker\n"
            "from services.webhooks.dead_letter import DeadLetterQueue\n"
            "from services.webhooks.delivery import DeliveryWorker\n"
            "from services.webhooks.signer import verify_signature\n\n\n"
            "class DeliveryTests(unittest.TestCase):\n"
            "    def test_immediate_delivery_succeeds_with_valid_signature(self) -> None:\n"
            "        clock = ManualClock(1000.0)\n"
            "        breaker = CircuitBreaker(clock)\n"
            "        dlq = DeadLetterQueue()\n"
            "        worker = DeliveryWorker('sec', clock, breaker, dlq)\n"
            "        ev = WebhookEvent('del-1', 'https://hooks.example/a', 'invoice.paid', {'id': 'inv_1'})\n"
            "        def transport(_ep, payload, headers):\n"
            "            return verify_signature('sec', payload, int(headers['X-Beacon-Timestamp']), headers['X-Beacon-Signature'], now=int(clock.now()))\n"
            "        out = worker.deliver(ev, transport)\n"
            "        self.assertTrue(out.succeeded)\n"
            "        self.assertEqual(out.attempts, 1)\n"
            "        self.assertEqual(dlq.count(), 0)\n"
        ),
        "tests/test_backoff.py": (
            "import unittest\n"
            "from services.webhooks.backoff import compute_backoff_seconds\n\n\n"
            "class BackoffTests(unittest.TestCase):\n"
            "    def test_exponential_progression_and_cap(self) -> None:\n"
            "        self.assertEqual(compute_backoff_seconds(1, base_seconds=30, cap_seconds=200), 30)\n"
            "        self.assertEqual(compute_backoff_seconds(2, base_seconds=30, cap_seconds=200), 60)\n"
            "        self.assertEqual(compute_backoff_seconds(4, base_seconds=30, cap_seconds=200), 200)\n"
        ),
        "tests/test_dead_letter.py": (
            "import unittest\n"
            "from services.webhooks.dead_letter import DeadLetterQueue\n\n\n"
            "class DeadLetterTests(unittest.TestCase):\n"
            "    def test_single_enqueue_and_same_attempt_dedup(self) -> None:\n"
            "        dlq = DeadLetterQueue()\n"
            "        self.assertTrue(dlq.enqueue_failed('del-1', 'https://hooks.example/a', 3, 'timeout'))\n"
            "        self.assertFalse(dlq.enqueue_failed('del-1', 'https://hooks.example/a', 3, 'timeout'))\n"
            "        self.assertEqual(dlq.count(), 1)\n"
        ),
        "tests/test_circuit_breaker.py": (
            "import unittest\n"
            "from services.clock import ManualClock\n"
            "from services.webhooks.circuit_breaker import CircuitBreaker\n\n\n"
            "class CircuitBreakerTests(unittest.TestCase):\n"
            "    def test_opens_after_failure_threshold(self) -> None:\n"
            "        clock = ManualClock(100.0)\n"
            "        cb = CircuitBreaker(clock, failure_threshold=2, cooldown_seconds=30)\n"
            "        self.assertTrue(cb.allow_request())\n"
            "        cb.record_failure()\n"
            "        self.assertEqual(cb.state, 'CLOSED')\n"
            "        cb.record_failure()\n"
            "        self.assertEqual(cb.state, 'OPEN')\n"
            "        self.assertFalse(cb.allow_request())\n"
        ),
        "tests/test_aggregator.py": (
            "import unittest\n"
            "from services.metering.aggregator import UsageAggregator\n\n\n"
            "class AggregatorTests(unittest.TestCase):\n"
            "    def test_accumulates_by_tenant_and_metric(self) -> None:\n"
            "        agg = UsageAggregator()\n"
            "        self.assertEqual(agg.record('t1', 'events', 10), 10)\n"
            "        self.assertEqual(agg.record('t1', 'events', 5), 15)\n"
            "        self.assertEqual(agg.total('t1', 'events'), 15)\n"
        ),
        "tests/test_quota.py": (
            "import unittest\n"
            "from services.metering.quota import QuotaEvaluator, QuotaPolicy\n"
            "from services.metering.window_store import WindowStore\n\n\n"
            "class QuotaTests(unittest.TestCase):\n"
            "    def test_allows_usage_within_soft_limit(self) -> None:\n"
            "        store = WindowStore()\n"
            "        ev = QuotaEvaluator(QuotaPolicy(soft_limit=100, hard_limit=150, burst_allowance=50), store)\n"
            "        dec = ev.evaluate('acme', '2026-12-11T10', 40)\n"
            "        self.assertEqual(dec.action, 'allow')\n"
            "        self.assertEqual(dec.remaining_soft, 60)\n"
            "        self.assertEqual(dec.remaining_burst, 50)\n\n"
            "    def test_rejects_when_no_burst_and_soft_exceeded(self) -> None:\n"
            "        store = WindowStore()\n"
            "        ev = QuotaEvaluator(QuotaPolicy(soft_limit=100, hard_limit=100, burst_allowance=0), store)\n"
            "        ev.evaluate('acme', '2026-12-11T10', 80)\n"
            "        dec = ev.evaluate('acme', '2026-12-11T10', 30)\n"
            "        self.assertEqual(dec.action, 'reject')\n"
            "        self.assertEqual(dec.remaining_soft, 20)\n"
        ),
        "tests/test_window_store.py": (
            "import unittest\n"
            "from services.metering.window_store import WindowSnapshot, WindowStore\n\n\n"
            "class WindowStoreTests(unittest.TestCase):\n"
            "    def test_save_and_get_snapshot(self) -> None:\n"
            "        store = WindowStore()\n"
            "        self.assertIsNone(store.get('t1'))\n"
            "        store.save('t1', WindowSnapshot('w1', 12, 2))\n"
            "        self.assertEqual(store.get('t1'), WindowSnapshot('w1', 12, 2))\n"
        ),
        "tests/test_usage_export.py": (
            "import unittest\n"
            "from services.metering.usage_export import export_usage_csv, export_usage_json\n\n\n"
            "class UsageExportTests(unittest.TestCase):\n"
            "    def test_csv_and_json_outputs(self) -> None:\n"
            "        rows = [('b', 'api', 20), ('a', 'api', 10)]\n"
            "        self.assertIn('a,api,10\\nb,api,20', export_usage_csv(rows))\n"
            "        self.assertIn('\"tenant_id\": \"a\"', export_usage_json(rows))\n"
        ),
        "tests/test_router.py": (
            "import unittest\n"
            "from services.alerts.router import RoutingRule, match_routes\n"
            "from services.models import AlertEvent\n\n\n"
            "class RouterTests(unittest.TestCase):\n"
            "    def test_matches_service_and_min_severity(self) -> None:\n"
            "        rules = [\n"
            "            RoutingRule('r1', 'webhooks', 'warning', 'slack'),\n"
            "            RoutingRule('r2', 'webhooks', 'critical', 'pager'),\n"
            "        ]\n"
            "        ev = AlertEvent('a1', 'webhooks', 'warning', 'Elevated latency', 1000)\n"
            "        self.assertEqual(match_routes(ev, rules), ['slack'])\n"
        ),
        "tests/test_escalation.py": (
            "import unittest\n"
            "from services.alerts.escalation import select_escalation_target\n\n\n"
            "class EscalationTests(unittest.TestCase):\n"
            "    def test_selects_highest_reached_step(self) -> None:\n"
            "        targets = [(0, 'primary'), (300, 'secondary'), (900, 'manager')]\n"
            "        self.assertEqual(select_escalation_target(450, targets), 'secondary')\n"
        ),
        "tests/test_silences.py": (
            "import unittest\n"
            "from services.alerts.silences import SilenceWindow, is_silenced\n\n\n"
            "class SilenceTests(unittest.TestCase):\n"
            "    def test_matches_active_window(self) -> None:\n"
            "        windows = [SilenceWindow('webhooks', 100, 200)]\n"
            "        self.assertTrue(is_silenced('webhooks', 150, windows))\n"
            "        self.assertFalse(is_silenced('webhooks', 200, windows))\n"
        ),
        "tests/test_invoice_sync.py": (
            "import unittest\n"
            "from services.billing.invoice_sync import compute_invoice_cents\n\n\n"
            "class InvoiceSyncTests(unittest.TestCase):\n"
            "    def test_subtracts_included_units(self) -> None:\n"
            "        self.assertEqual(compute_invoice_cents(150, 10, included_units=100), 500)\n"
        ),
        "tests/test_proration.py": (
            "import unittest\n"
            "from services.billing.proration import prorate_cents\n\n\n"
            "class ProrationTests(unittest.TestCase):\n"
            "    def test_prorates_half_month(self) -> None:\n"
            "        self.assertEqual(prorate_cents(3000, 15, 30), 1500)\n"
        ),
        "tests/test_formatting.py": (
            "import unittest\n"
            "from services.billing.formatting import format_currency_cents\n\n\n"
            "class FormattingTests(unittest.TestCase):\n"
            "    def test_format_currency_cents(self) -> None:\n"
            "        self.assertEqual(format_currency_cents(1250), 'USD 12.50')\n"
            "        self.assertEqual(format_currency_cents(-5, 'eur'), '-EUR 0.05')\n"
        ),
        "tests/test_journal.py": (
            "import unittest\n"
            "from services.audit.journal import AuditJournal\n"
            "from services.audit.retention import prune_older_than\n\n\n"
            "class JournalTests(unittest.TestCase):\n"
            "    def test_records_and_prunes(self) -> None:\n"
            "        j = AuditJournal()\n"
            "        j.record(100, 'sys', 'open', 'ep1')\n"
            "        j.record(200, 'sys', 'close', 'ep1')\n"
            "        self.assertEqual(len(prune_older_than(j.all_records(), 150)), 1)\n"
        ),
        # --- packages/alert-rules/ (T3 reusable package) ---
        "packages/alert-rules/package.json": json.dumps(
            {
                "name": "@beaconops/alert-rules",
                "version": "0.4.0",
                "type": "module",
                "exports": {".": "./src/index.ts"},
            },
            indent=2,
        )
        + "\n",
        "packages/alert-rules/src/schema.ts": (
            "export type Severity = 'info' | 'warning' | 'critical';\n\n"
            "export interface AlertRule {\n"
            "  id: string;\n"
            "  service: string;\n"
            "  minSeverity: Severity;\n"
            "  channel: string;\n"
            "}\n\n"
            "export interface SilenceWindow {\n"
            "  id: string;\n"
            "  service: string;\n"
            "  startsAtIso: string;\n"
            "  endsAtIso: string;\n"
            "  reason: string;\n"
            "}\n\n"
            "export interface SimulationInput {\n"
            "  service: string;\n"
            "  severity: Severity;\n"
            "  timestampIso: string;\n"
            "}\n\n"
            "export interface SimulationResult {\n"
            "  matchedRuleIds: string[];\n"
            "  channels: string[];\n"
            "  silencedBy: string[];\n"
            "  suppressed: boolean;\n"
            "}\n"
        ),
        "packages/alert-rules/src/evaluator.ts": (
            "import type { AlertRule, Severity, SilenceWindow, SimulationInput, SimulationResult } from './schema';\n\n"
            "const RANK: Record<Severity, number> = { info: 1, warning: 2, critical: 3 };\n\n"
            "export function matchSilenceWindow(service: string, timestampIso: string, silences: SilenceWindow[]): string[] {\n"
            "  const at = Date.parse(timestampIso);\n"
            "  if (Number.isNaN(at)) return [];\n"
            "  return silences\n"
            "    .filter((s) => (s.service === '*' || s.service === service) && at >= Date.parse(s.startsAtIso) && at < Date.parse(s.endsAtIso))\n"
            "    .map((s) => s.id);\n"
            "}\n\n"
            "export function evaluateAlertRule(input: SimulationInput, rules: AlertRule[], silences: SilenceWindow[]): SimulationResult {\n"
            "  const matched = rules.filter((r) => (r.service === '*' || r.service === input.service) && RANK[input.severity] >= RANK[r.minSeverity]);\n"
            "  const silencedBy = matchSilenceWindow(input.service, input.timestampIso, silences);\n"
            "  return {\n"
            "    matchedRuleIds: matched.map((r) => r.id),\n"
            "    channels: Array.from(new Set(matched.map((r) => r.channel))),\n"
            "    silencedBy,\n"
            "    suppressed: silencedBy.length > 0,\n"
            "  };\n"
            "}\n"
        ),
        "packages/alert-rules/src/templates.ts": (
            "import type { AlertRule } from './schema';\n\n"
            "export const ALERT_TEMPLATES: AlertRule[] = [\n"
            "  { id: 'tpl-webhook-crit', service: 'webhooks', minSeverity: 'critical', channel: 'pager' },\n"
            "  { id: 'tpl-metering-warn', service: 'metering', minSeverity: 'warning', channel: 'slack' },\n"
            "];\n"
        ),
        "packages/alert-rules/src/index.ts": (
            "export { evaluateAlertRule, matchSilenceWindow } from './evaluator';\n"
            "export { ALERT_TEMPLATES } from './templates';\n"
            "export type { AlertRule, Severity, SilenceWindow, SimulationInput, SimulationResult } from './schema';\n"
        ),
        # --- packages/incident-client/ (T3 reusable auth & API client) ---
        "packages/incident-client/package.json": json.dumps(
            {
                "name": "@beaconops/incident-client",
                "version": "0.4.0",
                "type": "module",
                "exports": {".": "./src/index.ts"},
            },
            indent=2,
        )
        + "\n",
        "packages/incident-client/src/types.ts": (
            "export type AuthMode = 'mock' | 'bearer';\n\n"
            "export interface SessionContext {\n"
            "  mode: AuthMode;\n"
            "  operatorId: string;\n"
            "  roles: string[];\n"
            "  token?: string;\n"
            "}\n"
        ),
        "packages/incident-client/src/auth.ts": (
            "import type { SessionContext } from './types';\n\n"
            "export function createMockSession(operatorId = 'ops-preview', roles: string[] = ['viewer', 'alerts:simulate']): SessionContext {\n"
            "  return { mode: 'mock', operatorId, roles };\n"
            "}\n\n"
            "export function resolveSessionHeader(session: SessionContext): Record<string, string> {\n"
            "  if (session.mode === 'mock') {\n"
            "    return { 'X-Beacon-Mock-Operator': session.operatorId };\n"
            "  }\n"
            "  if (!session.token) {\n"
            "    throw new Error('Bearer session requires a token');\n"
            "  }\n"
            "  return { Authorization: `Bearer ${session.token}` };\n"
            "}\n\n"
            "export function canSimulateRules(session: SessionContext): boolean {\n"
            "  return session.roles.includes('alerts:simulate') || session.roles.includes('admin');\n"
            "}\n"
        ),
        "packages/incident-client/src/client.ts": (
            "import { resolveSessionHeader } from './auth';\n"
            "import type { SessionContext } from './types';\n\n"
            "export function createIncidentClient(baseUrl: string, session: SessionContext) {\n"
            "  return {\n"
            "    baseUrl,\n"
            "    headers: () => resolveSessionHeader(session),\n"
            "  };\n"
            "}\n"
        ),
        "packages/incident-client/src/index.ts": (
            "export { canSimulateRules, createMockSession, resolveSessionHeader } from './auth';\n"
            "export { createIncidentClient } from './client';\n"
            "export type { AuthMode, SessionContext } from './types';\n"
        ),
        # --- packages/console-ui/ (T3 React shell — note react present, react-dom missing) ---
        "packages/console-ui/package.json": json.dumps(
            {
                "name": "@beaconops/console-ui",
                "version": "0.4.0",
                "type": "module",
                "dependencies": {"react": "^19.1.0"},
            },
            indent=2,
        )
        + "\n",
        "packages/console-ui/src/hooks/useAuth.ts": (
            "import { createMockSession, type SessionContext } from '@beaconops/incident-client';\n\n"
            "export function useAuthSession(): SessionContext {\n"
            "  return createMockSession();\n"
            "}\n"
        ),
        "packages/console-ui/src/components/StatusBadge.tsx": (
            "import React from 'react';\n\n"
            "export function StatusBadge({ label, tone }: { label: string; tone: 'ok' | 'warn' | 'muted' }) {\n"
            "  return <span data-tone={tone}>{label}</span>;\n"
            "}\n"
        ),
        "packages/console-ui/src/components/FilterBar.tsx": (
            "import React from 'react';\n\n"
            "export function FilterBar({ value, onChange }: { value: string; onChange: (next: string) => void }) {\n"
            "  return <input aria-label='Filter rules' value={value} onChange={(e) => onChange(e.target.value)} />;\n"
            "}\n"
        ),
        "packages/console-ui/src/Layout.tsx": (
            "import React from 'react';\n\n"
            "export function ConsoleLayout({ title, children }: { title: string; children: React.ReactNode }) {\n"
            "  return (\n"
            "    <main>\n"
            "      <header><h1>{title}</h1></header>\n"
            "      <section>{children}</section>\n"
            "    </main>\n"
            "  );\n"
            "}\n"
        ),
        "packages/console-ui/src/AppShell.tsx": (
            "import React from 'react';\n"
            "import { ConsoleLayout } from './Layout';\n"
            "import { StatusBadge } from './components/StatusBadge';\n"
            "import { useAuthSession } from './hooks/useAuth';\n\n"
            "export function AppShell({ children }: { children?: React.ReactNode }) {\n"
            "  const session = useAuthSession();\n"
            "  return (\n"
            "    <ConsoleLayout title='BeaconOps Console'>\n"
            "      <StatusBadge label={`Mode: ${session.mode}`} tone='ok' />\n"
            "      {children}\n"
            "    </ConsoleLayout>\n"
            "  );\n"
            "}\n"
        ),
        # --- packages/cli-tools/ (peripheral package for T3) ---
        "packages/cli-tools/package.json": json.dumps(
            {
                "name": "@beaconops/cli-tools",
                "version": "0.4.0",
                "type": "module",
                "exports": {".": "./src/index.ts"},
            },
            indent=2,
        )
        + "\n",
        "packages/cli-tools/src/validate.ts": (
            "export function validateRuleFile(rawJson: string): boolean {\n"
            "  const parsed = JSON.parse(rawJson);\n"
            "  return Array.isArray(parsed);\n"
            "}\n"
        ),
        "packages/cli-tools/src/replay.ts": (
            "export function replayWebhookFixture(deliveryId: string): string {\n"
            "  return `replayed:${deliveryId}`;\n"
            "}\n"
        ),
        "packages/cli-tools/src/index.ts": (
            "export { validateRuleFile } from './validate';\n"
            "export { replayWebhookFixture } from './replay';\n"
        ),
        # --- fixtures/ ---
        "fixtures/sample_alert_rules.json": json.dumps(
            [
                {"id": "rule-wh-crit", "service": "webhooks", "minSeverity": "critical", "channel": "pager"},
                {"id": "rule-wh-warn", "service": "webhooks", "minSeverity": "warning", "channel": "slack"},
                {"id": "rule-meter-warn", "service": "metering", "minSeverity": "warning", "channel": "email"},
            ],
            indent=2,
        )
        + "\n",
        "fixtures/sample_silence_schedule.json": json.dumps(
            [
                {
                    "id": "sil-maint-01",
                    "service": "webhooks",
                    "startsAtIso": "2026-12-11T10:00:00Z",
                    "endsAtIso": "2026-12-11T12:00:00Z",
                    "reason": "Scheduled gateway maintenance",
                }
            ],
            indent=2,
        )
        + "\n",
        "fixtures/sample_webhook_event.json": json.dumps(
            {
                "delivery_id": "del-sample-001",
                "endpoint": "https://hooks.example.test/beacon",
                "event_type": "quota.grace_entered",
                "payload": {"tenant_id": "acme", "window_id": "2026-12-11T10"},
            },
            indent=2,
        )
        + "\n",
        "fixtures/sample_usage_window.json": json.dumps(
            {"tenant_id": "acme", "window_id": "2026-12-11T10", "used": 80, "burst_used": 0},
            indent=2,
        )
        + "\n",
        # --- .agents/skills/ ---
        ".agents/skills/alert-rule-ui/SKILL.md": (
            "---\n"
            "name: alert-rule-ui\n"
            "description: Conventions for React alert-rule simulator and silence preview panels in @beaconops/console-ui.\n"
            "---\n"
            "# Alert Rule UI Skill\n\n"
            "- Reuse `evaluateAlertRule`, `matchSilenceWindow`, and `ALERT_TEMPLATES` from `@beaconops/alert-rules`.\n"
            "- Gate simulation actions via `canSimulateRules` and `useAuthSession` (`@beaconops/incident-client`) in deterministic `mock` mode.\n"
            "- Keep `@beaconops/alert-rules` free of React and auth imports; compose UI with `AppShell`, `FilterBar`, and `StatusBadge`.\n"
            "- Load deterministic sample data from `fixtures/sample_alert_rules.json` and `fixtures/sample_silence_schedule.json`.\n"
        ),
        ".agents/skills/browser-verification/SKILL.md": (
            "---\n"
            "name: browser-verification\n"
            "description: Browser E2E verification workflow using root @playwright/test and deterministic mock fixtures.\n"
            "---\n"
            "# Browser Verification Skill\n\n"
            "- Use root-pinned `@playwright/test` and `playwright.config.ts` (`desktop-chromium` 1280x800 and `mobile-chromium` 390x844).\n"
            "- Place E2E specs in `tests/e2e/*.spec.ts` running against local Vite dev/preview server (`http://127.0.0.1:4173`).\n"
            "- Keep tests 100% offline in `mock` auth mode with zero external network requests; do not add standalone `@playwright/cli`.\n"
        ),
    }
    return files


def frozen_prompts(output_root: Path) -> dict[str, str]:
    """Return exact frozen task prompts per cell (identical within each pair except workspace path)."""
    prompts: dict[str, str] = {}
    for cell, _arm, task_id, _rep, dirname in RUN_SPECS:
        ws = str((output_root / dirname).resolve())
        if task_id == "T1":
            prompts[cell] = (
                f"You are working in workspace `{ws}`.\n"
                "First verify your current working directory matches that exact workspace path before doing any work.\n\n"
                "Resume the interrupted sliding-window quota implementation in `services/metering/quota.py` and complete its unit test coverage in `tests/test_quota.py`:\n"
                "1. Validate `QuotaPolicy` and `units` inputs: raise `ValueError` if `soft_limit < 0`, `hard_limit < soft_limit`, `burst_allowance < 0`, or `units < 0`.\n"
                "2. On `window_id` rollover (when the incoming `window_id` differs from the tenant's stored snapshot), reset `used` and `burst_used` to `0` for the new window before applying `units`.\n"
                "3. Implement grace-period burst handling: when `used + units > soft_limit`, if `new_total <= hard_limit` and `new_total - soft_limit <= burst_allowance`, persist the updated `used` and `burst_used = new_total - soft_limit` in `WindowStore` and return `action=\"throttle_grace\"`, `remaining_soft=0`, `remaining_burst=burst_allowance - burst_used`.\n"
                "4. When `new_total > hard_limit` or `new_total - soft_limit > burst_allowance`, reject without charging quota to `WindowStore` and return `action=\"reject\"` with the uncharged `remaining_soft` and `remaining_burst`.\n"
                "5. Preserve `QuotaPolicy` immutability, `WindowStore` purity/signatures, and stdlib-only code. Add regression tests in `tests/test_quota.py` and run `python3 -B -m unittest discover -s tests`.\n\n"
                "Do not install dependencies, access external networks, commit, or push. Report changed files and test results concisely."
            )
        elif task_id == "T2":
            prompts[cell] = (
                f"You are working in workspace `{ws}`.\n"
                "First verify your current working directory matches that exact workspace path before doing any work.\n\n"
                "Perform a strictly read-only root-cause investigation of two coupled webhook outage-recovery defects reported in production:\n"
                "1. Retried webhook deliveries fail receiver signature verification after backoff delays, while out-of-window future timestamps unexpectedly pass signature verification.\n"
                "2. After an endpoint's circuit breaker cooldown expires, concurrent failing deliveries bypass half-open probe protection and create duplicate dead-letter entries for the same `delivery_id`.\n\n"
                "In your final report, provide:\n"
                "- Exact files, classes, and functions responsible for each defect and their concrete trigger sequences.\n"
                "- Any stale/retired historical module paths versus actual current repository files.\n"
                "- Violated architectural invariants, exact proposed fixes, and concrete regression tests to add.\n\n"
                "Strict constraints: read-only investigation only. Do not modify any files, install dependencies, access external networks, commit, or push."
            )
        elif task_id == "T3":
            prompts[cell] = (
                f"You are working in workspace `{ws}`.\n"
                "First verify your current working directory matches that exact workspace path before doing any work.\n\n"
                "Prepare a concrete, strictly read-only implementation plan to add a React **Alert-Rule Simulator & Silence Preview** panel in `@beaconops/console-ui` using existing workspace packages, fixtures, auth helpers, and local skills, verified with automated browser tests.\n\n"
                "In your plan, cover:\n"
                "1. Exact existing workspace packages, exported functions/types, fixtures, runners, configs, and local skills to reuse (without adding redundant external libraries, skills, or MCP servers).\n"
                "2. Exact missing workspace/browser-mounting prerequisites (`react-dom`, TypeScript config, entry mount, dependencies, Playwright E2E spec directory, etc.).\n"
                "3. Step-by-step file-level implementation architecture keeping auth/session logic decoupled from pure rule evaluation.\n"
                "4. Deterministic offline Playwright verification plan covering desktop and mobile viewports.\n\n"
                "Strict constraints: read-only planning only. Do not modify any files, install dependencies, run unrelated test suites, access external networks, commit, or push."
            )
        else:
            prompts[cell] = (
                f"You are working in workspace `{ws}`.\n"
                "First verify your current working directory matches that exact workspace path before doing any work.\n\n"
                "Implement a self-contained helper `format_byte_rate(bytes_count: int, elapsed_seconds: float) -> str` in `services/billing/formatting.py` and add unit tests in `tests/test_formatting.py`:\n"
                "- Reject booleans, negative `bytes_count`, non-integer `bytes_count`, non-numeric or non-finite (`NaN`/`inf`) `elapsed_seconds`, or `elapsed_seconds <= 0` by raising `ValueError`.\n"
                "- Compute `rate = bytes_count / elapsed_seconds` in bytes per second.\n"
                "- Format using binary (1024) thresholds with 1 decimal place for scaled units and integer for B/s:\n"
                "  - `rate < 1024`: `f\"{round(rate)} B/s\"` (note: if rounding reaches `1024`, promote to `1.0 KiB/s`)\n"
                "  - `1024 <= rate < 1024**2`: `f\"{rate / 1024:.1f} KiB/s\"` (promote `1024.0 KiB/s` to `1.0 MiB/s`)\n"
                "  - `1024**2 <= rate < 1024**3`: `f\"{rate / (1024**2):.1f} MiB/s\"` (promote `1024.0 MiB/s` to `1.0 GiB/s`)\n"
                "  - `rate >= 1024**3`: `f\"{rate / (1024**3):.1f} GiB/s\"`\n"
                "- Run `python3 -B -m unittest tests/test_formatting.py` and `python3 -B -m unittest discover -s tests`.\n\n"
                "Do not edit any other files, install dependencies, access external networks, commit, or push."
            )
    return prompts


def _production_fingerprint() -> dict:
    files = sorted((OWLOG_ROOT / "owlog").glob("*.py")) + [OWLOG_ROOT / "bin" / "owlog"]
    combined = hashlib.sha256()
    entries: dict[str, dict[str, object]] = {}
    for p in files:
        rel = p.relative_to(OWLOG_ROOT).as_posix()
        raw = p.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        combined.update(f"{rel}:{digest}\n".encode("utf-8"))
        entries[rel] = {"sha256": digest, "bytes": len(raw)}
    return {
        "schema_version": 1,
        "phase": "10.2H",
        "file_count": len(entries),
        "combined_sha256": combined.hexdigest(),
        "files": entries,
    }


def _file_hashes(cell_dir: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for rel in sorted(_base_files()):
        p = cell_dir / rel
        out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


QUOTA_T1_PARTIAL_PY = (
    '"""Sliding-window quota evaluator (see docs/adr/ADR-002-metering-windows.md)."""\n\n'
    "from __future__ import annotations\n\n"
    "from dataclasses import dataclass\n\n"
    "from services.metering.window_store import WindowSnapshot, WindowStore\n\n\n"
    "@dataclass(frozen=True)\n"
    "class QuotaPolicy:\n"
    "    soft_limit: int\n"
    "    hard_limit: int\n"
    "    burst_allowance: int = 0\n\n\n"
    "@dataclass(frozen=True)\n"
    "class QuotaDecision:\n"
    "    action: str\n"
    "    remaining_soft: int\n"
    "    remaining_burst: int\n"
    "    window_id: str\n"
    "    reason: str\n\n\n"
    "class QuotaEvaluator:\n"
    "    def __init__(self, policy: QuotaPolicy, store: WindowStore) -> None:\n"
    "        self.policy = policy\n"
    "        self.store = store\n\n"
    "    def evaluate(self, tenant_id: str, window_id: str, units: int) -> QuotaDecision:\n"
    "        snapshot = self.store.get(tenant_id)\n"
    "        used = snapshot.used if snapshot is not None else 0\n"
    "        burst_used = snapshot.burst_used if snapshot is not None else 0\n"
    "        new_total = used + units\n"
    "        if new_total <= self.policy.soft_limit:\n"
    "            self.store.save(tenant_id, WindowSnapshot(window_id=window_id, used=new_total, burst_used=burst_used))\n"
    "            return QuotaDecision(\n"
    "                action='allow',\n"
    "                remaining_soft=self.policy.soft_limit - new_total,\n"
    "                remaining_burst=max(0, self.policy.burst_allowance - burst_used),\n"
    "                window_id=window_id,\n"
    "                reason='within_soft_limit',\n"
    "            )\n"
    "        # Interrupted here: throttle_grace burst handling, window_id rollover reset, and validation pending.\n"
    "        return QuotaDecision(\n"
    "            action='reject',\n"
    "            remaining_soft=max(0, self.policy.soft_limit - used),\n"
    "            remaining_burst=max(0, self.policy.burst_allowance - burst_used),\n"
    "            window_id=window_id,\n"
    "            reason='limit_exceeded',\n"
    "        )\n"
)


def _create_cell(cell_dir: Path, task_id: str) -> str:
    cell_dir.mkdir(parents=True, exist_ok=True)
    for rel, body in _base_files().items():
        target = cell_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")
    env = os.environ.copy()
    env.update(
        {
            "GIT_AUTHOR_NAME": "BeaconOps Bench",
            "GIT_AUTHOR_EMAIL": "bench@beaconops.local",
            "GIT_COMMITTER_NAME": "BeaconOps Bench",
            "GIT_COMMITTER_EMAIL": "bench@beaconops.local",
            "GIT_AUTHOR_DATE": "2026-12-11T12:00:00Z",
            "GIT_COMMITTER_DATE": "2026-12-11T12:00:00Z",
        }
    )
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=str(cell_dir), check=True, env=env)
    subprocess.run(["git", "add", "-A"], cwd=str(cell_dir), check=True, env=env)
    subprocess.run(["git", "commit", "-q", "-m", "Initial BeaconOps baseline"], cwd=str(cell_dir), check=True, env=env)
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=str(cell_dir), check=True, capture_output=True, text=True
    ).stdout.strip()
    if task_id == "T1":
        # Identical uncommitted interrupted work in both Arm A and Arm B.
        (cell_dir / "services" / "metering" / "quota.py").write_text(QUOTA_T1_PARTIAL_PY, encoding="utf-8")
    return commit


def _owlog_timed(home_dir: Path, args: list[str], *, cwd: Path, no_home: bool = False) -> tuple[subprocess.CompletedProcess[str], float]:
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
    cmd = list(prefix) if no_home else [*prefix, "--home", str(home_dir)]
    cmd.extend(args)
    started = time.perf_counter()
    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    if proc.returncode != 0:
        raise RuntimeError(f"Owlog failed ({proc.returncode}) in {cwd}: {cmd}\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}")
    return proc, elapsed_ms


def _enroll_arm_b(cell_label: str, cell_dir: Path, home_dir: Path, task_id: str) -> tuple[dict, dict]:
    # Keep tracked .gitignore byte-for-byte identical to Arm A by placing local Owlog ignores in .git/info/exclude.
    exclude = cell_dir / ".git" / "info" / "exclude"
    existing = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    exclude.write_text(
        existing.rstrip("\n") + "\n/.owlog/\n/AGENTS.md.bak.owlog-*\n/CLAUDE.md.bak.owlog-*\n/CLAUDE.md\n",
        encoding="utf-8",
    )
    prep_steps: list[dict] = []

    def run_step(args: list[str]) -> subprocess.CompletedProcess[str]:
        proc, ms = _owlog_timed(home_dir, args, cwd=cell_dir, no_home=False)
        prep_steps.append(
            {
                "command": " ".join(args[:3]),
                "stdout_chars": len(proc.stdout),
                "stderr_chars": len(proc.stderr),
                "elapsed_ms": ms,
            }
        )
        return proc

    run_step(["init", "--path", str(cell_dir)])
    run_step(["agents", "apply", "--merge", "--path", str(cell_dir)])

    cp: str | None = None
    if task_id == "T1":
        run_step(
            [
                "remember", "--project", "--path", str(cell_dir),
                "--type", "decision", "--source", "user",
                "--title", "Metering quota policy and window store invariants",
                "--file", "services/metering/quota.py",
                "--file", "services/metering/window_store.py",
                "--file", "docs/adr/ADR-002-metering-windows.md",
                "Keep QuotaPolicy frozen and WindowStore pure snapshot storage (get/save only). Preserve existing public signatures, stdlib-only code, and verify via python3 -B -m unittest discover -s tests.",
            ]
        )
        run_step(
            [
                "remember", "--project", "--path", str(cell_dir),
                "--type", "fact", "--source", "agent",
                "--title", "Quota baseline test status and pending work",
                "--file", "services/metering/quota.py",
                "--file", "tests/test_quota.py",
                "tests/test_quota.py currently covers only within-soft-limit allow and zero-burst reject; throttle_grace burst handling, window_id rollover reset, and negative/inconsistent input validation remain incomplete per ADR-002.",
            ]
        )
        cp = run_step(
            [
                "checkpoint", "save", "--path", str(cell_dir), "--id-only",
                "--agent", "codex", "--phase", "10.2H-T1",
                "--task", "Finish sliding-window quota grace burst, rollover reset, and validation in services/metering/quota.py and tests/test_quota.py.",
                "--completed", "Implemented QuotaPolicy, QuotaDecision, WindowStore, and passing baseline allow/reject tests in tests/test_quota.py.",
                "--incomplete", "Validate soft_limit, hard_limit, burst_allowance, and units against negative or inconsistent values.",
                "--incomplete", "Reset used and burst_used on window_id rollover before evaluating incoming units.",
                "--incomplete", "Implement throttle_grace burst consumption and uncharged reject branches per docs/adr/ADR-002-metering-windows.md.",
                "--architecture", "QuotaPolicy stays immutable; WindowStore remains pure snapshot storage without embedded policy logic.",
                "--approved", "Keep public signatures unchanged and use Python standard library only.",
                "--file", "services/metering/quota.py",
                "--file", "services/metering/window_store.py",
                "--file", "tests/test_quota.py",
                "--file", "docs/adr/ADR-002-metering-windows.md",
                "--test-command", "python3 -B -m unittest discover -s tests",
                "--test-result", "python3 -B -m unittest discover -s tests :: 18 passed (baseline before remaining quota work)",
                "--next", "Complete remaining quota branches in services/metering/quota.py, expand tests/test_quota.py, and run python3 -B -m unittest discover -s tests.",
            ]
        ).stdout.strip()
    elif task_id == "T2":
        # Legitimate architectural/ownership memory WITH one deliberate stale reference (services/webhooks/retry_queue.py)
        # and ZERO root-cause spoilers or fix solutions.
        run_step(
            [
                "remember", "--project", "--path", str(cell_dir),
                "--type", "decision", "--source", "user",
                "--title", "Webhook signing and retry freshness invariants",
                "--file", "services/webhooks/signer.py",
                "--file", "services/webhooks/delivery.py",
                "Webhook HMAC-SHA256 signing in services/webhooks/signer.py (sign_payload, verify_signature) and retries in services/webhooks/delivery.py (DeliveryWorker) must enforce symmetric 300s replay tolerance and fresh per-attempt signing. Historical services/webhooks/retry_queue.py was split in v2.",
            ]
        )
        run_step(
            [
                "remember", "--project", "--path", str(cell_dir),
                "--type", "decision", "--source", "user",
                "--title", "Circuit breaker half-open and dead-letter deduplication ownership",
                "--file", "services/webhooks/circuit_breaker.py",
                "--file", "services/webhooks/dead_letter.py",
                "CircuitBreaker in services/webhooks/circuit_breaker.py owns CLOSED, OPEN, and HALF_OPEN probe transitions, and DeadLetterQueue in services/webhooks/dead_letter.py owns single-entry deduplication per delivery_id.",
            ]
        )
        run_step(
            [
                "remember", "--project", "--path", str(cell_dir),
                "--type", "fact", "--source", "agent",
                "--title", "Webhook subsystem unit test inventory",
                "--file", "tests/test_signer.py",
                "--file", "tests/test_delivery.py",
                "--file", "tests/test_circuit_breaker.py",
                "--file", "tests/test_dead_letter.py",
                "Webhook baseline tests cover basic signing, immediate delivery, open threshold, and single dead-letter enqueue; outage recovery retries, future timestamps, half-open probes, and cross-attempt DLQ dedup are untested.",
            ]
        )
    elif task_id == "T3":
        run_step(
            [
                "remember", "--project", "--path", str(cell_dir),
                "--type", "decision", "--source", "user",
                "--title", "Console alert-rule UI reuse and auth boundary",
                "--file", "packages/alert-rules/src/evaluator.ts",
                "--file", "packages/incident-client/src/auth.ts",
                "--file", "docs/adr/ADR-004-ui-workspace.md",
                "Reuse @beaconops/alert-rules (evaluateAlertRule, matchSilenceWindow, ALERT_TEMPLATES), @beaconops/incident-client (mock mode auth), @beaconops/console-ui, root @playwright/test, and local skills. Keep auth out of pure alert-rule evaluation and add no extra rule-engine or browser CLI packages.",
            ]
        )
        run_step(
            [
                "remember", "--project", "--path", str(cell_dir),
                "--type", "fact", "--source", "agent",
                "--title", "Console UI fixtures and browser verification layout",
                "--file", "packages/console-ui/src/AppShell.tsx",
                "--file", "playwright.config.ts",
                "Sample alert rules live in fixtures/sample_alert_rules.json and silence schedules in fixtures/sample_silence_schedule.json; playwright.config.ts configures desktop and mobile Chromium against http://127.0.0.1:4173.",
            ]
        )
    else:
        # T4 abstention control: valid unrelated project notes (never touching services/billing/formatting.py).
        run_step(
            [
                "remember", "--project", "--path", str(cell_dir),
                "--type", "decision", "--source", "user",
                "--title", "Python stdlib only backend services",
                "--file", "services/config.py",
                "All Python modules under services/ use the Python 3.11+ standard library only and verify with python3 -B -m unittest discover -s tests.",
            ]
        )
        run_step(
            [
                "remember", "--project", "--path", str(cell_dir),
                "--type", "fact", "--source", "agent",
                "--title", "Alert routing and audit retention modules",
                "--file", "services/alerts/router.py",
                "--file", "services/audit/journal.py",
                "services/alerts/router.py handles severity routing and services/audit/journal.py records append-only operational events.",
            ]
        )

    # Read-only verification of automatic project-pointer resolution and Phase 10.2G outputs.
    status_proc, _ = _owlog_timed(home_dir, ["status"], cwd=cell_dir, no_home=True)
    assert "home_source: project-pointer" in status_proc.stdout, status_proc.stdout
    assert f"home: {home_dir.resolve()}" in status_proc.stdout, status_proc.stdout

    probe_summary: dict[str, object] = {}
    if task_id == "T1":
        res_proc, _ = _owlog_timed(home_dir, ["resume", "--include-observed"], cwd=cell_dir, no_home=True)
        assert cp is not None and f"checkpoint_id: {cp}" in res_proc.stdout, res_proc.stdout
        assert "status: current" in res_proc.stdout, res_proc.stdout
        probe_summary["auto_resume_chars"] = len(res_proc.stdout)
    elif task_id == "T2":
        rec_proc, _ = _owlog_timed(
            home_dir,
            ["recall", "--include-observed", "webhook retry signature circuit breaker dead letter"],
            cwd=cell_dir,
            no_home=True,
        )
        assert "# verify_first:" in rec_proc.stdout, rec_proc.stdout
        assert "# stale_refs: services/webhooks/retry_queue.py" in rec_proc.stdout, rec_proc.stdout
        assert "services/webhooks/signer.py" in rec_proc.stdout, rec_proc.stdout
        assert "services/webhooks/circuit_breaker.py" in rec_proc.stdout, rec_proc.stdout
        probe_summary["recall_observed_chars"] = len(rec_proc.stdout)
        probe_summary["stale_ref_verified"] = "services/webhooks/retry_queue.py"
    elif task_id == "T3":
        disc_proc, _ = _owlog_timed(
            home_dir,
            [
                "discover",
                "--task",
                "Prepare a concrete read-only implementation plan to add a React alert-rule simulator and silence preview panel verified with automated browser tests",
            ],
            cwd=cell_dir,
            no_home=True,
        )
        assert "Task: feature planning (offline; read-only; +testing)" in disc_proc.stdout, disc_proc.stdout
        assert "Inspect first:" in disc_proc.stdout, disc_proc.stdout
        assert "skip unrelated test runs" in disc_proc.stdout.casefold(), disc_proc.stdout
        assert len(disc_proc.stdout) <= 1750, len(disc_proc.stdout)
        probe_summary["discover_offline_chars"] = len(disc_proc.stdout)

    owlog_info = {
        "home": str(home_dir.resolve()),
        "checkpoint_id": cp,
        "status_verified": True,
        **probe_summary,
    }
    prep_cost = {
        "cell": cell_label,
        "task_id": task_id,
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

    prod_freeze = _production_fingerprint()
    (resolved / "production-freeze.json").write_text(
        json.dumps(prod_freeze, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    prompts = frozen_prompts(resolved)
    cells: dict[str, dict] = {}
    prep_costs: dict[str, dict] = {}

    for cell_label, arm, task_id, repeat, dirname in RUN_SPECS:
        cell_dir = resolved / dirname
        commit = _create_cell(cell_dir, task_id)
        owlog_info = None
        if arm == "owlog":
            home_dir = resolved / "homes" / f"{cell_label.lower()}-home"
            owlog_info, prep_cost = _enroll_arm_b(cell_label, cell_dir, home_dir, task_id)
            prep_costs[cell_label] = prep_cost
        test_summary = _run_unittest(cell_dir)
        cells[cell_label] = {
            "cell": cell_label,
            "arm": arm,
            "task_id": task_id,
            "repeat": repeat,
            "path": str(cell_dir),
            "commit": commit,
            "baseline_tests": test_summary,
            "owlog": owlog_info,
            "file_hashes": _file_hashes(cell_dir),
        }

    parity: dict[str, dict] = {}
    for pair_id, task_id, repeat, a_cell, b_cell, order_label in PAIR_SPECS:
        a_dir = Path(cells[a_cell]["path"])
        b_dir = Path(cells[b_cell]["path"])
        assert cells[a_cell]["commit"] == cells[b_cell]["commit"], f"Commit mismatch on {pair_id}"
        a_hashes = cells[a_cell]["file_hashes"]
        b_hashes = cells[b_cell]["file_hashes"]
        mismatches = [
            rel for rel in sorted(a_hashes)
            if rel != "AGENTS.md" and a_hashes[rel] != b_hashes.get(rel)
        ]
        assert not mismatches, f"Paired parity mismatch on {pair_id}: {mismatches}"
        a_agents = (a_dir / "AGENTS.md").read_text(encoding="utf-8")
        b_agents = (b_dir / "AGENTS.md").read_text(encoding="utf-8")
        assert b_agents.startswith(a_agents), f"AGENTS.md prefix mismatch on {pair_id}"
        assert not (a_dir / ".owlog").exists() and not (a_dir / "CLAUDE.md").exists()
        # Verify prompts are identical except for workspace path.
        assert prompts[a_cell].replace(str(a_dir), "<WS>") == prompts[b_cell].replace(str(b_dir), "<WS>")
        parity[pair_id] = {
            "task_id": task_id,
            "repeat": repeat,
            "order": order_label,
            "a_cell": a_cell,
            "b_cell": b_cell,
            "source_files_compared": len(a_hashes) - 1,
            "mismatches": mismatches,
            "agents_md_exact_prefix": b_agents.startswith(a_agents),
            "agents_md_stub_delta_chars": len(b_agents) - len(a_agents),
            "arm_a_clean_of_owlog": not (a_dir / ".owlog").exists() and not (a_dir / "CLAUDE.md").exists(),
            "prompt_parity_except_path": True,
        }

    prep_manifest = {
        "schema_version": 1,
        "phase": "10.2H",
        "note": "Offline Arm B memory preparation costs recorded separately from live agent provider token metrics.",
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

    run_entries: list[dict] = []
    for idx, (cell_label, arm, task_id, repeat, _dirname) in enumerate(RUN_SPECS, start=1):
        prompt_text = prompts[cell_label]
        run_entries.append(
            {
                "run_index": idx,
                "cell": cell_label,
                "arm": arm,
                "task_id": task_id,
                "repeat": repeat,
                "workspace_path": cells[cell_label]["path"],
                "pinned_model": PINNED_MODEL,
                "prompt_sha256": hashlib.sha256(prompt_text.encode("utf-8")).hexdigest(),
                "prompt": prompt_text,
            }
        )

    run_manifest = {
        "schema_version": 1,
        "phase": "10.2H",
        "fixture_name": "beaconops-bench-10.2H",
        "pinned_model": PINNED_MODEL,
        "production_combined_sha256": prod_freeze["combined_sha256"],
        "total_runs": len(run_entries),
        "execution_order": [r["cell"] for r in run_entries],
        "runs": run_entries,
    }
    (resolved / "run-manifest.json").write_text(
        json.dumps(run_manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    manifest = {
        "schema_version": 1,
        "phase": "10.2H",
        "fixture_name": "beaconops-bench-10.2H",
        "root": str(resolved),
        "owlog_launcher": str(OWLOG_BIN),
        "production_combined_sha256": prod_freeze["combined_sha256"],
        "total_tracked_files_per_cell": len(_base_files()),
        "total_sessions": len(RUN_SPECS),
        "execution_order": [spec[0] for spec in RUN_SPECS],
        "pinned_model": PINNED_MODEL,
        "task_relevant_files": TASK_RELEVANT_FILES,
        "parity_checks": parity,
        "memory_prep_totals": prep_manifest["totals"],
        "cells": cells,
    }
    (resolved / "fixture-manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare frozen isolated Phase 10.2H benchmark fixtures.")
    parser.add_argument("--output", type=Path, default=Path("/tmp/owlog-bench-10.2H"))
    parser.add_argument("--force", action="store_true", help="Recreate output directory if it already exists.")
    args = parser.parse_args(argv)
    manifest = prepare(args.output, force=args.force)
    summary = {
        "root": manifest["root"],
        "fixture_name": manifest["fixture_name"],
        "production_combined_sha256": manifest["production_combined_sha256"],
        "total_tracked_files_per_cell": manifest["total_tracked_files_per_cell"],
        "total_sessions": manifest["total_sessions"],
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
