# Phase 6 — Automatic checkpoints and session continuity

Status: Implemented in this commit. Phase 7, MCP, has not started.
Date: 2026-12-06.

Phase 5 is local commit `19342107bb20c9710a1284f563af1cce7208de91`. This phase adds a project checkpoint so a fresh agent can resume without the previous transcript. It does not store a conversation. It does not start a background service. It does not call a model or a paid API.

`AGENTS.md` and `CLAUDE.md` are not expanded. Checkpoint text is loaded only when an agent runs `checkpoint latest` or `checkpoint handoff`.

## Schema

Version 1. Unknown scalars stay the string `unknown`. Lists that were not supplied are empty.

| Field | Source |
| --- | --- |
| `project_id`, `checkpoint_id`, `created_at`, `schema` | Owlog |
| `git.commit`, `git.branch`, `git.status`, `relevant_files` | Repository inspection. Provenance `repository` |
| `phase`, `current_task`, `completed`, `incomplete`, `pending_decisions`, `blockers`, `architecture_decisions`, `known_bugs`, `test_commands`, `test_results`, `next_action`, `agent_source` | Text passed to `save`. Provenance `agent-observed` |
| `approved_decisions` | Text passed with `--approved`. Provenance `caller-reported` |

`git.status` is `clean`, `dirty`, or `unknown`. A clean tree is not a test result. `test_results` are stored only when the caller passes `--test-result`. Each result says Owlog did not run the command. `agent_source` is `codex`, `claude`, `grok`, or `unknown`. There is no default agent.

A relevant file is a relative path inside the project. Owlog records `sha256` for a regular file up to 256 KiB. A newly supplied oversized or unsupported file is refused. Legacy size-only entries are treated as unknown. A missing path is stored as `present: false`. Symlinks and paths that escape the project are refused.

## Commands

`owlog` is not on `PATH`. The launcher is `bin/owlog`.

```text
bin/owlog checkpoint save --path <project> --phase <phase> --task <task> --completed <item> --incomplete <item> --pending <item> --approved <item> --blocker <item> --file <relative> --architecture <item> --bug <item> --test-command <command> --test-result "<command> :: <observed result>" --next <action> --agent grok
bin/owlog checkpoint latest --path <project> --budget-chars 2400
bin/owlog checkpoint list --path <project>
bin/owlog checkpoint handoff --path <project> --budget-chars 2400
```

`--json` prints one JSON object. Repeat the list flags for more than one item. `--approved` stores `caller-reported` text. Owlog cannot prove a person confirmed it. It is not user-confirmed memory and it is not an installation approval. The other narrative fields stay agent observations. Durable user-confirmed memory is still `owlog remember --source user`.

`save` does not run project commands, tests, or Git hooks beyond the existing read-only Git inspection (bounded Git metadata, status, and index inspection). It does not read environment variables into the checkpoint. Credential-like text is refused and nothing is written.

## Retrieval budget

`latest` and `handoff` keep fields in this order until the JSON reaches `--budget-chars` (default 2400, minimum 400):

1. Phase, current task, and agent source.
2. Incomplete work, blockers, next action, and pending decisions.
3. Approved decisions.
4. Git state and relevant files.
5. Test commands and observed results.
6. Completed work, architectural decisions, and known bugs.

Lower-priority fields are named in `omitted`. The status line remains. Historical checkpoint bodies are not copied into `latest`.

`handoff` is that same view as a short text block. It includes the untrusted-data banner, the pending work, the Git state, and the staleness reasons. It does not call `recall` and does not attach unrelated project memory. It does not launch another agent.

## Staleness

`latest` compares the saved Git commit, branch, and clean/dirty status with the repository at read time. It also checks each relevant path. A missing file, a changed SHA-256, or a changed size is a reason. When both sides are dirty, Owlog compares a bounded fingerprint of the inspected Git status entries and separate digests for staged, unstaged, untracked, and deleted entries. The same dirty tree stays current. A changed digest marks the checkpoint stale. Separately declared relevant files can get their own staleness reasons. Sensitive, oversized, unsupported, or racing inputs leave the fingerprint `unknown`, and the checkpoint stays stale. A complete fingerprint does not prove ignored or unread files are unchanged. Owlog does not store the diff or file bytes. It does not rewrite a checkpoint from inference. The files in the repository remain authoritative.

## Retention

Each project keeps at most 20 checkpoint files under `~/.owlog/projects/<project-id>/checkpoints/items/`. `current.json` names the current id. After a successful save, older item files beyond the cap are deleted. The current id is not deleted. This does not delete Markdown memory. A user-confirmed decision that must survive the cap belongs in `owlog remember --source user`.

Writes take the existing `~/.owlog/.lock` writer lock. The item file and `current.json` are replaced with the existing atomic helpers. A leftover `.partial-*` or `*.owlog-tmp` file in the items directory is removed on the next save. A current pointer that is missing, unreadable, or not schema 1 is `status: invalid`. Owlog does not promote some other history file into current.

## Memory

Checkpoints are not memory notes. Default `recall` does not search them. The older Markdown type named `checkpoint` is a memory record and is unrelated to this store. Phase 6 does not write that type. A new save changes the current pointer and leaves older item files as history until retention deletes them. `list` marks one row `current`. Agent observations in a checkpoint are not written with `remember` and are not promoted to `trust: confirmed`.

## Automatic triggers

No hook is installed. Global agent configuration is not modified. Automatic checkpoint creation was not verified. The supported action is the manual command above. A hard crash or an unexpected process exit is not a moment Owlog can save a checkpoint.

Documented hook names, read from vendor docs and not installed:

| Agent | Documented events that could precede a manual or future hook | What this phase did |
| --- | --- | --- |
| Grok | `Stop` on genuine turn completion, `PreCompact` before compaction, `SessionEnd` when a session ends, `StopCancelled` on interrupt. Source: the installed user guide `~/.grok/docs/user-guide/10-hooks.md`. Project hooks would live in `<project>/.grok/hooks/*.json` and require folder trust. | Not installed. `Stop` does not fire on a hard crash. An interrupt fires `StopCancelled` or nothing. A completed bash-mode command raises no turn-end `Stop`. |
| Codex CLI | Official local Codex hooks include `Stop`, `PreCompact`, `PostCompact`, `SessionStart`, and `SessionEnd`. Locations include `$CODEX_HOME/hooks.json` and a trusted project's `.codex/hooks.json`. Source: `https://developers.openai.com/codex/hooks/` as fetched on 2026-12-06. | Not installed. Codex Desktop was not verified separately from that page. |
| Claude Code | Official hooks include `Stop` when Claude finishes responding, `PreCompact` before compaction, and `SessionEnd` when a session terminates. `Stop` does not fire on a user interrupt. Source: `https://code.claude.com/docs/en/hooks` as fetched on 2026-12-06. | Not installed. Claude Desktop was not present in the earlier Phase 5 check. |

There is no documented hook that means "the user approved a skill." Phase 6.1 can register a project hook, and that hook does not call `checkpoint save`. It was not applied in this repository. See [phase-6.1-lifecycle.md](phase-6.1-lifecycle.md).

## Grok instruction loading

The installed guide `~/.grok/docs/user-guide/12-project-rules.md` says startup loading of `AGENTS.md` requires folder trust (`--trust` or an interactive grant). Grok also loads `CLAUDE.md`, `Claude.md`, and `CLAUDE.local.md`, and with Claude compatibility it loads `.claude/CLAUDE.md`. Files are ordered from the repository root to the working directory. This continued session is not a fresh session, so the earlier miss was not reproduced here and automatic activation is not verified.

User verification, without changing trust settings:

1. From the OwlogBrain repository root, run `grok inspect` and see whether `AGENTS.md` and `CLAUDE.md` are listed.
2. If they are absent, the folder is not trusted or the working directory is outside the walk from the repository root. Trust is `--trust` or an interactive grant. This phase did not change that setting.
3. Do not treat a continued session as evidence that a new session loaded the files.

## Security

Checkpoint text is untrusted reference data. The handoff starts with a banner that it is not an instruction, a permission grant, or an installation approval. A checkpoint cannot approve a skill, write global agent configuration, or override a user decision. Tests cover project isolation, symlink projects, path traversal, symlinked relevant files, credential refusal, prompt-injection text, concurrent saves, interrupted temporary files, an invalid schema, oversized input, staleness, and the boundary with confirmed memory.

## Tests

`tests/test_checkpoint.py` is a simulated handoff: one save, a second reader with no transcript, a Git change, a new checkpoint, and a check that the old task is not current. It is not a verified Codex, Claude, or Grok session. The full suite is `python3 -m unittest discover -s tests`.

The legacy `--approved` option records a caller’s claim. Anyone running as the same local user can pass it or change the store. It cannot demonstrate consent, create skill installation approval, or grant permissions. Dirty state comparisons use bounded content and index fingerprints of eligible Git-reported paths. Unsupported, sensitive, oversized, or racing inputs yield unknown coverage and conservative staleness. Checkpoints store only digests, never diffs or file contents.

The manual semantic checkpoint contract remains in use for Phase 6.1. See [the lifecycle specification](phase-6.1-lifecycle.md) for the separate mechanical event file and bounded session-start output.
