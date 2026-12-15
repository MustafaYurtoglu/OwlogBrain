# Phase 8 — Local benchmarks

Status: Implemented locally on 2026-12-09. Not committed. Phase 9 is not started.
Command: `owlog benchmark run`

## Categories

| Category | Meaning |
| --- | --- |
| A | Deterministic local measurement on a synthetic project |
| B | Simulated workflow. Not a provider session |
| C | Actual provider measurement |

T1–T8 from [09-benchmarking.md](../research/09-benchmarking.md) stay category C and `not-run`. Their definitions were not replaced. A local skill or MCP fixture is a separate category A row.

`token_estimate` is `chars // 4`. The report fields `provider_tokens` and `subscription_usage` are the string `unobservable`. A smaller character count is not a saving when a required fact is missing.

## What the command records

The JSON envelope records the Owlog version, git commit, Python version, operating system, wall-clock time, peak `ru_maxrss`, parent-process network attempts, and the instruction size of one file and of both files. Each scenario records its identifier, category, fixture size when it has one, output characters, rough token estimate, expected facts, retrieved markers, missing facts, irrelevant facts, and success.

Scales are 10, 50, 100, 500, and 1,000 records unless `--scale` selects a subset. Each scale is a new temporary project. The maximum is 1,000. Lifecycle samples default to 7 and must be from 1 to 20.

## Boundaries

The harness creates `tempfile.mkdtemp(prefix="owlog-bench-")` and deletes it. A path part named `an external multi-package pilot project` or `other external local projects` is refused. Remember and recall use that temporary home. The parent process replaces `socket.create_connection` and `socket.getaddrinfo` so an accidental socket is counted and refused. Child processes are not covered by that patch. The measured child commands are local `git` and `python -m owlog`. Online skill and MCP rows use recorded fixture transports and do not install a skill or start a server.

The harness does not write `~/.owlog`, `~/.grok/config.toml`, or another global agent file. `mcp diff` receives an empty temporary user home.

## Manual A/B plan

This plan is not executed in Phase 8. It needs a later approval and a person at the keyboard. Do not point it at an external multi-package pilot project or other external local projects.

Use two fresh synthetic repositories with the same bug, the same missing feature, the same architecture note, and the same decoy note. Pin one agent binary, one model, and one reasoning setting. Turn persistent agent memory off or point it at an empty directory. Change one factor:

- Arm A: no Owlog stub and no `owlog` commands.
- Arm B: the project stub and the Owlog commands the task needs.

Tasks, scored before looking at the transcripts:

1. Fix the known bug. Pass: the targeted test passes and the other tests still pass.
2. Add the small feature. Pass: the new test passes.
3. Recover an interrupted task from a checkpoint, with no transcript. Pass: the same test as the interrupted task.
4. Follow the historical architecture decision and ignore the decoy. Pass: the change matches the approved decision and does not implement the decoy.
5. Continue another agent's unfinished task. Pass: the second session names the pending work and the approved decision.

Run three repeats of each task on each arm when the runs are expensive. Five repeats is the research minimum when they are affordable. Do not replace a failed run with a quiet retry. Estimated session count for the three-repeat set: 5 tasks × 2 arms × 3 repeats = 30 sessions. The five-repeat set is 50 sessions. Record provider tokens only from a documented usage surface. If that surface is off, write `unobservable`.

## Phase 9

Phase 9 is not part of this command. The labeled misses that would justify a later semantic index are the paraphrase, the synonym, the ambiguous word `index`, and the superseded token whose replacement does not share that token. Default recall must keep working if that index is absent.
