"""Phase 11.5.1 focused tests for two-phase desktop project enrollment RPC.

Covers:
- Default read-only RPC compatibility (rejects write methods when allow_writes=False)
- Git and non-Git folder enrollment
- Paths with spaces and Unicode
- Existing binding preservation & reconnect
- Custom memory-home preservation & unavailable-home refusal
- Duplicate Git origin detection (separate vs. explicit share_with)
- Existing pointer alias confirmation & orphaned-pointer refusal
- Stale preview / filesystem mutation detection between preview and apply
- Symlink, path traversal, filesystem root, and overlapping-home refusal
- Zero unintended agent, skill, MCP, or hook writes
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from owlog import rpc
from tests.helpers import make_file_symlink_or_skip, run_cli


def _call(server: rpc.RpcServer, req_id: int, method: str, params: dict) -> dict:
    raw = json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}).encode("utf-8")
    resp = server.handle_message(raw)
    assert resp is not None
    return resp


def _git_init(directory: Path, origin: str | None = None) -> None:
    subprocess.run(["git", "-C", str(directory), "init", "-q"], check=True)
    if origin:
        subprocess.run(["git", "-C", str(directory), "remote", "add", "origin", origin], check=True)


class DesktopEnrollmentRpcTests(unittest.TestCase):
    def test_default_readonly_server_allows_preview_but_blocks_apply(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            home = base / "home"
            proj = base / "repo"
            proj.mkdir()

            ro = rpc.RpcServer()
            caps = _call(ro, 1, "system.capabilities", {})["result"]
            self.assertEqual(caps["mode"], "read-only")
            self.assertFalse(caps["writes"])
            self.assertIn("project.enroll.preview", caps["methods"])
            self.assertNotIn("project.enroll.apply", caps["methods"])

            prev = _call(ro, 2, "project.enroll.preview", {"project_path": str(proj), "home": str(home)})["result"]
            self.assertFalse(prev["writes"])
            self.assertFalse((proj / ".owlog").exists())
            self.assertFalse(home.exists())

            denied = _call(
                ro,
                3,
                "project.enroll.apply",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "expected_preview_digest": prev["preview_digest"],
                },
            )
            self.assertIn("error", denied)
            self.assertEqual(denied["error"]["code"], rpc.ERR_METHOD_NOT_FOUND)
            self.assertFalse((proj / ".owlog").exists())

    def test_git_nongit_unicode_and_reconnect_enrollment_with_no_side_effects(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            home = base / "memory-home"

            # 1. Git repository with spaces & Unicode
            git_proj = base / "My Café Projesi — 2026"
            git_proj.mkdir()
            _git_init(git_proj, "https://github.com/example/cafe-app.git")

            # 2. Plain non-Git local folder
            plain_proj = base / "Local Notes Folder"
            plain_proj.mkdir()

            srv = rpc.RpcServer(allow_writes=True)
            caps = _call(srv, 1, "system.capabilities", {})["result"]
            self.assertEqual(caps["mode"], "approved-writes")
            self.assertTrue(caps["writes"])
            self.assertFalse(caps["agent_config_writes"])
            self.assertFalse(caps["skill_install"])
            self.assertFalse(caps["online_discovery"])

            # Enroll Git Unicode folder
            prev_git = _call(
                srv, 2, "project.enroll.preview", {"project_path": str(git_proj), "home": str(home)}
            )["result"]
            self.assertEqual(prev_git["status"], "new")
            self.assertTrue(prev_git["is_git_repo"])
            self.assertEqual(prev_git["origin"], "https://github.com/example/cafe-app")
            self.assertTrue(prev_git["can_apply"])
            self.assertFalse(prev_git["will_modify_agents"])
            self.assertFalse(prev_git["will_install_skills"])
            self.assertFalse(prev_git["will_configure_mcp"])
            self.assertFalse(prev_git["will_enable_hooks"])
            self.assertIn(".owlog/project.json", prev_git["planned_creates"])

            applied_git = _call(
                srv,
                3,
                "project.enroll.apply",
                {
                    "project_path": str(git_proj),
                    "home": str(home),
                    "expected_preview_digest": prev_git["preview_digest"],
                },
            )["result"]
            self.assertEqual(applied_git["status"], "enrolled")
            self.assertTrue(applied_git["writes"])
            self.assertTrue((git_proj / ".owlog" / "project.json").is_file())
            # Zero unintended agent/skill/hook files created
            for forbidden in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", ".agents", ".gemini", ".claude"):
                self.assertFalse((git_proj / forbidden).exists())

            # Re-previewing already-enrolled folder offers clean zero-write reconnect
            before_pointer = (git_proj / ".owlog" / "project.json").read_bytes()
            prev_again = _call(
                srv, 4, "project.enroll.preview", {"project_path": str(git_proj), "home": str(home)}
            )["result"]
            self.assertEqual(prev_again["status"], "already_enrolled")
            self.assertEqual(prev_again["recommended_action"], "reconnect")
            self.assertEqual(prev_again["planned_creates"], [])
            reconnected = _call(
                srv,
                5,
                "project.enroll.apply",
                {
                    "project_path": str(git_proj),
                    "home": str(home),
                    "expected_preview_digest": prev_again["preview_digest"],
                },
            )["result"]
            self.assertEqual(reconnected["status"], "reconnected")
            self.assertFalse(reconnected["writes"])
            self.assertEqual((git_proj / ".owlog" / "project.json").read_bytes(), before_pointer)

            # Enroll non-Git local folder
            prev_plain = _call(
                srv, 6, "project.enroll.preview", {"project_path": str(plain_proj), "home": str(home)}
            )["result"]
            self.assertEqual(prev_plain["status"], "new")
            self.assertFalse(prev_plain["is_git_repo"])
            self.assertIsNone(prev_plain["origin"])
            applied_plain = _call(
                srv,
                7,
                "project.enroll.apply",
                {
                    "project_path": str(plain_proj),
                    "home": str(home),
                    "expected_preview_digest": prev_plain["preview_digest"],
                },
            )["result"]
            self.assertEqual(applied_plain["status"], "enrolled")
            self.assertNotEqual(applied_plain["project_id"], applied_git["project_id"])

    def test_duplicate_origin_alias_and_custom_home_handling(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            home = base / "default-home"
            srv = rpc.RpcServer(allow_writes=True)

            # Clone 1
            clone_a = base / "clone-a"
            clone_a.mkdir()
            _git_init(clone_a, "https://github.com/example/shared-repo.git")
            p_a = _call(srv, 1, "project.enroll.preview", {"project_path": str(clone_a), "home": str(home)})["result"]
            res_a = _call(
                srv,
                2,
                "project.enroll.apply",
                {"project_path": str(clone_a), "home": str(home), "expected_preview_digest": p_a["preview_digest"]},
            )["result"]
            id_a = res_a["project_id"]

            # Clone 2 detects duplicate origin and supports explicit share_with
            clone_b = base / "clone-b"
            clone_b.mkdir()
            _git_init(clone_b, "https://github.com/example/shared-repo.git")
            p_b = _call(srv, 3, "project.enroll.preview", {"project_path": str(clone_b), "home": str(home)})["result"]
            self.assertEqual(p_b["status"], "duplicate_origin")
            self.assertEqual(p_b["recommended_action"], "initialize_separate")
            self.assertEqual(len(p_b["duplicates"]), 1)
            self.assertEqual(p_b["duplicates"][0]["project_id"], id_a)

            # Preview with explicit share_with
            p_b_share = _call(
                srv,
                4,
                "project.enroll.preview",
                {"project_path": str(clone_b), "home": str(home), "share_with": id_a},
            )["result"]
            self.assertEqual(p_b_share["recommended_action"], "share")
            self.assertNotEqual(p_b_share["preview_digest"], p_b["preview_digest"])
            res_b = _call(
                srv,
                5,
                "project.enroll.apply",
                {
                    "project_path": str(clone_b),
                    "home": str(home),
                    "share_with": id_a,
                    "expected_preview_digest": p_b_share["preview_digest"],
                },
            )["result"]
            self.assertEqual(res_b["status"], "shared")
            self.assertEqual(res_b["project_id"], id_a)
            self.assertTrue(res_b["shared"])

            # Copied folder with existing .owlog/project.json requires explicit alias confirmation
            alias_dir = base / "copied-alias"
            alias_dir.mkdir()
            (alias_dir / ".owlog").mkdir()
            (alias_dir / ".owlog" / "project.json").write_text(
                json.dumps({"schema_version": 1, "project_id": id_a}),
                encoding="utf-8",
            )
            p_alias = _call(srv, 6, "project.enroll.preview", {"project_path": str(alias_dir), "home": str(home)})["result"]
            self.assertEqual(p_alias["status"], "pointer_unregistered")
            self.assertFalse(p_alias["can_apply"])
            self.assertTrue(p_alias["requires_share_confirmation"])
            self.assertEqual(p_alias["existing_project_id"], id_a)

            # Custom memory home bound via CLI init is preserved (never overwritten)
            custom_home = base / "custom-home"
            custom_proj = base / "custom-proj"
            custom_proj.mkdir()
            init_res = run_cli(custom_home, ["init", "--path", str(custom_proj)])
            self.assertEqual(init_res.returncode, 0, init_res.stderr)

            old_env = os.environ.pop("OWLOG_HOME", None)
            try:
                p_custom = _call(srv, 7, "project.enroll.preview", {"project_path": str(custom_proj)})["result"]
                self.assertEqual(p_custom["status"], "custom_home_bound")
                self.assertEqual(p_custom["recommended_action"], "reconnect")
                self.assertEqual(p_custom["custom_home"], str(custom_home.resolve()))

                # If custom memory home disappears, preview blocks rather than silently overwriting!
                import shutil

                shutil.rmtree(custom_home)
                p_missing = _call(srv, 8, "project.enroll.preview", {"project_path": str(custom_proj)})["result"]
                self.assertEqual(p_missing["status"], "custom_home_unavailable")
                self.assertFalse(p_missing["can_apply"])
            finally:
                if old_env is not None:
                    os.environ["OWLOG_HOME"] = old_env

    def test_stale_preview_tampering_symlink_traversal_and_overlap_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            base = Path(raw)
            home = base / "home"
            proj = base / "proj"
            proj.mkdir()
            srv = rpc.RpcServer(allow_writes=True)

            # Preview clean folder, then mutate filesystem (.owlog/project.json) before apply -> stale preview!
            prev = _call(srv, 1, "project.enroll.preview", {"project_path": str(proj), "home": str(home)})["result"]
            (proj / ".owlog").mkdir()
            (proj / ".owlog" / "project.json").write_text(
                json.dumps({"schema_version": 1, "project_id": "path-deadbeefcafebabe"}),
                encoding="utf-8",
            )
            stale = _call(
                srv,
                2,
                "project.enroll.apply",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "expected_preview_digest": prev["preview_digest"],
                },
            )
            self.assertIn("error", stale)
            self.assertEqual(stale["error"]["code"], rpc.ERR_STALE_PREVIEW)
            # Orphaned pointer was preserved untouched!
            self.assertIn("path-deadbeefcafebabe", (proj / ".owlog" / "project.json").read_text(encoding="utf-8"))

            # Orphaned pointer preview blocks apply
            prev_orph = _call(srv, 3, "project.enroll.preview", {"project_path": str(proj), "home": str(home)})["result"]
            self.assertEqual(prev_orph["status"], "pointer_orphaned")
            self.assertFalse(prev_orph["can_apply"])

            # Invalid digest format rejected
            bad_dig = _call(
                srv,
                4,
                "project.enroll.apply",
                {"project_path": str(proj), "home": str(home), "expected_preview_digest": "not-a-sha256"},
            )
            self.assertEqual(bad_dig["error"]["code"], rpc.ERR_INVALID_PARAMS)

            # Path traversal rejected
            trav = _call(srv, 5, "project.enroll.preview", {"project_path": f"{base}/../etc", "home": str(home)})
            self.assertIn("error", trav)

            # Filesystem root rejected
            root_path = str(Path(base.anchor))
            root_err = _call(srv, 6, "project.enroll.preview", {"project_path": root_path, "home": str(home)})
            self.assertIn("error", root_err)

            # Symlinked project dir rejected
            real_dir = base / "real-dir"
            real_dir.mkdir()
            link_dir = base / "link-dir"
            make_file_symlink_or_skip(self, link_dir, real_dir)
            sym_err = _call(srv, 7, "project.enroll.preview", {"project_path": str(link_dir), "home": str(home)})
            self.assertIn("error", sym_err)

            # Overlapping home inside project rejected
            overlap_err = _call(
                srv,
                8,
                "project.enroll.preview",
                {"project_path": str(real_dir), "home": str(real_dir / "nested-home")},
            )
            self.assertIn("error", overlap_err)


if __name__ == "__main__":
    unittest.main()
