# Context optimization

Phase 3 decides how much Owlog text to add. It does not trim an agent's own file reads or reasoning. The contract is [../specifications/phase-3-context-optimization.md](../specifications/phase-3-context-optimization.md).

Use the launcher in this checkout. `owlog` is not on `PATH`.

```text
/path/to/OwlogBrain/bin/owlog context plan "fix the login bug"
/path/to/OwlogBrain/bin/owlog context plan "reindent the function"
/path/to/OwlogBrain/bin/owlog recall --path /path/to/project --profile bugfix "login timeout"
/path/to/OwlogBrain/bin/owlog recall --path /path/to/project --session alpha "login timeout"
/path/to/OwlogBrain/bin/owlog context reset --session alpha
/path/to/OwlogBrain/bin/owlog context inspect --path /path/to/project --query "search"
/path/to/OwlogBrain/bin/owlog context stats --path /path/to/project
/path/to/OwlogBrain/bin/owlog remember --project --path /path/to/project --source agent --type fact --title "short title" "one or two sentences"
```

## When to call what

Call nothing for formatting, a calculation, or a task whose facts are already in the conversation. The managed instruction says the same thing.

Use `context guide` if you need command syntax. Each managed file carries the essential project and safety rules, so routine use begins without an extra documentation read or help call.

When the task already names the note, recall a few of those content words and skip `context plan`. Call `context plan` once when the words are unknown and the task depends on a past decision, constraint, bug, or unfinished phase. If it prints `retrieve: no`, stop. If it prints `retrieve: yes`, call `recall` once with the printed budget, max records, and a few of the query words. The plan query is at most three words. Do not also call `inspect` and `stats` for that same simple task.

Call `context inspect` only when the plan prints `code: yes` and the agent's own file search is not enough. The output is paths, sizes, and, for small Python files, top-level symbol names. `--excerpt` is optional and short.

Call `context stats` when you want the instruction size and the measurement counts. It always prints provider tokens as `unobservable`.

## Sessions

Pass `--session` with an id you choose, such as the conversation id, when you want a repeated recall to skip notes already printed. After the agent compacts its context, run `context reset --session <id>`. Owlog does not know that a compaction happened. A skipped recall prints `session_skipped` on stdout and does not fill the gap with a weaker note.

## Provenance

A person omits `--source`. An agent passes `--source agent`. Those notes are `observed` and are left out of the next recall unless `--include-observed` is set. Stderr prints the pair that was stored. The CLI cannot detect the caller, so the flag is the whole control. Storing the same sentence again as the user creates a separate confirmed note. It does not upgrade the observation.

## What the numbers mean

`token_estimate` is `chars / 4`. It is not a provider bill and not a subscription saving. A smaller recall that dropped a needed note is not a saving. A record cap keeps notes that tie on title and coverage, and the character budget still stops the list.
