from __future__ import annotations

import json
import signal
import time
import unittest
from http.client import HTTPResponse
from io import BytesIO
from unittest.mock import Mock, patch

from owlog import discover, unified
from owlog.benchmark import _UnifiedResponse, _fresh, _note, _unified_discovery, _unified_stack
from owlog.errors import OwlogError
from tests.helpers import run_cli
from tests.test_skills import unittest_case


class UnifiedDiscoveryTests(unittest_case()):
    def test_offline_cli_uses_project_inventory_without_writing(self):
        with self.temp() as folder:
            home, project = folder / "absent-home", folder / "project"
            project.mkdir()
            _unified_stack(project, "python-testing")
            command = ["discover", "--path", str(project), "--task", "Add unit tests", "--json"]
            cli = run_cli(home, command)
            self.assertEqual(cli.returncode, 0, cli.stderr)
            report = json.loads(cli.stdout)
            self.assertEqual(report["decision"], "existing capabilities sufficient for this plan")
            self.assertEqual(report["requests"], 0)
            self.assertEqual(report["existing"], ["pytest"])
            self.assertEqual(report["searched"], [])
            self.assertFalse(home.exists())

    def test_project_memory_used_locally_without_output_or_network_leak(self):
        with self.temp() as folder:
            home, project = _fresh(folder, "project")
            _note(home, project, "fact", "Camera jitter", "Camera jitter. INTERNAL_NOTE_MARKER")
            fetch = Mock()
            report = unified.analyze(home, project, task="Fix camera jitter", online=True, transport=fetch)
            self.assertEqual(report["memory"], "relevant project note found")
            self.assertEqual(report["searched"], [])
            self.assertNotIn("INTERNAL_NOTE_MARKER", unified.render(report, as_json=True))
            fetch.assert_not_called()

    def test_category_selection_and_project_mcp_inventory(self):
        with self.temp() as folder:
            home, project = folder / "absent-home", folder / "project"
            project.mkdir()
            _unified_stack(project, "python")
            config = project / ".mcp.json"
            config.write_text('{"mcpServers":{"sentry":{"url":"https://127.0.0.1/marker","secret":"PRIVATE_VALUE"}}}')
            fetch = Mock()
            report = unified.analyze(home, project, task="Integrate the Sentry API and inspect live alerts",
                                     agent="claude", categories=("mcp",), online=True, transport=fetch)
            self.assertEqual(report["skipped"]["mcp"], "matching project MCP configuration")
            self.assertEqual(report["skipped"]["repos"], "category filter")
            self.assertNotIn("PRIVATE_VALUE", unified.render(report, as_json=True))
            fetch.assert_not_called()
            self.assertIn("PRIVATE_VALUE", config.read_text())

    def test_unrelated_engine_queries_and_remote_fields_are_not_exposed(self):
        with self.temp() as folder:
            home, project = folder / "absent-home", folder / "project"
            project.mkdir()
            _unified_stack(project, "python")
            transport = _UnifiedResponse("python", "sentry")
            task = "Integrate the Sentry API and query live alerts for internals/private-package /home/routing"
            result = unified.analyze(home, project, task=task, online=True, transport=transport.get)
            self.assertEqual(result["searched"], ["repos", "mcp"])
            serialized = unified.render(result, as_json=True) + "\n".join(transport.calls)
            for private in ("internals", "private-package", "/home/routing", str(project)):
                self.assertNotIn(private, serialized)
            self.assertEqual(len(result["recommendations"]), 2)
            self.assertNotIn("fixture node", serialized)
            self.assertNotIn("score", serialized)
            self.assertLess(len(unified.render(result)), 1800)

    def test_public_skill_search_rejects_private_candidates_before_followup(self):
        with self.temp() as folder:
            home, project = folder / "absent-home", folder / "project"
            project.mkdir()
            _unified_stack(project, "react")
            secret = "private-owner/private-repo"
            response = {"items": [{"full_name": secret, "name": "private-repo", "private": True,
                                  "html_url": f"https://github.com/{secret}", "default_branch": "main"}]}
            fetch = Mock(return_value=(200, {}, json.dumps(response).encode()))
            report = unified.analyze(home, project, task="Implement an accessibility feature", categories=("skills",),
                                     online=True, transport=fetch)
            self.assertEqual(fetch.call_count, 1)
            self.assertNotIn(secret, fetch.call_args.args[0])
            self.assertNotIn(secret, unified.render(report, as_json=True))

    def test_installed_matching_skill_avoids_a_second_workflow(self):
        with self.temp() as folder:
            home, project = folder / "absent-home", folder / "project"
            project.mkdir()
            _unified_stack(project, "react")
            skill = project / ".agents/skills/react-accessibility/SKILL.md"
            skill.parent.mkdir(parents=True)
            skill.write_text("---\nname: react-accessibility\ndescription: accessibility workflow\n---\n")
            fetch = Mock()
            report = unified.analyze(home, project, task="Implement a React accessibility feature", categories=("skills",),
                                     online=True, transport=fetch)
            self.assertIn("matching project workflow skill", report["existing"])
            self.assertEqual(report["skipped"]["skills"], "matching project skill")
            fetch.assert_not_called()

    def test_shared_request_cap_retains_prior_evidence(self):
        with self.temp() as folder:
            home, project = folder / "absent-home", folder / "project"
            project.mkdir()
            _unified_stack(project, "babylonjs")
            transport = _UnifiedResponse("babylonjs", "performance")
            profile = unified.Profile(4, 512 * 1024, 12, 1750)
            with patch.dict(unified.PROFILES, {"quick": profile}):
                result = unified.analyze(home, project, task="Optimize Babylon.js performance", online=True, transport=transport.get)
            self.assertEqual(result["requests"], 4)
            self.assertEqual(len(transport.calls), 4)
            self.assertEqual(result["decision"], "partial research")
            self.assertEqual([row["category"] for row in result["recommendations"]], ["repos"])
            self.assertIn("request limit", unified.render(result))

    def test_stream_reader_stops_before_any_body_byte_over_cap(self):
        class Stream:
            length = None

            def __init__(self):
                self.received = 0

            def read1(self, limit):
                self.received += limit
                return b"x" * limit

            def isclosed(self):
                return False

        profile = unified.Profile(3, 12, 10, 1750)
        budget = unified.ResearchBudget(profile, time.monotonic())
        budget.bytes = 5  # Earlier response from another engine.
        stream = Stream()
        with self.assertRaises(OwlogError):
            budget._read(stream)
        self.assertEqual(stream.received, 7)
        self.assertEqual(budget.bytes, 12)
        self.assertFalse(budget.available())
        self.assertEqual(budget.stopped, "response byte limit")

    @unittest.skipIf(not hasattr(signal, "SIGALRM"), "SIGALRM is POSIX-only; non-SIGALRM deadlines are verified in test_platform_security.py")
    def test_shared_timer_interrupts_a_running_request_and_restores_handler(self):
        profile = unified.Profile(3, 1024, 0.03, 1750)
        previous = signal.getsignal(signal.SIGALRM)
        budget = unified.ResearchBudget(profile, time.monotonic(), transport=lambda _url: time.sleep(0.5))
        started = time.monotonic()
        with self.assertRaises(TimeoutError):
            budget.get("https://api.github.com/search/repositories")
        self.assertLess(time.monotonic() - started, 0.4)
        self.assertEqual(budget.stopped, "time limit")
        self.assertEqual(budget.requests, 1)
        self.assertEqual(signal.getsignal(signal.SIGALRM), previous)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL), (0, 0))

    def test_http_transport_counts_bodies_disables_redirects_and_shares_cap(self):
        profile = unified.Profile(3, 8, 10, 1750)
        budget = unified.ResearchBudget(profile, time.monotonic())

        def response(data):
            fake_socket = Mock()
            fake_socket.makefile.return_value = BytesIO(data)
            raw = HTTPResponse(fake_socket)
            raw.begin()
            return raw

        responses = [
            response(b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello"),
            response(b"HTTP/1.1 302 Found\r\nLocation: https://localhost/db\r\nContent-Length: 0\r\n\r\n"),
            response(b"HTTP/1.1 200 OK\r\nContent-Length: 4\r\n\r\nmore"),
        ]
        with patch("owlog.discover._first_public_ip"), patch("owlog.discover.http.client.HTTPSConnection") as conn:
            conn.return_value.getresponse.side_effect = responses
            self.assertEqual(budget.get("https://api.github.com/test")[2], b"hello")
            self.assertEqual(budget.get("https://raw.githubusercontent.com/test")[0], 302)
            with self.assertRaises(OwlogError):
                budget.get("https://registry.modelcontextprotocol.io/test")
            self.assertEqual(budget.bytes, 5)
            self.assertEqual(budget.requests, 3)
            self.assertEqual(budget.stopped, "response byte limit")
            self.assertEqual(conn.call_count, 3)
            for raw in responses:
                self.assertTrue(raw.closed, f"HTTP {raw.status} response remained open")

    def test_redirect_closes_prior_response_and_connection_before_next_hop(self):
        def response(data):
            fake_socket = Mock()
            fake_socket.makefile.return_value = BytesIO(data)
            raw = HTTPResponse(fake_socket)
            raw.begin()
            return raw

        first_response = response(
            b"HTTP/1.1 302 Found\r\nLocation: https://raw.githubusercontent.com/org/repo/main/SKILL.md\r\nContent-Length: 0\r\n\r\n"
        )
        second_response = response(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
        first_conn = Mock()
        first_conn.getresponse.return_value = first_response
        second_conn = Mock()
        second_conn.getresponse.return_value = second_response
        opened = []

        def make_conn(*args, **kwargs):
            if not opened:
                opened.append(first_conn)
                return first_conn
            self.assertTrue(first_response.closed)
            first_conn.close.assert_called_once()
            opened.append(second_conn)
            return second_conn

        with patch("owlog.discover._first_public_ip"), patch(
            "owlog.discover.http.client.HTTPSConnection", side_effect=make_conn
        ):
            status, _, body = discover.urllib_transport("https://api.github.com/redirect")
        self.assertEqual((status, body), (200, b"ok"))
        self.assertTrue(second_response.closed)
        second_conn.close.assert_called_once()

    def test_synthetic_comparison(self):
        with self.temp() as folder:
            rows = _unified_discovery(folder)
            self.assertEqual(len(rows), 15)
            self.assertTrue(all(row["success"] for row in rows), [
                (row["id"], row["routes"], row["recommendations"]) for row in rows if not row["success"]
            ])
            self.assertEqual(sum(row["false_recommendations"] for row in rows), 0)
            self.assertEqual(sum(row["overlaps_removed"] for row in rows), 1)
            self.assertTrue(all(row["json_chars"] <= 1750 for row in rows))
