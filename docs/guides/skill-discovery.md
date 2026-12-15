# Skill discovery

Phase 4 reports candidate skills. It does not install them. The contract is [../specifications/phase-4-skill-discovery.md](../specifications/phase-4-skill-discovery.md). Installation is a later, separate command sequence in [skill-installation.md](skill-installation.md). A `recommend: yes` row is still not approval.

Use the launcher in this checkout. `owlog` is not on `PATH`.

```text
/path/to/OwlogBrain/bin/owlog skills suggest --path /path/to/project
/path/to/OwlogBrain/bin/owlog skills suggest --path /path/to/project --task "add a test runner" --agent codex --json
/path/to/OwlogBrain/bin/owlog skills suggest --path /path/to/project --online --limit 5
/path/to/OwlogBrain/bin/owlog skills suggest --path /path/to/project --online --url https://github.com/anthropics/skills
```

## When to call it

Call it when you are choosing a skill for a project and you can read a report. Do not call it on every turn. Do not call it for formatting, a calculation, or a fact already in the conversation.

The default is offline. Offline output lists the detected stack and says that no network search ran. It does not invent repositories. `--online` is the opt-in for the public GitHub read. `--offline` and `--online` cannot be combined.

## How to read a row

`recommend: yes` means the score is positive, the skill matches a detected technology or the task, the static scan found no blocker, the license name is in the permissive list, and there is no duplicate. A possible overlap is `review`. `no` means a blocker, a confirmed duplicate, or a zero score.

`action: report-only` is on every row. Exit code 0 means the report was printed. It does not approve an install.

`score` is the sum of the documented parts minus an overlap penalty. A missing fact is `unknown` and adds no points. `stars` are shown and are not part of the score. Security status is separate from the score. A high score does not override `blocked`.

`context_token_estimate` is `chars / 4` for `SKILL.md` only. Supporting files and scripts are counted apart and are not treated as always-loaded instructions. Provider tokens are `unobservable`.

## What stays on this machine

Online requests send detected technology names and an allowlisted task category, plus the literal `SKILL.md`, to `api.github.com`. Free-form task words stay on this machine. The report prints the exact query. A credential-shaped task is refused, and that regex does not guarantee privacy.

`--budget quick` is the default: 8 requests and 20 seconds. `standard` is 16 requests and 45 seconds. `deep` is 32 requests and 90 seconds. There is no unlimited mode.

A repository search is followed by a commit lookup, one Git tree listing addressed by tree SHA, and raw `SKILL.md` reads addressed by commit SHA. The report lists repository, branch, commit SHA, tree SHA, blob SHA, and content SHA-256 separately. Approved hosts are `api.github.com`, `raw.githubusercontent.com`, and `github.com`. Other hosts, localhost, and private addresses are refused. `skills.sh` requires a token and is not called.

The command writes nothing to the project and nothing to `~/.owlog`. It can read local `SKILL.md` metadata to detect duplicates. It does not change those files.

an external multi-package pilot project and other external local projects are refused.
