# Owlog Brain

**Local-first, evidence-guided project memory, cross-agent context recovery, and offline-first capability discovery for coding agents.**

Owlog Brain is a zero-dependency Python 3.12+ CLI and core engine that stores durable project notes as canonical Markdown files, indexes them locally with SQLite FTS5, and returns strictly budgeted, provenance-labeled context to coding agents (Codex CLI, Claude Code, Grok, Google Antigravity, Gemini CLI, and manual handoffs for other hosts). Owlog Brain is **not** a coding agent and never calls an LLM or external API by default.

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
| **Project-Local Agent Integrations** | `agents status/preview/apply/remove/rollback/advise`, `hooks preview/apply/remove/status/dispatch` | Compact managed marker region (`<!-- owlog:start -->` ... `<!-- owlog:end -->`) in project-root `AGENTS.md`, `CLAUDE.md`, and optional `GEMINI.md` (`--agent gemini` / `--include-gemini`) with automatic backups and rollback. Optional project-local lifecycle hooks require explicit approval. Never edits global agent configs. |

### Planned (Not Implemented Yet)

- **Minimalist Cross-Platform Desktop Application (Phase 11 — Phases 11.1–11.6.4.1 Complete across macOS `arm64` & Windows 11 `x64`; Phase 11.6.5+ Signing & Phase 11.7 Planned):** First-class macOS and Windows desktop shell built with **Tauri v2 + React 19 + TypeScript + Vite + Tailwind CSS + React Aria Components + Lucide React**, bundling the existing Python/SQLite/Markdown core via pinned `python-build-standalone` CPython `3.13.18` (`-I -B -u`) and a self-contained bundled CLI launcher (`resources/bin/owlog` / `owlog.cmd`) over portless framed stdio JSON-RPC 2.0 (`owlog/rpc.py`). Phase 11.4–11.5.5 delivered the minimalist 6-view EN/TR Light/Dark UI with OwlogBrain brand icons, Google Antigravity (`v1.6.3` CLI live-verified on macOS) and Gemini CLI integrations, Rust single-use approval engine (`approval.rs`, 120s TTL), project enrollment (`714019f`), Memory & Checkpoints (`af8303e`), AI Assistants & Hooks (`eaa35c0`), Unified Discovery / MCP / Repos (`305dae8`), and Secure Skill Lifecycle (`8b48765`). Phases 11.6.1–11.6.2 closed macOS Apple Silicon validation and UI/i18n/checkpoint/version fixes ([macOS report](docs/architecture/2026-12-24-phase-11.6.1-11.6.2-macos-validation-and-windows-handoff.md)). Phase 11.6.3 (`4d43a0e`) closed native Windows 11 `x64` validation ([Windows validation report](docs/architecture/2026-12-24-phase-11.6.3-windows-validation.md)). Phases 11.6.4–11.6.4.1 closed Windows desktop performance optimization, WebView2 security review, and UI polish: lazy-loaded views/dialogs (`-34.9%` initial JS to `328.7 KiB`), parallel worker warm-up with shutdown guard (`14/14` Cargo tests, `8/8` Vitest/`axe-core`), Windows-only `--disable-gpu` with SmartScreen & sandboxing intact (idle Private Memory `211.8–214.6 MiB` → `132.7–133.2 MiB`, Working Set `374.9–384.9 MiB`, `0 ms` idle CPU, warm Ready UI `1,575–1,593 ms`; cold Ready UI `2,858 ms` > 2 s and WebView2 `~106–107 MiB` private floor documented), clean `<wbr>` path wrapping, localized Turkish folder picker title, NSIS `18.03 MiB` / MSI `26.51 MiB` installers, and owner visual approval ([performance & security report](docs/architecture/2026-12-24-phase-11.6.4-desktop-performance.md)). macOS compile/runtime re-check of 11.6.4 changes, platform code signing, and opt-in encrypted cross-device synchronization (Phase 11.7) remain pending.
- **Cross-Device Cloud Synchronization (Phase 11.7 — Planned v1.0 Feature, Not Implemented Yet):** Provider-neutral, local-first, end-to-end encrypted synchronization over user-selected synchronized folders (Google Drive for desktop as first validation provider; compatible with OneDrive, Dropbox, and other synced folders). Disabled by default; never syncs SQLite files, lock files, local paths, credentials, executable hooks, or installed skill files; rebuilds per-device SQLite FTS5 caches locally. See [docs/ROADMAP.md](docs/ROADMAP.md).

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

**Windows (Command Prompt or PowerShell):**
```cmd
.\bin\owlog.cmd --help
py -3 -B -m owlog --help
```

The standalone launchers (`bin/owlog` on POSIX; `bin/owlog.cmd` and `bin/owlog.ps1` on Windows) set a scoped `PYTHONPATH` automatically without installing packages or modifying your shell profile or `PATH`. On Windows, `bin/owlog.cmd` works in both CMD and PowerShell under the default `Restricted` PowerShell execution policy and automatically ignores Microsoft Store redirect stubs (`%LOCALAPPDATA%\Microsoft\WindowsApps\python*.exe`).

---

## Practical CLI Examples

Use `--home /tmp/owlog-demo` (or a private directory such as `%LOCALAPPDATA%\owlog-demo` on Windows) while trying commands so your default `~/.owlog` stays untouched:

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

| Agent / Host | Detection | Instruction Region | Skills Directory | Project-Local Hooks | MCP Inspection | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Codex CLI** | Supported (`PATH`, non-executing) | `AGENTS.md` | `.agents/skills` *(shared)* | Preview / explicit apply / remove (`.codex/hooks.json`) | Read-only status & diff | Safe static shell command validation. |
| **Claude Code** | Supported (`PATH`, non-executing) | `CLAUDE.md` | `.claude/skills` | Preview / explicit apply / remove (`.claude/settings.json`) | Read-only status & diff | Quoted command formatting (POSIX & Windows). |
| **Grok** | Supported (`PATH`, non-executing) | `AGENTS.md` + `CLAUDE.md` | `.grok/skills` | Preview / explicit apply / remove (`.grok/hooks/owlog.json`) | Read-only status & diff | Structured `command` + `args` array. |
| **Google Antigravity** | Supported (`PATH`, `~/.gemini/bin/agy`, `.app`; non-executing version from `agy.version.json`) | `AGENTS.md` *(reused without duplication)* | `.agents/skills` *(shared with Codex via multi-owner tracking)* | Preview / explicit apply / remove (`.agents/hooks.json`, `SessionStart` + `Stop` strict protojson) | Read-only status & diff (`.agents/mcp_config.json`, `~/.gemini/config/mcp_config.json`) | **Antigravity CLI (`agy 1.6.3`) live-verified on macOS** (`SessionStart` injection, `Stop` `mechanical.json` preservation, confirmed memory & checkpoint recovery). Antigravity IDE extensions and Windows remain pending live verification. Never edits global configs or adds model-specific adapters. |
| **Gemini CLI** | Supported (`PATH`, non-executing; not installed on local validation Mac) | `GEMINI.md` *(opt-in via `--agent gemini` or `--include-gemini`)* | `.gemini/skills` | Manual resume (`owlog resume --include-observed`) | Read-only status & diff (`.gemini/settings.json`, `~/.gemini/settings.json`) | Automatic hooks deferred until a local Gemini CLI binary is installed and verified live; folder trust managed by Gemini CLI. |
| **Other hosts** (Cursor, Windsurf, OpenCode, Copilot, Desktop apps) | Presence reported as `unsupported` *(Codex Desktop detected via macOS bundle ID)* | Manual CLI / `checkpoint handoff` | Not applied | Not applied | Unsupported | Global configs are never modified. |

---

## Platform Support Matrix

| Platform | Python Matrix | Status | Verification Basis |
| :--- | :--- | :--- | :--- |
| **macOS** (Apple Silicon) | Python `3.12`, `3.13`, `3.14` | **Tested & verified** | Hosted Cross-Platform CI (`macos-latest`, Python `3.12`, `3.13`, `3.14`) passing on commit `e74405b` (run `50664207235`, `6/6` jobs). Physical Apple Silicon (MacBook Air M3, macOS `26.6.2`, `arm64`, Python `3.14.6`) Phase 10.5.8 validation accepted by project owner at `e07adb8`: `8/8` isolated POSIX CLI checks, `30/30` targeted security/repository regression tests (`tests.test_platform_security` `21/21`, `tests.test_repos` `9/9`), byte-identical `.owlog/project.json` binding integrity, and clean `/tmp` fixture removal. Intel macOS is untested. |
| **Windows 11** (64-bit) | Python `3.12`, `3.13`, `3.14` | **Tested & verified** | Hosted Cross-Platform CI (`windows-latest`, Python `3.12`, `3.13`, `3.14`) passing on commit `e74405b` (run `50664207235`, `6/6` jobs). Native Windows 11 full suite, CLI readiness smoke checks, and independent non-admin standard-account NTFS isolation (`19/19` checks) verified ([Windows 11 guide](docs/guides/windows-validation.md)). Windows 10 and ARM64 Windows are untested. |
| **Linux** | Python `3.12`–`3.14` | **Best-effort** | POSIX primitives are compatible; Linux is not a mandatory release gate and is untested in CI. |

---

## Security and Privacy Boundaries

- **Data, not instructions:** Recalled notes, checkpoints, and registry responses carry explicit untrusted-data headers and are never executed.
- **Filesystem containment:** Rejects path traversal (`..`), symlinks, Windows NTFS junctions, reparse points, Windows reserved device names (`CON`, `NUL`, `COM1`, `LPT1`), and NTFS Alternate Data Streams (`:`). Optional directory exclusions can be configured via `OWLOG_EXCLUDE_PROJECTS=dir1,dir2`.
- **Credential refusal:** Common secret/credential patterns are rejected before writing memory, checkpoints, or audit logs (static pattern matching is defense-in-depth and does not detect every secret).
- **Offline by default:** Zero network sockets are opened unless `--online` is explicitly passed.
- **Known platform limits:**
  - Same-user processes can read/write `~/.owlog`, checkpoints, approvals, and `audit.jsonl`.
  - **Windows NTFS ACLs & ancestor trust:** New homes use protected, inheritable DACLs on fixed local NTFS. Existing homes and all ancestor directories must pass strict ownership and DACL checks without silent permission rewrites. Independent non-admin standard-account isolation is verified on physical Windows 11 (`19/19` checks passed).
  - **Post-open verification & SQLite boundary:** `OWLOG_HOME` operations use handle-relative parent creation (Windows) and post-open identity/ACL verification before reading, writing, or locking. Python's `sqlite3.connect()` still opens database and sidecar files by path string (mitigated by ancestor-trust enforcement, protected home DACLs, pre-open handle checks, and `PRAGMA temp_store=MEMORY`).
  - **POSIX extended ACLs & shared project directories:** POSIX ancestor verification inspects `os.stat` ownership, mode bits, and sticky-bit semantics, not POSIX.1e or macOS extended ACLs. Project-side writes (`init`, `agents`, `skills`, `checkpoint`) require a trusted project directory and do not claim protection against concurrent hostile project co-writers.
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

A least-privilege, SHA-pinned GitHub Actions workflow is active at [.github/workflows/ci.yml](.github/workflows/ci.yml) targeting `macos-latest` and `windows-latest` across Python `3.12`, `3.13`, and `3.14` (latest verified run `50664207235`: `6/6` matrix jobs passed).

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

- Windows private storage requires fixed local NTFS and trusted ancestor directories (for example under `%USERPROFILE%` or `%LOCALAPPDATA%`); directories under untrusted or shared-writable ancestors are refused rather than weakened.
- POSIX ancestor verification inspects `os.stat` UID ownership, permission bits, and sticky-bit semantics, not POSIX.1e or macOS extended ACLs (`chmod +a` / `setfacl`).
- Project-side writes (`init`, `agents`, `skills`, `checkpoint`) require a trusted project directory and do not claim TOCTOU protection against concurrent hostile co-writers in shared project folders.
- Desktop agent bundles and global MCP paths on Windows remain marked `unsupported`/`unverified` until natively tested.
- Optional semantic retrieval (`experiments/semantic_pilot.py`) remains deferred; SQLite FTS5 + bounded lexical fallback is the production default.

---

## Roadmap & Desktop Application Plan

See [docs/ROADMAP.md](docs/ROADMAP.md) for the complete phase history and schedule:
1. **Phase 10.5 (`10.5.1`–`10.5.8` Complete):** Cross-platform macOS & Windows foundation closed. Verified by `6/6` cross-platform CI (run `50664207235`), physical Windows 11 native CLI + `19/19` independent non-admin standard-account isolation, and owner-accepted physical macOS Apple Silicon (`arm64`, macOS `26.6.2`, Python `3.14.6`) validation (`8/8` isolated POSIX CLI checks, `30/30` targeted regression tests, byte-identical real binding integrity, clean fixture removal; two non-blocking observations recorded in [docs/ROADMAP.md](docs/ROADMAP.md)).
2. **Phase 11 (`11.1`–`11.6.4.1` Complete across macOS `arm64` & Windows 11 `x64`; `11.6.5+` Signing & `11.7` Planned):**
   - **11.1–11.4.1:** Desktop architecture ([ADR-004](docs/architecture/ADR-004-desktop-architecture.md) / [ADR-005](docs/architecture/ADR-005-python-sidecar-and-ipc.md)), framed stdio JSON-RPC 2.0 (`owlog/rpc.py`), Tauri v2 shell, minimalist 6-view EN/TR Light/Dark UI with OwlogBrain brand icons, and first-class Google Antigravity (CLI `v1.6.3` live-verified on macOS) & Gemini CLI integrations.
   - **11.5.1–11.5.5 (`714019f` → `8b48765`):** Rust single-use approval engine, terminal-free project enrollment, Memory & Checkpoint management, AI Assistant & Hook management, Unified Discovery with online consent & MCP/Repo inspection, and Secure Skill Lifecycle with hardened cancellation & quarantine write safety.
   - **11.6 (`11.6.1`–`11.6.4.1` Closed on macOS & Windows 11 `x64`):** Completed macOS validation & UI/i18n fixes ([macOS report](docs/architecture/2026-12-24-phase-11.6.1-11.6.2-macos-validation-and-windows-handoff.md)), native Windows 11 `x64` validation (`4d43a0e`, [Windows validation report](docs/architecture/2026-12-24-phase-11.6.3-windows-validation.md)), and Windows performance optimization, WebView2 security review (`--disable-gpu` only, SmartScreen & sandboxing intact, idle Private Memory `132.7–133.2 MiB`, warm Ready UI `1,575–1,593 ms`, cold Ready UI `2,858 ms` > 2 s, NSIS `18.03 MiB` / MSI `26.51 MiB`), and UI polish with owner visual approval ([performance & security report](docs/architecture/2026-12-24-phase-11.6.4-desktop-performance.md)). Next: macOS re-check of 11.6.4 changes and platform signing/notarization (`11.6.5+`).
   - **11.7 (`11.7.1`–`11.7.7` Planned, Not Implemented Yet):** Opt-in, disabled-by-default, provider-neutral encrypted cross-device synchronization via user-selected synchronized folders (first physical validation provider: Google Drive for desktop across macOS Apple Silicon and Windows 11).

---

## License & Contributing

- Licensed under the **Apache License, Version 2.0** — see [LICENSE](LICENSE) and [NOTICE](NOTICE).
- Contributions and multi-machine workflow guidelines: [CONTRIBUTING.md](CONTRIBUTING.md).
- Security boundaries and private vulnerability disclosure: [SECURITY.md](SECURITY.md).
