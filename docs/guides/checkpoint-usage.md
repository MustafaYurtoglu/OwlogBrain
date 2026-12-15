# Checkpoint usage

Phase 6 stores a small project checkpoint. The contract is [../specifications/phase-6-checkpoints.md](../specifications/phase-6-checkpoints.md). `owlog` is not on `PATH`.

A checkpoint does not replace `remember`. Use `remember --source user` for a fact the user confirmed and that should survive the 20-checkpoint cap.

## Save

```text
/path/to/OwlogBrain/bin/owlog checkpoint save --path /path/to/project --phase 6 --task "write the checkpoint command" --completed schema --incomplete "cover staleness" --pending "retention cap" --blocker "suite not run yet" --file README.md --test-result "python3 -m unittest :: not run by this command" --next "run the suite" --agent grok
```

Add `--approved "the decision the user confirmed"` only when the user confirmed that decision. A preview, a recommendation, and a request to continue are not that flag. `--agent` may be `codex`, `claude`, or `grok`. Omitting it stores `unknown`.

Owlog reads Git itself. Do not pass a commit hash. Do not pass a test result unless you observed it. A clean working tree is not evidence that tests passed.

Use `checkpoint save --id-only` to get a one-line receipt when you already have the submitted details. The default text and `--json` save output still include the full record.

## Read

```text
/path/to/OwlogBrain/bin/owlog checkpoint latest --path /path/to/project --budget-chars 2400
/path/to/OwlogBrain/bin/owlog checkpoint latest --compact --path /path/to/project
/path/to/OwlogBrain/bin/owlog checkpoint list --path /path/to/project
```

`status: stale` means the Git commit, branch, clean/dirty state, or a named file changed. `status: invalid` means the current pointer or its schema cannot be used. `status: absent` means there is no current checkpoint. Owlog does not fill those gaps by guessing.

`--compact` prioritizes the checkpoint ID, status, current task, next action, staleness, and decision provenance within the text budget. Use default text or `--json` for the detailed view.

## What is kept

The current pointer is `~/.owlog/projects/<project-id>/checkpoints/current.json`. Item files live in the `items` directory. At most 20 item files are kept. Deleting an old item file does not delete a memory note. A crashed write leaves the previous current pointer in place. The next save removes leftover temporary files in that directory.

## What save will not do

It will not run tests, shell commands from the checkpoint, or a package manager. It will not copy the conversation. It will not write `~/.codex/config.toml`, `~/.claude.json`, or `~/.grok/config.toml`. It will not approve a skill. It will not create a hook.

The legacy `--approved` option records a caller’s claim. Anyone running as the same local user can pass it or change the store. It cannot demonstrate consent, create skill installation approval, or grant permissions. Dirty state comparisons use bounded content and index fingerprints of eligible Git-reported paths. Unsupported, sensitive, oversized, or racing inputs yield unknown coverage and conservative staleness. Checkpoints store only digests, never diffs or file contents.

Optional lifecycle handlers record a separate mechanical observation and preserve the semantic item. Review the [local lifecycle guide](lifecycle-hooks.md) before creating project hooks.
