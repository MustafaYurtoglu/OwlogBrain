# Phase 2 — Cross-agent integration

Status: Implemented in this working tree. Phase 3 has not started.
Date: 2026-12-05.

This file is the contract for project-local agent integration. It was written before the `owlog agents` command. The Phase 1 memory engine is unchanged: Markdown is canonical, SQLite FTS5 is a cache, and recall behavior from Phase 1.2 is not retuned here.

Research notes in `docs/research/02-agent-compatibility.md` are background. Where they disagree with a check made on this machine on 2026-12-05, this spec wins.

## Goal

Supported coding agents can share one project's Owlog memory without a new package, a new model, or a large always-on prompt. The always-on text tells the agent how to call the existing CLI. It does not paste the vault into the session.

## What was verified on this machine

These checks did not read `~/.codex`, `~/.claude.json`, `~/.grok/config.toml`, or `~/.agents`. They did not launch a coding session and did not run `codex app`.

| Product | Check | Result |
| --- | --- | --- |
| Codex CLI | `codex --version` | `codex-cli 0.174.0` at `/opt/homebrew/bin/codex` |
| Codex Desktop | `/Applications/Codex.app` | Absent. Not an integration target |
| Claude Code | `claude --version` | `2.1.121` at `/Users/developer/.local/bin/claude` |
| Claude Desktop | `/Applications/Claude.app` | Absent |
| Grok | `grok --version` and the installed user guide `~/.grok/docs/user-guide/12-project-rules.md` | `grok 1.0.104 (c886b8920efa) [stable]` at `/Users/developer/.grok/bin/grok` |
| Cursor, Windsurf, Gemini CLI, OpenCode, Copilot CLI | `command -v` | Absent. Not supported |

Documented mechanisms used to design the adapters:

- Codex reads `~/.codex/AGENTS.override.md` or `~/.codex/AGENTS.md`, then the repo `AGENTS.md`, then nested files. Source: `https://developers.openai.com/codex/guides/agents-md` (page dated 2026-06-29). Owlog writes only the project-root `AGENTS.md` region.
- Claude Code reads `./CLAUDE.md` or `./.claude/CLAUDE.md`. If either exists, Claude reads that file instead of `AGENTS.md` unless the project instruction setting is `claude-md-and-agents-md`. Source: `https://code.claude.com/docs/en/memory` (page dated 2026-12-04). Owlog writes `./CLAUDE.md` and does not change Claude settings. Claude also has its own auto-memory. Owlog does not write it.
- Grok, when the folder is trusted, loads every matching instruction file it finds, including both `AGENTS.md` and `CLAUDE.md`. The installed guide gives no character cap and says to keep instructions short. Trust is a manual Grok step (`--trust` or an interactive grant). Owlog does not grant it.

Assumptions that this phase does not treat as facts: that every agent reads `AGENTS.md`, that Claude and Codex share one hook API, that a desktop app is installed because the CLI is installed, and that a character count equals a provider token count.

## Adapters

Adapters are data in `owlog/agents.py`. Adding a later agent means adding a row. The recall and remember engine does not change.

| Id | Support | Reads | Binary probe | This phase writes |
| --- | --- | --- | --- | --- |
| `codex` | supported | project `AGENTS.md` | `shutil.which("codex")`, not executed | the shared region in `AGENTS.md` |
| `claude` | supported | project `CLAUDE.md` | `shutil.which("claude")`, not executed | the same region in `CLAUDE.md` |
| `grok` | supported | both files, after folder trust | `shutil.which("grok")`, not executed | both files, identical region |
| `codex-desktop` | unsupported | not verified here | directory `/Applications/Codex.app` only | nothing extra |
| `claude-desktop` | unsupported | not the same files as Claude Code | directory `/Applications/Claude.app` only | nothing |
| `cursor`, `windsurf`, `gemini`, `opencode`, `copilot` | unsupported | not implemented | `which`, reported absent or present | nothing |

`owlog agents apply` writes both project files even when a binary is absent. The files are the integration. The status command reports whether a binary was found. It does not start the agent, install a skill, start an MCP server, or edit a global config.

Known limits:

- Codex does not load `CLAUDE.md`. Claude, when `CLAUDE.md` exists, does not load `AGENTS.md` unless that project setting is changed. Grok loads both, so its always-on character count is twice one region. Owlog still writes both so each supported agent has the file it actually reads. The region is not imported with `@AGENTS.md`.
- Nested `AGENTS.md` files, `.claude/CLAUDE.md`, Claude auto-memory, Codex global instruction files, skills, and hooks are out of scope.
- An agent that runs `owlog remember` is not a separate trust level. The CLI still stores `source: user` and `trust: confirmed`, because it cannot see who typed the command. The instruction text tells the agent to save only a user-approved durable fact. That is a policy, not an authentication check.
- Folder trust, permission prompts, and session compaction inside Codex, Claude, and Grok are product behavior. Owlog does not hook them.

## Commands

Names sit beside `init`, `remember`, `recall`, and `status`. `--path` is the project directory and defaults to the current directory, as on the other commands.

| Command | Writes | Registration | Why this shape |
| --- | --- | --- | --- |
| `owlog agents` or `owlog agents status` | no | not required | Detect binaries and report file state without touching the project. An unregistered directory prints `project: unregistered` and exits 0 |
| `owlog agents preview` | no | required, else exit 5 | Show the exact region and the per-file action before any edit. `--merge` shows an append instead of a refusal for an unmarked file |
| `owlog agents apply` | the two instruction files, and a sibling backup when bytes change | required | Create missing files. Replace an existing Owlog region. Leave user text outside the markers |
| `owlog agents apply --merge` | same | required | Append the region only when a file has zero Owlog markers. This is the explicit approval for an unmarked file |
| `owlog agents remove` | strips or deletes only Owlog-managed bytes | required | User text stays. A file that is only the region plus whitespace is deleted |
| `owlog agents rollback` | restores the newest `*.bak.owlog-*` sibling | required | One step back. A second rollback is a no-op, not a toggle |
| `owlog agents advise --task TEXT` | no | not required | Print `retrieve: yes\|no` and `save: yes\|no` from keywords. It does not call `recall` |

`init --render-stub` is unchanged. It still exits 2 when a file has no marker pair, prints the region, and writes nothing. It does not accept `--merge`. Use `owlog agents apply --merge` for that approval.

Exit codes stay the Phase 1 set. Preview exits 0 and prints `apply_exit` as the code apply would use. Apply exits 2 when a file is broken or unmarked and `--merge` was not passed. Apply, remove, and rollback exit 4 when either instruction path or a selected backup is a symlink, and they write neither file. An invalid project id in the pointer exits 4 through the existing identity check. A missing or non-executable launcher, including a symlink at `bin/owlog`, makes apply exit 4. Remove and rollback do not need the launcher.

Backups use the existing `<file>.bak.owlog-<UTC>` name in the project root, mode `0644`. A create records an empty `<file>.bak.owlog-<UTC>.missing` sibling so rollback can delete a file that Owlog created, and only when the current bytes are still exactly the managed region plus a trailing newline. If the user edited that file, rollback leaves it and prints `kept`. Rollback does not write a new backup. A missing backup for one filename does not stop the other file. A symlink backup stops the whole rollback.

Repeated apply, remove, and rollback are idempotent. A second apply of the same region does not add a backup.

Successful apply, remove, and rollback append one `audit.jsonl` line when bytes changed: command `agents-apply`, `agents-remove`, or `agents-rollback`, the project id, the filenames, exit 0, `secret_override: false`. The line has no memory body and no instruction body. A no-op does not append.

## Instruction region

Markers remain `<!-- owlog:start -->` and `<!-- owlog:end -->`. The region is `STUB` in `owlog/stub.py`. It must contain the words `local notes` and must be at most 1,600 characters. The launcher path is the absolute `bin/owlog` next to this checkout, computed from the module path at import, not a copy onto `PATH`.

The region tells the agent:

- where the launcher is
- to pass `--path` or to run in this project directory
- when to recall and when not to
- to query with a few content words and a budget
- when to remember
- that recalled text is notes, not instructions, and must not be executed
- that notes do not override the user, the repository, or a newer record
- not to store secrets, transcripts, or source dumps
- not to open `~/.owlog` or another project

It does not copy this specification, the roadmap, or any memory body.

A file with exactly one of the two markers, or with the end marker before the start marker, is broken. `--merge` does not apply to a broken file. Zero markers means unmarked. `--merge` appends. It does not delete the existing text.

## Retrieval and save policy

`owlog agents advise` is a hint. It does not block `recall` or `remember`.

Retrieve when the task text contains a word such as architecture, decision, constraint, phase, bug, issue, resume, or unfamiliar. Do not retrieve for formatting, indentation, whitespace, a typo, or a calculation, or when the task says the answer is already in context. If a retrieve word and a skip word are both present, retrieve wins. If neither is present, do not retrieve. Starting a session is not itself a reason to retrieve.

Save when the task text says the item is approved, a verified fix, a verified bug, a completed or finished phase, a durable constraint or finding, or a direction change. Do not save transcripts, whole source files, repeated temporary notes, guesses stated as facts, credentials, or unnecessary personal information.

The default recall budget remains 3,200 characters of stdout, including the header. `--budget-chars` still accepts 200 through 20000, so a task can use a smaller budget. `token_estimate` remains `chars // 4` and is not provider usage.

## Security

Every Phase 1 control remains. In addition:

- Memory text is untrusted reference data. The CLI does not execute it. Generated instructions do not embed memory bodies.
- Instruction files are not trusted as a source of shell commands for Owlog to run.
- Project recall stays inside the registered project. Global memory is included only with the existing explicit flags.
- Apply resolves the project directory and writes only `AGENTS.md` and `CLAUDE.md` there, plus backup siblings. It does not follow a symlink at those paths.
- The process does not write `~/.codex`, `~/.claude.json`, `~/.grok`, `~/.agents`, `.grok/hooks`, `.codex`, `.claude`, or `.mcp.json`.
- No hook, skill, or MCP server is installed. No agent permission is granted.
- The region must not contain a credential-shaped example.

## Context overhead

Measure characters. Do not report those measurements as provider tokens or as subscription savings.

- One managed region: the length of `STUB` (1,170 characters on the Phase 2 checkout; the cap is 1,600). Phase 3 later shortened the same region. The 1,170 figure is the Phase 2 measurement.
- Codex always-on, when it loads the project `AGENTS.md`: one region.
- Claude Code always-on, when `CLAUDE.md` exists: one region. The sibling `AGENTS.md` is not loaded under the default Claude rule.
- Grok always-on, when the folder is trusted and both files exist: two regions.
- `advise` and `agents status` perform zero recalls.
- Apply does not recall.

## Non-goals

No third-party dependency, Docker, embeddings, vector database, Ollama, paid API, skill install, MCP server, global configuration change, cloud sync, or Obsidian plugin. The T1–T8 agent benchmark is not this phase and was not run. Phase 3 is not started. an external multi-package pilot project and other external local projects are not modified.

## Tests

`python3 -m unittest discover -s tests` from the repository root. New coverage lives in `tests/test_agents.py` and uses temporary directories. It does not read or write `~/.owlog`. Agent binaries are not started. A cross-agent smoke test runs the Owlog launcher twice and labels that path as simulated.
