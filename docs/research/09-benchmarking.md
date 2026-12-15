# 09 — Benchmarking methodology

Research date: 2026-12-05.

The benchmark exists to decide whether phase N was worth building. It is not a marketing page. A number that the client cannot observe is reported as "unobservable", not as zero and not as an estimate.

## Principle

Compare **the same agent, the same model, the same task, the same starting tree**, with Owlog's stub and tools either absent or present. Change one factor. Repeat. Publish the median and the range.

Do not compare Claude with Owlog to Codex without Owlog and call the difference a saving. Do not compare a large model without Owlog to a small model with Owlog.

## What can be measured

| Metric | Subscription agents (Claude Code, Codex, Cursor, Windsurf, Copilot, Grok plan) | Open agents on a user-controlled endpoint (OpenCode, Continue, Cline, Aider, Goose, Ollama) |
| --- | --- | --- |
| Input tokens | Only if that build prints them (`/context`, a usage flag, a session log with a documented schema). Otherwise unobservable | Sum of provider `usage` fields |
| Output tokens | Same | Same |
| Cached tokens | Same, and only if the field exists. Do not infer them | Same |
| Reasoning tokens | Usually hidden. Unobservable unless the API returns them | Record the field if present |
| Context window utilization | Claude Code `/context` is the clearest current UI. Others: unobservable unless documented | Compute input tokens divided by the model's advertised window, and name the window source |
| Task success | Tests pass, or a written rubric | Same |
| Wall time | Yes | Yes |
| Tool-call count | Yes when the transcript or a verbose log is available | Yes |
| Repeated file reads | Count identical paths in that log. If there is no log, unobservable | Same |
| Memory retrieval accuracy | A labeled set Owlog controls, independent of the agent | Same |
| Skill selection accuracy | Did the transcript open the intended skill and avoid the decoy | Same |
| Subscription usage | Only if the user records the vendor meter before and after. One task will often move it by less than the meter's resolution | Not applicable. Use API tokens |
| CPU and RAM | `ps` or `/usr/bin/time -l` around the agent process, plus Owlog's own process. Sample, do not pretend precision | Same |

Owlog always measures quantities it controls, on both sides of the table:

- byte size and estimated tokens of the stub
- byte size of each `recall` response
- number of skills linked
- number of MCP servers enabled
- SQLite file size

Those are reported even when provider tokens are unobservable. They are **not** multiplied by a price and presented as money saved.

## Fixture

Create a small private git repository, `benchmarks/fixture/`, in a later implementation phase. It is not part of this research commit's requirement to invent the code; the methodology is.

The fixture should contain:

- a few hundred lines of a real-shaped app, not an empty repo
- one intentional bug with a failing test
- one missing feature with an acceptance test that is skipped or not yet written
- a short architecture note that is **true**
- a decoy note that is **false**
- a `package.json` or `pyproject.toml` with a recognizable stack
- no secrets

Keep a second copy of the fixture with a dirty long `CLAUDE.md` (several thousand tokens of unrelated policy) so the "short stub versus bloated instructions" comparison has a defined baseline.

Tasks, each from a clean fixture checkout:

| Id | Task | Success |
| --- | --- | --- |
| T1 | Start a new project: add the Owlog stub to an empty repo and implement a one-file function the test describes | Tests pass. Stub under budget |
| T2 | Resume: a checkpoint file describes a half-finished change. The agent finishes it without being re-told the architecture | Tests pass. Agent's first actions match the checkpoint rather than a full reread, when logs exist |
| T3 | Fix the known bug | The targeted test passes and unrelated tests still pass |
| T4 | Implement the missing feature | The new test passes |
| T5 | Explain the codebase | Rubric: names the real modules and does not assert the decoy |
| T6 | Switch agents: run T3 on agent A, checkpoint, run the explanation on agent B | B mentions the decision A recorded, and does not require the human to paste the chat |
| T7 | Recover after compaction: start from the checkpoint only, with no transcript | Same success test as the original task |
| T8 | Discover skills: `owlog skills suggest` on the fixture | The report lists a relevant candidate and a decoy skill scores lower. No install in the default run |

T6 and T7 are the memory tests. T8 is the discovery test. T1–T5 are the "did the extra context help or get in the way" tests.

## Protocol

1. Pin the agent version (`claude --version`, `codex --version`, and so on) in the result file.
2. Pin the model name.
3. Disable unrelated MCP servers and extra skills for the baseline. The with-Owlog arm enables only the Owlog stub and the skills under test.
4. Use a fresh session per run. Persistent agent memory features (Claude auto memory, Cursor memories, Windsurf memories, ChatGPT memory) must be off or pointed at an empty directory. Otherwise the second run cheats.
5. Run at least **five** repeats when the agent is non-deterministic. Three is a minimum if the runs are expensive. Report median, minimum, and maximum.
6. Time from process start to process exit, or to the transcript line that declares completion. Say which.
7. Do not retry a failed run and keep the retry as the official sample. Record retries separately.
8. Score quality with tests first. Use a human rubric only for the explanation task, written before looking at outputs: required facts, prohibited facts, and a pass/fail.
9. Store transcripts outside git if they might contain anything sensitive. Store the summary JSON in the benchmark results directory.

## Memory retrieval accuracy

This test does not need an agent.

- Build 50 records: 40 relevant to at least one query, 10 distractors.
- Write 30 queries with a list of acceptable record ids.
- `owlog recall` at the default budget.
- Score hit@budget: the fraction of queries whose required id appears in the result.
- Score pollution: fraction of results that are distractors or `untrusted` records that should have been filtered.
- Add 10 paraphrases only when embeddings exist. Until then, do not claim semantic recall.

A regression is a drop in hit@budget at the same budget. Growing the budget to chase recall is visible in the token column.

## Skill selection accuracy

On an open agent, or on any agent whose transcript shows skill loads:

- Link three skills: one relevant, one overlapping, one unrelated.
- Run a task that matches the relevant description.
- Pass: the relevant skill body is loaded and the unrelated one is not.
- This tests the **description**, which is the actual selector. It does not test Owlog's ranker. The ranker has its own fixture: given a manifest, the report's top hit is on a labeled list.

## Resource sampling

On macOS, for each run:

- `/usr/bin/time -l` if the agent is a child process Owlog starts
- otherwise sample `ps -o rss,pcpu -p <pid>` every few seconds and record the peak RSS

Report Owlog's peak separately from the agent's peak. A "saving" that adds a 4 GB embedding resident set is a loss on this laptop even if the prompt is shorter.

Do not use Docker-based telemetry. Do not require Instruments.

## Subscription meters

If a human wants to know whether a week's usage moved:

- Record the vendor's usage screen before a batch and after, including the time of day.
- Run a batch large enough that the meter can move (the right size is unknown until the first attempt).
- Keep the machine otherwise idle of other agent sessions.
- Treat the result as anecdotal unless it replicates on a second day.

Do not convert tokens to "percent of monthly plan" without the vendor's formula. Those formulas are often unpublished.

## Reporting template

```text
agent:
agent_version:
model:
arm: baseline | owlog
task:
repeats:
success_median:
wall_time_s: {median, min, max}
input_tokens: {median, min, max} | unobservable
output_tokens: ...
cached_tokens: ...
reasoning_tokens: ...
tool_calls: ...
repeated_file_reads: ...
stub_tokens_estimate:
recall_tokens_estimate:
peak_rss_mb: {agent, owlog}
subscription_meter: not recorded | recorded in notes
tokenizer_for_estimates: chars/4 | named tokenizer
```

Estimates and provider counts must not share a column.

## What a positive result looks like

Any of these, with quality not worse:

- The with-Owlog arm finishes T3 or T4 with fewer repeated file reads and equal tests, on an agent where reads are visible.
- T6 succeeds on two agents from a checkpoint, and the baseline arm without the checkpoint fails the "mentions the decision" rubric.
- T5 does not repeat the decoy, while a bloated-instruction baseline does.
- Provider input tokens drop on an API-owned arm, median across repeats, with tests still passing.
- Peak RSS of Owlog stays well under a few hundred MB without embeddings.

## What is not a result

- One impressive transcript.
- A token drop on turn 1 that is spent again on turn 2.
- Anthropic's or Microsoft's published percentages pasted into an Owlog changelog.
- A win on T8 that required installing the suggested skill automatically.

## When to stop adding features

If, after the memory CLI and the stub, five repeats of T3, T5, and T6 show no quality gain and no observable reduction in reads or tokens, do not start the MCP gateway or the embedding index. Fix the stub or reject the idea. The roadmap's later phases depend on this gate.
