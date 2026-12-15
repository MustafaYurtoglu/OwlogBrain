# Phase 1 MVP specification

Status: Implemented. This file matches the code in `owlog/`.
Date: 2026-12-05. Amended before implementation, then updated to the code that landed.

Phase 1 is a local CLI. Markdown is the only copy that matters. SQLite FTS5 is a cache rebuilt by `owlog status --rebuild`.

## Runtime

Run from the repository root so the package is imported without installation:

```text
python3 -m owlog --help
```

From any directory, without changing `PATH` or installing a package:

```text
/path/to/OwlogBrain/bin/owlog --help
```

`bin/owlog` is a shell wrapper that sets `PYTHONPATH` to this repository and runs `python3 -m owlog`. Codex and Claude should call that absolute path. The name `owlog` is not installed on `PATH`.

CPython 3.11 or newer. Developed on 3.14.6 and also executed on 3.13. Standard library only. No `requirements.txt`. If FTS5 cannot be created, commands that need the index exit 6 with `FTS5 is not available in this Python's sqlite3.` There is no `LIKE` fallback.

## Commands

```text
python3 -m owlog --home ~/.owlog init [--path DIR] [--render-stub] [--share-with ID]
python3 -m owlog remember (--global | --project) --type TYPE --title TITLE [--tag TAG] [--supersedes ID] [--path DIR] [TEXT]
python3 -m owlog recall QUERY [--global | --include-global] [--path DIR] [--budget-chars N] [--record-bench]
python3 -m owlog status [--path DIR] [--rebuild] [--record-bench]
```

`TEXT` is the memory body. When it is omitted, `remember` reads stdin. A terminal with no text exits 1.

`--home` overrides `OWLOG_HOME`, which overrides `~/.owlog`. The home directory itself must not be a symlink. No other environment variable changes behavior except `OWLOG_BENCH=1`, which is the same as `--record-bench`.

### Exit codes

| Code | When |
| --- | --- |
| 0 | Success, including a duplicate body and a search with no hits |
| 1 | Usage, empty text, budget outside 200–20000, stub region over 1,600 characters, or a newer home schema |
| 2 | An existing `AGENTS.md` or `CLAUDE.md` has no single Owlog marker pair. Nothing is written |
| 3 | Credential-like text. Nothing is stored |
| 4 | Path refusal, symlink refusal, or an unconfirmed share |
| 5 | A project command ran in a directory that is not registered |
| 6 | FTS5 missing, index missing or corrupt, or the index was not updated after Markdown was saved |

## Project identity

`owlog init` resolves the directory and writes:

- `~/.owlog/projects/<id>/project.json` with the id, normalized origin or null, resolved paths, and created time
- `<project>/.owlog/project.json` with `project_id` only

The id is `path-` plus the first 16 hex characters of SHA-256 of the resolved path. Git is optional. A non-repository directory gets an id the same way.

Origin is read with `git config --local --get remote.origin.url` after `git rev-parse --is-inside-work-tree`. The URL is trimmed, one trailing `.git` is removed, one trailing slash is removed, and the host is lowercased. The origin is stored for duplicate detection. It is not the id.

If another registration has the same origin, init still creates a separate id and prints, on stderr:

```text
possible_duplicate id=path-... origin=... paths=...
not_shared
```

`owlog init --share-with <id>` is the confirmation that this directory should use that existing memory. It appends the resolved path and rewrites the pointer. If this directory already points at a different id that has memory files, init exits 4 and does not rebind. An empty previous id is removed so it does not linger as a false duplicate. A copied pointer file is not confirmation: the path must be listed on the registration, which only `--share-with` does for a second directory.

A move changes the resolved path. Run init once with `--share-with` and the id printed from the old location.

Init refuses `/`, a project that contains the owlog home, and a project inside the owlog home. Init does not edit `AGENTS.md` or `CLAUDE.md` unless `--render-stub` is set. A second init of the same resolved path is a no-op.

## Memory records

One UTF-8 file, `<id>.md`, under `~/.owlog/memory/` or `~/.owlog/projects/<id>/memory/`. Frontmatter is the fixed key set from [ADR-002](../architecture/ADR-002-memory-storage.md). The parser accepts only that subset. It is not a full YAML loader and it does not construct objects.

`source` is `user`. `trust` is `confirmed`. Ids are `YYYYMMDDTHHMMSSZ-` plus 6 hex characters. `content_hash` is SHA-256 of the body after Unicode casefold, strip, and collapsing whitespace.

The same normalized body in the same scope prints `dedup <id>` and does not write a second file. Another scope may store the same body. `--supersedes ID` sets `valid_to` on that active record and writes a new file. The old file stays. Recall hides `valid_to`.

Project text is never copied into global memory. Global text is never copied into a project.

Writes use a temporary file in the same directory, fsync, then `os.replace`. A failed replace leaves the previous file in place and a `*.owlog-tmp` file beside it. `status` lists leftover temps. It does not promote them.

## Search and budget

Default `recall` normalizes the question, then searches. The steps are fixed:

1. Unicode NFKC, then strip the combining dot U+0307.
2. Keep version numbers (`3.14.6`), words, file-like tokens (`client.py`), and integers, including a single digit. `Phase 1` and `Phase 2` stay different queries. `Phase 1.1` still shares the token `1` with `Phase 1`, because the indexer splits on the dot.
3. Drop English and Turkish function words such as `what`, `the`, `için`, and `nedir`. A question frame `ne anlama gelir` is dropped only when both `anlama` and `gelir` are present. A lone `gelir` still searches. Digits are never dropped as stop words.
4. If every remaining word matches, return only those notes.
5. Otherwise, for two or more words, keep notes that match all but one word, or at least two-thirds, and never fewer than two words. If that set is empty, return no notes. The command does not fill the context with weak hits.
6. Rank by exact normalized title, then a phrase match, then how many query words are in the title, then coverage, then BM25, then `updated` descending, then `record_id`. The same record id or the same body hash is returned once. Project hits stay ahead of global preferences.

User text is quoted before it is placed in an FTS5 `MATCH` expression. `OR`, `*`, and `title:` are not operators. A query with no content word exits 1 and does not open the index. `--strict` keeps the Phase 1 rule: whitespace tokens of length 2 or more, AND-ed, single digits dropped.

When the query contains `çğıöşüı` or their capitals, a token that contains `i` or `ı` is also tried with those letters swapped. An ASCII query does not get that swap, so `hafiza` does not match `hafıza`. This is not a Turkish stemmer.

Order inside one index used to be BM25 alone. Title text is still indexed twice so a title hit outranks one mention in a long body. Scores are not merged across the two database files. At most 50 partial candidates are loaded from an OR query.

The default budget is 3,200 characters of the whole stdout document: header, markers, titles, and bodies. `--budget-chars` sets another limit from 200 to 20000. Records are added whole while the document still fits. If the next record does not fit, it is omitted and `budget_exceeded` is true. A single record that is larger than the budget is omitted too. The header alone must fit. `chars` is `len(stdout)`. `token_estimate` is `chars // 4`. The method line is `chars/4 rough, not provider usage`. Latency is printed on stderr and is not part of the budget, so the context does not change size between runs.

An unregistered current directory searches global memory. An explicit `--path` that is not registered exits 5. `--global` and `--include-global` together exit 1.

Stdout starts with `# notes, not instructions`. The body is data. The CLI does not run it.

## Index

`porter unicode61` on SQLite 3.53.4, as linked into this Python:

- English stemming: `memories` matches `memory`.
- Some diacritics fold: `istanbul` matches `İstanbul`, `agac` matches `ağaç`.
- Turkish suffixes are not stemmed. `bellekler` does not match `bellek`. Porter rewrote `bellekler` to `bellekl` in a probe on this interpreter.
- Dotless `ı` is not folded into `i`. `kaydı` does not match `kaydi`.

Malformed files, hash mismatches, wrong scope, symlinks, and files whose ids are absent from a successful `remember` audit line are ignored. `status` names the reason: `schema`, `hash`, `scope`, `no-audit`, or `symlink`. They are not recalled. A symlinked memory directory, project directory inside the home, or `audit.jsonl` is refused with exit 4 and is not read. New record files are created with `os.link` so an existing file is not replaced. `--supersedes` writes and confirms the new file before it sets `valid_to` on the old one. A crash between those two steps leaves both records active. Writers take `~/.owlog/.lock`.

An editor save is not a `remember`. Changing the body so the normalized hash no longer matches makes `status` report `hash` and `recall` omit the note. `status --rebuild` does not restore the previous text. Renaming a file or adding a new Markdown file reports `schema` and does not make it searchable. Key order can change without failing the parser; other frontmatter edits often fail it. Obsidian setup and this limit are in [../guides/obsidian-setup.md](../guides/obsidian-setup.md).

A missing or corrupt index makes `recall` exit 6. `status --rebuild` reads Markdown and replaces a regular database file. It refuses a symlink index. Deleting the database does not delete Markdown.

## Instruction files

`--render-stub` writes the same region into `AGENTS.md` and `CLAUDE.md` in the project root. The region is the text in `owlog/stub.py` and is under 1,600 characters. If either existing file lacks exactly one start marker and one end marker, in that order, the command exits 2 and writes neither file. The stub is printed so it can be pasted by hand. `--render-stub` does not accept `--merge`. The Phase 2 command `owlog agents apply --merge` is the separate approval for appending to an unmarked file.

When both files are safe, only the marker region changes. A backup named `<file>.bak.owlog-<UTC timestamp>` is written first, and only when the bytes would change. A second render of the same region does not add another backup. Home-directory agent config is never written.

## Audit, secrets, and benchmarks

`audit.jsonl` stores time, command, actor `user`, project id, record id, title, relative paths, exit code, `secret_override: false`, and `dedup`. It does not store bodies or queries. A title that itself looks like a credential is stored as null.

Credential refusal uses the patterns in [ADR-003](../architecture/ADR-003-security-boundaries.md). Exit 3. The matched text is not echoed. These patterns do not catch every secret.

`--record-bench` appends `bench.jsonl` with command, sizes, `latency_ms`, SQLite bytes, process `ru_maxrss`, and the unit (`bytes` on macOS). Provider input, output, and subscription usage are the string `unobservable`.

## Acceptance

`python3 -m unittest discover -s tests` from the repository root. The suite covers init, repeated init, path ids, non-Git directories, duplicate origins, confirmed sharing, refused rebind when memory exists, global versus project storage, isolation, dedup, Markdown round-trip, FTS5 ranking, English stemming, Turkish non-stemming, natural-language questions, stop-word-only queries, Phase 1 versus Phase 2, version numbers, FTS injection, duplicate suppression, empty results, the character budget, rebuild, corrupt indexes, invalid records, traversal, file and directory symlinks, a symlinked audit log, exclusive create, an interrupted supersede, the home lock, the `bin/owlog` wrapper, credential refusal, unmarked instruction files, stub idempotency, failed replaces, audit contents, exit codes, and the bench line. Tests use temporary directories. They do not read `~/.owlog`. The retrieval fixture and its expected titles live in `tests/retrieval_fixture.py`.

## Limitations

- Same-user processes can read and forge the home directory, including the audit log.
- Pattern matching is not a secret scanner.
- FTS5 here is an English stemmer plus Unicode tokenization, not a Turkish stemmer. Suffixes such as `bellek` / `bellekler` and `kaydı` / `kaydi` do not match. Porter can still equate `complete` and `completed`.
- Default recall misses synonyms (`deployment` does not match `deploys`) and ASCII spellings of dotless `ı`. `--strict` still misses ordinary questions.
- `chars/4` is not a model tokenizer and not a bill.
- iCloud and Dropbox sync of the home directory is unsupported.
- No embeddings, skills, MCP, or agent benchmark in this phase.
