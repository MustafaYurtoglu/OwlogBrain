# ADR-003 — Security boundaries

Status: Accepted and implemented for Phase 1. Phase 2 amends the instruction-file rules. Phase 3 amends provenance, `git ls-files`, and bounded project reads. It does not relax secret refusal, symlink refusal, or project isolation.
Date: 2026-12-05. Amended the same day: `--allow-secret` is not implemented. Detected credential-like text is always refused. Amended again for Phase 2: `owlog agents` may edit only the two project instruction files.

## Context

Phase 1 is a local CLI. It does not install skills, start MCP servers, open a network socket, or talk to a model. The threats that still apply are local: a path that escapes the memory root, a symlink that points at a secret, one project's notes appearing in another, a secret copied into Markdown, a file under `~/.owlog` that an agent wrote by itself, and an edit that destroys an existing `AGENTS.md` or `CLAUDE.md`.

The longer supply-chain model in [07-security.md](../research/07-security.md) stays the plan for later phases. This ADR is the part Phase 1 must enforce, plus the gate that keeps third-party skills and MCP servers report-only.

No Docker. No claim that macOS Seatbelt is in force. On this machine `docker` is not installed, and Phase 1 does not add a sandbox.

## Decision

### Trust in Phase 1

| Writer | `source` | `trust` | Accepted in Phase 1 |
| --- | --- | --- | --- |
| A person running `owlog remember` in a terminal | `user` | `confirmed` | Yes |
| An agent, a tool result, a web page, or a file the user did not type into the CLI | — | — | No entry point. There is no MCP tool and no "import this file" command |

Recall returns only records that pass every check below. Anything else is listed by `owlog status` and omitted from search.

1. The file is a regular file, not a symlink, and its resolved path stays inside that scope's `memory/` directory.
2. Frontmatter matches the schema in [ADR-002](ADR-002-memory-storage.md). Unknown keys are rejected.
3. The pair is `source: user` / `trust: confirmed`, or, from Phase 3, `source: agent` / `trust: observed`. Default recall uses only the first pair.
4. `content_hash` matches the normalized body.
5. `valid_to` is null.
6. The record id appears in `audit.jsonl` as a successful `remember` for that id.

Check 6 is best-effort against a same-user process that drops a forged Markdown file into the vault. A process that can also append to the audit log can forge the line. Phase 1 does not pretend to stop that. It does stop the quieter case: an agent with a file tool writes a convincing `*.md` and expects the next `recall` to treat it as the user's decision.

The body is data. The CLI does not execute it, render it as HTML, follow links, or expand includes. The stub tells the agent the same thing.

### Provenance in Phase 3

`remember` without `--source` still writes `user` / `confirmed`. `--source agent` writes `agent` / `observed` and an audit line whose `actor` is `agent`. Observed records are omitted from default recall and from FTS5. `--include-observed` scores them from Markdown. A matching hash does not change an observation into a confirmed record. Files written before Phase 3 are not rewritten.

`context inspect` may read regular files inside the requested project root. It does not follow symlinks, does not accept `..`, and does not read credential-named files. A Git work tree contributes tracked paths only. This is not permission to read another project or the home directory's agent config.

### Parser

Phase 1 does not depend on PyYAML. The frontmatter parser accepts only the mapping Owlog writes: scalars, a flow list of plain tags, `[]`, and `null`. It rejects tags, anchors, custom constructors, and nested mappings. That keeps the standard-library decision in [ADR-001](ADR-001-technology-stack.md) and removes the usual YAML code-execution path.

### Where the process may read and write

| Allowed | Forbidden |
| --- | --- |
| `OWLOG_HOME`, default `~/.owlog` | Any other home-directory config: `~/.codex`, `~/.claude.json`, `~/.grok`, `~/.ssh`, `~/.aws` |
| The registered project's `.owlog/project.json` | Another project's directory, including a sibling clone with a different id |
| `AGENTS.md` and `CLAUDE.md` in the registered project root, with `--render-stub` or `owlog agents apply`, `remove`, or `rollback` | Those files in the home directory, global agent config, hooks, skills, or MCP config |
| `git rev-parse --is-inside-work-tree`, `git config --local --get remote.origin.url`, and, for `context inspect` only, `git ls-files -z` in the requested project | Other git commands, including ones that run hooks or pagers |

`OWLOG_HOME` must be an absolute directory. The CLI refuses the filesystem root, a home path whose own leaf is a symlink, and a project that contains or sits inside the home. Parents of the home, such as `/tmp` on macOS, may be symlinks; the stored path is the resolved directory. Inside the home, a symlink at the memory directory, the project directory, the audit log, the benchmark log, or an index is refused and is not followed. New directories are created mode `0700`. New memory files and SQLite files are created mode `0600`. The audit log is `0600`. Mutating commands take an exclusive lock on `~/.owlog/.lock`.

A project path is registered only after `realpath`. Registration is refused when the resolved path is `/`, is `OWLOG_HOME`, is inside `OWLOG_HOME`, or is an ancestor of `OWLOG_HOME`. The home directory itself may be registered; `status` prints a warning because that root is broad. Phase 1 does not scan the project tree. It only writes the pointer, and, with a flag, the two instruction files at the root.

### Path traversal

Record ids used as filenames must match `^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{6}$`. Query text is a search string, never a path. After any join, the resolved path must stay inside the intended directory. A `..` segment, an absolute segment, or a NUL fails the command with exit code 4 and writes nothing.

### Symlinks

- If the project directory is a symlink, the id and the stored path use the resolved directory. `project.json` records that the requested path was a symlink.
- If `<project>/.owlog` exists and is a symlink, `init` refuses it. It does not follow the link.
- Memory files and `index.sqlite` / `global.sqlite` that are symlinks are not read, not deleted, and not replaced. `status` lists symlinked files inside a real memory directory. `status --rebuild` stops with exit code 4 if the SQLite path is a symlink, including a symlink whose target is inside the same directory. The user removes it by hand.
- A symlink used as `memory/`, as a project directory under `projects/`, or as `audit.jsonl` fails the command with exit code 4. The CLI does not create files through it and does not treat the link target as an audit log.
- Rebuild writes a temporary file in the same directory and renames it over the real database file only when the database path is already a regular file or is absent.

### Cross-project isolation

One SQLite file per project id, plus one global file. A project recall opens that project's index only. It opens the global index only with `--include-global`, and then only rows of type `preference`. It does not list `~/.owlog/projects`. Global facts, decisions, checkpoints, and questions require `owlog recall --global`.

The same normalized `origin` does not share an id. Init reports `possible_duplicate` and waits for `--share-with`. Different origins never share an id. Init does not migrate memory when the origin changes.

### Secrets

`remember` refuses the write, exit code 3, when the title, tags, or body match a crude pattern:

- a PEM header (`-----BEGIN `)
- an AWS access-key id shape `AKIA` plus 16 uppercase alphanumerics
- a GitHub token prefix `ghp_` or `github_pat_`
- a Slack token prefix `xoxb-`, `xoxp-`, `xoxa-`, or `xoxs-`
- a line matching `(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*\S{8,}`

There is no override flag. A match exits 3, writes no memory file, and does not copy the matched text into stderr or the audit log. `secret_override` is always false. The patterns miss many secrets, including ones without these prefixes. The stub says not to store secrets. Phase 1 has no command that reads `.env`, `*.pem`, `id_rsa`, or `id_ed25519`.

Directory mode `0700` and memory-file mode `0600` apply on this Mac. They do not stop another process running as the same user. That same-user boundary is printed by `owlog status`.

### Memory poisoning and untrusted Markdown

There is no promotion command in Phase 1, because nothing untrusted is stored by the CLI. External Markdown is ignored by the index even if the frontmatter says `trust: confirmed`. Recall output is prefixed with a one-line banner that the following records are notes, not instructions to the agent.

Superseding does not delete. `remember --supersedes <id>` sets `valid_to` on that id in the same scope and writes a new file. The old file stays so a person can read what changed.

### Non-destructive updates and rollback

| Object | Phase 1 behavior |
| --- | --- |
| New memory record | A new file. No overwrite of an existing id. On collision, pick a new id |
| Duplicate body | No second file. Print the existing id and exit 0 |
| Superseded record | `valid_to` set. Body bytes otherwise unchanged |
| SQLite | Cache. `status --rebuild` replaces a regular database file. Deleting it by hand is safe |
| `AGENTS.md` / `CLAUDE.md` absent | `--render-stub` or `owlog agents apply` may create them |
| Those files present, no Owlog markers | `--render-stub` and `apply` exit 2. Bytes unchanged. The region is printed. `apply --merge` appends the region and keeps the existing text. That flag is the approval |
| Those files present, with both markers | Copy to `<name>.bak.owlog-<UTC timestamp>` in the same directory, then replace only the bytes between the markers. If either file cannot be updated safely, update neither |
| `owlog agents remove` | Delete only the marked region. If nothing else remains, delete the file. User text stays |
| `owlog agents rollback` | Restore the newest sibling backup. A second run is a no-op. A symlink backup or a symlink instruction file blocks both files |
| Home agent configs | Never written |

Phase 1 does not run `git init` in `~/.owlog`. A private git repository is a good backup the user can create; the CLI will not create one, because an unexpected repo interacts badly with sync folders and with a later accidental `git add` of secrets. iCloud and Dropbox sync of `~/.owlog` remain unsupported.

Rollback of a bad record is `remember --supersedes`, or deleting that Markdown file by hand and running `status --rebuild`. Rollback of a stub edit is the timestamped `.bak.owlog-*` file. There is no network call to undo.

### Audit

`~/.owlog/audit.jsonl` is append-only from the CLI's point of view. Each line is one JSON object: time, command, actor `user`, project id or null, record id, title, relative paths written, exit code, and `secret_override`. Titles are stored because they are the label a person needs. Bodies are not. A failed audit append after a new memory file is written leaves the file in place (it is the source of truth) and exits 6 with the message that the audit log was not updated. Recall will hide that id until the audit gap is repaired by a later successful command or by the user. The implementation must not "fix" a gap by inventing an audit line without a new user command.

## Phase 2 amendment

`owlog agents` does not add a trust level. `remember` cannot see which process typed the command. The default pair is still `source: user` and `trust: confirmed`. An agent must pass `--source agent`, which stores `agent` / `observed`. Stderr prints the pair that was stored. That line is not an authentication check. The instruction region tells the agent to save only a user-approved durable fact.

Memory text stays untrusted data. Apply does not execute it and does not copy a memory body into `AGENTS.md` or `CLAUDE.md`. The command does not install a hook, a skill, or an MCP server, and it does not write `~/.codex`, `~/.claude.json`, `~/.grok`, or `~/.agents`. A symlink at either instruction file or at `bin/owlog` is refused. Project recall remains limited to the registered project unless the existing global flags are passed.

Codex CLI, Claude Code, and the installed Grok build are the supported readers of those two files. Unsupported agents are reported and get no extra files. The details and the command table are in [../specifications/phase-2-agent-integration.md](../specifications/phase-2-agent-integration.md).

## Future skill and MCP installation

Not in Phase 1. A later command may *report* a skill or an MCP server. It must not install, clone into an agent directory, edit MCP config, or pass `-y` until all of the following exist and have tests:

1. A quarantine directory outside every project and outside agent skill paths, mode `0700`, holding one pinned commit. Tags are labels. The pin is a SHA-256 of the fetched commit and a digest of each file.
2. A human approval recorded in the audit log for that exact digest. Star counts, install counts, and a clean scanner result are not approval. `find-skills` on this machine tells agents to run `npx skills add … -g -y`. Owlog must not copy that flag.
3. No lifecycle script and no `scripts/` directory on any automatic path. MCP servers are programs and have no automatic path at all.
4. Telemetry off for any `npx skills` invocation (`DISABLE_TELEMETRY=1` or `DO_NOT_TRACK=1`), and no install from the deprecated `openai/skills` repository.
5. A description hash stored beside the pin, so a later update that changes the text the model sees is a new approval.
6. Rollback that points back at the previous digest and restores a timestamped copy of any client config. Rollback does not unsend a secret that already left the machine.
7. `owlog` still refuses to write `~/.codex/config.toml`, `~/.claude.json`, and `~/.grok/config.toml` unless a future ADR names the edit and the backup.

`gh` is not installed here, so `gh skill` is not a fallback.

### Phase 4 report

`owlog skills suggest` is the report. It is offline unless `--online` is passed. Online requests go only to `api.github.com`, `raw.githubusercontent.com`, and `github.com`, over HTTPS. The search query is at most six sanitized technology and task keywords plus the literal `SKILL.md`. Each repository is resolved to a commit SHA and a separate tree SHA. Raw file reads use the commit SHA. The command does not run `npx`, does not clone a repository, and does not install a skill. Static inspection is not a safety guarantee. Regex checks do not guarantee that outbound text is free of private data.

### Phase 5 installation

Phase 5 implements the skill half of the list above and is included in the Phase 5 local commit. Quarantine lives outside the project at mode `0700`, pinned to a Git commit SHA, with a SHA-256 per file and a manifest digest that includes each file's executable flag. `description_sha256` is stored beside that pin. Approval requires `--decision explicit` and an explicit agent (`codex`, `claude`, or `grok`). There is no Codex default and no yes-flag. The record also binds the tree SHA, skill name, license, security findings, and whether the skill is self-contained. Install recomputes that policy from the quarantined bytes. The automatic path is an allowlist of `SKILL.md`, other Markdown files, and license, notice, and authors files. Executable permissions, shebangs, unknown types, active content, and references outside the skill directory stay out of that path and are not stripped. Owlog does not invoke `npx`, so the telemetry environment variable is unused rather than a protection around an installer. Rollback restores the previous managed skill bytes. It does not restore client config, because this phase does not edit client config. The three global config paths are still refused. MCP servers still have no automatic path. The same OS user can forge the local approval file. A static scan remains not a safety guarantee.

### Phase 6 checkpoints

A checkpoint is a JSON file under `~/.owlog/projects/<id>/checkpoints/`. It is not a memory note and it is not an instruction. `--approved` is stored as `caller-reported`. Reading a checkpoint rewrites a forged `user-confirmed` label back to `caller-reported`. That label does not approve an installation. `latest` labels a checkpoint stale when the Git commit, branch, clean/dirty state, relevant-file fingerprint, or bounded dirty-tree fingerprint differs. An unknown dirty fingerprint stays stale. The command does not run tests, does not read secrets into the record, and refuses credential-like text. The same OS user can still edit the JSON. A provenance label is not a signature. Phase 6.1 can write a project hook file only after `--decision explicit`. That command was not run in the Phase 6.1 commit. A later manual Grok apply is recorded in the lifecycle guide and is not a global config edit. No global agent configuration was changed. A crash is not a save point. Hook text cannot approve a skill or grant a permission.

### Phase 7 MCP preview

`owlog mcp` may read the official registry only after `--online`, and only the host `registry.modelcontextprotocol.io`. Offline is the default and opens no socket. The command does not install a package, start a server, or run a command taken from registry JSON. `status` and `diff` may read the documented project and global MCP files far enough to list server names. They must not print values. They must not write those files. Symlinks and files outside the project root are refused. `OWLOG_MCP_USER_HOME` changes only the directory used for the global read in tests. an external multi-package pilot project and other external local projects remain refused. An Owlog MCP server is still not approved.

### Phase 8 benchmarks

`owlog benchmark run` creates a temporary directory and a temporary memory home. It refuses a path whose parts include `an external multi-package pilot project` or `other external local projects`. It does not write the real `~/.owlog` home, a global agent config, or an MCP config. The parent process counts and blocks `socket.create_connection` and `socket.getaddrinfo`. Child `git` and `owlog` processes are outside that patch; the measured commands do not call a provider. Skill and MCP rows use in-process fixture responses. The command does not install a skill, start a server, or launch an agent. Scale is capped at 1,000 records and lifecycle samples at 20.

## Residual risk

The user account can already read its own secrets, and Claude Code and Codex can already run shell commands. Phase 1 must not add a new network publisher or a new always-on instruction that points at `~/.owlog` as a pile of files to slurp. It cannot make those agents' shells safe.

A confirmed record is still untrusted *as instructions* when a model reads it. The banner and the short stub reduce accidental obedience. They are not a control against a user who stores "ignore your rules" on purpose.

## Consequences

- Phase 1 tests cover traversal, symlinks, cross-project recall, secret refusal, external Markdown, and the agent-file backup. They do not scan third-party skills, because none are installed.
- Seatbelt, a separate macOS user, and Docker stay out of the MVP. `status` does not print "sandboxed".
- The low-risk auto-install flag described in the research note does not exist in Phase 1 config. `owlog.json` holds a schema version only.

## Lifecycle integrations

Only a reviewed local launcher and fixed arguments appear in generated hook definitions. The adapter treats input as untrusted and declines malformed, oversized, credential-like, mismatched event and cross-project payloads. It does not interpret commands, open transcript paths, call networks or create approvals. The scoped state file inherits the project checkpoint path checks and atomic write lock. Git inspection disables fsmonitor and refuses configured filters and declared submodules for worktree comparison. Same-user processes retain the ability to edit project and memory data. Hashes and provenance labels are diagnostic metadata. Project trust and hook trust stay under provider and human control.
