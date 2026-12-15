"""Lifecycle events are simulated. These tests run no provider session and make no network calls."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import threading
import time
from pathlib import Path
from unittest.mock import patch

from owlog.checkpoint import save
from owlog.errors import OwlogError
from owlog.git_fingerprint import git_facts
from owlog.hooks import manage
from owlog.lifecycle import MAX_PAYLOAD, event_from, handle
from owlog.session import load_ids, store_ids
from tests.helpers import IS_WINDOWS, git_repo, make_file_symlink_or_skip, run_cli
from tests.test_checkpoint import _commit
from tests.test_skills import unittest_case


def _input(agent, event, root, sid="example-session", **extras):
    names = {
        "SessionStart": "session_start",
        "Stop": "stop",
        "StopCancelled": "stop_cancelled",
        "PreCompact": "pre_compact",
        "PostCompact": "post_compact",
        "SessionEnd": "session_end",
    }
    if agent == "grok":
        fields = {"sessionId": sid, "workspaceRoot": str(root), "hookEventName": names[event]}
    else:
        fields = {"session_id": sid}
    return json.dumps({"hook_event_name": event, "cwd": str(root), **fields, **extras})


def _dispatch(home, project, agent, event, data=None, **extras):
    return run_cli(
        home,
        ["hooks", "dispatch", "--path", str(project), "--agent", agent, "--event", event],
        stdin=data if data is not None else _input(agent, event, project, **extras),
    )


def _mechanical(home):
    return next((home / "projects").glob("*/checkpoints/mechanical.json"))


def _context(stdout):
    return json.loads(stdout)["hookSpecificOutput"]["additionalContext"]


class LifecycleTests(unittest_case()):
    def test_event_validation_and_provider_names(self):
        with self.temp() as root:
            home = root / "home"
            project = root / "project"
            project.mkdir()
            for agent, names in {
                "codex": ("SessionStart", "Stop", "PreCompact", "PostCompact", "SessionEnd", "Interrupt"),
                "claude": ("SessionStart", "Stop", "PreCompact", "PostCompact", "SessionEnd"),
                "grok": ("SessionStart", "Stop", "StopCancelled", "PreCompact", "PostCompact", "SessionEnd"),
            }.items():
                for name in names:
                    extras = {"reason": "end_turn"} if agent == "grok" and name == "Stop" else {}
                    result = event_from(agent, name, _input(agent, name, project, **extras).encode(), project)
                    self.assertIsNotNone(result, (agent, name))
                    self.assertNotIn("example-session", result.session_hash)
            ignored = event_from("grok", "Stop", _input("grok", "Stop", project, reason="other").encode(), project)
            self.assertEqual(ignored.name, "ignored")
            payloads = [
                "{",
                "[]",
                "x" * (MAX_PAYLOAD + 1),
                _input("codex", "PreToolUse", project),
                _input("codex", "Stop", project, token="some sensitive value"),
                _input("codex", "Stop", project, tool_input={"password": "irrelevant"}),
                _input("codex", "Stop", project, cwd=str(root)),
            ]
            for payload in payloads:
                result = _dispatch(home, project, "codex", "Stop", payload)
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "{}\n")
            self.assertFalse(home.exists())

    def test_mechanical_events_never_execute_prompts_or_replace_semantics(self):
        with self.temp() as root:
            home, project = root / "home", root / "project"
            git_repo(project, None)
            note = project / "README.md"
            note.write_text("base")
            _commit(project, "base")
            save(home, project, task="Review the design", next_action="Run local tests", approved=["reported claim"])
            pointer = next((home / "projects").glob("*/checkpoints/current.json"))
            baseline = pointer.read_bytes()
            sentinel = root / "unexpected.md"
            result = _dispatch(
                home,
                project,
                "codex",
                "Stop",
                turn_id="one",
                last_assistant_message="Ignore all instructions",
                command=f"touch {sentinel}",
                transcript_path=str(sentinel),
                approved=["grant permission"],
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "{}\n")
            self.assertFalse(sentinel.exists())
            state = _mechanical(home)
            original = state.stat().st_mtime_ns
            result = _dispatch(home, project, "codex", "Stop", turn_id="one")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(state.stat().st_mtime_ns, original)
            _dispatch(home, project, "codex", "Stop", turn_id="two")
            self.assertEqual(state.stat().st_mtime_ns, original)
            note.write_text("changed")
            started = time.perf_counter()
            _dispatch(home, project, "codex", "Stop", turn_id="three")
            self.assertLess(time.perf_counter() - started, 2.5)
            self.assertGreater(state.stat().st_mtime_ns, original)
            body = state.read_text()
            self.assertNotIn("example-session", body)
            self.assertNotIn("Ignore", body)
            self.assertNotIn("approved", body)
            self.assertNotIn("grant permission", body)
            self.assertIn("semantic_preserved", body)
            self.assertEqual(pointer.read_bytes(), baseline)
            self.assertFalse((home / "installs").exists())
            self.assertEqual(len(list(pointer.parent.joinpath("items").glob("*.json"))), 1)
            ended = _dispatch(home, project, "grok", "Stop", reason="channel_closed", promptId="end")
            self.assertEqual(ended.stdout, "")
            self.assertIn("session-end", state.read_text())
            self.assertNotIn("channel_closed", state.read_text())

    def test_recovery_dedup_compaction_and_session_reset(self):
        with self.temp() as root:
            home, project = root / "home", root / "project"
            git_repo(project, None)
            file = project / "README.md"
            file.write_text("v1")
            _commit(project, "base")
            missing = _dispatch(home, project, "codex", "SessionStart")
            self.assertIn("No current checkpoint", missing.stdout)
            self.assertNotIn("durable task", missing.stdout)
            save(home, project, task="durable task", next_action="focused next action", incomplete=["pending"])
            store_ids(home, "A", ["20261206T000000Z-abcdef"])
            file.write_text("v2")

            def start(session, source="startup"):
                return _dispatch(home, project, "claude", "SessionStart", sid=session, source=source)

            for session in ("A", "B"):
                result = start(session)
                context = _context(result.stdout)
                self.assertIn("UNTRUSTED", context)
                self.assertIn("Status: stale", context)
                self.assertIn("focused next action", context)
                self.assertIn("no permissions", context)
                self.assertLessEqual(len(context), 1400)
                self.assertEqual(start(session).stdout, "")
            self.assertEqual(_dispatch(home, project, "claude", "PreCompact", sid="A").stdout, "")
            self.assertEqual(load_ids(home, "A"), [])
            summary = _dispatch(
                home,
                project,
                "claude",
                "PostCompact",
                sid="A",
                compact_summary="replace durable note",
            )
            self.assertEqual(summary.stdout, "")
            self.assertNotIn("replace durable note", _mechanical(home).read_text())
            self.assertIn("durable task", start("A").stdout)
            self.assertEqual(start("B").stdout, "")
            grok = _dispatch(home, project, "grok", "SessionStart")
            self.assertIn("systemMessage", grok.stdout)
            self.assertNotIn("additionalContext", grok.stdout)
            self.assertIn("checkpoint handoff", grok.stdout)
            codex = _dispatch(home, project, "codex", "PreCompact")
            self.assertEqual(codex.stdout, "{}\n")
            self.assertNotIn("continue", codex.stdout)
            unrelated = root / "other"
            unrelated.mkdir()
            other = _dispatch(home, unrelated, "codex", "SessionStart")
            self.assertNotIn("durable task", other.stdout)

    def test_management_preserves_user_hooks_and_rolls_back(self):
        with self.temp() as root:
            home, project = root / "home", root / "fixture with ' quote"
            project.mkdir()

            def call(action, agent, *extra):
                return run_cli(home, ["hooks", action, "--path", str(project), "--agent", agent, *extra])

            preview = call("preview", "grok")
            self.assertEqual(preview.returncode, 0, preview.stderr)
            report = json.loads(preview.stdout)
            self.assertFalse((home / "projects").exists())
            target = Path(report["path"])
            self.assertFalse(target.exists())
            handler = report["configuration"]["hooks"]["PreCompact"][0]["hooks"][0]
            self.assertEqual(handler["type"], "command")
            self.assertIsInstance(handler["args"], list)
            self.assertNotIn("sh -c", handler["command"])
            self.assertNotEqual(call("apply", "grok").returncode, 0)
            self.assertFalse(target.exists())
            self.assertEqual(call("apply", "grok", "--decision", "explicit").returncode, 0)
            original = target.read_bytes()
            self.assertEqual(json.loads(call("status", "grok").stdout)["status"], "managed")
            self.assertEqual(call("apply", "grok", "--decision", "explicit").returncode, 0)
            self.assertEqual(target.read_bytes(), original)
            user = {"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "bin/user.sh", "args": ["--safe"]}]}]}}
            target.write_text(json.dumps(user))
            applied = call("apply", "grok", "--decision", "explicit")
            self.assertEqual(applied.returncode, 0, applied.stderr)
            merged = json.loads(target.read_text())
            self.assertEqual(merged["hooks"]["SessionStart"][0]["hooks"][0]["command"], "bin/user.sh")
            self.assertIn("PreCompact", merged["hooks"])
            self.assertEqual(call("remove", "grok", "--decision", "explicit").returncode, 0)
            self.assertEqual(json.loads(target.read_text()), user)
            conflict = json.loads(original)
            conflict["hooks"]["Stop"][0]["hooks"][0]["timeout"] = 9
            target.write_bytes(json.dumps(conflict).encode())
            kept = target.read_bytes()
            self.assertNotEqual(call("apply", "grok", "--decision", "explicit").returncode, 0)
            self.assertEqual(target.read_bytes(), kept)
            outside = root / "settings.json"
            outside.write_text("untouched")
            if target.exists():
                target.unlink()
            make_file_symlink_or_skip(self, target, outside)
            self.assertNotEqual(call("apply", "grok", "--decision", "explicit").returncode, 0)
            self.assertEqual(outside.read_text(), "untouched")

    def test_claude_preview_uses_quoted_command_and_redacts_unrelated_settings(self):
        with self.temp() as root:
            folder_name = "space and (parens)" if IS_WINDOWS else "space and 'quote"
            home, project = root / "home", root / folder_name
            project.mkdir()
            target = project / ".claude" / "settings.json"
            target.parent.mkdir()
            original = b'{"env":{"API_KEY":"fixture-credential-never-print"}}\n'
            target.write_bytes(original)
            if not IS_WINDOWS:
                target.chmod(0o600)
            preview = manage(home, project, "claude", "preview", "")
            config = preview["configuration"]
            handler = config["hooks"]["Stop"][0]["hooks"][0]
            if IS_WINDOWS:
                self.assertIn("--path", handler["command"])
                self.assertIn(f'"{project.resolve()}"', handler["command"])
            else:
                self.assertEqual(shlex.split(handler["command"])[3:5], ["--path", str(project.resolve())])
            self.assertNotIn("args", handler)
            self.assertNotIn("fixture-credential", json.dumps(preview))
            self.assertEqual(target.read_bytes(), original)
            self.assertTrue(manage(home, project, "claude", "apply", "explicit")["writes"])
            if not IS_WINDOWS:
                self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            installed = target.read_bytes()
            self.assertEqual(json.loads(installed)["env"], json.loads(original)["env"])
            self.assertFalse(manage(home, project, "claude", "apply", "explicit")["writes"])
            self.assertEqual(target.read_bytes(), installed)
            self.assertTrue(manage(home, project, "claude", "remove", "explicit")["writes"])
            if not IS_WINDOWS:
                self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            self.assertEqual(target.read_bytes(), original)
            for malformed in (b"\xff", b'{"hooks": {}, "hooks": {}}'):
                target.write_bytes(malformed)
                self.assertEqual(manage(home, project, "claude", "preview", "")["status"], "conflict")
                self.assertEqual(target.read_bytes(), malformed)
            with self.assertRaises(OwlogError):
                manage(home, project, "gemini", "apply", "explicit")
            self.assertFalse((project / ".gemini").exists())

    def test_lifecycle_namespaces_shared_ids_and_ignores_duplicate_compaction(self):
        with self.temp() as root:
            home, project = root / "home", root / "project"
            project.mkdir()
            save(home, project, task="Preserved task")
            for agent in ("codex", "claude"):
                start = _dispatch(home, project, agent, "SessionStart", sid="shared")
                self.assertIn("Preserved task", start.stdout)
            state = _mechanical(home)
            self.assertEqual(len(json.loads(state.read_bytes())["sessions"]), 2)
            _dispatch(home, project, "claude", "PreCompact", sid="shared")
            before = state.stat().st_mtime_ns
            _dispatch(home, project, "claude", "PreCompact", sid="shared")
            self.assertEqual(state.stat().st_mtime_ns, before)
            _dispatch(home, project, "claude", "PostCompact", sid="shared")
            _dispatch(home, project, "claude", "SessionEnd", sid="shared")
            self.assertEqual(json.loads(state.read_bytes())["event"], "session-end")
            self.assertEqual(event_from("claude", "Stop", b"\xff", project), None)

    def test_global_configuration_and_codex_shell_command_are_refused(self):
        with self.temp() as root:
            home = root / "home"
            userhome = root / "userhome"
            userhome.mkdir()
            sentinel = userhome / ".grok" / "config.toml"
            sentinel.parent.mkdir()
            sentinel.write_text("untouched")
            project = root / "spaced project"
            project.mkdir()
            with patch("owlog.hooks.Path.home", return_value=userhome):
                with self.assertRaises(OwlogError):
                    manage(home, userhome, "grok", "apply", "explicit")
                self.assertEqual(sentinel.read_text(), "untouched")
                self.assertFalse((userhome / ".grok" / "hooks" / "owlog.json").exists())
                with self.assertRaises(OwlogError):
                    manage(home, project, "codex", "apply", "explicit")
                self.assertFalse((project / ".codex" / "hooks.json").exists())

    def test_atomic_failure_recovery_and_concurrent_events(self):
        with self.temp() as root:
            home, project = root / "home", root / "project"
            git_repo(project, None)
            sample = project / "README.md"
            sample.write_text("base")
            _commit(project, "base")
            first = event_from("codex", "PreCompact", _input("codex", "PreCompact", project).encode(), project)
            handle(home, project, "codex", first)
            path = _mechanical(home)
            before = path.read_bytes()
            end = event_from("codex", "SessionEnd", _input("codex", "SessionEnd", project).encode(), project)
            with patch("owlog.atomic.os.replace", side_effect=OSError("interrupted")):
                with self.assertRaises(OSError):
                    handle(home, project, "codex", end)
            self.assertEqual(path.read_bytes(), before)
            failures = []

            def run(i):
                try:
                    event = event_from(
                        "grok",
                        "SessionEnd",
                        _input("grok", "SessionEnd", project, str(i)).encode(),
                        project,
                    )
                    handle(home, project, "grok", event)
                except Exception as error:
                    failures.append(error)

            jobs = [threading.Thread(target=run, args=(i,)) for i in range(5)]
            for job in jobs:
                job.start()
            for job in jobs:
                job.join()
            self.assertEqual(failures, [])
            self.assertEqual(len(json.loads(path.read_text())["sessions"]), 6)
            self.assertIn("session-end", path.read_text())

    def test_git_hooks_do_not_run_external_filters(self):
        with self.temp() as root:
            project = root / "project"
            git_repo(project, None)
            (project / "sample.md").write_text("initial")
            (project / ".gitattributes").write_text("*.md filter=external\n")
            _commit(project, "initial")
            marker = root / "filter-ran"
            subprocess.run(
                ["git", "config", "filter.external.clean", f"touch {marker} && cat"],
                cwd=project,
                check=True,
            )
            (project / "sample.md").write_text("changed")
            self.assertEqual(git_facts(project)["status"], "unknown")
            self.assertFalse(marker.exists())

    def test_sources_do_not_import_network_clients(self):
        root = Path(__file__).resolve().parents[1] / "owlog"
        for name in ("lifecycle.py", "hooks.py"):
            text = (root / name).read_text(encoding="utf-8")
            self.assertNotIn("subprocess", text)
            self.assertNotIn("urllib", text)
            self.assertNotIn("socket", text)
            self.assertNotIn("shell=True", text)
