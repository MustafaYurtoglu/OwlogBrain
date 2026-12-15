"""Optional pilot safety checks run without embedding wheels."""

import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from experiments import semantic_pilot as pilot


class SemanticPilotTests(unittest.TestCase):
    def test_artifacts_reject_missing_corrupted_and_wrong_revision(self):
        expected = b"pinned graph"
        manifest = {"model.onnx": (len(expected), hashlib.sha256(expected).hexdigest())}
        with tempfile.TemporaryDirectory() as raw, patch.object(pilot, "FILES", manifest):
            directory = Path(raw)
            with self.assertRaisesRegex(pilot.PilotError, "Missing"):
                pilot.artifact(directory, "model.onnx")
            path = directory / "model.onnx"
            path.write_bytes(expected)
            self.assertEqual(pilot.artifact(directory, "model.onnx"), path)
            path.write_bytes(b"bad")
            with self.assertRaisesRegex(pilot.PilotError, "wrong-sized"):
                pilot.artifact(directory, "model.onnx")
            path.write_bytes(b"other model!")
            with self.assertRaisesRegex(pilot.PilotError, "Checksum mismatch"):
                pilot.artifact(directory, "model.onnx")

    def test_missing_runtime_reports_optional_failure(self):
        with patch.dict("sys.modules", {"onnxruntime": None, "numpy": SimpleNamespace()}):
            with self.assertRaisesRegex(pilot.PilotError, "optional pilot wheel"):
                pilot.dependencies()

    def test_input_batch_and_dimensions_fail_before_native_work(self):
        encoder = object.__new__(pilot.Encoder)
        with self.assertRaisesRegex(pilot.PilotError, "input bound"):
            encoder.encode(["a" * (pilot.MAX_INPUT_CHARS + 1)], "query")
        with self.assertRaisesRegex(pilot.PilotError, "input bound"):
            encoder.encode(["sample"] * (pilot.BATCH + 1), "passage")
        with self.assertRaisesRegex(pilot.PilotError, "dimensions"):
            pilot.pool(None, SimpleNamespace(ndim=3, shape=(1, 2, 12)), SimpleNamespace(shape=(1, 2)))

    def test_scope_and_anchor_guards_allow_lexical_recovery_on_memory_error(self):
        class Unavailable:
            def passages(self, texts):
                raise MemoryError("simulated exhaustion")

        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home, project = pilot._fresh(root, "failure-fixture")
            pilot._note(home, project, "fact", "Valve repair", "The maintenance valve reports VALVE-1234.")
            strategy = pilot.Strategy("fallback", root, Unavailable(), {"threshold": 0.8, "margin": 0.02})
            kwargs = dict(project_id=pilot._project_id(home), global_only=False, include_global=False, budget=3200)
            lexical = pilot.recall(home, "valve repair", **kwargs)
            self.assertEqual(strategy(home, "valve repair", **kwargs).text, lexical.text)
            self.assertEqual(strategy(home, "valve repair VALVE-1235", **kwargs).records, 0)
            self.assertEqual(strategy.failures, 0)
            self.assertEqual(strategy(home, "unknown paraphrase", **kwargs).records, 0)
            self.assertEqual(strategy.failures, 1)
            with self.assertRaisesRegex(pilot.PilotError, "outside the synthetic"):
                other = pilot.Strategy("semantic", root / "wrong-fixture", Unavailable(), {})
                other(home, "unknown paraphrase", **kwargs)

    def test_shadow_candidates_exclude_foreign_observed_and_retired_notes(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            home, project = pilot._fresh(root, "local-fixture")
            foreign = root / "foreign-fixture"
            foreign.mkdir()
            pilot.init_project(home, foreign, share_with=None, stamp="2026-12-09T00:00:00Z")
            old = pilot._note(home, project, "decision", "First decision", "Use the old switch.")
            new = pilot._note(home, project, "decision", "Current decision", "Use the new switch.", supersedes=old)
            pilot._note(home, project, "fact", "Observation", "Unconfirmed speculative report.", source="agent")
            pilot._note(home, foreign, "fact", "Foreign", "This record belongs to the foreign project.")
            records = pilot.select_records(home, pilot.load_bound_project(home, project).project_id)
            self.assertEqual(set(records), {new})
