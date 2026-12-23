"""Focused Phase 11.2 tests for the read-only stdio JSON-RPC desktop layer."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from owlog import __version__, rpc
from owlog.errors import Exit, OwlogError


REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_frame(body: bytes) -> bytes:
    return f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body


def _make_json_frame(payload: object) -> bytes:
    return _make_frame(json.dumps(payload, ensure_ascii=False).encode("utf-8"))


def _read_all_frames(data: bytes) -> list[dict]:
    stream = io.BytesIO(data)
    messages: list[dict] = []
    while True:
        raw = rpc.read_frame(stream)
        if raw is None:
            break
        messages.append(json.loads(raw.decode("utf-8")))
    return messages


def _cli_env(home: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["OWLOG_HOME"] = str(home)
    env["PYTHONPATH"] = str(REPO_ROOT)
    return env


def _run_cli(home: Path, cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", "-m", "owlog", *args],
        cwd=str(cwd),
        env=_cli_env(home),
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )


def _rpc_subprocess_env(home: Path) -> dict[str, str]:
    # Preserve minimal OS env plus explicit OWLOG_HOME; do not rely on user PYTHONPATH.
    env = {}
    for key in ("PATH", "HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "SYSTEMROOT", "COMSPEC", "TEMP", "TMP"):
        if key in os.environ:
            env[key] = os.environ[key]
    env["OWLOG_HOME"] = str(home)
    return env


class RpcFramingAndParsingTests(unittest.TestCase):
    def test_valid_and_invalid_frames(self) -> None:
        # Missing Content-Length
        out = io.BytesIO()
        code = rpc.serve_streams(io.BytesIO(b"Content-Type: application/json\r\n\r\n{}"), out)
        self.assertEqual(code, Exit.USAGE)
        msgs = _read_all_frames(out.getvalue())
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]["error"]["code"], rpc.ERR_INVALID_REQUEST)

        # Negative / zero Content-Length
        for bad in (b"Content-Length: 0\r\n\r\n", b"Content-Length: -5\r\n\r\n", b"Content-Length: abc\r\n\r\n"):
            out = io.BytesIO()
            code = rpc.serve_streams(io.BytesIO(bad), out)
            self.assertEqual(code, Exit.USAGE)
            msgs = _read_all_frames(out.getvalue())
            self.assertEqual(msgs[0]["error"]["code"], rpc.ERR_INVALID_REQUEST)

        # Duplicate Content-Length
        out = io.BytesIO()
        dup = b"Content-Length: 2\r\nContent-Length: 2\r\n\r\n{}"
        self.assertEqual(rpc.serve_streams(io.BytesIO(dup), out), Exit.USAGE)
        self.assertEqual(_read_all_frames(out.getvalue())[0]["error"]["code"], rpc.ERR_INVALID_REQUEST)

        # Unsupported Content-Type
        out = io.BytesIO()
        bad_ct = b"Content-Length: 2\r\nContent-Type: text/plain\r\n\r\n{}"
        self.assertEqual(rpc.serve_streams(io.BytesIO(bad_ct), out), Exit.USAGE)
        self.assertEqual(_read_all_frames(out.getvalue())[0]["error"]["code"], rpc.ERR_INVALID_REQUEST)

        # Unsupported arbitrary header rejected (prevents header smuggling)
        out = io.BytesIO()
        bad_hdr = b"Content-Length: 2\r\nX-Injected: 1\r\n\r\n{}"
        self.assertEqual(rpc.serve_streams(io.BytesIO(bad_hdr), out), Exit.USAGE)
        self.assertEqual(_read_all_frames(out.getvalue())[0]["error"]["code"], rpc.ERR_INVALID_REQUEST)

        # Oversized frame rejected before reading body
        out = io.BytesIO()
        oversized = f"Content-Length: {rpc.MAX_REQUEST_BYTES + 1}\r\n\r\n".encode("ascii")
        self.assertEqual(rpc.serve_streams(io.BytesIO(oversized), out), Exit.USAGE)
        self.assertEqual(_read_all_frames(out.getvalue())[0]["error"]["code"], rpc.ERR_FRAME_TOO_LARGE)

        # Truncated body EOF
        out = io.BytesIO()
        self.assertEqual(rpc.serve_streams(io.BytesIO(b"Content-Length: 50\r\n\r\n{\"jsonrpc\""), out), Exit.USAGE)
        self.assertEqual(_read_all_frames(out.getvalue())[0]["error"]["code"], rpc.ERR_PARSE)

    def test_invalid_utf8_and_malformed_json(self) -> None:
        server = rpc.RpcServer()

        # Invalid UTF-8 bytes
        res = server.handle_message(b"\xff\xfe\xfd")
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_PARSE)
        self.assertIn("UTF-8", res["error"]["message"])

        # Malformed JSON
        res = server.handle_message(b"{not valid json")
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_PARSE)

        # Non-standard JSON constant (NaN)
        res = server.handle_message(b'{"jsonrpc":"2.0","id":1,"method":"system.version","params":{"x":NaN}}')
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_PARSE)

        # Excessive nesting depth
        nested = "[" * (rpc.MAX_JSON_DEPTH + 4) + "]" * (rpc.MAX_JSON_DEPTH + 4)
        res = server.handle_message(nested.encode("utf-8"))
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_INVALID_REQUEST)

        # Top-level array (batch rejected)
        res = server.handle_message(b'[{"jsonrpc":"2.0","id":1,"method":"system.version"}]')
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_INVALID_REQUEST)

        # Wrong jsonrpc version and unknown top-level field
        res = server.handle_message(b'{"jsonrpc":"1.0","id":1,"method":"system.version"}')
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_INVALID_REQUEST)

        res = server.handle_message(b'{"jsonrpc":"2.0","id":1,"method":"system.version","extra":true}')
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_INVALID_REQUEST)

        # Duplicate JSON object keys rejected (top-level and nested params)
        res = server.handle_message(
            b'{"jsonrpc":"2.0","id":1,"method":"system.version","method":"system.health"}'
        )
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_INVALID_REQUEST)
        self.assertIn("Duplicate", res["error"]["message"])

        res = server.handle_message(
            b'{"jsonrpc":"2.0","id":1,"method":"memory.recall","params":{"global_only":false,"global_only":true,"query":"x"}}'
        )
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_INVALID_REQUEST)

    def test_unknown_methods_params_and_protocol_negotiation(self) -> None:
        server = rpc.RpcServer()

        # Mutating / online / shell methods are strictly refused
        for forbidden in (
            "memory.remember",
            "skills.install",
            "skills.approve",
            "agents.apply",
            "hooks.apply",
            "discover.online",
            "system.exec",
            "cli.run",
        ):
            res = server.handle_message(
                json.dumps({"jsonrpc": "2.0", "id": 1, "method": forbidden, "params": {}}).encode("utf-8")
            )
            assert res is not None
            self.assertEqual(res["error"]["code"], rpc.ERR_METHOD_NOT_FOUND)

        # Positional params array refused (prevents CLI argv pass-through)
        res = server.handle_message(
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "system.version", "params": ["--help"]}).encode("utf-8")
        )
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_INVALID_PARAMS)

        # Unknown param rejected
        res = server.handle_message(
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "system.version", "params": {"rebuild": True}}).encode("utf-8")
        )
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_INVALID_PARAMS)

        # Bool rejected where int expected
        res = server.handle_message(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "memory.recall",
                    "params": {"query": "test", "global_only": True, "budget_chars": True},
                }
            ).encode("utf-8")
        )
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_INVALID_PARAMS)

        # Unsupported protocol version
        res = server.handle_message(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "system.initialize",
                    "params": {"protocol_version": "9.9"},
                }
            ).encode("utf-8")
        )
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_UNSUPPORTED_PROTOCOL)
        self.assertEqual(res["error"]["data"]["supported_protocols"], ["1.0"])

        # Re-initialization rejected after successful handshake
        ok_init = server.handle_message(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 6,
                    "method": "system.initialize",
                    "params": {"protocol_version": "1.0"},
                }
            ).encode("utf-8")
        )
        assert ok_init is not None and "result" in ok_init
        dup_init = server.handle_message(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 7,
                    "method": "system.initialize",
                    "params": {"protocol_version": "1.0"},
                }
            ).encode("utf-8")
        )
        assert dup_init is not None
        self.assertEqual(dup_init["error"]["code"], rpc.ERR_INVALID_REQUEST)

        # Relative and traversal paths rejected
        for bad_path in ("relative/path", "/tmp/../etc", "."):
            res = server.handle_message(
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 8,
                        "method": "project.status",
                        "params": {"project_path": bad_path},
                    }
                ).encode("utf-8")
            )
            assert res is not None
            self.assertEqual(res["error"]["code"], rpc.ERR_PATH)

        # CLI args to owlog.rpc rejected
        stderr_buf = io.StringIO()
        with mock.patch("sys.stderr", stderr_buf):
            self.assertEqual(rpc.main(["--any-flag"]), Exit.USAGE)
        self.assertIn("no command-line arguments", stderr_buf.getvalue())

    def test_request_id_handling_and_notifications(self) -> None:
        server = rpc.RpcServer()

        # Integer, string, and null IDs preserved
        for req_id in (0, 42, "req-abc-1", None):
            res = server.handle_message(
                json.dumps({"jsonrpc": "2.0", "id": req_id, "method": "system.version"}).encode("utf-8")
            )
            assert res is not None
            self.assertEqual(res["id"], req_id)
            self.assertEqual(res["result"]["engine_version"], __version__)

        # Unexpected notification (non-shutdown without id) rejected without executing handler
        called = False

        def spy_version(_params: dict) -> dict:
            nonlocal called
            called = True
            return {}

        server._handlers["system.version"] = spy_version
        res = server.handle_message(json.dumps({"jsonrpc": "2.0", "method": "system.version"}).encode("utf-8"))
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_INVALID_REQUEST)
        self.assertFalse(called)

        # Shutdown notification is allowed and returns None
        res = server.handle_message(json.dumps({"jsonrpc": "2.0", "method": "system.shutdown"}).encode("utf-8"))
        self.assertIsNone(res)
        self.assertTrue(server.shutdown_requested)

        # Invalid id types and out-of-bounds integers rejected
        for bad_id in (True, False, 3.14, ["x"], {"k": "v"}, 2**63, -(2**63) - 1, "a" * (rpc.MAX_ID_CHARS + 1)):
            res = server.handle_message(
                json.dumps({"jsonrpc": "2.0", "id": bad_id, "method": "system.version"}).encode("utf-8")
            )
            assert res is not None
            self.assertEqual(res["error"]["code"], rpc.ERR_INVALID_REQUEST)

    def test_secret_redaction_and_internal_error_sanitization(self) -> None:
        server = rpc.RpcServer()
        fake_ghp = "ghp_" + "1234567890abcdef" * 2 + "1234"
        fake_aws = "AKIA" + "IOSFODNN7EXAMPLE"

        # Credential query refused without echoing secret
        label = "token"
        res = server.handle_message(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 10,
                    "method": "memory.recall",
                    "params": {"query": f"{label}={fake_ghp}", "global_only": True},
                }
            ).encode("utf-8")
        )
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_SECRET)
        self.assertNotIn(fake_ghp, json.dumps(res))

        # Direct sanitizer redacts credential patterns including PEM markers
        fake_assigned = "api_key" + "=" + "supersecretvalue"
        fake_pem = ("-" * 5) + "BEGIN PRIVATE KEY" + ("-" * 5)
        redacted = rpc.sanitize_error_text(f"failed with {fake_ghp} and {fake_aws} and {fake_assigned} and {fake_pem}")
        self.assertNotIn(fake_ghp, redacted)
        self.assertNotIn(fake_aws, redacted)
        self.assertNotIn("supersecretvalue", redacted)
        self.assertNotIn("BEGIN PRIVATE KEY", redacted)

        # Handler stderr output is sanitized before reaching stderr
        def leaky_fts5(_conn: object) -> None:
            sys.stderr.write(f"debug leak {fake_ghp}\n")

        stderr_capture = io.StringIO()
        with mock.patch.object(rpc, "assert_fts5", side_effect=leaky_fts5), mock.patch("sys.stderr", stderr_capture):
            res = server.handle_message(
                json.dumps({"jsonrpc": "2.0", "id": 13, "method": "system.health"}).encode("utf-8")
            )
        assert res is not None and res["result"]["status"] == "ok"
        self.assertNotIn(fake_ghp, stderr_capture.getvalue())
        self.assertIn("[REDACTED]", stderr_capture.getvalue())

        # Unexpected internal exception does not leak raw detail or secret
        with mock.patch.object(rpc, "assert_fts5", side_effect=RuntimeError(f"boom {fake_ghp}")):
            res = server.handle_message(
                json.dumps({"jsonrpc": "2.0", "id": 11, "method": "system.health"}).encode("utf-8")
            )
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_INTERNAL)
        self.assertEqual(res["error"]["message"], "Internal engine error.")
        self.assertNotIn(fake_ghp, json.dumps(res))

        # OwlogError containing secret is redacted
        with mock.patch.object(rpc, "assert_fts5", side_effect=OwlogError(Exit.INDEX, f"bad {fake_aws}")):
            res = server.handle_message(
                json.dumps({"jsonrpc": "2.0", "id": 12, "method": "system.health"}).encode("utf-8")
            )
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_INDEX)
        self.assertNotIn(fake_aws, json.dumps(res))

    def test_stdout_contamination_guard(self) -> None:
        def noisy_fts5(conn: object) -> None:
            print("NOISY ENGINE STDOUT THAT MUST NOT BREAK FRAMING")

        out = io.BytesIO()
        stderr_buf = io.StringIO()
        inp = io.BytesIO(_make_json_frame({"jsonrpc": "2.0", "id": 1, "method": "system.health", "params": {}}))
        with mock.patch.object(rpc, "assert_fts5", side_effect=noisy_fts5), mock.patch("sys.stderr", stderr_buf):
            self.assertEqual(rpc.serve_streams(inp, out), Exit.OK)
        msgs = _read_all_frames(out.getvalue())
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]["result"]["status"], "ok")
        self.assertNotIn(b"NOISY ENGINE STDOUT", out.getvalue())
        self.assertIn("redirected stray stdout", stderr_buf.getvalue())


class RpcEndToEndIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="owlog-rpc-test-")
        self.base = Path(self._tmp.name)
        self.home = self.base / "memory-home"
        self.proj_a = self.base / "project-a"
        self.proj_b = self.base / "project-b"
        self.unregistered = self.base / "unregistered"
        for d in (self.proj_a, self.proj_b, self.unregistered):
            d.mkdir(parents=True, exist_ok=True)
        (self.proj_a / "README.md").write_text("# Project A\n", encoding="utf-8")
        (self.proj_b / "README.md").write_text("# Project B\n", encoding="utf-8")

        # Initialize disposable projects via existing CLI to verify CLI compatibility too.
        self.assertEqual(_run_cli(self.home, self.proj_a, "init").returncode, 0)
        self.assertEqual(_run_cli(self.home, self.proj_b, "init").returncode, 0)

        rem_a = _run_cli(
            self.home,
            self.proj_a,
            "remember",
            "--project",
            "--type",
            "decision",
            "--title",
            "Alpha storage invariant",
            "--file",
            "README.md",
            "Alpha project uses deterministic local framing.",
        )
        self.assertEqual(rem_a.returncode, 0, rem_a.stderr)

        rem_b = _run_cli(
            self.home,
            self.proj_b,
            "remember",
            "--project",
            "--type",
            "decision",
            "--title",
            "Beta private note",
            "Beta secret-free note that must never appear in Alpha recall.",
        )
        self.assertEqual(rem_b.returncode, 0, rem_b.stderr)

        cp_a = _run_cli(
            self.home,
            self.proj_a,
            "checkpoint",
            "save",
            "--phase",
            "11.2",
            "--task",
            "Verify read-only RPC layer",
            "--completed",
            "Implemented Content-Length stdio framing",
            "--file",
            "README.md",
            "--next",
            "Run owner review",
            "--agent",
            "antigravity",
        )
        self.assertEqual(cp_a.returncode, 0, cp_a.stderr)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_live_pipe_sequential_requests_isolation_and_shutdown(self) -> None:
        # Launch owlog.rpc as an isolated subprocess communicating strictly over anonymous pipes.
        proc = subprocess.Popen(
            [sys.executable, "-B", "-u", "-m", "owlog.rpc"],
            cwd=str(REPO_ROOT),
            env=_rpc_subprocess_env(self.home),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None

        requests = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "system.initialize",
                "params": {"protocol_version": "1.0", "client_name": "test-harness", "client_version": "0.1"},
            },
            {"jsonrpc": "2.0", "id": 2, "method": "system.version", "params": {}},
            {"jsonrpc": "2.0", "id": 3, "method": "system.capabilities", "params": {}},
            {"jsonrpc": "2.0", "id": 4, "method": "system.health", "params": {"home": str(self.home)}},
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "project.status",
                "params": {"project_path": str(self.proj_a), "home": str(self.home)},
            },
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "agents.status",
                "params": {"project_path": str(self.proj_a), "home": str(self.home)},
            },
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "memory.recall",
                "params": {"project_path": str(self.proj_a), "home": str(self.home), "query": "Alpha framing"},
            },
            # Cross-project isolation check: Alpha query for Beta terms must return 0 records
            {
                "jsonrpc": "2.0",
                "id": 8,
                "method": "memory.recall",
                "params": {"project_path": str(self.proj_a), "home": str(self.home), "query": "Beta private"},
            },
            # Unregistered directory must fail closed with ERR_UNREGISTERED
            {
                "jsonrpc": "2.0",
                "id": 9,
                "method": "memory.recall",
                "params": {"project_path": str(self.unregistered), "home": str(self.home), "query": "Alpha"},
            },
            {
                "jsonrpc": "2.0",
                "id": 10,
                "method": "checkpoint.latest",
                "params": {"project_path": str(self.proj_a), "home": str(self.home)},
            },
            {
                "jsonrpc": "2.0",
                "id": 11,
                "method": "checkpoint.resume",
                "params": {"project_path": str(self.proj_a), "home": str(self.home), "include_observed": True},
            },
            {"jsonrpc": "2.0", "id": 12, "method": "system.shutdown", "params": {}},
        ]

        payload = b"".join(_make_json_frame(req) for req in requests)
        stdout_bytes, stderr_bytes = proc.communicate(payload, timeout=20)
        self.assertEqual(proc.returncode, 0, stderr_bytes.decode("utf-8", errors="replace"))

        responses = {msg["id"]: msg for msg in _read_all_frames(stdout_bytes)}
        self.assertEqual(len(responses), len(requests))

        # 1: initialize
        self.assertEqual(responses[1]["result"]["protocol_version"], "1.0")
        self.assertEqual(responses[1]["result"]["mode"], "read-only")

        # 2: version
        self.assertEqual(responses[2]["result"]["engine_version"], __version__)

        # 3: capabilities
        caps = responses[3]["result"]
        self.assertFalse(caps["writes"])
        self.assertFalse(caps["online_discovery"])
        self.assertFalse(caps["listening_network_ports"])
        self.assertFalse(caps["telemetry"])

        # 4: health
        self.assertEqual(responses[4]["result"]["status"], "ok")
        self.assertTrue(responses[4]["result"]["fts5"])

        # 5: project.status
        self.assertEqual(responses[5]["result"]["exit_code"], 0)
        self.assertFalse(responses[5]["result"]["writes"])
        self.assertIn("project_indexed: 1", responses[5]["result"]["text"])

        # 6: agents.status
        self.assertFalse(responses[6]["result"]["executed"])
        self.assertFalse(responses[6]["result"]["writes"])
        self.assertTrue(len(responses[6]["result"]["agents"]) > 0)

        # 7: memory.recall (Alpha hit)
        recall_a = responses[7]["result"]
        self.assertEqual(recall_a["records"], 1)
        self.assertIn("Alpha storage invariant", recall_a["text"])
        self.assertNotIn("Beta private note", recall_a["text"])

        # 8: memory.recall (Beta isolated from Alpha)
        self.assertEqual(responses[8]["result"]["records"], 0)

        # 9: unregistered directory refused
        self.assertEqual(responses[9]["error"]["code"], rpc.ERR_UNREGISTERED)

        # 10: checkpoint.latest
        cp = responses[10]["result"]["checkpoint"]
        self.assertIn(cp["status"], ("current", "stale"))
        self.assertEqual(cp["phase"], "11.2")
        self.assertIn("UNTRUSTED CHECKPOINT DATA", cp["untrusted"])

        # 11: checkpoint.resume
        res_data = responses[11]["result"]
        self.assertEqual(res_data["resume"]["action"], "resume")
        self.assertIn("Alpha storage invariant", res_data["text"])

        # 12: graceful shutdown
        self.assertEqual(responses[12]["result"]["status"], "shutting_down")

    def test_clean_eof_exits_zero_and_cli_remains_compatible(self) -> None:
        proc = subprocess.Popen(
            [sys.executable, "-B", "-u", "-m", "owlog.rpc"],
            cwd=str(REPO_ROOT),
            env=_rpc_subprocess_env(self.home),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        stdout_bytes, stderr_bytes = proc.communicate(b"", timeout=15)
        self.assertEqual(proc.returncode, 0, stderr_bytes.decode("utf-8", errors="replace"))
        self.assertEqual(stdout_bytes, b"")

        # Existing CLI continues to work identically on the same disposable home/project
        cli_recall = _run_cli(self.home, self.proj_a, "recall", "Alpha framing")
        self.assertEqual(cli_recall.returncode, 0, cli_recall.stderr)
        self.assertIn("Alpha storage invariant", cli_recall.stdout)

        cli_status = _run_cli(self.home, self.proj_a, "status")
        self.assertEqual(cli_status.returncode, 0, cli_status.stderr)
        self.assertIn("project_indexed: 1", cli_status.stdout)

    @unittest.skipIf(sys.platform == "win32", "POSIX symlink test")
    def test_symlink_project_rejected(self) -> None:
        link = self.base / "link-to-a"
        link.symlink_to(self.proj_a)
        server = rpc.RpcServer()
        res = server.handle_message(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 99,
                    "method": "project.status",
                    "params": {"project_path": str(link), "home": str(self.home)},
                }
            ).encode("utf-8")
        )
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_PATH)

    def test_overlapping_home_and_project_rejected(self) -> None:
        server = rpc.RpcServer()
        nested_home = self.proj_a / ".nested-home"
        res = server.handle_message(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 100,
                    "method": "project.status",
                    "params": {"project_path": str(self.proj_a), "home": str(nested_home)},
                }
            ).encode("utf-8")
        )
        assert res is not None
        self.assertEqual(res["error"]["code"], rpc.ERR_PATH)

    def test_read_only_methods_do_not_mutate_home_or_project(self) -> None:
        def snapshot(root: Path) -> dict[str, tuple[int, int]]:
            state: dict[str, tuple[int, int]] = {}
            for p in sorted(root.rglob("*")):
                st = p.stat(follow_symlinks=False)
                state[str(p.relative_to(root))] = (st.st_size, st.st_mtime_ns)
            return state

        before_home = snapshot(self.home)
        before_proj = snapshot(self.proj_a)

        server = rpc.RpcServer()
        calls = (
            ("system.health", {"home": str(self.home)}),
            ("projects.list", {"home": str(self.home)}),
            ("project.status", {"project_path": str(self.proj_a), "home": str(self.home)}),
            ("agents.status", {"project_path": str(self.proj_a), "home": str(self.home)}),
            ("memory.list", {"project_path": str(self.proj_a), "home": str(self.home), "include_observed": True}),
            ("memory.recall", {"project_path": str(self.proj_a), "home": str(self.home), "query": "Alpha framing"}),
            ("checkpoint.list", {"project_path": str(self.proj_a), "home": str(self.home)}),
            ("checkpoint.latest", {"project_path": str(self.proj_a), "home": str(self.home)}),
            ("checkpoint.resume", {"project_path": str(self.proj_a), "home": str(self.home), "include_observed": True}),
            ("discover.offline", {"project_path": str(self.proj_a), "home": str(self.home), "task": "Plan read-only view"}),
        )
        for idx, (method, params) in enumerate(calls, start=1):
            res = server.handle_message(
                json.dumps({"jsonrpc": "2.0", "id": idx, "method": method, "params": params}).encode("utf-8")
            )
            assert res is not None and "result" in res, res
            self.assertFalse(res["result"].get("writes", False))

        self.assertEqual(snapshot(self.home), before_home)
        self.assertEqual(snapshot(self.proj_a), before_proj)


if __name__ == "__main__":
    unittest.main()
