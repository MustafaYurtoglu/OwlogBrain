# Native Windows 11 Validation Guide

This guide walks through native verification of Owlog Brain on a standard **Windows 11** desktop (no Administrator privileges, no Developer Mode, no WSL, no Docker, and no paid services required), complementing macOS development on MacBook Air M3.

---

## 1. Prerequisites

1. **Python 3.12+ (64-bit)** from [python.org](https://www.python.org/downloads/windows/) (supported and tested matrix: Python 3.12, 3.13, and 3.14).
   - Enable the **Python Launcher (`py.exe`)** during installation.
   - Owlog launchers automatically ignore Microsoft Store redirect stubs under `%LOCALAPPDATA%\Microsoft\WindowsApps\python*.exe`.
2. **Git for Windows** (`git --version` in CMD/PowerShell).
3. **PowerShell execution policy note:** Windows 11 defaults to `Restricted`. Use `bin\owlog.cmd` (works in both CMD and PowerShell with no policy changes) or invoke `bin\owlog.ps1` with `-NoProfile -ExecutionPolicy Bypass -File` for single-command verification without weakening system execution policy.

Verify prerequisites:

```cmd
py -3 --version
git --version
py -3 -c "import sqlite3; c=sqlite3.connect(':memory:'); c.execute('CREATE VIRTUAL TABLE t USING fts5(x, tokenize=\"porter unicode61\")'); c.execute('CREATE VIRTUAL TABLE v USING fts5vocab(t, row)'); print('SQLite', sqlite3.sqlite_version, 'FTS5+fts5vocab OK')"
```

---

## 2. Cloning After Public Release

> **Gate:** Only clone from GitHub **after** the mandatory Pre-Push Publication Audit for `MustafaYurtoglu/OwlogBrain` has passed and the repository has been published.

```cmd
git clone https://github.com/MustafaYurtoglu/OwlogBrain.git
cd OwlogBrain
```

---

## 3. Isolated CMD & PowerShell Smoke Tests

Always test against a temporary directory and temporary `OWLOG_HOME` (never touch your personal `%USERPROFILE%\.owlog`).

### Command Prompt (`cmd.exe`)
Tests spaces, Unicode (`İ/ğ/ş`), literal `!` preservation, and exit codes:

```cmd
set "OWLOG_TEST_ROOT=%TEMP%\owlog-win-smoke"
rmdir /s /q "%OWLOG_TEST_ROOT%" 2>nul
mkdir "%OWLOG_TEST_ROOT%\Proje İğş Dir"

.\bin\owlog.cmd --home "%OWLOG_TEST_ROOT%\home" init --path "%OWLOG_TEST_ROOT%\Proje İğş Dir"
.\bin\owlog.cmd --home "%OWLOG_TEST_ROOT%\home" remember --project --path "%OWLOG_TEST_ROOT%\Proje İğş Dir" --type fact --title "Windows Smoke!" "Bang! spaces and Türkçe verified."
.\bin\owlog.cmd --home "%OWLOG_TEST_ROOT%\home" recall --path "%OWLOG_TEST_ROOT%\Proje İğş Dir" "Türkçe verified"
.\bin\owlog.cmd --home "%OWLOG_TEST_ROOT%\home" status --rebuild --path "%OWLOG_TEST_ROOT%\Proje İğş Dir"
```

### PowerShell (`powershell.exe` or `pwsh.exe`)

```powershell
$Root = Join-Path $env:TEMP "owlog-win-smoke"
powershell -NoProfile -ExecutionPolicy Bypass -File .\bin\owlog.ps1 --home "$Root\home" recall --path "$Root\Proje İğş Dir" "Bang!"
powershell -NoProfile -ExecutionPolicy Bypass -File .\bin\owlog.ps1 --home "$Root\home" status --path "$Root\Proje İğş Dir"
```

---

## 4. Complete Test Suite

Run the native Windows suite first, then the complete repository test suite:

```cmd
py -3 -B -m unittest tests.test_windows_native -v
py -3 -B -m unittest discover -s tests -v
```

Expected behavior on an **ordinary unprivileged Windows 11 account** (Developer Mode off):
- Every test in `WindowsNativeTests` (LockFileEx, NTFS atomic replacement, binary integrity, SQLite FTS5/fts5vocab, unprivileged `mklink /J` NTFS junctions, reserved names/ADS, Git worktrees, descendant cleanup, CMD/PowerShell launchers, hook injection) **passes**.
- Only file-symlink tests requiring `SeCreateSymbolicLinkPrivilege` (`WinError 1314`) report explicit skips; zero tests silently fail.

If multiple Python versions are installed (e.g., 3.12, 3.13, 3.14), run sequentially:

```cmd
py -3.12 -B -m unittest discover -s tests
py -3.13 -B -m unittest discover -s tests
py -3.14 -B -m unittest discover -s tests
```

---

## 5. Memory, Checkpoint & Agent Lifecycle Checks

```cmd
set "OWLOG_TEST_ROOT=%TEMP%\owlog-win-lifecycle"
rmdir /s /q "%OWLOG_TEST_ROOT%" 2>nul
mkdir "%OWLOG_TEST_ROOT%\repo"
git -C "%OWLOG_TEST_ROOT%\repo" init

.\bin\owlog.cmd --home "%OWLOG_TEST_ROOT%\home" init --path "%OWLOG_TEST_ROOT%\repo"
.\bin\owlog.cmd --home "%OWLOG_TEST_ROOT%\home" remember --project --path "%OWLOG_TEST_ROOT%\repo" --type decision --title "Storage" "Markdown is canonical."
.\bin\owlog.cmd --home "%OWLOG_TEST_ROOT%\home" checkpoint save --path "%OWLOG_TEST_ROOT%\repo" --phase "win-check" --task "Validate Windows lifecycle" --next "Verify rollback" --id-only
.\bin\owlog.cmd --home "%OWLOG_TEST_ROOT%\home" resume --path "%OWLOG_TEST_ROOT%\repo" --include-observed

.\bin\owlog.cmd --home "%OWLOG_TEST_ROOT%\home" agents status --path "%OWLOG_TEST_ROOT%\repo"
.\bin\owlog.cmd --home "%OWLOG_TEST_ROOT%\home" agents preview --path "%OWLOG_TEST_ROOT%\repo"
.\bin\owlog.cmd --home "%OWLOG_TEST_ROOT%\home" agents apply --path "%OWLOG_TEST_ROOT%\repo"
.\bin\owlog.cmd --home "%OWLOG_TEST_ROOT%\home" agents rollback --path "%OWLOG_TEST_ROOT%\repo"
```

Verify:
- `agents status` reports `launcher: ...\bin\owlog.cmd`, `launcher_state: ok`, and `codex-desktop`/`claude-desktop` cleanly as `support=unsupported app=absent`.
- `agents rollback` cleanly deletes the created `AGENTS.md` and `CLAUDE.md` files.

---

## 6. Security Checks

1. **Unprivileged NTFS junction refusal:**
   ```cmd
   mkdir "%OWLOG_TEST_ROOT%\real-home"
   mklink /J "%OWLOG_TEST_ROOT%\junction-home" "%OWLOG_TEST_ROOT%\real-home"
   .\bin\owlog.cmd --home "%OWLOG_TEST_ROOT%\junction-home" init --path "%OWLOG_TEST_ROOT%\repo"
   echo Exit code (must be non-zero): %ERRORLEVEL%
   ```
2. **Microsoft Store stub refusal:**
   ```cmd
   setlocal
   set "OWLOG_PYTHON=%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe"
   .\bin\owlog.cmd --help
   echo Exit code (must be 1): %ERRORLEVEL%
   endlocal
   ```
3. **Reserved device name & Alternate Data Stream refusal:**
   ```cmd
   .\bin\owlog.cmd --home "%OWLOG_TEST_ROOT%\home" checkpoint save --path "%OWLOG_TEST_ROOT%\repo" --task "bad" --file "CON.txt"
   .\bin\owlog.cmd --home "%OWLOG_TEST_ROOT%\home" checkpoint save --path "%OWLOG_TEST_ROOT%\repo" --task "bad" --file "README.md:ads"
   ```
   Both must exit non-zero (`4`) without modifying files.

---

## 7. Cleanup

Remove all temporary validation directories (and any NTFS junctions cleanly via `rmdir`, never `del`):

```cmd
rmdir "%TEMP%\owlog-win-lifecycle\junction-home" 2>nul
rmdir /s /q "%TEMP%\owlog-win-smoke" 2>nul
rmdir /s /q "%TEMP%\owlog-win-lifecycle" 2>nul
```
