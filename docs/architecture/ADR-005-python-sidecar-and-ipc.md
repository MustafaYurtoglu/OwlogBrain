# ADR-005 — Self-Contained Python Runtime and Local Structured IPC

Status: Accepted by project owner (Phase 11.1 — subject to Phase 11.2 feasibility & verification gates).
Date: 2026-12-23.
Depends on: [ADR-002](ADR-002-memory-storage.md), [ADR-003](ADR-003-security-boundaries.md), [ADR-004](ADR-004-desktop-architecture.md).

## Context

Owlog Brain's core engine (`owlog/`) is pure Python 3.12+ standard library with zero third-party runtime dependencies, relying on SQLite `FTS5` + `fts5vocab` and Phase 10.5's OS-specific security primitives (`flock`/`LockFileEx`, NTFS DACLs, ancestor trust verification, handle-relative creation, post-open fd verification, and bounded killable DNS subprocesses).

The Phase 11 desktop application must:
1. Run on macOS (Apple Silicon; universal optional later) and Windows 11 (x64) with **zero manual developer prerequisites** (no user-installed Python, Node.js, or Rust).
2. Preserve 100% of existing Python core behavior and Phase 10.5 security invariants without duplicating them in Rust or JavaScript.
3. Communicate between the Tauri Rust supervisor and Python core **without opening any listening network port** (`127.0.0.1` HTTP/WebSocket servers are prohibited).
4. Enforce deterministic process lifecycle, timeouts, cancellation, strict argument validation, and explicit approval boundaries.

## Part 1 — Python Sidecar Packaging Evaluation

### Option A: Bundled Relocatable CPython (`astral-sh/python-build-standalone`) — **Recommended**

Bundle a pinned, SHA-256-verified release of `python-build-standalone` (CPython 3.12 or 3.13 `install_only_stripped`) alongside Owlog's read-only `owlog/` package inside the signed Tauri app resources directory.

- **Invocation:** Rust spawns `<bundle-resources>/python/bin/python3` (macOS) or `<bundle-resources>\python\python.exe` (Windows) directly via OS `exec`/`CreateProcess` (never via shell) with:
  - `-I` (isolated mode: ignores `PYTHONPATH`, `PYTHONHOME`, `PYTHON*` env vars, user site-packages, and CWD on `sys.path`),
  - `-B` (no `.pyc` writes into read-only signed app bundle),
  - `-u` (unbuffered binary stdio),
  - `-X utf8=1` (consistent UTF-8 across Windows locales),
  - explicit entrypoint path to `<bundle-resources>/owlog_worker.py` (which prepends only the verified bundle directory to `sys.path`).
- **SQLite FTS5 & `fts5vocab`:** Built into `python-build-standalone` CPython builds (verified via build-script inspection `-DSQLITE_ENABLE_FTS5`; must still be empirically verified against the downloaded runtime in Phase 11.2 and gated in CI via `CREATE VIRTUAL TABLE ... USING fts5(...)` + `fts5vocab`).
- **Size & Startup (unmeasured engineering targets):** Published `install_only_stripped` archives are ~21–23 MiB compressed (`22,986,874` bytes macOS arm64 / `22,419,587` bytes Windows x64 in release `20261215`); worker startup target is ~80–150 ms (unmeasured until empirically timed on the downloaded runtime). Do **not** trim stdlib modules until exact runtime dependency requirements are established.
- **Licensing:** `python-build-standalone` build tooling is MPL-2.0; CPython runtime is PSF-2.0; SQLite is Public Domain — compatible with Apache-2.0 distribution (retain required license notices in app About/Notices; verify bundled third-party library notices before redistribution).
- **Code Signing (distribution consideration, not a development prerequisite):** For public end-user installers (Phase 11.6), all bundled binaries/shared libraries (`.dylib`, `.so`, `.pyd`, `.dll`, `python3`/`python.exe`) are signed recursively with Developer ID + Hardened Runtime on macOS (inside-out signing before `.app`/`.dmg` notarization) and Authenticode on Windows. Zero runtime self-extraction into `%TEMP%` or `/tmp`. Local development and CI verification in Phases 11.2–11.5 require no paid signing certificates.
- **Subprocess compatibility:** Owlog's Phase 10.5.7C isolated DNS helper spawns `sys.executable`; with a real bundled Python executable, `sys.executable` works identically to standard CPython with zero bootloader quirks.

### Option B: Nuitka (`--standalone`) — **Measured Fallback**

Compiles `owlog/` to C and outputs a standalone native folder without a self-extracting bootloader.
- **Pros:** Native Mach-O/PE layout with fewer individual `.so`/`.dylib` files to sign; low AV false-positive rate.
- **Cons:** Slow CI builds (5–15+ min per platform), requires C toolchain + Nuitka license review per release, and `sys.executable` subprocess spawning (used by `owlog`'s isolated DNS helper) requires special handling for a frozen single entrypoint.
- **Role:** Keep as a documented fallback only if Phase 11.2 spike uncovers an unexpected macOS notarization blocker with `python-build-standalone`.

### Option C: PyInstaller (`--onefile` or `--onedir`) — **Rejected**

- `--onefile` self-extracts into temp directories at runtime, breaks direct child PID tracking/clean shutdown, complicates macOS notarization, and frequently triggers Windows Defender/SmartScreen heuristic false positives.
- `--onedir` avoids temp extraction but still carries GPL-2.0-with-exception bootloader overhead and AV false-positive risk without beating `python-build-standalone` on size, transparency, or `sys.executable` parity.

## Part 2 — Portless Local Structured IPC Architecture

```text
+-----------------------------------+
|  React + TypeScript (WebView)     |  Untrusted presentation layer; strict CSP;
|  No direct FS, shell, or network  |  no Node.js; no raw CLI flag construction
+-----------------+-----------------+
                  | Tauri v2 typed invoke() / Channel (in-process WebView IPC)
                  v
+-----------------------------------+
|  Rust Supervisor (Tauri Core)     |  Allowlisted commands; schema validation;
|  - Process lifecycle & Job Object |  explicit approval state machine;
|  - Timeouts & cancellation        |  native OS folder picker; URL allowlist
+-----------------+-----------------+
                  | Dedicated anonymous OS pipes (stdin / stdout)
                  | Content-Length framed JSON-RPC 2.0 (UTF-8, <= 4 MiB/frame)
                  | No listening TCP/UDP/HTTP port, no named pipe/Unix socket exposed
                  v
+-----------------------------------+
|  Bundled Python Worker (-I -B -u) |  Calls owlog/* core functions directly;
|  - Serializes writes via .lock    |  preserves Phase 10.5 ACL, ancestor-trust,
|  - Enforces deadline_guard        |  credential-refusal & offline defaults
+-----------------------------------+
```

### Protocol Contract (`owlog.rpc`)
- **Transport:** Anonymous OS pipes (`stdin` = Rust→Python requests; `stdout` = Python→Rust responses/progress; `stderr` = bounded diagnostic ring buffer, never parsed as protocol data). Because the pipes are inherited only by the child process, no other local process can connect to a port or socket.
- **Framing:** `Content-Length: <N>\r\n\r\n<UTF-8 JSON>` (same proven framing as LSP), hard frame cap **4 MiB** (protects both sides against unbounded memory allocation).
- **Messages:** Strict JSON-RPC 2.0 subset:
  - Request: `{"jsonrpc":"2.0","id":<u64>,"method":"<allowlisted_method>","params":{...}}`
  - Response: `{"jsonrpc":"2.0","id":<u64>,"result":{...}}` or `{"jsonrpc":"2.0","id":<u64>,"error":{"code":<i32>,"message":"...","data":{"owlog_exit":<i32>,"safe_detail":"..."}}}`
  - Cancel notification: `{"jsonrpc":"2.0","method":"$/cancel","params":{"id":<u64>}}`
- **No stdout pollution:** At worker startup, `owlog.rpc` captures file descriptor `1` exclusively for framed JSON-RPC and redirects Python `sys.stdout` to `sys.stderr` so accidental `print()` calls can never corrupt the framing stream.

### Process Lifecycle & Clean Termination
1. **Lazy spawn, no daemon:** Worker starts on app launch (or first command) and exits when the desktop window quits. Zero background service runs after app exit.
2. **Environment hygiene:** Rust spawns Python with `env_clear()` plus a minimal platform allowlist (`HOME`/`USERPROFILE`, `LOCALAPPDATA`, `APPDATA`, `SYSTEMROOT`, `COMSPEC`, `TEMP`/`TMP`, `PATH` for read-only tool detection, `OWLOG_HOME` only if explicitly configured, `OWLOG_EXCLUDE_PROJECTS` if set). Never forwards secrets or untrusted `PYTHON*` vars.
3. **Orphan prevention:**
   - **Windows:** Assign the Python child to a Win32 Job Object configured with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`. If the Rust process crashes or exits unexpectedly, Windows kernel automatically terminates the Python worker and any child (e.g., `git` or DNS helper).
   - **macOS:** Spawn in its own process group (`setpgid`), monitor parent PID / pipe EOF inside Python (worker immediately self-exits on stdin EOF), and on Rust drop send `shutdown` RPC → wait 1.5 s → `SIGTERM` to process group → wait 1.0 s → `SIGKILL` to process group.
4. **Crash recovery:** Unexpected worker exit surfaces a clear non-technical UI banner with a one-click **Restart Engine** action (bounded automatic restart max 1 time for idle crashes; never silently loops).

### Timeouts, Cancellation & Concurrency
- **Deadlines:** Every RPC method has a bounded default timeout enforced on **both** sides (e.g., `status`/`recall`/`resume`: 10 s; `init`/`remember`/`checkpoint`: 15 s; `--online` discovery/inspect: 30 s matching `owlog` budgets).
- **Cancellation:** User cancel sends `$/cancel` and aborts pending UI state; if the worker does not unwind within 2 s (e.g., blocked syscall), Rust recycles the worker process cleanly without corrupting Markdown/SQLite (protected by atomic writes and `OWLOG_HOME/.lock`).
- **Write serialization:** Rust dispatches mutating RPCs sequentially through an internal queue while `owlog/lock.py` continues to enforce cross-process locking against concurrent CLI usage (e.g., a coding agent running `bin/owlog` in a terminal while the desktop app is open).

### Argument Validation & Explicit Approval Boundaries
- **Zero raw CLI pass-through:** The WebView never sends shell strings or raw `argv` arrays. Every Tauri command accepts a strongly typed Rust struct (`serde` with `#[serde(deny_unknown_fields)]`), validates enums, length caps, and path formats, and maps to an allowlisted RPC method.
- **Directory selection boundary:** Enrolling a project uses a Rust-owned native OS folder picker (`rfd =0.18.0`, running on the OS UI main thread via `app.run_on_main_thread`, requiring zero extra Tauri frontend plugin permissions — `capabilities/default.json` remains `["core:default"]`). Rust and Python validate that the selected path is a readable non-symlink directory, not the filesystem root, and not overlapping `OWLOG_HOME` before preview or `init`.
- **Two-phase Rust-enforced approval tokens for sensitive actions (implemented in Phase 11.5.1 via `desktop/src-tauri/src/approval.rs`):**
  Sensitive actions cannot be executed by a single WebView `invoke()`. They require a two-step flow enforced in Rust memory:
  1. `preview_<action>` runs read-only inspection in Python (e.g., `project.enroll.preview`) and returns structured preview data plus a deterministic `preview_digest`. Rust issues a cryptographically random (`getrandom`) 64-hex single-use `approval_token` (120-second TTL, bounded pending map) bound to the exact action, canonical project path, project ID, SHA-256 normalized parameters digest, and `preview_digest`.
  2. The UI displays a plain-language confirmation dialog showing exact files/folders to be created. Only after explicit user confirmation does `confirm_<action>` run under a Rust `mutation_guard()` lock; Rust atomically consumes and validates the single-use token (rejecting expired, replayed, cancelled, or parameter-tampered requests) and passes `expected_preview_digest` to Python (`owlog.rpc --allow-approved-writes`), which revalidates filesystem state under `OWLOG_HOME/.lock` and rejects stale previews (`-32017`) before writing. Default `owlog.rpc` without `--allow-approved-writes` remains strictly read-only.
  - **Actions gated by explicit approval:**
    - `project.enroll.apply` (Phase 11.5.1 — initializes `.owlog/project.json` or explicitly shares memory with an existing project)
    - `memory.save.apply` (Phase 11.5.2 — creates a project/global Markdown memory note or supersedes an active note with explicit confirmation for agent observations)
    - `checkpoint.save.apply` (Phase 11.5.2 — saves a new semantic checkpoint without executing tests or overwriting mechanical hook metadata)
    - `agents.integration.apply` (Phase 11.5.3 — connects, repairs, disconnects, or rolls back project-local managed instruction blocks in `AGENTS.md` / `CLAUDE.md` / `GEMINI.md` with shared-file impact disclosure, mandatory confirmation for shared removal/rollback, and user-text preservation)
    - `hooks.manage.apply` (Phase 11.5.3 — enables or disables project-local lifecycle hooks for verified supported hosts while preserving existing project settings and never modifying global assistant configs; Gemini CLI and Codex Desktop remain manual)
    - `discover.online.execute`, `mcp.inspect.execute`, `repos.inspect.execute` (Phase 11.5.4 — strictly read-only on disk, enabled only under `--allow-consented-online`, gated by 120s single-use Rust consent tokens bound to exact sanitized outbound search plans; never transmit raw files, memory, checkpoints, private paths, credentials, or raw prompts; never write MCP configs, start servers, or clone repositories)
    - `skills.quarantine.execute` (Phase 11.5.5 — online-consented pinned skill download into private `OWLOG_HOME/quarantine/` with bounded limits and cancellation safety), `skills.install.apply` (separate explicit per-assistant approval bound to manifest SHA-256, destination, and reviewed findings with shared `.agents/skills` co-ownership enforcement), and `skills.manage.apply` (integrity-checked rollback, single-owner detach, and safe removal)

- **Bundled standalone CLI launcher & relocation handling (Phase 11.5.3):** Packaged builds bundle `resources/bin/owlog` (POSIX) / `resources/bin/owlog.cmd` (Windows, pending native Windows validation) invoking bundled CPython `3.13.18` (`-I -B -u -X utf8=1`) on `resources/owlog_cli.py` with zero host Python dependency. Because project-local instruction blocks (`AGENTS.md`/`CLAUDE.md`/`GEMINI.md`) and hook files embed the absolute launcher path, users should place `OwlogBrain.app` in a stable location (such as `/Applications/OwlogBrain.app`). If the app bundle moves or updates to a new path, instruction files automatically surface `Needs repair` (`outdated`), and snapshot-verified hook files surface a relocation conflict prompting a clean disable/rollback + re-enable rather than silently appending duplicate broken hook entries.

## Decision

Adopt **bundled `python-build-standalone` CPython (`-I -B -u`)** supervised by Tauri's Rust core over **portless Content-Length framed stdio JSON-RPC 2.0**, with Win32 Job Objects / POSIX process-group cleanup and Rust-enforced two-phase approval nonces.

## Consequences

- Zero network ports opened by Owlog Desktop; zero local HTTP CSRF/DNS-rebinding surface.
- Full compatibility with concurrent CLI usage (`bin/owlog` / `bin/owlog.cmd`) via shared Markdown files, SQLite FTS5, and `OWLOG_HOME/.lock`.
- Requires adding a thin, zero-dependency `owlog/rpc.py` module (in Phase 11.2) that wraps existing `owlog` core functions with structured JSON responses without altering CLI behavior.

## What Would Reverse This

- Phase 11.2 notarization testing on macOS shows signing `python-build-standalone` shared libraries is significantly less reliable than `Nuitka --standalone` (in which case we switch packaging only while keeping the exact same framed stdio JSON-RPC IPC contract).
