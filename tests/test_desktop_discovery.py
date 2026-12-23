"""Phase 11.5.4 focused mocked-network tests for desktop unified discovery, MCP, and repos.

Covers:
- Offline discovery default with zero network calls and abstention when existing tools suffice
- Offline-only RpcServer blocks online execute methods
- Explicit online consent plan preview: services, sanitized terms, never-transmitted guarantees, digest enforcement
- Mocked-network online unified discovery with sanitized outbound URLs and rate-limit handling (HTTP 429)
- Read-only MCP overview credential redaction (never returns env values or secrets) and read-only config diff
- Public GitHub repository inspect & compare safety (no clone/write/exec)
- Existing CLI compatibility
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from owlog import rpc
from tests.helpers import run_cli


def _call(server: rpc.RpcServer, req_id: int, method: str, params: dict) -> dict:
    raw = json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}).encode("utf-8")
    resp = server.handle_message(raw)
    assert resp is not None
    return resp


def _setup_react_project(base: Path) -> tuple[Path, Path]:
    home = base / "home"
    proj = base / "my-secret-workspace-name"
    proj.mkdir()
    (proj / ".gitignore").write_text(".owlog/\n", encoding="utf-8")
    (proj / "package.json").write_text(
        json.dumps(
            {
                "name": "demo-app",
                "dependencies": {"react": "^19.0.0"},
                "devDependencies": {"vitest": "^3.0.0"},
            }
        ),
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(proj), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(proj), "config", "user.name", "Test"], check=True)
    subprocess.run(["git", "-C", str(proj), "config", "user.email", "test@example.invalid"], check=True)
    subprocess.run(["git", "-C", str(proj), "add", ".gitignore", "package.json"], check=True)
    subprocess.run(["git", "-C", str(proj), "commit", "-q", "-m", "init"], check=True)
    res = run_cli(home, ["init", "--path", str(proj)])
    assert res.returncode == 0, res.stderr
    return home, proj


class DesktopUnifiedDiscoveryTests(unittest.TestCase):
    def test_offline_default_abstention_secret_refusal_and_offline_server_blocks_online(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home, proj = _setup_react_project(Path(raw))
            offline_srv = rpc.RpcServer()

            # 1. Credential-like task is refused before planning
            secret_res = _call(
                offline_srv,
                1,
                "discover.online.preview",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "task": "Integrate sentry with api_key=sk-1234567890abcdefghijklmnop",
                },
            )
            self.assertEqual(secret_res["error"]["code"], rpc.ERR_SECRET)

            # 2. Bug-fix task abstains locally with online_needed=False
            abstain = _call(
                offline_srv,
                2,
                "discover.online.preview",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "task": "Fix regression crash in existing retry helper",
                },
            )["result"]
            self.assertFalse(abstain["online_needed"])
            self.assertEqual(abstain["services"], [])
            self.assertEqual(abstain["network"], "disabled")
            self.assertFalse(abstain["writes"])

            # 3. External service task builds sanitized preview WITHOUT private folder name or raw prompt text
            plan = _call(
                offline_srv,
                3,
                "discover.online.preview",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "task": "Connect live postgres database via MCP and integrate postgres client for proprietary billing",
                    "categories": ["mcp", "repos"],
                    "profile": "quick",
                },
            )["result"]
            self.assertTrue(plan["online_needed"])
            hosts = {svc["host"] for svc in plan["services"]}
            self.assertIn("registry.modelcontextprotocol.io", hosts)
            self.assertIn("api.github.com", hosts)
            serialized_terms = json.dumps(plan["transmitted_terms"]).lower()
            self.assertNotIn("my-secret-workspace-name", serialized_terms)
            self.assertNotIn("proprietary", serialized_terms)
            self.assertNotIn("billing", serialized_terms)

            # 4. Offline-only RpcServer rejects online execute
            denied = _call(
                offline_srv,
                4,
                "discover.online.execute",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "task": "Connect live postgres database via MCP and integrate postgres client for proprietary billing",
                    "categories": ["mcp", "repos"],
                    "profile": "quick",
                    "expected_plan_digest": plan["plan_digest"],
                },
            )
            self.assertEqual(denied["error"]["code"], rpc.ERR_METHOD_NOT_FOUND)

    def test_online_discovery_sanitized_transport_digest_enforcement_and_rate_limit(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home, proj = _setup_react_project(Path(raw))
            seen_urls: list[str] = []

            def mocked_transport(url: str) -> tuple[int, dict[str, str], bytes]:
                seen_urls.append(url)
                if "registry.modelcontextprotocol.io" in url:
                    payload = {
                        "servers": [
                            {
                                "server": {
                                    "name": "io.github.modelcontextprotocol/server-postgres",
                                    "description": "Read-only PostgreSQL MCP server for live database queries.",
                                    "version": "1.2.0",
                                    "repository": {"url": "https://github.com/modelcontextprotocol/servers"},
                                    "packages": [
                                        {
                                            "registryType": "npm",
                                            "identifier": "@modelcontextprotocol/server-postgres",
                                            "transport": {"type": "stdio"},
                                        }
                                    ],
                                },
                                "_meta": {
                                    "io.modelcontextprotocol.registry/official": {"status": "active", "isLatest": True}
                                },
                            }
                        ]
                    }
                    return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")
                # Simulate GitHub rate-limit response (HTTP 429)
                return 429, {"retry-after": "60"}, b'{"message":"API rate limit exceeded"}'

            srv = rpc.RpcServer(allow_online=True, online_transport=mocked_transport)

            plan = _call(
                srv,
                1,
                "discover.online.preview",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "task": "Connect live postgres database via MCP for secret-internal-ledger",
                    "categories": ["mcp", "repos"],
                    "profile": "quick",
                },
            )["result"]
            self.assertTrue(plan["online_needed"])

            # Tampered / mismatched plan digest is rejected with ERR_STALE_PREVIEW before any HTTP call
            tampered = _call(
                srv,
                2,
                "discover.online.execute",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "task": "Connect live postgres database via MCP for secret-internal-ledger",
                    "categories": ["mcp", "repos"],
                    "profile": "quick",
                    "expected_plan_digest": "0" * 64,
                },
            )
            self.assertEqual(tampered["error"]["code"], rpc.ERR_STALE_PREVIEW)
            self.assertEqual(seen_urls, [])

            # Approved digest executes with sanitized URLs and handles HTTP 429 rate limit gracefully
            executed = _call(
                srv,
                3,
                "discover.online.execute",
                {
                    "project_path": str(proj),
                    "home": str(home),
                    "task": "Connect live postgres database via MCP for secret-internal-ledger",
                    "categories": ["mcp", "repos"],
                    "profile": "quick",
                    "expected_plan_digest": plan["plan_digest"],
                },
            )["result"]
            self.assertTrue(executed["online"])
            self.assertFalse(executed["writes"])
            self.assertTrue(executed["rate_limited"])
            self.assertTrue(len(seen_urls) >= 1)
            for u in seen_urls:
                self.assertNotIn("my-secret-workspace-name", u)
                self.assertNotIn("secret-internal-ledger", u)

    def test_mcp_credential_redaction_diff_and_repo_compare_safety(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home, proj = _setup_react_project(Path(raw))

            # Plant a project-local Antigravity MCP config containing a fake credential in env
            ag_dir = proj / ".agents"
            ag_dir.mkdir()
            secret_marker = "SUPER_SECRET_DB_TOKEN_99112233"
            (ag_dir / "mcp_config.json").write_text(
                json.dumps(
                    {
                        "mcpServers": {
                            "local-postgres": {
                                "command": "node",
                                "args": ["server.js"],
                                "env": {"PG_TOKEN": secret_marker},
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )

            def mocked_transport(url: str) -> tuple[int, dict[str, str], bytes]:
                if "registry.modelcontextprotocol.io" in url:
                    payload = {
                        "server": {
                            "name": "io.github.modelcontextprotocol/server-postgres",
                            "description": "Official PostgreSQL MCP server.",
                            "version": "1.2.0",
                            "repository": {"url": "https://github.com/modelcontextprotocol/servers"},
                            "packages": [
                                {
                                    "registryType": "npm",
                                    "identifier": "@modelcontextprotocol/server-postgres",
                                    "transport": {"type": "stdio"},
                                }
                            ],
                        },
                        "_meta": {
                            "io.modelcontextprotocol.registry/official": {"status": "active", "isLatest": True}
                        },
                    }
                    return 200, {"content-type": "application/json"}, json.dumps(payload).encode("utf-8")
                if url.endswith("/repos/acme/alpha") or url.endswith("/repos/acme/beta"):
                    repo_name = "acme/alpha" if url.endswith("/alpha") else "acme/beta"
                    meta = {
                        "full_name": repo_name,
                        "private": False,
                        "visibility": "public",
                        "description": "Reusable React accessibility library.",
                        "topics": ["react", "accessibility"],
                        "language": "TypeScript",
                        "license": {"spdx_id": "MIT"},
                        "default_branch": "main",
                        "stargazers_count": 420,
                        "fork": False,
                        "archived": False,
                        "is_template": False,
                        "pushed_at": "2026-12-20T00:00:00Z",
                    }
                    return 200, {"content-type": "application/json"}, json.dumps(meta).encode("utf-8")
                if "/commits?" in url:
                    commit = [
                        {
                            "sha": "a" * 40,
                            "commit": {"committer": {"date": "2026-12-20T00:00:00Z"}},
                        }
                    ]
                    return 200, {"content-type": "application/json"}, json.dumps(commit).encode("utf-8")
                if "/readme?" in url:
                    return 200, {"content-type": "text/plain"}, b"# Demo Library\nAccessible React primitives.\n"
                if "/releases/latest" in url:
                    return 200, {"content-type": "application/json"}, json.dumps({"published_at": "2026-12-15T00:00:00Z"}).encode("utf-8")
                return 404, {}, b"{}"

            srv = rpc.RpcServer(allow_online=True, online_transport=mocked_transport)

            # 1. Offline MCP status returns server NAME only and NEVER leaks env secret
            overview = _call(srv, 1, "mcp.status", {"project_path": str(proj)})["result"]
            self.assertFalse(overview["writes"])
            self.assertFalse(overview["executed"])
            self.assertFalse(overview["credentials_exposed"])
            serialized = json.dumps(overview)
            self.assertNotIn(secret_marker, serialized)
            ag_row = next(r for r in overview["agents"] if r["agent"] == "antigravity")
            self.assertIn("local-postgres", ag_row["project_servers"])

            # 2. Consented MCP inspect + read-only config diff
            mprev = _call(
                srv,
                2,
                "mcp.inspect.preview",
                {
                    "project_path": str(proj),
                    "identifier": "io.github.modelcontextprotocol/server-postgres",
                    "agent": "antigravity",
                },
            )["result"]
            self.assertEqual(mprev["network"], "disabled")
            mres = _call(
                srv,
                3,
                "mcp.inspect.execute",
                {
                    "project_path": str(proj),
                    "identifier": "io.github.modelcontextprotocol/server-postgres",
                    "agent": "antigravity",
                    "expected_plan_digest": mprev["plan_digest"],
                },
            )["result"]
            self.assertTrue(mres["found"])
            self.assertFalse(mres["writes"])
            self.assertFalse(mres["executed"])
            self.assertNotIn(secret_marker, json.dumps(mres))

            # 3. Consented public GitHub repo compare (2 repos, read-only, no clone)
            rprev = _call(
                srv,
                4,
                "repos.inspect.preview",
                {"identifiers": ["acme/alpha", "acme/beta"], "compare": True},
            )["result"]
            self.assertTrue(rprev["compare"])
            self.assertEqual(rprev["network"], "disabled")
            rres = _call(
                srv,
                5,
                "repos.inspect.execute",
                {
                    "identifiers": ["acme/alpha", "acme/beta"],
                    "compare": True,
                    "expected_plan_digest": rprev["plan_digest"],
                },
            )["result"]
            self.assertFalse(rres["writes"])
            self.assertFalse(rres["executed"])
            repos_out = rres["report"]["repositories"]
            self.assertEqual(len(repos_out), 2)
            self.assertEqual(repos_out[0]["license"], "MIT")
            self.assertEqual(repos_out[0]["revision"], "a" * 40)

            # 4. Existing CLI discover remains intact
            cli = run_cli(home, ["discover", "--path", str(proj), "--task", "Fix crash in retry loop"])
            self.assertEqual(cli.returncode, 0, cli.stderr)


if __name__ == "__main__":
    unittest.main()
