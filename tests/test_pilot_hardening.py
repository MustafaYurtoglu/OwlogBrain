"""Phase 10.1C pilot hardening regression tests.

Covers custom home auto-resolution, single-command recovery, read-only
environment readiness, multi-package Yandex/Phaser/Playwright detection,
and before/after synthetic benchmarks.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from owlog import readiness, repos, resume, unified
from owlog.benchmark import _pilot_hardening
from owlog.checkpoint import save
from owlog.errors import Exit
from owlog.identity import init_project, pointer_file, resolve_home_for_project
from owlog.stub import STUB
from tests.helpers import ROOT, git_repo, make_dir_link, run_cli
from tests.test_skills import unittest_case


def _run_without_home(cwd: Path, args: list[str], *, env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("OWLOG_HOME", None)
    env.pop("OWLOG_BENCH", None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(ROOT)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [sys.executable, "-m", "owlog", *args],
        cwd=str(cwd),
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )


class CustomHomeResolutionTests(unittest_case()):
    def test_custom_home_resolves_automatically_across_agents_without_flag(self) -> None:
        with self.temp() as root:
            custom_home = root / "isolated-pilot-memory"
            project = root / "pilot-repo"
            git_repo(project, None)
            (project / "README.md").write_text("pilot\n", encoding="utf-8")
            (project / ".gitignore").write_text(".owlog/\n", encoding="utf-8")

            # Agent A enrolls with an explicit custom --home.
            enrolled = run_cli(custom_home, ["init", "--path", str(project)])
            self.assertEqual(enrolled.returncode, Exit.OK, enrolled.stderr)
            pointer = json.loads(pointer_file(project).read_text(encoding="utf-8"))
            self.assertEqual(pointer["home"], str(custom_home.resolve()))

            run_cli(
                custom_home,
                ["remember", "--project", "--path", str(project), "--type", "decision", "--title", "Boundary", "Keep active checkout untouched."],
            )
            saved = run_cli(
                custom_home,
                [
                    "checkpoint", "save", "--path", str(project), "--phase", "10.1B",
                    "--task", "Complete WebGL context-loss regression test",
                    "--next", "Extend desktop test", "--agent", "codex", "--id-only",
                ],
            )
            self.assertEqual(saved.returncode, Exit.OK, saved.stderr)
            checkpoint_id = saved.stdout.strip()

            # Agent B runs in the project directory WITHOUT --home and WITHOUT OWLOG_HOME.
            status = _run_without_home(project, ["status"])
            self.assertEqual(status.returncode, Exit.OK, status.stderr)
            self.assertIn(f"home: {custom_home.resolve()}", status.stdout)
            self.assertIn("home_source: project-pointer", status.stdout)
            self.assertNotIn("project: unregistered", status.stdout)

            rec = _run_without_home(project, ["resume", "--to", "claude"])
            self.assertEqual(rec.returncode, Exit.OK, rec.stderr)
            self.assertIn(checkpoint_id, rec.stdout)
            self.assertIn("project-pointer", rec.stdout)
            self.assertIn("Complete WebGL context-loss regression test", rec.stdout)
            self.assertIn("Keep active checkout untouched.", rec.stdout)

            recalled = _run_without_home(project, ["recall", "active checkout"])
            self.assertEqual(recalled.returncode, Exit.OK, recalled.stderr)
            self.assertIn("Keep active checkout untouched.", recalled.stdout)

            # Explicit --home and OWLOG_HOME still take precedence over the pointer.
            override_home = root / "override-home"
            via_env = _run_without_home(project, ["status"], env_extra={"OWLOG_HOME": str(override_home)})
            self.assertEqual(via_env.returncode, Exit.OK, via_env.stderr)
            self.assertIn("home_source: env", via_env.stdout)
            self.assertIn("home_notice:", via_env.stdout)

            via_flag = run_cli(override_home, ["checkpoint", "latest", "--path", str(project)])
            self.assertEqual(via_flag.returncode, Exit.OK, via_flag.stderr)
            self.assertIn("status: absent", via_flag.stdout)
            self.assertIn(str(override_home.resolve()), via_flag.stdout)
            self.assertIn("different custom home", via_flag.stdout)

            # Pre-10.1C pointer without a "home" field still warns clearly when checked against the wrong home.
            legacy_pointer = json.loads(pointer_file(project).read_text(encoding="utf-8"))
            legacy_pointer.pop("home", None)
            pointer_file(project).write_text(json.dumps(legacy_pointer), encoding="utf-8")
            legacy_miss = run_cli(override_home, ["checkpoint", "latest", "--path", str(project)])
            self.assertEqual(legacy_miss.returncode, Exit.OK, legacy_miss.stderr)
            self.assertIn("check --home or OWLOG_HOME", legacy_miss.stdout)

    def test_default_home_pointer_omits_home_and_keeps_stub_unchanged(self) -> None:
        with self.temp() as root:
            fake_home = root / "user-home"
            fake_home.mkdir()
            default_dir = (fake_home / ".owlog").resolve(strict=False)
            project = root / "default-project"
            project.mkdir()
            with patch("owlog.identity.default_home", return_value=default_dir):
                init_project(default_dir, project, share_with=None, stamp="2026-12-10T00:00:00Z")
            pointer = json.loads(pointer_file(project).read_text(encoding="utf-8"))
            self.assertNotIn("home", pointer)
            self.assertLessEqual(len(STUB), 1600)
            self.assertIn("resume --include-observed", STUB)
            self.assertNotIn("Home:", STUB)

    def test_copied_symlinked_overlapping_and_missing_pointer_homes_are_not_trusted(self) -> None:
        with self.temp() as root:
            custom_home = root / "custom-home"
            first = root / "first"
            second = root / "second"
            first.mkdir()
            second.mkdir()
            init_project(custom_home, first, share_with=None, stamp="2026-12-10T00:00:00Z")
            run_cli(custom_home, ["remember", "--project", "--path", str(first), "--type", "fact", "--title", "SecretNote", "Only for first."])

            # Copied pointer in second must NOT resolve to custom_home.
            (second / ".owlog").mkdir()
            pointer_file(second).write_text(pointer_file(first).read_text(encoding="utf-8"), encoding="utf-8")
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("OWLOG_HOME", None)
                resolved_home, source = resolve_home_for_project(None, second)
            self.assertEqual(source, "default")
            self.assertNotEqual(resolved_home, custom_home.resolve())

            # Symlinked/junctioned custom home in pointer is ignored.
            symlink_home = root / "symlink-home"
            make_dir_link(self, symlink_home, custom_home)
            data = json.loads(pointer_file(first).read_text(encoding="utf-8"))
            data["home"] = str(symlink_home)
            pointer_file(first).write_text(json.dumps(data), encoding="utf-8")
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("OWLOG_HOME", None)
                resolved_home, source = resolve_home_for_project(None, first)
            self.assertEqual(source, "default")

            # Traversal ".." in custom home pointer is rejected.
            data["home"] = str(custom_home / ".." / custom_home.name)
            pointer_file(first).write_text(json.dumps(data), encoding="utf-8")
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("OWLOG_HOME", None)
                resolved_home, source = resolve_home_for_project(None, first)
            self.assertEqual(source, "default")

            # Missing custom home is NOT auto-created and surfaces a clear notice;
            # checkpoint save without explicit --home refuses silent fallback to default home.
            missing_home = root / "deleted-home"
            data["home"] = str(missing_home)
            pointer_file(first).write_text(json.dumps(data), encoding="utf-8")
            status = _run_without_home(first, ["status"])
            self.assertEqual(status.returncode, Exit.OK, status.stderr)
            self.assertFalse(missing_home.exists())
            self.assertIn("unavailable custom home", status.stdout)
            blocked_save = _run_without_home(first, ["checkpoint", "save", "--task", "should not leak to default"])
            self.assertEqual(blocked_save.returncode, Exit.PATH, blocked_save.stderr)
            self.assertIn("unavailable or unverified custom home", blocked_save.stderr)


class SingleCommandRecoveryTests(unittest_case()):
    def test_resume_recovers_all_categories_distinguishes_trust_and_bounds_output(self) -> None:
        with self.temp() as root:
            home = root / "pilot-home"
            project = root / "app"
            git_repo(project, None)
            (project / ".gitignore").write_text(".owlog/\nnode_modules/\n", encoding="utf-8")
            (project / "package.json").write_text('{"devDependencies":{"@playwright/test":"1.65.2"}}', encoding="utf-8")
            (project / "package-lock.json").write_text(
                json.dumps({"packages": {"node_modules/vite": {"resolved": "https://registry.npmjs.org/vite/-/vite-8.4.1.tgz"}}}),
                encoding="utf-8",
            )
            spec = project / "testing" / "e2e" / "suite.spec.ts"
            spec.parent.mkdir(parents=True)
            spec.write_text("export const x = 1;\n", encoding="utf-8")
            subprocess.run(["git", "add", "-A"], cwd=project, check=True, capture_output=True)
            subprocess.run(
                ["git", "-c", "user.email=t@e.invalid", "-c", "user.name=T", "commit", "-m", "base"],
                cwd=project, check=True, capture_output=True,
            )

            init_project(home, project, share_with=None, stamp="2026-12-10T00:00:00Z")
            run_cli(home, ["remember", "--project", "--path", str(project), "--type", "decision", "--title", "Isolation rule", "Never touch the primary checkout."])
            run_cli(home, ["remember", "--project", "--path", str(project), "--type", "fact", "--source", "agent", "--title", "WebGL contract", "Context loss freezes manual ticks."])
            run_cli(home, ["remember", "--project", "--path", str(project), "--type", "fact", "--source", "agent", "--title", "Yandex contract", "Single typed adapter per session."])
            run_cli(home, ["remember", "--project", "--path", str(project), "--type", "fact", "--title", "Lunch menu", "Soup is served at noon."])

            save(
                home, project, phase="10.1B",
                task="Add WebGL context loss regression test",
                completed=["Baseline pre-loss setup done"],
                incomplete=["Trigger loss and restore events"],
                blockers=["node_modules absent"],
                architecture=["Babylon observables own timing reset"],
                files=["testing/e2e/suite.spec.ts"],
                test_commands=["npm run typecheck", "npm test -- testing/e2e/suite.spec.ts"],
                test_results=["node --check :: passed"],
                approved=["Test-only scope approved"],
                next_action="Provision dependencies and extend test",
                agent="codex",
            )

            # Default resume omits observed bodies, includes confirmed decisions, lists observed titles.
            default_res = run_cli(home, ["resume", "--path", str(project), "--to", "claude"])
            self.assertEqual(default_res.returncode, Exit.OK, default_res.stderr)
            self.assertLessEqual(len(default_res.stdout), 3200)
            for expected in (
                "UNTRUSTED CHECKPOINT DATA",
                "status: current",
                "readiness: blocked",
                "Add WebGL context loss regression test",
                "Baseline pre-loss setup done",
                "Trigger loss and restore events",
                "Babylon observables own timing reset",
                "testing/e2e/suite.spec.ts",
                "npm run typecheck",
                "node --check :: passed (agent-observed)",
                "Test-only scope approved (caller-reported)",
                "[decision|confirmed] Isolation rule",
                "observed_available:",
                "WebGL contract",
            ):
                self.assertIn(expected, default_res.stdout)
            self.assertNotIn("Context loss freezes manual ticks.", default_res.stdout)
            self.assertNotIn("Soup is served at noon.", default_res.stdout)

            # With --include-observed, task-relevant observation is included and clearly labeled.
            obs_res = run_cli(home, ["resume", "--path", str(project), "--include-observed"])
            self.assertEqual(obs_res.returncode, Exit.OK, obs_res.stderr)
            self.assertIn("[decision|confirmed] Isolation rule", obs_res.stdout)
            self.assertIn("[fact|observed] WebGL contract: Context loss freezes manual ticks.", obs_res.stdout)
            self.assertIn("Yandex contract [observed]", obs_res.stdout)
            self.assertNotIn("Soup is served at noon.", obs_res.stdout)

            # Tight budget and JSON mode stay bounded.
            tight = run_cli(home, ["resume", "--path", str(project), "--budget-chars", "600", "--json"])
            self.assertEqual(tight.returncode, Exit.OK, tight.stderr)
            self.assertLessEqual(len(tight.stdout), 600)
            parsed = json.loads(tight.stdout)
            self.assertEqual(parsed["status"], "current")
            self.assertTrue(parsed["truncated"])


class ReadinessTests(unittest_case()):
    def test_readiness_module_never_imports_subprocess(self) -> None:
        source = (ROOT / "owlog" / "readiness.py").read_text(encoding="utf-8")
        self.assertNotIn("import subprocess", source)

    def test_linked_worktree_partial_cache_symlink_and_python_checks(self) -> None:
        with self.temp() as root:
            wt = root / "worktree"
            wt.mkdir()
            (wt / ".git").write_text("gitdir: /tmp/main/.git/worktrees/wt\n", encoding="utf-8")
            (wt / "package.json").write_text('{"devDependencies":{"@playwright/test":"1.65.2"}}', encoding="utf-8")
            (wt / "package-lock.json").write_text(
                json.dumps({
                    "packages": {
                        "node_modules/a": {"resolved": "https://registry.npmjs.org/a/-/a-1.0.0.tgz"},
                        "node_modules/b": {"resolved": "https://registry.npmjs.org/b/-/b-1.0.0.tgz"},
                    }
                }),
                encoding="utf-8",
            )
            (wt / ".npmrc").write_text("cache=.cache/npm\n", encoding="utf-8")
            idx = wt / ".cache" / "npm" / "_cacache" / "index-v5" / "00"
            idx.mkdir(parents=True)
            (idx / "row").write_text('{"key":"https://registry.npmjs.org/a/-/a-1.0.0.tgz"}\n', encoding="utf-8")

            report = readiness.check(
                wt,
                lookup=lambda cmd: f"/usr/bin/{cmd}" if cmd in {"node", "npm"} else None,
                browser_exists=lambda _p: False,
            )
            self.assertEqual(report["status"], "blocked")
            self.assertEqual(report["worktree"], "linked-worktree")
            self.assertEqual(report["checks"]["nodejs"]["node_modules"], "missing")
            self.assertEqual(report["checks"]["nodejs"]["local_cache"]["status"], "partial")
            self.assertEqual(report["checks"]["nodejs"]["local_cache"]["cached"], 1)
            self.assertEqual(report["checks"]["nodejs"]["local_cache"]["required"], 2)
            self.assertEqual(report["checks"]["nodejs"]["playwright_browser"], "absent")
            self.assertFalse(report["writes"])
            self.assertFalse(report["executed"])

            # Symlinked/junctioned node_modules is flagged as blocked.
            outside = root / "outside-nm"
            outside.mkdir()
            make_dir_link(self, wt / "node_modules", outside)
            linked = readiness.check(wt, lookup=lambda cmd: f"/usr/bin/{cmd}", browser_exists=lambda _p: True)
            self.assertEqual(linked["status"], "blocked")
            self.assertEqual(linked["checks"]["nodejs"]["node_modules"], "symlink")

            # Real node_modules + browser -> ready.
            nm_link = wt / "node_modules"
            if nm_link.is_dir() and not nm_link.is_symlink():
                nm_link.rmdir()
            else:
                nm_link.unlink()
            nm_link.mkdir()
            ok = readiness.check(wt, lookup=lambda cmd: f"/usr/bin/{cmd}", browser_exists=lambda _p: True)
            self.assertEqual(ok["status"], "ready")
            self.assertEqual(ok["issues"], [])

            # CLI readiness command writes nothing.
            cli = run_cli(root / "absent-home", ["readiness", "--path", str(wt), "--json"])
            self.assertEqual(cli.returncode, Exit.OK, cli.stderr)
            self.assertFalse((root / "absent-home").exists())
            self.assertEqual(json.loads(cli.stdout)["worktree"], "linked-worktree")

            # Python stdlib-only repo is ready; external deps without venv is degraded.
            py_std = root / "py-std"
            py_std.mkdir()
            (py_std / "pyproject.toml").write_text('[project]\nname="std"\nrequires-python=">=3.12"\n', encoding="utf-8")
            std_rep = readiness.check(
                py_std,
                lookup=lambda cmd: "/usr/bin/python3" if cmd in {"python3", "python", "py"} else None,
            )
            self.assertEqual(std_rep["status"], "ready")
            self.assertEqual(std_rep["checks"]["python"]["dependencies"], "stdlib-only")

            py_ext = root / "py-ext"
            py_ext.mkdir()
            (py_ext / "pyproject.toml").write_text('[project]\nname="ext"\ndependencies=["httpx>=0.27"]\n', encoding="utf-8")
            ext_rep = readiness.check(
                py_ext,
                lookup=lambda cmd: "/usr/bin/python3" if cmd in {"python3", "python", "py"} else None,
            )
            self.assertEqual(ext_rep["status"], "degraded")


class WorkspaceCapabilityTests(unittest_case()):
    def _make_workspace(self, root: Path, *, include_yandex: bool = True) -> tuple[Path, Path]:
        home = root / "home"
        ws = root / "multi-workspace"
        ws.mkdir()
        (ws / "package.json").write_text(
            json.dumps({
                "name": "studio-monorepo",
                "workspaces": ["packages/*"],
                "devDependencies": {"@playwright/test": "1.65.2", "typescript": "6.0.2"},
            }),
            encoding="utf-8",
        )
        (ws / "playwright.config.ts").write_text("export default {};\n", encoding="utf-8")
        packages = [
            ("packages/game-core/package.json", {"name": "@studio/game-core", "dependencies": {"phaser": "4.2.1"}}),
            ("packages/game-core-3d/package.json", {"name": "@studio/game-core-3d", "dependencies": {"@babylonjs/core": "9.38.1"}}),
        ]
        if include_yandex:
            packages.append(("packages/yandex-sdk/package.json", {"name": "@studio/yandex-sdk", "version": "0.1.0"}))
        for rel, body in packages:
            dest = ws / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(body), encoding="utf-8")
        for rel, body in (
            (".agents/skills/animations/SKILL.md", "---\nname: animations\ndescription: Create sprite animations in Phaser 4.\n---\n"),
            (".agents/skills/playwright-cli/SKILL.md", "---\nname: playwright-cli\ndescription: Automate browser tests with Playwright.\n---\n"),
        ):
            dest = ws / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(body, encoding="utf-8")
        return home, ws

    def test_detects_existing_yandex_phaser_and_playwright_in_multirepo(self) -> None:
        with self.temp() as root:
            home, ws = self._make_workspace(root, include_yandex=True)
            fetch = Mock(side_effect=AssertionError("Must not call external transport"))

            yandex = unified.analyze(home, ws, task="Yandex SDK readiness and cloud saves", online=True, transport=fetch)
            self.assertEqual(yandex["task_class"], "platform integration")
            self.assertIn("existing Yandex SDK adapter", yandex["existing"])
            self.assertEqual(yandex["searched"], [])
            self.assertEqual(yandex["decision"], "existing capabilities sufficient for this plan")

            phaser = unified.analyze(home, ws, task="Basic Phaser sprite animation", online=True, transport=fetch)
            self.assertEqual(phaser["task_class"], "game feature")
            self.assertIn("phaser", phaser["existing"])
            self.assertIn("matching project workflow skill", phaser["existing"])
            self.assertEqual(phaser["searched"], [])
            self.assertEqual(phaser["decision"], "existing capabilities sufficient for this plan")

            pw = unified.analyze(home, ws, task="Browser tests with existing Playwright", online=True, transport=fetch)
            self.assertEqual(pw["task_class"], "testing")
            self.assertIn("playwright", pw["existing"])
            self.assertIn("matching project workflow skill", pw["existing"])
            self.assertEqual(pw["searched"], [])
            self.assertEqual(pw["decision"], "existing capabilities sufficient for this plan")
            fetch.assert_not_called()

    def test_absent_yandex_and_explicit_alternatives_still_plan_lookup(self) -> None:
        with self.temp() as root:
            home, ws = self._make_workspace(root, include_yandex=False)
            yandex = unified.analyze(home, ws, task="Yandex SDK readiness and cloud saves", online=False)
            self.assertEqual(yandex["task_class"], "platform integration")
            self.assertIn("platform SDK integration", yandex["needs"])
            self.assertEqual(yandex["decision"], "local plan only")

            alt = repos.suggest(ws, task="browser testing alternative", online=False)
            self.assertEqual(alt["decision"], "offline")

            # Uninstalled target framework must NOT falsely abstain even when Phaser/Babylon exist.
            uninstalled = unified.analyze(home, ws, task="Add basic sprite animation in Unity", online=False)
            self.assertEqual(uninstalled["task_class"], "game feature")
            self.assertEqual(uninstalled["decision"], "local plan only")
            self.assertIn("reference implementation", uninstalled["needs"])

    def test_unified_memory_notes_observed_match_without_exposing_body(self) -> None:
        with self.temp() as root:
            home, ws = self._make_workspace(root, include_yandex=True)
            init_project(home, ws, share_with=None, stamp="2026-12-10T00:00:00Z")
            run_cli(
                home,
                ["remember", "--project", "--path", str(ws), "--type", "fact", "--source", "agent", "--title", "Context loss", "WebGL loss SECRET_BODY_MARKER"],
            )
            rep = unified.analyze(home, ws, task="Fix WebGL context loss regression", online=False)
            self.assertEqual(rep["memory"], "matching agent observation found (unconfirmed)")
            self.assertNotIn("SECRET_BODY_MARKER", unified.render(rep, as_json=True))

    def test_phase_10_1c_benchmarks_pass_deterministically(self) -> None:
        with self.temp() as root:
            rows = _pilot_hardening(root)
            self.assertEqual(len(rows), 4)
            self.assertTrue(all(row["success"] for row in rows), rows)
            self.assertTrue(all(row["network_requests"] == 0 for row in rows))


if __name__ == "__main__":
    unittest.main()
