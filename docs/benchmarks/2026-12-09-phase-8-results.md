# Phase 8 results

Measured: 2026-12-09. Category A and B only. Category C was not run.
Command: `owlog benchmark run` on Python 3.14.6, macOS-26.6.2-arm64, commit `88d3ca8a4d8a2666d977c255f084e5fe1f467bff` plus the uncommitted harness.
Wall clock: 51,004 ms. Peak `ru_maxrss`: 35,045,376 bytes. Parent network attempts: 0.
`provider_tokens`: unobservable. `subscription_usage`: unobservable. `token_method`: chars/4 rough, not provider usage.

These character deltas are estimates. They are not provider token savings and not subscription savings.

## T1–T8

| Id | Category | Status | Definition kept |
| --- | --- | --- | --- |
| T1 | C | not-run | New project, stub, one function, tests pass |
| T2 | C | not-run | Resume from a checkpoint without repeating the architecture |
| T3 | C | not-run | Fix the known bug |
| T4 | C | not-run | Implement the missing feature |
| T5 | C | not-run | Explain the tree and avoid the decoy |
| T6 | C | not-run | Second agent uses the first agent's checkpoint |
| T7 | C | not-run | Recover after compaction with no transcript |
| T8 | C | not-run | Agent uses `owlog skills suggest`; relevant skill beats a decoy; no install |

The local `skill-offline` row is category A. It is not a passed T8.

## Instruction overhead

| Source | Characters | chars/4 |
| --- | ---: | ---: |
| One instruction file | 1,179 | 294 |
| `AGENTS.md` and `CLAUDE.md` together | 2,358 | 589 |

The installed Grok guide `12-project-rules.md` says a directory that contains both files contributes both. Only two names that resolve to the same file are deduplicated. This run did not observe content deduplication. Both files stay, because other agents load one or the other.

## Baselines

Same required fact: token `88421` and the sqlite FTS decision. Output sizes include command text, not only the useful sentence. Both instruction files add 2,358 characters on top of every arm for a Grok session that loads both files. That overhead is not included in the table, and it does not change the difference between two arms.

| Arm | Characters | Fact kept | Cafeteria included |
| --- | ---: | --- | --- |
| A. Full 982-character guide | 982 | yes | no |
| B. Recall every `benchmark` note, budget 8,000 | 536 | yes | yes |
| C. Targeted `recall Token 88421` | 374 | yes | no |
| D. `checkpoint save` plus `checkpoint latest` | 3,021 | yes | no |
| D. `checkpoint latest` alone | 1,529 | yes | no |
| E. `checkpoint handoff` | 595 | yes | no |
| F. Architecture profile plus targeted recall | 624 | yes | no |
| G. First session recall | 374 | yes | no |
| G. Second session recall | 232 | no, skipped 1 record | no |
| Failed search | 187 | no | no |
| `owlog --help` plus `recall --help` | 3,878 | no | no |
| Failed search plus `context plan` | 437 | no | no |

Estimated character reductions, only where the fact remained:

- Targeted recall is 162 characters smaller than the full tagged history, and it drops the cafeteria note.
- Targeted recall is 608 characters smaller than the synthetic guide.
- The second recall is 142 characters smaller than the first because the record was skipped. It does not restate the fact.
- `checkpoint latest` is 1,155 characters larger than targeted recall. `save` plus `latest` is 2,039 characters larger than the guide. Those commands increase context for this fact.
- Help text is 2,896 characters larger than the guide. Asking for help increases context and does not retrieve the fact.
- The plan fallback echoes work it was given. It did not retrieve the stored fact. The failed search still costs 187 characters of header.

There is no character break-even against the two-file instruction load. The 2,358-character pair is larger than the 982-character guide and larger than one targeted recall. A session that already loaded both files pays that cost before the first recall.

## Retrieval

Fourteen lexical queries. No embeddings. Budget 3,200. No budget was exceeded.

| Query | Success | Missing | Retrieved markers |
| --- | --- | --- | --- |
| Exact token `88421` | yes | | 88421, fts5, sqlite |
| Paraphrase "how is durable memory persisted" | no | sqlite | none |
| Synonym "database index engine" | no | sqlite | none |
| Short `88421` | yes | | 88421, fts5, sqlite |
| Ambiguous `index` | no | 88421 | 88423, sqlite |
| Numeric `4471` | yes | | 4471 and OW-4471 |
| Error `OW-4471` | yes | | 4471 and OW-4471 |
| Architecture term `fts5` | yes | | 88421, fts5, sqlite |
| Superseded `88422` | no | successor 88423 | none |
| Current `88423` | yes | | 88423, sqlite; 88422 stayed out |
| Agent note, default recall | yes | | gateway stayed hidden |
| Agent note, `--include-observed` | yes | | gateway |
| Unanswerable token | yes | | no project facts |
| Other project's copy of `88421` | yes | | no `Foreign` marker |

The superseded query hides the old decision and does not surface the replacement, because the replacement does not contain `88422`. Provenance labels `source:` and `trust:` are present on hits. Search latency on this set was 0.183–1.303 ms.

## Simulated continuity

Category B. A committed fixture ignored `.owlog/`. Before the README edit, `latest` reported `clean`. After the edit, it reported stale. The simulated comparison used the handoff object's JSON, which was 1,878 characters, against a synthetic transcript of 3,856 characters. The estimated difference is 1,978 characters. The rendered `checkpoint handoff` command in the baseline table is a separate 595-character output. The handoff contained the task and the approved sqlite sentence. It did not contain memory token `99001`, which lived only in a memory note. This was not a provider session.

## Skills and MCP

Fixture transports only. Parent network attempts stayed 0. No skill was installed and no server was started.

| Row | Result |
| --- | --- |
| Offline skills | `python-testing` ranked before `brand-voice`. Duplicate of the installed copy: confirmed |
| Online skills, recorded GitHub bodies | `live-skill` ranked before `brand-voice`. The project path was not in the fixture URLs |
| Offline MCP | recommendation `none`, no transport call |
| Filesystem server for Grok | equivalent to the built-in filesystem tool, recommendation `none` |
| Postgres fixture | recommendation `review`, only `io.modelcontextprotocol/postgres` |
| Config preview | `preview_only`, recommendation `not a recommendation`, `approved` false, no write |

Registry metadata did not supply a tool-schema token cost. That field stays unknown.

## Long sessions

Targeted recall of the newest token. Budget was not exceeded. The second call skipped that record.

| Records | Recall ms | Index bytes | Checkpoint ms | Recall chars | Peak RSS bytes |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 0.554 | 32,768 | 149.743 | 324 | 32,653,312 |
| 50 | 0.529 | 57,344 | 150.465 | 327 | 32,833,536 |
| 100 | 0.687 | 77,824 | 152.128 | 328 | 33,030,144 |
| 500 | 0.692 | 253,952 | 144.743 | 331 | 34,258,944 |
| 1,000 | 0.792 | 454,656 | 148.523 | 332 | 35,045,376 |

Recall latency and payload stayed flat. The index grew. Checkpoint save stayed near 150 ms. The corpus character total was not stored; the claim is about the returned recall, not about reading every note.

## Lifecycle

Category B. Seven samples. p95 on seven samples is close to the maximum. Subprocess time includes Python startup. In-process time is `lifecycle.dispatch` in the benchmark process. Grok session start printed 230 characters on the first sample and nothing after that. The other events printed no hook body. No sample made a parent network call.

| Event | Subprocess median / p95 / max ms | In-process median ms |
| --- | --- | ---: |
| Session start | 112.455 / 412.110 / 412.110 | 26.992 |
| Stop, unchanged | 110.102 / 201.761 / 201.761 | 26.836 |
| Stop, first sample edits README | 109.158 / 229.958 / 229.958 | 26.129 |
| PreCompact | 221.714 / 236.203 / 236.203 | 141.088 |
| PostCompact | 220.712 / 225.893 / 225.893 | 138.659 |
| Session end | 243.179 / 424.626 / 424.626 | 157.317 |
| Invalid JSON | 123.760 / 172.549 / 172.549 | 28.449 |
| Duplicate stop | 117.032 / 245.698 / 245.698 | 28.955 |

## Provider measurements

No paid session was started. No transcript directory was opened. No credential file was read. No provider configuration was changed. External OpenTelemetry was not enabled.

| Surface | Documented mechanism | This run |
| --- | --- | --- |
| Grok Build | Installed guide 24. Opt-in external OTEL exports `grok_code.token.usage` with types `input`, `output`, `reasoning`, and `cache_read`, plus `grok_code.api_request` fields of the same four counts. `grok_code.compaction` has `tokens_before` and `tokens_after`. There is no cost metric. Subscription tier is not exported. | unknown |
| Codex CLI | OpenAI's pricing page documents `/status` for the active session's remaining limits. Third-party notes also describe `codex exec --json` and `~/.codex/sessions`. Those files were not opened. | unknown |
| Codex Desktop | OpenAI's app-server docs document `account/usage/read` for ChatGPT-auth lifetime and daily token totals. The enterprise analytics page documents workspace token exports. Neither was called. Per-turn input, cached, output, and reasoning counts for the desktop app were not found in those pages. | unknown |
| Claude Code | The context-window doc says `/context` shows the live window and that its table is illustrative. Third-party notes describe `/usage` and local JSONL usage objects. Those files were not opened. | unknown |

Context-window utilization, tool-context tokens, and subscription limits for this project are unknown.

## Where Owlog does not help

- Paraphrase, synonym, and the bare word `index` miss or return the wrong decision.
- A superseded token does not lead to its replacement.
- A checkpoint is larger than one targeted recall for the same fact.
- Help text and a save confirmation add context without adding the memory fact.
- The two instruction files cost more characters than the synthetic guide.
- A handoff does not include a memory note that was not copied into the checkpoint.
- T1–T8 quality is unobservable until someone runs the manual A/B plan.
