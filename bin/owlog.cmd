@echo off
rem Run the Owlog CLI from any working directory on Windows. No install and no PATH change.
setlocal EnableExtensions DisableDelayedExpansion

for %%I in ("%~dp0..") do set "ROOT=%%~fI"
if defined PYTHONPATH (
    set "PYTHONPATH=%ROOT%;%PYTHONPATH%"
) else (
    set "PYTHONPATH=%ROOT%"
)

rem 1. Explicit OWLOG_PYTHON override (fail closed if missing, Store redirect stub, or Python < 3.12).
if defined OWLOG_PYTHON goto :check_override

rem 2. Bundled sibling runtime (reserved for self-contained desktop distributions).
if exist "%ROOT%\runtime\python\python.exe" (
    set "PY_BIN=%ROOT%\runtime\python\python.exe"
    goto :check_bundled
)

rem 3. Windows Python Launcher (py.exe -3, enforcing Python >= 3.12).
set "PY_LAUNCHER="
for /f "delims=" %%P in ('where py.exe 2^>nul') do (
    if not defined PY_LAUNCHER (
        set "_OWLOG_CAND=%%P"
        call :is_windowsapps _OWLOG_CAND
        if errorlevel 1 (
            "%%P" -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>&1
            if not errorlevel 1 set "PY_LAUNCHER=%%P"
        )
    )
)
if defined PY_LAUNCHER goto :run_py3

rem 4. python.exe on PATH, skipping Microsoft Store redirect stubs and Python < 3.12.
set "PY_BIN="
for /f "delims=" %%P in ('where python.exe 2^>nul') do (
    if not defined PY_BIN (
        set "_OWLOG_CAND=%%P"
        call :is_windowsapps _OWLOG_CAND
        if errorlevel 1 (
            "%%P" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>&1
            if not errorlevel 1 set "PY_BIN=%%P"
        )
    )
)
if defined PY_BIN goto :run_direct

>&2 echo owlog: Python 3.12+ was not found (Microsoft Store redirect stubs and Python ^< 3.12 are ignored). Install Python 3.12+ from https://www.python.org/ or set OWLOG_PYTHON.
endlocal & exit /b 1

:is_windowsapps
rem Inspect raw environment variable via SET so CMD never re-parses metacharacters.
2>nul set %~1 | "%SystemRoot%\System32\findstr.exe" /I /L /C:"Microsoft\WindowsApps" /C:"Microsoft/WindowsApps" >nul 2>&1
exit /b %ERRORLEVEL%

:check_override
call :is_windowsapps OWLOG_PYTHON
if not errorlevel 1 (
    >&2 echo owlog: OWLOG_PYTHON points to the Microsoft Store redirect stub. Set OWLOG_PYTHON to a real Python 3.12+ executable.
    endlocal & exit /b 1
)
if not exist "%OWLOG_PYTHON%" (
    >&2 echo owlog: OWLOG_PYTHON was not found.
    endlocal & exit /b 1
)
"%OWLOG_PYTHON%" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>&1
if errorlevel 1 (
    >&2 echo owlog: OWLOG_PYTHON must be Python 3.12 or newer.
    endlocal & exit /b 1
)
set "PY_BIN=%OWLOG_PYTHON%"
goto :run_direct

:check_bundled
"%PY_BIN%" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" >nul 2>&1
if errorlevel 1 (
    >&2 echo owlog: bundled Python runtime must be Python 3.12 or newer.
    endlocal & exit /b 1
)
goto :run_direct

:run_py3
"%PY_LAUNCHER%" -3 -m owlog %*
set "EC=%ERRORLEVEL%"
endlocal & exit /b %EC%

:run_direct
"%PY_BIN%" -m owlog %*
set "EC=%ERRORLEVEL%"
endlocal & exit /b %EC%
