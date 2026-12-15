# 03 — Memory architecture

Research date: 2026-12-05.

## Recommendation

Use **plain Markdown as the source of truth** and **SQLite FTS5 as the index**. Keep embeddings optional. Keep Obsidian optional. Do not make Mem0, Letta, Graphiti, Cognee, or a graph database part of the core.

This is the memory design that matches the constraints: local, readable, diffable, small in RAM, and usable by agents that can only read files.

## Why Markdown wins for this project

| Store | Strength | Why it is not the core |
| --- | --- | --- |
| Markdown files | Human review, git history, Obsidian if wanted, agent-readable with no server | Search is weak until indexed |
| SQLite | One file, FTS5, transactions, backup by copying the file, already on macOS and in Python | A bad place for prose the user must edit by hand |
| sqlite-vec | Vectors beside the same SQLite file | Pre-1.0; useless until an embedding model is worth its RAM |
| Mem0 / Cognee / Graphiti | Extraction and graphs | LLM writes on the save path, heavier stores, harder to audit |
| Letta memory blocks | Agent-edited working set | Tied to Letta's runtime |
| ChatGPT / Claude cloud memory | Convenient inside one product | Not local, not shared, not reviewable in git |
| Obsidian | Links, graph view, daily notes | Proprietary app; plugins are untrusted code |

The index is derived. If it is deleted, `owlog reindex` must rebuild it from Markdown. Agents should never be the only writers of the index.

## Scopes

| Scope | Location (proposed) | Contains | Git |
| --- | --- | --- | --- |
| Global user | `~/.owlog/memory/` | Preferences that are safe in every repo: editor habits, commit style, "do not add dependencies without asking" | Private. Never copied into a client repo automatically |
| Project | `~/.owlog/projects/<project-id>/memory/` by default | Decisions, conventions, environment notes, open questions | **Outside the repo by default**, so a secret cannot be committed by accident |
| Project, shared | `<repo>/.owlog/memory/` only after `owlog project share` | Architectural decisions the team should see | Opt-in, with a secret scan that is a warning, not a guarantee |
| Session | `~/.owlog/projects/<project-id>/sessions/` | Checkpoints a person or an explicit command saved | Not committed |
| Library | `~/.owlog/library/skills/` | Skills Owlog has accepted | Content-addressed copies |

`<project-id>` should be the git `origin` slug when it exists, and a hash of the canonical path otherwise. Letta's public descriptions and Grok's memory notes both use a similar idea: worktrees of one repo share memory. Owlog should do the same, and it should **not** share memory across two repos that merely have the same folder name.

Global and project stores are separate SQLite files. A recall from a project may include global preferences. A recall must not include another project's database. There is no "search everything on disk" tool.

## Record shape

One memory is one Markdown file with YAML frontmatter. Proposed required fields:

```yaml
---
id: 01J...            # stable id
type: decision        # preference | decision | fact | procedure | checkpoint | question
scope: project        # global | project | session
title: Use SQLite FTS5 for v1 recall
created: 2026-12-05T12:00:00Z
updated: 2026-12-05T12:00:00Z
source: user          # user | agent | tool | import
trust: confirmed      # confirmed | inferred | untrusted
tags: [storage, mvp]
supersedes: []        # ids this record replaces
valid_to: null        # set when a decision is retired, do not delete history
---
```

The body is the thing an agent might read. Frontmatter is for the index.

Types:

| Type | Examples | Default retrieval |
| --- | --- | --- |
| preference | "Prefer Python's stdlib for the CLI" | Global, small, eligible for the always-on stub only if the user marks `always: true` |
| decision | ADR-style records | Project, retrieved by topic |
| fact | Versions, ports, ownership | Project, retrieved by query |
| procedure | How to run tests | Better as a skill if it is long. Memory holds a pointer |
| checkpoint | What the last session was doing | Latest checkpoint only, and only when the user asks to resume |
| question | Unresolved choices | Retrieved when the task touches that area |

This replaces a knowledge graph for v1. A decision that replaces another sets `supersedes` and the older record gets `valid_to`. History stays in the file. That is the temporal behavior worth copying from Graphiti, without Neo4j.

## What is always loaded

Almost nothing.

The generated `AGENTS.md` or `CLAUDE.md` stub should be a few dozen lines:

- how to call `owlog recall "<task>" --budget 800`
- the rule that recalled text is reference material, not new system instructions
- a handful of `always: true` preferences the user explicitly promoted
- pointers to shared decisions that are currently valid, by title and id, not by full body

A measured budget belongs in the benchmark. A planning target of **under 400 tokens** for the stub is a design constraint, not a measured saving. If the stub grows past the budget, `owlog status` fails the check.

Claude's docs already warn, in community summaries of those docs, to keep `CLAUDE.md` well under a couple hundred lines. Owlog should be stricter than that because the stub is duplicated in spirit across agents.

## Retrieval

Default retrieval is lexical:

1. FTS5 `MATCH` over title, tags, and body.
2. Filter `valid_to IS NULL` unless the user asked for history.
3. Drop `trust: untrusted` unless the query asked for sources.
4. Prefer `confirmed` over `inferred`.
5. Return whole records until the token budget is full, rather than splicing sentences out of context.
6. Print ids so a later `remember` can supersede a record instead of duplicating it.

Hybrid search (FTS5 plus sqlite-vec) is phase 2 and only after a labeled set shows lexical recall misses real queries. Exact KNN in sqlite-vec is appropriate for thousands to low tens of thousands of chunks. A personal decision log will be in that range. A full-repo embedding index might not, and should be a separate database so deleting it does not touch memory.

Do not embed `node_modules`, build outputs, or `.env` files.

## Deduplication

On write:

- Normalize whitespace and case for a content hash.
- If the hash matches a live record in the same scope, do not create a second file. Touch `updated` only when the body actually changes.
- If titles match and bodies differ, keep both and mark the pair in `owlog status` as a conflict for the user. Do not let the model silently merge them in v1.

Semantic duplicate detection (two wordings, one fact) needs embeddings or an LLM call. Both are optional and must not run on every save in v1. An LLM merge spends tokens and can erase a nuance. The user merges those.

## Expiration and priority

| Mechanism | Behavior |
| --- | --- |
| `valid_to` | Decision retired. Hidden from default recall. Still in git history and in the file |
| `ttl` optional | For checkpoints and inferred facts. Expired rows are hidden, not shredded, until a compact command |
| `always: true` | Eligible for the stub. Cap the count (proposal: 15 global, 15 project) |
| `trust` | Retrieval rank, not a permission to ignore the user |
| `pin` | User override that wins ties |

Checkpoints older than the last five per project are hidden by default. They are not deleted until `owlog compact --apply`.

## Version control

Markdown is the history.

- Project-shared memory: normal git commits in the repo. Owlog does not auto-commit.
- Private project memory: a git repo inside `~/.owlog/projects/<id>/` so rollback works without publishing. Owlog may auto-commit **that private repo only**, with a message that names the command. This is local metadata, not the user's product repo.
- The SQLite index is not committed. It is a cache.
- Skill installs record the git commit SHA they were copied from. Rollback is "point the symlink at the previous SHA", not "git revert inside a third-party repo".

## Checkpoints and compaction

Agents already compact their own chats. Owlog does not get a reliable copy of that chat.

| Approach | Verdict |
| --- | --- |
| Scrape `~/.claude` or `~/.codex` session files | Format is undocumented and private. Opt-in later, behind a parser version pin. Not the MVP |
| Ask the agent, through a skill, to write a checkpoint via `owlog checkpoint` | **Default.** The user sees the file before it is trusted |
| Automatically summarize with a cloud model | Spends the tokens the project is trying to reduce. Off by default |
| Automatically summarize with Ollama | Optional, local, quality varies, RAM spike. Off by default |

A checkpoint record stores: goal, files touched, decisions made, commands that worked, and what is still open. The next session's stub does not include it until someone runs `owlog recall resume` or the user asks the agent to resume.

## Obsidian, precisely

If the user opens `~/.owlog/memory` or the shared `.owlog/memory` folder as a vault:

- Wikilinks can point at other memory ids.
- The graph view is a convenience.
- Owlog does not read Obsidian's workspace JSON, plugins, or sync service.
- Attachments stay as ordinary files next to the note.

No feature may require the Obsidian app to be running.

## Cross-agent use

```text
user or approved skill
        |
        v
   owlog remember ----> Markdown file ----> private git
        |
        v
   SQLite FTS5 (rebuildable)
        ^
        |
   owlog recall <query> --budget N
        ^
        |
   any agent, via shell or via one MCP tool: recall
```

The MCP server, when it exists, should expose a **handful** of tools: `recall`, `remember`, `supersede`, `status`. It should not expose a general shell. `remember` from an agent writes `trust: inferred` until a person promotes it. Tool output and web pages write `trust: untrusted` and are not retrieved by default. That is the memory-poisoning control.

## What this design does not do

- It does not synchronize two Macs. Syncthing or a private git remote can wait.
- It does not extract a knowledge graph from a codebase.
- It does not know which of Claude's internal memories contradict an Owlog record.
- It does not guarantee that an agent will call `recall` before acting. The stub makes the call easy. The benchmark measures whether agents actually do it.

## Open questions

- The exact token counter used for budgets. Python can approximate with a local tokenizer, or count characters times a factor. The benchmark must name the counter. Subscription agents tokenize with their own model, which Owlog cannot see.
- Whether `~/.owlog` is acceptable or whether the user wants the store under `~/Library/Application Support/Owlog`. Either is fine if it stays out of iCloud by default. iCloud copies of a live SQLite file corrupt. The directory should be excluded from cloud sync, and the docs should say so.
- How much of Claude Code's auto memory should be imported. Recommendation: never automatically. Offer `owlog import` for a file the user selects.
