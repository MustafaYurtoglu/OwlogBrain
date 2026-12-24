# Roadmap

Phase 8.1 is a local commit. Phase 9 changes are ready for review. The Grok hook file is gitignored.
Date: 2026-12-06. Status updated 2026-12-24.

The research sequence is [docs/research/10-roadmap.md](research/10-roadmap.md). This file is the one to follow. Phase 1 is smaller than that note: four commands, no skill install, no private `git init`, rebuild via `status --rebuild`.

Nothing below requires Docker, a paid API, Obsidian, or a desktop app.

## Phase 0 — Research and validation

Done, as documents only.

- Survey and the first architecture choice: `docs/research/00` through `11`.
- Validation, environment audit, and development-skill decision: `docs/research/12` through `14`.
- Stack, storage, and security: ADR-001, ADR-002, ADR-003.
- Phase 1 contract and the benchmark plan.

Acceptance: a reviewer can see which claims were re-checked, which metrics are `unobservable`, and the exact tests Phase 1 must pass.

No application code in this phase.

## Phase 1 — Memory CLI

Implemented. Contract: [specifications/phase-1-mvp.md](specifications/phase-1-mvp.md). Checkpoint: [checkpoints/2026-12-05-phase-1.md](checkpoints/2026-12-05-phase-1.md).

- Python 3.11+ standard library, tested on the installed 3.14.6.
- `owlog init`, `owlog remember`, `owlog recall`, `owlog status`, including `status --rebuild`.
- Markdown under the owlog home, SQLite FTS5 as a cache.
- One path id per directory. The same Git origin is reported and is not merged unless `init --share-with` confirms it.
- Project recall stays inside the project unless `--include-global` asks for global preferences.
- Stub region only with `--render-stub`. Unmarked `AGENTS.md` and `CLAUDE.md` are not edited.
- No `--allow-secret`. Credential-like text is refused and not logged.

Acceptance: `python3 -m unittest discover -s tests` passed on this Mac with no package install.

## Phase 1.1 — Review, real use, optional Obsidian

Implemented. Checkpoint: [checkpoints/2026-12-05-phase-1.1.md](checkpoints/2026-12-05-phase-1.1.md). Guide: [guides/obsidian-setup.md](guides/obsidian-setup.md).

- Reviewed the Phase 1 code and fixed confirmed symlink, create, and supersede defects.
- Registered this repository as the first real project. No global preferences were stored.
- Obsidian 1.15.1 is installed. It is not required. The vault, if opened by hand, is only this project's `memory/` directory.
- Manual edits stay outside the trust model. A changed body fails the hash check and drops out of recall.

## Phase 1.2 — Lightweight retrieval

Implemented. Checkpoint: [checkpoints/2026-12-05-phase-1.2.md](checkpoints/2026-12-05-phase-1.2.md).

- Default `recall` drops function words, keeps numbers, and ranks notes that cover the remaining words.
- `--strict` preserves the Phase 1 AND query.
- No new package, embedding model, vector index, or tokenizer change. Existing Markdown is still the source of truth.

## Phase 2 — Cross-agent integration

Implemented. Contract: [specifications/phase-2-agent-integration.md](specifications/phase-2-agent-integration.md). Guide: [guides/agent-integration.md](guides/agent-integration.md). Checkpoint: [checkpoints/2026-12-05-phase-2.md](checkpoints/2026-12-05-phase-2.md).

- `owlog agents` detects Codex CLI, Claude Code, and Grok without executing them.
- The same short region is written only to project-root `AGENTS.md` and `CLAUDE.md`, and only after preview or an explicit apply.
- Recall and remember are unchanged. The region does not load the vault at session start.
- No hooks, skills, MCP servers, or global agent configuration.

The older plan for this number was an agent benchmark. That work was not done. Tasks T1–T8 in [specifications/benchmark-plan.md](specifications/benchmark-plan.md) remain unrun. They are not the next phase.

## Deferred — Agent benchmark

Not scheduled by Phase 2.

- Fixture repository, tasks T1–T8 from [specifications/benchmark-plan.md](specifications/benchmark-plan.md).
- Five repeats, median and range.
- Provider tokens stay `unobservable` unless the pinned agent prints them.
- Gate: T3, T5, and T6. If quality does not change and no observable read or token count falls, do not start MCP or embeddings.

## Phase 3 — Context optimization

Implemented. Contract: [specifications/phase-3-context-optimization.md](specifications/phase-3-context-optimization.md). Guide: [guides/context-optimization.md](guides/context-optimization.md). Checkpoint: [checkpoints/2026-12-05-phase-3.md](checkpoints/2026-12-05-phase-3.md).

- Task profiles bound Owlog output only. No profile keeps the 3,200-character recall budget.
- `context plan` does not search. `inspect` lists bounded project files. `stats` records unobservable provider tokens as unobservable.
- Agent memory is `--source agent` and stays out of default recall.
- The managed region is shorter. Both instruction files still get the same text.
- No embeddings, no skill install, no paid agent session.

## Phase 4 — Skill discovery

Implemented and committed locally. Contract: [specifications/phase-4-skill-discovery.md](specifications/phase-4-skill-discovery.md). Guide: [guides/skill-discovery.md](guides/skill-discovery.md). Checkpoint: [checkpoints/2026-12-06-phase-4.md](checkpoints/2026-12-06-phase-4.md).

Report only. `owlog skills suggest` detects a project stack and can search public GitHub metadata when `--online` is set. It does not install a skill. The local commit is `1cc5b6cbd20f9399bf4abb52b78f8cb77febe869`. The earlier roadmap called a skill report "Phase 3". That work was not built then. It is this phase.

## Phase 5 — Secure skill installation

Included in the Phase 5 local commit. Contract: [specifications/phase-5-skill-installation.md](specifications/phase-5-skill-installation.md). Guide: [guides/skill-installation.md](guides/skill-installation.md). Checkpoint: [checkpoints/2026-12-06-phase-5.md](checkpoints/2026-12-06-phase-5.md).

`owlog skills quarantine`, `preview`, `approve`, `install`, `list`, `verify`, `rollback`, and `remove` are separate commands. Approve requires `--decision explicit` and an explicit agent. A discovery row, a preview, and the word "yes" are not approval. No third-party skill was installed. One real candidate was quarantined and previewed, then left unapproved.

## Phase 6 — Automatic checkpoints and session continuity

Included in the Phase 6 local commit. Contract: [specifications/phase-6-checkpoints.md](specifications/phase-6-checkpoints.md). Usage: [guides/checkpoint-usage.md](guides/checkpoint-usage.md). Handoff: [guides/agent-handoff.md](guides/agent-handoff.md).

`owlog checkpoint save`, `latest`, `list`, and `handoff` are on-demand commands. They do not store a transcript and they do not start a background process. Phase 6 did not install a hook. Phase 6.1 adds an optional project hook and leaves it unapplied in this repository. MCP remains Phase 7.

## Phase 6.1 — Checkpoint automation

Included in the Phase 6.1 local commit. Contract: [specifications/phase-6.1-lifecycle.md](specifications/phase-6.1-lifecycle.md). Guide: [guides/lifecycle-hooks.md](guides/lifecycle-hooks.md). Checkpoint: [checkpoints/2026-12-06-phase-6.1.md](checkpoints/2026-12-06-phase-6.1.md).

Project-local hook preview, apply, and remove exist for Codex CLI, Claude Code, and Grok. Apply requires `--decision explicit`. The Phase 6.1 commit did not write a hook file. The user later applied the Grok file by hand. That file is gitignored because it contains an absolute path. Codex Desktop is not configured. A hook does not call `checkpoint save` and does not replace the semantic checkpoint. Grok session start returns a manual handoff command, not model context. The instruction reminder to run `checkpoint save` is not automatic checkpointing.

## Phase 7 — MCP dry-run

Committed as `88d3ca8a4d8a2666d977c255f084e5fe1f467bff`. Contract: [specifications/phase-7-mcp.md](specifications/phase-7-mcp.md). Guide: [guides/mcp-usage.md](guides/mcp-usage.md).

- Read the official registry `/v0.1` API. Do not start servers during search.
- `owlog mcp suggest`, `inspect`, `status`, and `diff` are report-only. Offline is the default.
- `owlog mcp diff` prints a proposed config and writes nothing. There is no apply command.
- Owlog's own server, four tools at most (`recall`, `remember`, `supersede`, `status`), still waits on a new ADR. Phase 7 did not build it.

## Phase 8 — Local benchmarks

Local checkpoint `fb0c4ac8cbec86dbc84d5453bfa8a3075fc570c9`. [Contract](specifications/phase-8-benchmarks.md) · [Guide](guides/benchmark-usage.md) · [Baseline results](benchmarks/2026-12-09-phase-8-results.md) · [Phase 8.1 audit](benchmarks/2026-12-09-phase-8.1-audit.md)

- `owlog benchmark run` measures synthetic projects. It does not start an agent.
- T1–T8 stay unrun. Their definitions were not replaced.
- Character counts are estimates. Provider tokens were not measured.
- The manual A/B plan is written and was not executed.

## Phase 9 — Intelligent memory and context optimization

Added bounded lexical fallback, exact identifier checks, shorter managed instructions, and compact checkpoint and help modes. The original Phase 8 suite and independent multilingual cases were measured on the same harness. [Phase 9 results](benchmarks/2026-12-09-phase-9-results.md)

Phase 9.1 measured a local semantic retrieval pilot. SQLite FTS5 remains the default. Production embeddings are deferred. [Phase 9.1 results](benchmarks/2026-12-09-phase-9.1-semantic-pilot.md)

## Phase 10 — Cross-agent integration

Committed as `693c5c15cac6aff204208afc5e35969545299b11`. Added read-only enrollment preview, compact recipient handoffs, and safer installation rollback. [Phase 10 results](benchmarks/2026-12-09-phase-10-integration.md)

## Remaining order

| Phase | Work and gate |
| --- | --- |
| 10.3 | Repository Discovery, committed locally as `a75e899028f21d10b42015555d7bbcc8eb2b5361`. [Phase 10.3 report](benchmarks/2026-12-09-phase-10.3-repository-discovery.md) |
| 10.4 | Unified Discovery, committed locally as `7c79e46a13a8166587d4658462f11aa63e99ed06`. Route task needs to existing discovery engines under one shared budget. [Guide](guides/unified-discovery.md) · [Results](benchmarks/2026-12-09-phase-10.4-unified-discovery.md) |
| 10.1A | an external multi-package pilot project read-only preflight completed. (private pilot preflight omitted from public repo) |
| 10.1B | Assisted an external multi-package pilot project cross-agent pilot completed (Codex A → Opus 5.5 / Gemini 4 Neon B) in an isolated worktree; desktop WebGL context-loss regression test passed, no-Owlog control not run. (private pilot handoff omitted from public repo) |
| 10.1C | Pilot Hardening, committed locally as `785553052557b5178dbc70ca98fece4de1486928` (204 passing tests on Python 3.12, 3.13, 3.14). Automatic verified custom-home resolution, single-command `resume`, read-only `readiness`, and multi-package Yandex/Phaser/Playwright detection. [Phase 10.1C report](benchmarks/2026-12-10-phase-10.1C-pilot-hardening.md) |
| 10.1D | Automatic Recovery Validation, **closed**. Independent fresh-session Gemini 4 Neon test recovered custom home via `project-pointer` with 0 manual corrections, 8/8 fact groups, accurate staleness explanation, and 2 Owlog calls (7,750 chars). [Phase 10.1D report](benchmarks/2026-12-10-phase-10.1D-automatic-recovery.md) |
| 10.2A | Efficiency Benchmark Preparation, approved. Controlled Arm A (no Owlog) vs Arm B (with Owlog) protocol on Gemini 4 Neon Medium, Antigravity `transcript_full.jsonl` telemetry verification, 3 tasks with frozen rubrics, and 6 independent prompts. [Phase 10.2A spec](specifications/phase-10.2A-efficiency-benchmark.md) |
| 10.2B | Benchmark Fixture Preparation, completed. Six isolated workspaces built under `<bench-root>/owlog-bench-10.2` with verified 26/26 paired source hash parity, isolated Arm B homes, read-only transcript metrics extractor, and frozen execution protocol. [Phase 10.2B protocol](benchmarks/2026-12-10-phase-10.2B-fixture-preparation.md) |
| 10.2C / 10.2D | Controlled efficiency benchmark executed (`A1 → B1 → B2 → A2 → A3 → B3`, all on Gemini 4 Neon High) and evaluated with turn-scoped extraction (`--max-turns`). Quality tied `48/48`; Task 1 saved `-17.3%` total input / `-32.4%` output, while B2 (`0%` adoption) and B3 (late call + 0-hit recall + 0 `discover` calls) left aggregate total input at `+2.0%`. [Phase 10.2D results](benchmarks/2026-12-10-phase-10.2D-efficiency-results.md) |
| 10.2E | Targeted Agent Adoption & Context Efficiency Optimization, approved (`217/217` tests on Python 3.12.8, 3.13.1, 3.14.6). Updated managed stub to 644 chars with task-aware early routing, added zero-hit `observed_matches` recall hint without promoting trust, trimmed duplicate `resume`/`discover` metadata, and enriched offline local capability inventory. [Phase 10.2E report](benchmarks/2026-12-10-phase-10.2E-adoption-optimization.md) |
| 10.2F | Optimized Benchmark executed and audited (`A1 → B1 → B2 → A2 → A3 → B3 → B4 → A4`, all on Gemini 4 Neon High, frozen source unchanged). Passed adoption (`3/3` Step 1 on `B1–B3`), abstention (`0` Owlog calls on `B4`), `0` manual interventions, and quality parity (`58/58` vs. `58/58`). Missed `>= 20%` efficiency targets: unadjusted `T1–T4` total input `-13.21%` and tool calls `-3.74%`; sensitivity excluding `A1/B1` (due to A1's initial wrong-workspace deviation) `+5.83%` total input and `+2.60%` tool calls (`T2+T3` `+1.23%` input / `+1.43%` tools). [Phase 10.2F prep](benchmarks/2026-12-10-phase-10.2F-benchmark-preparation.md) · [Phase 10.2F results](benchmarks/2026-12-11-phase-10.2F-efficiency-results.md) |
| 10.2G | Implemented and verified (`227/227` tests sequentially on Python 3.12.8, 3.13.1, 3.14.6). Added `owlog/evidence.py`, multi-intent `discover` with concrete workspace inventory/readiness gaps/skill paths/`inspect_first` (`<= 1,750`-char `quick` cap), `recall` verified `verify_first`/stale/unverified pointers, optional `--file` metadata on `remember`, improved 5+ token multi-term ranking, and zero-growth `644`-char managed stub pointer-first cue. Synthetic + unseen holdout precision: `16` useful / `0` irrelevant pointers; live provider-token savings remain unmeasured pending Phase 10.2H. [Phase 10.2G report](benchmarks/2026-12-11-phase-10.2G-evidence-optimization.md) |
| 10.2H | **Completed and audited** (`12/12` sessions on `beaconops-bench-10.2H`, frozen production SHA-256 `b4e73bf6...` intact). Passed routing (`5/5` = `100%`), `T4` abstention (`0` Owlog calls), `0` manual interventions, quality parity (`110/110` vs. `110/110`), and `T2`/`T3` peripheral-read reduction (`-50.0%` exact all / `-46.7%` raw & `-54.8%` eq.-weighted clean same-model). Clean same-model `T2-R2` recall achieved `-27.20%` input, `-24.39%` tools, `-75.00%` peripheral reads; overall same-model sensitivity (excluding `A1-R1`/`A2-R1` `xhigh` deviations) missed `>= 20%` aggregate input (`+1.17%` raw / `-3.93%` eq.) and tool (`-10.94%` raw / `-13.71%` eq.) targets due to `discover` `1,750`-char readiness trimming, scoped-npm false stale refs, and `B1-R1` checkpoint flag retry overhead. [Phase 10.2H prep](benchmarks/2026-12-11-phase-10.2H-benchmark-preparation.md) · [Phase 10.2H final results](benchmarks/2026-12-14-phase-10.2H-final-results.md) |
| 10.2I | **Completed and verified** (`237/237` tests sequentially on Python 3.12.8, 3.13.1, 3.14.6; no new live-agent benchmark). Fixed scoped-npm (`@scope/pkg`) & uppercase slash-enum false stale refs, prioritized `discover` `readiness_gaps`/`tooling`/`workspace_packages`/explicit constraints within `1,750` chars, added `checkpoint save` `--current-task`/`--next-action` aliases & concise argument-error hints, improved hyphenated-compound & `signing`/`signature` recall robustness, kept `644`-char `STUB` (`+constraints`), and fixed benchmark extractor dotfile/exact-root matching. [Phase 10.2I final optimization](benchmarks/2026-12-14-phase-10.2I-final-optimization.md) |
| 10.5 | **Cross-Platform Foundation (macOS & Windows First-Class)** *(complete — 10.5.1–10.5.8 closed)*. Subphases: **10.5.1** Cross-Platform Audit (complete), **10.5.2** Core Abstraction (complete), **10.5.3** Security, Git & Deadlines (complete), **10.5.4** Launchers, Hooks, Readiness, Agent Detection & OneDrive Notice (complete), **10.5.5** Cross-Platform Testing, Security Hardening & Pinned CI Workflow (complete), **10.5.6** Native Windows 11 & Hosted CI Baseline (complete), **10.5.7A** NTFS ACLs, HTTP Connection Cleanup & Lock Stabilization (complete, CI `50649697934` `6/6`), **10.5.7B** Ancestor Trust, Handle-Relative Creation, Post-Open Verification, Private Windows CI Roots & Independent Non-Admin Windows 11 Isolation (complete, CI `50655920984` `6/6` + physical Windows 11 `19/19`), **10.5.7C** Bounded Killable DNS Helper & Wall-Clock Streaming Deadlines (complete, CI `50664207235` `6/6`), and **10.5.8** Final Cross-Platform Foundation Validation *(complete — physical Windows 11 and owner-accepted physical macOS Apple Silicon validation closed: `8/8` isolated POSIX CLI checks, `30/30` targeted tests, byte-identical binding integrity, clean fixture removal, two non-blocking observations documented)*. Linux compatibility remains best-effort, not a mandatory release gate. |
| Release Gate | **Pre-Push Public GitHub Publication Audit (`MustafaYurtoglu/OwlogBrain`)** *(completed)*. Full Git history, secrets, PII, local paths, licensing, documentation, and benchmark claims were audited prior to public release on `MustafaYurtoglu/OwlogBrain`. |
| 11 | **Cross-Platform Desktop Application** *(Phases 11.1–11.6.4.1 complete across macOS `arm64` & Windows 11 `x64`; **Phase 11.6.5+** signing/notarization & **Phase 11.7** Cross-Device Cloud Synchronization planned)*. **11.1**–**11.5.5** built the Tauri v2 + React 19 + TS desktop shell, framed stdio JSON-RPC (`owlog/rpc.py`), bundled CPython `3.13.18`, minimalist 6-view EN/TR UI, Google Antigravity (`v1.6.3` CLI live-verified on macOS) & Gemini CLI integrations, Rust single-use approval engine (`approval.rs`), project enrollment (`714019f`), memory/checkpoints (`af8303e`), assistants/hooks (`eaa35c0`), unified discovery/MCP/repos (`305dae8`), and secure skill lifecycle with cancellation/quarantine write hardening (`8b48765`). **11.6.1–11.6.2** closed macOS validation and UI/i18n/checkpoint/version-accuracy fixes ([macOS report](architecture/2026-12-24-phase-11.6.1-11.6.2-macos-validation-and-windows-handoff.md)). **11.6.3** (`4d43a0e`) closed native Windows 11 `x64` validation ([Windows validation report](architecture/2026-12-24-phase-11.6.3-windows-validation.md)). **11.6.4 & 11.6.4.1** closed Windows desktop performance optimization, WebView2 security review, and UI polish: lazy-loaded 5 inactive views & 6 dialogs (`-34.9%` initial JS bundle to `328.7 KiB`), parallel Rust worker warm-up with shutdown guard (`14/14` Cargo lib tests), deferred `Settings` snapshot + `ViewErrorBoundary` (`8/8` Vitest/`axe-core`), Windows-only `--disable-gpu` without disabling `msSmartScreenProtection` or unrelated features (verified live; idle Private Memory `211.8–214.6 MiB` → `132.7–133.2 MiB`, Working Set `374.9–384.9 MiB`, `0 ms` idle CPU, warm Ready UI `1,575–1,593 ms`; cold Ready UI `2,858 ms` > 2 s and WebView2 `~106–107 MiB` private floor documented honestly), segment-aware path wrapping, localized Turkish folder picker title, and owner visual approval ([performance & security report](architecture/2026-12-24-phase-11.6.4-desktop-performance.md)). **11.7** adds opt-in encrypted local-first cross-device sync (not yet implemented). |

## Phase 10.5 — Cross-Platform Foundation (macOS & Windows First-Class)

Permanent product requirement: Owlog Brain must support **macOS** and **Windows** as first-class platforms (Linux compatibility is desirable/best-effort, not a mandatory release requirement) while preserving the existing Python core and local-first architecture. Strictly **before** Phase 11 desktop development.

Implementation subphases and workstreams:

1. **10.5.1 Cross-platform compatibility audit (complete):** Inventoried all OS-specific code paths across `owlog/` and `bin/`. [Cross-platform audit](architecture/2026-12-14-cross-platform-audit.md)
2. **10.5.2 Cross-platform core abstraction (complete):** Introduced `owlog/platform_compat.py` with Win32 `LockFileEx`/`UnlockFileEx` + POSIX `flock`, portable binary I/O (`O_BINARY`/`O_NOFOLLOW`, `set_fd_mode`, `read_tail_byte`), bounded atomic replacement retries (`replace_with_retry`), portable SQLite read-only URIs + FTS5 diagnostics, and portable RSS reporting. [Phase 10.5.2 report](architecture/2026-12-14-phase-10.5.2-platform-core.md)
3. **10.5.3 Security, Git, and portable deadlines (complete):** Centralized `is_link_or_reparse()` (POSIX/Windows symlinks, NTFS junctions, reparse points), Windows path validation (reserved device names, ADS, UNC, drive-relative, trailing dots/spaces), canonical Windows project identity preserving macOS IDs, portable bounded subprocess execution, `dir_fd`-free Git fingerprinting with CWD-safe `git` discovery, and portable `deadline_guard()`. [Phase 10.5.3 report](architecture/2026-12-14-phase-10.5.3-platform-security.md)
4. **10.5.4 Cross-platform CLI launchers, hooks, readiness, agent detection & OneDrive notice (complete):** Added native Windows `bin/owlog.cmd` and `bin/owlog.ps1` alongside POSIX `bin/owlog`, platform-aware stub launcher checks (`644`-char macOS `STUB` preserved), Windows-safe lifecycle hook quoting and `%APPDATA%`/`%LOCALAPPDATA%` global-config denylists, Windows Python/Store-stub/browser/Playwright readiness checks (`st_nlink > 1`), platform-aware agent/desktop detection, and OneDrive cloud-sync warning. [Phase 10.5.4 report](architecture/2026-12-14-phase-10.5.4-launchers-integrations.md)
5. **10.5.5 Cross-platform testing, security review, and automated CI workflow (complete):** Made all existing tests portable across macOS and Windows without weakening assertions, added native Windows tests (`tests/test_windows_native.py`), fixed CMD env-injection, Python `>= 3.11` enforcement, case-sensitive NTFS directory collisions, Windows UTF-8 stdio, and Windows descendant process-tree cleanup, added SHA-pinned least-privilege `.github/workflows/ci.yml` (`macos-latest` + `windows-latest` × Python `3.12`/`3.13`/`3.14`), and wrote the Windows 11 validation guide ([Windows 11 guide](guides/windows-validation.md)). [Phase 10.5.5 report](architecture/2026-12-14-phase-10.5.5-cross-platform-ci.md)
6. **10.5.6 Native Windows & hosted CI validation (complete):** Verified native Windows 11 test suite, Windows launchers, locking, NTFS reparse handling, and initial 6-job cross-platform CI matrix.
7. **10.5.7A–C Cross-platform security & deadline hardening (complete):**
   - **10.5.7A:** Hardened NTFS protected inheritable DACLs, existing-home non-destructive verification, HTTP discovery connection cleanup, and lock regression stability (commit `af05e3a`, CI run `50649697934`: `6/6` passed).
   - **10.5.7B:** Implemented Windows & POSIX ancestor ownership/DACL/sticky-bit trust verification, handle-relative Windows parent creation, post-open fd verification before reads/writes/locks, verified private Windows CI test roots under `%LOCALAPPDATA%` (commit `fdfa496`, CI run `50655920984`: `6/6` passed), and physical Windows 11 independent non-admin standard-account isolation verification (`19/19` checks passed, followed by verified fixture & temporary-account cleanup).
   - **10.5.7C:** Added bounded killable isolated DNS helper subprocess, strict all-IP public validation, and shared wall-clock streaming/redirect deadlines across discovery and unified MCP lookups (commit `e74405b`, CI run `50664207235`: `6/6` passed).
8. **10.5.8 Final Cross-Platform Foundation Validation (complete — Phase 10.5 closed):** Consolidated `6/6` hosted cross-platform CI (run `50664207235`), physical Windows 11 native CLI readiness + `19/19` independent non-admin isolation, and owner-confirmed physical macOS Apple Silicon validation on MacBook Air M3 (macOS `26.6.2`, build `25G83`, `arm64`, Python `3.14.6`, at `HEAD` `e07adb8b8a9d91333682e479cc6ccc43dd0621da`):
   - **POSIX CLI checks (`8/8` passed):** `--version`, `init`, `remember`, `recall`, `checkpoint save`, `resume --include-observed`, `agents status`, and `status` verified against an isolated disposable `/tmp` memory home and Git repository without touching `~/.owlog` or the real checkout.
   - **Targeted regression tests (`30/30` passed):** `python3 -B -m unittest tests.test_platform_security tests.test_repos` (`21/21` security + `9/9` repository tests in `3.863s`).
   - **Binding integrity & cleanup:** Real project `.owlog/project.json` remained byte-identical before and after (SHA-256 `c598a58670c5fd9270c82b2b1a47f3cbf7ef4f5e9fafe7560bf77c230ba243c0`, `mode=600`, `size=61`, `mtime=1797349183`), temporary `/tmp` fixtures were cleanly removed, and the Git working tree remained clean.
   - **Non-blocking observations recorded:** (1) On Python `3.14.6`, `test_slow_streaming_response_and_redirect_hops_cannot_extend_deadline` printed an ignored GC finalizer warning (`AttributeError: '_SlowHTTPResponse' object has no attribute 'fp'`) from the test mock class while the test passed; (2) inside `0700` ancestor directories (`memory-home` and `projects/<id>`), the `projects/<id>/checkpoints/` subdirectory is created with mode `0755` (protected from other OS users by private `0700` parent directories; can be tightened to `0700` in a future maintenance pass).

## Public GitHub Release Gate — Pre-Push Publication Audit (Completed)

Owner-confirmed permanent product decision: Owlog Brain is published as a publicly available portfolio-quality software project at `MustafaYurtoglu/OwlogBrain`.

Pre-push audit items verified prior to initial publication:

1. **Complete Git history audit:** Inspect all commits and reachable blobs across the full Git history, not just the working tree.
2. **Secrets & credentials scan:** Verify zero tokens, keys, passwords, auth headers, or private config snippets.
3. **Personal information (PII) & local paths:** Audit and remediate personal names/emails where unintended, private machine usernames, local absolute paths (e.g., `/Users/...` or private project references), and private telemetry.
4. **Third-party licensing & attribution:** Verify dependency, fixture, and documentation licensing compatibility and repository license metadata.
5. **Documentation & benchmark claims:** Verify that README, architecture docs, roadmap, and benchmark claims remain strictly grounded, reproducible, and honest about sample size, synthetic vs. live measurements, and platform verification boundaries.

## Phase 11 — Cross-Platform Desktop Application

Phase 10.5 is closed. **Phases 11.1–11.6.4.1** are complete across macOS `arm64` and Windows 11 `x64` (macOS compile/runtime re-check for 11.6.4 changes, platform code signing/notarization, and **Phase 11.7** cross-device sync remain pending).

1. **Phase 11.1 — Desktop architecture & skill/repository research (complete, `ceba8c0`):** [Phase 11.1 report](architecture/2026-12-23-phase-11.1-desktop-architecture-and-skill-research.md) · [ADR-004](architecture/ADR-004-desktop-architecture.md) · [ADR-005](architecture/ADR-005-python-sidecar-and-ipc.md).
2. **Phase 11.2 — Read-only stdio JSON-RPC & macOS bundled Python spike (complete, `ba23d30`):** Added `owlog/rpc.py`, `tests/test_rpc.py` (`11/11` passed), and verified isolated macOS `arm64` `python-build-standalone` `20261215` CPython `3.13.18` (`FTS5` + `fts5vocab`, `-I -B -u`, read-only bootstrapper). [Phase 11.2 validation & 11.3 plan](architecture/2026-12-23-phase-11.2-validation-and-phase-11.3-plan.md).
3. **Phase 11.3 — Native Tauri v2 desktop foundation (complete, `bc38aea`):** Isolated `desktop/` workspace, Rust worker supervisor (`protocol.rs`, `worker.rs`, `process_control.rs`, `commands.rs`), minimal `core:default` capability, restrictive CSP, `6/6` Cargo tests, and verified native macOS `OwlogBrain.app` launch (0 listening ports, 0 orphan workers).
4. **Phase 11.4 — Premium desktop UI/UX & official brand integration (complete, `8c2bc0e`):** Collapsible sidebar (`Projects`, `Memory`, `Checkpoints`, `Agents`, `Discover`, `Settings`), strictly read-only RPC integration (`projects.list`, `memory.list`, `checkpoint.list`, `discover.offline`), Light/Dark/System themes, English/Turkish localization, owner-approved OwlogBrain owl-brain logo (`desktop/src/assets/brand/owlogbrain-original.png`) & `.icns`/`.ico`/PNG desktop icons, Vitest + `axe-core` WCAG tests (`2/2`), and native macOS screenshot verification.
5. **Phase 11.4.1 — Google Antigravity & Gemini CLI first-class integration (complete, `b208c12`):** Non-executing Antigravity detection (`~/.gemini/bin/agy`, `PATH`, macOS `.app`, `agy.version.json` `1.6.3`) and Gemini CLI detection (`PATH`, absent locally), deduplicated `AGENTS.md` reuse + opt-in `GEMINI.md` (`--agent gemini` / `--include-gemini`) with shared-reader disclosure, multi-owner shared `.agents/skills` safety (including cross-owner rollback protection) + `.gemini/skills`, read-only MCP inspection/diff with credential redaction, verified Antigravity `.agents/hooks.json` strict protojson lifecycle hooks (Gemini CLI hooks kept manual-resume until binary is locally verified), updated Desktop `Agents` view, and **live macOS Antigravity CLI (`agy 1.6.3`) fresh-session verification** (`SessionStart` injection, confirmed memory & checkpoint recovery, and independent `mechanical.json` proof). Live verification for Gemini CLI, Antigravity IDE extensions, and Windows remains pending.
6. **Phase 11.5.1 — Secure desktop write foundation & project enrollment (complete, `714019f`):** Rust-owned short-lived single-use approval tokens (`desktop/src-tauri/src/approval.rs`, 120s TTL, engine-restart invalidation, serialized mutation lock, exact action/path/id/params/preview-digest binding), opt-in `--allow-approved-writes` worker mode preserving default read-only `owlog.rpc`, typed `project.enroll.preview` / `project.enroll.apply` RPC with stale-preview (`-32017`) filesystem revalidation, native OS folder picker (`rfd =0.18.0`, keeping `capabilities/default.json` at `core:default`), accessible EN/TR Light/Dark enrollment dialog (`EnrollmentDialog.tsx`), duplicate Git origin & custom memory-home preservation, and narrowly scoped `open_registered_project_folder` command.
7. **Phase 11.5.2 — Desktop memory & checkpoint management (complete, `af8303e`):** Extended the Rust approval engine (`params_digest`) and typed RPC (`memory.save.preview`, `memory.save.apply`, `checkpoint.save.preview`, `checkpoint.save.apply`, `checkpoint.get`, enhanced `memory.list` with previous-version history) for terminal-free project/global memory creation, non-destructive supersede updates with explicit observation confirmation, secret refusal, semantic checkpoint creation, historical checkpoint inspection, and targeted host resume/handoff.
8. **Phase 11.5.3 — Desktop AI assistant integration & hook management (complete, `eaa35c0`):** Two-phase preview/apply/rollback/remove for project-local `AGENTS.md`, `CLAUDE.md`, `GEMINI.md` with shared-reader impact warnings, plus project-local lifecycle hook management (Codex, Claude, Grok, Google Antigravity).
9. **Phase 11.5.4 — Unified desktop discovery, online consent, MCP & repo inspection (complete, `305dae8`):** Offline-first unified discovery, explicit per-search online consent, active mid-flight cancellation, read-only MCP registry inspection/diff, and GitHub repository inspection/comparison.
10. **Phase 11.5.5 — Desktop secure skill lifecycle & cancellation hardening (complete, `8b48765`):** Online-consented pinned quarantine, static security & inert text inspection, separate explicit per-assistant install approval, shared `.agents/skills` co-ownership & single-owner detach, SHA-256 verification, exact rollback, safe removal, synchronized cancellation target guard preventing PID reuse, exclusive home locking and POSIX `SIGTERM` deferral during atomic quarantine commit, and `BaseException` partial-staging cleanup.
11. **Phase 11.6 — Cross-platform desktop validation, Windows `x64` packaging & signing (in progress):**
    - **11.6.1 & 11.6.2 (Closed on macOS `arm64`):** Owner-verified native UI tests 1–5 + disk checks, automated bundled-worker integration tests for 6–14, mocked online discovery (`3/3`), native process lifecycle checks (`0` ports, `0` orphan workers), Vitest + `axe-core` (`7/7`), rebuilt `OwlogBrain.app` (`95.98 MiB`), and fixed Turkish localization, dialog scrolling, latest-saved vs. freshness semantics, and Antigravity `v1.6.3` version accuracy ([report & Windows handoff](architecture/2026-12-24-phase-11.6.1-11.6.2-macos-validation-and-windows-handoff.md)). Live GUI clicking of Tests 6–12 remains an optional owner spot-check.
    - **11.6.3 (Closed on Windows 11 `x64`, `4d43a0e`):** Verified pinned `win32-x64` CPython `3.13.18` staging (`verified: True`), Windows `\\?\` resource/launcher path normalization, per-user NSIS (`18.22 MiB`) and MSI (`26.69 MiB`) packaging (`tauri.windows.conf.json`), `12/12` Cargo tests with native Win32 zero-orphan assertions, `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` + `CREATE_NO_WINDOW` (`0` ports, `0` orphans), isolated NTFS/security/RPC validation, and owner visual review (app launch & project display, EN/TR switching, Light/Dark themes, and native folder picker; actual enrollment confirmation not repeated manually). [Windows validation report](architecture/2026-12-24-phase-11.6.3-windows-validation.md)
    - **11.6.4 & 11.6.4.1 (Closed on Windows 11 `x64`):** Lazy-loaded 5 inactive views & 6 dialogs (`-34.9%` initial JS to `328.7 KiB`), replaced `512×512` UI mark with `128×128` (`-91.9%`), deferred `Settings` diagnostics snapshot with `ViewErrorBoundary` & loading state, added parallel Rust worker warm-up with shutdown race guard (`14/14` Cargo tests, `8/8` Vitest/`axe-core`), audited `wry` defaults and restricted Windows `additionalBrowserArgs` strictly to `--disable-gpu` (keeping SmartScreen, sandboxing, and isolation intact; verified live), added unfocused Windows `ICoreWebView2_19::SetMemoryUsageTargetLevel(LOW)`, improved long path `<wbr>` wrapping, and localized the native folder picker title (`"Proje klasörü seçin"` / `"Choose a project folder"`). Measured results: idle Private Memory `211.8–214.6 MiB` → `132.7–133.2 MiB` (`< 150 MiB` met; Working Set `374.9–384.9 MiB`, `0 ms` idle CPU), warm Ready UI `1,575–1,593 ms` (`< 2s` met), NSIS `18.03 MiB` / MSI `26.51 MiB`, and owner visual approval of path wrapping, Turkish folder picker, and navigation smoothness. Remaining limitations: cold Ready UI (`2,858 ms`) exceeds 2 s, WebView2 imposes a `~106–107 MiB` Private (`~315–324 MiB` WS) practical floor, and macOS compile/runtime verification of 11.6.4 changes remains pending the next Mac pull. [Performance & security report](architecture/2026-12-24-phase-11.6.4-desktop-performance.md)
    - **11.6.5+:** macOS/Windows code signing & notarization.

## Phase 11.7 — Cross-Device Cloud Synchronization (Planned v1.0 Feature — Not Implemented Yet)

Owner-approved v1.0 feature providing **provider-neutral, local-first, end-to-end encrypted cross-device synchronization** over user-selected synchronized folders (such as Google Drive for desktop, OneDrive, Dropbox, or any other folder-sync transport).

- **Target validation setup:** Apple Silicon macOS (MacBook Air M3) ↔ Windows 11 desktop. **Google Drive for desktop** is the first physical cross-device validation provider; the architecture remains provider-neutral for OneDrive, Dropbox, and other synchronized folders.
- **Status:** Roadmap planned only. **Not implemented yet.** No cryptographic dependencies have been added, and no cloud folder or Google Drive has been accessed. Synchronization will remain **disabled by default** and strictly opt-in.

### Architecture & Security Requirements

- **Local-first & zero mandatory cloud service:** Local-first operation with no mandatory hosted backend and no mandatory paid API.
- **Untrusted transport model:** Cloud storage is treated as an untrusted transport. OwlogBrain will **never** assume synchronized folders provide distributed locking, atomic multi-file transactions, or immediate delivery.
- **Strict exclusions (never synchronized):**
  - No direct synchronization of SQLite databases (`index.sqlite`, `global.sqlite`).
  - No synchronization of lock files (`.lock`).
  - No synchronization of machine-specific local paths.
  - No synchronization of credentials or secrets.
  - No synchronization of executable hooks.
  - No synchronization of installed skill files.
- **Portable identity & pairing:** Portable project identity independent of local filesystem paths, with explicit project pairing across devices.
- **Cryptography & device trust:** Encrypted synchronization payloads with authenticated encryption and integrity verification, secure local key storage (OS keychain / credential store), and explicit device enrollment and recovery.
- **Reliability & conflict semantics:** Offline operation, idempotent imports, concurrent edit conflict detection, explicit deletion and supersession semantics, protection against replay and partial uploads, **no silent overwriting of confirmed memory**, per-device SQLite FTS5 index rebuilding from canonical Markdown, and explicit opt-in with transparent sync status.

### Proposed Phase 11.7 Subphases

| Subphase | Scope |
| --- | --- |
| **11.7.1** | Sync architecture and threat model |
| **11.7.2** | Encryption and device identity |
| **11.7.3** | Portable project identity and pairing |
| **11.7.4** | Sync engine and offline recovery |
| **11.7.5** | Conflict resolution and integrity |
| **11.7.6** | Desktop sync settings and UX |
| **11.7.7** | Physical macOS/Windows sync validation (first provider: Google Drive for desktop) |

## Later — More agent adapters

Windsurf, OpenCode, Copilot, and Cursor, each after that CLI is actually installed and its instruction file is verified. Grok's project `AGENTS.md` and `CLAUDE.md` path is covered in Phase 2; Google Antigravity and Gemini CLI are covered in Phase 11.4.1 (with Gemini CLI automatic hooks deferred until a local `gemini` CLI installation is verified live). Codex Desktop is installed on this machine as ChatGPT.app (`com.openai.codex`); Phase 3 detects that bundle and does not launch it. Claude Desktop's `/Applications/Claude.app` bundle was not present. Seatbelt remains an experiment with a negative test (`~/.ssh` must not be readable), never a standing claim.

## Not scheduled

| Item | Why it waits |
| --- | --- |
| Linux-specific installers / release gating | Linux compatibility is desirable (best-effort), not a mandatory release requirement |
| Mem0, Graphiti, Cognee, Hindsight, Neo4j, Qdrant | Heavier than the job Phase 1 is testing |
| Vendoring Basic Memory | AGPL-3.0, wide MCP surface, auto-update |
| Unattended skill or MCP install | Phase 5 still requires a digest-specific approval. MCP install is not built |
| Direct sync of `~/.owlog` (live SQLite) through iCloud, Dropbox, or OneDrive | Known way to corrupt live SQLite files; cross-device sync will instead use encrypted, SQLite-free sync payloads in Phase 11.7 |
| Rewriting provider prompts or claiming plan-percentage savings | Owlog does not see those ledgers |

## Next action

Verify Phase 11.6.4/11.6.4.1 changes on macOS on the next Mac pull, proceed with real-world Windows desktop pilot usage, and then continue to platform signing/notarization (Phase 11.6.5+) and **Phase 11.7.1 — Sync architecture and threat model**.
