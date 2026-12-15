"""Phase 10.5.4 regression tests for Windows launchers, hooks, readiness, agents, and OneDrive warning.

Clearly separates:
- Native macOS verification (POSIX launcher, 644-char STUB, status output)
- Simulated Windows behavior (Windows launcher checks, MS Store stub filtering,
  CMD/PowerShell hook quoting & metacharacter refusal, Windows readiness &
  browsers, Windows desktop-agent abstention, APPDATA global-config guards)
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace
from unittest.mock import patch

from owlog import agents, hooks, install, readiness, status, stub
from owlog.errors import OwlogError
from owlog.platform_compat import (
    default_launcher_path,
    find_python_executable,
    is_launcher_executable,
    is_safe_windows_hook_arg,
    is_windows_store_python_stub,
    quote_windows_cmdline,
    windows_browser_candidates,
    windows_global_agent_paths,
)
from tests.helpers import IS_WINDOWS, ROOT, make_file_symlink_or_skip


class WindowsLauncherScriptTests(unittest.TestCase):
    def test_windows_cmd_and_ps1_launchers_exist_and_follow_safety_invariants(self) -> None:
        cmd_path = ROOT / "bin" / "owlog.cmd"
        ps1_path = ROOT / "bin" / "owlog.ps1"
        posix_path = ROOT / "bin" / "owlog"
        for path in (cmd_path, ps1_path, posix_path):
            self.assertTrue(path.is_file(), path)
            self.assertFalse(path.is_symlink(), path)

        cmd_text = cmd_path.read_text(encoding="utf-8")
        self.assertIn("setlocal EnableExtensions", cmd_text)
        self.assertNotIn("EnableDelayedExpansion", cmd_text)
        self.assertIn("PYTHONPATH", cmd_text)
        self.assertIn("OWLOG_PYTHON", cmd_text)
        self.assertIn(r"runtime\python\python.exe", cmd_text)
        self.assertIn("where py.exe", cmd_text)
        self.assertIn("where python.exe", cmd_text)
        self.assertIn(r'/L /C:"Microsoft\WindowsApps"', cmd_text)
        self.assertIn(r'/C:"Microsoft/WindowsApps"', cmd_text)
        self.assertNotIn(r'\Microsoft\WindowsApps\"', cmd_text)
        self.assertIn("call :is_windowsapps", cmd_text)
        self.assertNotIn('echo "%OWLOG_PYTHON%"', cmd_text)
        self.assertNotIn('echo "%%P"', cmd_text)
        self.assertIn("sys.version_info >= (3, 12)", cmd_text)
        self.assertIn("goto :run_direct", cmd_text)
        self.assertIn("goto :run_py3", cmd_text)
        self.assertNotIn("/Users/", cmd_text)

        ps1_text = ps1_path.read_text(encoding="utf-8")
        self.assertIn("ReparsePoint", ps1_text)
        self.assertIn("WindowsApps", ps1_text)
        self.assertIn("OWLOG_PYTHON", ps1_text)
        self.assertIn("Test-OwlogSupportedVersion", ps1_text)
        self.assertIn("sys.version_info >= (3, 12)", ps1_text)
        self.assertIn(r"runtime\python\python.exe", ps1_text)
        self.assertIn("finally", ps1_text)
        self.assertNotIn("Invoke-Expression", ps1_text)
        self.assertNotIn("iex ", ps1_text.casefold())
        self.assertNotIn("/Users/", ps1_text)

    def test_launcher_path_and_executable_checks_for_posix_and_simulated_windows(self) -> None:
        self.assertEqual(default_launcher_path(ROOT, is_windows=False), ROOT / "bin" / "owlog")
        self.assertEqual(default_launcher_path(ROOT, is_windows=True), ROOT / "bin" / "owlog.cmd")
        if os.name != "nt":
            self.assertEqual(stub.launcher_path(), ROOT / "bin" / "owlog")
            self.assertEqual(stub.launcher_state(), "ok")
            self.assertLess(len(stub.STUB) - len(str(stub.launcher_path())), 605)

        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            cmd_file = base / "owlog.cmd"
            ps1_file = base / "owlog.ps1"
            txt_file = base / "owlog.txt"
            for f in (cmd_file, ps1_file, txt_file):
                f.write_text("echo ok\n", encoding="utf-8")
                if not IS_WINDOWS:
                    os.chmod(f, 0o644)

            self.assertTrue(is_launcher_executable(cmd_file, is_windows=True))
            self.assertTrue(is_launcher_executable(ps1_file, is_windows=True))
            self.assertFalse(is_launcher_executable(txt_file, is_windows=True))

            self.assertEqual(stub.launcher_state(cmd_file, is_windows=True), "ok")
            self.assertEqual(stub.launcher_state(txt_file, is_windows=True), "not-executable")
            self.assertEqual(stub.launcher_state(base / "missing.cmd", is_windows=True), "missing")

            link_file = base / "link.cmd"
            make_file_symlink_or_skip(self, link_file, cmd_file)
            self.assertFalse(is_launcher_executable(link_file, is_windows=True))
            self.assertEqual(stub.launcher_state(link_file, is_windows=True), "symlink")


class WindowsPythonAndBrowserDiscoveryTests(unittest.TestCase):
    def test_windows_store_python_stub_detection_and_filtering(self) -> None:
        stubs = (
            r"C:\Users\Alice\AppData\Local\Microsoft\WindowsApps\python.exe",
            r"C:\Users\Alice\AppData\Local\Microsoft\WindowsApps\python3.exe",
            r"C:\Users\Alice\AppData\Local\Microsoft\WindowsApps\python3.12.exe",
            "c:/users/alice/appdata/local/microsoft/windowsapps/PYTHON.EXE",
        )
        for item in stubs:
            self.assertTrue(is_windows_store_python_stub(item), item)

        valid = (
            r"C:\Program Files\Python312\python.exe",
            r"C:\Windows\py.exe",
            r"C:\Users\Alice\AppData\Local\Programs\Python\Python313\python.exe",
            "/usr/local/bin/python3",
        )
        for item in valid:
            self.assertFalse(is_windows_store_python_stub(item), item)

        # Simulated Windows: ignores Store stubs and falls back cleanly.
        only_stubs = lambda name: (
            r"C:\Users\Alice\AppData\Local\Microsoft\WindowsApps\python.exe"
            if name in {"python", "python3"}
            else None
        )
        self.assertIsNone(find_python_executable(lookup=only_stubs, is_windows=True))

        has_py = lambda name: r"C:\Windows\py.exe" if name == "py" else None
        self.assertEqual(find_python_executable(lookup=has_py, is_windows=True), r"C:\Windows\py.exe")

        has_real_python = lambda name: (
            r"C:\Users\Alice\AppData\Local\Programs\Python\Python313\python.exe"
            if name == "python"
            else None
        )
        self.assertEqual(
            find_python_executable(lookup=has_real_python, is_windows=True),
            r"C:\Users\Alice\AppData\Local\Programs\Python\Python313\python.exe",
        )

        # POSIX still checks python3.
        self.assertEqual(
            find_python_executable(lookup=lambda n: "/usr/bin/python3" if n == "python3" else None, is_windows=False),
            "/usr/bin/python3",
        )

    def test_simulated_windows_readiness_python_browsers_and_st_nlink_zero(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            py_proj = root / "py-app"
            py_proj.mkdir()
            (py_proj / "pyproject.toml").write_text('[project]\nname="app"\nrequires-python=">=3.12"\n', encoding="utf-8")

            # Only Store stub -> blocked with clear diagnostic.
            stub_rep = readiness.check(
                py_proj,
                lookup=lambda name: (
                    r"C:\Users\Alice\AppData\Local\Microsoft\WindowsApps\python.exe"
                    if name in {"python", "python3"}
                    else None
                ),
                platform_name="win32",
            )
            self.assertEqual(stub_rep["status"], "blocked")
            self.assertEqual(stub_rep["checks"]["python"]["python3_binary"], "missing")
            self.assertTrue(any("Microsoft Store" in issue for issue in stub_rep["issues"]))

            # Real Windows py.exe -> ready even when python3 is absent.
            py_rep = readiness.check(
                py_proj,
                lookup=lambda name: r"C:\Windows\py.exe" if name == "py" else None,
                platform_name="win32",
            )
            self.assertEqual(py_rep["status"], "ready")
            self.assertEqual(py_rep["checks"]["python"]["python3_binary"], "present")

            # Windows browser detection (Edge & %LOCALAPPDATA%\ms-playwright).
            pw_proj = root / "pw-app"
            pw_proj.mkdir()
            (pw_proj / "package.json").write_text('{"devDependencies":{"@playwright/test":"1.65.2"}}', encoding="utf-8")
            (pw_proj / "node_modules").mkdir()
            env_win = {
                "ProgramFiles": r"C:\Program Files",
                "ProgramFiles(x86)": r"C:\Program Files (x86)",
                "LocalAppData": str(root / "localappdata"),
            }
            cands = windows_browser_candidates(env_win)
            self.assertTrue(any(c.endswith(r"\Google\Chrome\Application\chrome.exe") for c in cands))
            self.assertTrue(any(c.endswith(r"\Microsoft\Edge\Application\msedge.exe") for c in cands))

            edge_rep = readiness.check(
                pw_proj,
                lookup=lambda cmd: f"C:\\Tools\\{cmd}.exe",
                browser_exists=lambda p: p.endswith("msedge.exe"),
                platform_name="win32",
                env=env_win,
            )
            self.assertEqual(edge_rep["checks"]["nodejs"]["playwright_browser"], "present")

            # %LOCALAPPDATA%\ms-playwright cache fallback on Windows.
            pw_cache = root / "localappdata" / "ms-playwright" / "chromium-1200"
            pw_cache.mkdir(parents=True)
            cache_rep = readiness.check(
                pw_proj,
                lookup=lambda cmd: f"C:\\Tools\\{cmd}.exe",
                browser_exists=lambda _p: False,
                platform_name="win32",
                env=env_win,
            )
            self.assertEqual(cache_rep["checks"]["nodejs"]["playwright_browser"], "present")

            # FAT32/exFAT st_nlink == 0 is accepted by _read_bounded; hardlink st_nlink == 2 is rejected.
            sample = py_proj / "pyproject.toml"
            with patch.object(Path, "stat", return_value=SimpleNamespace(st_nlink=0)):
                self.assertIsNotNone(readiness._read_bounded(sample, 4096))
            with patch.object(Path, "stat", return_value=SimpleNamespace(st_nlink=2)):
                self.assertIsNone(readiness._read_bounded(sample, 4096))


class WindowsHooksAndGlobalGuardTests(unittest.TestCase):
    def test_quote_windows_cmdline_matches_crt_rules_and_rejects_metachars(self) -> None:
        vectors = [
            [r"C:\Tools\OwlogBrain\bin\owlog.cmd", "hooks", "dispatch", "--path", r"C:\Users\Alice\My Repo"],
            [r"C:\Program Files\Owlog\bin\owlog.cmd", "--path", r"C:\Data\dir with spaces\sub"],
            ["plain", "no-spaces", "123"],
        ]
        for argv in vectors:
            self.assertEqual(quote_windows_cmdline(argv), subprocess.list2cmdline(argv))

        self.assertTrue(is_safe_windows_hook_arg(r"C:\Users\Alice\My Repo (v2)"))
        for dangerous in (
            r"C:\repo&calc",
            r"C:\repo|whoami",
            r"C:\repo>out.txt",
            r"C:\repo<in.txt",
            r"C:\repo^caret",
            r"C:\%TEMP%\repo",
            r"C:\repo!bang",
            r"C:\repo;rm",
            r"C:\repo`cmd`",
            r"C:\repo$env",
            'C:\\repo"quote',
            "C:\\repo\ncmd",
        ):
            self.assertFalse(is_safe_windows_hook_arg(dangerous), dangerous)

    def test_hooks_handler_windows_codex_claude_and_grok(self) -> None:
        win_launcher = PureWindowsPath(r"C:\Tools\OwlogBrain\bin\owlog.cmd")
        clean_root = PureWindowsPath(r"C:\Users\Alice\repo")
        spaced_root = PureWindowsPath(r"C:\Users\Alice\My Repo")
        evil_root = PureWindowsPath(r"C:\Users\Alice\repo&calc")

        with patch("owlog.hooks._launcher", return_value=win_launcher):
            codex_ok = hooks._handler(clean_root, "codex", "Stop", is_windows=True)
            self.assertEqual(codex_ok["type"], "command")
            self.assertIn(r"C:\Tools\OwlogBrain\bin\owlog.cmd", codex_ok["command"])
            self.assertIn(r"C:\Users\Alice\repo", codex_ok["command"])

            with self.assertRaises(OwlogError):
                hooks._handler(spaced_root, "codex", "Stop", is_windows=True)

            claude_spaced = hooks._handler(spaced_root, "claude", "Stop", is_windows=True)
            self.assertIn(r'"C:\Users\Alice\My Repo"', claude_spaced["command"])

            with self.assertRaises(OwlogError):
                hooks._handler(evil_root, "claude", "Stop", is_windows=True)

            grok_spaced = hooks._handler(spaced_root, "grok", "Stop", is_windows=True)
            self.assertEqual(grok_spaced["command"], str(win_launcher))
            self.assertIn(str(spaced_root), grok_spaced["args"])

    def test_windows_global_agent_paths_refused_in_install_and_hooks(self) -> None:
        env = {
            "APPDATA": r"C:\Users\Alice\AppData\Roaming",
            "LOCALAPPDATA": r"C:\Users\Alice\AppData\Local",
        }
        home = PureWindowsPath(r"C:\Users\Alice")
        banned = windows_global_agent_paths(home=home, env=env)
        self.assertTrue(any(str(p).endswith("claude_desktop_config.json") for p in banned))
        self.assertTrue(any("Codex" in str(p) and str(p).endswith("hooks.json") for p in banned))

        for bad in (
            PureWindowsPath(r"c:\users\alice\appdata\roaming\claude\claude_desktop_config.json"),
            PureWindowsPath(r"c:\users\alice\.CODEX\CONFIG.TOML"),
            PureWindowsPath(r"c:\users\alice\appdata\local\codex\hooks.json"),
        ):
            with self.assertRaises(OwlogError):
                install._refuse_global(bad, is_windows=True, home=home, env=env)


class PlatformAgentsAndStatusTests(unittest.TestCase):
    def test_agents_status_on_simulated_windows_skips_macos_application_bundles(self) -> None:
        def forbid_app_probe(raw: str) -> bool:
            raise AssertionError(f"Should not probe macOS app bundle on win32: {raw}")

        text = agents.format_status(
            None,
            None,
            lookup=lambda name: f"C:\\Users\\Alice\\AppData\\Roaming\\npm\\{name}.cmd" if name == "codex" else None,
            app_exists=forbid_app_probe,
            bundle_id=lambda _p: (_ for _ in ()).throw(AssertionError("Should not read Info.plist on win32")),
            platform_name="win32",
        )
        self.assertIn(r"agent codex support=supported binary=C:\Users\Alice\AppData\Roaming\npm\codex.cmd", text)
        self.assertIn("agent codex-desktop support=unsupported app=absent executed=no reads=none", text)
        self.assertIn("agent claude-desktop support=unsupported app=absent executed=no reads=none", text)
        self.assertIn("executed: no", text)

    def test_status_warns_about_onedrive_alongside_icloud_and_dropbox(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            absent_home = root / "absent-home"
            text_absent, code_absent, _ = status.render(absent_home, None, rebuild_index=False)
            self.assertEqual(code_absent, 0)
            self.assertIn("iCloud, Dropbox, or OneDrive", text_absent)

            real_home = root / "real-home"
            real_home.mkdir()
            text_present, code_present, _ = status.render(real_home, None, rebuild_index=False)
            self.assertEqual(code_present, 0)
            self.assertIn("iCloud, Dropbox, or OneDrive", text_present)


if __name__ == "__main__":
    unittest.main()
