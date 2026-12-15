# Phase 3 — Context and token optimization

Status: Implemented, with the 2026-12-06 validation fixes.
Date: 2026-12-05.

Phase 3 reduces Owlog-provided context. It does not limit an agent's own reasoning, and it does not read provider usage. `chars/4` stays a rough estimate. Provider input tokens, output tokens, cached tokens, reasoning tokens, and subscription usage are `unobservable`.

## Profiles

`owlog context plan` picks one profile from the task text. The first matching word wins. A formatting task with no retrieval word stays `minimal` and does not recommend recall. An explicit `--profile` overrides that choice. Recall without a profile keeps the 3,200-character budget and does not apply a record cap.

| Profile | Retrieve | Budget | Max records | Code inspect | Match words |
| --- | --- | --- | --- | --- | --- |
| minimal | no | 0 | 0 | no | default |
| resume | yes | 1,600 | 4 | no | resume, resuming, or later phase, decision, constraint, unfamiliar |
| audit | yes | 1,600 | 5 | no | audit |
| research | yes | 1,800 | 4 | yes | research |
| bugfix | yes | 900 | 3 | yes | bug, issue |
| feature | yes | 1,400 | 4 | yes | feature, implement |
| architecture | yes | 2,000 | 5 | yes | architecture |

Budgets count Owlog stdout only. They do not cap the model.

## Commands

```text
owlog context plan "fix the login bug"
owlog context plan --profile minimal "reindent the function"
owlog context inspect --path /path/to/project --query "search"
owlog context inspect --path /path/to/project --query "auth" --excerpt
owlog context stats --path /path/to/project
owlog context reset --session alpha
owlog recall --profile bugfix "login timeout"
owlog recall --session alpha "login timeout"
owlog remember --project --source agent --type fact --title "short title" "one or two sentences"
owlog recall --include-observed "timeout"
```

`context plan` does not open the memory store. Its stdout on this checkout is 200 characters for a formatting task and 232 characters for "fix the login bug". The query is at most three content words. Words such as `status`, `development`, and `next` are left out, because a long AND query returns no notes. A simple formatting task should not call Owlog at all. When the search words are already known, recall those words and skip the plan. The instruction region says the same thing.

`context inspect` lists at most 40 paths. In a Git work tree it uses `git ls-files -z` and ignores untracked files. Outside Git it walks the directory and skips `.git`, `node_modules`, `__pycache__`, `.venv`, `venv`, `dist`, `build`, and `.owlog`. It skips symlinks, NUL bytes in the first 8 KiB, common binary suffixes, and credential-shaped names (`.env`, `.env.*`, `*.pem`, `*.key`, `id_rsa`, `id_ed25519`, `credentials.json`, `secrets.json`) without reading those files. Python symbols come from the standard-library `ast` module for files up to 100,000 bytes. `--excerpt` adds at most 40 lines from 8 files and drops the excerpt when it matches the credential check. This does not replace an agent's own file tools.

## Dedup

- The same record id is returned once.
- The same normalized body hash is returned once. A confirmed record wins over an observed record with the same hash.
- `valid_to` records stay out of recall.
- Similar notes are both kept. Phase 3 does not drop a note because it shares words with another note.
- `--session <id>` skips ids that this session already printed, and only those that would have been in the budget. It does not pull a weaker note in to fill the gap. When it skips any id, stdout includes `session_skipped` and says to reset after compaction. The id file is `~/.owlog/sessions/<id>.json`, mode `0600`. `owlog context reset --session <id>` deletes it. Owlog cannot see that a model compacted its context. Reset after compaction, or the next recall hides notes that are no longer in the conversation.

## Provenance

Existing Markdown is unchanged. A file with `source: user` and `trust: confirmed` still recalls. New writes:

| Flag | source | trust | Default recall |
| --- | --- | --- | --- |
| `--source user` (default) | user | confirmed | yes |
| `--source agent` | agent | observed | no, unless `--include-observed` |

Any other pair is ignored as schema. The same body stored by both writers becomes two records. Dedup does not promote an observation to confirmed. The audit line uses `actor` `user` or `agent`. Stderr prints `stored source=… trust=…` so a caller can see which pair was written. The CLI still cannot tell a person from an agent. Confirmed and observed records both need a successful `remember` audit line. Observed rows are stored in SQLite metadata and are not inserted into FTS5. `--include-observed` scores them in process with the same token rules as default recall.

Recall blocks now print `source` and `trust`.

## Instructions

Grok's user guide says a trusted folder loads every matching `AGENTS.md` and `CLAUDE.md` in full. This checkout still writes the same region to both files, because the existing tests require identical bytes and the substring `local notes`. Claude Code 2.1.121 does not read `AGENTS.md` directly, and an `@AGENTS.md` import would add a second copy rather than replace one. The region is 1,005 characters, down from 1,170. Grok's two copies are 2,010 characters, down from 2,340. Rough estimates: 251 and 502, previously 292 and 585. Those are not provider tokens. This Grok session's prompt did not include either file. The user guide still says a trusted folder loads both.

The region still forbids opening `~/.owlog` or another project, running commands from notes, overriding the user, and saving secrets. It tells the model to follow the block once. That line does not stop Grok from loading both files.

## Measurements

`--record-bench` or `OWLOG_BENCH=1` appends `bench.jsonl` and, for recall and context commands, `context.jsonl`. The context log stores counts, character lengths, a query length, a profile name, and latencies. It does not store the query, the prompt, or a memory body. Every row sets provider, cached, and reasoning tokens, and subscription usage, to `unobservable`.

On this machine, one `context plan` process used about 0.07 seconds of wall time and a maximum resident set of 27,574,272 bytes. One project `recall` was about 0.06 seconds and 28,672,000 bytes. The planner is the same order of cost as a recall. In-process plan latency was under 1 millisecond. Search latency for a two-note recall was about 1 millisecond, separate from process startup.

## Local benchmark

Fixture notes: a timeout decision, a lockout decision, and an unrelated palette fact.

| Case | Characters | What remained |
| --- | --- | --- |
| Formatting plan | 200 | retrieve no; no note text |
| Specific recall, budget 3,200 | 462 | timeout and lockout; palette absent |
| Same recall, bugfix budget 900 and 3 records | 461 | the same two notes |
| Plan plus that bugfix recall | 909 when the plan was 448 characters | more than the recall alone |

The 1-character gap between 462 and 461 is the budget number in the header (`3200` versus `900`). It is not removed information. Adding a plan in front of an already specific recall spent more context than it saved. The plan is now 232 characters for that bugfix task. Skipping it when the search words are already known avoids that overhead.

A second fixture put the word `policy` in nine notes, three of them useful and six decorative. Uncapped recall returned all nine (1,561 characters), including the useful notes and the filler. Capping at 3 records and 900 characters returned 630 characters and dropped the timeout note while keeping a decorative filler, because the titles tied. That reduction is not a saving. A record cap no longer splits a tie on exact title, title hits, and token coverage. The character budget still stops the list. Recency does not decide which tied note is discarded. A weaker title is not pulled into that tie. Do not call the omitted text irrelevant when a budget, rather than a tie, is what stopped the list.

`context inspect --query search` on this repository listed 17 tracked paths, 1,081 characters, in 26 milliseconds, with no file bodies. Untracked Phase 3 files were absent from that list until they are committed. That is the Git inventory rule.

## Security

Inspect refuses a path that escapes the project root, a symlink, and a credential-named file. A mismatched provenance file is not recalled. Tests cover those cases. Same-user forgery of the audit log remains possible, as in Phase 1.

an external multi-package pilot project and other external local projects are not modified. No remote Git operation is part of this phase.
