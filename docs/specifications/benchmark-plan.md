# Benchmark plan

Status: The CLI bench is implemented. Phase 8 adds a local synthetic harness. The original T1–T8 agent tasks were not run.
Date: 2026-12-05. Phase 8 measurements were added 2026-12-09. T1–T8 remain unrun.

Phase 1 records the CLI bench below. `chars` is the full recall stdout, header included. `token_method` is `chars/4 rough, not provider usage`. Search latency is printed on stderr as `latency_ms` so it does not change the budgeted context. Provider tokens and subscription usage are written as `unobservable`. Tasks T1–T8 were not run. Phase 2 cross-agent integration did not run them either.

The method in [09-benchmarking.md](../research/09-benchmarking.md) still applies. This file narrows it to what Phase 1 can measure, and separates that from agent runs that are not part of the MVP.

Estimated token counts are not subscription usage. A field that this machine cannot collect reliably is the string `unobservable`. It is not zero, and it is not filled with `chars/4`.

## Phase 8 local harness

Implemented on 2026-12-09 and left uncommitted for review. Contract: [phase-8-benchmarks.md](phase-8-benchmarks.md). Guide: [../guides/benchmark-usage.md](../guides/benchmark-usage.md). Results: [../benchmarks/2026-12-09-phase-8-results.md](../benchmarks/2026-12-09-phase-8-results.md).

`owlog benchmark run` uses temporary synthetic projects. It does not open an external multi-package pilot project or other external local projects, and it does not write the real `~/.owlog` home. T1–T8 keep the definitions in [09-benchmarking.md](../research/09-benchmarking.md). Each is category C and status `not-run`, because each original task needs a live agent. The local skill row is not a substitute for T8. Character deltas are rough `chars/4` estimates. They are not provider tokens and not subscription savings. No MCP server is started.

## Phase 3 local context bench

No agent was launched for these numbers. The fixture and the results are in [phase-3-context-optimization.md](phase-3-context-optimization.md) and the Phase 3 checkpoint.

`context plan` and `context inspect` can write `context.jsonl` with `--record-bench`. The row has character counts, a query length, a profile name, latency, and duplicate counts. It does not store the query text or a memory body. Provider input, output, cached, and reasoning tokens, and subscription usage, are `unobservable` on that row too.

A smaller character count is a saving only when the omitted text was not required. The tied nine-note cap is recorded as a case where a shorter result dropped a relevant note. That case is not a saving. Instruction characters fell from 1,170 to 1,005 per file. That reduction is also not a subscription saving. A record cap that used to split a title tie no longer does. The character budget remains the limit.

## Two layers

| Layer | When | What it answers |
| --- | --- | --- |
| CLI bench | Phase 1, automated | How big is a recall, how long did search take, how heavy was the Owlog process |
| Agent bench | After Phase 1 is in daily use, at least five repeats | Did the stub and the recall change task quality or observable agent work |

Phase 1 does not create `benchmarks/fixture/` and does not launch Claude or Codex. Those agents are installed, but a fair agent run needs a frozen fixture, disabled extra memory, and a rubric written before the outputs exist. Doing that inside the MVP would mix product code with an evaluation harness.

## CLI bench (Phase 1)

Trigger: `--record-bench` or `OWLOG_BENCH=1` on `recall` and `status`. Output file: `OWLOG_HOME/bench.jsonl`, mode `0600`, one JSON object per line. The same numbers are printed on `recall` stdout even when the file is not written.

### Fields the CLI writes

| Field | How | Unit |
| --- | --- | --- |
| `command` | `recall` or `status` | |
| `ts` | UTC timestamp | |
| `records` | Count returned | |
| `chars` | Characters in the returned titles and bodies, as defined in the Phase 1 spec | characters |
| `token_estimate` | `chars // 4` | estimate |
| `token_method` | Always `chars/4` | |
| `budget_chars` | The budget used | characters |
| `budget_exceeded` | Boolean | |
| `latency_ms` | `time.perf_counter` around the search, not including process startup | milliseconds |
| `sqlite_bytes` | Sum of the SQLite files opened for that command | bytes |
| `ru_maxrss` | `resource.getrusage(RUSAGE_SELF).ru_maxrss` at the end of the command | see unit |
| `ru_maxrss_unit` | `bytes` on macOS. The code must branch on platform. This laptop is darwin | |

Startup cost of the Python process is not in `latency_ms`. A separate optional sample, `status --record-bench`, records RSS for a command that does not search. Report both. Do not add them and call the sum "the cost of memory".

### Fields that stay unobservable in Phase 1

| Metric | Value | Why |
| --- | --- | --- |
| Provider input tokens | `unobservable` | Claude Code 2.1.121 and Codex CLI 0.174.0 were not found to write a stable local usage file. This pass did not open their configs |
| Provider output, cached, and reasoning tokens | `unobservable` | Same |
| Subscription meter | `unobservable` | No vendor formula is applied. A person can note a usage screen later. That note is not an Owlog measurement |
| Agent wall time, tool calls, repeated file reads | `unobservable` | Phase 1 does not run the agent |
| Task completion quality | `unobservable` | No agent task in this phase |
| CPU time of the agent | `unobservable` | Same |

`token_estimate` must never be copied into `input_tokens`.

### Retrieval relevance, without an agent

Add this test in the Phase 1 suite, beside the ranking test already in the spec. It is a correctness test with a fixed seed, not a model score.

- Build 20 records in one temporary project: 15 whose titles contain a known keyword for one of 10 queries, and 5 distractors that share body words but not the title keyword.
- Each query has one required id.
- Run `recall` at the default 3200-character budget.
- `hit_at_budget` is the fraction of queries whose required id appears.
- `distractor_rate` is the fraction of returned records that are distractors.
- Pass: `hit_at_budget` is 1.0 on this lexical set, and `distractor_rate` is 0. The set is constructed so that a title-weighted BM25 query should do that. If it does not, fix the indexer or change the set and write down why. Do not raise the budget to force a pass.
- Write the two fractions into the test output. Do not call them a percentage of tokens saved.

Paraphrase queries are out of scope until a later embedding ADR. Until then, semantic recall is `unobservable`, not "zero".

### Phase 1.2 retrieval comparison

Measured on 2026-12-05 with the standard-library ranker. No embeddings. `token_estimate` is `chars // 4` and is not provider usage. The real project index stayed 49152 bytes because the FTS schema did not change. The fixture index was 32768 bytes before and after.

The ten questions from Phase 1.1, against the ten notes already stored for this repository:

| Engine | Questions with the required note | Notes |
| --- | --- | --- |
| Phase 1.1 AND | 4 / 10 | Six questions returned only the header, 187 characters |
| Phase 1.2 default | 10 / 10 | No `budget_exceeded`. Search latency median 0.538 ms, p95 1.247 ms over 300 calls |

The independent fixture in `tests/retrieval_fixture.py` was labeled before the ranker changed. It has 15 notes, 22 answerable questions, 4 wording mismatches, and 5 unanswerable questions.

| Engine | Answerable success | Precision / recall at 5 | Unanswerable false positives | Search latency |
| --- | --- | --- | --- | --- |
| Phase 1.1 AND | 7 / 22 | not aggregated; 15 misses were empty | 0 / 5 | not stored per query; the same engine took 0.140–0.281 ms median on the ten real questions |
| Phase 1.2 default | 22 / 22 | 1.0 / 1.0 | 0 / 5 | median 0.554 ms, p95 1.119 ms over 620 calls |

One of the four wording mismatches matched (`Hafıza kayıtları nasıl tutulur?`) because `hafıza` and `tutulur` are in the note. `deployment` did not match `deploys`. Turkish suffixes and ASCII `hafiza` did not match. No answerable or unanswerable query set `budget_exceeded`. Process `ru_maxrss` for the benchmark processes was about 27–29 MB and is the whole Python process, not a separate index overhead. Provider tokens stay `unobservable`.

The 50-record / 30-query set from the research note waits for Phase 2, when someone can add records without hand-tuning them to the tokenizer.

### Repeated file reads inside Owlog

Phase 1 recall reads SQLite, then the Markdown files it is about to print, to confirm the hash. The test `test_recall_reads_each_hit_once` counts opens of each hit path and fails if a hit is opened twice during one recall. Reads of other projects fail the isolation test already specified.

Reads the agent performs later are `unobservable` here.

### How to run the CLI baseline

From a temporary home, after the unit tests pass:

1. `init` one fixture project of at least ten records, mixed types, one superseded.
2. Run the same recall query 10 times with `--record-bench`.
3. Report median, minimum, and maximum of `latency_ms`, `chars`, and `ru_maxrss`.
4. Run `status --rebuild` and one more recall. `chars` for that query must match the median from step 3. If it does not, the index is not a pure cache and the test fails.

No prices, no "percent of plan", no comparison with a published vendor compression number.

## Agent bench (later)

Do not start this until Phase 1 has been approved, implemented, and used on one real Owlog Labs repository. The gate from the research note stands: if five repeats of the bugfix, the explanation, and the cross-agent checkpoint show no quality gain and no observable drop in reads or tokens, do not add MCP or embeddings.

When it starts:

- Same agent binary, same model, same task, same tree. One factor changes: stub and `owlog recall` present or absent.
- Pin `claude`  and `codex` versions in the result file. On this machine those were 2.1.121 and `codex-cli 0.174.0` at audit time. Re-read them on the day of the run.
- Cursor, Windsurf, Gemini CLI, and OpenCode are not on `PATH`. Skip them. Do not mark them as zero.
- Five repeats minimum. Record median, minimum, and maximum. Keep failed runs. Do not replace a failure with a quiet retry.
- Persistent agent memories (Claude auto memory, Codex memories, any ChatGPT memory) must be off or pointed at an empty directory. Otherwise the second run is contaminated. Confirm that in the result file. If it cannot be confirmed, the quality comparison is `unobservable`.
- Score with tests for code tasks. For the explanation task, freeze the rubric first: facts that must appear, and the decoy fact that must not.
- Sample agent RSS with `ps -o rss,pcpu -p <pid>` only if the harness started the process. Record Owlog's RSS separately. `/usr/bin/time -l` is allowed when Owlog is the parent. Do not use Docker.
- Transcripts stay outside git unless they have been read for secrets.

Result keys, one object per run:

```text
agent
agent_version
model
arm: baseline | owlog
task
success: true | false | unobservable
wall_time_s
input_tokens: number | unobservable
output_tokens: number | unobservable
cached_tokens: number | unobservable
reasoning_tokens: number | unobservable
tool_calls: number | unobservable
repeated_file_reads: number | unobservable
stub_chars
recall_chars
token_estimate
token_method: chars/4
peak_rss_mb: {agent, owlog} | unobservable for the agent
subscription_meter: unobservable
```

Estimates and provider counts stay in different keys.

### Tasks, when the fixture exists

The ids match the research note. Phase 1 implements none of them.

| Id | Task | Phase 1 status |
| --- | --- | --- |
| T1 | New project, stub present, one function | Not run |
| T2 | Resume from a checkpoint record | Not run. `checkpoint` is only a record type |
| T3 | Known bug | Not run |
| T4 | Missing feature | Not run |
| T5 | Explain the tree without the decoy | Not run |
| T6 | Second agent uses the checkpoint | Not run. This is the memory gate |
| T7 | Checkpoint only, no transcript | Not run |
| T8 | Skill suggestion | Not run. Phase 1 has no skill command |

## Phase 6 command output

Measured on 2026-12-06 in a temporary fixture, not in a provider session. Eight agent-observed historical notes, one user-confirmed decision, and one checkpoint. Complete command stdout, including headers:

| Command | Characters | chars / 4 |
| --- | ---: | ---: |
| `checkpoint latest` | 1416 | 354 |
| `checkpoint handoff` | 629 | 157 |
| `recall` for the one confirmed decision | 358 | 89 |
| `recall --include-observed` for the historical notes | 1557 | 389 |

`chars / 4` is a rough estimate. Provider token use was not measured. The handoff is larger than one targeted recall and smaller than the repeated historical recall. Checkpoints are not inserted into `AGENTS.md` or `CLAUDE.md`. T1–T8 were not run.

## What this plan refuses to claim

- A smaller `token_estimate` is not a lower Claude or Codex bill.
- Cached provider tokens, if some future log shows them, still occupy the context window.
- One transcript is not a result.
- Hit rate on the 20-record lexical set is not semantic search quality.

## Phase 6.1 local lifecycle microbenchmark

Measured on 2026-12-06 with nine fresh Python processes per row, in one temporary Git repository. No provider session ran. Codex `Stop` prints `{}` so a handler does not look like a failed empty script. That body is 3 characters plus the trailing newline the CLI adds, and the table counts the newline.

| Simulated event | Median | Maximum | Stdout of the sampled call |
| --- | ---: | ---: | ---: |
| Invalid JSON on Codex `Stop` | 113.44 ms | 179.69 ms | 3 characters |
| Codex `Stop` with no repository change | 108.26 ms | 174.08 ms | 3 characters |
| Codex `Stop` after one tracked file edit | 112.06 ms | 207.92 ms | 3 characters |
| Repeated Claude `SessionStart` in the same session | 111.89 ms | 128.05 ms | 0 characters |

One separate first Claude `SessionStart`, after `checkpoint save`, printed 413 characters of JSON. The reference inside it was under the 1,400-character cap. Peak `ru_maxrss` across these child processes was 34,029,568 bytes on macOS. `AGENTS.md` and `CLAUDE.md` stayed 1,006 characters each, 2,012 combined. This phase added no always-loaded instruction text. These timings are process startup plus local Git inspection. They are not provider token use and not a claim about subscription cost.
