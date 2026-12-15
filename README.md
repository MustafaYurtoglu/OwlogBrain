# Owlog Brain

**Local-first, evidence-guided project memory, cross-agent context recovery, and offline-first capability discovery for coding agents.**

Owlog Brain is a zero-dependency Python 3.12+ CLI and core engine that stores durable project notes as canonical Markdown files, indexes them locally with SQLite FTS5, and returns strictly budgeted, provenance-labeled context to coding agents (Codex CLI, Claude Code, Grok, and manual handoffs for other hosts). Owlog Brain is **not** a coding agent and never calls an LLM or external API by default.

---

## The Problem Owlog Brain Solves

Coding agents lose architectural decisions, verified debugging findings, and in-progress work whenever a session restarts, compacts, or hands off to another agent. Common workarounds either:
- dump large unmanaged transcripts or always-loaded instruction files into every prompt,
- mix memory across unrelated projects or copies of a repository, or
- depend on cloud services, heavyweight vector databases, or third-party background daemons.

Owlog Brain takes a **local-first, security-bounded** approach:
- **Canonical Markdown, disposable SQLite index:** Human-readable Markdown files are the single source of truth; SQLite FTS5 (`porter unicode61` + `fts5vocab`) is purely a rebuildable cache.
- **Strict project isolation:** Every project directory receives a path-scoped identity (`path-<16-hex>`). Clones sharing a Git origin never silently merge memory unless explicitly confirmed with `--share-with`.
- **Untrusted-data provenance:** Stored notes, agent observations (`--source agent`), checkpoints, and external metadata are explicitly labeled as reference data — never executable instructions — and repository evidence always takes precedence.
- **Bounded, pointer-first output:** `recall`, `resume`, and `discover` enforce hard character budgets and return verified project-relative file pointers (`verify_first` / `inspect_first`) alongside explicit stale-reference warnings so agents verify real source files before broad repository scans.

---

## Core Capabilities

### Implemented Today (CLI & Python Core)

| Capability | Commands | Highlights |
| :--- | :--- | :--- |
| **Persistent Project Memory** | `init`, `remember`, `recall`, `supersede`, `status` | Canonical Markdown + YAML frontmatter + SHA-256 content hashes; separate confirmed (`user`) vs. observed (`agent`) provenance; optional `--file` evidence pointers; bounded lexical + exact-identifier + morphological recall (`3,200`-char default cap); `status --rebuild` recreates SQLite from Markdown. |
| **Cross-Agent Context Recovery** | `checkpoint save`, `latest`, `list`, `handoff`, `resume` | On-demand semantic checkpoints with Git dirty-tree fingerprinting and staleness detection; single-command `resume --include-observed` combining verified custom-home resolution, checkpoint recovery, read-only environment readiness, and bounded relevant memory. |
| **Evidence-Guided Unified Discovery** | `discover`, `readiness`, `context plan/inspect/guide/stats` | Offline-first task classification (distinguishing read-only feature planning, implementation, debugging, testing, and investigation), local workspace package/script/runner/skill inventory, readiness gap checks, and prioritized `inspect_first` pointers within a `1,750`-char `quick` budget. |
| **Secure Skill, MCP & Repo Discovery** | `skills suggest/quarantine/preview/approve/install/verify/rollback/remove`, `mcp suggest/inspect/status/diff`, `repos suggest/inspect/compare` | Offline by default (`--online` required for public GitHub or official MCP registry lookups). Separate quarantine, static inspection, explicit `--decision explicit --agent <agent>` approval, project-local install, SHA-256 verification, and rollback. MCP is strictly report/preview-only (no `apply` command). |
| **Project-Local Agent Integrations** | `agents status/preview/apply/remove/rollback/advise`, `hooks preview/apply/remove/status/dispatch` | Compact managed marker region (`<!-- owlog:start -->` ... `<!-- owlog:end -->`) in project-root `AGENTS.md` and `CLAUDE.md` with automatic backups and rollback. Optional project-local lifecycle hooks require explicit approval. Never edits global agent configs. |

### Planned (Not Implemented Yet)

- **Native Windows 11 & CI Validation (Phase 10.5.6):** Execute the pinned GitHub Actions `macos-latest` + `windows-latest` matrix and real Windows 11 unprivileged validation checklist before declaring production Windows support.
- **Minimalist Cross-Platform Desktop Application (Phase 11):** Planned for macOS and Windows after Phase 10.5 completes and after dedicated UI/UX, accessibility, desktop architecture, and testing skill review. Evaluates **Tauri + React + TypeScript** bundling the existing local-first Python engine so ordinary users require no terminal and no manual Python, Node.js, Rust, or developer-tool installs.

---

## Local-First Architecture

```text
~/.owlog/                                  # Default OWLOG_HOME (override via --home or OWLOG_HOME)
├── owlog.json                             # Schema metadata (no secrets)
├── .lock                                  # Exclusive writer lock (flock on POSIX / LockFileEx on Windows)
├── audit.jsonl                            # Command audit log (no memory bodies)
├── memory/                                # Global Markdown notes (excluded from project recall unless --include-global)
├── global.sqlite                          # Rebuildable FTS5 cache for global notes
└── projects/<project-id>/
    ├── project.json                       # Canonical path binding & Git origin metadata
    ├── memory/*.md                        # Canonical project Markdown notes
    ├── index.sqlite                       # Rebuildable FTS5 cache for this project
    └── checkpoints/                       # Semantic checkpoints + optional mechanical hook state

<project-root>/.owlog/project.json         # Local pointer to <project-id> (gitignored)
```

Deleting `index.sqlite` or `global.sqlite` never deletes memory — run `owlog status --rebuild` to reconstruct the index from Markdown.

---

## Installation & Quick Start

### Prerequisites

- **Python 3.12, 3.13, or 3.14** with SQLite `FTS5` and `fts5vocab` enabled (included in standard python.org and Homebrew CPython 3.12+ builds).
- **Git** (optional, used for read-only repository tracking and checkpoint fingerprinting).
- **Zero third-party packages, virtual environments, Docker containers, or paid APIs required.**

### Clone & Verify

```sh
git clone https://github.com/MustafaYurtoglu/OwlogBrain.git
cd OwlogBrain
```

**macOS (and POSIX):**
```sh
./bin/owlog --help
python3 -B -m owlog --help
```

**Windows (Command Prompt or PowerShell — native validation pending):**
```cmd
.\bin\owlog.cmd --help
py -3 -B -m owlog --help
```

The standalone launchers (`bin/owlog` on POSIX; `bin/owlog.cmd` and `bin/owlog.ps1` on Windows) set a scoped `PYTHONPATH` automatically without installing packages or modifying your shell profile or `PATH`. On Windows, `bin/owlog.cmd` works in both CMD and PowerShell under the default `Restricted` PowerShell execution policy and automatically ignores Microsoft Store redirect stubs (`%LOCALAPPDATA%\Microsoft\WindowsApps\python*.exe`).

---

## Practical CLI Examples

Use `--home /tmp/owlog-demo` (or `%TEMP%\owlog-demo` on Windows) while trying commands so your default `~/.owlog` stays untouched:

```sh
# 1. Register a project directory
./bin/owlog --home /tmp/owlog-demo init --path /path/to/your-project

# 2. Store a confirmed project decision with an evidence file pointer
./bin/owlog --home /tmp/owlog-demo remember --project --path /path/to/your-project \
  --type decision --file src/storage.py --title "Markdown is canonical" \
  "SQLite FTS5 is strictly a rebuildable cache over Markdown notes."

# 3. Store an agent-observed note (kept separate from confirmed notes by default)
./bin/owlog --home /tmp/owlog-demo remember --project --path /path/to/your-project \
  --source agent --type fact --file src/retry.py --title "Retry jitter invariant" \
  "Backoff jitter is capped at 250ms in RetryPolicy."

# 4. Recall notes with verified file pointers (opt in to agent observations explicitly)
./bin/owlog --home /tmp/owlog-demo recall --path /path/to/your-project \
  --include-observed "canonical storage retry"

# 5. Save a semantic checkpoint and recover context in one command
./bin/owlog --home /tmp/owlog-demo checkpoint save --path /path/to/your-project \
  --phase "phase-1" --task "Refactor retry loop" --next "Add timeout test" --id-only
./bin/owlog --home /tmp/owlog-demo resume --path /path/to/your-project --include-observed

# 6. Offline task-aware workspace discovery & readiness inspection
./bin/owlog --home /tmp/owlog-demo discover --path /path/to/your-project \
  --task "Plan read-only export panel using existing workspace packages"
./bin/owlog --home /tmp/owlog-demo readiness --path /path/to/your-project

# 7. Preview, apply, or roll back project-local agent instruction blocks
./bin/owlog --home /tmp/owlog-demo agents status --path /path/to/your-project
./bin/owlog --home /tmp/owlog-demo agents preview --summary --path /path/to/your-project
./bin/owlog --home /tmp/owlog-demo agents apply --path /path/to/your-project
./bin/owlog --home /tmp/owlog-demo agents rollback --path /path/to/your-project

# 8. Rebuild the SQLite index from Markdown at any time
./bin/owlog --home /tmp/owlog-demo status --rebuild --path /path/to/your-project
```

---

## Supported Agent Integrations

| Agent / Host | Detection | Instruction Region | Project-Local Hooks | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Codex CLI** | Supported (`PATH`, non-executing) | `AGENTS.md` | Preview / explicit apply / remove | Safe static shell command validation. |
| **Claude Code** | Supported (`PATH`, non-executing) | `CLAUDE.md` | Preview / explicit apply / remove | Quoted command formatting (POSIX & Windows). |
| **Grok** | Supported (`PATH`, non-executing) | `AGENTS.md` + `CLAUDE.md` | Preview / explicit apply / remove | Structured `command` + `args` array. |
| **Other hosts** (Cursor, Windsurf, Gemini CLI, OpenCode, Copilot, Antigravity, Desktop apps) | Presence reported as `unsupported` | Manual CLI / `checkpoint handoff` | Not applied | Global configs are never modified. |

---

## Platform Support Matrix

| Platform | Python Matrix | Status | Verification Basis |
| :--- | :--- | :--- | :--- |
| **macOS** (Apple Silicon / Intel) | Python `3.12`, `3.13`, `3.14` | **Tested & verified** | Full regression suite verified natively on Python 3.12.8, 3.13.1, and 3.14.6 (`268` passed, `10` Windows-only skipped). |
| **Windows 10 / 11** (64-bit) | Python `3.12`, `3.13`, `3.14` | **Implemented; native validation pending** | Core locking (`LockFileEx`), reparse/junction/ADS guards, launchers (`owlog.cmd`/`owlog.ps1`), and 10 native tests are implemented; real Windows 11 desktop and GitHub Actions `windows-latest` validation are scheduled next ([Windows 11 guide](docs/guides/windows-validation.md)). |
| **Linux** | Python `3.12`–`3.14` | **Best-effort** | POSIX primitives are compatible; Linux is not a mandatory release gate. |

---

## Security and Privacy Boundaries

- **Data, not instructions:** Recalled notes, checkpoints, and registry responses carry explicit untrusted-data headers and are never executed.
- **Filesystem containment:** Rejects path traversal (`..`), symlinks, Windows NTFS junctions, reparse points, Windows reserved device names (`CON`, `NUL`, `COM1`, `LPT1`), and NTFS Alternate Data Streams (`:`). Optional directory exclusions can be configured via `OWLOG_EXCLUDE_PROJECTS=dir1,dir2`.
- **Credential refusal:** Common secret/credential patterns are rejected before writing memory, checkpoints, or audit logs (static pattern matching is defense-in-depth and does not detect every secret).
- **Offline by default:** Zero network sockets are opened unless `--online` is explicitly passed.
- **Known platform limits:**
  - Same-user processes can read/write `~/.owlog` and local approval files.
  - **Windows NTFS ACLs (open release blocker for shared multi-user Windows hosts):** `os.chmod` does not enforce owner-only NTFS DACLs; keep `OWLOG_HOME` inside a user-private profile directory on Windows.
  - **Windows reparse-point TOCTOU:** Python `os.open` lacks `O_NOFOLLOW` on Windows, leaving a narrow check-then-use window between reparse inspection and file open.
  - **Cloud sync:** Syncing `~/.owlog` via iCloud, Dropbox, or OneDrive is unsupported because concurrent cloud sync can corrupt live SQLite files.

See [SECURITY.md](SECURITY.md) for vulnerability reporting and full threat-model details.

---

## Testing

Run the full test suite (all tests use isolated temporary directories and never read or write `~/.owlog`):

```sh
python3 -B -m unittest discover -s tests
```

On Windows (see [docs/guides/windows-validation.md](docs/guides/windows-validation.md) for the full native Windows 11 checklist):

```cmd
py -3 -B -m unittest discover -s tests -v
```

A least-privilege, SHA-pinned GitHub Actions workflow is included at [.github/workflows/ci.yml](.github/workflows/ci.yml) targeting `macos-latest` and `windows-latest` across Python `3.12`, `3.13`, and `3.14` (not yet executed remotely prior to initial push).

---

## Honest Benchmark Summary

Owlog Brain has been evaluated both on deterministic local synthetic harnesses (`owlog benchmark run`) and on small-sample controlled A/B coding-agent benchmarks (`docs/benchmarks/`):

- **What was consistently verified:**
  - **100% quality parity** between Arm A (no Owlog) and Arm B (with Owlog) across controlled tasks (`110/110` vs. `110/110` in the 12-session Phase 10.2H benchmark).
  - **Reliable automatic routing & simple-task abstention:** `100%` early routing (`5/5` eligible Arm B tasks) with `0` unnecessary Owlog calls on self-contained helper tasks and `0` manual routing interventions.
  - **Fewer peripheral file reads:** `-46.7%` to `-54.8%` fewer peripheral file reads on multi-module bug investigation (`recall`) and multi-package feature planning (`discover`), and `-27.2%` processed input tokens / `-24.4%` tool calls on the clean same-model `recall` pair (`T2-R2`).
- **What is NOT claimed:**
  - **No guaranteed token, subscription quota, or monetary savings.** Across the full 4-pair clean same-model sensitivity slice of Phase 10.2H, aggregate processed input (`+1.17%` raw / `-3.93%` equal-weighted) and tool calls (`-10.94%` raw / `-13.71%` equal-weighted) missed the `>= 20%` preregistered target due to `discover` quick-output trimming and checkpoint-flag retry overhead (subsequently addressed with deterministic regression tests in Phase 10.2I, not yet re-benchmarked live).
  - Small samples (`n = 6` to `12` sessions) cannot establish statistical significance. Subscription quotas, billing costs, `cache_creation_tokens`, `reasoning_tokens`, and true end-to-end wall-clock response duration remain **`unobservable`**.
  - Fixture builders and metric extractors under `experiments/` are deterministically reproducible; live LLM session outcomes depend on external host models and harnesses.

---

## Known Limitations

- Native Windows 11 execution and GitHub Actions CI runs are pending Phase 10.5.6 validation.
- Windows multi-user NTFS owner-only ACL enforcement is not yet implemented.
- Desktop agent bundles and global MCP paths on Windows remain marked `unsupported`/`unverified` until natively tested.
- Optional semantic retrieval (`experiments/semantic_pilot.py`) remains deferred; SQLite FTS5 + bounded lexical fallback is the production default.
- Blocking OS DNS lookups (`socket.getaddrinfo`) during explicit `--online` calls do not honor socket timeouts on platforms without `SIGALRM`.

---

## Roadmap & Desktop Application Plan

See [docs/ROADMAP.md](docs/ROADMAP.md) for the complete phase history and schedule:
1. **Phase 10.5.6 (Next):** First real GitHub Actions `macos-latest` + `windows-latest` CI run and native Windows 11 desktop validation.
2. **Phase 11 (Planned):** Minimalist cross-platform desktop application for macOS and Windows (evaluating **Tauri + React + TypeScript** bundling the local-first Python engine so ordinary users need no terminal or dev tools), preceded by formal UI/UX, accessibility, desktop architecture, and testing skill review.

---

## License & Contributing

- Licensed under the **Apache License, Version 2.0** — see [LICENSE](LICENSE) and [NOTICE](NOTICE).
- Contributions and multi-machine workflow guidelines: [CONTRIBUTING.md](CONTRIBUTING.md).
- Security boundaries and private vulnerability disclosure: [SECURITY.md](SECURITY.md).
