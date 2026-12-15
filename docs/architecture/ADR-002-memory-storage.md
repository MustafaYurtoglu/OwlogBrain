# ADR-002 — Memory storage

Status: Accepted and implemented for Phase 1. Phase 3 adds a second provenance pair and does not rewrite existing files.
Date: 2026-12-05. Amended the same day: project copies do not share memory unless `init --share-with` names an id, and project recall does not pull global memory unless `--include-global` is set. Amended again for Phase 3 provenance.

## Context

Agents on this machine do not share a memory database. Claude Code 2.1.121 and Codex CLI 0.174.0 can both read Markdown the user places in a project. ChatGPT's account memory cannot be written locally. The store has to be readable by a person, rebuildable if the index is deleted, and isolated per project.

Basic Memory already does Markdown plus SQLite and is AGPL-3.0 with a large MCP tool list and default auto-update. Owlog will not embed it. The file layout below is Owlog's own.

## Decision

Markdown files are the source of truth. SQLite FTS5 is a cache. Obsidian may open the Markdown folders. Owlog does not call Obsidian, write `.obsidian/`, or require the app.

### Roots

| Path | Role |
| --- | --- |
| `~/.owlog/owlog.json` | Home configuration: schema version only. No secrets |
| `~/.owlog/audit.jsonl` | Append-only command log |
| `~/.owlog/memory/` | Global Markdown records |
| `~/.owlog/global.sqlite` | FTS5 cache for global records |
| `~/.owlog/projects/<project-id>/project.json` | Registration: id, resolved paths, origin, created time |
| `~/.owlog/projects/<project-id>/memory/` | Project Markdown records |
| `~/.owlog/projects/<project-id>/index.sqlite` | FTS5 cache for that project |
| `<project>/.owlog/project.json` | Pointer: `project_id` only. Created by `owlog init` inside the project |

Memory bodies do not live in the git repository unless a later command, not in Phase 1, copies a record there on purpose.

`<project-id>` is `path-` plus the first 16 hex characters of SHA-256 over the resolved directory path. The id is written into `<project>/.owlog/project.json` and is the explicit identity of that directory. A directory without Git uses the same rule.

Owlog still reads the local `remote.origin.url` (not a rewritten global `insteadOf` URL). Normalization trims, drops one trailing `.git`, drops one trailing slash, and lowercases the host. That string is stored so duplicates can be reported. It is not an id.

Two directories with the same normalized origin get two ids. `init` prints `possible_duplicate` and `not_shared`. They share memory only when a later `owlog init --share-with <id>` names the existing id. That flag is the confirmation. If the directory already has stored memory under a different id, the rebind is refused. Moving a directory also changes the resolved path, so the same flag is required once to keep the old id. Non-Git directories work. Different origins never share an id.

### Record file

One record is one UTF-8 file, `<id>.md`, with YAML frontmatter limited to a single block at the top. Phase 1 writes only these keys:

```yaml
---
id: 20261205T153045Z-a1b2c3
type: decision
scope: project
title: Use SQLite FTS5
created: 2026-12-05T15:30:45Z
updated: 2026-12-05T15:30:45Z
source: user
trust: confirmed
tags: [storage]
supersedes: []
valid_to: null
content_hash: <sha256>
---
```

`type` is one of `preference`, `decision`, `fact`, `checkpoint`, `question`.
`scope` is `global` or `project`.
`source` is `user` and `trust` is `confirmed` for a person. Phase 3 also accepts `source: agent` with `trust: observed` when `remember --source agent` is used. Existing files stay `user` / `confirmed`. No migration rewrites them. Any other pair is ignored. Default recall returns confirmed records only. `--include-observed` adds observed records and labels both fields. The same body from both writers is two records.
`valid_to` is `null` or an ISO-8601 timestamp. Recall hides non-null values.
`content_hash` is SHA-256 of the normalized body (strip, collapse internal whitespace to a single space, Unicode casefold).

The body after the frontmatter is the text that recall may return. Owlog does not interpret it as instructions.

Ids are `YYYYMMDDTHHMMSSZ-` plus 6 hex chars from a random source. They are filenames. They are not a guarantee of global uniqueness across machines. A collision inside one directory is retried.

### Index

Each SQLite file contains one FTS5 table:

```sql
CREATE VIRTUAL TABLE records_fts USING fts5(
  record_id UNINDEXED,
  title,
  tags,
  body,
  tokenize = 'porter unicode61'
);
```

Plus an ordinary table `records_meta(record_id PRIMARY KEY, path, content_hash, trust, source, scope, type, valid_to, updated, audited)` so filters do not depend on FTS5 columns that are awkward to filter. The meta table is still a cache. `owlog status --rebuild` replaces a regular SQLite file and recreates both tables by reading Markdown. A symlink index is left untouched.

The index schema is unchanged in Phase 1.2. Ranking inside SQLite is still BM25. Title text is stored twice so a title hit outweighs one body mention. Default recall then reorders loaded hits: exact normalized title, phrase match, title coverage, query coverage, BM25, `updated` descending, `record_id`. `--strict` keeps BM25 order only. Ties in that mode break by `updated` descending, then `record_id`.

Rows with `valid_to` set are not inserted into the default query. They remain on disk.

### What recall returns

Whole records, not sentence fragments. The default budget is 3,200 characters of the entire stdout context, including the header and record markers. `--budget-chars` overrides it. The command prints `token_estimate` as `chars // 4` and labels the method `chars/4 rough, not provider usage`. That number is not provider usage and is not a subscription saving.

A project recall searches that project only. `--include-global` adds global records of type `preference` and no other global type. `--global` searches global memory only. Global memory never receives a copy of a project record. Other projects' memory directories are not opened. Search order inside one index is BM25, then `updated` descending, then `record_id`. A combined result lists project hits first, then global preferences. BM25 scores are not compared across database files.

The `porter unicode61` tokenizer is English-oriented. It stems `memory` and `memories` together, folds some diacritics (`İstanbul` matches `istanbul`, `ağaç` matches `agac`), and does not implement Turkish morphology. `bellek` does not match `bellekler` (porter turned the plural into `bellekl` on SQLite 3.53.4). `kaydı` does not match `kaydi`. Default recall keeps number tokens, so `Phase 1` is not the same query as `Phase 2`. `--strict` still drops a one-character token such as `1`. This is lexical search, not multilingual retrieval. Query text is quoted. The tokenizer string did not change, so an existing index does not need a rebuild for Phase 1.2.

### Agent instructions

Phase 1 can render a stub. It does not install skills and it does not edit MCP config.

The stub is under 1,600 characters and tells the agent to run `owlog recall` rather than to read the vault. Generation rules are in the Phase 1 spec. Phase 2 uses the same markers and the same cap. `owlog agents apply` replaces an existing marked region and, with `--merge`, appends to an unmarked file. It does not overwrite user text outside the markers. The Phase 2 contract is [../specifications/phase-2-agent-integration.md](../specifications/phase-2-agent-integration.md).

## Consequences

- A person can delete `*.sqlite` and recover search with `--rebuild`.
- A person can read the Markdown in an editor or in Obsidian. Phase 1.1 does not treat an editor save as `remember`. A body change that alters the normalized hash drops the note from recall, and rebuild does not bring the old text back. The vault path and the read-only convention are in [../guides/obsidian-setup.md](../guides/obsidian-setup.md).
- New Markdown files are created by linking a temp file onto a path that must not already exist. Replacing an existing record uses `os.replace` only for `--supersedes`, and only after the new record is in the audit log.
- Semantic paraphrase search is absent until a later ADR adds vectors.
- iCloud, Dropbox, and similar sync of `~/.owlog` are unsupported. A live SQLite file plus sync is a known corruption pattern. The status text says so.

## Alternatives rejected

| Alternative | Why not in Phase 1 |
| --- | --- |
| Basic Memory | AGPL-3.0, large tool surface, auto-update |
| Mem0, Graphiti, Cognee, Hindsight | Separate services or heavier runtimes |
| JSON-only store | Worse for hand editing and for Obsidian |
| Putting the vault inside every repo | Secrets would be one `git add` away. Opt-in sharing can wait |
