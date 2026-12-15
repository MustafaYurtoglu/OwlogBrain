# Run the Owlog CLI from any working directory in PowerShell. No install and no profile edits.
$ErrorActionPreference = "Stop"

$Root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path

function Test-OwlogUnsafePython {
    param([string]$Candidate)
    if ([string]::IsNullOrWhiteSpace($Candidate)) {
        return $true
    }
    if ($Candidate -match "(?i)[\\/]Microsoft[\\/]WindowsApps[\\/]") {
        return $true
    }
    if (-not (Test-Path -LiteralPath $Candidate -PathType Leaf)) {
        return $true
    }
    try {
        $item = Get-Item -LiteralPath $Candidate -Force
        if (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
            return $true
        }
    } catch {
        return $true
    }
    return $false
}

function Test-OwlogSupportedVersion {
    param(
        [string]$Exe,
        [string[]]$PrefixArgs = @()
    )
    try {
        & $Exe @PrefixArgs -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

$PythonExe = $null
$PythonArgs = @()

# 1. Explicit OWLOG_PYTHON override (fail closed if invalid, Store redirect stub, or Python < 3.12).
if (-not [string]::IsNullOrWhiteSpace($env:OWLOG_PYTHON)) {
    if (Test-OwlogUnsafePython $env:OWLOG_PYTHON) {
        [Console]::Error.WriteLine("owlog: OWLOG_PYTHON is missing, a reparse point, or a Microsoft Store redirect stub.")
        exit 1
    }
    if (-not (Test-OwlogSupportedVersion -Exe $env:OWLOG_PYTHON)) {
        [Console]::Error.WriteLine("owlog: OWLOG_PYTHON must be Python 3.12 or newer.")
        exit 1
    }
    $PythonExe = $env:OWLOG_PYTHON
}

# 2. Bundled sibling runtime (reserved for self-contained desktop distributions).
if (-not $PythonExe) {
    $Bundled = Join-Path $Root "runtime\python\python.exe"
    if (-not (Test-OwlogUnsafePython $Bundled)) {
        if (-not (Test-OwlogSupportedVersion -Exe $Bundled)) {
            [Console]::Error.WriteLine("owlog: bundled Python runtime must be Python 3.12 or newer.")
            exit 1
        }
        $PythonExe = $Bundled
    }
}

# 3. Windows Python Launcher (py.exe -3, enforcing Python >= 3.12).
if (-not $PythonExe) {
    $PyCmds = Get-Command -Name "py.exe" -CommandType Application -All -ErrorAction SilentlyContinue
    foreach ($cmd in $PyCmds) {
        if (-not (Test-OwlogUnsafePython $cmd.Source) -and (Test-OwlogSupportedVersion -Exe $cmd.Source -PrefixArgs @("-3"))) {
            $PythonExe = $cmd.Source
            $PythonArgs = @("-3")
            break
        }
    }
}

# 4. python.exe on PATH, skipping Microsoft Store redirect stubs and Python < 3.12.
if (-not $PythonExe) {
    $PyBins = Get-Command -Name "python.exe" -CommandType Application -All -ErrorAction SilentlyContinue
    foreach ($cmd in $PyBins) {
        if (-not (Test-OwlogUnsafePython $cmd.Source) -and (Test-OwlogSupportedVersion -Exe $cmd.Source)) {
            $PythonExe = $cmd.Source
            break
        }
    }
}

if (-not $PythonExe) {
    [Console]::Error.WriteLine("owlog: Python 3.12+ was not found (Microsoft Store redirect stubs and Python < 3.12 are ignored). Install Python 3.12+ from https://www.python.org/ or set OWLOG_PYTHON.")
    exit 1
}

$PrevPythonPath = $env:PYTHONPATH
try {
    if ([string]::IsNullOrWhiteSpace($PrevPythonPath)) {
        $env:PYTHONPATH = $Root
    } else {
        $env:PYTHONPATH = "$Root;$PrevPythonPath"
    }
    & $PythonExe @PythonArgs -m owlog @args
    exit $LASTEXITCODE
} finally {
    if ($null -eq $PrevPythonPath) {
        Remove-Item Env:\PYTHONPATH -ErrorAction SilentlyContinue
    } else {
        $env:PYTHONPATH = $PrevPythonPath
    }
}
