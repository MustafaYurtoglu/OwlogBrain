"""Phase 11.5.2 focused tests for desktop memory and checkpoint RPC workflows.

Covers:
- Read-only RPC compatibility (write methods disabled by default)
- Project and explicit global memory creation & scope isolation
- Supersede version history preservation (confirmed and explicit observation confirmation)
- Secret / credential rejection on memory and checkpoint previews
- SQLite FTS5, Markdown, audit log, and CLI compatibility
- Checkpoint preview/save, history list, historical detail inspection, and targeted host resume
- Stale preview rejection on filesystem or checkpoint drift
- Concurrent mutation serialization safety
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from owlog import rpc
from tests.helpers import run_cli


def _call(server: rpc.RpcServer, req_id: int, method: str, params: dict) -> dict:
    raw = json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}).encode("utf-8")
    resp = server.handle_message(raw)
    assert resp is not None
    return resp


def _setup_disposable_project(base: Path) -> tuple[Path, Path]:
    home = base / "home"
    proj = base / "repo"
    proj.mkdir()
    (proj / ".gitignore").write_text(".owlog/\n", encoding="utf-8", newline="\n")
    (proj / "src").mkdir()
    (proj / "src" / "retry.py").write_text("MAX_RETRIES = 4\n", encoding="utf-8", newline="\n")
    subprocess.run(["git", "-C", str(proj), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(proj), "config", "core.autocrlf", "false"], check=True)
    subprocess.run(["git", "-C", str(proj), "config", "user.name", "Test"], check=True)
    subprocess.run(["git", "-C", str(proj), "config", "user.email", "test@example.invalid"], check=True)
    subprocess.run(["git", "-C", str(proj), "add", ".gitignore", "src/retry.py"], check=True)
    subprocess.run(["git", "-C", str(proj), "commit", "-q", "-m", "init"], check=True)
    res = run_cli(home, ["init", "--path", str(proj)])
    assert res.returncode == 0, res.stderr
    return home, proj


class DesktopMemoryCheckpointRpcTests(unittest.TestCase):
    def test_readonly_server_blocks_memory_and_checkpoint_writes(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home, proj = _setup_disposable_project(Path(raw))
            ro = rpc.RpcServer()

            prev_m = _call(
                ro,
                1,
                "memory.save.preview",
                {
                    "scope": "project",
                    "project_path": str(proj),
                    "home": str(home),
                    "type": "decision",
                    "title": "Retry limit",
                    "body": "Stop after 4 attempts.",
                },
            )["result"]
            self.assertFalse(prev_m["writes"])

            denied_m = _call(
                ro,
                2,
                "memory.save.apply",
                {
                    "scope": "project",
                    "project_path": str(proj),
                    "home": str(home),
                    "type": "decision",
                    "title": "Retry limit",
                    "body": "Stop after 4 attempts.",
                    "expected_preview_digest": prev_m["preview_digest"],
                },
            )
            self.assertEqual(denied_m["error"]["code"], rpc.ERR_METHOD_NOT_FOUND)

            prev_cp = _call(
                ro,
                3,
                "checkpoint.save.preview",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "phase": "11.5.2",
                    "task": "Verify read-only mode",
                },
            )["result"]
            self.assertFalse(prev_cp["writes"])
            self.assertFalse(prev_cp["tests_executed"])

            denied_cp = _call(
                ro,
                4,
                "checkpoint.save.apply",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "phase": "11.5.2",
                    "task": "Verify read-only mode",
                    "expected_preview_digest": prev_cp["preview_digest"],
                },
            )
            self.assertEqual(denied_cp["error"]["code"], rpc.ERR_METHOD_NOT_FOUND)

    def test_memory_create_global_separation_supersede_secret_and_stale_preview(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home, proj = _setup_disposable_project(Path(raw))
            srv = rpc.RpcServer(allow_writes=True)

            # 1. Create project memory with tags and verified file reference
            p1 = _call(
                srv,
                1,
                "memory.save.preview",
                {
                    "scope": "project",
                    "project_path": str(proj),
                    "home": str(home),
                    "type": "decision",
                    "title": "Retry ceiling",
                    "body": "Stop exponential backoff after 4 attempts.",
                    "tags": ["retry", "network"],
                    "files": ["src/retry.py"],
                },
            )["result"]
            self.assertEqual(p1["trust"], "confirmed")
            self.assertEqual(p1["files"], ["src/retry.py"])

            s1 = _call(
                srv,
                2,
                "memory.save.apply",
                {
                    "scope": "project",
                    "project_path": str(proj),
                    "home": str(home),
                    "type": "decision",
                    "title": "Retry ceiling",
                    "body": "Stop exponential backoff after 4 attempts.",
                    "tags": ["retry", "network"],
                    "files": ["src/retry.py"],
                    "expected_preview_digest": p1["preview_digest"],
                },
            )["result"]
            self.assertEqual(s1["status"], "created")
            first_id = s1["record_id"]

            # Verify FTS5 recall and CLI compatibility immediately
            recalled = _call(
                srv,
                3,
                "memory.recall",
                {"project_path": str(proj), "home": str(home), "query": "exponential backoff"},
            )["result"]
            self.assertIn(first_id, recalled["included_ids"])
            cli_status = run_cli(home, ["status", "--path", str(proj)])
            self.assertEqual(cli_status.returncode, 0, cli_status.stderr)
            self.assertIn("project_indexed: 1", cli_status.stdout)

            # 2. Create explicit global memory (rejects project file refs; stays isolated from project-only recall)
            bad_global = _call(
                srv,
                4,
                "memory.save.preview",
                {
                    "scope": "global",
                    "home": str(home),
                    "type": "preference",
                    "title": "Global style",
                    "body": "Prefer concise commit messages.",
                    "files": ["src/retry.py"],
                },
            )
            self.assertIn("error", bad_global)

            p_glob = _call(
                srv,
                5,
                "memory.save.preview",
                {
                    "scope": "global",
                    "home": str(home),
                    "type": "preference",
                    "title": "Global style",
                    "body": "Prefer concise commit messages across workspaces.",
                    "tags": ["style"],
                },
            )["result"]
            s_glob = _call(
                srv,
                6,
                "memory.save.apply",
                {
                    "scope": "global",
                    "home": str(home),
                    "type": "preference",
                    "title": "Global style",
                    "body": "Prefer concise commit messages across workspaces.",
                    "tags": ["style"],
                    "expected_preview_digest": p_glob["preview_digest"],
                },
            )["result"]
            self.assertEqual(s_glob["scope"], "global")
            proj_only = _call(
                srv,
                7,
                "memory.recall",
                {"project_path": str(proj), "home": str(home), "query": "concise commit"},
            )["result"]
            self.assertNotIn(s_glob["record_id"], proj_only["included_ids"])

            # 3. Secret / credential refusal before any write
            fake_tok = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
            sec = _call(
                srv,
                8,
                "memory.save.preview",
                {
                    "scope": "project",
                    "project_path": str(proj),
                    "home": str(home),
                    "type": "fact",
                    "title": "Credential test",
                    "body": f"Do not store {fake_tok}",
                },
            )
            self.assertEqual(sec["error"]["code"], rpc.ERR_SECRET)

            # 4. Supersede existing confirmed note + verify stale preview if modified first
            p_upd = _call(
                srv,
                9,
                "memory.save.preview",
                {
                    "scope": "project",
                    "project_path": str(proj),
                    "home": str(home),
                    "type": "decision",
                    "title": "Retry ceiling v2",
                    "body": "Stop exponential backoff after 4 attempts and 180ms jitter cap.",
                    "tags": ["retry"],
                    "files": ["src/retry.py"],
                    "supersedes": first_id,
                },
            )["result"]
            self.assertEqual(p_upd["trust_transition"], "supersede_confirmed")
            s_upd = _call(
                srv,
                10,
                "memory.save.apply",
                {
                    "scope": "project",
                    "project_path": str(proj),
                    "home": str(home),
                    "type": "decision",
                    "title": "Retry ceiling v2",
                    "body": "Stop exponential backoff after 4 attempts and 180ms jitter cap.",
                    "tags": ["retry"],
                    "files": ["src/retry.py"],
                    "supersedes": first_id,
                    "expected_preview_digest": p_upd["preview_digest"],
                },
            )["result"]
            self.assertEqual(s_upd["status"], "superseded")
            self.assertEqual(s_upd["superseded_id"], first_id)

            # Previous version preserved in memory.list(include_superseded=True)
            listed = _call(
                srv,
                11,
                "memory.list",
                {"project_path": str(proj), "home": str(home), "include_superseded": True},
            )["result"]
            active_ids = [r["id"] for r in listed["records"]]
            sup_ids = [r["id"] for r in listed["superseded_records"]]
            self.assertIn(s_upd["record_id"], active_ids)
            self.assertNotIn(first_id, active_ids)
            self.assertIn(first_id, sup_ids)

            # 5. Agent observation cannot be silently promoted; preview explicitly flags confirmation
            obs = run_cli(
                home,
                [
                    "remember",
                    "--project",
                    "--path",
                    str(proj),
                    "--source",
                    "agent",
                    "--type",
                    "fact",
                    "--title",
                    "Observed timing",
                    "Observed 180ms ceiling in retry.py.",
                ],
            )
            self.assertEqual(obs.returncode, 0, obs.stderr)
            obs_id = obs.stdout.strip().splitlines()[-1]
            p_obs = _call(
                srv,
                12,
                "memory.save.preview",
                {
                    "scope": "project",
                    "project_path": str(proj),
                    "home": str(home),
                    "type": "fact",
                    "title": "Confirmed timing",
                    "body": "Verified 180ms ceiling in retry.py.",
                    "supersedes": obs_id,
                },
            )["result"]
            self.assertEqual(p_obs["trust_transition"], "explicit_user_confirmation")
            self.assertEqual(p_obs["supersedes_target"]["trust"], "observed")

            # Mutating the superseded file between preview and apply causes ERR_STALE_PREVIEW
            obs_file = home / "projects" / s1["project_id"] / "memory" / f"{obs_id}.md"
            obs_file.write_text(obs_file.read_text(encoding="utf-8") + "\n<!-- drift -->\n", encoding="utf-8")
            stale_res = _call(
                srv,
                13,
                "memory.save.apply",
                {
                    "scope": "project",
                    "project_path": str(proj),
                    "home": str(home),
                    "type": "fact",
                    "title": "Confirmed timing",
                    "body": "Verified 180ms ceiling in retry.py.",
                    "supersedes": obs_id,
                    "expected_preview_digest": p_obs["preview_digest"],
                },
            )
            self.assertEqual(stale_res["error"]["code"], rpc.ERR_STALE_PREVIEW)

    def test_checkpoint_save_history_detail_handoff_stale_and_concurrency(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home, proj = _setup_disposable_project(Path(raw))
            srv = rpc.RpcServer(allow_writes=True)

            # 1. Preview & save first checkpoint
            cp1_prev = _call(
                srv,
                1,
                "checkpoint.save.preview",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "phase": "11.5.2",
                    "task": "Verify desktop checkpoint save",
                    "completed": ["Wired memory dialog"],
                    "incomplete": ["Verify history detail"],
                    "next_action": "Inspect saved history",
                    "files": ["src/retry.py"],
                    "test_results": ["unittest :: 4 passed"],
                },
            )["result"]
            self.assertFalse(cp1_prev["tests_executed"])
            self.assertEqual(cp1_prev["git"]["status"], "clean")

            cp1 = _call(
                srv,
                2,
                "checkpoint.save.apply",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "phase": "11.5.2",
                    "task": "Verify desktop checkpoint save",
                    "completed": ["Wired memory dialog"],
                    "incomplete": ["Verify history detail"],
                    "next_action": "Inspect saved history",
                    "files": ["src/retry.py"],
                    "test_results": ["unittest :: 4 passed"],
                    "expected_preview_digest": cp1_prev["preview_digest"],
                },
            )["result"]
            self.assertEqual(cp1["status"], "saved")
            self.assertFalse(cp1["tests_executed"])
            cp1_id = cp1["checkpoint_id"]

            # 2. Preview second checkpoint, then modify src/retry.py -> stale preview rejected!
            cp2_prev = _call(
                srv,
                3,
                "checkpoint.save.preview",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "phase": "11.5.2",
                    "task": "Second checkpoint",
                    "files": ["src/retry.py"],
                },
            )["result"]
            (proj / "src" / "retry.py").write_text("MAX_RETRIES = 5\n", encoding="utf-8")
            stale_cp = _call(
                srv,
                4,
                "checkpoint.save.apply",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "phase": "11.5.2",
                    "task": "Second checkpoint",
                    "files": ["src/retry.py"],
                    "expected_preview_digest": cp2_prev["preview_digest"],
                },
            )
            self.assertEqual(stale_cp["error"]["code"], rpc.ERR_STALE_PREVIEW)

            # 3. Re-preview & save second checkpoint, then inspect first checkpoint via checkpoint.get
            cp2_fresh = _call(
                srv,
                5,
                "checkpoint.save.preview",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "phase": "11.5.2",
                    "task": "Second checkpoint after edit",
                    "files": ["src/retry.py"],
                },
            )["result"]
            cp2 = _call(
                srv,
                6,
                "checkpoint.save.apply",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "phase": "11.5.2",
                    "task": "Second checkpoint after edit",
                    "files": ["src/retry.py"],
                    "expected_preview_digest": cp2_fresh["preview_digest"],
                },
            )["result"]
            self.assertNotEqual(cp2["checkpoint_id"], cp1_id)

            hist_detail = _call(
                srv,
                7,
                "checkpoint.get",
                {"project_path": str(proj), "home": str(home), "checkpoint_id": cp1_id},
            )["result"]
            self.assertFalse(hist_detail["is_current"])
            self.assertEqual(hist_detail["checkpoint"]["current_task"], "Verify desktop checkpoint save")

            # Targeted resume for Antigravity and Gemini CLI
            for host in ("antigravity", "gemini"):
                res_host = _call(
                    srv,
                    8,
                    "checkpoint.resume",
                    {
                        "project_path": str(proj),
                        "home": str(home),
                        "include_observed": True,
                        "recipient": host,
                    },
                )["result"]
                self.assertIn("Second checkpoint after edit", res_host["text"])

            # 4. Concurrent memory writes serialize cleanly through exclusive(home)
            errors: list[Exception] = []

            def worker(idx: int) -> None:
                try:
                    local_srv = rpc.RpcServer(allow_writes=True)
                    p = _call(
                        local_srv,
                        1,
                        "memory.save.preview",
                        {
                            "scope": "project",
                            "project_path": str(proj),
                            "home": str(home),
                            "type": "fact",
                            "title": f"Concurrent fact {idx}",
                            "body": f"Unique concurrent observation body #{idx}.",
                        },
                    )["result"]
                    r = _call(
                        local_srv,
                        2,
                        "memory.save.apply",
                        {
                            "scope": "project",
                            "project_path": str(proj),
                            "home": str(home),
                            "type": "fact",
                            "title": f"Concurrent fact {idx}",
                            "body": f"Unique concurrent observation body #{idx}.",
                            "expected_preview_digest": p["preview_digest"],
                        },
                    )
                    if "error" in r:
                        raise AssertionError(r["error"])
                except Exception as exc:
                    errors.append(exc)

            threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
            for th in threads:
                th.start()
            for th in threads:
                th.join(timeout=15)
            self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
