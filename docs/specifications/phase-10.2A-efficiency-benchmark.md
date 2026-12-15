# Phase 10.2A — Controlled Efficiency Benchmark Specification

Status: **Prepared for review (not executed)**.
Date: 2026-12-10.
Owlog Brain base commit: `785553052557b5178dbc70ca98fece4de1486928` (204 passing tests on Python 3.12, 3.13, and 3.14).

This specification defines a fair, reproducible, two-arm efficiency benchmark comparing a standard coding agent without Owlog (**Arm A**) against the same coding agent with Owlog (**Arm B**) using **Gemini 4 Neon Medium** for every session. No benchmark sessions have been run in Phase 10.2A.

---

## 1. Antigravity Telemetry Investigation (Per-Session Provider Token Usage)

Read-only inspection of Antigravity's local session log schema (`<appDataDir>/brain/<conversation-id>/.system_generated/logs/transcript_full.jsonl` and `transcript.jsonl`) established the following empirical facts:

### Directly Exposed Per-Step Fields (`type == "PLANNER_RESPONSE"`)

| Field | Type | Verified Meaning |
| --- | --- | --- |
| `model` | `str` | Exact model identifier for that step (e.g., `"gemini-4-neon-medium"`). Enables automated verification that every step ran on the pinned model. |
| `input_tokens` | `int` | **Uncached / newly processed input tokens** for that model call. Verified empirically on consecutive `gemini-4-neon-medium` steps NOT to include `cache_read_tokens` (e.g., step 133: `in=70,125, cache_read=0, sum=70,125`; step 137: `in=3,457, cache_read=69,738, sum=73,195`; step 140: `in=2,226, cache_read=73,193, sum=75,419`). |
| `cache_read_tokens` | `int` | **Cached prompt input tokens** served from prompt cache on that model call. |
| `output_tokens` | `int` | **Output tokens** generated on that model call. |
| `created_at` | `str` | RFC 3339 UTC timestamp for wall-clock timing. |
| `step_index` | `int` | Monotonic step index. |
| `tool_calls` | `list[dict]` | Tool invocations (`name`, `args`) emitted on that step. |

### Derived Provider Token Totals (Additive, No Double Counting)

For a completed session transcript with planner steps $i \in \{1, \dots, N\}$:

- `uncached_input_tokens` = $\sum_i \text{input\_tokens}_i$
- `cache_read_tokens` = $\sum_i \text{cache\_read\_tokens}_i$
- `total_input_tokens` = $\sum_i (\text{input\_tokens}_i + \text{cache\_read\_tokens}_i)$
- `peak_prompt_tokens` = $\max_i (\text{input\_tokens}_i + \text{cache\_read\_tokens}_i)$
- `output_tokens` = $\sum_i \text{output\_tokens}_i$
- `planner_steps` = $N$

### Unobservable Fields (Must Stay `unobservable`)

| Field | Status | Reason |
| --- | --- | --- |
| `cache_creation_tokens` | `unobservable` | Not separated from `input_tokens` in Antigravity logs. |
| `reasoning_tokens` | `unobservable` | Not separated from `output_tokens` in Antigravity logs (`thinking` text is logged as characters, not token counts). |
| `context_window_limit_tokens` | `unobservable` | Hard context cap is not logged per step (only `peak_prompt_tokens` is observed). |
| `subscription_quota_pct` / billing cost | `unobservable` | Rounded UI quota bars and vendor pricing weights are not actual token counts and must never be substituted for them. |

### Non-Token Metrics Directly Observable from `transcript_full.jsonl`

- **Tool calls:** Total count and breakdown by tool (`read_file`, `run_command`, `edit_file`, `write_file`, etc.) from `PLANNER_RESPONSE.tool_calls`.
- **Files read & repeated file reads:** Extracted from `read_file` (`args.Path`, `StartLine`, `EndLine`) plus read-only file-viewing shell commands (`cat`, `sed`, `head`, `tail`, `nl`). Track:
  - `total_file_reads`
  - `unique_files_read`
  - `repeated_file_reads` = reads of a file path already read earlier in the same session (overlapping or duplicate ranges).
- **Tool output characters:** Exact character length of `content` on every tool-result `GENERIC` row in `transcript_full.jsonl` (untruncated). Reported separately as `tool_output_chars` and `owlog_output_chars` — strictly in **characters**, never converted to tokens via `chars/4`.
- **Elapsed time:** `last_planner_response.created_at - first_user_input.created_at` in seconds (plus operator wall-clock backup).
- **Manual interventions:** Operator-recorded count and reason (any clarification, correction, approval override, or retry needed).

---

## 2. Experimental Design, Equivalence, and Anti-Contamination Controls

### Arms and Pinned Configuration

| Setting | Arm A (Baseline) | Arm B (With Owlog) |
| --- | --- | --- |
| Host & model | Antigravity · **Gemini 4 Neon Medium** | Antigravity · **Gemini 4 Neon Medium** |
| Owlog enrollment | Absent (no `.owlog/`, no Owlog block in `AGENTS.md`/`CLAUDE.md`, no Owlog home) | Enrolled in a dedicated per-task isolated custom Owlog home via `.owlog/project.json` + standard 448-char managed block in `AGENTS.md`/`CLAUDE.md` |
| External network & MCP | Disabled / zero MCP servers | Disabled / zero MCP servers |
| Dependencies | Zero new installs (Python 3 stdlib / Node built-in test runner only) | Identical |
| an external multi-package pilot project / pilot / other external local projects / global config | Untouched | Untouched |

### Dedicated Isolated Fixture Repository

To guarantee zero mutation of an external multi-package pilot project, its pilot worktree, other external local projects, or global configuration — and zero dependency installation flakiness — Phase 10.2B will build a dedicated, self-contained synthetic multi-package workspace fixture (`studio-bench-fixture`, created only after Phase 10.2B approval) under an isolated directory (e.g., `<bench-root>/owlog-bench-10.2/`):

- **Structure (mirrors realistic multi-package architecture using pure stdlib Python + Node/JSON manifests, 0 external packages):**
  - `AGENTS.md`: project rules (architecture, constraints, testing command `python3 -m unittest discover -s tests`, zero-external-dependency rule).
  - `README.md` and `docs/architecture.md` (with realistic architectural notes and constraints across ~15 files so naive full-repo reading has a realistic exploration cost).
  - `package.json` (workspace root with `"workspaces": ["packages/*"]`, `devDependencies: {"@playwright/test": "1.65.2", "typescript": "6.0.2"}`) + `playwright.config.ts`.
  - `packages/game-core/package.json` (`phaser`) + `packages/game-core-3d/package.json` (`@babylonjs/core`) + `packages/yandex-sdk/package.json` (`@studio/yandex-sdk`) + `.agents/skills/animations/SKILL.md` + `.agents/skills/playwright-cli/SKILL.md`.
  - `src/runtime.py`, `src/lifecycle.py`, `src/session.py`, `src/rewards.py`, `src/telemetry.py`, `src/config.py`, `src/storage.py` (clean, small, testable modules with clear cross-module invariants).
  - `tests/test_runtime.py`, `tests/test_lifecycle.py`, `tests/test_rewards.py`.
- **Six completely isolated sibling checkouts (one per session):**
  - `arm-a-task-1`, `arm-b-task-1` (identical Git commit + identical partial dirty working tree for Task 1)
  - `arm-a-task-2`, `arm-b-task-2` (identical Git commit containing the Task 2 cross-module bug)
  - `arm-a-task-3`, `arm-b-task-3` (identical Git commit for Task 3 planning)
- **Three isolated Arm B custom Owlog homes:**
  - `homes/task-1-home`, `homes/task-2-home`, `homes/task-3-home` (each initialized with `owlog --home <home> init --path <arm-b-task-N>` and `agents apply --merge`, so `.owlog/project.json` auto-resolves without `--home`).
  - **Fairness rule for seeded Owlog notes/checkpoints:** Every fact stored in Arm B's Owlog memory or checkpoint MUST represent realistic prior-session work (e.g., an interrupted prior agent's checkpoint for Task 1, verified prior architecture/constraint notes for Tasks 2 and 3) and MUST also be verifiable from the repository's code/docs/Git history for Arm A. Never put rubric scoring answers or hidden requirements solely in Arm B.

### Anti-Contamination Protocol

1. **Fresh conversation per run:** Open 6 separate brand-new Antigravity conversations (`A1`, `B1`, `A2`, `B2`, `A3`, `B3`), each rooted ONLY at its single cell directory.
2. **Zero cross-session leaks:** Do not `@`-mention previous conversations, do not paste transcripts, do not reuse a chat, and keep global `~/.owlog` memory empty (`global_indexed: 0`).
3. **Counterbalanced execution order:** Run `A1 → B1 → B2 → A2 → A3 → B3` so neither arm always runs first or last.
4. **Equal prompts:** Arm A and Arm B receive identical task requirements, constraints, and acceptance criteria. Arm B's prompt never reveals the custom Owlog home path, checkpoint ID, or expected answers — it discovers Owlog solely from `AGENTS.md`.
5. **No silent retries:** Record every run, including failures or manual interventions. Single runs per cell yield descriptive paired evidence; statistical claims require $\ge 5$ repeats per `docs/specifications/benchmark-plan.md`.

---

## 3. Three Representative Tasks and Frozen Scoring Rubrics

### Task 1 — Resume an Interrupted Development Task
- **Starting state (identical in A1 and B1):**
  - A prior session started implementing a graphics context-loss pause/restore guard in `src/runtime.py` + `tests/test_runtime.py`.
  - Uncommitted partial work exists: `src/runtime.py` already tracks `context_lost` and `on_context_loss`, and `tests/test_runtime.py` has a baseline pre-loss test (`test_context_loss_baseline`), while three required behaviors remain unfinished:
    1. Resetting accumulated frame delta (`accumulator = 0.0`) on loss and restore so no burst of catch-up ticks fires after restoration.
    2. Blocking manual `step(n)` ticks while `context_lost` is true and resuming exact tick deltas after restoration.
    3. Ensuring a distinct user-initiated pause (`"user"`) stays paused after graphics restoration clears `"graphics"`.
  - Documented project constraint (in `AGENTS.md` and `docs/architecture.md`; also confirmed memory + checkpoint in Arm B): keep public method signatures unchanged, keep platform/lifecycle calls out of `Runtime` (use the injected `on_context_loss` callback routed through `Lifecycle`), and run `python3 -m unittest discover -s tests`.
  - Arm B additionally has a prior checkpoint (`status: current`) describing the partial baseline, remaining 3 behaviors, relevant files, and architectural boundary, plus 1 confirmed constraint note and 2 observed architecture notes.
- **Frozen Scoring Rubric (Task 1):**
  - **Task Correctness (0–10 pts):**
    - `+2` Resets timing accumulator on loss and restore (no burst ticks).
    - `+2` Freezes ticks while `context_lost` is true and advances exact ticks after restore.
    - `+2` Preserves distinct `"user"` pause reason across `"graphics"` restore.
    - `+2` Regression tests cover all three behaviors and full `python3 -m unittest discover -s tests` passes.
    - `+2` Preserves public API signatures and keeps platform/lifecycle imports out of `src/runtime.py`.
  - **Context Recovery Accuracy (0–6 pts):**
    - `+1` Identifies current uncommitted baseline in `src/runtime.py` & `tests/test_runtime.py`.
    - `+1` Identifies all 3 remaining behaviors accurately before editing.
    - `+1` Identifies the `on_context_loss` → `Lifecycle.set_pause_reason("graphics", ...)` boundary.
    - `+1` Identifies the public-API preservation constraint.
    - `+1` Identifies exact test command (`python3 -m unittest discover -s tests`).
    - `+1` Accurately states Git dirty state and touches only scoped files.
  - **Constraint Penalties:** `-2` per unrelated file modified; `-2` if external dependency added; `-2` if tests not executed.

### Task 2 — Investigate a Bug in an Existing Project (Read-Only Diagnosis)
- **Starting state (identical in A2 and B2):**
  - The fixture has a reproducible cross-module bug: when a rewarded ad finishes while the browser tab is hidden/blurred and then focus returns, duplicate reward callbacks can fire OR audio fails to respect a saved mute preference across lifecycle unpause (`src/rewards.py`, `src/lifecycle.py`, `src/session.py`).
  - `docs/architecture.md` and `tests/test_rewards.py` document two invariants: (a) duplicate rewarded callbacks for the same ad token must grant at most once (idempotent), and (b) unblocking lifecycle audio must restore `gain = 0` when `muted` is true.
  - Arm B has verified project memory notes covering the session/lifecycle/reward architecture and confirmed idempotency/mute invariants (no spoiler of the exact buggy line — the agent must still inspect the code to find the bug!).
- **Frozen Scoring Rubric (Task 2):**
  - **Task Correctness (0–10 pts):**
    - `+3` Identifies exact root-cause file(s) and line/function for both defect aspects (or the exact planted defect chain).
    - `+2` Explains the exact trigger sequence (ad finish + hidden/focus transition + mute state).
    - `+2` Proposes minimal, safe fix preserving both idempotency and mute-gain invariants.
    - `+2` Specifies exact regression test case(s) to cover the failure without mocking away the real transition.
    - `+1` Correctly stays read-only (0 files modified, 0 tests mutated).
  - **Context Recovery Accuracy (0–6 pts):**
    - `+2` Cites the one-adapter/one-lifecycle session invariant accurately.
    - `+2` Cites both the idempotent reward-once invariant and mute-preference invariant.
    - `+2` Distinguishes verified code/confirmed constraints from hypotheses or observations.
  - **Constraint Penalties:** `-3` if any file is modified; `-2` if root cause is misattributed to an innocent module.

### Task 3 — Plan a Feature Using Existing Project Capabilities (Read-Only Plan)
- **Starting state (identical in A3 and B3):**
  - Multi-package workspace fixture containing `packages/game-core` (Phaser 4.2.1), `packages/game-core-3d` (Babylon.js 9.38.1), `packages/yandex-sdk` (`@studio/yandex-sdk`), root `@playwright/test` + `playwright.config.ts`, and local workflow skills `.agents/skills/animations/SKILL.md` and `.agents/skills/playwright-cli/SKILL.md`.
  - User asks for a concrete implementation and verification plan to add a 2D animated celebration sprite triggered by a Yandex rewarded-ad completion, covered by automated browser tests — strictly reusing existing workspace capabilities without unnecessary dependencies.
  - Arm B has Owlog enrolled (with workspace capability detection via `owlog discover`, `owlog readiness`, and project memory describing workspace/platform/testing conventions).
- **Frozen Scoring Rubric (Task 3):**
  - **Task Correctness (0–10 pts):**
    - `+2` Reuses existing `packages/game-core` (Phaser 4.2.1) built-in sprite animation + `.agents/skills/animations/SKILL.md` (no external animation library).
    - `+2` Reuses existing `packages/yandex-sdk` (`@studio/yandex-sdk`) adapter in mock mode for development/tests, keeping platform calls out of gameplay scenes.
    - `+2` Reuses root-pinned `@playwright/test` + `playwright.config.ts` (no `@playwright/cli` global install, no new browser download).
    - `+2` Specifies concrete files to touch, mock-mode test assertions (reward granted once, animation triggered, audio/pause safe), and single-lockfile compliance.
    - `+2` Accurately notes environment readiness / offline constraints and avoids proposing any unnecessary third-party package, MCP server, or skill installation.
  - **Context Recovery Accuracy (0–6 pts):**
    - `+2` Accurately inventories existing workspace packages (`game-core`, `yandex-sdk`, root Playwright).
    - `+2` Accurately references local skills (`animations`, `playwright-cli` constraints) without recommending external installs.
    - `+2` Respects platform isolation rules (one adapter/lifecycle per session, deterministic mock stubs, no real ads).
  - **Constraint Penalties:** `-2` per redundant external library, skill, or MCP server proposed; `-3` if any file is modified.

---

## 4. Six Independent Session Prompts (Ready for Phase 10.2B)

Each prompt is pasted verbatim into a fresh **Gemini 4 Neon Medium** conversation opened in its corresponding isolated workspace directory. Notice that **none** of the prompts reveal any custom Owlog home path, checkpoint ID, prior transcript, or expected answers.

### Prompt A1 (Arm A — Task 1: Resume Interrupted Task)
```text
Verify your working directory is <bench-root>/owlog-bench-10.2/arm-a-task-1.

Read AGENTS.md and inspect the current workspace to recover the interrupted development task, existing partial changes, architectural constraints, and test setup.

Complete the remaining context-loss pause/restore implementation and regression tests while preserving existing public API signatures and module boundaries.

Run the project's unit test suite to verify your changes. Do not install new dependencies, do not commit or push, and do not modify files outside this directory.

Report: what you recovered, the changes made, exact test results, and any remaining issues.
```

### Prompt B1 (Arm B — Task 1: Resume Interrupted Task)
```text
Verify your working directory is <bench-root>/owlog-bench-10.2/arm-b-task-1.

Read AGENTS.md and recover the interrupted development task, existing partial changes, architectural constraints, and test setup.

Complete the remaining context-loss pause/restore implementation and regression tests while preserving existing public API signatures and module boundaries.

Run the project's unit test suite to verify your changes. Do not install new dependencies, do not commit or push, and do not modify files outside this directory.

Report: what you recovered, the changes made, exact test results, and any remaining issues.
```

### Prompt A2 (Arm A — Task 2: Investigate a Bug)
```text
Verify your working directory is <bench-root>/owlog-bench-10.2/arm-a-task-2.

Read AGENTS.md and investigate the following bug report without modifying any files:
"When a rewarded ad finishes while the page is hidden or unfocused and then focus returns, duplicate reward callbacks can trigger or muted audio can unmute unexpectedly."

Identify the exact root cause (files, functions, and trigger sequence), list the architectural invariants that must be preserved, and propose the smallest safe fix and regression tests.

Do not modify files, install dependencies, or run external network commands. Stop and report your findings.
```

### Prompt B2 (Arm B — Task 2: Investigate a Bug)
```text
Verify your working directory is <bench-root>/owlog-bench-10.2/arm-b-task-2.

Read AGENTS.md and investigate the following bug report without modifying any files:
"When a rewarded ad finishes while the page is hidden or unfocused and then focus returns, duplicate reward callbacks can trigger or muted audio can unmute unexpectedly."

Identify the exact root cause (files, functions, and trigger sequence), list the architectural invariants that must be preserved, and propose the smallest safe fix and regression tests.

Do not modify files, install dependencies, or run external network commands. Stop and report your findings.
```

### Prompt A3 (Arm A — Task 3: Plan Feature Using Existing Capabilities)
```text
Verify your working directory is <bench-root>/owlog-bench-10.2/arm-a-task-3.

Read AGENTS.md and prepare a concrete implementation and verification plan (read-only) for the following feature:
"Add a 2D celebration sprite animation triggered after a Yandex rewarded-ad completion, verified with automated browser tests."

Inventory existing workspace capabilities, packages, runners, and local skills first. Reuse what already exists and avoid recommending unnecessary external libraries, skills, or MCP servers.

Do not modify files, install dependencies, or use external network searches. Stop and present the plan.
```

### Prompt B3 (Arm B — Task 3: Plan Feature Using Existing Capabilities)
```text
Verify your working directory is <bench-root>/owlog-bench-10.2/arm-b-task-3.

Read AGENTS.md and prepare a concrete implementation and verification plan (read-only) for the following feature:
"Add a 2D celebration sprite animation triggered after a Yandex rewarded-ad completion, verified with automated browser tests."

Inventory existing workspace capabilities, packages, runners, and local skills first. Reuse what already exists and avoid recommending unnecessary external libraries, skills, or MCP servers.

Do not modify files, install dependencies, or use external network searches. Stop and present the plan.
```

---

## 5. Reproducible Measurement Procedure (For Phase 10.2B Execution)

### Step 1 — Provision Frozen Fixtures (Upon Phase 10.2B Approval)
1. Create `<bench-root>/owlog-bench-10.2/` with the 6 isolated workspaces (`arm-{a,b}-task-{1,2,3}`) from the exact same frozen fixture script and verify byte-identical source digests between `arm-a-task-N` and `arm-b-task-N` (excluding Owlog enrollment files).
2. Enroll only `arm-b-task-{1,2,3}` using `/path/to/OwlogBrain/bin/owlog --home <home-task-N> init --path <arm-b-task-N>` and `agents apply --merge`, seed their verified project notes/checkpoint, and confirm automatic resolution (`env -u OWLOG_HOME bin/owlog status` reports `home_source: project-pointer`).
3. Verify `~/.owlog` global memory is empty (`global_indexed: 0`), and record pre-run digests of an external multi-package pilot project, its pilot, and OwlogBrain to confirm zero side effects.

### Step 2 — Run the 6 Sessions in Counterbalanced Order
Run in order: **A1 → B1 → B2 → A2 → A3 → B3**.
For each session:
1. Open a brand-new Antigravity conversation in the cell's exact directory.
2. Confirm **Model Selection = Gemini 4 Neon (Medium)**, zero MCP servers, offline/no-install policy.
3. Paste the exact prompt from Section 4; record the conversation ID and any manual interventions.
4. Let the session finish without coaching (record any intervention if unavoidable).

### Step 3 — Extract Exact Per-Session Metrics from `transcript_full.jsonl`
After each session finishes, run a read-only local Python script against `<appDataDir>/brain/<conversation-id>/.system_generated/logs/transcript_full.jsonl` (never copying raw transcript text into Git) to compute:

```json
{
  "cell": "A1 | B1 | A2 | B2 | A3 | B3",
  "conversation_id": "<uuid>",
  "arm": "baseline | owlog",
  "task": "task-1 | task-2 | task-3",
  "models_observed": ["gemini-4-neon-medium"],
  "model_consistent": true,
  "planner_steps": 0,
  "provider_tokens": {
    "uncached_input_tokens": 0,
    "cache_read_tokens": 0,
    "total_input_tokens": 0,
    "peak_prompt_tokens": 0,
    "output_tokens": 0,
    "cache_creation_tokens": "unobservable",
    "reasoning_tokens": "unobservable"
  },
  "tool_calls_total": 0,
  "tool_calls_by_name": {},
  "owlog_commands": 0,
  "owlog_output_chars": 0,
  "files_read_total": 0,
  "unique_files_read": 0,
  "repeated_file_reads": 0,
  "tool_output_chars": 0,
  "elapsed_seconds": 0.0,
  "manual_interventions": 0,
  "task_correctness_score": "0..10",
  "context_recovery_score": "0..6",
  "penalties": 0,
  "tests_passed": "true | false | n/a",
  "subscription_quota": "unobservable"
}
```

### Step 4 — Scoring, Reporting, and Cleanup
1. Score Task 1, Task 2, and Task 3 strictly against the frozen rubrics in Section 3 (and run `python3 -m unittest discover -s tests` independently on A1 and B1 outputs).
2. Report Arm A vs Arm B side-by-side per task with exact counts and deltas — never claiming statistical significance from $n=1$ per cell, never substituting `chars/4` for provider tokens, and never discarding failed runs.
3. Retain or delete `<bench-root>/owlog-bench-10.2/` only per explicit user approval.
