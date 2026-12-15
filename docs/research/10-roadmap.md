# 10 — Phased roadmap

Research date: 2026-12-05. The validated plan is [../ROADMAP.md](../ROADMAP.md). Where this note lists `supersede` and `reindex` as Phase 1 commands, or tells the MVP to install an `owlog-recall` skill, the roadmap and the Phase 1 spec win: four commands, `status --rebuild`, and no skill install. The phase numbers in this note are research labels. Implementation Phase 6 is automatic checkpoints. Implementation Phase 7 is the MCP dry-run.

Estimates are planning judgments for one engineer who already knows Python. They are not measurements. "Small" means a few days, "medium" means one to two weeks, "large" means several weeks. No phase requires Docker, a paid API, or a desktop UI.

The command-line tool is the product until a benchmark says otherwise.

## Phase 0 — Templates only

**Objective.** Give the user the benefit of architecture A while the CLI does not exist: a short shared instruction file and a memory folder convention.

**Deliverables.** A documented `AGENTS.md` template and a `CLAUDE.md` that imports it. A directory layout matching [03-memory-architecture.md](03-memory-architecture.md). No code required beyond Markdown.

**Dependencies.** None.

**Acceptance.** A person can follow the template without installing Owlog.

**Tests.** Read-through review.

**Security.** The template tells agents not to store secrets in the memory folder.

**Risks.** Manual copies drift. That is why phase 1 exists.

**Complexity.** Small.

## Phase 1 — Memory CLI MVP

**Objective.** Persist and retrieve scoped memory locally, with a size cap, and generate the agent stub from the store.

**Deliverables.**

- `owlog init`, `remember`, `recall`, `supersede`, `status`, `reindex`
- Markdown files plus SQLite FTS5
- Private git repo for `~/.owlog`
- Stub generator for `AGENTS.md` and a `CLAUDE.md` import
- Audit log
- `owlog-recall` skill text, first-party, symlink instructions

**Dependencies.** Python 3.11+.

**Acceptance.**

- A record written in a project is invisible to a second project's `recall`.
- A global preference is visible to both.
- `trust: untrusted` is omitted by default.
- Rebuilding the index from Markdown does not change recall results.
- The stub fails `status` when it exceeds the budget.
- Deleting the SQLite file and running `reindex` restores search.

**Tests.** `unittest` for scope isolation, dedup hash, supersede, budget cutoff, and secret-pattern warning. A manual run that opens the Markdown in a text editor.

**Security.** Path confinement. No network. Agent callers cannot set `confirmed` or `global`. See [07-security.md](07-security.md).

**Risks.** FTS5 query syntax surprises. Tokenizer for the budget is only an estimate. iCloud sync of `~/.owlog` could corrupt SQLite; docs must say to exclude the folder.

**Complexity.** Medium.

**Gate.** This phase is the MVP. Stop here if the user only wanted notes.

## Phase 2 — Benchmark harness

**Objective.** Make "it helps" a repeatable file, before adding discovery.

**Deliverables.** Fixture repo, task runner notes, result JSON template from [09-benchmarking.md](09-benchmarking.md), retrieval hit@budget test with 50 records.

**Dependencies.** Phase 1. At least one installed agent the user already has. The harness must skip agents that are not installed.

**Acceptance.** A baseline arm and an Owlog arm can be executed on T3 and T5, and the result file marks unobservable token fields instead of inventing them. The labeled recall test prints a score.

**Tests.** The recall test is the automated part. Agent runs are manual or scripted per agent and are allowed to be flaky; the report must show the range.

**Security.** Fixture contains no secrets. Transcripts are not committed blindly.

**Risks.** Agent CLIs change their non-interactive flags. The harness should shell out to a command the user supplies rather than hard-coding every vendor.

**Complexity.** Medium.

**Gate.** If T6 (switch agents using a checkpoint) cannot be demonstrated manually, do not build more memory machinery. Fix the checkpoint format.

## Phase 3 — Project analyzer and skill reports

**Objective.** Produce a ranked, non-installing skill report from a repo's manifests.

**Dependencies.** Phase 1. Optional Node 22.20+ and `gh` for live search. Without them, the command still profiles the repo and says search was skipped.

**Deliverables.** `owlog skills suggest`, lexical overlap against the local library, quarantine *inspect* for one chosen candidate, library index of pinned SHAs.

**Acceptance.** On a fixture, the command clones nothing by default. Inspect clones one SHA into quarantine and does not symlink it. A Markdown-only allowlisted skill can be promoted only when the low-risk flag is on; with the flag off, promotion requires a TTY confirmation.

**Tests.** Manifest fixtures (npm, Python). A hostile skill fixture with `scripts/postinstall` and an SSH-key phrase is ranked as high risk and cannot take the auto path.

**Security.** The whole of the skill policy in the security doc.

**Risks.** `npx skills` output format changes. Parse defensively and keep the raw output in the report.

**Complexity.** Medium.

## Phase 4 — MCP dry-run and first-party server

**Objective.** Render client configs without writing them, then add Owlog's own four-tool server only if shell recall is too awkward in the phase 2 transcripts.

**Dependencies.** Phase 2 gate. Python MCP SDK only if the server is built.

**Deliverables.** `owlog mcp suggest` using the official registry API (read-only), `owlog mcp diff` for local config files, optional `owlog.mcp` with `recall`, `remember`, `supersede`, `status`.

**Acceptance.** Suggest does not start a server process. Diff does not write. If the server is built, an agent can recall a record through it, and a tool-originated remember lands as `inferred` or `untrusted`.

**Tests.** Config golden files for Codex TOML, Cursor JSON, and one other client. MCP tool tests in-process.

**Security.** No third-party server auto-enable. Pins and backups as in the MCP doc. Scanner optional.

**Risks.** Registry schema changes. Pin the API version (`v0.1`) and store raw responses.

**Complexity.** Medium if dry-run only. Large if every client writer ships in one step. Ship Codex, Claude Code, and Cursor first.

## Phase 5 — Optional semantic recall

**Objective.** Add sqlite-vec and an on-demand embedding command only if the phase 2 paraphrase set misses.

**Dependencies.** A failing lexical test that paraphrases actually cause. User-installed Ollama or a later MLX path.

**Deliverables.** A second index, a flag on `recall`, measurements of RSS while the embedder runs.

**Acceptance.** Hit rate on the paraphrase set improves at the same token budget, and peak RSS is recorded. If it does not improve, the flag stays off and the dependency is not required.

**Tests.** The paraphrase set. A test that `recall` works with the embedder uninstalled.

**Security.** Embedding text is local. Do not send the vault to a hosted embedding API in the default command.

**Risks.** sqlite-vec is pre-1.0. Isolate the extension so a break does not block FTS5.

**Complexity.** Medium.

## Phase 6 — Hardening and more adapters

**Objective.** Windsurf, Gemini CLI, OpenCode, Copilot, and Grok renderers. Seatbelt profile experiment for *test runs* of third-party servers.

**Dependencies.** Phases 3 and 4. Confirmation of each path on the installed app.

**Acceptance.** `owlog mcp status` reports drift without overwriting it. A sandbox test, if attempted, documents whether `~/.ssh` was readable. If the test cannot be made reliable, status says confinement is none.

**Complexity.** Medium, spread out. Each adapter is small; the verification is the cost.

## Explicitly postponed

| Feature | Until |
| --- | --- |
| Desktop or menu-bar app | A CLI workflow is used for several real Owlog Labs repos and the benchmark shows a repeated annoyance a GUI would remove |
| Knowledge graph, Mem0, Graphiti, Cognee as the store | FTS5 and, if built, vectors fail a labeled test they should pass |
| MCP gateway / dynamic proxy | A measured client still inlines large schemas after tool search is enabled |
| LLMLingua or any prompt rewriter | Owlog owns the prompt, which means an API-backed open agent, and a fixture shows quality holds |
| Automatic transcript import from Claude or Codex | The on-disk format is documented by the vendor or pinned per version, and the user opts in |
| Multi-machine sync | Private git remote instructions are enough for a long time |
| Obsidian plugin | Never, unless a vault view requires data Obsidian cannot read, which would mean Owlog left plain Markdown |
| Skill generation that calls a cloud model | A local draft from repo files is not enough and the user accepts the token cost |
| Model routing | A benchmark separates model choice from Owlog's effect |
| Always-on daemon | A concrete task needs sub-second watches. None does today |
| Indexing entire codebases | A repo-map experiment on the fixture beats "read the files", without a large index |

## First 10 implementation tasks

These match the executive summary and are the only tasks to start after approval.

| # | Task | Phase | Done when |
| --- | --- | --- | --- |
| 1 | Write the threat model into the repo as a short `SECURITY.md` derived from the security research, and create the directory layout | 0–1 | A reviewer can point at scopes and trust rules |
| 2 | Lock the Markdown schema and an example record | 1 | Example round-trips through the parser |
| 3 | Implement init, remember, recall, status on stdlib SQLite FTS5 | 1 | Scope tests pass |
| 4 | Enforce the recall budget and log sizes | 1 | Over-budget output is cut on record boundaries |
| 5 | Generate the `AGENTS.md` / `CLAUDE.md` stub from `always` records | 1 | Status fails on an oversized stub |
| 6 | Add the labeled recall test and the result JSON template | 2 | Score prints; token fields can be `unobservable` |
| 7 | Implement the manifest analyzer offline | 3 | Fixtures for npm and Python produce a profile with no network |
| 8 | Implement `skills suggest` as a report, default no clone | 3 | Hostile fixture cannot auto-install |
| 9 | Implement MCP render as a diff, default no write | 4 | Golden file for at least Codex and Claude |
| 10 | Implement quarantine promotion: pin SHA, hash files, backup config, rollback command | 3–4 | A promoted skill and a config edit can both be reverted |

Tasks 8–10 stay report-and-pin even if live registry calls are postponed. The memory CLI does not wait on them.

## Skills to use when implementation starts

Review, do not blindly install:

- the Agent Skills spec and any skill-authoring example in https://github.com/anthropics/skills
- the MCP Python SDK docs when phase 4 starts
- a security-review checklist skill only after phase 3's own quarantine exists

The first skill Owlog should write, not download, is `owlog-recall`.

## Approval needed to leave this roadmap

Implementation of phase 1 is the next decision. Phases 5 and 6 should not be pre-approved. They depend on the benchmark gate.
