# 12 — Research validation

Validation date: 2026-12-05. This pass re-checked the claims that Phase 1 would rely on. It did not re-count every GitHub star figure from [01-existing-solutions.md](01-existing-solutions.md). The GitHub REST API returned HTTP 403 (rate limit) for new metadata calls. Commit IDs below come from `git ls-remote` against the public repositories, which does not download the trees.

Nothing was installed. No agent configuration file was opened, because `~/.codex/config.toml`, `~/.claude.json`, and `~/.grok/config.toml` exist and may hold credentials. Only their presence and sizes were recorded, in [(excluded local machine audit)]((excluded local machine audit)).

## Verdict

The lightweight local CLI direction still holds. Python's standard-library `sqlite3` on this machine creates an FTS5 table and runs `bm25()`. That part of the proposal is now a measured fact, not an assumption.

Several claims needed correction. The corrections do not change the architecture. They change which external tools Phase 1 is allowed to call.

## Corrections

| Earlier claim | What this pass found | Status |
| --- | --- | --- |
| `npx skills find`, `add`, `list`, and `check` are the skills CLI | README at `vercel-labs/skills` commit `71e158fd4abf3aa2f1c9d51d06e83d74a1cfa862` also documents `install`, `sync`, `use`, `update`, `remove`, and `init`. The CLI was not executed | Verified from the README, not from a local run |
| Node.js 22.20+ is required for that CLI | This machine has Node v25.6.1 and npm 11.9.0, so the documented floor is met | Verified locally |
| `gh skill` is available as a second installer | GitHub's Copilot skill doc still tells readers to use `gh skill` (https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills). `command -v gh` finds nothing here | Documented upstream. **Not installed.** Not a Phase 1 dependency |
| `openai/skills` is the current OpenAI catalog | README at commit `49f948faa9258a0c61caceaf225e179651397431` says the repository is **deprecated** and points to https://github.com/openai/plugins (HEAD `981b02c0c44058b595f3b4180002c3ae3c806d40`) and to https://developers.openai.com/codex/plugins/build | **Corrected.** Do not install from the deprecated repo as if it were current |
| Basic Memory's storage was only known from secondary write-ups | Default-branch README, with HEAD `3a7b15366e66a7ded73f0705b28b17293a3ae65a`, states local Markdown, SQLite by default, optional Postgres, optional semantic search, Python 3.12+, install via `uv`, AGPL-3.0, and no Docker for the SQLite path | **Upgraded to verified.** Still do not vendor it |
| Official MCP registry is the discovery API | `GET https://registry.modelcontextprotocol.io/v0.1/servers?limit=1` returned JSON with `servers` and `metadata.nextCursor` | **Verified live.** `metadata.count` was `1` on a `limit=1` request, so it is not a global population total. Third-party census numbers stay unused |
| `node:sqlite` might be a reason to pick Node | On Node v25.6.1, `require("node:sqlite")` succeeds and prints `ExperimentalWarning: SQLite is an experimental feature` | **Verified.** Node is a poor primary store on this interpreter |
| Star counts and licenses from the morning API snapshot | Not re-fetched. Treat them as that snapshot. Root `LICENSE` for `anthropics/skills` returned HTTP 404 at commit `c82f95bc9d46711013adb11f692bcd915f559ce0`. `skills/skill-creator/LICENSE.txt` at that commit is Apache-2.0 | Partial. Per-skill licenses must be read. A missing root license is not "no license" and not "Apache for the whole repo" |

## Claims that stayed valid

| Claim | Evidence this pass |
| --- | --- |
| Agent Skills are a `SKILL.md` plus optional `scripts/`, `references/`, and `assets/` | Spec repo still resolves. HEAD `83021e2be457a9b6679148719c1f6074f0ad975e`. License file at that commit starts with the Apache License 2.0 header. The normative text remains https://agentskills.io/specification |
| `AGENTS.md` is the shared always-on briefing | https://agents.md/ was the cited primary page in Phase 0.1. This pass did not find a contradicting official page. Not re-rendered in full |
| Codex reads `~/.codex/config.toml` and project config for MCP | OpenAI's MCP doc was fetched in Phase 0.1. Local file exists (4,922 bytes). Contents were not read |
| Claude Code loads `CLAUDE.md` and can import files | Official memory doc was fetched in Phase 0.1. Claude Code 2.1.121 is installed. No project `CLAUDE.md` was created |
| SQLite FTS5 is the right v1 index | Python 3.14.6 linked to SQLite 3.53.4 created `fts5` and returned a `bm25()` row in memory. System `sqlite3` is 3.51.0 |
| Obsidian is optional | No Obsidian install was performed. The memory design does not call it |
| Docker is not required and is not installed | `command -v docker` is empty |
| Subscription token ledgers are not something Owlog can assume | No new vendor API for Claude Code 2.1.121 or Codex CLI 0.174.0 appeared in this pass. Metrics stay "unobservable" unless a command prints them |
| Prompt caching is not a subscription-cap reduction | Unchanged. No local measurement exists yet |

## `npx skills` — verified versus not run

Verified from the README at commit `71e158fd4abf3aa2f1c9d51d06e83d74a1cfa862`:

- License file is MIT, copyright 2026 Vercel, Inc.
- Search: `npx skills find [query]`
- Install into the current project: `npx skills add <owner/repo>`
- One skill, one agent: `npx skills add <owner/repo> --skill <name> -a <agent>`
- Global install flag: `-g`
- Also documented: `install`, `sync`, `list`, `use`, `check`, `update`, `remove`, `init`
- `skills use <source>@<skill>` is documented as use without installing
- `skills-lock.json` version 2 stores a `computedHash` and, for git sources, the `commit`. `skills install` fetches that commit rather than a floating branch. `skills update` moves the commit forward
- Telemetry is on by default. `DISABLE_TELEMETRY=1` or `DO_NOT_TRACK=1` disables telemetry and the README's security-audit requests
- Agent paths are listed in `docs/agents.md` of that repo

Not verified, because the CLI was not run:

- The live search index behind `skills find`
- Whether this npm version matches that git commit
- Exit codes and the exact JSON shape of search results

The already-installed skill `find-skills` at `~/.agents/skills/find-skills/SKILL.md` tells an agent to run `npx skills add <owner/repo@skill> -g -y`, which skips confirmation. That instruction is in the installed file. It is not a reason to treat non-interactive install as Owlog's policy.

## `gh skill`

Verified: the Copilot skill document linked above names `gh skill` for search, install, update, and publish.

Not available: `gh` is absent, and no `copilot` binary was on `PATH`. Phase 1 must not shell out to either.

## Basic Memory

Verified from the project README retrieved during this pass:

- Local files are Markdown. The default index is SQLite. Postgres is optional. Docker is for the Postgres test path, not for the default app.
- MCP surface is large: `bm_write`, `bm_read`, `bm_edit`, `bm_move`, `bm_delete`, `bm_search`, `bm_list`, `bm_find`, `bm_context`, project tools, and schema tools. That is the opposite of a four-tool memory server.
- Semantic search uses FastEmbed and can download a model. Reranking is off until configured.
- Documented clients include Claude Desktop, Claude Code, Codex, Cursor, VS Code, and ChatGPT custom GPT actions. ChatGPT support is `search` and `fetch` over HTTPS, not a local memory export.
- Obsidian is a viewer of the same folder.
- Auto-update defaults on for `uv tool` and Homebrew. Telemetry defaults on unless `BASIC_MEMORY_NO_PROMOS=1`.
- License badge and closing section say AGPL-3.0.
- Local install command is `uv tool install basic-memory`. `uv` is not installed here.

Still not done: a line-by-line security review. The "do not vendor" decision stands, and it is stronger now that auto-update and a wide tool list are confirmed.

## Coding agents on this machine

| Agent | This machine | Integration claim |
| --- | --- | --- |
| Claude Code | Installed, version 2.1.121 | File and MCP integration from Phase 0.1 docs still the plan. User config file exists and was not read |
| Codex CLI | Installed, `codex-cli 0.174.0` | `~/.codex/config.toml` exists. `~/.codex/AGENTS.md` is absent. Bundled skills exist under `~/.codex/skills/.system/` |
| Cursor, Windsurf, Gemini CLI, OpenCode | No CLI on `PATH` | Docs from Phase 0.1 are not withdrawn. Adapters for them are not testable here until the user installs them |
| Grok | This session is Grok. `~/.grok/config.toml` exists (348 bytes) and was not read. `~/.grok/skills` is absent | Do not write that config during planning |
| ChatGPT consumer memory | No local API found in Phase 0.1 or here | Remains out of scope |
| Ollama | Absent | Cannot be a Phase 1 dependency |

## Token measurement

No tool on this machine was found that reports Claude Code or Codex input, output, cached, and reasoning tokens to a local file with a stable schema. Phase 0.1's rule stands: those fields are `unobservable` unless a specific command prints them and the benchmark records the command.

Owlog-controlled sizes (stub bytes, recall bytes, `chars/4` estimates) are measurable. They are estimates when labeled as tokens. They are not subscription usage.

## What was not re-audited

Mem0, Graphiti, Letta, Cognee, Hindsight, LanceDB, Qdrant, and LLMLingua were not re-cloned. Their Phase 0.1 "do not use as the core" calls are unchanged because this pass found no new reason to take on those servers. Star counts for them were not refreshed.

## Changes applied to older notes

- [00-executive-summary.md](00-executive-summary.md) points here.
- [01-existing-solutions.md](01-existing-solutions.md) now records the Basic Memory README facts and the `openai/skills` deprecation.
- [05-skill-discovery.md](05-skill-discovery.md) now records the skills CLI commit, telemetry, the local Node version, and the missing `gh` binary.
