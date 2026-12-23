# Preview and manage local Owlog hooks

Use the repository launcher. It is not on `PATH`. Nothing in this guide starts a provider session. The 2026-12-06 preview did not write a hook file. A later manual Grok apply is recorded in [Observed Grok activation](#observed-grok-activation). Simulated tests and that observation are separate.

```text
bin/owlog hooks status --path <project> --agent grok
bin/owlog hooks preview --path <project> --agent grok
bin/owlog hooks apply --path <project> --agent grok --decision explicit
bin/owlog hooks remove --path <project> --agent grok --decision explicit
bin/owlog checkpoint handoff --path <project>
```

Replace `grok` with `claude`, `codex`, or `antigravity`. `codex-desktop` and `gemini` are not automatic hook choices (Gemini CLI hooks are deferred to manual resume `owlog resume --include-observed` until a local Gemini CLI binary is installed and verified live). Preview is read-only. Apply and remove do nothing unless `--decision` is the literal `explicit`. A preview is not that decision.

Apply adds Owlog's handlers and keeps unrelated JSON keys and other commands. It stops if the same Owlog command is already present with different arguments, if the path is a symlink, or if the target is a global agent config (including `~/.gemini/config/hooks.json`, `~/.gemini/settings.json`, and `~/.agents/hooks.json`). Remove puts back the file bytes from before that apply when the file still matches what Owlog wrote. The copy lives under `~/.owlog/projects/<id>/hook-rollback/`. If you edit the hook file after apply, remove leaves your edit in place.

Grok handlers put the absolute launcher in `command` and pass the remaining arguments in `args`, with a 5-second timeout. Claude and Google Antigravity handlers quote the launcher and its arguments in a single shell command (`shlex.join` on POSIX, Microsoft CRT quoting with metacharacter rejection on Windows; POSIX Antigravity paths also reject control characters and `~`), with a 5-second timeout. Antigravity writes a named `"owlog"` entry into project-local `.agents/hooks.json` with flat `SessionStart` and `Stop` arrays (preserving any other user-owned named hooks) and dispatches strict camelCase protojson (`{"injectSteps":[{"systemMessage":{"systemMessage":"..."}}]}` on `SessionStart` and `{}` on `Stop`). Antigravity CLI (`agy 1.6.3`) `SessionStart` injection and `Stop` `mechanical.json` preservation were live-verified on macOS in an isolated disposable project (Antigravity IDE extensions, Gemini CLI, and Windows remain pending live verification). Codex uses a static command and a 3-second timeout. Codex paths are restricted to letters, digits and `._/-`. Every command is built from the local launcher and project path before dispatch. Preview shows only Owlog's proposed handlers.

Grok can also discover Claude and Cursor hook files. Use manual handoff for other hosts alongside an active Grok hook until duplicate firing is reviewed on the target versions. For an unchanged legacy Claude hook with an Owlog rollback snapshot, use `hooks remove --agent claude --decision explicit` before reviewing the updated preview. [Grok hook discovery](https://docs.grok.com/build/features/hooks).

The handler exits 0. It does not print `decision: block` or `continue: false`. Claude `PreCompact` prints nothing, because that stdout becomes compaction instructions. Failures print the empty success body for that agent so a missed checkpoint does not stop the agent or compaction.

Semantic text still comes only from `checkpoint save`. The hook writes mechanical Git facts beside that checkpoint and does not replace the task, the pending work, or the next action.

## Observed Grok activation

This section is a file observation on 2026-12-09. It is not a simulated test, and it is not evidence that every lifecycle event has run.

The user granted project trust and applied `.grok/hooks/owlog.json`. The file is present and lists six command handlers: `SessionStart`, `Stop`, `StopCancelled`, `PreCompact`, `PostCompact`, and `SessionEnd`. Each `command` is the absolute launcher, with the remaining words in `args`. This session did not run `grok inspect` again. The user reported that `grok inspect` saw `projectTrusted: true` and those six hooks. `grok --version` in this session printed `grok 1.0.106 (f5c6f2a85b5a)`. That version was not the process that created the mechanical file.

`~/.owlog/projects/path-47af74c4f2c91ac8/checkpoints/mechanical.json` exists. Observed fields: `agent` `grok`, `event` `task-complete`, `semantic_preserved` `true`, and `semantic_checkpoint_id` `20261209T083309Z-509d2d`. The stored commit is `4c5554e43d2e24939150326af4ba710700c76622`. The stored Git status is dirty because `.grok/` was untracked. No other lifecycle event name was in that file. `SessionStart`, compaction, and `SessionEnd` are not claimed to have executed.

The hook file contains this machine's absolute project path. `.gitignore` excludes `.grok/hooks/owlog.json` for that reason. The file remains on disk. The hooks were not disabled.

`tests/test_lifecycle.py` checks that a repeated unchanged `Stop` does not rewrite `mechanical.json`. That test is simulated. A live replay was not sent during Phase 7, because the working tree no longer matches the stored Git facts and a replay would be allowed to refresh the file.

## Owlog Brain preview

These commands were run read-only on 2026-12-06. Each reported `status: absent` and `writes: false`. The files `.grok/hooks/owlog.json`, `.claude/settings.json`, and `.codex/hooks.json` were not created.

```text
bin/owlog hooks preview --path /path/to/OwlogBrain --agent grok
bin/owlog hooks preview --path /path/to/OwlogBrain --agent claude
bin/owlog hooks preview --path /path/to/OwlogBrain --agent codex
```

Grok and Claude events: `SessionStart`, `Stop`, `StopCancelled` (Grok only), `PreCompact`, `PostCompact`, `SessionEnd`. Codex adds `Interrupt` and does not use `StopCancelled`.

One Grok handler, as preview printed it:

```json
{
  "type": "command",
  "command": "/path/to/OwlogBrain/bin/owlog",
  "args": ["hooks", "dispatch", "--path", "/path/to/OwlogBrain", "--agent", "grok", "--event", "SessionStart"],
  "timeout": 5
}
```

The Codex `SessionStart` command, as preview printed it:

```text
/path/to/OwlogBrain/bin/owlog hooks dispatch --path /path/to/OwlogBrain --agent codex --event SessionStart
```

Timeout 3. Re-run preview after the launcher or the project path changes. Do not enable these files until you have reviewed that JSON and passed `--decision explicit` yourself.

Expected behavior after a future apply: a documented event runs the local launcher, which may refresh `mechanical.json` and may return a bounded untrusted checkpoint reference. It will not install a skill, edit `~/.grok/config.toml`, or call a model. Overhead on a temporary repository was about 110–210 ms per fresh process and a few hundred characters of stdout. See the benchmark plan. Those numbers are not provider token savings.

To remove a future apply: `bin/owlog hooks remove --path <project> --agent <agent> --decision explicit`. If remove refuses because the file changed, restore or delete that project file yourself. Do not delete unrelated hooks to get there.

Security: the hook runs a local program. The generated command is the Owlog launcher only. A hook payload is data. The same OS user can replace the JSON after apply. Owlog does not change folder trust. Codex still requires its own hook review before a project hook runs. Grok project hooks stay inactive until the folder is trusted.

## Grok instruction loading

`grok inspect --json` was run in this checkout on 2026-12-06. It exited 0 and did not start a model session. It reported `grokVersion` 1.0.104, `cwd` and `projectRoot` as this repository, `projectTrusted` false, and `projectInstructions` empty. `AGENTS.md` and `CLAUDE.md` were not listed. Hooks were an empty list. Global configuration was not modified.

The same read-only command was run again on 2026-12-09. `grok --version` reported `grok 1.0.106 (f5c6f2a85b5a) [stable]`. Inspect exited 0. `cwd` was this repository and `projectRoot` was this repository with a trailing slash. `projectTrusted` was false. `projectInstructions` and `hooks` were empty. Trust settings were not modified. The fresh session's initial context did not include `AGENTS.md` or `CLAUDE.md`. The installed 1.0.106 guide still documents `SessionStart` as reading only a top-level `systemMessage`, and `Stop` reasons `end_turn`, `channel_closed`, and `shutdown`. That reading was not a live hook execution.

The installed guide says startup loading requires folder trust. This inspect result is the observed discovery state. It does not prove what a trusted interactive session loads.

To check again:

1. From the repository root, run `grok --version`.
2. Run `grok inspect --json` and read `projectTrusted` and `projectInstructions`.
3. If instructions are empty and `projectTrusted` is false, a new session is not expected to load `AGENTS.md` until you grant trust yourself with Grok's own prompt or `--trust`.
4. Re-run `grok inspect --json` after that grant and confirm which files it lists.

Until a trusted session has been observed, use `bin/owlog checkpoint handoff --path <project>`.
