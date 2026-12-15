# Phase 6.1 — Project-local lifecycle integration

Status: Included in the Phase 6.1 local commit. Hooks were not applied to Owlog Brain. Phase 7, MCP, has not started.
Date: 2026-12-06. Re-checked 2026-12-09.

Phase 6 is local commit `abe63dd2d5cb8eb084017e44c2cb50b712e2b6f2`. This phase adds an optional project hook that records mechanical repository metadata and, where the vendor documents it, returns a bounded checkpoint reference. It does not call a model. It does not start a background service.

## What was verified, and what was only read

Installed commands observed on this machine:

| Agent | Version command | Project file this phase can write | Events in the generated file |
| --- | --- | --- | --- |
| Codex CLI | `codex-cli 0.174.0` | `.codex/hooks.json` | `SessionStart`, `Stop`, `PreCompact`, `PostCompact`, `SessionEnd`, `Interrupt` |
| Claude Code | `2.1.121 (Claude Code)` | `.claude/settings.json` | `SessionStart`, `Stop`, `PreCompact`, `PostCompact`, `SessionEnd` |
| Grok | `grok 1.0.104 (c886b8920efa)` | `.grok/hooks/owlog.json` | `SessionStart`, `Stop`, `StopCancelled`, `PreCompact`, `PostCompact`, `SessionEnd` |
| Codex Desktop | Not independently verified | None | None |

Sources read, not executed as live agent hooks:

- Grok: installed guide `~/.grok/docs/user-guide/10-hooks.md`. A present `args` array runs `command` with no shell. `SessionStart` reads a top-level `systemMessage` and is not documented as injecting `additionalContext`. `Stop` can block; Owlog does not emit `decision: block`. Reasons `channel_closed` and `shutdown` are the session-end `Stop`. `end_turn` is a completed turn. `PreCompact` is not blocking and its `systemMessage` is not shown. `StopCancelled` cannot block.
- Claude Code: `https://code.claude.com/docs/en/hooks` fetched 2026-12-06. `SessionStart` can add `hookSpecificOutput.additionalContext`. Plain stdout on `SessionStart` is also context, so Owlog prints JSON only. `PreCompact` can block on exit 2, and stdout on exit 0 becomes compaction-summary instructions, so Owlog prints nothing and exits 0. `Stop` fires when Claude finishes a response, not only when a user task is done, and does not fire on user interrupt.
- Codex CLI: `https://learn.chatgpt.com/codex/hooks.md` fetched 2026-12-06. `command` is a shell string. There is no `args` field on that page. `SessionStart` `additionalContext` is extra developer context, and plain stdout is also added. `Interrupt` output cannot prevent the interrupt. Default timeout for `Interrupt` is 1 second and the maximum is 3. `continue: false` on compaction stops compaction, so Owlog does not send it. A written hooks file still needs Codex hook trust review before it runs.

No Codex, Claude, or Grok process was started to prove a hook ran. Tests call the dispatcher with fixture JSON and are labeled simulated.

Grok's camelCase `hookEventName` values `session_start`, `stop`, and `session_end` appear as examples in the installed guide. `stop_cancelled`, `pre_compact`, and `post_compact` follow that snake_case pattern and were not copied from a captured payload. If a real payload sends a different camelCase name, the handler rejects it and writes nothing.

## Semantic and mechanical records

`checkpoint save` remains the only writer of the semantic checkpoint (`current.json` and `items/`). Its narrative fields are agent observations. `--approved` stays `caller-reported`. A hook never calls `save`.

A lifecycle event writes `~/.owlog/projects/<id>/checkpoints/mechanical.json` when the event or the inspected Git facts changed. The file stores the event name, agent, hashed session id, Git facts, and the current semantic checkpoint id. It does not store a transcript, a diff, `compact_summary`, or `last_assistant_message`. The note in the file says Git metadata is not a task summary.

If the event has no semantic summary, the previous semantic checkpoint stays in place. A later Git-only refresh does not overwrite it.

Grok `Stop` with `reason` `end_turn` is `task-complete`. `channel_closed` and `shutdown` are `session-end`. Any other Grok `Stop` reason is ignored. Claude and Codex `Stop` are treated as a turn boundary and are deduplicated when the inspected repository facts are unchanged. That is not a claim the user's task finished.

## Automatic checkpoint policy

A new semantic checkpoint is not written after a trivial turn. The handler refreshes mechanical facts when the commit, branch, or dirty fingerprint changed, on compaction, on interrupt, and on session end. An unchanged turn with the same fingerprint does not rewrite the file. Unknown fingerprint coverage stays unknown and does not prove the tree is unchanged. The same OS user can still edit both JSON files. Neither file grants a permission or an installation approval.

## Pre-compaction

Where the event is one this phase configures:

- The semantic checkpoint is left as it is.
- Mechanical Git facts are refreshed.
- The event name records that compaction is imminent (`pre-compact`) or has been reported (`post-compact`).
- `pre-compact` clears the lifecycle recall marker for that session.
- If the session id matches `^[A-Za-z0-9_-]{1,64}$`, `pre-compact` also deletes that id's manual recall dedup file. A session id outside that pattern is skipped and marked `dedup_reset: skipped`.
- Codex `SessionStart` with `source` `compact` does the same reset. Grok compaction does not fire `SessionStart`.

Claude `PreCompact` prints no stdout. Codex compaction events print `{}` and do not set `continue`. A write failure still exits 0. Compaction is not blocked because a checkpoint could not be written. Owlog does not summarize the conversation.

## Session-start recovery

Claude and Codex `SessionStart` return one JSON object with `hookSpecificOutput.additionalContext` when a valid current checkpoint exists. The text is capped at 1,400 characters, starts with an untrusted-reference banner, and includes status, task, next action, and staleness reasons. It does not include checkpoint history or other project memory. The same session and checkpoint id are not injected again until compaction resets that session.

If no checkpoint exists, the same agents get a short untrusted notice and the manual command. That notice does not invent a task.

Grok `SessionStart` returns `{"systemMessage": "..."}` with the manual command. The installed guide does not document `additionalContext` for `SessionStart`. A hook file is not evidence that Grok injected the checkpoint into the model.

Manual command:

```text
bin/owlog checkpoint handoff --path <project>
```

## Hook management

```text
bin/owlog hooks status --path <project> --agent grok
bin/owlog hooks preview --path <project> --agent grok
bin/owlog hooks apply --path <project> --agent grok --decision explicit
bin/owlog hooks remove --path <project> --agent grok --decision explicit
```

Preview writes nothing. Apply and remove require the literal decision `explicit`. Apply merges Owlog handlers into an existing JSON object and keeps unrelated keys and user handlers. It refuses a symlink, a path outside the project, a home directory, a filesystem root, and the global files `~/.codex/hooks.json`, `~/.claude/settings.json`, `~/.grok/config.toml`, and the other global agent configs. It refuses an Owlog command that is already present with different arguments. Codex commands are a single static string and are refused unless every argument is limited to letters, digits, and `._/-`. Grok and Claude use `args`, so the runner starts no shell.

Before apply replaces a file, Owlog stores the previous bytes under `~/.owlog/projects/<id>/hook-rollback/`. Remove restores those bytes when the file still matches what apply wrote. If the file changed later, remove leaves it alone.

`hooks dispatch` is the handler entry point. It is not an approval command. Payloads larger than 64 KiB, invalid JSON, credential-like text, and a `cwd` outside the project produce the agent's empty success body and write nothing. The handler's own deadline is 2.5 seconds. Configured timeouts are 5 seconds for Grok and Claude and 3 seconds for Codex, so an `Interrupt` hook stays inside Codex's 3-second maximum.

## Same-user trust

The person who can write the project and `~/.owlog` can edit a hook file, a checkpoint, or the rollback snapshot. Owlog does not sign them. Folder trust and Codex hook review stay outside Owlog. This phase did not change either one.
