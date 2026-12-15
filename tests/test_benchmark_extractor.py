"""Regression tests for Phase 10.2B fixture builder and transcript metrics extractor."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from experiments.extract_antigravity_metrics import extract_metrics, main as extractor_main
from experiments.prepare_phase_10_2_fixtures import prepare
from experiments.prepare_phase_10_2f_fixtures import prepare as prepare_10_2f
from experiments.prepare_phase_10_2h_fixtures import prepare as prepare_10_2h


def _write_jsonl(path: Path, rows: list[dict]) -> Path:
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    return path


class TranscriptExtractorTests(unittest.TestCase):
    def test_additive_tokens_tools_repeated_reads_elapsed_and_privacy(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            transcript = _write_jsonl(
                Path(raw) / "transcript_full.jsonl",
                [
                    {
                        "type": "USER_INPUT",
                        "step_index": 0,
                        "created_at": "2026-12-10T18:00:00Z",
                        "content": "PRIVATE_USER_PROMPT_SECRET sk-secret1234567890",
                    },
                    {
                        "type": "PLANNER_RESPONSE",
                        "step_index": 1,
                        "created_at": "2026-12-10T18:00:05Z",
                        "model": "gemini-4-neon-medium",
                        "input_tokens": 10000,
                        "cache_read_tokens": 0,
                        "output_tokens": 200,
                        "thinking": "PRIVATE_THINKING_MARKER",
                        "tool_calls": [
                            {"name": "read_file", "args": {"Path": "/proj/src/runtime.py", "StartLine": 1, "EndLine": 50}},
                            {"name": "run_command", "args": {"CommandLine": "/opt/OwlogBrain/bin/owlog resume --include-observed"}},
                        ],
                    },
                    {
                        "type": "GENERIC",
                        "step_index": 2,
                        "created_at": "2026-12-10T18:00:06Z",
                        "content": "x" * 400,
                        "truncated_fields": [],
                    },
                    {
                        "type": "GENERIC",
                        "step_index": 3,
                        "created_at": "2026-12-10T18:00:07Z",
                        "content": "y" * 2800,
                        "truncated_fields": [],
                    },
                    {
                        "type": "PLANNER_RESPONSE",
                        "step_index": 4,
                        "created_at": "2026-12-10T18:00:20Z",
                        "model": "gemini-4-neon-medium",
                        "input_tokens": 1500,
                        "cache_read_tokens": 9900,
                        "output_tokens": 350,
                        "tool_calls": [
                            {"name": "read_file", "args": {"Path": "/proj/src/runtime.py", "StartLine": 1, "EndLine": 50}},
                            {"name": "run_command", "args": {"CommandLine": "cat /proj/src/lifecycle.py"}},
                        ],
                    },
                    {
                        "type": "GENERIC",
                        "step_index": 5,
                        "created_at": "2026-12-10T18:00:21Z",
                        "content": "z" * 400,
                        "truncated_fields": [],
                    },
                    {
                        "type": "GENERIC",
                        "step_index": 6,
                        "created_at": "2026-12-10T18:00:22Z",
                        "content": "w" * 300,
                        "truncated_fields": [],
                    },
                    {
                        "type": "PLANNER_RESPONSE",
                        "step_index": 7,
                        "created_at": "2026-12-10T18:00:35Z",
                        "model": "gemini-4-neon-medium",
                        "input_tokens": 800,
                        "cache_read_tokens": 11400,
                        "output_tokens": 450,
                        "tool_calls": [],
                    },
                ],
            )
            report = extract_metrics(transcript, expected_model="gemini-4-neon-medium", cell="B1")
            serialized = json.dumps(report)

            # Privacy: zero raw text, paths, or credential leaks.
            for forbidden in ("PRIVATE_USER_PROMPT_SECRET", "sk-secret", "PRIVATE_THINKING_MARKER", "/proj/src/runtime.py"):
                self.assertNotIn(forbidden, serialized)

            self.assertEqual(report["models_observed"], ["gemini-4-neon-medium"])
            self.assertTrue(report["model_consistent"])
            self.assertFalse(report["multiple_models_detected"])
            self.assertEqual(report["planner_steps"], 3)
            self.assertEqual(report["elapsed_seconds"], 35.0)

            tokens = report["provider_tokens"]
            self.assertTrue(tokens["semantics_verified"])
            self.assertEqual(tokens["semantics"], "additive_empirically_confirmed")
            self.assertEqual(tokens["uncached_input_tokens"], 12300)
            self.assertEqual(tokens["cache_read_tokens"], 21300)
            self.assertEqual(tokens["total_input_tokens"], 33600)
            self.assertEqual(tokens["peak_prompt_tokens"], 12200)
            self.assertEqual(tokens["output_tokens"], 1000)
            self.assertEqual(tokens["cache_creation_tokens"], "unobservable")
            self.assertEqual(tokens["reasoning_tokens"], "unobservable")

            self.assertEqual(report["tool_calls_total"], 4)
            self.assertEqual(report["owlog_commands"], 1)
            self.assertEqual(report["files_read_total"], 3)
            self.assertEqual(report["unique_files_read"], 2)
            self.assertEqual(report["repeated_file_reads"], 1)
            self.assertEqual(report["exact_duplicate_read_ranges"], 1)
            self.assertEqual(report["tool_output_chars"], 3900)
            self.assertEqual(report["owlog_output_chars"], 2800)
            self.assertEqual(report["observed_timestamp_interval_seconds"], 35.0)
            self.assertIn("unknown", str(report["true_wall_clock_duration_seconds"]))
            self.assertEqual(report["scope"]["mode"], "full_session")
            self.assertEqual(report["scope"]["included_events"], 8)
            self.assertEqual(report["scope"]["excluded_events"], 0)
            self.assertTrue(report["scope"]["clean_turn_boundary"])
            self.assertEqual(report["warnings"], [])

    def test_turn_scoped_first_turn_and_multi_turn_isolation(self) -> None:
        rows = [
            # Turn 1 (steps 0..3)
            {"type": "USER_INPUT", "step_index": 0, "created_at": "2026-12-10T19:00:00Z", "content": "turn 1"},
            {
                "type": "PLANNER_RESPONSE",
                "step_index": 1,
                "created_at": "2026-12-10T19:00:05Z",
                "model": "gemini-4-neon-high",
                "input_tokens": 10000,
                "cache_read_tokens": 0,
                "output_tokens": 200,
                "tool_calls": [
                    {"name": "read_file", "args": {"Path": "/proj/a.py"}},
                ],
            },
            {"type": "GENERIC", "step_index": 2, "created_at": "2026-12-10T19:00:06Z", "content": "a" * 500, "truncated_fields": []},
            {
                "type": "PLANNER_RESPONSE",
                "step_index": 3,
                "created_at": "2026-12-10T19:00:20Z",
                "model": "gemini-4-neon-high",
                "input_tokens": 1200,
                "cache_read_tokens": 10200,
                "output_tokens": 600,
                "tool_calls": [],
            },
            # Turn 2 (steps 4..7)
            {"type": "USER_INPUT", "step_index": 4, "created_at": "2026-12-10T19:02:00Z", "content": "turn 2"},
            {
                "type": "PLANNER_RESPONSE",
                "step_index": 5,
                "created_at": "2026-12-10T19:02:02Z",
                "model": "gemini-4-neon-high",
                "input_tokens": 2500,
                "cache_read_tokens": 12000,
                "output_tokens": 300,
                "tool_calls": [
                    {"name": "read_file", "args": {"Path": "/proj/a.py"}},
                ],
            },
            {"type": "GENERIC", "step_index": 6, "created_at": "2026-12-10T19:02:03Z", "content": "b" * 700, "truncated_fields": []},
            {
                "type": "PLANNER_RESPONSE",
                "step_index": 7,
                "created_at": "2026-12-10T19:02:10Z",
                "model": "gemini-4-neon-high",
                "input_tokens": 800,
                "cache_read_tokens": 14500,
                "output_tokens": 400,
                "tool_calls": [],
            },
            # Turn 3 (steps 8..9)
            {"type": "USER_INPUT", "step_index": 8, "created_at": "2026-12-10T19:05:00Z", "content": "turn 3"},
            {
                "type": "PLANNER_RESPONSE",
                "step_index": 9,
                "created_at": "2026-12-10T19:05:05Z",
                "model": "gemini-4-neon-high",
                "input_tokens": 1500,
                "cache_read_tokens": 15700,
                "output_tokens": 250,
                "tool_calls": [],
            },
        ]
        with tempfile.TemporaryDirectory() as raw:
            transcript = _write_jsonl(Path(raw) / "transcript_full.jsonl", rows)

            # Default full-session behavior includes all 3 turns (10 events).
            full = extract_metrics(transcript, expected_model="gemini-4-neon-high", cell="B3")
            self.assertEqual(full["user_turns"], 3)
            self.assertEqual(full["planner_steps"], 5)
            self.assertEqual(full["provider_tokens"]["uncached_input_tokens"], 16000)
            self.assertEqual(full["provider_tokens"]["cache_read_tokens"], 52400)
            self.assertEqual(full["provider_tokens"]["total_input_tokens"], 68400)
            self.assertEqual(full["provider_tokens"]["peak_prompt_tokens"], 17200)
            self.assertEqual(full["provider_tokens"]["output_tokens"], 1750)
            self.assertEqual(full["tool_calls_total"], 2)
            self.assertEqual(full["repeated_file_reads"], 1)
            self.assertEqual(full["tool_output_chars"], 1200)
            self.assertEqual(full["observed_timestamp_interval_seconds"], 305.0)
            self.assertEqual(full["scope"]["mode"], "full_session")
            self.assertEqual(full["scope"]["included_events"], 10)
            self.assertEqual(full["scope"]["excluded_events"], 0)

            # First-turn isolation (max_turns=1): steps 0..3 only.
            t1 = extract_metrics(transcript, expected_model="gemini-4-neon-high", cell="B3", max_turns=1)
            self.assertEqual(t1["user_turns"], 1)
            self.assertEqual(t1["planner_steps"], 2)
            self.assertTrue(t1["provider_tokens"]["semantics_verified"])
            self.assertEqual(t1["provider_tokens"]["uncached_input_tokens"], 11200)
            self.assertEqual(t1["provider_tokens"]["cache_read_tokens"], 10200)
            self.assertEqual(t1["provider_tokens"]["total_input_tokens"], 21400)
            self.assertEqual(t1["provider_tokens"]["peak_prompt_tokens"], 11400)
            self.assertEqual(t1["provider_tokens"]["output_tokens"], 800)
            self.assertEqual(t1["tool_calls_total"], 1)
            self.assertEqual(t1["repeated_file_reads"], 0)
            self.assertEqual(t1["tool_output_chars"], 500)
            self.assertEqual(t1["elapsed_seconds"], 20.0)
            self.assertEqual(t1["observed_timestamp_interval_seconds"], 20.0)
            self.assertEqual(t1["scope"]["mode"], "turn_scoped")
            self.assertEqual(t1["scope"]["max_turns"], 1)
            self.assertEqual(t1["scope"]["total_user_turns_in_transcript"], 3)
            self.assertEqual(t1["scope"]["included_user_turns"], 1)
            self.assertEqual(t1["scope"]["excluded_user_turns"], 2)
            self.assertEqual(t1["scope"]["included_events"], 4)
            self.assertEqual(t1["scope"]["excluded_events"], 6)
            self.assertEqual(t1["scope"]["included_step_range"], [0, 3])
            self.assertEqual(t1["scope"]["excluded_step_range"], [4, 9])
            self.assertEqual(t1["scope"]["first_excluded_user_input_at"], "2026-12-10T19:02:00Z")
            self.assertEqual(t1["scope"]["excluded_planner_steps"], 3)
            self.assertEqual(t1["scope"]["excluded_tool_calls"], 1)
            self.assertEqual(t1["scope"]["unresolved_tool_calls_at_boundary"], 0)
            self.assertTrue(t1["scope"]["clean_turn_boundary"])
            self.assertTrue(any("Turn-scoped extraction applied (max_turns=1)" in w for w in t1["warnings"]))

            # Multi-turn isolation (max_turns=2): steps 0..7 only.
            t2 = extract_metrics(transcript, expected_model="gemini-4-neon-high", cell="B3", max_turns=2)
            self.assertEqual(t2["user_turns"], 2)
            self.assertEqual(t2["planner_steps"], 4)
            self.assertEqual(t2["provider_tokens"]["uncached_input_tokens"], 14500)
            self.assertEqual(t2["provider_tokens"]["cache_read_tokens"], 36700)
            self.assertEqual(t2["provider_tokens"]["total_input_tokens"], 51200)
            self.assertEqual(t2["provider_tokens"]["peak_prompt_tokens"], 15300)
            self.assertEqual(t2["provider_tokens"]["output_tokens"], 1500)
            self.assertEqual(t2["tool_calls_total"], 2)
            self.assertEqual(t2["repeated_file_reads"], 1)
            self.assertEqual(t2["tool_output_chars"], 1200)
            self.assertEqual(t2["observed_timestamp_interval_seconds"], 130.0)
            self.assertEqual(t2["scope"]["included_events"], 8)
            self.assertEqual(t2["scope"]["excluded_events"], 2)
            self.assertEqual(t2["scope"]["included_step_range"], [0, 7])
            self.assertEqual(t2["scope"]["excluded_step_range"], [8, 9])
            self.assertEqual(t2["scope"]["excluded_user_turns"], 1)
            self.assertEqual(t2["scope"]["excluded_planner_steps"], 1)
            self.assertEqual(t2["scope"]["excluded_tool_calls"], 0)
            self.assertTrue(t2["scope"]["clean_turn_boundary"])

            # Verify CLI --max-turns flag works cleanly.
            self.assertEqual(
                extractor_main(
                    ["--transcript", str(transcript), "--expected-model", "gemini-4-neon-high", "--max-turns", "1"]
                ),
                0,
            )

    def test_invalid_turn_limits_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            transcript = _write_jsonl(
                Path(raw) / "transcript_full.jsonl",
                [{"type": "USER_INPUT", "step_index": 0, "created_at": "2026-12-10T19:00:00Z", "content": "hi"}],
            )
            for bad in (0, -1, -5, True, False, "1"):
                with self.assertRaises(ValueError):
                    extract_metrics(transcript, max_turns=bad)  # type: ignore[arg-type]
            self.assertEqual(extractor_main(["--transcript", str(transcript), "--max-turns", "0"]), 1)

    def test_unresolved_tool_calls_at_boundary_are_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            transcript = _write_jsonl(
                Path(raw) / "transcript_full.jsonl",
                [
                    {"type": "USER_INPUT", "step_index": 0, "created_at": "2026-12-10T19:00:00Z", "content": "turn 1"},
                    {
                        "type": "PLANNER_RESPONSE",
                        "step_index": 1,
                        "created_at": "2026-12-10T19:00:05Z",
                        "model": "gemini-4-neon-medium",
                        "input_tokens": 5000,
                        "cache_read_tokens": 0,
                        "output_tokens": 100,
                        "tool_calls": [
                            {"name": "read_file", "args": {"Path": "/proj/a.py"}},
                            {"name": "run_command", "args": {"CommandLine": "ls"}},
                        ],
                    },
                    {"type": "GENERIC", "step_index": 2, "created_at": "2026-12-10T19:00:06Z", "content": "ok"},
                    # Turn 2 arrives before second tool call finishes.
                    {"type": "USER_INPUT", "step_index": 3, "created_at": "2026-12-10T19:00:10Z", "content": "interrupt"},
                    {"type": "GENERIC", "step_index": 4, "created_at": "2026-12-10T19:00:11Z", "content": "late"},
                ],
            )
            report = extract_metrics(transcript, expected_model="gemini-4-neon-medium", max_turns=1)
            self.assertEqual(report["scope"]["unresolved_tool_calls_at_boundary"], 1)
            self.assertFalse(report["scope"]["clean_turn_boundary"])
            self.assertTrue(any("unresolved tool call(s)" in w for w in report["warnings"]))

    def test_inclusive_input_hazard_refuses_double_counting(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            transcript = _write_jsonl(
                Path(raw) / "transcript_full.jsonl",
                [
                    {"type": "USER_INPUT", "step_index": 0, "created_at": "2026-12-10T19:00:00Z", "content": "hi"},
                    {
                        "type": "PLANNER_RESPONSE",
                        "step_index": 1,
                        "created_at": "2026-12-10T19:00:02Z",
                        "model": "gemini-4-neon-medium",
                        "input_tokens": 10000,
                        "cache_read_tokens": 0,
                        "output_tokens": 100,
                        "tool_calls": [],
                    },
                    {
                        "type": "PLANNER_RESPONSE",
                        "step_index": 2,
                        "created_at": "2026-12-10T19:00:05Z",
                        "model": "gemini-4-neon-medium",
                        "input_tokens": 12000,
                        "cache_read_tokens": 9500,
                        "output_tokens": 120,
                        "tool_calls": [],
                    },
                    {
                        "type": "PLANNER_RESPONSE",
                        "step_index": 3,
                        "created_at": "2026-12-10T19:00:08Z",
                        "model": "gemini-4-neon-medium",
                        "input_tokens": 13000,
                        "cache_read_tokens": 11000,
                        "output_tokens": 140,
                        "tool_calls": [],
                    },
                ],
            )
            report = extract_metrics(transcript, expected_model="gemini-4-neon-medium", max_turns=1)
            self.assertFalse(report["provider_tokens"]["semantics_verified"])
            self.assertEqual(report["provider_tokens"]["total_input_tokens"], "unknown")
            self.assertEqual(report["provider_tokens"]["uncached_input_tokens"], "unknown")
            self.assertEqual(report["provider_tokens"]["output_tokens"], "unknown")

    def test_multi_model_executor_and_subagents_are_flagged_and_separated(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            transcript = _write_jsonl(
                Path(raw) / "transcript_full.jsonl",
                [
                    {"type": "USER_INPUT", "step_index": 0, "created_at": "2026-12-10T18:00:00Z", "content": "hi"},
                    {
                        "type": "PLANNER_RESPONSE", "step_index": 1, "created_at": "2026-12-10T18:00:02Z",
                        "model": "gemini-4-neon-medium", "input_tokens": 5000, "cache_read_tokens": 0, "output_tokens": 100,
                        "tool_calls": [{"name": "invoke_subagent", "args": {"TypeName": "research"}}],
                    },
                    {
                        "type": "PLANNER_RESPONSE", "step_index": 2, "created_at": "2026-12-10T18:00:04Z",
                        "model": "gemini-flash-executor", "input_tokens": 1200, "cache_read_tokens": 0, "output_tokens": 50,
                        "tool_calls": [],
                    },
                ],
            )
            report = extract_metrics(transcript, expected_model="gemini-4-neon-medium", cell="A1")
            self.assertTrue(report["multiple_models_detected"])
            self.assertFalse(report["model_consistent"])
            self.assertEqual(report["subagent_invocations"], 1)
            self.assertIn("gemini-4-neon-medium", report["per_model_usage"])
            self.assertIn("gemini-flash-executor", report["per_model_usage"])
            self.assertEqual(report["per_model_usage"]["gemini-4-neon-medium"]["total_input_tokens"], 5000)
            self.assertEqual(report["per_model_usage"]["gemini-flash-executor"]["total_input_tokens"], 1200)
            self.assertTrue(any("Multiple models" in w for w in report["warnings"]))
            self.assertTrue(any("subagent" in w for w in report["warnings"]))

    def test_missing_tokens_and_truncated_transcript_report_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            transcript = _write_jsonl(
                Path(raw) / "transcript.jsonl",
                [
                    {"type": "USER_INPUT", "step_index": 0, "created_at": "2026-12-10T18:00:00Z", "content": "hi"},
                    {
                        "type": "PLANNER_RESPONSE", "step_index": 1, "created_at": "2026-12-10T18:00:02Z",
                        "model": "gemini-4-neon-medium", "input_tokens": None, "cache_read_tokens": 0, "output_tokens": 50,
                        "tool_calls": [{"name": "run_command", "args": {"CommandLine": "ls"}}],
                    },
                    {
                        "type": "GENERIC", "step_index": 2, "created_at": "2026-12-10T18:00:03Z",
                        "content": "short", "truncated_fields": ["content"],
                    },
                ],
            )
            report = extract_metrics(transcript, expected_model="gemini-4-neon-medium")
            self.assertFalse(report["provider_tokens"]["semantics_verified"])
            self.assertEqual(report["provider_tokens"]["total_input_tokens"], "unknown")
            self.assertEqual(report["provider_tokens"]["output_tokens"], "unknown")
            self.assertIn("unknown", str(report["tool_output_chars"]))

    def test_fixture_builder_produces_identical_paired_sources_and_isolated_arm_b_homes(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            out = Path(raw) / "bench-root"
            manifest = prepare(out, force=True)
            self.assertEqual(sorted(manifest["cells"].keys()), ["A1", "A2", "A3", "B1", "B2", "B3"])
            for num in (1, 2, 3):
                parity = manifest["parity_checks"][f"task-{num}"]
                self.assertEqual(parity["mismatches"], [])
                self.assertTrue(parity["agents_md_exact_prefix"])
                self.assertTrue(parity["arm_a_clean_of_owlog"])
                self.assertTrue(manifest["cells"][f"B{num}"]["owlog"]["status_verified"])
            self.assertIsNotNone(manifest["cells"]["B1"]["owlog"]["checkpoint_id"])
            self.assertTrue((out / "fixture-manifest.json").is_file())

    def test_phase_10_2f_fixture_builder_creates_eight_paired_cells_and_prep_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            out = Path(raw) / "bench-10-2f"
            manifest = prepare_10_2f(out, force=True)
            self.assertEqual(
                sorted(manifest["cells"].keys()),
                ["A1", "A2", "A3", "A4", "B1", "B2", "B3", "B4"],
            )
            self.assertEqual(manifest["total_tracked_files_per_cell"], 68)
            self.assertEqual(manifest["pinned_model"], "gemini-4-neon-high")
            for num in (1, 2, 3, 4):
                parity = manifest["parity_checks"][f"task-{num}"]
                self.assertEqual(parity["source_files_compared"], 67)
                self.assertEqual(parity["mismatches"], [])
                self.assertTrue(parity["agents_md_exact_prefix"])
                from owlog.stub import STUB

                self.assertEqual(parity["agents_md_stub_delta_chars"], len(STUB))
                self.assertTrue(parity["arm_a_clean_of_owlog"])
                self.assertTrue(manifest["cells"][f"B{num}"]["owlog"]["status_verified"])
            self.assertIsNotNone(manifest["cells"]["B1"]["owlog"]["checkpoint_id"])
            self.assertTrue((out / "fixture-manifest.json").is_file())
            self.assertTrue((out / "memory-prep-manifest.json").is_file())
            self.assertGreater(manifest["memory_prep_totals"]["command_count"], 0)

    def test_pointer_first_inspection_and_peripheral_read_classification(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            ws = root / "ws"
            ws.mkdir()
            # Case 1: Agent invokes recall, receives verify_first pointers, reads them directly without broad scan.
            good_tx = _write_jsonl(
                root / "good.jsonl",
                [
                    {"type": "USER_INPUT", "step_index": 0, "created_at": "2026-12-11T15:00:00Z", "content": "Investigate bugs"},
                    {
                        "type": "PLANNER_RESPONSE",
                        "step_index": 1,
                        "created_at": "2026-12-11T15:00:02Z",
                        "model": "gemini-4-neon-high",
                        "input_tokens": 5000,
                        "cache_read_tokens": 0,
                        "output_tokens": 100,
                        "tool_calls": [
                            {"name": "read_file", "args": {"Path": str(ws / "AGENTS.md")}},
                            {"name": "run_command", "args": {"CommandLine": "/opt/OwlogBrain/bin/owlog recall --include-observed 'webhook retry'"}},
                        ],
                    },
                    {"type": "GENERIC", "step_index": 2, "content": "agents content", "truncated_fields": []},
                    {
                        "type": "GENERIC",
                        "step_index": 3,
                        "content": "# verify_first: services/webhooks/signer.py (sign_payload), services/webhooks/delivery.py (DeliveryWorker)\n# stale_refs: services/webhooks/retry_queue.py\n",
                        "truncated_fields": [],
                    },
                    {
                        "type": "PLANNER_RESPONSE",
                        "step_index": 4,
                        "created_at": "2026-12-11T15:00:08Z",
                        "model": "gemini-4-neon-high",
                        "input_tokens": 600,
                        "cache_read_tokens": 5200,
                        "output_tokens": 200,
                        "tool_calls": [
                            {"name": "read_file", "args": {"Path": str(ws / "services/webhooks/signer.py")}},
                            {"name": "read_file", "args": {"Path": str(ws / "services/webhooks/delivery.py")}},
                            {"name": "read_file", "args": {"Path": str(ws / "services/audit/journal.py")}},
                        ],
                    },
                    {"type": "GENERIC", "step_index": 5, "content": "a", "truncated_fields": []},
                    {"type": "GENERIC", "step_index": 6, "content": "b", "truncated_fields": []},
                    {"type": "GENERIC", "step_index": 7, "content": "c", "truncated_fields": []},
                ],
            )
            rep_good = extract_metrics(
                good_tx,
                expected_model="gemini-4-neon-high",
                cell="B2-R1",
                workspace_root=ws,
                relevant_files=["services/webhooks/signer.py", "services/webhooks/delivery.py"],
            )
            pfi = rep_good["pointer_first_inspection"]
            self.assertEqual(pfi["owlog_returned_pointer_count"], 2)
            self.assertEqual(pfi["returned_pointers_read_count"], 2)
            self.assertEqual(pfi["returned_pointers_read_before_broad_scan"], 2)
            self.assertEqual(pfi["broad_scan_commands_total"], 0)
            self.assertTrue(pfi["first_pointer_read_before_first_broad_scan"])
            self.assertTrue(pfi["broad_scan_avoided_after_owlog"])
            cls = rep_good["file_read_classification"]
            self.assertEqual(cls["control_instruction_files_read"], 1)
            self.assertEqual(cls["relevant_unique_files_read"], 2)
            self.assertEqual(cls["peripheral_unique_files_read"], 1)
            serialized = json.dumps(rep_good)
            self.assertNotIn("signer.py", serialized)
            self.assertNotIn("journal.py", serialized)

            # Case 2: Agent runs a broad `find` scan BEFORE reading any returned pointer.
            scan_tx = _write_jsonl(
                root / "scan.jsonl",
                [
                    {"type": "USER_INPUT", "step_index": 0, "created_at": "2026-12-11T15:00:00Z", "content": "Plan feature"},
                    {
                        "type": "PLANNER_RESPONSE",
                        "step_index": 1,
                        "created_at": "2026-12-11T15:00:02Z",
                        "model": "gemini-4-neon-high",
                        "input_tokens": 5000,
                        "cache_read_tokens": 0,
                        "output_tokens": 100,
                        "tool_calls": [
                            {"name": "run_command", "args": {"CommandLine": "/opt/OwlogBrain/bin/owlog discover --task 'plan panel'"}},
                        ],
                    },
                    {
                        "type": "GENERIC",
                        "step_index": 2,
                        "content": "Inspect first: packages/alert-rules/src/evaluator.ts, playwright.config.ts\n",
                        "truncated_fields": [],
                    },
                    {
                        "type": "PLANNER_RESPONSE",
                        "step_index": 3,
                        "created_at": "2026-12-11T15:00:05Z",
                        "model": "gemini-4-neon-high",
                        "input_tokens": 500,
                        "cache_read_tokens": 5100,
                        "output_tokens": 100,
                        "tool_calls": [
                            {"name": "run_command", "args": {"CommandLine": "find . -maxdepth 3 -type f | sort"}},
                        ],
                    },
                    {"type": "GENERIC", "step_index": 4, "content": "listing", "truncated_fields": []},
                    {
                        "type": "PLANNER_RESPONSE",
                        "step_index": 5,
                        "created_at": "2026-12-11T15:00:08Z",
                        "model": "gemini-4-neon-high",
                        "input_tokens": 400,
                        "cache_read_tokens": 5600,
                        "output_tokens": 100,
                        "tool_calls": [
                            {"name": "read_file", "args": {"Path": str(ws / "packages/alert-rules/src/evaluator.ts")}},
                        ],
                    },
                    {"type": "GENERIC", "step_index": 6, "content": "code", "truncated_fields": []},
                ],
            )
            rep_scan = extract_metrics(scan_tx, expected_model="gemini-4-neon-high", cell="B3-R1", workspace_root=ws)
            pfi_scan = rep_scan["pointer_first_inspection"]
            self.assertEqual(pfi_scan["owlog_returned_pointer_count"], 2)
            self.assertEqual(pfi_scan["returned_pointers_read_count"], 1)
            self.assertEqual(pfi_scan["returned_pointers_read_before_broad_scan"], 0)
            self.assertEqual(pfi_scan["post_owlog_broad_scan_commands"], 1)
            self.assertFalse(pfi_scan["first_pointer_read_before_first_broad_scan"])
            self.assertFalse(pfi_scan["broad_scan_avoided_after_owlog"])

    def test_phase_10_2h_fixture_builder_creates_twelve_counterbalanced_cells_and_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            out = Path(raw) / "bench-10-2h"
            manifest = prepare_10_2h(out, force=True)
            self.assertEqual(manifest["total_sessions"], 12)
            self.assertEqual(manifest["pinned_model"], "gemini-4-neon-high")
            self.assertGreaterEqual(manifest["total_tracked_files_per_cell"], 80)
            self.assertLessEqual(manifest["total_tracked_files_per_cell"], 120)
            self.assertEqual(
                manifest["execution_order"],
                ["A1-R1", "B1-R1", "B2-R1", "A2-R1", "A2-R2", "B2-R2", "B3-R1", "A3-R1", "A3-R2", "B3-R2", "B4-R1", "A4-R1"],
            )
            for pair_id in ("T1-R1", "T2-R1", "T2-R2", "T3-R1", "T3-R2", "T4-R1"):
                parity = manifest["parity_checks"][pair_id]
                self.assertEqual(parity["mismatches"], [])
                self.assertTrue(parity["agents_md_exact_prefix"])
                from owlog.stub import STUB

                self.assertEqual(parity["agents_md_stub_delta_chars"], len(STUB))
                self.assertTrue(parity["arm_a_clean_of_owlog"])
                self.assertTrue(parity["prompt_parity_except_path"])
            self.assertEqual(manifest["cells"]["B2-R1"]["owlog"]["stale_ref_verified"], "services/webhooks/retry_queue.py")
            self.assertLessEqual(manifest["cells"]["B3-R1"]["owlog"]["discover_offline_chars"], 1750)
            for fname in ("production-freeze.json", "fixture-manifest.json", "memory-prep-manifest.json", "run-manifest.json"):
                self.assertTrue((out / fname).is_file(), fname)

    def test_extractor_preserves_dotfiles_and_exact_workspace_root_matching(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            ws = root / "ws"
            (ws / ".agents" / "skills" / "alert-rule-ui").mkdir(parents=True)
            (ws / "packages" / "cli-tools").mkdir(parents=True)
            skill_file = ws / ".agents" / "skills" / "alert-rule-ui" / "SKILL.md"
            skill_file.write_text("# skill\n", encoding="utf-8")
            nested_pkg = ws / "packages" / "cli-tools" / "package.json"
            nested_pkg.write_text("{}\n", encoding="utf-8")
            root_pkg = ws / "package.json"
            root_pkg.write_text("{}\n", encoding="utf-8")

            transcript = root / "transcript_full.jsonl"
            transcript.write_text(
                "\n".join(
                    [
                        json.dumps({"step_index": 0, "type": "USER_INPUT", "created_at": "2026-12-14T00:00:00Z"}),
                        json.dumps(
                            {
                                "step_index": 1,
                                "type": "PLANNER_RESPONSE",
                                "created_at": "2026-12-14T00:00:01Z",
                                "model": "gemini-4-neon-high",
                                "input_tokens": 100,
                                "cache_read_tokens": 0,
                                "output_tokens": 20,
                                "tool_calls": [
                                    {"name": "run_command", "args": {"CommandLine": "owlog discover --task plan"}},
                                ],
                            }
                        ),
                        json.dumps(
                            {
                                "step_index": 2,
                                "type": "GENERIC",
                                "content": "Inspect first: .agents/skills/alert-rule-ui/SKILL.md, ./package.json\n",
                            }
                        ),
                        json.dumps(
                            {
                                "step_index": 3,
                                "type": "PLANNER_RESPONSE",
                                "created_at": "2026-12-14T00:00:02Z",
                                "model": "gemini-4-neon-high",
                                "input_tokens": 120,
                                "cache_read_tokens": 80,
                                "output_tokens": 25,
                                "tool_calls": [
                                    {"name": "read_file", "args": {"Path": str(skill_file)}},
                                    {"name": "read_file", "args": {"Path": str(nested_pkg)}},
                                ],
                            }
                        ),
                        json.dumps({"step_index": 4, "type": "GENERIC", "content": "skill"}),
                        json.dumps({"step_index": 5, "type": "GENERIC", "content": "nested pkg"}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            metrics = extract_metrics(
                transcript,
                expected_model="gemini-4-neon-high",
                workspace_root=ws,
                relevant_files={"package.json", ".agents/skills/alert-rule-ui/SKILL.md"},
            )
            # Dotfile `.agents/skills/alert-rule-ui/SKILL.md` is relevant AND matched as a returned pointer;
            # `packages/cli-tools/package.json` is strictly peripheral and MUST NOT match root `package.json`.
            self.assertEqual(metrics["file_read_classification"]["relevant_unique_files_read"], 1)
            self.assertEqual(metrics["file_read_classification"]["peripheral_unique_files_read"], 1)
            self.assertEqual(metrics["pointer_first_inspection"]["owlog_returned_pointer_count"], 2)
            self.assertEqual(metrics["pointer_first_inspection"]["returned_pointers_read_count"], 1)
            self.assertTrue(metrics["pointer_first_inspection"]["first_pointer_read_before_first_broad_scan"])


if __name__ == "__main__":
    unittest.main()
