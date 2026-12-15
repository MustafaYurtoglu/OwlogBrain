"""Phase 8 benchmarks stay on synthetic projects and make no network calls."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from owlog.benchmark import _git, run
from owlog.errors import Exit, OwlogError
from tests.helpers import run_cli


class BenchmarkTests(unittest.TestCase):
    def test_fixture_git_ignores_inherited_repository_and_template(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            fixture = root / "fixture"
            fixture.mkdir()
            template = root / "template"
            template.mkdir()
            (template / "description").write_text("inherited template", encoding="utf-8")
            outside = root / "outside"
            with patch.dict(os.environ, {"GIT_DIR": str(outside), "GIT_TEMPLATE_DIR": str(template)}):
                _git(fixture, "init")
            self.assertFalse(outside.exists())
            self.assertTrue((fixture / ".git" / "HEAD").is_file())
            self.assertFalse((fixture / ".git" / "description").exists())

    def test_small_run_is_deterministic_and_isolated(self):
        first = run(scales=(10,), lifecycle_samples=2)
        second = run(scales=(10,), lifecycle_samples=2)
        self.assertEqual(first["network_calls"], 0)
        self.assertEqual(first["cleanup"], "removed")
        self.assertEqual(first["provider_tokens"], "unobservable")
        self.assertGreater(first["instruction_chars_two_files"], first["instruction_chars_one_file"])

        def facts(report):
            return [
                (item["id"], item.get("success"), item.get("missing_facts"), item.get("status"))
                for item in report["scenarios"]
            ]

        self.assertEqual(facts(first), facts(second))
        identifiers = [item["id"] for item in first["scenarios"]]
        for task in ("T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8"):
            self.assertIn(task, identifiers)
        t1 = next(item for item in first["scenarios"] if item["id"] == "T1")
        t8 = next(item for item in first["scenarios"] if item["id"] == "T8")
        self.assertEqual(t1["category"], "C")
        self.assertEqual(t1["status"], "not-run")
        self.assertEqual(t8["status"], "not-run")
        local = next(item for item in first["scenarios"] if item["id"] == "skill-offline")
        self.assertEqual(local["not_a_substitute_for"], "T8")
        self.assertNotEqual(local["id"], "T8")
        self.assertNotIn("sk-", json.dumps(first))
        self.assertTrue(all(item["category"] in {"A", "B", "C"} for item in first["scenarios"]))

    def test_forbidden_names_and_cli_do_not_touch_global_config(self):
        with tempfile.TemporaryDirectory() as raw:
            blocked = Path(raw) / "Restricted-Project"
            from owlog.benchmark import _refuse

            with patch.dict(os.environ, {"OWLOG_EXCLUDE_PROJECTS": "restricted-project,excluded-workspace"}, clear=False):
                with self.assertRaises(OwlogError):
                    _refuse(blocked)
                with patch("owlog.benchmark.Path.cwd", return_value=blocked):
                    with self.assertRaises(OwlogError):
                        run(scales=(10,), lifecycle_samples=1)
        grok = Path.home() / ".grok" / "config.toml"
        before = grok.stat().st_mtime_ns if grok.exists() else None
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            os.environ["OWLOG_MCP_USER_HOME"] = str(Path(raw) / "agents")
            try:
                result = run_cli(home, ["benchmark", "run", "--scale", "10", "--lifecycle-samples", "1"])
            finally:
                os.environ.pop("OWLOG_MCP_USER_HOME", None)
        self.assertEqual(result.returncode, Exit.OK, result.stderr)
        body = json.loads(result.stdout)
        self.assertEqual(body["network_calls"], 0)
        self.assertEqual(grok.stat().st_mtime_ns if grok.exists() else None, before)
        self.assertFalse((Path.home() / ".owlog" / "bench-from-phase8").exists())
