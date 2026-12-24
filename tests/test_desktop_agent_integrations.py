"""Phase 11.5.3 focused tests for desktop AI assistant integration and hook RPCs.

Covers:
- Read-only RPC mode blocks integration and hook writes
- Assistant enrollment, merge opt-in with user-content preservation, idempotency, repair, disconnect, rollback
- Shared AGENTS.md impact disclosure and mandatory explicit shared-impact confirmation on disconnect/rollback
- Project-local lifecycle hook enable/disable with existing configuration preservation and exact rollback
- Unsupported host refusal (cursor) and manual-hook preservation (gemini, codex-desktop)
- Stale preview rejection when files change between preview and apply
- Project isolation and existing CLI compatibility
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from owlog import rpc, stub as instruction
from tests.helpers import run_cli


def _call(server: rpc.RpcServer, req_id: int, method: str, params: dict) -> dict:
    raw = json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}).encode("utf-8")
    resp = server.handle_message(raw)
    assert resp is not None
    return resp


def _setup_disposable_project(base: Path, name: str = "repo") -> tuple[Path, Path]:
    home = base / "home"
    proj = base / name
    proj.mkdir()
    (proj / ".gitignore").write_text(".owlog/\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(proj), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(proj), "config", "user.name", "Test"], check=True)
    subprocess.run(["git", "-C", str(proj), "config", "user.email", "test@example.invalid"], check=True)
    subprocess.run(["git", "-C", str(proj), "add", ".gitignore"], check=True)
    subprocess.run(["git", "-C", str(proj), "commit", "-q", "-m", "init"], check=True)
    res = run_cli(home, ["init", "--path", str(proj)])
    assert res.returncode == 0, res.stderr
    return home, proj


class DesktopAgentIntegrationRpcTests(unittest.TestCase):
    def test_readonly_mode_blocks_agent_and_hook_writes(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home, proj = _setup_disposable_project(Path(raw))
            ro = rpc.RpcServer()

            prev = _call(
                ro,
                1,
                "agents.integration.preview",
                {"project_path": str(proj), "home": str(home), "agent": "antigravity", "operation": "connect"},
            )["result"]
            self.assertFalse(prev["writes"])
            self.assertTrue(prev["can_apply"])

            denied = _call(
                ro,
                2,
                "agents.integration.apply",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "agent": "antigravity",
                    "operation": "connect",
                    "expected_preview_digest": prev["preview_digest"],
                },
            )
            self.assertEqual(denied["error"]["code"], rpc.ERR_METHOD_NOT_FOUND)

            hprev = _call(
                ro,
                3,
                "hooks.manage.preview",
                {"project_path": str(proj), "home": str(home), "agent": "antigravity", "operation": "enable"},
            )["result"]
            self.assertFalse(hprev["writes"])
            hdenied = _call(
                ro,
                4,
                "hooks.manage.apply",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "agent": "antigravity",
                    "operation": "enable",
                    "expected_preview_digest": hprev["preview_digest"],
                },
            )
            self.assertEqual(hdenied["error"]["code"], rpc.ERR_METHOD_NOT_FOUND)

    def test_shared_agents_md_merge_repair_disconnect_rollback_and_stale(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home, proj = _setup_disposable_project(Path(raw))
            srv = rpc.RpcServer(allow_writes=True)

            # Pre-existing user-owned AGENTS.md must not be overwritten without merge opt-in
            agents_md = proj / "AGENTS.md"
            user_header = "# Team Rules\nAlways write deterministic unit tests.\n"
            agents_md.write_text(user_header, encoding="utf-8")

            blocked = _call(
                srv,
                1,
                "agents.integration.preview",
                {"project_path": str(proj), "home": str(home), "agent": "antigravity", "operation": "connect"},
            )["result"]
            self.assertFalse(blocked["can_apply"])
            self.assertTrue(blocked["needs_merge_opt_in"])
            self.assertTrue(blocked["shared_impact"]["is_shared"])
            self.assertIn("codex", blocked["shared_impact"]["other_hosts"])
            self.assertIn("grok", blocked["shared_impact"]["other_hosts"])
            self.assertTrue(blocked["files"][0]["has_user_content"])
            self.assertIn("Team Rules", blocked["files"][0]["user_content_excerpt"])

            # Opt-in merge succeeds and preserves user text outside markers
            merged_prev = _call(
                srv,
                2,
                "agents.integration.preview",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "agent": "antigravity",
                    "operation": "connect",
                    "merge": True,
                },
            )["result"]
            self.assertTrue(merged_prev["can_apply"])
            self.assertEqual(merged_prev["files"][0]["planned_action"], "append")

            applied = _call(
                srv,
                3,
                "agents.integration.apply",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "agent": "antigravity",
                    "operation": "connect",
                    "merge": True,
                    "expected_preview_digest": merged_prev["preview_digest"],
                },
            )["result"]
            self.assertTrue(applied["writes"])
            self.assertEqual(applied["results"][0]["outcome"], "appended")
            content_after = agents_md.read_text(encoding="utf-8")
            self.assertIn("# Team Rules", content_after)
            self.assertIn(instruction.START, content_after)
            self.assertIn(instruction.END, content_after)

            # Idempotent repeated connect writes nothing
            idem_prev = _call(
                srv,
                4,
                "agents.integration.preview",
                {"project_path": str(proj), "home": str(home), "agent": "codex", "operation": "connect"},
            )["result"]
            self.assertEqual(idem_prev["files"][0]["planned_action"], "unchanged")
            idem_apply = _call(
                srv,
                5,
                "agents.integration.apply",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "agent": "codex",
                    "operation": "connect",
                    "expected_preview_digest": idem_prev["preview_digest"],
                },
            )["result"]
            self.assertFalse(idem_apply["writes"])

            # Outdated managed region triggers needs_repair and repairs cleanly
            outdated = user_header + f"\n{instruction.START}\nOutdated stub\n{instruction.END}\n"
            agents_md.write_text(outdated, encoding="utf-8")
            st = _call(srv, 6, "agents.status", {"project_path": str(proj), "home": str(home)})["result"]
            ag_info = next(f for f in st["instruction_files"] if f["filename"] == "AGENTS.md")
            self.assertTrue(ag_info["needs_repair"])
            self.assertEqual(ag_info["status"], "outdated")

            rep_prev = _call(
                srv,
                7,
                "agents.integration.preview",
                {"project_path": str(proj), "home": str(home), "agent": "antigravity", "operation": "repair"},
            )["result"]
            self.assertTrue(rep_prev["can_apply"])
            self.assertEqual(rep_prev["files"][0]["planned_action"], "replace")
            rep_apply = _call(
                srv,
                8,
                "agents.integration.apply",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "agent": "antigravity",
                    "operation": "repair",
                    "expected_preview_digest": rep_prev["preview_digest"],
                },
            )["result"]
            self.assertTrue(rep_apply["writes"])
            self.assertEqual(rep_apply["results"][0]["outcome"], "replaced")

            # Disconnect on shared AGENTS.md requires explicit shared-impact confirmation
            disc_prev = _call(
                srv,
                9,
                "agents.integration.preview",
                {"project_path": str(proj), "home": str(home), "agent": "codex", "operation": "disconnect"},
            )["result"]
            self.assertTrue(disc_prev["shared_impact"]["requires_shared_confirmation"])
            self.assertEqual(disc_prev["files"][0]["planned_action"], "remove_region")

            # Without acknowledge_shared_impact=True it is refused
            refused = _call(
                srv,
                10,
                "agents.integration.apply",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "agent": "codex",
                    "operation": "disconnect",
                    "acknowledge_shared_impact": False,
                    "expected_preview_digest": disc_prev["preview_digest"],
                },
            )
            self.assertEqual(refused["error"]["code"], rpc.ERR_USAGE)

            # With acknowledge_shared_impact=True it removes only Owlog's block and keeps user text
            disc_ok = _call(
                srv,
                11,
                "agents.integration.apply",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "agent": "codex",
                    "operation": "disconnect",
                    "acknowledge_shared_impact": True,
                    "expected_preview_digest": disc_prev["preview_digest"],
                },
            )["result"]
            self.assertTrue(disc_ok["writes"])
            self.assertEqual(disc_ok["results"][0]["outcome"], "removed")
            remaining = agents_md.read_text(encoding="utf-8")
            self.assertIn("# Team Rules", remaining)
            self.assertNotIn(instruction.START, remaining)

            # Rollback restores previous version with explicit shared-impact confirmation
            rb_prev = _call(
                srv,
                12,
                "agents.integration.preview",
                {"project_path": str(proj), "home": str(home), "agent": "codex", "operation": "rollback"},
            )["result"]
            self.assertTrue(rb_prev["can_apply"])
            self.assertTrue(rb_prev["shared_impact"]["requires_shared_confirmation"])

            # Mutating the file between preview and apply triggers ERR_STALE_PREVIEW
            agents_md.write_text(remaining + "\nExtra line\n", encoding="utf-8")
            stale = _call(
                srv,
                13,
                "agents.integration.apply",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "agent": "codex",
                    "operation": "rollback",
                    "acknowledge_shared_impact": True,
                    "expected_preview_digest": rb_prev["preview_digest"],
                },
            )
            self.assertEqual(stale["error"]["code"], rpc.ERR_STALE_PREVIEW)

    def test_hooks_enable_disable_preserve_existing_and_unsupported_hosts(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            home, proj = _setup_disposable_project(base, "repo-a")
            _, proj_b = _setup_disposable_project(base, "repo-b")
            srv = rpc.RpcServer(allow_writes=True)

            # Pre-existing project-local .agents/hooks.json content must be preserved
            hooks_dir = proj / ".agents"
            hooks_dir.mkdir()
            hooks_file = hooks_dir / "hooks.json"
            original_hooks = json.dumps({"customTeamHook": {"enabled": True}}, indent=2) + "\n"
            hooks_file.write_text(original_hooks, encoding="utf-8")

            prev_en = _call(
                srv,
                1,
                "hooks.manage.preview",
                {"project_path": str(proj), "home": str(home), "agent": "antigravity", "operation": "enable"},
            )["result"]
            self.assertTrue(prev_en["supported"])
            self.assertTrue(prev_en["can_apply"])
            self.assertTrue(prev_en["has_existing_config"])
            self.assertEqual(prev_en["planned_action"], "merge_existing")
            self.assertIn("SessionStart", prev_en["events"])
            self.assertIn("Stop", prev_en["events"])

            applied = _call(
                srv,
                2,
                "hooks.manage.apply",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "agent": "antigravity",
                    "operation": "enable",
                    "expected_preview_digest": prev_en["preview_digest"],
                },
            )["result"]
            self.assertTrue(applied["writes"])
            self.assertEqual(applied["status"], "managed")

            merged_data = json.loads(hooks_file.read_text(encoding="utf-8"))
            self.assertEqual(merged_data["customTeamHook"], {"enabled": True})
            self.assertIn("owlog", merged_data)

            # Project isolation: repo-b remains untouched
            self.assertFalse((proj_b / ".agents" / "hooks.json").exists())

            # Disable restores exact original bytes
            prev_dis = _call(
                srv,
                3,
                "hooks.manage.preview",
                {"project_path": str(proj), "home": str(home), "agent": "antigravity", "operation": "disable"},
            )["result"]
            self.assertTrue(prev_dis["can_apply"])
            self.assertEqual(prev_dis["planned_action"], "restore_previous_config")

            disabled = _call(
                srv,
                4,
                "hooks.manage.apply",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "agent": "antigravity",
                    "operation": "disable",
                    "expected_preview_digest": prev_dis["preview_digest"],
                },
            )["result"]
            self.assertTrue(disabled["writes"])
            self.assertEqual(hooks_file.read_text(encoding="utf-8"), original_hooks)

            # Gemini CLI automatic hooks stay disabled (manual only)
            gem_prev = _call(
                srv,
                5,
                "hooks.manage.preview",
                {"project_path": str(proj), "home": str(home), "agent": "gemini", "operation": "enable"},
            )["result"]
            self.assertFalse(gem_prev["supported"])
            self.assertFalse(gem_prev["can_apply"])
            self.assertEqual(gem_prev["status"], "manual")
            gem_apply = _call(
                srv,
                6,
                "hooks.manage.apply",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "agent": "gemini",
                    "operation": "enable",
                    "expected_preview_digest": gem_prev["preview_digest"],
                },
            )
            self.assertEqual(gem_apply["error"]["code"], rpc.ERR_USAGE)

            # Codex Desktop automatic hooks stay disabled (manual only)
            cd_prev = _call(
                srv,
                7,
                "hooks.manage.preview",
                {"project_path": str(proj), "home": str(home), "agent": "codex-desktop", "operation": "enable"},
            )["result"]
            self.assertFalse(cd_prev["supported"])
            self.assertFalse(cd_prev["can_apply"])

            # Unsupported host (cursor) is cleanly rejected
            cur_prev = _call(
                srv,
                8,
                "agents.integration.preview",
                {"project_path": str(proj), "home": str(home), "agent": "cursor", "operation": "connect"},
            )
            self.assertEqual(cur_prev["error"]["code"], rpc.ERR_USAGE)

            # Existing CLI agents status remains fully compatible
            cli_res = run_cli(home, ["agents", "status", "--path", str(proj)])
            self.assertEqual(cli_res.returncode, 0, cli_res.stderr)

    def test_relocated_launcher_detected_for_managed_hook_and_rolls_back_cleanly(self) -> None:
        from unittest import mock
        from owlog import hooks as hooks_mod

        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            home, proj = _setup_disposable_project(base, "repo-reloc")
            srv = rpc.RpcServer(allow_writes=True)

            # Enable hook from initial launcher path
            prev = _call(
                srv,
                1,
                "hooks.manage.preview",
                {"project_path": str(proj), "home": str(home), "agent": "codex", "operation": "enable"},
            )["result"]
            self.assertTrue(prev["can_apply"])
            _call(
                srv,
                2,
                "hooks.manage.apply",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "agent": "codex",
                    "operation": "enable",
                    "expected_preview_digest": prev["preview_digest"],
                },
            )
            self.assertTrue((proj / ".codex" / "hooks.json").is_file())

            # Simulate app bundle relocation to a different executable launcher path
            if sys.platform == "win32":
                fake_launcher = base / "relocated-owlog.cmd"
                fake_launcher.write_text("@echo off\r\nexit /b 0\r\n", encoding="utf-8", newline="")
            else:
                fake_launcher = base / "relocated-owlog"
                fake_launcher.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
                fake_launcher.chmod(0o755)
            with mock.patch.object(hooks_mod, "launcher_path", return_value=fake_launcher):
                st = _call(srv, 3, "agents.status", {"project_path": str(proj), "home": str(home)})["result"]
                codex_hook = next(h for h in st["hook_statuses"] if h["agent"] == "codex")
                self.assertEqual(codex_hook["status"], "conflict")
                self.assertTrue(codex_hook["rollback_available"])
                self.assertIn("relocated", codex_hook["error"].lower())

                # Enable refuses to duplicate a broken entry and instructs clean disable first
                en_prev = _call(
                    srv,
                    4,
                    "hooks.manage.preview",
                    {"project_path": str(proj), "home": str(home), "agent": "codex", "operation": "enable"},
                )["result"]
                self.assertFalse(en_prev["can_apply"])
                self.assertEqual(en_prev["planned_action"], "relocated_launcher")

                # Disable cleanly removes the relocated hook using the verified rollback snapshot
                dis_prev = _call(
                    srv,
                    5,
                    "hooks.manage.preview",
                    {"project_path": str(proj), "home": str(home), "agent": "codex", "operation": "disable"},
                )["result"]
                self.assertTrue(dis_prev["can_apply"])
                dis_res = _call(
                    srv,
                    6,
                    "hooks.manage.apply",
                    {
                        "project_path": str(proj),
                        "home": str(home),
                        "agent": "codex",
                        "operation": "disable",
                        "expected_preview_digest": dis_prev["preview_digest"],
                    },
                )["result"]
                self.assertTrue(dis_res["writes"])
                self.assertFalse((proj / ".codex" / "hooks.json").exists())


if __name__ == "__main__":
    unittest.main()
