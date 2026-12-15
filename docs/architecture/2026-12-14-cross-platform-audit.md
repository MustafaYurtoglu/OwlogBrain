# Phase 10.5.1 — Cross-Platform Foundation Audit & Architecture Proposal (macOS & Windows First-Class)

- **Date:** 2026-12-14
- **Baseline Commits (Preserved Locally, Not Pushed):**
  - `3d3ffbf` — `feat: add evidence-guided recall, bounded discover, and CLI usability optimizations`
  - `f73cec9` — `test: add Phase 10.2 benchmark fixture builders and transcript metrics extractor`
  - `42f70a8` — `docs: record Phase 10.1D-10.2I benchmark results and cross-platform roadmap`
- **Verified Baseline Suite:** `237/237` tests passing sequentially on macOS Python 3.12.8, 3.13.1, and 3.14.6.
- **Scope:** Read-only code audit, platform abstraction design, Windows distribution evaluation, and test/CI strategy across all **39** production files (`38` Python modules in `owlog/` + `bin/owlog`) and the test suite (`tests/`). **No production compatibility edits or desktop packaging were implemented in this phase.**
- **Target Platforms:** **macOS** and **Windows** as first-class platforms; **Linux** desirable (best-effort), not a mandatory release blocker.

---

## 1. Executive Summary

Owlog Brain's core architecture (standard-library Python, canonical Markdown files, rebuildable SQLite FTS5 cache, offline-first CLI) is structurally well suited to cross-platform delivery. However, **the current production codebase cannot import or run on Windows today**:

1. **Three unconditional POSIX-only module imports crash CLI startup on Windows:** `fcntl` ([`owlog/lock.py:5`](../../owlog/lock.py#L5)), `resource` ([`owlog/bench.py:7`](../../owlog/bench.py#L7)), and `resource` ([`owlog/mcp.py:15`](../../owlog/mcp.py#L15)) — all imported eagerly by [`owlog/cli.py`](../../owlog/cli.py).
2. **Core filesystem, indexing, Git, and timeout primitives crash at runtime on Windows:** `os.fchmod` (`atomic.py`, `audit.py`, `bench.py`, `lock.py`, `install.py`), `os.pread` (`audit.py`), `os.O_DIRECTORY` / `os.O_NONBLOCK` / `dir_fd` (`git_fingerprint.py`), `selectors.DefaultSelector` on pipes (`identity.py:bounded_git` -> `WinError 10038`), `signal.SIGALRM` / `signal.setitimer` (`unified.py`, `lifecycle.py`), SQLite read-only URI encoding (`index.py:open_reader` percent-encoding `C:` to `C%3A`), and missing `os.O_BINARY` on low-level `os.open` writes.
3. **Security boundaries have critical Windows-specific gaps:** `Path.is_symlink()` does **not** detect Windows NTFS junctions (`mklink /J`) or mount-point reparse points on Python 3.12+; Windows reserved device names (`CON`, `NUL`, `AUX`, `PRN`, `COM1`–`COM9`, `LPT1`–`LPT9`), NTFS Alternate Data Streams (`:`), drive-relative paths, and `os.chmod` no-op ACL semantics are not yet handled.
4. **Launchers, hooks, and host detection are macOS/POSIX-specific:** `bin/owlog` is a POSIX `#!/bin/sh` wrapper invoking `python3`; `hooks.py` uses `shlex.join` and rejects `:` and `\`; `readiness.py` checks `python3` and macOS/Linux browser paths only; `agents.py` inspects `/Applications/*.app` via `Info.plist`.

**Important verification boundary:** Mac-only simulation cannot prove Windows behavior for file locking, NTFS junctions/reparse points, `os.replace` contention, SQLite FTS5 + `fts5vocab` DLL builds, Git for Windows, or CMD/PowerShell quoting. Native Windows CI and real-device validation are mandatory exit gates for Phase 10.5.

---

## 2. Production Component Classification Matrix (All 39 Files)

| Classification | Count | Production Files | Summary Reason |
| --- | ---: | --- | --- |
| **Already portable** | 12 | `owlog/__init__.py`, `owlog/__main__.py`, `owlog/budget.py`, `owlog/errors.py`, `owlog/paths.py`, `owlog/policy.py`, `owlog/profiles.py`, `owlog/query.py`, `owlog/repos.py`, `owlog/resume.py`, `owlog/search.py`, `owlog/session.py` | Pure stdlib logic/formatting/URL parsing using `pathlib` and UTF-8. (`session.py` and `search.py` rely on `atomic.py` / `security.py` / `index.py` for OS safety.) |
| **Requires platform abstraction** | 16 | `owlog/atomic.py`, `owlog/audit.py`, `owlog/bench.py`, `owlog/benchmark.py`, `owlog/checkpoint.py`, `owlog/cli.py`, `owlog/context.py`, `owlog/discover.py`, `owlog/evidence.py`, `owlog/index.py`, `owlog/install.py`, `owlog/markdown.py`, `owlog/security.py`, `owlog/stack.py`, `owlog/status.py`, `owlog/store.py` | Uses POSIX-only `os.fchmod`/`os.pread`/`resource`, `is_symlink()` without junction/reparse checks, SQLite URI formatting, `os.O_BINARY` omission, Windows path/reserved-name edge cases, or POSIX `PATH`/`chmod` assumptions. |
| **Requires Windows-specific implementation** | 8 | `bin/owlog`, `owlog/agents.py`, `owlog/git_fingerprint.py`, `owlog/hooks.py`, `owlog/identity.py`, `owlog/lifecycle.py`, `owlog/lock.py`, `owlog/readiness.py`, `owlog/stub.py`, `owlog/unified.py` *(10 files including `mcp.py` below — see notes)* | Requires Win32/`msvcrt` file locking, native Windows launcher (`bin/owlog.cmd` + `.ps1`), non-`SIGALRM` deadline guard, non-`selectors` pipe reader for `bounded_git`, non-`dir_fd` safe file probe, Windows CMD/PowerShell hook quoting, Windows `python`/`py` & browser discovery, and Windows desktop/CLI agent detection. |
| **Requires native-device verification** | *(cross-cutting)* | `lock.py`, `atomic.py`, `index.py`, `security.py`, `git_fingerprint.py`, `identity.py`, `install.py`, `hooks.py`, `lifecycle.py`, `stub.py`, `readiness.py`, `bin/owlog.cmd` | Must be verified on real Windows 10/11 NTFS and macOS APFS (junctions, symlinks, antivirus/indexer `os.replace` contention, FTS5 + `fts5vocab`, Git for Windows linked worktrees, CMD/PowerShell, Obsidian CRLF/BOM). |
| **Unsupported or uncertain (needs native check)** | 1 (+ host paths) | `owlog/mcp.py` (Windows global config locations for `codex`, `claude`, `grok`, `codex-desktop`), plus `owlog/agents.py` Windows desktop app bundle paths (`codex-desktop`, `claude-desktop`) | Global config locations on Windows (`%USERPROFILE%\.codex`, `%APPDATA%`, `%LOCALAPPDATA%`) and Windows desktop app install layouts have not been independently verified on a Windows host yet; must remain marked `unverified`/`unsupported` until verified natively. |

*(Count note: 12 already portable + 16 platform abstraction + 10 Windows-specific [`bin/owlog`, `agents.py`, `git_fingerprint.py`, `hooks.py`, `identity.py`, `lifecycle.py`, `lock.py`, `readiness.py`, `stub.py`, `unified.py`] + 1 uncertain/abstraction [`mcp.py`] = 39 total production files.)*

---

## 3. Exact Audit Findings (File, Symbol, Severity & Priority)

### Priority P0 — Hard Import / Runtime Crashes on Windows

| ID | Area | File & Symbol(s) | Exact Finding |
| --- | --- | --- | --- |
| **P0-1** | File locking | [`owlog/lock.py:5, 47-55`](../../owlog/lock.py#L5-L55) (`exclusive`) | Unconditional `import fcntl` fails at CLI import time on Windows; `os.fchmod(fd, 0o600)` and `fcntl.flock` do not exist on Windows. |
| **P0-2** | RSS metrics imports | [`owlog/bench.py:7, 17-21, 58`](../../owlog/bench.py#L7-L58), [`owlog/mcp.py:15, 731`](../../owlog/mcp.py#L15), [`owlog/benchmark.py:1610-1612`](../../owlog/benchmark.py#L1610-L1612) | Unconditional `import resource` in `bench.py` and `mcp.py` crashes CLI import on Windows. `bench.py:53-58` also calls `os.fchmod` and omits `os.O_BINARY`. |
| **P0-3** | Atomic writes & creates | [`owlog/atomic.py:18, 32, 44, 58`](../../owlog/atomic.py#L12-L64) (`atomic_write`, `atomic_create`) | `os.fchmod(fd, mode)` raises `AttributeError` on Windows. `os.replace(tmp_path, path)` has no short retry on Windows sharing violations (`PermissionError` / `WinError 5`/`32`) and leaks `tmp_path` on error. `os.link()` in `atomic_create` fails on non-NTFS volumes/shares. |
| **P0-4** | Append-only audit log | [`owlog/audit.py:78-94`](../../owlog/audit.py#L72-L97) (`_append_line`) | `os.fchmod(fd, 0o600)` and `os.pread(fd, 1, size - 1)` do not exist on Windows. `os.open` omits `os.O_BINARY` (risking `\r\n` translation). Catching broad `OSError` at line 83 mislabels Windows permission/sharing errors as `"Refusing a symlinked audit log."`. |
| **P0-5** | SQLite read-only URI & rebuild | [`owlog/index.py:64-65, 131, 296-299`](../../owlog/index.py#L58-L74) (`open_reader`, `_rebuild`, `os_replace`) | `"file:" + quote(path.as_posix(), safe="/") + "?mode=ro"` turns `C:/Users/...` into `file:C%3A/Users/...?mode=ro`, breaking **every** `recall` on Windows. Rebuilding `index.sqlite` via `os.replace` fails with `PermissionError` if any reader holds an open handle on Windows. |
| **P0-6** | Bounded Git subprocess | [`owlog/identity.py:455-511`](../../owlog/identity.py#L455-L511) (`_git_output`, `bounded_git`) | `selectors.DefaultSelector().register(process.stdout, ...)` raises `OSError: [WinError 10038]` on Windows (pipes are not selectable sockets). `bounded_git` hardcodes `PATH = os.defpath + ":/opt/homebrew/bin"` (wrong separator, omits `git.exe`, drops `SYSTEMROOT`/`PATHEXT`/`USERPROFILE`). `_git_output` uses `text=True` without `encoding="utf-8"` (defaults to `cp1252` on Windows). |
| **P0-7** | Git dirty-file probe | [`owlog/git_fingerprint.py:31-58, 67`](../../owlog/git_fingerprint.py#L31-L69) (`probe`, `git_facts`) | `os.O_DIRECTORY`, `os.O_NOFOLLOW`, `os.O_NONBLOCK`, `dir_fd=directory`, and `os.stat(..., dir_fd=...)` are unavailable or raise `NotImplementedError` on Windows. Line 67 `top.rstrip(b"\n")` leaves `\r` from Git for Windows, breaking `Path(...).resolve() == root.resolve()`. Line 54 `stat.S_IXUSR` reflects file extension, not POSIX exec bit. |
| **P0-8** | Deadline signals | [`owlog/unified.py:120-164`](../../owlog/unified.py#L120-L164) (`ResearchBudget.get`), [`owlog/lifecycle.py:352-369`](../../owlog/lifecycle.py#L349-L369) (`dispatch`) | `signal.SIGALRM` and `signal.setitimer(signal.ITIMER_REAL, ...)` do not exist on Windows; crashes online `discover` and every `hooks dispatch`. |
| **P0-9** | Skill install file writes | [`owlog/install.py:261-266, 1176-1186`](../../owlog/install.py#L1176-L1190) (`install`, `_write_new`) | `os.fchmod(fd, 0o600)` crashes on Windows; `os.open` omits `os.O_BINARY` (corrupting SHA-256 verification on `\n` -> `\r\n`). Directory `rename` / `_remove_tree` can hit Windows handle-locking `PermissionError` without bounded retry. |
| **P0-10** | CLI launcher & stub path | [`bin/owlog:1-11`](../../bin/owlog), [`owlog/stub.py:16, 42-51`](../../owlog/stub.py#L16-L52) (`_LAUNCHER`, `launcher_state`) | `bin/owlog` is POSIX `#!/bin/sh` calling `exec python3`. `stub.py` hardcodes `bin/owlog` and checks `os.access(target, os.X_OK)` (which returns `True` for non-executable `.txt` files on Windows). |

### Priority P1 — Security Boundaries, Path Normalization & Host Integrations

| ID | Area | File & Symbol(s) | Exact Finding |
| --- | --- | --- | --- |
| **P1-1** | NTFS junctions & reparse points | [`owlog/security.py:63-139`](../../owlog/security.py#L61-L140), plus `atomic.py`, `audit.py`, `store.py`, `checkpoint.py`, `evidence.py`, `install.py`, `hooks.py`, `index.py`, `identity.py`, `readiness.py`, `context.py`, `stack.py`, `discover.py`, `mcp.py`, `stub.py` | **High security risk:** Python 3.12+ `Path.is_symlink()` returns `False` for Windows NTFS directory junctions (`mklink /J`) and volume mount points. An unprivileged Windows user can create a junction pointing outside `OWLOG_HOME` or the project root and bypass every current `.is_symlink()` check! Must check `is_symlink() or is_junction()` AND `FILE_ATTRIBUTE_REPARSE_POINT` via `os.lstat(path).st_file_attributes` on `win32`. |
| **P1-2** | Reserved names, ADS, drives, UNC, long paths | [`owlog/security.py:130-140`](../../owlog/security.py#L130-L140) (`safe_child`), [`owlog/context.py:212, 311`](../../owlog/context.py#L212), [`owlog/evidence.py:222-246`](../../owlog/evidence.py#L222-L246), [`owlog/markdown.py:180-186`](../../owlog/markdown.py#L180-L186), [`owlog/readiness.py:327`](../../owlog/readiness.py#L327), [`owlog/stack.py:181`](../../owlog/stack.py#L181) | `safe_child` and relative-path validators do not reject Windows reserved device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`, with or without extensions), NTFS Alternate Data Streams (`file.md:stream`), trailing dots/spaces, or `< > : " \| ? *`. `context.py:212`, `stack.py:181`, and `readiness.py:327` only check `startswith("/")` and miss `C:\...`, `C:foo` (drive-relative), and `\\server\share` (UNC). Long paths (>260 chars) may fail on Windows when `LongPathsEnabled` is `0` unless guarded cleanly. |
| **P1-3** | Project identity & path case | [`owlog/identity.py:47-49, 120, 140, 207`](../../owlog/identity.py#L47-L49), [`owlog/security.py:86, 91-96`](../../owlog/security.py#L86-L96) | `path_project_id` hashes `str(resolved).encode("utf-8")`. On macOS this MUST stay byte-identical so existing stores never break. On Windows, drive-letter casing (`c:\` vs `C:\`), extended prefixes (`\\?\C:\`), or 8.3 short names (`PROGRA~1`) can cause `str(resolved) in registration.paths` or `refuse_overlapping_home` mismatches if not normalized consistently. |
| **P1-4** | File permissions & ACL boundary | [`owlog/security.py:105`](../../owlog/security.py#L105), [`owlog/atomic.py:35, 63`](../../owlog/atomic.py#L35), [`owlog/stub.py:131, 234, 273`](../../owlog/stub.py#L131), [`owlog/hooks.py:261, 320`](../../owlog/hooks.py#L261) | `os.chmod(..., 0o600/0o700)` on Windows only toggles the read-only attribute and does **not** enforce owner-only NTFS ACLs. Same-account security note already applies on macOS; on multi-user Windows machines, `%USERPROFILE%` / `%LOCALAPPDATA%` inherits user-private ACLs by default, whereas custom `--home` directories outside `%USERPROFILE%` may inherit broader ACLs. Must be documented honestly (and optionally tightened via Win32 or kept inside user-profile defaults). |
| **P1-5** | Hooks & shell quoting | [`owlog/hooks.py:27, 33, 52-63, 82, 86-93, 154`](../../owlog/hooks.py#L27-L156) | `_SAFE` rejects `:` and `\` (fails on every Windows absolute path). `shlex.join(argv)` emits POSIX single quotes (invalid in `cmd.exe`). Line 82 checks `root.resolve() == Path("/")` instead of `Path(root.resolve().anchor)`. `banned` global paths omit Windows `%APPDATA%`/`%LOCALAPPDATA%` agent config locations. |
| **P1-6** | Readiness checks on Windows | [`owlog/readiness.py:27-36, 131-140, 258, 393`](../../owlog/readiness.py#L27-L144) | Checks `lookup("python3")` only (fails on standard Windows Python installs that provide `python.exe`/`py.exe`, and can false-positive on the WindowsApps Store redirect stub!). `_browser_status` has no Windows Chrome/Edge/ms-playwright paths. `_read_bounded:258` rejects `st_nlink != 1` (can fail on FAT32/exFAT/virtualized mounts where `st_nlink == 0`; `> 1` is safer). |
| **P1-7** | Agent detection & MCP paths | [`owlog/agents.py:15-20, 49, 56, 211-239`](../../owlog/agents.py#L14-L60), [`owlog/mcp.py:70-103, 712-728`](../../owlog/mcp.py#L70-L103), [`owlog/install.py:1213-1225`](../../owlog/install.py#L1213-L1225) | `agents.py` hardcodes macOS `.app` bundles + `Info.plist`. `mcp.py` hardcodes `~/.grok/config.toml`, `~/.codex/config.toml`, `~/.claude.json`; Windows config roots need native verification before claiming support. `install.py:_refuse_global` does case-sensitive path equality (`path == forbidden`). |

### Priority P2 — Benchmarks, Obsidian, Line Endings & UX Polish

| ID | Area | File & Symbol(s) | Exact Finding |
| --- | --- | --- | --- |
| **P2-1** | Benchmark harness | [`owlog/benchmark.py:1484, 1610`](../../owlog/benchmark.py#L1484) | Hardcodes `os.defpath + ":/opt/homebrew/bin"` and `import resource`. |
| **P2-2** | Obsidian & CRLF / BOM | [`owlog/markdown.py:131`](../../owlog/markdown.py#L131), [`owlog/store.py:267, 298`](../../owlog/store.py#L267), [`owlog/status.py:37, 107`](../../owlog/status.py#L37) | `store.py` uses `read_text(encoding="utf-8")` so CRLF (`\r\n`) normalizes to `\n` automatically (preserving `content_hash` on LF-only canonical writes). UTF-8 BOM (`\ufeff`, added by Windows Notepad) is intentionally rejected by `markdown.py:131`. `status.py` cloud-sync warning only mentions iCloud/Dropbox — should also mention **OneDrive** on Windows (live SQLite + OneDrive sync causes corruption/lock errors). |
| **P2-3** | Stub budget with longer Windows paths | [`owlog/stub.py:16-28`](../../owlog/stub.py#L16-L28) | Managed stub is currently `644` chars on `/path/to/OwlogBrain/bin/owlog` (`49` chars). A long Windows install path (`C:\Users\...\AppData\Local\Programs\OwlogBrain\bin\owlog.cmd`) could push `STUB` slightly above `650` chars if tests hardcode `< 650` with live `_LAUNCHER`; the hard ceiling is `1,600` chars, and tests should measure path-independent overhead separately from install-path length. |
| **P2-4** | Offline-first behavior | `owlog/discover.py`, `owlog/mcp.py`, `owlog/repos.py`, `owlog/unified.py` | Offline-first architecture is already OS-independent (`urllib.request`, `socket.getaddrinfo`, `ipaddress`). Online TLS certificate verification on Windows uses the system certificate store via Python's `ssl.create_default_context()` — verify on native Windows (including bundled Python builds!). |

---

## 4. Minimal Platform Abstraction Architecture Proposal

Introduce **one** narrow standard-library-only module: `owlog/platform_compat.py` (never named `platform.py`, to avoid shadowing stdlib `platform`). Keep all domain logic, Markdown/checkpoint formats, SQLite schema, CLI flags, and security policies unchanged.

### Proposed `owlog/platform_compat.py` Surface

| Capability | POSIX (`darwin` / `linux`) Implementation | Windows (`win32`) Implementation | Callers Replaced |
| --- | --- | --- | --- |
| **Reparse / Link Detection** `is_link_or_reparse(path)` | `path.is_symlink()` | `path.is_symlink()` OR `os.path.isjunction(path)` OR `bool(os.lstat(path).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)` (handles symlinks, NTFS junctions, and mount points) | `security.py`, `atomic.py`, `audit.py`, `store.py`, `checkpoint.py`, `evidence.py`, `install.py`, `hooks.py`, `index.py`, `identity.py`, `readiness.py`, `context.py`, `stack.py`, `discover.py`, `mcp.py`, `stub.py` |
| **Windows Filename & Path Guards** `is_unsafe_windows_name(name)`, `is_absolute_or_drive_path(raw)`, `normalize_path_key(path)` | Rejects `/`, `\`, `\0`, `..` (unchanged); `normalize_path_key(p)` returns `str(p)` | Additionally rejects reserved device stems (`CON`, `PRN`, `AUX`, `NUL`, `COM1–9`, `LPT1–9`), `:`, trailing `.` / space, `< > " \| ? *`, `C:` drive-relative and `\\server\share` UNC in relative paths; `normalize_path_key(p)` strips `\\?\` prefix & casefolds drive+path for comparisons | `security.py`, `evidence.py`, `context.py`, `markdown.py`, `readiness.py`, `stack.py`, `install.py`, `hooks.py` |
| **Exclusive File Lock** `lock_fd(fd)` / `unlock_fd(fd)` | `fcntl.flock(fd, LOCK_EX / LOCK_UN)` | Win32 `LockFileEx` / `UnlockFileEx` via `ctypes.windll.kernel32` (blocking, whole-file exclusive lock, OS-released on process crash; avoids `msvcrt.locking`'s 10-second timeout limit!) | `lock.py` |
| **Safe Low-Level Open & Modes** `open_nofollow_flags(base)`, `apply_mode_fd(fd, mode)`, `apply_mode_path(path, mode)` | Adds `O_NOFOLLOW`; calls `os.fchmod` / `os.chmod` | Adds `os.O_BINARY` (no `\r\n` mangling); pre-checks `is_link_or_reparse`; `apply_mode_*` is a safe no-op for POSIX group/other bits (never strips owner write bit) | `atomic.py`, `audit.py`, `bench.py`, `lock.py`, `install.py`, `security.py` |
| **Safe Atomic Replace & Create** `replace_file(src, dst)`, `create_exclusive_file(path, data, mode)` | `os.replace` / `os.link` + `unlink` | Bounded retry loop (e.g., 5 attempts, 10–50ms backoff) on `PermissionError` (`WinError 5`/`32`) with guaranteed `tmp` cleanup; `create_exclusive_file` uses `os.O_CREAT \| os.O_EXCL \| os.O_WRONLY \| os.O_BINARY` (works on NTFS, FAT32, exFAT) | `atomic.py`, `index.py`, `install.py` |
| **Tail Byte Read** `read_last_byte(fd, size)` | `os.pread(fd, 1, size - 1)` | `os.lseek(fd, size - 1, os.SEEK_SET)` + `os.read(fd, 1)` + restore to `SEEK_END` (under existing `exclusive(home)` lock) | `audit.py` |
| **SQLite Read-Only URI** `sqlite_ro_uri(path)` | `path.resolve().as_uri() + "?mode=ro"` (verify `#` / `?` escaping!) | `path.resolve().as_uri() + "?mode=ro"` -> produces valid `file:///C:/Users/.../index.sqlite?mode=ro` | `index.py` |
| **Bounded Subprocess & Pipe Read** `safe_git_env()`, `run_bounded_command(cmd, deadline, max_bytes, env)` | Minimal clean env (`PATH`, `HOME`, `GIT_TERMINAL_PROMPT=0`); worker reader thread + `process.wait(timeout)` | Minimal clean env preserving `PATH`, `PATHEXT`, `SYSTEMROOT`, `COMSPEC`, `USERPROFILE`, `HOME`, `GIT_TERMINAL_PROMPT=0`; `CREATE_NO_WINDOW` flag; dedicated reader thread reading chunks up to `max_bytes` with `deadline` timeout (works identically on macOS, Windows, and Linux — eliminates `selectors` pipe bug!) | `identity.py`, `benchmark.py` |
| **Safe Regular File Probe** `read_regular_file_bounded(root, rel, max_bytes)` | Existing `dir_fd` + `O_NOFOLLOW` + `fstat`/`stat` TOCTOU check | Component-by-component `is_link_or_reparse` check + `os.open(..., O_RDONLY \| O_BINARY)` + `fstat` (`S_ISREG`, `st_nlink <= 1`, `st_size <= max_bytes`) + post-read `lstat` inode/dev/mtime/size identity check | `git_fingerprint.py` |
| **Cross-Platform Deadlines** | Keep `signal.SIGALRM` OR unify on non-signal deadline guards | Replace `SIGALRM` in `unified.py` (`ResearchBudget.get`) with per-request `socket` timeout = `max(0.5, deadline - clock())` + byte-loop deadline check; replace `SIGALRM` in `lifecycle.py:dispatch` with bounded `deadline` checks + watchdog thread / `read` cap | `unified.py`, `lifecycle.py` |
| **Process RSS** `max_rss()` | `resource.getrusage(RUSAGE_SELF).ru_maxrss` (`bytes` on macOS, `kilobytes` on Linux) | `GetProcessMemoryInfo` (`PROCESS_MEMORY_COUNTERS.PeakWorkingSetSize` in `bytes`) via `ctypes` (`psapi.dll` / `kernel32.dll`), falling back cleanly to `(0, "unknown")` on error | `bench.py`, `mcp.py`, `benchmark.py` |
| **Launcher & Host Helpers** `launcher_path()`, `is_launcher_executable()`, `format_shell_command()`, `find_python()`, `browser_candidates()` | `bin/owlog`, `os.X_OK`, `shlex.join`, `python3`, macOS/Linux browser paths | `bin/owlog.cmd`, suffix check (`.cmd`/`.bat`/`.exe`), `subprocess.list2cmdline`, `py` / `python` (filtering `WindowsApps` Store stubs!), Windows Chrome/Edge/`%LOCALAPPDATA%\ms-playwright` | `stub.py`, `hooks.py`, `readiness.py`, `agents.py` |

### Backward Compatibility of Project IDs & Existing Memory
- **macOS (`darwin`) & Linux:** `path_project_id(resolved)` continues hashing `str(resolved).encode("utf-8")` verbatim — **zero migration, zero project ID change, 100% backward compatibility** with all existing `~/.owlog` stores and `.owlog/project.json` pointers.
- **Windows (`win32`):** Always resolve via `Path.resolve(strict=True)` (which uses `GetFinalPathNameByHandleW`), strip any `\\?\` extended-length prefix for canonical display/hashing (unless path length > 240 chars requires `\\?\`), normalize drive letter to uppercase (`C:\...`), and compare registered paths using `normalize_path_key()` (case-insensitive on `win32`) so `C:\Repo` and `c:\repo` never spuriously mismatch `load_bound_project`.
- **Canonical data formats:** Markdown frontmatter (`---`), LF (`\n`) line endings, `content_hash`, SQLite schema `user_version = 1`, `audit.jsonl`, and checkpoint JSON remain **100% byte-compatible across macOS and Windows**.

---

## 5. Windows Distribution & Future Desktop Runtime Strategy

*(Evaluation only — no desktop packaging implemented in Phase 10.5.1.)*

### 5.1 Native Windows CLI Launchers (Phase 10.5)
- Ship **`bin/owlog.cmd`** alongside POSIX **`bin/owlog`** (plus optional **`bin/owlog.ps1`** for direct PowerShell invocation):
  - Works natively in both **CMD** (`C:\...\bin\owlog.cmd ...`) and **PowerShell** (`& "C:\...\bin\owlog.cmd" ...` or `bin\owlog.ps1`) without editing `PATH` or PowerShell profiles.
  - Sets `PYTHONPATH=%ROOT%;%PYTHONPATH%` cleanly scoped with `setlocal` so the parent shell environment is never polluted.
  - **Safe Python runtime discovery order (never falling into the Microsoft Store stub trap!):**
    1. Explicit `OWLOG_PYTHON` env var (if set and regular non-symlink `.exe`).
    2. Bundled runtime sibling (e.g., `%ROOT%\runtime\python\python.exe` for future Phase 11 desktop packages).
    3. Windows Python Launcher: `py -3 -B -m owlog %*` (verify `py.exe` exists).
    4. `python.exe` on `PATH` ONLY if not under `...\Microsoft\WindowsApps\python.exe` (which is a zero-byte Store redirect stub when Python isn't installed!).
    5. Otherwise print a clear actionable error (exit non-zero) rather than opening the Microsoft Store.

### 5.2 Bundled Python Runtime for Future Phase 11 Desktop (Tauri + React + TypeScript)
To satisfy the permanent requirement that **ordinary end users never manually install Python, Node.js, Rust, or developer tools**:
- **Preferred integration model:** Bundle a self-contained, signed Python 3.12/3.13 runtime alongside the `owlog/` package inside the Tauri application resources (`sidecar` / bundled resource directory), invoked directly via Tauri's backend Rust command layer using explicit argv arrays (never `shell=True`, never `cmd /c`).
- **Runtime candidate evaluation:**
  - **Windows:** `python-build-standalone` (relocatable CPython with full stdlib + `sqlite3` + `FTS5` + `fts5vocab` + `ssl` + `tomllib`) OR official Windows embeddable zip (must explicitly verify `sqlite3.dll` FTS5 + `fts5vocab` + `ssl` CA bundle on native Windows!).
  - **macOS:** Relocatable signed universal/arm64+x86_64 `python-build-standalone` framework inside `OwlogBrain.app/Contents/Resources/` (notarization-compatible).
- **SQLite FTS5 startup verification:** Both CLI (`owlog status` / `index.py:assert_fts5`) and future desktop startup run an in-memory probe verifying **both** `fts5` AND `fts5vocab` (`owlog/index.py:217`) with `tokenize = 'porter unicode61'`.
- **Safe agent discovery on Windows:** Use `shutil.which` (`PATHEXT` handles `.exe`, `.cmd`, `.bat`), explicitly reject `WindowsApps` redirect stubs where applicable, never execute discovered agent binaries during `agents status`, and keep unverified Windows desktop app/MCP paths explicitly labeled `unverified`/`unsupported` until natively tested.

---

## 6. Cross-Platform Test & CI Strategy

### Clear Separation: Simulated vs. Native OS Verification

| Tier | Runs On | What It Verifies | What It CANNOT Prove |
| --- | --- | --- | --- |
| **Tier 1: Platform-independent unit tests** | macOS, Windows, Linux | Retrieval, FTS5 ranking, Markdown parsing, evidence extraction, discover budgets, CLI flags, security regexes, synthetic HTTP discovery. | OS-level locking, NTFS semantics, native shell launchers. |
| **Tier 2: Simulated Windows unit tests** | macOS & Windows | `PureWindowsPath` / string parsing for drive letters (`C:\`), drive-relative (`C:foo`), UNC (`\\srv\share`), reserved device names (`CON`, `NUL`, `COM1.md`), ADS (`:`), SQLite URI generation (`file:///C:/...`), `list2cmdline` hook formatting, MS Store stub filtering, `platform_compat` unit logic with mocks. | Real kernel locking (`LockFileEx`), real NTFS junctions (`mklink /J`), real `os.replace` sharing violations, real Git for Windows, real CMD/PowerShell execution, real Windows `sqlite3.dll`. |
| **Tier 3: Native Windows integration tests** | **Real Windows 10/11 only** | Cross-process `exclusive()` contention via `LockFileEx`; `mklink /J` junction refusal across `OWLOG_HOME`, memory, audit, checkpoints, and repo pointers; symlink refusal (under Developer Mode / CI admin); `atomic_write` + `index.rebuild` under concurrent reader handles; `sqlite3` `fts5` + `fts5vocab` + `open_reader` URI; `bin\owlog.cmd` & `owlog.ps1` in both CMD and PowerShell; Git for Windows `git_facts()` & linked worktree (`git worktree add`); `install`/`verify`/`rollback`/`remove` SHA-256 parity; `hooks dispatch` without `SIGALRM`; `readiness` with `python.exe`/`py.exe`. | macOS APFS / `Info.plist` / `0700`/`0600` mode enforcement. |
| **Tier 4: Native macOS integration tests** | **Real macOS only** | Existing `237`-test suite + `0700`/`0600` POSIX mode checks, `O_NOFOLLOW` / `dir_fd` TOCTOU probe, `bin/owlog` POSIX launcher, `/Applications/*.app` `Info.plist` detection, APFS symlink refusal, Python 3.12/3.13/3.14 sequential verification. | Windows kernel & NTFS behavior. |

### Proposed Automated CI Matrix (GitHub Actions — Phase 10.5.5)
- **Mandatory release-gate runners:**
  - `macos-latest` × Python `3.12`, `3.13`, `3.14`
  - `windows-latest` × Python `3.12`, `3.13`, `3.14`
- **Best-effort secondary runner:**
  - `ubuntu-latest` × Python `3.12`, `3.14` (non-blocking or advisory)
- **Existing test adjustments needed before Windows CI goes green:**
  - Gate POSIX-only `stat.S_IMODE(...) & 0o077 == 0` assertions in `test_context.py`, `test_install.py`, `test_lifecycle.py`, `test_memory.py`, `test_security.py` behind `@unittest.skipIf(sys.platform == "win32", ...)` and pair with Windows-native NTFS junction & ACL/file-safety tests.
  - Guard `Path.symlink_to()` tests on Windows when unprivileged (skip gracefully with explicit message on `WinError 1314`, while ALWAYS running unprivileged NTFS junction tests!).
  - Replace hardcoded `bin/owlog` invocations in `test_agents.py`, `test_install.py`, and `test_benchmark_extractor.py` with `platform_compat.launcher_path()`.
  - Remove `SIGALRM`-specific assumptions in `test_unified.py` and `fcntl`/`resource` assumptions in `test_security.py`.

### Mandatory Real-Device Windows Validation Checklist (Before Closing Phase 10.5)
- [ ] Clean Windows 11 machine (non-admin standard user account, NO Developer Mode, NO WSL) with official python.org Python 3.12/3.13 + Git for Windows.
- [ ] Run `bin\owlog.cmd --help`, `init`, `remember`, `recall`, `resume`, `discover`, `checkpoint save`, `status --rebuild` from **both** `cmd.exe` and `powershell.exe`, including a project path containing spaces and non-ASCII characters (e.g., Turkish `İ/ğ/ş`).
- [ ] Verify unprivileged `mklink /J` junction attack against `OWLOG_HOME`, `memory/`, `audit.jsonl` parent, `.owlog/`, and `--file` pointers is refused cleanly.
- [ ] Verify two concurrent writer processes (`remember` / `checkpoint save` / `status --rebuild`) serialize cleanly under `LockFileEx` with zero corruption or unhandled `PermissionError`.
- [ ] Verify `git worktree add` linked worktree + dirty tracked/untracked files fingerprint cleanly via `git_facts()` and `readiness`.
- [ ] Verify SQLite `FTS5` + `fts5vocab` + `open_reader` read-only URI succeed on native Windows Python.
- [ ] Verify Obsidian on Windows opening a project memory folder read-only (CRLF save test + OneDrive warning visibility).
- [ ] Verify native agent CLI detection (`codex`, `claude`, `grok`, `node`, `npm`, `git`) and hook preview quoting on Windows without executing agent binaries.

---

## 7. Recommended Phase 10.5 Implementation Subphases

| Subphase | Scope | Key Deliverables & Exit Gate |
| --- | --- | --- |
| **10.5.1 (Completed)** | Cross-Platform Audit & Architecture | Preservation commits (`3d3ffbf`, `f73cec9`, `42f70a8`) + this audit report. |
| **10.5.2** | Core Platform Abstraction, Locking, Atomic Writes & SQLite | Add `owlog/platform_compat.py`; migrate `lock.py`, `atomic.py`, `audit.py`, `bench.py`, `index.py`, `install.py`, `mcp.py`, `benchmark.py` off `fcntl`/`resource`/`os.fchmod`/`os.pread`/broken SQLite URI; add `LockFileEx` + `os.replace` retry + `O_BINARY`. Gate: full suite passes on macOS + simulated Windows unit tests pass. |
| **10.5.3** | Reparse-Point Security, Path Guards, Git & Deadlines | Upgrade all symlink guards to `is_link_or_reparse` (NTFS junctions + reparse points); add Windows reserved-name/ADS/drive/UNC guards; replace `selectors` pipe reader in `identity.py`, `dir_fd` probe in `git_fingerprint.py`, and `SIGALRM` in `unified.py` & `lifecycle.py`; add canonical Windows path normalization preserving exact macOS `project_id`. Gate: security + simulated Windows regression suite passes. |
| **10.5.4** | Windows Launchers, Hooks, Readiness & Agent Detection | Ship `bin/owlog.cmd` + `bin/owlog.ps1` with MS-Store-safe Python discovery; update `stub.py`, `hooks.py` (Windows quoting + safe chars + global denylist), `readiness.py` (`python`/`py` + Windows browsers + `st_nlink`), `agents.py`, `status.py` (OneDrive notice). |
| **10.5.5** | Cross-Platform Test Suite & Automated CI | Add Windows-specific unit + native integration tests; add GitHub Actions CI matrix (`macos-latest` + `windows-latest` × Python 3.12–3.14, optional `ubuntu-latest`). Gate: green CI on both macOS and Windows runners. |
| **10.5.6** | Native Windows & macOS Real-Device Validation & Handoff | Complete real-device checklist on physical/VM Windows 11 (non-admin) + macOS; verify Windows agent global config paths (`codex`, `claude`, `grok`); close Phase 10.5 and unlock **Phase 11 (Pre-Desktop Skill Review & Tauri + React + TypeScript Desktop)**. |
