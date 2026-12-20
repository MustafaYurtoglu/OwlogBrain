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

Always test against a temporary directory and temporary `OWLOG_HOME` (never touch your personal `%USERPROFILE%\.owlog`). If your machine's `%TEMP%` grants `Modify` or `Delete` permissions to another principal (such as a local sandbox group), Owlog's ancestor trust check will refuse `%TEMP%` as a private home ancestor; set `TEMP`/`TMP` (or `OWLOG_TEST_ROOT`) to a private disposable directory under `%LOCALAPPDATA%` instead.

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

### Private memory on NTFS and ancestor trust

Owlog creates new Windows memory homes (and any missing intermediate directories under a verified ancestor) using handle-relative `NtCreateFile` creation with a protected DACL that grants the current user and `SYSTEM` inheritable full control. The directory must be a real path on fixed local NTFS with trusted ancestors: Owlog verifies every existing ancestor's owner (`current user`, `SYSTEM`, `Administrators`, or `TrustedInstaller`) and effective non-inherit-only ACEs, failing closed on untrusted `DELETE`, `FILE_DELETE_CHILD`, `WRITE_DAC`, `WRITE_OWNER`, generic write/all rights, NULL DACLs, or unsupported ACE types. On POSIX/macOS, Owlog checks existing ancestor ownership (`euid` or `root`) and refuses non-sticky group- or world-writable ancestors (preserving sticky `/tmp` / `/private/tmp`), with the platform limitation that Python's stdlib `os.stat` does not inspect POSIX.1e or macOS extended ACLs (`chmod +a` / `setfacl`).

Network shares, reparse-point paths, and filesystems without persistent NTFS ACLs are unsupported for private storage. An ordinary local user's access is the security boundary. The signed-in user's other processes, administrators, and `SYSTEM` can still access the memory.

### Shared project trust boundary

Project-side operations (`init` writing `.owlog/project.json`, `agents apply`/`rollback` editing `AGENTS.md`/`CLAUDE.md`, `skills install`/`rollback`/`remove` writing project-local skill folders, and `checkpoint` dirty Git fingerprinting) run under the project directory's permissions and **require a trusted project directory**. Owlog refuses pre-existing symlinks/junctions, reserved Windows device names, alternate data streams, and credential-like files, and verifies file identity during dirty fingerprinting, but **does not claim TOCTOU protection against a concurrent hostile co-writer who has write or rename permissions on the project directory itself**.

Use `owlog --home <path> status` to inspect an existing home without changing its permissions. A secure existing home remains usable with its existing DACL. An insecure or unverifiable home is refused with a diagnostic. Owlog never automatically changes an existing DACL. If the owner approves migration, stop all Owlog writers, keep a private backup, and create an empty protected home. Copy only verified regular data files and directories without copying their security descriptors or following links. Preserve the directory structure and project IDs. Verify status and recall with `--home` and use explicit initialization from the registered checkout to update its pointer. Keep the old copy private and retain it until the owner approves its removal.

### Independent standard-user isolation verification (disposable fixtures)

Before declaring shared-host Windows support complete, run this repeatable two-account check using **disposable, randomly named fixtures** directly under `C:\Users\Public` (so `C:\Users\Public` proves Owlog's protected DACL—not `%USERPROFILE%`—blocks Account B). Never use real private memory and never delete pre-existing directories.

**Prerequisites:**
- **Account A**: Your normal Windows account.
- **Account B**: A separate **standard (non-Administrator)** local Windows account (not a member of `BUILTIN\Administrators`). Do not create accounts or modify system settings unless explicitly approved by the machine owner.
- **Readable Owlog checkout**: Ensure `$RepoRoot` (or a disposable read-only copy of `OwlogBrain`) is readable and executable by Account B (not inside Account A's private `%USERPROFILE%`), so Step 2's CLI check actually executes `owlog.cmd` instead of failing on repo-path permissions.

#### Step 1 — Create disposable fixtures and manifest as Account A (PowerShell)

```powershell
$ErrorActionPreference = 'Stop'
$RepoRoot = (Get-Location).Path
$RunId = [System.Guid]::NewGuid().ToString('N').Substring(0, 12)
$TestHome = "C:\Users\Public\owlog-acl-home-$RunId"
$TestProj = "C:\Users\Public\owlog-acl-proj-$RunId"

if ((Test-Path -LiteralPath $TestHome) -or (Test-Path -LiteralPath $TestProj)) {
    throw "Refusing to overwrite pre-existing directory."
}

New-Item -ItemType Directory -Path $TestProj | Out-Null
Set-Content -LiteralPath "$TestProj\README.txt" -Value "positive-control-$RunId"

& "$RepoRoot\bin\owlog.cmd" --home $TestHome init --path $TestProj
if ($LASTEXITCODE -ne 0) { throw "owlog init failed ($LASTEXITCODE)" }
& "$RepoRoot\bin\owlog.cmd" --home $TestHome remember --project --path $TestProj --type fact --title "Disposable ACL Test" "DISPOSABLE_ISOLATION_TOKEN_$RunId"
if ($LASTEXITCODE -ne 0) { throw "owlog remember failed ($LASTEXITCODE)" }
& "$RepoRoot\bin\owlog.cmd" --home $TestHome checkpoint save --path $TestProj --phase "acl-test" --task "Disposable isolation check" --next "Cleanup" --id-only
if ($LASTEXITCODE -ne 0) { throw "owlog checkpoint save failed ($LASTEXITCODE)" }
& "$RepoRoot\bin\owlog.cmd" --home $TestHome status --path $TestProj
if ($LASTEXITCODE -ne 0) { throw "owlog status failed ($LASTEXITCODE)" }

$Targets = @(
    "$TestHome\owlog.json",
    "$TestHome\audit.jsonl",
    "$TestHome\global.sqlite",
    "$TestHome\.lock",
    (Get-ChildItem -LiteralPath "$TestHome\projects" -Recurse -Filter "*.md" -File | Select-Object -First 1).FullName,
    (Get-ChildItem -LiteralPath "$TestHome\projects" -Recurse -Filter "index.sqlite" -File | Select-Object -First 1).FullName,
    (Get-ChildItem -LiteralPath "$TestHome\projects" -Recurse -Filter "current.json" -File | Select-Object -First 1).FullName
)

$Hashes = @{}
foreach ($p in $Targets) {
    if (-not $p -or -not (Test-Path -LiteralPath $p -PathType Leaf)) {
        throw "Required test artifact missing before isolation test: $p"
    }
    $Hashes[$p] = (Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash
}

$Manifest = @{
    run_id     = $RunId
    repo_root  = $RepoRoot
    owner_sid  = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    test_home  = $TestHome
    test_proj  = $TestProj
    readme     = "$TestProj\README.txt"
    sqlite_db  = ($Targets | Where-Object { $_ -like '*\index.sqlite' } | Select-Object -First 1)
    files      = $Hashes
}
$Manifest | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath "$TestProj\test-manifest.json" -Encoding UTF8
Write-Host "Setup complete. Manifest: $TestProj\test-manifest.json"
```

#### Step 2 — Run verification probes as Account B (non-admin PowerShell)

Sign in as Account B (or launch an unelevated shell via `runas /user:<AccountB> powershell.exe`) and run with `$ManifestPath` set to the path printed in Step 1:

```powershell
$ErrorActionPreference = 'Stop'
$ManifestPath = "C:\Users\Public\owlog-acl-proj-<RunId>\test-manifest.json"
$M = Get-Content -LiteralPath $ManifestPath -Raw | ConvertFrom-Json

# 1. Confirm Account B is genuinely non-administrative and distinct from Account A
$Id = [Security.Principal.WindowsIdentity]::GetCurrent()
$Principal = New-Object Security.Principal.WindowsPrincipal($Id)
$AdminSid = New-Object Security.Principal.SecurityIdentifier("S-1-5-32-544")
if ($Principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator) -or ($Id.Groups -contains $AdminSid)) {
    throw "ABORT: Account B must be a genuine standard user (not a member of BUILTIN\Administrators)."
}
if ($Id.User.Value -eq $M.owner_sid) {
    throw "ABORT: Account B SID matches Account A SID. Run under a separate standard user."
}

function Assert-AccessDenied([string]$Label, [scriptblock]$Action) {
    try {
        & $Action
        throw "FAIL [$Label]: operation succeeded unexpectedly."
    } catch {
        $ex = $_.Exception
        $isNotFound = ($ex -is [System.IO.FileNotFoundException]) -or ($ex -is [System.IO.DirectoryNotFoundException])
        if ($isNotFound) { throw "FAIL [$Label]: missing target (NOT access denied): $($ex.Message)" }
        $isDenied = ($ex -is [System.UnauthorizedAccessException]) -or ($ex.HResult -eq -2147024891) -or (
            $ex.InnerException -and (($ex.InnerException -is [System.UnauthorizedAccessException]) -or ($ex.InnerException.HResult -eq -2147024891))
        )
        if (-not $isDenied) { throw "FAIL [$Label]: unexpected non-ACL failure: $($ex.GetType().FullName): $($ex.Message)" }
        Write-Host "PASS [$Label]: Access denied ($($ex.GetType().Name))"
    }
}

# 2. Positive controls (prove Account B can access sibling C:\Users\Public paths, SQLite, and owlog.cmd)
$readme = Get-Content -LiteralPath $M.readme -Raw
if ($readme -notmatch [regex]::Escape("positive-control-$($M.run_id)")) { throw "FAIL [positive-control-read]" }
$ctrlFile = Join-Path $M.test_proj "b-control.txt"
Set-Content -LiteralPath $ctrlFile -Value "ok"
Remove-Item -LiteralPath $ctrlFile
$ctrlDb = Join-Path $M.test_proj "b-control.sqlite"
py -3 -c "import sqlite3, sys; c=sqlite3.connect(sys.argv[1]); c.execute('CREATE TABLE t(x)'); c.close()" $ctrlDb
if ($LASTEXITCODE -ne 0) { throw "FAIL [positive-control-sqlite]" }
Remove-Item -LiteralPath $ctrlDb
$OwlogCmd = Join-Path $M.repo_root "bin\owlog.cmd"
if (-not (Test-Path -LiteralPath $OwlogCmd -PathType Leaf)) {
    throw "ABORT [positive-control-cli]: Account B cannot access $OwlogCmd (place a readable checkout outside Account A's profile)."
}
& $OwlogCmd --version | Out-Null
if ($LASTEXITCODE -ne 0) { throw "ABORT [positive-control-cli]: owlog.cmd --version failed under Account B ($LASTEXITCODE)." }
Write-Host "PASS [positive-controls]: Sibling read/write, SQLite, and owlog.cmd verified"

# 3. Directory listing and direct file reads MUST fail with Access Denied
Assert-AccessDenied "list-home" { [System.IO.Directory]::GetFileSystemEntries($M.test_home) | Out-Null }
foreach ($prop in $M.files.PSObject.Properties) {
    $filePath = $prop.Name
    Assert-AccessDenied "read:$(Split-Path -Leaf $filePath)" { [System.IO.File]::ReadAllBytes($filePath) | Out-Null }
}

# 4. Write, mkdir, rename, and delete MUST fail with Access Denied
Assert-AccessDenied "write-in-home" { [System.IO.File]::WriteAllText((Join-Path $M.test_home "probe.txt"), "x") }
Assert-AccessDenied "mkdir-in-home" { [System.IO.Directory]::CreateDirectory((Join-Path $M.test_home "sub")) | Out-Null }
Assert-AccessDenied "rename-home"   { [System.IO.Directory]::Move($M.test_home, "$($M.test_home)-renamed") }
Assert-AccessDenied "delete-home"   { [System.IO.Directory]::Delete($M.test_home, $false) }

# 5. Direct read-only SQLite open MUST fail with OperationalError (after Step 3 proved ACL denial, not missing file)
$pyOut = py -3 -c "import sqlite3, sys
from urllib.parse import quote
p = sys.argv[1].replace('\\\\', '/')
uri = 'file:///' + p[0].upper() + ':' + quote(p[2:], safe='/') + '?mode=ro'
try:
    c = sqlite3.connect(uri, uri=True); c.execute('SELECT 1'); print('OPENED')
except sqlite3.OperationalError as e:
    print('SQLITE_DENIED:', e)
" $M.sqlite_db
if ($LASTEXITCODE -ne 0) { throw "FAIL [sqlite-open]: python exited $LASTEXITCODE" }
if ($pyOut -notlike "SQLITE_DENIED:*") { throw "FAIL [sqlite-open]: $pyOut" }
Write-Host "PASS [sqlite-open]: $pyOut"

# 6. Owlog CLI against Account A's home MUST fail with Exit.PATH (4) ACL denial and leak no token
$cliOut = (& $OwlogCmd --home $M.test_home status --path $M.test_proj 2>&1) -join "`n"
if ($LASTEXITCODE -ne 4) { throw "FAIL [owlog-cli-status]: expected Exit.PATH (4), got $LASTEXITCODE. Output: $cliOut" }
if ($cliOut -notmatch "Cannot verify Windows memory ACL|Windows error 5|Access is denied") {
    throw "FAIL [owlog-cli-status]: exit 4 was not an ACL/access-denied diagnostic: $cliOut"
}
if ($cliOut -match [regex]::Escape("DISPOSABLE_ISOLATION_TOKEN_$($M.run_id)")) {
    throw "FAIL [owlog-cli-status]: leaked disposable token"
}
Write-Host "PASS [owlog-cli-status]: exited 4 with ACL denial diagnostic"
```

#### Step 3 — Post-test integrity check and safe cleanup as Account A (PowerShell)

```powershell
$ErrorActionPreference = 'Stop'
$M = Get-Content -LiteralPath "$TestProj\test-manifest.json" -Raw | ConvertFrom-Json
if ($M.test_home -notmatch '^C:\\Users\\Public\\owlog-acl-home-[0-9a-f]{12}$' -or
    $M.test_proj -notmatch '^C:\\Users\\Public\\owlog-acl-proj-[0-9a-f]{12}$') {
    throw "ABORT: Manifest paths do not match expected disposable fixture pattern; refusing cleanup."
}
foreach ($prop in $M.files.PSObject.Properties) {
    $actual = (Get-FileHash -LiteralPath $prop.Name -Algorithm SHA256).Hash
    if ($actual -ne $prop.Value) { throw "INTEGRITY FAIL: $($prop.Name) changed during Account B test!" }
}
& "$($M.repo_root)\bin\owlog.cmd" --home $M.test_home status --path $M.test_proj
if ($LASTEXITCODE -ne 0) { throw "Post-test status failed ($LASTEXITCODE)" }
& "$($M.repo_root)\bin\owlog.cmd" --home $M.test_home recall --path $M.test_proj "DISPOSABLE_ISOLATION_TOKEN_$($M.run_id)"
if ($LASTEXITCODE -ne 0) { throw "Post-test recall failed ($LASTEXITCODE)" }
Remove-Item -LiteralPath $M.test_home -Recurse -Force
Remove-Item -LiteralPath $M.test_proj -Recurse -Force
Write-Host "Post-test integrity verified and disposable fixtures removed."
```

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
